"""TV channels made of your own shows and movies. Something is always on: what, follows from the day and the clock, so nothing has to run
for it. While you watch, this listens for the buttons that flip channels. Kodi (kodi.py) plays. No GTK in here."""
import atexit
import bisect
import datetime as dt
import json
import os
import random
import re
import statistics
import time
from contextlib import closing
from xml.sax.saxutils import escape

import kodi
import mpvlib
import sysutil as su

MORNING = 5                       # a TV day starts at this hour, so nothing changes while you watch at night
CARTOON, FUNNY, SCARY = {"animation", "anime", "cartoon"}, {"comedy", "sitcom"}, {"horror", "thriller", "mystery"}
HEAVY = {"drama", "crime"}
OURS = 2                          # one more whenever there's another channel by itself, so it's there today already
FEW_SHOWS, FEW_MOVIES = 2, 6      # fewer than this is no channel
A_LOT, ALL_DAY = 40, 3            # a show with this many episodes can have a channel of its own. The biggest ones, no more than this many
NET, SHOW = range(20, 40), range(40, 100)  # the numbers for channels you add yourself
LONG = 35 * 60                    # longer than this and a show gets one episode at a time, else two
GUESS = {"episode": 25 * 60, "movie": 100 * 60}  # how long it is, if nobody knows
SHORTEST = 60
FIRST_IN_LINE = 3                 # so many new titles get on a channel today. The rest take their turn like everything else
STAYS_NEW = 3 * 86400             # seconds the guide says NEW
FLIP = 0.3                        # seconds: flip fast and only the channel you end on starts
OPENING = 45                      # seconds a file gets to start, with a drive that has to wake up
STUCK = 8                         # seconds after Kodi gave up on a file before we do too
TRIES = 3                         # files in a row that don't start
AWAKE = 5 * 3600                  # no button for this long: the TV goes off after what's on
DISC = re.compile(r"/(VIDEO_TS|BDMV)/|\.(iso|img|ifo|bdmv|strm|rar|zip|m3u8?|pls|disc)$", re.I)  # not one plain video file
# Real deaths, and what's sold as that. Fine to have, but nothing to land in the middle of: not on any channel. By the folder it's in, however you
# spell it (shockumentaries, "shock docs", Mondo, snuff), or by the name of the well-known ones. (Faces of Death from 2026 is an ordinary movie)
SHOCK_FOLDER = re.compile(r"/(shock\W*u?m[ea]nt\w*|shock\W+(doc\w*|films?|movies?|videos?|footage)|mondo(\W+(doc\w*|films?|movies?))?|snuff(\W+(films?|movies?))?)/", re.I)
SHOCK = re.compile(r"\b(faces of (death(?! 2026)|gore)|traces of death|taboos of death|banned (from tv|in america)|death scenes|true gore|shocking asia)\b", re.I)
SUBS = mpvlib.SUBS
PICTURES = (".png", ".svg", ".webp", ".jpg", ".jpeg")  # what a channel's logo can be
READ = {"tv_sub_lang": ("want", "en"), "tv_sub_first": ("first", ""), "tv_sub_sounds": ("sounds", False)}  # the settings about which subtitles, and what mpvlib.subtitles() calls them
SENDER = "techstation"
SPEAK = "en"                      # the language to hear, until you pick another in TV setup
# What the buttons do while the TV is on, and only in full screen video. The rest stays the way it is in Kodi
KEYS = {"up": ("up", "pageup"), "down": ("down", "pagedown"), "off": ("escape", "backspace", "browser_back"), "last": ("tab",)}
PAD = {"up": ("up", "rightbumper"), "down": ("down", "leftbumper"), "off": ("b",), "last": ("y",), "over": ("x",), "info": ("start",), "": ("back", "guide")}


# ------------------------------------------------------------------ the channels
def plain(t):
    return t["file"].startswith("/") and not DISC.search(t["file"])


def shock(t):
    """By its file as well as its title: Kodi sometimes takes these for something else."""
    if SHOCK_FOLDER.search(t["file"]):
        return True
    names = (f"{t['title']} {t.get('year', '')}", os.path.basename(t["file"]))
    return t["kind"] == "movie" and any(SHOCK.search(" ".join(re.split(r"[\W_]+", n))) for n in names)


def _playable(lib):
    shows = [(s, [e for e in s["episodes"] if e["season"] and plain(e) and not shock(e)]) for s in lib["shows"]]
    return [(s, eps) for s, eps in shows if eps]


def key(name):
    return " ".join(name.lower().split())


def _networks(shows):
    """{key: (name, its shows)}"""
    out = {}
    for x in shows:
        for name in x[0].get("networks", ()):
            out.setdefault(key(name), (name, []))[1].append(x)
    return out


