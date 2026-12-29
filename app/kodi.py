"""Your movies and shows, the way Kodi knows them: what there is, what it's about, how far you got, and the posters it saved. Only ever reads
Kodi's library (and watched.py, for what you watched on the TV here). Playing, and changing something in there (fresh.py), goes through Kodi itself, over its remote control on this PC. No GTK in here."""
import json
import math
import os
import random
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
import urllib.parse
from contextlib import closing

import psutil

import sysutil as su
import watched

PORT = 9090          # where Kodi listens, for programs on this PC only. On by default
START_UP = 45        # seconds to wait for Kodi to start
LATE = 10            # and for one that's open already
QUIET = 3            # seconds nothing plays before we call it over (the next episode may start by itself)
LOOK = 20            # seconds between looks at whether it still plays
DONE = 0.9           # this far in, you've seen it: the rest is credits
# Clips that come with a movie. They sit in a folder of their own, or are called just that
EXTRA = re.compile(r"/(featurettes?|extras?|behind the scenes|deleted scenes|trailers?|bonus|interviews?)/|/(deleted scenes|trailer ?\d*|tv spots)\.\w+$", re.I)
HOW_TO = "Kodi didn't answer. In Kodi: Settings → Services → Control → “Allow remote control from applications on this system”."


class Trouble(Exception):
    """What went wrong, in words you can show."""


# ------------------------------------------------------------------ finding Kodi
def homes():
    """[(its userdata folder, how to start it)]: installed the usual way, or from Flathub."""
    return [(os.path.join(su.HOME, ".kodi/userdata"), ["kodi"]),
            (os.path.join(su.HOME, ".var/app/tv.kodi.Kodi/data/userdata"), ["flatpak", "run", "tv.kodi.Kodi"])]


def newest(folder, name):
    """The database with the highest number: MyVideos121.db is a newer Kodi's than MyVideos119.db. "" if there is none."""
    found = [(int(m[1]), f) for f in su.listdir(folder) if (m := re.fullmatch(name + r"(\d+)\.db", f))]
    return os.path.join(folder, max(found)[1]) if found else ""


def installed():
    """How to start the Kodi you have, or None."""
    if shutil.which("kodi"):
        return ["kodi"]
    apps = ("/var/lib/flatpak/app", os.path.join(su.HOME, ".local/share/flatpak/app"))
    return ["flatpak", "run", "tv.kodi.Kodi"] if shutil.which("flatpak") and any(os.path.isdir(os.path.join(d, "tv.kodi.Kodi")) for d in apps) else None


def where():
    """(userdata folder, how to start Kodi, its video database), or None if you don't have one."""
    for data, start in homes():
        db = newest(os.path.join(data, "Database"), "MyVideos")
        if db:
            return data, start, db
    return None


def stamp():
    """Changes when Kodi wrote something down, or our own TV did. None: no Kodi."""
    at = where()
    try:
        return at and (at[2], os.stat(at[2]).st_mtime_ns, watched.stamp())
    except OSError:
        return None


# ------------------------------------------------------------------ reading
def _open(path):
    c = sqlite3.connect(f"file:{urllib.parse.quote(path)}?mode=ro", uri=True, timeout=1)
    c.row_factory = sqlite3.Row
    return c


def sort_name(title):
    """The Wire goes under W."""
    return re.sub(r"^(the|a|an)\s+(?=\S)", "", title.strip().casefold())


def letter(title):
    c = sort_name(title)[:1].upper()
    return c if c.isalpha() else "#"


def seen(t):
    return bool(t["plays"]) or t["of"] > 0 and t["at"] / t["of"] >= DONE


def far(t):
    """How far you got, 0 to 1. 0 if you're not in the middle of it."""
    return 0 if seen(t) or not t["of"] else t["at"] / t["of"]


def left(t):
    """'1 h 23 min left'"""
    h, m = divmod(math.ceil((t["of"] - t["at"]) / 60), 60)
    return (f"{h} h " if h else "") + (f"{m} min " if m else "") + "left"


