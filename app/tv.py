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
import threading
import time
from contextlib import closing
from xml.sax.saxutils import escape

import kodi
import mpvlib
import sysutil as su
import tvmine
import tvtoday

MORNING = 5                       # a TV day starts at this hour, so nothing changes while you watch at night
CARTOON, FUNNY, SCARY = {"animation", "anime", "cartoon"}, {"comedy", "sitcom"}, {"horror", "thriller", "mystery"}
HEAVY = {"drama", "crime"}
OURS = 4                          # one more whenever there's another channel by itself, so it's there today already
# The Mob: by its description, or by the name of the well-known ones whose description doesn't say it. Only if it's crime, and not one of NO_MOB
MOB = re.compile(r"\b(mafia|mafios[oi]|mobsters?|(the|irish|jewish|russian|italian|local|chicago|new york) mob|mob (boss|hit|money|kingpin|enforcer|lawyer|war|family|informant)\w*|"
                 r"cosa nostra|camorra|'?ndrangheta|yakuza|bratva|gangsters?|wise ?guys?|made m[ae]n|crime (famil(y|ies)|boss(es)?|lords?|syndicates?))\b", re.I)
MOB_NAMES = {"scarface", "carlito's way", "the untouchables", "once upon a time in america", "miller's crossing", "mean streets", "donnie brasco", "a bronx tale", "the many saints of newark",
             "boardwalk empire", "peaky blinders", "gomorrah", "road to perdition", "eastern promises", "american gangster", "black mass", "bugsy", "gotti", "public enemies", "king of new york",
             "state of grace", "prizzi's honor", "married to the mob", "analyze this", "analyze that", "get shorty", "lilyhammer", "tulsa king", "mobland", "kill the irishman", "find me guilty",
             "goodfellas", "casino", "the irishman", "the sopranos", "the godfather", "the godfather part ii", "the godfather part iii", "white heat", "little caesar", "the public enemy"}
NO_MOB = CARTOON | {"science fiction", "fantasy", "horror"}
FEW_SHOWS, FEW_MOVIES = 2, 6      # fewer than this is no channel
A_LOT, ALL_DAY = 40, 3            # a show with this many episodes can have a channel of its own. The biggest ones, no more than this many
WEATHER = 2                       # the weather channel (pages/tvweather.py). Not made of your library, so it isn't in guide(), and Kodi and Home don't have it
NEWS, NEWS_THEN = 3, 1            # live news (pages/tvlive.py), not of your library either. The second one is for when channel 3 is taken
NET, SHOW = range(20, 40), range(40, 100)  # the numbers for channels you add yourself
LONG = 35 * 60                    # longer than this and a show gets one episode at a time, else two
# A part of the day has the same kind of thing on every day: the same genre and the same style. These are the hours they start. Movies need longer ones
PARTS, MOVIE_PARTS = (5, 8, 10, 12, 14, 16, 18, 20, 22, 0, 2), (5, 8, 12, 16, 20, 0)
LANDS = 45 * 60                   # the last movie of a part is one that ends this close to the next, if there is one
LATE_FOR = (11 * 60, 40 * 60)     # what starts so shortly before the next part (episodes, movies) is of that one already
MINDS = 4                         # so many days the channels remember where their shows were
CHOICE = 8                        # out of so many that have waited the longest
# What a title is most of all, in this order, what to call it, and how late it belongs: 0 for the morning, 4 for the night
GENRES = (("horror", "Horror", 4), ("mystery", "Mystery", 3), ("thriller", "Thriller", 3), ("crime", "Crime", 3), ("science fiction", "Sci-fi", 2), ("fantasy", "Fantasy", 2),
          ("war", "War", 2), ("western", "Western", 1), ("action", "Action", 2), ("adventure", "Adventure", 1), ("romance", "Romance", 2), ("documentary", "Documentary", 1),
          ("music", "Music", 1), ("history", "History", 1), ("family", "Family", 0), ("comedy", "Comedy", 2), ("drama", "Drama", 3))
ALIKE = {"sci-fi": ("science fiction",), "sci-fi & fantasy": ("science fiction", "fantasy"), "action & adventure": ("action", "adventure"), "war & politics": ("war",),
         "suspense": ("thriller",), "sitcom": ("comedy",), "musical": ("music",), "children": ("family",), "kids": ("family",)}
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
VIDEO = -1                        # the number of what you picked yourself, like the input the DVD player was on. (0: no channel yet)
READ = {"tv_sub_lang": ("want", "en"), "tv_sub_first": ("first", ""), "tv_sub_sounds": ("sounds", False)}  # the settings about which subtitles, and what mpvlib.subtitles() calls them
SENDER = "techstation"
EARLY = 5 * 3600                  # what a day is about counts as on already if it's on this long before we'd put it on
_writing = threading.RLock()      # a day gets changed by one at a time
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
    """What you chose in TV setup. made: the channels you made yourself (tvmine.py). off: numbers of our own channels, and shows that don't get one by themselves. nets, shows: the ones you added.
    numbers: {"net:hbo": 20}, also of what's off again, so it comes back where it was. places: {"13": 5}, the ones you moved. They only trade places
    with each other, so two are never on the same number, also when one is off for a while. changed: {which(): what you put on it or took off it}."""
    mine = su.conf_get("tv_channels") or {}
    return {"made": mine.get("made", []), "off": mine.get("off", []), "nets": mine.get("nets", []), "shows": mine.get("shows", []), "numbers": mine.get("numbers", {}),
            "places": mine.get("places", {}), "changed": mine.get("changed", {})}