def picks():
    """What you chose in TV setup. off: numbers of our own channels, and shows that don't get one by themselves. nets, shows: the ones you added.
    numbers: {"net:hbo": 20}, also of what's off again, so it comes back where it was. places: {"13": 5}, the ones you moved. They only trade places
    with each other, so two are never on the same number, also when one is off for a while."""
    mine = su.conf_get("tv_channels") or {}
    return {"off": mine.get("off", []), "nets": mine.get("nets", []), "shows": mine.get("shows", []), "numbers": mine.get("numbers", {}),
            "places": mine.get("places", {})}


def place(n, mine=None):
    """The number you see and press for that channel. Ours never changes: a channel you move keeps its day, and what's on it."""
    return (mine or picks())["places"].get(str(n), n)


def _own(shows, lib):
    """(the channels there are by themselves, and {show key: number} of the big shows with one)"""
    cartoons = [x for x in shows if x[0]["genres"] & CARTOON]
    funny = [x for x in shows if x[0]["genres"] & FUNNY and x not in cartoons]
    movies = [m for m in lib["movies"] if plain(m) and not shock(m)]
    out = [(n, name, some) for n, name, some in ((4, "Cartoons", cartoons), (5, "Comedy", funny)) if len(some) >= FEW_SHOWS]
    if not out and shows:
        out = [(3, "Shows", shows)]
    heavy = [x for x in shows if x[0]["genres"] & HEAVY and x not in cartoons and x not in funny]
    if len(heavy) >= FEW_SHOWS and heavy != shows:
        out.append((6, "Drama", heavy))
    big = sorted((x for x in (cartoons + funny or shows) if len(x[1]) >= A_LOT), key=lambda x: (-len(x[1]), x[0]["id"]))[:ALL_DAY]
    out += [(n, name, some) for n, name, some in ((8, "Movies", movies), (9, "Late Night", [m for m in movies if m["genres"] & SCARY]))
            if len(some) >= FEW_MOVIES]
    # (one show that is all of a channel already doesn't need another)
    return out, [(11 + i, x[0]["title"], [x]) for i, x in enumerate(sorted(big, key=lambda x: x[0]["id"])) if not (out and out[0][2] == [x])]


def channels(lib):
    """[(our number, name, shows or movies)]. A number never means something else on another day (the one you see is place()). A show is on one of the first ones only.
    Dramas have their own one, so you only land halfway in those if you go there. And they're on what you add yourself."""
    mine, shows = picks(), _playable(lib)
    own, big = _own(shows, lib)
    out = [c for c in own if c[0] not in mine["off"]] + [c for c in big if key(c[1]) not in mine["off"] and key(c[1]) not in mine["shows"]]
    nets, by_name = _networks(shows), {}
    for x in shows:
        by_name.setdefault(key(x[0]["title"]), (x[0]["title"], []))[1].append(x)
    for kind, some, there in (("net", mine["nets"], nets), ("show", mine["shows"], by_name)):
        out += [(mine["numbers"][f"{kind}:{k}"], *there[k]) for k in some if k in there and f"{kind}:{k}" in mine["numbers"]]
    return sorted(out, key=lambda c: c[0])


def choices(lib):
    """For TV setup: {"own", "net", "show": [(key, name, what's in it, the number you see or None if it's off)]}"""
    mine, shows = picks(), _playable(lib)
    own, big = _own(shows, lib)
    on = {(("net:" if n in NET else "show:") + key(name)): place(n, mine) for n, name, _some in channels(lib) if n > 9}
    nets = sorted(_networks(shows).items(), key=lambda x: (-len(x[1][1]), x[0]))
    names = {}
    for s, eps in shows:
        names[key(s["title"])] = s["title"], names.get(key(s["title"]), ("", 0))[1] + len(eps)
    return {"own": [(n, name, f"{len(some)} {'movies' if n in (8, 9) else 'shows'}", None if n in mine["off"] else place(n, mine)) for n, name, some in own],
            "net": [(k, name, f"{len(some)} show{'s' * (len(some) > 1)}", on.get("net:" + k)) for k, (name, some) in nets],
            "show": [(k, name, f"{many} episode{'s' * (many > 1)}", on.get("show:" + k)) for k, (name, many) in sorted(names.items(), key=lambda x: kodi.sort_name(x[1][0]))]}