def number(e):
    return f"S{e['season']} E{e['episode']}" if e["season"] else f"Special {e['episode']}"


def _title(r, kind, mine):
    """mine: watched.known(), or nothing for what Kodi itself knows."""
    t = {"kind": kind, "id": r["id"], "title": r["title"] or "", "file": r["file"] or "", "plays": r["playCount"] or 0, "last": r["lastPlayed"] or "",
            "about": " ".join((r["plot"] or "").split()), "at": r["at"] or 0, "of": r["of_"] or 0, "added": r["dateAdded"] or "", "long": r["real"] or _seconds(r["told"]) or r["of_"] or 0}
    watched.onto(t, mine)
    return t


def _seconds(text):
    """How long the website Kodi asked says it is. Not every title has that."""
    return int(text) if text and str(text).isdigit() else 0


def _networks(text):
    """Who aired it, the way Kodi writes it. For a movie: the film studios."""
    return [n for n in dict.fromkeys(" ".join(n.split()) for n in (text or "").split(" / ")) if n]


def _genres(text):
    return {g.strip().lower() for g in (text or "").split("/") if g.strip()}


FACTS = """strPath || strFileName AS file, playCount, lastPlayed, dateAdded, resumeTimeInSeconds AS at, totalTimeInSeconds AS of_,
    (SELECT MAX(iVideoDuration) FROM streamdetails s WHERE s.idFile = v.idFile) AS real"""


def _if_there(c, view, **columns):
    """For a SELECT: these columns of Kodi's by a name of ours, or NULL where this Kodi doesn't have them."""
    have = {r[1] for r in c.execute(f"PRAGMA table_info({view})")}
    return ", ".join(f"{col if col in have else 'NULL'} AS {name}" for name, col in columns.items())


def _movies(c, mine=()):
    out = []
    more = _if_there(c, "movie_view", rated="c12", studio="c18", fans="rating")
    for r in c.execute(f"SELECT idMovie AS id, c00 AS title, c01 AS plot, premiered, uniqueid_value AS uid, uniqueid_type AS kind, c14 AS genre, c11 AS told, {more}, {FACTS} FROM movie_view v"):
        t = _title(r, "movie", mine or {})
        t["rated"], t["networks"], t["fans"] = r["rated"] or "", _networks(r["studio"]), r["fans"] or 0  # (its studios)
        t["year"], t["extra"] = (r["premiered"] or "")[:4], bool(EXTRA.search(t["file"]))
        t["genres"] = _genres(r["genre"])
        t["same"] = (r["kind"], r["uid"]) if r["uid"] else (sort_name(t["title"]), t["year"])
        out.append(t)
    return out


def once(movies):
    """Movies you have twice show once: the one you got furthest in, or else the newest."""
    best = {}
    for m in movies:
        old = best.get(m["same"])
        if old is None or (far(m), m["last"], m["added"]) > (far(old), old["last"], old["added"]):
            best[m["same"]] = m
    return list(best.values())


def up_next(episodes):
    """The episode to go on with: the one you're in the middle of, or the one after the last you played, or the first. None after the
    last one. Kodi's own 'watched' marks aren't enough: a remote that stops in the credits leaves none."""
    real = [e for e in episodes if e["season"]] or episodes
    last = max((e for e in real if e["last"]), key=lambda e: e["last"], default=None)
    if last is None:
        return real[0] if real else None
    if not seen(last):
        return last
    after = real[real.index(last) + 1:]
    return after[0] if after else None