def place(n, mine=None):
    """The number you see and press for that channel. Ours never changes: a channel you move keeps its day, and what's on it."""
    return (mine or picks())["places"].get(str(n), n)


def mob(t):
    """Is this show or movie about the Mafia and the like? Kodi has no genre for that. You can still tick and untick them (tvinside.py)."""
    its = _genres_of(t) | t["genres"] & CARTOON
    if its & NO_MOB or its and "crime" not in its:
        return False
    return key(t["title"]).replace("\u2019", "'") in MOB_NAMES or bool(MOB.search(f"{t['title']} {t['about']}"))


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
    its_shows = [x for x in shows if mob(x[0])]
    family = its_shows + [m for m in movies if mob(m)]  # (these are on Drama, Movies or Late Night too)
    if len(family) >= (FEW_SHOWS if its_shows else FEW_MOVIES) and family not in (heavy, shows):
        out.append((7, "The Mob", family))
    big = sorted((x for x in (cartoons + funny or shows) if len(x[1]) >= A_LOT), key=lambda x: (-len(x[1]), x[0]["id"]))[:ALL_DAY]
    out += [(n, name, some) for n, name, some in ((8, "Movies", movies), (9, "Late Night", [m for m in movies if m["genres"] & SCARY]))
            if len(some) >= FEW_MOVIES]
    # (one show that is all of a channel already doesn't need another)
    return out, [(11 + i, x[0]["title"], [x]) for i, x in enumerate(sorted(big, key=lambda x: x[0]["id"])) if not (out and out[0][2] == [x])]


def which(n, name):
    """What a channel that's there by itself is called in "changed". Not by its number if that can become another one's. "" for those you made."""
    return "" if n in tvmine.NUMBERS else str(n) if n < 10 else ("net:" if n in NET else "show:") + key(name)


def _by_themselves(lib, mine, shows):
    """The channels you didn't make, the way they'd be if you hadn't changed what's on them."""
    own, big = _own(shows, lib)
    out = [c for c in own if c[0] not in mine["off"]] + [c for c in big if key(c[1]) not in mine["off"] and key(c[1]) not in mine["shows"]]
    nets, by_name = _networks(shows), {}
    for x in shows:
        by_name.setdefault(key(x[0]["title"]), (x[0]["title"], []))[1].append(x)
    for kind, some, there in (("net", mine["nets"], nets), ("show", mine["shows"], by_name)):
        out += [(mine["numbers"][f"{kind}:{k}"], *there[k]) for k in some if k in there and f"{kind}:{k}" in mine["numbers"]]
    return out


def _movies(lib):
    return [m for m in lib["movies"] if plain(m) and not shock(m)]


def channels(lib):
    """[(our number, name, shows or movies)]. A number never means something else on another day (the one you see is place()). A show is on one of the first ones only.
    Dramas have their own one, so you only land halfway in those if you go there. And they're on what you add yourself."""
    mine, shows, movies = picks(), _playable(lib), _movies(lib)
    out = []
    for n, name, some in _by_themselves(lib, mine, shows):
        ch = mine["changed"].get(which(n, name))
        some = tvmine.altered(some, ch, shows, movies) if ch else some
        if some:
            out.append((n, name, some))
    for ch in mine["made"]:
        its_shows, its_movies = tvmine.members(ch["rules"], shows, movies)
        if its_shows or its_movies:
            out.append((ch["id"], ch["name"], its_shows + its_movies))
    return sorted(out, key=lambda c: c[0])


def try_out(lib, rules):
    """What a channel with these rules would have on: ([(show, its episodes)], [movies])"""
    return tvmine.members(rules, *everything(lib))


def everything(lib):
    """All that can be on a channel: ([(show, its episodes)], [movies])"""
    return _playable(lib), _movies(lib)


def by_itself(lib, n):
    """What would be on that channel (our number) if you hadn't changed it: [(show, its episodes)] and movies, in one list."""
    return next((some for k, _name, some in _by_themselves(lib, picks(), _playable(lib)) if k == n), [])


def change(n, name, ch):
    """You said what's on that channel (our number). ch: see tvmine.altered(), or {} for how it was."""
    mine = picks()
    mine["changed"] = {**{k: v for k, v in mine["changed"].items() if k != which(n, name)}, **({which(n, name): ch} if ch else {})}
    su.conf_set("tv_channels", mine)


def many(some):
    """'3 shows and 1 movie'"""
    movies = sum(isinstance(u, dict) for u in some)
    return " and ".join(f"{n} {what}{'s' * (n != 1)}" for n, what in ((len(some) - movies, "show"), (movies, "movie")) if n) or "nothing you have now"


