"""The music of the TV's weather channel: the songs that come with the app (music/CREDITS.md), the ones in a folder of yours, or both. Yours are only
read. No windows, no GTK."""
import json
import os
import random
import re

import sysutil as su

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "music")
BY = "Kevin MacLeod"
CREDIT = "Music by Kevin MacLeod (incompetech.com), CC BY 4.0"
OURS = {"airport-lounge": "Airport Lounge", "apero-hour": "Apero Hour", "backbay-lounge": "Backbay Lounge", "bossa-antigua": "Bossa Antigua", "bossabossa": "BossaBossa",
        "cool-vibes": "Cool Vibes", "george-street-shuffle": "George Street Shuffle", "jazz-brunch": "Jazz Brunch", "leopard-print-elevator": "Leopard Print Elevator",
        "local-forecast-slower": "Local Forecast - Slower", "smooth-lovin": "Smooth Lovin", "ultralounge": "Ultralounge"}
WHICH = {"ours": "Jazz that comes with it", "mine": "Your own", "both": "Both", "off": "No music"}
KINDS = (".flac", ".mp3", ".m4a", ".ogg", ".opus", ".oga", ".wav", ".aac", ".wma", ".ape", ".wv", ".aif", ".aiff")
MOST = 20000   # songs. A bigger folder than that, and it doesn't look any further


def which():
    is_ = su.conf_get("tv_weather_music", "ours")
    return is_ if is_ in WHICH else "ours"


def folder():
    is_ = su.conf_get("tv_weather_folder", "")
    return is_ if isinstance(is_, str) else ""


def ours():
    return [p for p in (os.path.join(HERE, f + ".opus") for f in OURS) if os.path.isfile(p)]


def mine():
    """Every song in your folder and the ones in it. Looks at a drive, so not on the GTK thread."""
    out = []
    for at, inside, files in os.walk(folder() or os.devnull):
        inside[:] = [d for d in inside if not d.startswith(".")]
        out += [os.path.join(at, f) for f in files if f.lower().endswith(KINDS) and not f.startswith(".")]
        if len(out) >= MOST:
            break
    return out[:MOST]


def songs():
    """What there is to play now. Your folder is empty, or its drive isn't there: then ours."""
    w = which()
    if w == "off":
        return []
    yours = mine() if w != "ours" else []
    return yours + ours() * (w == "both" or not yours)


def called(path):
    """(title, who it's by). Asks ffprobe about yours, so not on the GTK thread."""
    stem = os.path.splitext(os.path.basename(path))[0]
    if os.path.dirname(path) == HERE:
        return OURS.get(stem, stem), BY
    tags = {}
    _rc, out, _err = su.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=title,artist:stream_tags=title,artist", "-of", "json", path], errors="replace")
    try:
        j = json.loads(out)
        for some in [s.get("tags", {}) for s in j.get("streams", [])] + [j.get("format", {}).get("tags", {})]:
            tags.update({k.lower(): v for k, v in some.items()})
    except ValueError:
        pass  # (no ffprobe, or it's not a song: then its name will do)
    if tags.get("title"):
        return tags["title"], tags.get("artist", "")
    return re.sub(r"^\d{1,3}[\s._-]+", "", stem).replace("_", " ").strip() or stem, tags.get("artist", "")


class Deck:
    """All of them in some order, and only then again."""

    def __init__(self, some=()):
        self.all, self.left, self.last = list(some), [], None

    def fill(self, some):
        """What there is now. The same as before: it goes on where it was."""
        if some != self.all:
            self.all, self.left = some, []

    def next(self):
        if not self.left:
            self.left = random.sample(self.all, len(self.all))
            if len(self.left) > 1 and self.left[-1] == self.last:  # (not twice in a row, where one round ends and the next begins)
                self.left.insert(0, self.left.pop())
        self.last = self.left.pop() if self.left else None
        return self.last