def _shows(c, mine=()):
    episodes = {}
    for r in c.execute(f"SELECT idEpisode AS id, idShow, c00 AS title, c01 AS plot, CAST(c12 AS INTEGER) AS season, CAST(c13 AS INTEGER) AS episode, c09 AS told, {FACTS} FROM episode_view v"):
        e = _title(r, "episode", mine or {})
        e.update(show=r["idShow"], season=r["season"] or 0, episode=r["episode"] or 0)
        episodes.setdefault(r["idShow"], []).append(e)
    out = []
    more = _if_there(c, "tvshow_view", rated="c13", since="c05", fans="rating")
    for r in c.execute(f"SELECT idShow AS id, c00 AS title, c01 AS plot, c08 AS genre, c14 AS studio, {more} FROM tvshow_view"):
        mine = sorted(episodes.get(r["id"], []), key=lambda e: (e["season"], e["episode"], e["id"]))
        if mine:
            out.append({"kind": "show", "id": r["id"], "title": r["title"] or "", "about": " ".join((r["plot"] or "").split()),
                        "genres": _genres(r["genre"]), "networks": _networks(r["studio"]), "rated": r["rated"] or "", "year": (r["since"] or "")[:4], "fans": r["fans"] or 0, "episodes": mine, "next": up_next(mine),
                        "last": max(e["last"] for e in mine), "added": max(e["added"] for e in mine)})
    return out


def _posters(c, data, kinds=("thumb", "poster")):
    """{(kind, id): the picture Kodi saved}. The last of those kinds wins."""
    url = {}
    for kind in kinds:
        for r in c.execute("SELECT media_id, media_type, url FROM art WHERE type = ? AND media_type IN ('movie', 'tvshow')", (kind,)):
            url["show" if r["media_type"] == "tvshow" else "movie", r["media_id"]] = r["url"]
    saved, db = {}, newest(os.path.join(data, "Database"), "Textures")
    if db:
        with closing(_open(db)) as t:
            saved = {r["url"]: r["cachedurl"] for r in t.execute("SELECT url, cachedurl FROM texture")}
    out = {}
    for key, u in url.items():
        name = saved.get(u) or ""
        path = os.path.normpath(os.path.join(data, "Thumbnails", name)) if name else u if u.startswith("/") else ""
        if path:
            out[key] = path
    return out


def _lengths():
    return os.path.join(su.HOME, ".cache/jays-tech-station/lengths.json")