def choose(lib, kind, k, on):
    """A channel on or off. Its number, or None: it's off, or there's no number left for it."""
    mine = picks()
    if on and k in mine["off"]:
        mine["off"].remove(k)
    if kind == "own":
        mine["off"] += [k] * (not on)
    else:
        some, name = mine["nets" if kind == "net" else "shows"], f"{kind}:{k}"
        if k in some:
            some.remove(k)
        by_itself = kind == "show" and k in [key(c[1]) for c in _own(_playable(lib), lib)[1]]
        if not on and kind == "show":
            mine["off"].append(k)  # (or a big one comes back by itself)
        elif on and not by_itself:
            taken, room = {n for x, n in mine["numbers"].items() if x != name}, NET if kind == "net" else SHOW
            if name not in mine["numbers"]:
                n = next((n for n in room if n not in taken), None)
                if n is None:  # then the number of one that's off
                    old = next((x for x in mine["numbers"] if x.startswith(kind + ":") and x.split(":", 1)[1] not in some), None)
                    if old is None:
                        return None
                    n = mine["numbers"].pop(old)
                mine["numbers"][name] = n
            some.append(k)
    su.conf_set("tv_channels", mine)
    return next((c[3] for c in choices(lib)[kind] if c[0] == k), None)


def lineup(lib):
    """The channels that are on, the way you see them: [(number, name)]"""
    mine = picks()
    return sorted((place(n, mine), name) for n, name, _some in channels(lib))


def move(lib, n, way):
    """The channel you see on n trades places with the one before (-1) or after it (1). {its number before: its number now} of both, or {}."""
    mine, on = picks(), [n for n, _name in lineup(lib)]
    i = on.index(n) + way if n in on else -1
    if not 0 <= i < len(on):
        return {}
    ours = {place(c[0], mine): c[0] for c in channels(lib)}
    places = {**mine["places"], str(ours[n]): on[i], str(ours[on[i]]): n}
    mine["places"] = {k: v for k, v in places.items() if k != str(v)}  # (not those that are back where they were)
    su.conf_set("tv_channels", mine)
    return {n: on[i], on[i]: n}


def put_back():
    """Every channel on its own number again. {its number before: its number now} of those you moved."""
    mine = picks()
    was, mine["places"] = mine["places"], {}
    su.conf_set("tv_channels", mine)
    return {now: int(n) for n, now in was.items()}


def lengths(lib):
    """{(kind, id): seconds}. Kodi only knows it for sure once it played something. Else what the other episodes of that show take."""
    out = {("movie", m["id"]): max(SHORTEST, int(m["long"] or GUESS["movie"])) for m in lib["movies"]}
    for s in lib["shows"]:
        known = [e["long"] for e in s["episodes"] if e["long"]]
        usual = statistics.median(known) if known else GUESS["episode"]
        out.update({("episode", e["id"]): max(SHORTEST, int(e["long"] or usual)) for e in s["episodes"]})
    return out


# ------------------------------------------------------------------ what's on when
def day_of(t):
    """(its name, when it starts, when it ends) of the TV day that moment is in. Not always 24 hours: the clock changes twice a year."""
    d = (dt.datetime.fromtimestamp(t) - dt.timedelta(hours=MORNING)).date()
    start, end = (dt.datetime.combine(x, dt.time(MORNING)).timestamp() for x in (d, d + dt.timedelta(days=1)))
    return d.isoformat(), start, end


def _shows(some, long, dice):
    """Shows take turns, each going on where it was. Never ends."""
    at = {s["id"]: dice.randrange(len(eps)) for s, eps in some}
    last = None
    while True:
        turn = dice.sample(some, len(some))
        if len(turn) > 1 and turn[0][0]["id"] == last:
            turn.append(turn.pop(0))
        for s, eps in turn:
            last = s["id"]
            for _ in range(1 if long["episode", eps[at[last]]["id"]] > LONG else 2):
                yield eps[at[last]]
                at[last] = (at[last] + 1) % len(eps)


def _movies(some, _long, dice):
    while True:
        yield from dice.sample(some, len(some))


def plan(lib, name, start, end):
    """A whole day: {number: [channel name, [[start, end, kind, id]...]]}"""
    long, out = lengths(lib), {}
    for n, title, some in channels(lib):
        t, row = start, []
        for x in (_movies if n in (8, 9) else _shows)(some, long, random.Random(f"{name}|{n}")):
            row.append([t, t + long[x["kind"], x["id"]], x["kind"], x["id"]])
            t = row[-1][1]
            if t >= end:
                break
        out[n] = [title, row]
    return out


def _folder():
    return os.path.join(su.HOME, ".cache/jays-tech-station/tv-guide")


def _day(lib, t):
    """The plan of that day. Kept once it's made: a new movie, or an episode that turns out longer, would change all that comes after. Other
    channels in TV setup only change those."""
    name, start, end = day_of(t)
    mine, was = {"ours": OURS, **{k: v for k, v in picks().items() if k not in ("numbers", "places")}}, {}
    path = os.path.join(_folder(), name + ".json")
    try:
        with open(path) as f:
            told = json.load(f)
            picked = told.pop("picks", None)
            kept = {int(n): (title, [(float(a), float(b), k, int(i)) for a, b, k, i in row]) for n, (title, row) in told.items()}
        off = {(x["kind"], x["id"]) for x in lib["movies"] + [e for s in lib["shows"] for e in s["episodes"]] if shock(x)}
        if kept and not any((k, i) in off for _title, row in kept.values() for _a, _b, k, i in row):  # (made before you put it in that folder)
            if picked == mine:
                return kept
            was = kept
        elif not kept and picked == mine and not channels(lib):  # (you switched them all off)
            return kept
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    new = plan(lib, name, start, end)
    new.update({n: was[n] for n in new if n in was and was[n][0] == new[n][0]})
    _keep(path, mine, new, t)
    return new


