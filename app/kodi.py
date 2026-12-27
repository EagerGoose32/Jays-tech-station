"""Your movies and shows, the way Kodi knows them: what there is, how far you got, and the posters it saved. Only ever reads Kodi's
library. Playing goes through Kodi itself, over its remote control on this PC, so it keeps your place. No GTK in here."""
import json
import math
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import time
import urllib.parse
from contextlib import closing

import sysutil as su

PORT = 9090          # where Kodi listens, for programs on this PC only. On by default
START_UP = 45        # seconds to wait for Kodi to start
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


def where():
    """(userdata folder, how to start Kodi, its video database), or None if you don't have one."""
    for data, start in homes():
        db = newest(os.path.join(data, "Database"), "MyVideos")
        if db:
            return data, start, db
    return None


def stamp():
    """Changes when Kodi wrote something down. None: no Kodi."""
    at = where()
    try:
        return at and (at[2], os.stat(at[2]).st_mtime_ns)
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


def _title(r, kind):
    return {"kind": kind, "id": r["id"], "title": r["title"] or "", "file": r["file"] or "", "plays": r["playCount"] or 0, "last": r["lastPlayed"] or "",
            "at": r["at"] or 0, "of": r["of_"] or 0, "added": r["dateAdded"] or "", "long": r["real"] or _seconds(r["told"]) or r["of_"] or 0}


def _seconds(text):
    """How long the website Kodi asked says it is. Not every title has that."""
    return int(text) if text and str(text).isdigit() else 0


def _networks(text):
    """Who aired it, the way Kodi writes it. Only shows: for a movie Kodi has the film studios there."""
    return [n for n in dict.fromkeys(" ".join(n.split()) for n in (text or "").split(" / ")) if n]


def _genres(text):
    return {g.strip().lower() for g in (text or "").split("/") if g.strip()}


FACTS = """strPath || strFileName AS file, playCount, lastPlayed, dateAdded, resumeTimeInSeconds AS at, totalTimeInSeconds AS of_,
    (SELECT MAX(iVideoDuration) FROM streamdetails s WHERE s.idFile = v.idFile) AS real"""


def _movies(c):
    out = []
    for r in c.execute(f"SELECT idMovie AS id, c00 AS title, premiered, uniqueid_value AS uid, uniqueid_type AS kind, c14 AS genre, c11 AS told, {FACTS} FROM movie_view v"):
        t = _title(r, "movie")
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


def _shows(c):
    episodes = {}
    for r in c.execute(f"SELECT idEpisode AS id, idShow, c00 AS title, CAST(c12 AS INTEGER) AS season, CAST(c13 AS INTEGER) AS episode, c09 AS told, {FACTS} FROM episode_view v"):
        e = _title(r, "episode")
        e.update(show=r["idShow"], season=r["season"] or 0, episode=r["episode"] or 0)
        episodes.setdefault(r["idShow"], []).append(e)
    out = []
    for r in c.execute("SELECT idShow AS id, c00 AS title, c08 AS genre, c14 AS studio FROM tvshow_view"):
        mine = sorted(episodes.get(r["id"], []), key=lambda e: (e["season"], e["episode"], e["id"]))
        if mine:
            out.append({"kind": "show", "id": r["id"], "title": r["title"] or "", "genres": _genres(r["genre"]), "networks": _networks(r["studio"]), "episodes": mine, "next": up_next(mine),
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


def read():
    """{keep, shows, movies, extras}: lists of titles. None if there's no Kodi here, or nothing in it."""
    at = where()
    if at is None:
        return None
    data, _start, db = at
    with closing(_open(db)) as c:
        movies, shows, posters, logos = _movies(c), _shows(c), _posters(c, data), _posters(c, data, ("clearlogo",))
    for t in movies + shows:
        t["poster"], t["logo"] = posters.get((t["kind"], t["id"]), ""), logos.get((t["kind"], t["id"]), "")
    extras, movies = [m for m in movies if m["extra"]], once(m for m in movies if not m["extra"])
    if not movies and not shows:
        return None
    middle = [m for m in movies if far(m)] + [s for s in shows if s["last"] and s["next"]]
    by_name = lambda t: sort_name(t["title"])  # noqa: E731
    return {"keep": sorted(middle, key=lambda t: t["last"], reverse=True), "shows": sorted(shows, key=by_name),
            "movies": sorted(movies, key=by_name), "extras": sorted(extras, key=by_name)}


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
def _dial(wait=5):
    """The only line out of here, and it doesn't leave this PC."""
    return socket.create_connection(("127.0.0.1", PORT), wait)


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


def ask(method, wait=5, **params):
    """Kodi's answer. OSError if it isn't there, Trouble if it says no."""
    with closing(_dial(wait)) as s:
        s.sendall(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode())
        for msg in _messages(s):
            if msg.get("id") == 1:
                if "error" in msg:
                    raise Trouble(f"Kodi said no: {msg['error'].get('message', '?')}")
                return msg.get("result")
    raise OSError("Kodi closed")


def awake():
    try:
        return ask("JSONRPC.Ping", 2) == "pong"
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
    drop_keys()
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
    try:
        ask("Player.Open", 25, item={"movieid" if t["kind"] == "movie" else "episodeid": t["id"]}, options={"resume": not over})
    except OSError:
        raise Trouble(HOW_TO) from None
    return ours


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
