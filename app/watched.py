"""How far you are in what you watch on the TV. Kodi keeps that for what it plays itself; this is the same for what our own TV plays, in a file of ours, and
kodi.py goes by whichever of the two is newer. Never in Kodi's library, never online. No GTK in here."""
import json
import os
import threading
import time

import sysutil as su

SHORT = 60      # seconds: a look at the beginning isn't watching, so that changes nothing
CREDITS = 90    # seconds before the end, or this far in, and you've seen it
DONE = 0.9      # (the same as in kodi.py)
MOST = 3000     # so many files, and then the oldest go
_lock = threading.Lock()


def _file():
    return os.path.join(su.HOME, ".config/jays-tech-station/watched.json")


def stamp():
    """Changes when we wrote something down."""
    try:
        return os.stat(_file()).st_mtime_ns
    except OSError:
        return 0


def known():
    """{file: {"at": seconds, "of": how long it is, "last": when, the way Kodi writes it}}"""
    try:
        with open(_file(), encoding="utf-8") as f:
            return {str(k): {"at": float(v["at"]), "of": float(v["of"]), "last": str(v["last"])} for k, v in json.load(f).items()}
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return {}


def _write(some):
    some = dict(sorted(some.items(), key=lambda x: x[1]["last"])[-MOST:])
    try:
        os.makedirs(os.path.dirname(_file()), exist_ok=True)
        su.write_private(_file(), json.dumps(some, ensure_ascii=False))
    except OSError as e:  # (a full disk doesn't stop the movie)
        print("watched:", e)


def over(at, of):
    """Is that the end of it? The rest is credits."""
    return of > 0 and (at >= of * DONE or of > 10 * CREDITS and at >= of - CREDITS)


def keep(file, at, of):
    """You're that far in. The end counts as all of it."""
    if of <= 0 or at < SHORT and not over(at, of):
        return
    with _lock:
        _write({**known(), file: {"at": round(of if over(at, of) else at, 1), "of": round(of, 1), "last": time.strftime("%Y-%m-%d %H:%M:%S")}})


def moved(old, new):
    """The same video has another name now (fresh.py)."""
    with _lock:
        some = known()
        mine = some.pop(old, None)
        if mine:
            if mine["last"] > some.get(new, {"last": ""})["last"]:
                some[new] = mine
            _write(some)


def onto(t, mine):
    """Our place, for a title of kodi.py's, if it's newer than Kodi's. mine: known()."""
    p = mine.get(t["file"])
    if p and p["last"] > t["last"]:
        t.update(at=p["at"], of=p["of"], last=p["last"], here=True)  # (here: so Kodi has to be told where to start)
        if not over(p["at"], p["of"]):
            t["plays"] = 0  # you've seen it before, and you're in the middle of it again