def _keep(path, mine, day, t):
    try:
        os.makedirs(_folder(), exist_ok=True)
        for old in os.listdir(_folder()):
            if old[:10] < day_of(t - 86400)[0]:
                os.remove(os.path.join(_folder(), old))
        with open(path + ".new", "w") as f:
            json.dump({"picks": mine, **day}, f)
        os.replace(path + ".new", path)
    except OSError as e:
        print("tv guide:", e)


def welcome(lib, new, t=None):
    """New titles get on today, right after what's coming up next: nothing that's on, or lined up, changes. What was planned after that moves back.
    new: {(kind, id)}. Returns ([(channel you see, title, when)], {(channel, kind, id, when it was): when it is now})"""
    t = time.time() if t is None else t
    name, start, end = day_of(t)
    day, long, placed, moves, seen = dict(_day(lib, t)), lengths(lib), [], {}, picks()
    fresh = plan(lib, name, start, end) if any(n not in day for n, _t, _s in channels(lib)) else {}
    for n, title, some in channels(lib):
        if n not in day:  # these make a channel that wasn't there
            day[n] = fresh[n]
        elif day[n][0] != title:  # another channel has that number from tomorrow on
            continue
        row = [tuple(r) for r in day[n][1]]
        k = min(bisect.bisect_right([r[0] for r in row], t) + 1, len(row))
        later = {r[2:] for r in row[k:]}
        all_ = [(e, s) for s, eps in some for e in eps] if n not in (8, 9) else [(m, None) for m in some]
        come = [(x, s) for x, s in all_ if (x["kind"], x["id"]) in new and (x["kind"], x["id"]) not in later][:FIRST_IN_LINE]
        at = first = row[k][0] if k < len(row) else row[-1][1]
        put = []
        for x, s in come:
            if at < end:
                put.append((at, at + long[x["kind"], x["id"]], x["kind"], x["id"]))
                placed.append((place(n, seen), called(x, s), at))
                at = put[-1][1]
        if put:
            for a, b, kind, i in row[k:]:
                if a + at - first < end:
                    put.append((a + at - first, b + at - first, kind, i))
                    moves[place(n, seen), kind, i, a] = put[-1][0]
            day[n] = (title, row[:k] + put)
    mine = {"ours": OURS, **{k: v for k, v in seen.items() if k not in ("numbers", "places")}}
    if placed or fresh:
        _keep(os.path.join(_folder(), name + ".json"), mine, day, t)
    name, start, _end = day_of(end + 1)
    if os.path.exists(os.path.join(_folder(), name + ".json")):  # you looked at tomorrow already: a channel that's new has to be there too
        day = dict(_day(lib, start + 1))
        more = {n: x for n, x in plan(lib, name, start, _end).items() if n not in day}
        if more:
            _keep(os.path.join(_folder(), name + ".json"), mine, {**day, **more}, t)
    return sorted(placed, key=lambda p: p[2]), moves


def note_new(new, t=None):
    """Remember what's new, for the guide."""
    t = time.time() if t is None else t
    old = {k: at for k, at in (su.conf_get("tv_new") or {}).items() if t - at < STAYS_NEW}
    su.conf_set("tv_new", {**old, **{f"{kind}:{i}": int(t) for kind, i in new}})


def new_ones(t=None):
    """{(kind, id)} of what came in the last few days."""
    t = time.time() if t is None else t
    return {(k.split(":")[0], int(k.split(":")[1])) for k, at in (su.conf_get("tv_new") or {}).items() if t - at < STAYS_NEW}


def swap(ids):
    """Kodi gave some titles another number (a video with a new name): the same ones stay on at the same time. ids: {(kind, id): (kind, new id)}"""
    for name in su.listdir(_folder()):
        path = os.path.join(_folder(), name)
        try:
            with open(path) as f:
                day = json.load(f)
            new = {n: x if n == "picks" else [x[0], [[a, b, *ids.get((k, i), (k, i))] for a, b, k, i in x[1]]] for n, x in day.items()}
            if new != day:
                with open(path + ".swap", "w") as f:
                    json.dump(new, f)
                os.replace(path + ".swap", path)
        except (OSError, ValueError, TypeError, AttributeError, IndexError) as e:
            print("tv guide:", e)
    old = su.conf_get("tv_new") or {}
    renamed = {f"{a}:{i}": f"{b}:{j}" for (a, i), (b, j) in ids.items()}
    if renamed.keys() & old.keys():
        su.conf_set("tv_new", {renamed.get(k, k): at for k, at in old.items()})


