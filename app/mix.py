"""Shuffling your own way: which songs from your music folder, in what order. A player only knows shuffle on or off, so Tech Station
makes the list itself and hands it over. No GTK in here."""
import os
import random

import albums as al
import ratings
import sysutil as su

FROM = (("all", "All my music"), ("loved", "Songs I love"), ("stars", "Songs with stars"), ("albums", "Whole albums"))
DEFAULTS = {"from": "all", "stars": 3, "count": 50, "favor": True, "skip": True, "spread": True}
FEWEST, MOST = 5, 500
LOVE = 3.0                                                # how much more often a song you love comes up
WEIGHT = {0: 1.0, 1: 0.2, 2: 0.6, 3: 1.3, 4: 2.0, 5: 3.0}  # and by its stars


def options():
    """What you picked, or the usual. Never something the rest can't work with."""
    got = su.conf_get("shuffle", {})
    out = {k: got[k] if isinstance(got, dict) and type(got.get(k)) is type(v) else v for k, v in DEFAULTS.items()}
    if out["from"] not in dict(FROM):
        out["from"] = DEFAULTS["from"]
    out["stars"], out["count"] = max(1, min(ratings.STARS, out["stars"])), max(FEWEST, min(MOST, out["count"]))
    return out


def choose(**what):
    su.conf_set("shuffle", {**options(), **what})


def _said():
    """{file: (love, stars)} for the songs you said something about. Only those with a file: you can't put on the others from here."""
    return {s["file"]: ratings.said(s) for s in ratings.load().values() if isinstance(s, dict) and s.get("file")}


def every(top):
    """Every song in there, also the loose ones that aren't an album."""
    out = []
    for here, dirs, files in os.walk(top):
        dirs[:] = [d for d in dirs if not d.startswith((".", "$")) and d != "System Volume Information"]
        out += [os.path.join(here, f) for f in files if f.lower().endswith(al.SONGS) and not f.startswith(".")]
    return out


def by(song, top):
    """Who it's by, going by your folders: the first one in your music folder. Asking every file would take ages."""
    return os.path.relpath(song, top).split(os.sep)[0] if song.startswith(top.rstrip("/") + "/") else os.path.dirname(song)


def draw(songs, n, weight):
    """n of them by chance. Twice the weight is about twice as likely."""
    return sorted(songs, key=lambda s: random.random() ** (1 / weight(s)), reverse=True)[:n]


def apart(songs, who):
    """The same songs, never two by the same one in a row, as long as that's possible."""
    left, out = {}, []
    for s in songs:
        left.setdefault(who(s), []).append(s)
    while left:
        most, total = max(left, key=lambda k: len(left[k])), sum(map(len, left.values()))
        last = who(out[-1]) if out else None
        if len(left[most]) * 2 > total and most != last:  # so many that they need every other place
            pick = most
        else:
            others = [k for k in left if k != last] or list(left)
            pick = random.choices(others, [len(left[k]) for k in others])[0]
        out.append(left[pick].pop(0))
        if not left[pick]:
            del left[pick]
    return out


def make(top, how=None):
    """The songs to play, in order. Looks through the whole folder, so not on the GTK thread. OSError if the hearts can't be read."""
    how, said = how or options(), _said()
    if how["from"] in ("loved", "stars"):
        songs = [f for f, (love, stars) in said.items() if (love if how["from"] == "loved" else stars >= how["stars"]) and os.path.isfile(f)]
    elif how["from"] == "albums":
        all_, songs = al.scan(top), []
        random.shuffle(all_)
        for a in apart(all_, lambda a: by(a, top)) if how["spread"] else all_:
            if len(songs) >= how["count"]:
                break
            try:
                songs += al.songs(a)  # always all of it, in its own order
            except OSError:  # it went away meanwhile
                pass
        return songs
    else:
        songs = every(top)
    if how["skip"]:
        songs = [s for s in songs if said.get(s, (False, 0))[1] != 1 or said[s][0]]

    def weight(s):
        love, stars = said.get(s, (False, 0))
        return WEIGHT[stars] * (LOVE if love else 1) if how["favor"] else 1
    songs = draw(songs, how["count"], weight)
    return apart(songs, lambda s: by(s, top)) if how["spread"] else songs