def lengths():
    """{file: seconds}, of the videos you replaced with another one of the same name (fresh.py). Kodi only finds out when it plays them."""
    try:
        with open(_lengths(), encoding="utf-8") as f:
            return {str(k): float(v) for k, v in json.load(f).items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def keep_lengths(some):
    os.makedirs(os.path.dirname(_lengths()), exist_ok=True)
    su.write_private(_lengths(), json.dumps(some))


def read():
    """{keep, shows, movies, extras}: lists of titles. None if there's no Kodi here, or nothing in it."""
    at = where()
    if at is None:
        return None
    data, _start, db = at
    with closing(_open(db)) as c:
        mine = watched.known()
        movies, shows, posters, logos = _movies(c, mine), _shows(c, mine), _posters(c, data), _posters(c, data, ("clearlogo",))
    longer = lengths()
    for t in movies + [e for s in shows for e in s["episodes"]] if longer else ():
        t["long"] = longer.get(t["file"], t["long"])
    for t in movies + shows:
        t["poster"], t["logo"] = posters.get((t["kind"], t["id"]), ""), logos.get((t["kind"], t["id"]), "")
    extras, movies = [m for m in movies if m["extra"]], once(m for m in movies if not m["extra"])
    if not movies and not shows:
        return None
    middle = [m for m in movies if far(m)] + [s for s in shows if s["last"] and s["next"]]
    by_name = lambda t: sort_name(t["title"])  # noqa: E731
    return {"keep": sorted(middle, key=lambda t: t["last"], reverse=True), "shows": sorted(shows, key=by_name),
            "movies": sorted(movies, key=by_name), "extras": sorted(extras, key=by_name)}


def people(top=6):
    """{name: [(kind, id)]}: who plays the first few parts in your movies and shows, and who directed the movies."""
    at, out = where(), {}
    if at is None:
        return out
    with closing(_open(at[2])) as c:
        for r in c.execute("SELECT a.name, l.media_type AS kind, l.media_id AS id FROM actor_link l JOIN actor a USING (actor_id) WHERE l.media_type IN ('movie', 'tvshow') AND l.cast_order < ? "
                           "UNION SELECT a.name, l.media_type, l.media_id FROM director_link l JOIN actor a USING (actor_id) WHERE l.media_type = 'movie'", (top,)):
            out.setdefault(r["name"], []).append(("show" if r["kind"] == "tvshow" else "movie", r["id"]))
    return out


def folders():
    """The folders Kodi looks for movies and shows in, as far as they're on this PC or on a drive plugged into it."""
    at = where()
    if at is None:
        return []
    with closing(_open(at[2])) as c:
        some = sorted(r["strPath"].rstrip("/") for r in c.execute("SELECT strPath FROM path WHERE strContent IN ('movies', 'tvshows') AND strPath LIKE '/%' "
                                                                  "AND COALESCE(exclude, 0) = 0"))
    return [f for f in some if f and not any(f.startswith(o + "/") for o in some)]


def everything():
    """(movies, shows) with nothing left out: also what you have twice. And the way Kodi has it, without our own places."""
    at = where()
    if at is None:
        return [], []
    with closing(_open(at[2])) as c:
        return _movies(c), _shows(c)


def plays(t):
    """What starts when you press it: a show plays its next episode, a TV channel has something on."""
    return t["on"] if t["kind"] == "channel" else (t["next"] or t["episodes"][0]) if t["kind"] == "show" else t


def latest(show):
    """The episode you played last, or None."""
    return max((e for e in show["episodes"] if e["last"]), key=lambda e: e["last"], default=None)


def line(t):
    """Under a poster in Keep watching: 'S4 E3 · 18 min left'"""
    p = plays(t)
    return " · ".join(x for x in (number(p) if p["kind"] == "episode" else "", left(p) if far(p) else "up next") if x)


def told(t, next_=False):
    """(what it's called, what it's about). next_: for a show, the episode that's next, if there's something about that one."""
    e = plays(t) if t["kind"] in ("show", "channel") else t
    show = t if t["kind"] == "show" else t.get("show") if t["kind"] == "channel" else None
    if e["kind"] == "episode" and (next_ or t["kind"] == "channel") and e["about"]:
        return f"{show['title']} · {number(e)} · {e['title']}" if show else f"{number(e)} · {e['title']}", e["about"]
    if show:
        return show["title"], show["about"]
    return (f"{number(e)} · {e['title']}" if e["kind"] == "episode" else e["title"] + (f" ({e['year']})" if e.get("year") else "")), e["about"]


def outside(path):
    """The drive it's on, if that's one you can unplug: /media/you/Movies"""
    parts = path.split("/")
    n = 4 if path.startswith("/media/") else 5 if path.startswith("/run/media/") else 3 if path.startswith("/mnt/") else 0
    return "/".join(parts[:n]) if n and len(parts) > n else ""


def unplugged(lib):
    """The drives your library is on that aren't there now. (Doesn't wake one that's asleep.)"""
    files = [m["file"] for m in lib["movies"] + lib["extras"]] + [e["file"] for s in lib["shows"] for e in s["episodes"]]
    return {d for d in {outside(f) for f in files} if d and not os.path.isdir(d)}


# ------------------------------------------------------------------ talking to Kodi. Nothing here on the GTK thread
def _dial(wait=5, port=None):
    """The only line out of here, and it doesn't leave this PC. port: of the hidden one."""
    return socket.create_connection(("127.0.0.1", port or PORT), wait)


class Line:
    """What comes in from Kodi. It sends its messages back to back, with nothing in between."""

    def __init__(self, s):
        self.s, self.text, self.coming, self.dec = s, "", b"", json.JSONDecoder()

    def hear(self):
        """The next messages, maybe none yet. None if Kodi closed. After a timeout you can go on listening: what was half in stays."""
        got = self.s.recv(65536)
        if not got:
            return None
        self.coming += got
        try:
            self.text += self.coming.decode()
        except UnicodeDecodeError:  # stopped halfway through a letter
            return []
        self.coming, out = b"", []
        while self.text:
            try:
                msg, n = self.dec.raw_decode(self.text)
            except ValueError:
                break
            self.text = self.text[n:].lstrip()
            out.append(msg)
        return out


def _messages(s):
    """One by one. Ends when Kodi closes."""
    line = Line(s)
    while (some := line.hear()) is not None:
        yield from some


def ask(method, wait=5, port=None, **params):
    """Kodi's answer. OSError if it isn't there, Trouble if it says no."""
    with closing(_dial(wait, port)) as s:
        s.sendall(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode())
        for msg in _messages(s):
            if msg.get("id") == 1:
                if "error" in msg:
                    raise Trouble(f"Kodi said no: {msg['error'].get('message', '?')}")
                return msg.get("result")
    raise OSError("Kodi closed")


def awake(port=None):
    try:
        return ask("JSONRPC.Ping", 2, port) == "pong"
    except (OSError, Trouble):
        return False


def _start(command):
    if not shutil.which(command[0]):
        raise Trouble("Kodi isn't installed any more. Your list of movies is still here.")
    p = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    end = time.monotonic() + START_UP
    while time.monotonic() < end:
        if awake():
            return p
        if p.poll() not in (None, 0):
            raise Trouble("Kodi stopped right after it started.")
        time.sleep(0.4)
    raise Trouble(HOW_TO)


def fill_screen():
    """The Kodi that's open now over the whole screen. It remembers when you last had it in a small window, and movies stay in there too.
    Kodi only has a key that switches between the two, so look first. If it won't, you still get your movie."""
    try:
        if not ask("XBMC.GetInfoBooleans", booleans=["System.IsFullscreen"])["System.IsFullscreen"]:
            ask("Input.ExecuteAction", action="togglefullscreen")
    except (OSError, Trouble, KeyError, TypeError) as e:
        print("kodi, full screen:", e)


def there(t):
    """Trouble if its file isn't there now."""
    f = t["file"]
    if f.startswith("/") and not os.path.exists(f):
        raise Trouble(f"{os.path.basename(outside(f))} isn't plugged in." if outside(f) and not os.path.isdir(outside(f)) else
                      f"{t['title']} isn't where Kodi last saw it.")


def keymap():
    """Where the TV's own buttons go for a moment (tv.py), so Kodi can read them."""
    at = where()
    return os.path.join(at[0], "keymaps", "tech-station-tv.xml") if at else ""


def drop_keys():
    """Kodi has read them, or Tech Station never got to it last time: the file goes."""
    try:
        os.remove(keymap())
    except OSError:
        pass


def wake(full=True):
    """Kodi, open and (full) over the whole screen. Returns the one we started, or None if it was open already."""
    at = where()
    if at is None:
        raise Trouble("Kodi's library is gone.")
    with GATE:
        hidden = Hidden.now
        if hidden:  # or your movie would play where nobody can see it
            hidden.close()
        mend()
        drop_keys()
        if running() and not awake():  # just started, or it can't be told anything. A second one next to it helps nobody
            end = time.monotonic() + LATE
            while not awake():
                if time.monotonic() > end:
                    raise Trouble("Kodi is open, but it doesn't answer. Close it and try again.")
                time.sleep(0.5)
        if not awake():
            return _start(at[1] + ["-fs"] * full)  # full screen from the first moment, whatever it was last time
    if full:
        fill_screen()
    return None


def play(t, over=False, full=True):
    """Play a movie or an episode, from where you stopped or (over) from the start, and (full) over the whole screen. Returns the Kodi we
    started for it, or None if it was open already."""
    there(t)
    ours = wake(full)
    here = t.get("here") and far(t)  # you were last in it on the TV, so Kodi doesn't know. (As a share it wants a number with a point)
    try:
        ask("Player.Open", 25, item={"movieid" if t["kind"] == "movie" else "episodeid": t["id"]},
            options={"resume": False if over or t.get("here") and not here else round(here * 100, 3) + 0.0001 if here else True})
    except OSError:
        raise Trouble(HOW_TO) from None
    return ours


# ------------------------------------------------------------------ a Kodi you don't see, to bring the library up to date (fresh.py)
GATE = threading.Lock()  # one at a time decides if a Kodi has to be started
BUTTONS = ("a", "b", "x", "y", "start", "back", "guide", "up", "down", "left", "right", "leftthumb", "rightthumb", "lefttrigger", "righttrigger", "leftbumper", "rightbumper")


SHUT = ("services.webserver", "services.upnp", "services.airplay", "services.zeroconf", "videolibrary.updateonstartup", "musiclibrary.updateonstartup")
OURS = ("<advancedsettings version=\"1.0\"><jsonrpc><tcpport>{port}</tcpport></jsonrpc><setting id=\"services.esenabled\">true</setting>" + "".join(  # (without
    # that one it doesn't listen to us)
    f'<setting id="{x}">false</setting>' for x in SHUT) + "</advancedsettings>")


LEFT = re.compile(r"--settings=(/.*/tech-station-kodi-[^/]+)/ours\.xml")  # how we know one of ours


def _spare(data):
    """Your Kodi settings from before the hidden one opened. Only there while it's open, or if it never got to put them back."""
    return os.path.join(data, "guisettings.xml.tech-station")


def leftovers():
    """Hidden Kodis whose Tech Station is gone: an update stops it halfway. [(process, its folder in /tmp)]"""
    out = []
    for p in psutil.process_iter(["cmdline"]):
        ours = next((m[1] for m in (LEFT.fullmatch(x) for x in p.info["cmdline"] or ()) if m), None)
        try:
            if ours and p.uids().real == os.getuid() and not any("techstation.py" in x for up in p.parents() for x in up.cmdline()):
                out.append((p, ours))
        except psutil.Error:  # (gone by itself meanwhile)
            pass
    return out


def sweep():
    """Close those. Nobody can see them, they keep the PC busy, and as long as there's one it looks like Kodi is open. Hold GATE."""
    left = leftovers()
    for how in ("terminate", "kill"):
        for p, _dir in left:
            try:
                getattr(p, how)()
            except psutil.Error:
                pass
        if not psutil.wait_procs([p for p, _dir in left], timeout=5)[1]:
            break
    for d in {d for _p, d in left}:
        shutil.rmtree(d, ignore_errors=True)


def mend():
    """If the PC or Tech Station went off while the hidden Kodi was open, that one goes, and what we had switched off in there can still be off. Only that
    goes back: you may have changed other things since. (With a Kodi open there's no use, it writes its own when it closes.)"""
    sweep()
    at = where()
    if at is None or not os.path.exists(_spare(at[0])) or running():
        return
    drop_keys()
    file = os.path.join(at[0], "guisettings.xml")
    try:
        with open(_spare(at[0]), encoding="utf-8") as f:
            old = f.read()
        with open(file, encoding="utf-8") as f:
            now = new = f.read()
        for x in (*SHUT, "services.esenabled"):
            one = re.compile(rf'<setting id="{re.escape(x)}"[^>]*?(?:/>|>[^<]*</setting>)')
            was = one.search(old)
            if was:
                new = one.sub(lambda _m, was=was: was[0], new)
        if new != now:
            with open(file + ".new", "w", encoding="utf-8") as f:
                f.write(new)
            os.replace(file + ".new", file)
        os.remove(_spare(at[0]))
    except (OSError, ValueError) as e:
        print("kodi's settings:", e)


def running(but=None):
    """Is there a Kodi open, whoever opened it? but: not counting that one and what it started. Two at once both write in the same library."""
    ours = set()
    if but is not None:
        try:
            p = psutil.Process(but)
            ours = {but, *(c.pid for c in p.children(recursive=True))}
        except psutil.Error:
            pass
    return any(re.fullmatch(r"kodi([.-](bin|x11|wayland|gbm))*", p.info["name"] or "") and p.pid not in ours and p.info["status"] != psutil.STATUS_ZOMBIE
               for p in psutil.process_iter(["name", "status"]))


def _deaf():
    """Buttons that do nothing. A controller is heard by every program that listens, also by a Kodi you can't see."""
    keys = "".join(f"<{b}>noop</{b}>" for b in BUTTONS) + "".join(f'<{b} holdtime="500">noop</{b}>' for b in ("a", "b"))
    keys += "".join(f'<{s} direction="{d}">noop</{s}>' for s in ("leftstick", "rightstick") for d in ("up", "down", "left", "right"))
    return "<keymap>" + "".join(f'<{w}><joystick profile="game.controller.default">{keys}</joystick></{w}>' for w in ("global", "Home")) + "</keymap>"


class Hidden:
    """Kodi on a screen that isn't there (Xvfb): no window, no sound, deaf to the controller, and your Kodi settings stay the way they are. It
    listens on a port of its own: if you open Kodi meanwhile, yours gets the usual one.
    Start it on a thread that lives as long as it does: the screen goes when that thread does, and Kodi with it."""
    now = None

    def __init__(self):
        """Trouble if it can't. Hold GATE."""
        at = where()
        if at is None or not shutil.which(at[1][0]):
            raise Trouble("Kodi isn't installed.")
        if not shutil.which("Xvfb") or not shutil.which("xauth"):
            raise Trouble("One small thing is missing: the hidden screen. Get it in Settings → Tools.")
        mend()
        self.screen = self.kodi = None
        self.closed = self.leave = False
        self.spare = _spare(at[0])
        self.port = random.randrange(20000, 32000)
        self._shut = threading.Lock()
        self.set = os.path.join(at[0], "guisettings.xml")
        self.was = self._settings()
        self.tmp = tempfile.mkdtemp(prefix="tech-station-kodi-", dir=self._place(at[1]))
        Hidden.now = self
        try:
            if self.was is not None:
                with open(self.spare, "wb") as f:
                    f.write(self.was)
            self._open(at[1])
        except BaseException as e:
            self.close()
            if isinstance(e, OSError):
                raise Trouble(f"Couldn't start Kodi: {e.strerror}") from None
            raise

    @staticmethod
    def _place(start):
        """One from Flathub can't see /tmp."""
        cache = os.path.join(su.HOME, ".var/app/tv.kodi.Kodi/cache")
        return cache if start[0] == "flatpak" and os.path.isdir(cache) else None

    def _settings(self):
        try:
            with open(self.set, "rb") as f:
                return f.read()
        except OSError:
            return None

    def _open(self, start):
        key, pass_ = os.path.join(self.tmp, "key"), os.urandom(16).hex()  # (or anyone else on this PC could look at that screen)
        su.run(["xauth", "-f", key, "add", ":0", ".", pass_])
        r, w = os.pipe()
        try:
            self.screen = subprocess.Popen((["setpriv", "--pdeathsig", "KILL"] if shutil.which("setpriv") else []) +
                                           ["Xvfb", "-displayfd", str(w), "-screen", "0", "1280x720x24", "-nolisten", "tcp", "-auth", key],
                                           pass_fds=(w,), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        finally:
            os.close(w)
        with open(r, "rb") as f:
            n = f.readline().decode().strip()  # (it writes that down once it's ready, or nothing if it couldn't)
        if not n:
            raise Trouble("Couldn't make a screen for Kodi to hide on.")
        su.run(["xauth", "-f", key, "add", f":{n}", ".", pass_])
        quiet = os.path.join(self.tmp, "quiet")
        with open(quiet, "w") as f:
            f.write("pcm.!default { type null }\nctl.!default { type null }\n")
        with open(os.path.join(self.tmp, "ours.xml"), "w") as f:
            f.write(OURS.format(port=self.port))
        env = {k: v for k, v in os.environ.items() if k != "WAYLAND_DISPLAY" and not k.startswith("__NV")}
        env.update(DISPLAY=f":{n}", XAUTHORITY=key, LIBGL_ALWAYS_SOFTWARE="1", __GLX_VENDOR_LIBRARY_NAME="mesa", KODI_AE_SINK="ALSA", ALSA_CONFIG_PATH=quiet, PULSE_SERVER="unix:/nonexistent")
        try:
            os.makedirs(os.path.dirname(keymap()), exist_ok=True)
            with open(keymap(), "w") as f:
                f.write(_deaf())
        except OSError as e:
            raise Trouble(f"Couldn't write in Kodi's folder: {e.strerror}") from None
        gentle = ["nice", "-n", "15"] + ["ionice", "-c", "3"] * bool(shutil.which("ionice"))
        self.kodi = subprocess.Popen(gentle + start + ["--windowing=x11", "--settings=" + os.path.join(self.tmp, "ours.xml")], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
        end = time.monotonic() + START_UP
        while not awake(self.port):
            if self.leave:
                raise Trouble("Tech Station is closing.")
            if self.kodi.poll() is not None or time.monotonic() > end:
                raise Trouble(HOW_TO)
            time.sleep(0.3)
        drop_keys()  # it has read them, and the next Kodi is one you want to use

    def close(self):
        """Gone, and everything the way it was. Fine to call twice, and from another thread."""
        with self._shut:
            if self.closed:
                return
            self.closed = True
            for n in range(5 if self.kodi else 0):
                try:
                    ask("Application.Quit", port=self.port)  # (it doesn't hear that while it's still starting, so more than once)
                except (OSError, Trouble):  # not even that far yet, or on its way out
                    if n in (0, 3) and self.kodi.poll() is None:
                        try:
                            os.killpg(self.kodi.pid, signal.SIGTERM)
                        except OSError:
                            pass
                try:
                    self.kodi.wait(4)
                    break
                except subprocess.TimeoutExpired:
                    pass
            for p in (self.kodi, self.screen):
                if p and p.poll() is None:
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except OSError:
                        pass
                    p.wait()
            drop_keys()
            if self.kodi and self.was is not None and self._settings() not in (None, self.was):  # it writes down the size of its screen, and that it has no sound
                try:
                    with open(self.set + ".new", "wb") as f:
                        f.write(self.was)
                    os.replace(self.set + ".new", self.set)
                except OSError as e:
                    print("kodi's settings:", e)
            if self._settings() == self.was:  # (or mend() has another go)
                try:
                    os.remove(self.spare)
                except OSError:
                    pass
            self.kodi = self.screen = None
            if Hidden.now is self:
                Hidden.now = None
            shutil.rmtree(self.tmp, ignore_errors=True)


def wait_till_over():
    """Returns once nothing has played for a moment, or Kodi is closed. Also looks by itself now and then: a video that never started
    doesn't say that it stopped."""
    try:
        while True:
            with closing(_dial()) as s:
                s.settimeout(LOOK)
                try:
                    for msg in _messages(s):
                        if msg.get("method") == "Player.OnStop":
                            break
                    else:
                        return  # Kodi is gone
                except TimeoutError:
                    pass
            if not ask("Player.GetActivePlayers"):
                time.sleep(QUIET)
                if not ask("Player.GetActivePlayers"):
                    return
    except (OSError, Trouble):
        pass


def close(p):
    """Close the Kodi we started, and wait until it's gone."""
    try:
        ask("Application.Quit")
    except (OSError, Trouble):
        pass
    try:
        p.wait(20)
    except subprocess.TimeoutExpired:
        print("kodi: still closing")