def titles(lib):
    """{(kind, id): (the episode or movie, its show)}"""
    out = {("movie", m["id"]): (m, None) for m in lib["movies"]}
    out.update({("episode", e["id"]): (e, s) for s in lib["shows"] for e in s["episodes"]})
    return out


def guide(lib, t=None):
    """What's on now: [{number, name, and what kodi.py and the posters want to know}], by the number you see."""
    t, out = time.time() if t is None else t, []
    if not lib:
        return out
    known, mine = titles(lib), picks()
    for n, (name, row) in sorted((place(n, mine), x) for n, x in _day(lib, t).items()):
        row = [(a, b, *known[k, i]) for a, b, k, i in row if (k, i) in known]  # (what you deleted leaves a gap)
        if row:
            i = min(max(0, bisect.bisect_right([r[0] for r in row], t) - 1), len(row) - 1)
            if t >= row[i][1] and i + 1 < len(row):
                i += 1
            a, b, x, show = row[i]
            out.append({"kind": "channel", "id": n, "title": name, "on": x, "show": show, "from": a, "to": b, "row": row, "i": i,
                        "poster": (show or x)["poster"]})
    return out


def listing(lib, start, end, t=None):
    """For a page of the guide: [(number, name, [(from, to, what, its show)...])] of what's on between those two."""
    out = []
    for ch in guide(lib, t):
        row = ch["row"]
        if row[-1][1] < end:  # tomorrow starts at five, whatever is still on then
            morning = day_of(row[0][0])[2]
            more = next((c["row"] for c in guide(lib, morning + 1) if c["id"] == ch["id"]), [])
            row = [(a, min(b, morning), *x) for a, b, *x in row if a < morning] + more
        out.append((ch["id"], ch["title"], [x for x in row if x[1] > start and x[0] < end]))
    return out


def logos():
    """The folder for your own channel logos."""
    return os.path.join(su.HOME, ".config/jays-tech-station/tv-logos")


def logo(lib, n):
    """The picture for the corner: yours, called after the channel's number or its name (4.png, late night.png), or for a channel with one show
    its logo from Kodi. "" if there's none. Looks at files, so not on the GTK thread."""
    ch = next((c for c in guide(lib) if c["id"] == n), None)
    if ch is None:
        return ""
    mine = {key(stem): os.path.join(logos(), f) for f in sorted(su.listdir(logos())) for stem, kind in [os.path.splitext(f)] if kind.lower() in PICTURES}
    for name in (str(n), f"{n:02}", key(ch["title"])):
        if name in mine:
            return mine[name]
    shows = {r[3]["id"]: r[3] for r in ch["row"] if r[3]}
    its = next(iter(shows.values())).get("logo", "") if len(shows) == 1 else ""
    return its if its and os.path.isfile(its) else ""


def tab_on():
    """Is the TV tab in the title bar? Only if there's a Kodi library to make channels of, or you switched the tab on (or off) yourself."""
    mine = su.conf_get("tab_tv")
    return kodi.where() is not None if mine is None else bool(mine)


def called(x, show):
    """'King of the Hill · S4 E3'"""
    return f"{show['title']} · {kodi.number(x)}" if show else x["title"] + (f" ({x['year']})" if x.get("year") else "")


def far(ch, t=None):
    """How far what's on is, 0 to 1."""
    t = time.time() if t is None else t
    return min(1.0, max(0.0, (t - ch["from"]) / (ch["to"] - ch["from"])))


def line(ch, t=None):
    """'King of the Hill · S4 E3 · 12 min left'"""
    left = max(1, round((ch["to"] - (time.time() if t is None else t)) / 60))
    return f"{called(ch['on'], ch['show'])} · {f'{left // 60} h ' if left > 59 else ''}{left % 60} min left"


# ------------------------------------------------------------------ getting Kodi to play it
def links():
    """The folder our links go in: one that Kodi can see too, also if it's the one from Flathub."""
    at = kodi.where()
    return os.path.join(su.HOME, ".var/app/tv.kodi.Kodi/cache/jays-tech-station-tv" if at and at[1][0] == "flatpak" else ".cache/jays-tech-station/tv")


def sweep():
    """Only links, and the folders they're in."""
    for d in su.listdir(links()):
        at = os.path.join(links(), d)
        for f in su.listdir(at):
            if os.path.islink(os.path.join(at, f)):
                os.remove(os.path.join(at, f))
        try:
            os.rmdir(at)
        except OSError:
            pass


