"""The songs you love, and the stars you gave them. Players have no common way to be told, so this is Tech Station's own list, on this
PC only: your music files and your player's own ratings stay as they are. No GTK in here."""
import json
import os
import time

import sysutil as su

STARS = 5
_known = None  # (which file, when it was written, what's in it)


def path():
    return os.path.join(su.FAKE or su.CONF_DIR, "ratings.json")


def key(t):
    """The same song, whichever player it's in and whichever album it's on: who and what, or else the file. "" if it has no name."""
    who, what = (" ".join(t[k].casefold().split()) for k in ("artist", "title"))
    return f"{who}\n{what}" if who and what else t["file"] or what


def _stamp(where):
    try:
        s = os.stat(where)
        return s.st_mtime_ns, s.st_size
    except OSError:
        return None


def load():
    """{key: {title, artist, album, file, love, stars, when}}. Read again only if the file changed."""
    global _known
    where = path()
    now = _stamp(where)
    if _known and _known[:2] == (where, now):
        return _known[2]
    songs = {}
    if now:
        try:
            with open(where, encoding="utf-8") as f:
                songs = json.load(f)
            if not isinstance(songs, dict):
                raise ValueError("not a list of songs")
        except ValueError as e:  # keep it, so the next heart doesn't write over what may be years of them
            print("ratings:", e)
            os.replace(where, where + ".broken")
            songs, now = {}, None
        except OSError as e:
            print("ratings:", e)
            raise
    _known = where, now, songs
    return songs


def said(entry):
    """(do you love it, how many stars) from one line of the list."""
    try:
        return bool(entry.get("love")), max(0, min(STARS, int(entry.get("stars") or 0)))
    except (AttributeError, TypeError, ValueError):
        return False, 0


def of(t):
    """The same, for a song that's playing."""
    try:
        return said(load().get(key(t)) or {})
    except OSError:
        return False, 0


def put(t, love=None, stars=None):
    """Write it down. What you leave out stays. A song without a heart or stars isn't kept. OSError if it can't be written."""
    global _known
    k = key(t)
    if not k:
        return
    songs, was = dict(load()), of(t)
    love, stars = was[0] if love is None else love, was[1] if stars is None else stars
    songs.pop(k, None)
    if love or stars:
        songs[k] = {**{x: t[x] for x in ("title", "artist", "album", "file")}, "love": love, "stars": stars, "when": time.strftime("%Y-%m-%d %H:%M:%S")}
    where = path()
    os.makedirs(os.path.dirname(where), exist_ok=True)
    su.write_private(where, json.dumps(songs, indent=1, ensure_ascii=False))
    _known = where, _stamp(where), songs