def choices(lib):
    """For TV setup: {"own", "net", "show": [(key, name, what's in it, the number you see or None if it's off)]}"""
    mine, shows, movies = picks(), _playable(lib), _movies(lib)
    own, _big = _own(shows, lib)

    def what(k, some, usual):
        ch = mine["changed"].get(k)
        return f"{many(tvmine.altered(some, ch, shows, movies))}, changed by you" if ch else usual
    on = {(("net:" if n in NET else "show:") + key(name)): place(n, mine) for n, name, _some in channels(lib) if n > 9 and n not in tvmine.NUMBERS}
    nets = sorted(_networks(shows).items(), key=lambda x: (-len(x[1][1]), x[0]))
    names = {}
    for s, eps in shows:
        names.setdefault(key(s["title"]), (s["title"], []))[1].append((s, eps))
    return {"own": [(n, name, what(str(n), some, many(some)), None if n in mine["off"] else place(n, mine)) for n, name, some in own],
            "net": [(k, name, what("net:" + k, some, many(some)), on.get("net:" + k)) for k, (name, some) in nets],
            "show": [(k, name, what("show:" + k, some, f"{(eps := sum(len(x[1]) for x in some))} episode{'s' * (eps > 1)}"), on.get("show:" + k)) for k, (name, some) in sorted(names.items(), key=lambda x: kodi.sort_name(x[1][0]))]}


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


def _genres_of(t):
    """The genres that say something, without how it's made (animation)."""
    return {x for g in t["genres"] if g for x in ALIKE.get(g, (g,))} - tvmine.CARTOON


def _style(unit):
    """(is it a movie?, a cartoon?, for whom). Kids' shows and those for grown-ups don't mix."""
    t = unit if isinstance(unit, dict) else unit[0]
    who = tvmine.who(t.get("rated")) if t["kind"] == "show" else ""
    return t["kind"] == "movie", bool(t["genres"] & tvmine.CARTOON), who if who in ("Kids", "Grown-ups") else ""


def _id(unit):
    return ("movie", unit["id"]) if isinstance(unit, dict) else ("show", unit[0]["id"])


def kinds(some):
    """What a part of the day can be: {(genre, *style): the shows or movies of that genre and that style}. Something with more genres is in more
    of them. It takes a few movies, or two shows, or one that would have no place otherwise. What's left without a genre is together, by its style."""
    out = {}
    for unit in some:
        for g in _genres_of(unit if isinstance(unit, dict) else unit[0]):
            out.setdefault((g, *_style(unit)), []).append(unit)
    more = {_id(u) for k, x in out.items() if not k[1] and len(x) > 1 for u in x}  # (shows that have company somewhere)
    out = {k: x for k, x in out.items() if (len(x) >= FEW_MOVIES if k[1] else len(x) > 1 or _id(x[0]) not in more)}
    there = {_id(u) for x in out.values() for u in x}
    for unit in some:
        if _id(unit) not in there:
            out.setdefault(("", *_style(unit)), []).append(unit)
    return out


def kind_name(k):
    """'Sci-fi cartoons', 'Horror movies', 'Cartoons for kids'"""
    g, movie, cartoon, who = k
    genre = next((name for x, name, _late in GENRES if x == g), g.capitalize())
    what = "cartoon movies" if movie and cartoon else "movies" if movie else "cartoons" if cartoon else "shows"
    return (f"{genre} {what}" if genre else what.capitalize()) + {"Kids": " for kids", "Grown-ups": " for grown-ups"}.get(who, "")


def _late(k):
    return {"Kids": -4, "Grown-ups": 2}.get(k[3], 0) + next((late for x, _name, late in GENRES if x == k[0]), 1.5) - k[2] * 0.5


def _habit(title, groups, parts, was=()):
    """Which kind is on in which part of the day, for a channel: [kind], the first at 5 AM. If there are more kinds than parts, it's twice as long, and the
    second half is for the weekend. It's worked out once and then stays (was), as long as there is any. Everything gets its turn if it can, and scary things come late."""
    size = lambda k: (len(groups[k]), k)  # noqa: E731
    old = [k if (k := tuple(x)) in groups else None for x in was]
    if len(old) in (parts, 2 * parts) and None not in old:
        return old
    todo, picked = {_id(u) for x in groups.values() for u in x}, []
    while todo and len(picked) < 2 * parts:  # the one with the most that wasn't on yet
        best = max(groups, key=lambda k: (len(todo & {_id(u) for u in groups[k]}), size(k)))
        picked.append(best)
        todo -= {_id(u) for u in groups[best]}
    many = parts if len(picked) <= parts else 2 * parts
    dice, more = random.Random(f"habit|{title}"), sorted(groups, key=size, reverse=True)[:max(3, len(picked))]
    while len(picked) < many:  # and the big ones more often
        picked += dice.sample(more, len(more))[:many - len(picked)]
    dice.shuffle(picked)
    new = []
    for half in range(0, many, parts):
        some = sorted(picked[half:half + parts], key=_late)
        for i in range(1, parts):  # not the same kind twice in a row, if it can be helped
            j = next((j for j in range(i, parts) if some[j] != some[i - 1]), None)
            if j is not None:
                some.insert(i, some.pop(j))
        new += some
    if len(old) == many:           # (a kind is gone: only its parts change)
        new = [k or n for k, n in zip(old, new)]
    return new


def _parts(start, end, hours):
    """When each part of that day starts, and then its end."""
    day = dt.datetime.fromtimestamp(start).date()
    return [dt.datetime.combine(day + dt.timedelta(days=h < MORNING), dt.time(h)).timestamp() for h in hours] + [end]