def link(x, show):
    """Another way in to the same file, with a name you can read. Kodi keeps your place by the file's path, so zapping past an episode
    this way leaves the place where you really are alone. Its subtitles come along. Each in a folder of its own: Kodi looks in a folder once, and what comes later isn't there for it."""
    name = " ".join(re.sub(r'[/\\:*?"<>|\x00-\x1f]', " ", f"{show['title']} {kodi.number(x)} {x['title']}" if show else x["title"]).split())
    name = name.lstrip(".").encode()[:180].decode(errors="ignore") or "TV"
    folder, stem = os.path.split(x["file"])
    stem, kind = os.path.splitext(stem)
    at = os.path.join(links(), f"{x['kind']}-{x['id']}")
    os.makedirs(at, exist_ok=True)
    some = {name + f[len(stem):]: os.path.join(folder, f) for f in [stem + kind] + [f for f in su.listdir(folder) if f.startswith(stem + ".") and f.lower().endswith(SUBS)]}
    for f in mpvlib.nearby(x["file"]):  # and those in a folder called Subs
        if os.path.dirname(f) != folder:
            for g in [f] + [f[:-4] + s for s in (".sub", ".SUB") if f.lower().endswith(".idx") and os.path.exists(f[:-4] + s)]:
                some[f"{name}.{os.path.basename(g)}"] = g
    for to, f in some.items():
        to = os.path.join(at, to)
        if os.path.lexists(to):
            os.remove(to)
        os.symlink(f, to)
    return os.path.join(at, name + kind)


def reading():
    """Which subtitles you'd rather have."""
    return {name: su.conf_get(k, usual) for k, (name, usual) in READ.items()}


def ready(x):
    """Is it there, and can it be read? This also wakes the drive, so Kodi doesn't have to wait for it."""
    try:
        with open(x["file"], "rb") as f:
            return bool(f.read(65536))
    except OSError:
        return False


def keymap():
    def rows(keys, held=""):
        return "".join(f"<{k}{h}>{escape(f'NotifyAll({SENDER},{what})') if what else 'noop'}</{k}>" for what, some in keys.items() for k in some for h in dict.fromkeys(("", held)))
    # (held down they do something else in Kodi: up is another language, ○ leaves the video)
    keyboard = rows(KEYS, ' mod="longpress"')
    return (f"<keymap><FullscreenVideo><keyboard>{keyboard}</keyboard><joystick profile=\"game.controller.default\">{rows(PAD)}"
            f"<b holdtime=\"500\">NotifyAll({SENDER},off)</b></joystick></FullscreenVideo></keymap>")


class Tuner:
    """Finds what to play. Not on the GTK thread: it looks if the file is there."""

    def __init__(self, lib, n):
        self.lib, self.n = lib, n

    def channel(self, n):
        return next((c for c in guide(self.lib) if c["id"] == n), None)

    def pick(self, n):
        """What to start on that channel: what's on, or the first one after it that can play. (row, which one, how far in)"""
        ch = self.channel(n)
        if ch:
            for i in range(ch["i"], min(ch["i"] + 6, len(ch["row"]))):
                if ready(ch["row"][i][2]):
                    return ch["row"], i, far(ch) if i == ch["i"] else 0.0
            drive = kodi.outside(ch["on"]["file"])
            if drive and not os.path.isdir(drive):
                raise kodi.Trouble(f"{os.path.basename(drive)} isn't plugged in, so there's nothing on.")
        raise kodi.Trouble("There's nothing on that channel right now.")

    def later(self, t):
        """What's in the guide at that time, from its beginning: (row, which one, 0)"""
        ch = next((c for c in guide(self.lib, t) if c["id"] == self.n), None)
        if ch and ready(ch["on"]):
            return ch["row"], ch["i"], 0.0
        drive = ch and kodi.outside(ch["on"]["file"])
        raise kodi.Trouble(f"{os.path.basename(drive)} isn't plugged in, so there's nothing on." if drive and not os.path.isdir(drive) else "That one isn't there any more.")

    def _newest(self, row, i):
        """The same one in the guide as it is now: something new may have come in between since it started."""
        a, _b, x = row[i][:3]
        ch = next((c for c in guide(self.lib, a + 1) if c["id"] == self.n), None)
        k = next((k for k, r in enumerate(ch["row"]) if r[0] >= a - 1 and r[2]["file"] == x["file"]), None) if ch else None
        return (row, i) if k is None else (ch["row"], k)

    def after(self, row, i):
        """What comes after it, also past the end of the day."""
        row, i = self._newest(row, i)
        if i + 1 >= len(row):
            tomorrow = next((c for c in guide(self.lib, row[-1][1] + 1) if c["id"] == self.n), None)
            if tomorrow is None:
                return None
            row, i = tomorrow["row"], tomorrow["i"] - 1
        return next(((row, k) for k in range(i + 1, min(i + 7, len(row))) if ready(row[k][2])), None)

    def earlier(self, row, i):
        """What came before it, also before five in the morning."""
        if i < 1:
            yesterday = next((c for c in guide(self.lib, day_of(row[0][0])[1] - 1) if c["id"] == self.n), None)
            if yesterday is None:
                return None
            row, i = yesterday["row"], yesterday["i"] + 1
        return next(((row, k) for k in range(i - 1, max(-1, i - 7), -1) if ready(row[k][2])), None)


class Television(Tuner):
    """In Kodi. It's on from watch() until you switch it off. Not on the GTK thread."""

    def __init__(self, lib, n):
        super().__init__(lib, n)
        self.before = None
        self.now = self.next = None        # (the row it's in, which one): what's on, and what's ready to come after it
        self.playing, self.ended, self.fails = False, False, 0
        self.steps, self.banner = 0, False
        self.flip_at = self.late_at = self.quiet_at = None  # when to look at that
        self.pressed = time.monotonic()
        self.ours = None                   # the Kodi we opened for it

    # -------------------------------------------------------- playing
    def start(self, row, i, at=0.0):
        """at: how far in, 0 to 1. As a share, not a time: if it's shorter than we thought, that still isn't past the end."""
        self.now, self.next, self.playing, self.banner = (row, i), None, False, True
        self.late_at, self.quiet_at = time.monotonic() + OPENING, None
        # (Kodi only takes a share with a point in it)
        kodi.ask("Player.Open", 25, item={"file": link(*row[i][2:4])}, options={"resume": round(min(at, 0.97) * 100, 3) + 0.0001 if at > 0 else False})

    def line_up(self):
        """The next one goes in Kodi's list, so there's no gap. Not if you fell asleep: then this is the last one."""
        self.next = None if time.monotonic() - self.pressed > AWAKE else self.after(*self.now)
        if self.next:
            row, i = self.next
            try:
                kodi.ask("Playlist.Add", playlistid=1, item=[{"file": link(*row[i][2:4])}])
            except kodi.Trouble as e:  # then we start it once this one is over
                print("tv, next:", e)
                self.next = None

    def tune(self, n):
        try:
            row, i, at = self.pick(n)
        except kodi.Trouble as e:
            return self.say("TV", str(e))
        if n != self.n:
            self.n, self.before = n, self.n
        self.start(row, i, at)

    def say(self, title, text, picture=""):
        try:
            kodi.ask("GUI.ShowNotification", title=title, message=text, displaytime=4000, **({"image": picture} if picture else {}))
        except (kodi.Trouble, OSError) as e:
            print("tv:", e)

    def show_banner(self):
        row, i = self.now
        x, show = row[i][2:4]
        ch = self.channel(self.n)
        self.say(f"{self.n} · {ch['title'] if ch else 'TV'}", called(x, show), (show or x)["poster"])

    def speak(self):
        """The language you picked in TV setup, if the file has it, and the subtitles."""
        want, foreign = su.conf_get("tv_audio", SPEAK), False
        try:
            r = kodi.ask("Player.GetProperties", playerid=1, properties=["audiostreams", "currentaudiostream"]) if want else {}
            some = [{"type": "audio", "id": s["index"], "lang": s.get("language"), "title": s.get("name"), "default": s.get("isdefault"), "visual-impaired": s.get("isimpaired")}
                    for s in r.get("audiostreams") or []]
            which, foreign = mpvlib.audio(some, want)
            if which is not None and which != (r.get("currentaudiostream") or {}).get("index"):
                kodi.ask("Player.SetAudioStream", playerid=1, stream=which)
        except kodi.Trouble as e:  # then it's what Kodi picked
            print("tv, language:", e)
        try:
            self.subtitles(foreign and want == reading()["want"])
        except (kodi.Trouble, OSError) as e:
            print("tv, subtitles:", e)

    def subtitles(self, foreign=False):
        """The same ones as on the TV tab, also if you picked them for this file. foreign: you get them anyway."""
        if not (su.conf_get("tv_subtitles", True) or foreign):
            return kodi.ask("Player.SetSubtitle", playerid=1, subtitle="off")
        row, i = self.now
        pick = su.conf_get("tv_subs", {}).get(row[i][2]["file"], {}).get("pick")
        if isinstance(pick, str) and os.path.isfile(pick):
            return kodi.ask("Player.AddSubtitle", playerid=1, subtitle=pick)  # (it also shows it)
        some, inside = [], []
        for t in kodi.ask("Player.GetProperties", playerid=1, properties=["subtitles"]).get("subtitles") or []:
            name = t.get("name") or ""
            out = name.endswith("(External)")
            inside += [t["index"]] * (not out)
            some.append({"type": "sub", "id": t["index"], "lang": t.get("language"), "title": name, "default": t.get("isdefault"), "forced": t.get("isforced"),
                         "hearing-impaired": t.get("isimpaired"), "external": out, "external-filename": f"x.{name[:-10].strip()}.srt" if out else None})
        which = inside[pick - 1] if isinstance(pick, int) and pick <= len(inside) else mpvlib.subtitles(some, "x.mkv", **reading())
        if which is None:
            return kodi.ask("Player.SetSubtitle", playerid=1, subtitle="off")
        return kodi.ask("Player.SetSubtitle", playerid=1, subtitle=which, enable=True)

    # -------------------------------------------------------- what comes in
    def key(self, what):
        """A button. False switches it off."""
        self.pressed = time.monotonic()
        if what in ("up", "down"):
            self.steps += 1 if what == "up" else -1
            self.flip_at = self.pressed + FLIP
        elif what == "last" and self.before is not None:
            self.tune(self.before)
        elif what == "over":
            self.start(*self.now)
        elif what == "info":
            self.show_banner()
        return what != "off"

    def heard(self, m):
        """False: it's off."""
        what, about = m.get("method", ""), m.get("params") or {}
        if what.startswith("Other.") and about.get("sender") == SENDER:
            return self.key(what[6:])
        if what == "Player.OnAVStart":
            if not self.late_at and self.next:  # went on by itself
                self.now = self.next
            self.playing, self.late_at, self.quiet_at, self.fails = True, None, None, 0
            kodi.drop_keys()  # it has read them by now
            self.speak()
            if self.banner:
                self.banner = False
                self.show_banner()
            self.line_up()
        elif what == "Player.OnStop":  # also right before the next one, or if a file is no good
            self.ended = bool((about.get("data") or {}).get("end"))
            self.quiet_at = time.monotonic() + (kodi.QUIET if self.playing else STUCK)
        return True

    def look(self):
        """What's due. False: it's off."""
        now = time.monotonic()
        if self.flip_at and now >= self.flip_at:
            all_, steps, self.flip_at, self.steps = [c["id"] for c in guide(self.lib)], self.steps, None, 0
            if self.n in all_ and steps % len(all_):
                self.tune(all_[(all_.index(self.n) + steps) % len(all_)])
        late, quiet = self.late_at and now >= self.late_at, self.quiet_at and now >= self.quiet_at
        if late or quiet:
            self.quiet_at = None
            if kodi.ask("Player.GetActivePlayers"):
                return self.heard({"method": "Player.OnAVStart"}) if late else True
            if self.playing and not self.ended:
                return False                # you stopped it
            if not self.playing:
                self.fails += 1
                if self.fails >= TRIES:
                    raise kodi.Trouble("Kodi couldn't play the last few things on that channel. Try one of them from its poster.")
            elif now - self.pressed > AWAKE:
                return False
            to = self.after(*self.now)
            if to is None:
                return False
            self.start(*to)
        return True

    def wait(self):
        """Seconds until something is due."""
        return max(0.01, min([t - time.monotonic() for t in (self.flip_at, self.late_at, self.quiet_at) if t] + [kodi.LOOK]))

    # -------------------------------------------------------- on and off
    def watch(self, full, on_air):
        """Comes back when it's off. on_air(): once it plays, or tries to. Trouble if there's nothing on, or it won't play."""
        first = self.pick(self.n)  # before Kodi opens: no use if the drive isn't there
        sweep()
        self.ours = kodi.wake(full)
        atexit.register(_keys_back)
        try:
            with closing(kodi._dial()) as s:
                line = kodi.Line(s)
                self._take_keys()
                self.start(*first)
                on_air()
                while True:
                    s.settimeout(self.wait())
                    try:
                        some = line.hear()
                    except TimeoutError:
                        some = []
                        if self.playing and not self.quiet_at and not kodi.ask("Player.GetActivePlayers"):  # missed that it stopped
                            self.ended, self.quiet_at = False, time.monotonic() + kodi.QUIET
                    if some is None:
                        return             # Kodi is closed
                    if not all([self.heard(m) for m in some]):
                        return self.off()
                    if not self.look():
                        return
        except OSError as e:                # Kodi is gone, or doesn't answer any more
            print("tv:", e)
        finally:
            _keys_back()
            atexit.unregister(_keys_back)
            sweep()

    @staticmethod
    def off():
        for p in kodi.ask("Player.GetActivePlayers"):
            kodi.ask("Player.Stop", playerid=p["playerid"])

    @staticmethod
    def _take_keys():
        try:
            os.makedirs(os.path.dirname(kodi.keymap()), exist_ok=True)
            with open(kodi.keymap(), "w") as f:
                f.write(keymap())
            kodi.ask("Input.ExecuteAction", action="reloadkeymaps")
        except (OSError, kodi.Trouble) as e:  # then it's a TV without flipping
            print("tv buttons:", e)


def _keys_back():
    """Kodi's own buttons again."""
    kodi.drop_keys()
    try:
        kodi.ask("Input.ExecuteAction", 2, action="reloadkeymaps")
    except (OSError, kodi.Trouble):
        pass  # closed: then they're gone anyway