class _Line:
    """Hands out what comes next on one channel. mind: {"at": {show: its next episode}, "aired": [movies, the last one at the end], "habit": [...]}, what
    it still knows of the day before. Shows go on where they were, and the movie that has waited the longest comes first."""

    def __init__(self, title, some, mind, long, dice, busy, order=""):
        self.long, self.dice, self.busy, self.order = long, dice, busy, order
        self.at = {int(k): i for k, i in mind.get("at", {}).items()}
        self.aired, self.title, self.was = list(mind.get("aired", [])), title, mind.get("habit", [])
        self.all, self.turn, self.last, self.twice = some, [], None, 0
        self.place = {}  # {show: which of its episodes is next}
        for u in some:
            if not isinstance(u, dict):
                its, i = u[1], self.at.get(u[0]["id"])
                self.place[u[0]["id"]] = next((k for k, e in enumerate(its) if e["id"] == i), None)
                if self.place[u[0]["id"]] is None:
                    self.place[u[0]["id"]] = 0 if order == "order" else dice.randrange(len(its))
        if order == "order":
            self.row = [x for u in some for x in ([u] if isinstance(u, dict) else u[1])]
            i = mind.get("next")
            self.next = next((k for k, x in enumerate(self.row) if [x["kind"], x["id"]] == i), 0)

    def _free(self, x, t):
        """Not on another channel at that moment."""
        k = x["kind"], x["id"]
        return not any(a < t + self.long[k] and t < b for a, b in self.busy.get(k, ()))

    def give(self, units, t, edge):
        """What's on at t, out of these. edge: when the next part of the day starts."""
        if self.order == "order":
            x = self.row[self.next]
            self.next = (self.next + 1) % len(self.row)
            return x
        movies = [u for u in units if isinstance(u, dict)]
        shows = [u for u in units if not isinstance(u, dict)]
        if movies and (not shows or self.dice.random() < len(movies) / len(units)):
            return self._movie(movies, t, edge)
        return self._episode(shows, t)

    def _movie(self, some, t, edge):
        old = {i: k for k, i in enumerate(self.aired)}
        some = sorted(self.dice.sample(some, len(some)), key=lambda m: old.get(m["id"], -1))
        some = [m for m in some if self._free(m, t)] or some
        never = [m for m in some if m["id"] not in old]
        good = [(off, k, m) for k, m in enumerate((never or some[:max(1, len(some) // 2)])[:CHOICE]) if (off := abs(t + self.long["movie", m["id"]] - edge)) <= LANDS]
        m = min(good)[2] if good else some[0]
        self.aired = [i for i in self.aired if i != m["id"]] + [m["id"]]
        self.last = None
        return m

    def _episode(self, some, t):
        ids = {u[0]["id"]: u for u in some}
        next_ = lambda u: u[1][self.place[u[0]["id"]]]  # noqa: E731
        u = ids.get(self.last) if self.twice else None  # two short ones in a row, like they did
        self.twice = 0
        if u is None or not self._free(next_(u), t):
            self.turn = [i for i in self.turn if i in ids]
            if not self.turn:
                self.turn = self.dice.sample(sorted(ids), len(ids))
                if len(ids) > 1 and self.turn[0] == self.last:
                    self.turn.append(self.turn.pop(0))
            i = next((i for i in self.turn if self._free(next_(ids[i]), t)), self.turn[0])
            self.turn.remove(i)
            u = ids[i]
            self.twice = self.long["episode", next_(u)["id"]] <= LONG
        i, e = u[0]["id"], next_(u)
        self.last, self.place[i] = i, (self.place[i] + 1) % len(u[1])
        self.at[i] = u[1][self.place[i]]["id"]
        return e

    def _saw(self, kind, i):
        """That was on already, so go on after it."""
        if self.order == "order":
            k = next((k for k, x in enumerate(self.row) if (x["kind"], x["id"]) == (kind, i)), None)
            self.next = self.next if k is None else (k + 1) % len(self.row)
        elif kind == "movie":
            self.aired = [x for x in self.aired if x != i] + [i]
        else:
            for s, its in (u for u in self.all if not isinstance(u, dict)):
                k = next((k for k, e in enumerate(its) if e["id"] == i), None)
                if k is not None:
                    self.last, self.place[s["id"]] = s["id"], (k + 1) % len(its)
                    self.at[s["id"]] = its[self.place[s["id"]]]["id"]

    def day(self, start, end, done=()):
        """([[from, to, kind, id]], [[from, what kind of things]]) of a whole day. done: what was on already, if it's made again halfway. That stays."""
        only_movies = all(isinstance(u, dict) for u in self.all)
        groups = {} if self.order else kinds(self.all)
        if len(self.all) == 1 or len(groups) < 2:
            groups = {}
        edges = _parts(start, end, MOVIE_PARTS if only_movies else PARTS) if groups else [start, end]
        parts = len(edges) - 1
        self.was = habit = _habit(self.title, groups, parts, self.was) if groups else []
        if len(habit) > parts:
            habit = habit[parts:] if dt.datetime.fromtimestamp(start).weekday() > 4 else habit[:parts]
        t, row, k = start, [list(x) for x in done], 0
        for _a, t, kind, i in row:
            self._saw(kind, i)
        while k + 1 < len(edges) - 1 and row and t + LATE_FOR[only_movies] >= edges[k + 1]:
            k += 1
        names = [[a, kind_name(h)] for a, h in zip(edges, habit)]
        while t < end:
            x = self.give(groups[habit[k]] if groups else self.all, t, edges[k + 1])
            row.append([t, t + self.long[x["kind"], x["id"]], x["kind"], x["id"]])
            t = row[-1][1]
            while k + 1 < len(edges) - 1 and t + LATE_FOR[only_movies] >= edges[k + 1]:
                k += 1
        return row, names

    def mind(self):
        out = {"at": {str(k): i for k, i in self.at.items()}, "aired": self.aired, "habit": [list(k) for k in self.was]}
        if self.order == "order":
            out["next"] = [self.row[self.next]["kind"], self.row[self.next]["id"]]
        return out


def plan(lib, name, start, end, minds=None, kept=None, told=None, done=None):
    """A whole day: {number: [channel name, [[start, end, kind, id]...]]}. minds: {"4": what that channel remembers of the day before}. kept: channels
    that are planned already, so the same thing isn't on in two places at once. told: a dict for ("minds", "parts") of this day, if you want them.
    done: {number: what was on it already}, for a channel you changed halfway."""
    long, out, busy, kept = lengths(lib), {}, {}, kept or {}
    made = {ch["id"]: ch for ch in picks()["made"]}

    def note(row):
        for a, b, kind, i in row:
            busy.setdefault((kind, i), []).append((a, b))
    for _title, row in kept.values():
        note(row)
    some = [c for c in channels(lib) if not (c[0] in kept and kept[c[0]][0] == c[1])]
    for n, title, its in sorted(some, key=lambda c: (len(c[2]), c[0])):  # (who has the least to choose from goes first)
        mind = (minds or {}).get(str(n), {})
        line = _Line(title, its, mind if mind.get("title") == title else {}, long, random.Random(f"{name}|{n}"), busy, made.get(n, {}).get("order", ""))
        row, parts = line.day(start, end, (done or {}).get(n, ()))
        note(row)
        out[n] = [title, row]
        if told is not None:
            told.setdefault("minds", {})[str(n)] = {"title": title, **line.mind()}
            told.setdefault("parts", {})[str(n)] = parts
    return dict(sorted(out.items()))


def _folder():
    return os.path.join(su.HOME, ".cache/jays-tech-station/tv-guide")


def _mind_file():
    return os.path.join(su.HOME, ".cache/jays-tech-station/tv-mind.json")


def _mind():
    """What the channels remember of the last few days: {day: {number: see _Line.mind()}}"""
    try:
        with open(_mind_file()) as f:
            all_ = json.load(f)
        return all_ if isinstance(all_, dict) else {}
    except (OSError, ValueError):
        return {}


def _remember(name, minds):
    """So tomorrow goes on where this day ends."""
    try:
        all_ = _mind()
        all_[name] = {**all_.get(name, {}), **minds}
        os.makedirs(os.path.dirname(_mind_file()), exist_ok=True)
        with open(_mind_file() + ".new", "w") as f:
            json.dump(dict(sorted(all_.items())[-MINDS:]), f)
        os.replace(_mind_file() + ".new", _mind_file())
    except OSError as e:
        print("tv guide:", e)


def _mine():
    """What you chose, as far as it changes what's on."""
    mine = {k: v for k, v in picks().items() if k not in ("numbers", "places", "made")}
    return {"ours": OURS, **mine, "made": {str(ch["id"]): tvmine.print_of(ch) for ch in picks()["made"]}}


def _ruled(rules, n, name):
    """What you said about what's on that channel, from _mine(). Something else means other things belong on it. None if you didn't."""
    return rules.get("made", {}).get(str(n)) if n in tvmine.NUMBERS else rules.get("changed", {}).get(which(n, name))


def rules():
    """To see later if what's on a channel changed: same_rules()."""
    return _mine()


def same_rules(was, n, name):
    return _ruled(was, n, name) == _ruled(_mine(), n, name)


def _so_far(lib, days, now):
    """{number: what was on until now}, of the channels that get another day from here on. What's on now stays on, if it still belongs there."""
    out, there = {}, {n: {(x["kind"], x["id"]) for u in some for x in ([u] if isinstance(u, dict) else u[1])} for n, name, some in channels(lib) if n in days and days[n][0] == name}
    for n in there:
        out[n] = [r for r in days[n][1] if r[1] <= now or r[0] <= now and tuple(r[2:]) in there[n]]
    return out


def _made(lib, name, start, end, kept, done=None):
    """What isn't in that day yet: ({number: [name, what's on]}, {number: what kind of things when})"""
    told, all_ = {}, _mind()
    before = max((d for d in all_ if d < name), default=None)
    new = plan(lib, name, start, end, all_.get(before, {}), kept, told, done)
    if new:
        _remember(name, told["minds"])
    return new, told.get("parts", {})


def _day(lib, t):
    """The plan of that day. Kept once it's made: a new movie, or an episode that turns out longer, would change all that comes after. Other
    channels in TV setup only change those."""
    name, start, end = day_of(t)
    mine, was, parts, gone, done, now = _mine(), {}, {}, {}, {}, time.time()
    path = os.path.join(_folder(), name + ".json")
    try:
        with open(path) as f:
            told = json.load(f)
            picked, parts, gone = told.pop("picks", None), told.pop("parts", {}), told.pop("gone", {})
            kept = {int(n): (title, [(float(a), float(b), k, int(i)) for a, b, k, i in row]) for n, (title, row) in told.items()}
        _kinds[name] = parts
        off = {(x["kind"], x["id"]) for x in lib["movies"] + [e for s in lib["shows"] for e in s["episodes"]] if shock(x)}
        if kept and not any((k, i) in off for _title, row in kept.values() for _a, _b, k, i in row):  # (made before you put it in that folder)
            if picked == mine:
                return kept
            if picked and picked.get("ours") != OURS:  # by a version that did it another way: today is made again, once
                raise ValueError
            old = picked or {}
            was = {n: x for n, x in kept.items() if _ruled(old, n, x[0]) == _ruled(mine, n, x[0])}
            for n, (made, title, row) in gone.items():  # one you switched off and on again has the day it had
                if made == _ruled(mine, int(n), title) and not any((k, i) in off for _a, _b, k, i in row):
                    was.setdefault(int(n), (title, [tuple(x) for x in row]))
            gone = {**gone, **{str(n): [_ruled(old, n, x[0]), *x] for n, x in kept.items()}}
            if start <= now < end:
                done = _so_far(lib, {n: x for n, x in kept.items() if n not in was}, now)
        elif not kept and picked == mine and not channels(lib):  # (you switched them all off)
            return kept
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    there = {n: title for n, title, _some in channels(lib)}
    was = {n: x for n, x in was.items() if there.get(n) == x[0]}
    gone = {n: x for n, x in gone.items() if int(n) not in there}
    new, more = _made(lib, name, start, end, was, done)
    _kinds[name] = {**{n: x for n, x in parts.items() if int(n) in was}, **more}
    new = dict(sorted({**new, **was}.items()))
    tvtoday.pick_yours(name, units(lib))
    tvtoday.pick_holidays(name, on_a_channel(lib))
    _put_on(lib, new, tvtoday.picked(name), start, end, max(t, now) if start <= now < end else t)
    _keep(path, mine, new, t, gone)
    return new


_kinds = {}  # {day: {number: [[from, what kind of things]]}}, of the days we looked at


def kind_of(n, t):
    """What kind of things are on then, on the channel with that number (ours): 'Comedy cartoons'. "" if it's just that channel."""
    some = _kinds.get(day_of(t)[0], {}).get(str(n), [])
    return next((what for a, what in reversed(some) if a <= t), "")


def ours(n):
    """The number of ours for the channel you see on n. The opposite of place()."""
    return next((int(k) for k, v in picks()["places"].items() if v == n), n)


def _keep(path, mine, day, t, gone=None):
    """gone: {number: (its rules, name, what was on)} of the channels that are off now. None: as they are."""
    try:
        os.makedirs(_folder(), exist_ok=True)
        for old in os.listdir(_folder()):
            if old[:10] < day_of(t - 86400)[0]:
                os.remove(os.path.join(_folder(), old))
        if gone is None:
            try:
                with open(path) as f:
                    gone = json.load(f).get("gone", {})
            except (OSError, ValueError, AttributeError):
                gone = {}
        with open(path + ".new", "w") as f:
            json.dump({"picks": mine, "parts": _kinds.get(os.path.basename(path)[:10], {}), "gone": gone, **day}, f)
        os.replace(path + ".new", path)
    except OSError as e:
        print("tv guide:", e)


def welcome(lib, new, t=None):
    """See _welcome()."""
    with _writing:
        return _welcome(lib, new, t)


def mixing():
    """Do new titles get on at any time today? Or else right after what's up next."""
    return bool(su.conf_get("tv_mix_new", False))


def _spots(n, some, come, row, k, end, dice, room):
    """Where in what's still to come today (row[k:]) those new ones go, if you want them mixed in: [before which one]. Never two in the same spot, if
    there's room. In a part of the day that has their kind of thing, if there is one. Episodes of one show stay in order. room: how many seconds they take
    together, so the last one isn't pushed over the end of the day by the others."""
    at = [r[0] for r in row] + [row[-1][1]]
    free = [j for j in range(k, len(at)) if at[j] + room < end] or [j for j in range(k, len(at)) if at[j] < end][:1]
    if not free:
        return [k] * len(come)
    groups, out = kinds(some), []
    for x, s in come:
        its = {kind_name(g) for g, units_ in groups.items() if any(u is x if isinstance(u, dict) else u[0] is s for u in units_)}
        fit = [j for j in free if kind_of(n, row[min(j, len(row) - 1)][0]) in its]
        out.append(dice.choice([j for j in fit if j not in out] or [j for j in free if j not in out] or free))
    for show in {s["id"] for _x, s in come if s}:
        mine = [i for i, (_x, s) in enumerate(come) if s and s["id"] == show]
        for i, j in zip(mine, sorted(out[i] for i in mine)):
            out[i] = j
    return out


def _welcome(lib, new, t):
    """New titles get on today, right after what's coming up next (or somewhere after that, see mixing()): nothing that's on, or lined up, changes. What was
    planned after them moves back.
    new: {(kind, id)}. Returns ([(channel you see, title, when)], {(channel, kind, id, when it was): when it is now})"""
    t = time.time() if t is None else t
    name, start, end = day_of(t)
    day, long, placed, moves, seen = dict(_day(lib, t)), lengths(lib), [], {}, picks()
    fresh = {}
    if any(n not in day for n, _t, _s in channels(lib)):
        fresh, more = _made(lib, name, start, end, day)
        _kinds[name] = {**_kinds.get(name, {}), **more}
    for n, title, some in channels(lib):
        if n not in day:  # these make a channel that wasn't there
            day[n] = fresh[n]
        elif day[n][0] != title:  # another channel has that number from tomorrow on
            continue
        row = [tuple(r) for r in day[n][1]]
        k = min(bisect.bisect_right([r[0] for r in row], t) + 1, len(row))
        later = {r[2:] for r in row[k:]}
        all_ = [x for u in some for x in ([(u, None)] if isinstance(u, dict) else [(e, u[0]) for e in u[1]])]
        come = [(x, s) for x, s in all_ if (x["kind"], x["id"]) in new and (x["kind"], x["id"]) not in later][:FIRST_IN_LINE]
        spots = [k] * len(come)
        if come and mixing():
            spots = _spots(n, some, come, row, k, end, random.Random(f"{name}|{n}|{sorted(new)}"), sum(long[x["kind"], x["id"]] for x, _s in come))
        by, put, many = 0, [], len(placed)  # by: how much later it all is from here on
        for j in range(k, len(row) + 1):
            at = row[j][0] if j < len(row) else row[-1][1]
            for (x, s), spot in zip(come, spots):
                if spot == j and at + by < end:
                    put.append((at + by, at + by + long[x["kind"], x["id"]], x["kind"], x["id"]))
                    placed.append((place(n, seen), called(x, s), at + by))
                    by += long[x["kind"], x["id"]]
            if j < len(row) and at + by < end:
                a, b, kind, i = row[j]
                put.append((a + by, b + by, kind, i))
                if by:
                    moves[place(n, seen), kind, i, a] = a + by
        if len(placed) > many:
            day[n] = (title, row[:k] + put)
    mine = _mine()
    if placed or fresh:
        _keep(os.path.join(_folder(), name + ".json"), mine, day, t)
    name, start, _end = day_of(end + 1)
    if os.path.exists(os.path.join(_folder(), name + ".json")):  # you looked at tomorrow already: a channel that's new has to be there too
        day = dict(_day(lib, start + 1))
        more, parts = _made(lib, name, start, _end, day)
        if more:
            _kinds[name] = {**_kinds.get(name, {}), **parts}
            _keep(os.path.join(_folder(), name + ".json"), mine, {**day, **more}, t)
    return sorted(placed, key=lambda p: p[2]), moves


def on_a_channel(lib):
    """The same as units(), but only what's on one of your channels anyway."""
    there = {id(x) for _n, _t, some in channels(lib) for u in some for x in ([u] if isinstance(u, dict) else u[1])}
    return [u for u in units(lib) if id(u[0]) in there]


def units(lib):
    """[(episode or movie, its show or None)]: everything that can be on."""
    return [(e, s) for s, eps in _playable(lib) for e in eps] + [(m, None) for m in lib["movies"] if plain(m) and not shock(m)]


def _put_on(lib, day, picked, start, end, t):
    """What goes with today (tvtoday.py) gets on a channel it belongs on, close to the time it should. Nothing that's on now, or up next, changes. What it's
    on instead of isn't on then, and the rest moves back a bit. Changes day, and returns like welcome()."""
    long, seen, placed, moves = lengths(lib), picks(), [], {}
    order = {ch["id"] for ch in seen["made"] if ch.get("order")}
    some = [c for c in channels(lib) if c[0] in day and day[c[0]][0] == c[1]]
    there = titles(lib)
    for (kind, i), (_why, hour, *yours) in sorted(picked.items(), key=lambda p: (len(p[1]) < 3, p[1][1], p[0])):
        if (kind, i) not in there:
            continue
        x, show = there[kind, i]
        if shock(x) or not plain(x):
            continue
        at = dt.datetime.combine(dt.datetime.fromtimestamp(start).date() + dt.timedelta(days=hour < MORNING), dt.time(hour)).timestamp()
        if any(r[2:] == (kind, i) and r[0] >= at - EARLY for _title, row in day.values() for r in map(tuple, row)):
            continue
        homes = [c for c in some if any(u is x or not isinstance(u, dict) and any(e is x for e in u[1]) for u in c[2])]
        if not homes and yours:  # you asked for it, so then one it doesn't really belong on
            homes = [c for c in some if isinstance(c[2][0], dict) == (kind == "movie")] or some
        if not homes:
            continue
        busy = lambda n: sum(tuple(r[2:]) in picked for r in day[n][1])  # noqa: E731
        n, title, _its = min(homes, key=lambda c: (c[0] in order, len(c[2]) == 1, c[0] in tvmine.NUMBERS, busy(c[0]), c[0]))
        row = [tuple(r) for r in day[n][1]]
        first = 0 if t <= start else bisect.bisect_right([r[0] for r in row], t) + 1
        if first >= len(row):
            continue
        k = min(range(first, len(row)), key=lambda k: abs(row[k][0] - at))
        begin = row[k][0]
        if begin >= end:
            continue
        over = begin + long[kind, i]
        m = k
        while m + 1 < len(row) and row[m + 1][0] <= over and row[m][2:] not in picked:
            m += 1
        by = over - row[m][0]
        if any(a + by >= end and tuple(what) in picked for a, _b, *what in row[m:]):  # late at night: it would push off something else that goes with today, and that one this one, every time we look
            continue
        rest = []
        for a, b, *what in row[m:]:
            if a + by < end:
                rest.append((a + by, b + by, *what))
                moves[place(n, seen), *what, a] = a + by
        day[n] = (title, [*row[:k], (begin, over, kind, i), *rest])
        placed.append((place(n, seen), called(x, show), begin))
    return sorted(placed, key=lambda p: p[2]), moves


def today(lib, news=None, t=None):
    """What goes with today gets on, also what's in the news since the last time (tvtoday.news, or None). Returns ([(channel you see, title, when)], moves) like welcome()."""
    with _writing:
        t = time.time() if t is None else t
        name, start, end = day_of(t)
        day = dict(_day(lib, t))
        tvtoday.pick_yours(name, units(lib), news)
        tvtoday.pick_holidays(name, on_a_channel(lib))
        if news:
            tvtoday.pick_news(name, on_a_channel(lib), news, tvtoday.people())
        placed, moves = _put_on(lib, day, tvtoday.picked(name), start, end, t)
        if placed:
            _keep(os.path.join(_folder(), name + ".json"), _mine(), day, t)
        return placed, moves


def why(x, t):
    """Why that is on, that day: 'For Christmas', 'In the news: Iran'. "" if it's just its turn."""
    return tvtoday.picked(day_of(t)[0]).get((x["kind"], x["id"]), ("",))[0]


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
    tvtoday.swap(ids)
    for name in su.listdir(_folder()):
        path = os.path.join(_folder(), name)
        try:
            with open(path) as f:
                day = json.load(f)
            new = {n: x if n in ("picks", "parts", "gone") else [x[0], [[a, b, *ids.get((k, i), (k, i))] for a, b, k, i in x[1]]] for n, x in day.items()}
            if new != day:
                with open(path + ".swap", "w") as f:
                    json.dump(new, f)
                os.replace(path + ".swap", path)
        except (OSError, ValueError, TypeError, AttributeError, IndexError) as e:
            print("tv guide:", e)
    for name, day in _mind().items():  # and where the channels were
        try:
            ep = lambda i: ids.get(("episode", i), (0, i))[1]  # noqa: E731
            _remember(name, {n: {**x, "at": {s: ep(i) for s, i in x.get("at", {}).items()}, "aired": [ids.get(("movie", i), (0, i))[1] for i in x.get("aired", [])],
                                 **({"next": [*ids.get(tuple(x["next"]), x["next"])]} if "next" in x else {})} for n, x in day.items()})
        except (TypeError, AttributeError, IndexError) as e:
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
    for n, ours, (name, row) in sorted((place(n, mine), n, x) for n, x in _day(lib, t).items()):
        row = [(a, b, *known[k, i]) for a, b, k, i in row if (k, i) in known]  # (what you deleted leaves a gap)
        if row:
            i = min(max(0, bisect.bisect_right([r[0] for r in row], t) - 1), len(row) - 1)
            if t >= row[i][1] and i + 1 < len(row):
                i += 1
            a, b, x, show = row[i]
            out.append({"kind": "channel", "id": n, "ours": ours, "title": name, "on": x, "show": show, "from": a, "to": b, "row": row, "i": i,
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


class Tape:
    """What you picked yourself, from a poster: a movie, or an episode with the rest of its show behind it. It has a place in it like a tape, so you can go
    look at a channel and come back. The same questions as a Tuner."""

    def __init__(self, x, show=None, at=0.0, came=""):
        """came: the page to go back to when it's over."""
        some = [x]
        if show:
            all_ = [e for e in show["episodes"] if bool(e["season"]) == bool(x["season"]) and plain(e)]  # (the specials aren't in between)
            some = all_ if any(e["id"] == x["id"] for e in all_) else [x]
        self.row, t = [], 0.0
        for e in some:
            self.row.append((t, t + max(60, e["long"]), e, show))
            t = self.row[-1][1]
        self.i, self.at, self.came = next(i for i, r in enumerate(self.row) if r[2]["id"] == x["id"]), at, came

    def now(self):
        """(row, which one, 0, how many seconds in). Not on the GTK thread: it looks if the file is there."""
        x = self.row[self.i][2]
        if not ready(x):
            drive = kodi.outside(x["file"])
            raise kodi.Trouble(f"{os.path.basename(drive)} isn't plugged in, and {x['title']} is on it." if drive and not os.path.isdir(drive) else f"{x['title']} isn't there any more.")
        return self.row, self.i, 0.0, self.at

    def after(self, row, i):
        return next(((row, k) for k in range(i + 1, min(i + 7, len(row))) if ready(row[k][2])), None)

    def earlier(self, row, i):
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
