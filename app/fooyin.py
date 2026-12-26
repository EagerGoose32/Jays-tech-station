"""Fooyin's own play modes. It has six, but tells other programs about four: “Random” and “Repeat album” look like off to them. So this
adds what it writes in its settings file and what we asked for ourselves, and sets them with Fooyin's own commands (from 0.13 on).
No GTK in here."""
import os
import re
import shutil
import threading
import time

import sysutil as su

REPEAT, REPEAT_ALBUM, REPEAT_SONG, ALBUMS, TRACKS, RANDOM = (1 << n for n in range(6))  # the way it counts them itself
KINDS = {"tracks": TRACKS, "albums": ALBUMS, "random": RANDOM}
LOOPS = {"Playlist": REPEAT, "Album": REPEAT_ALBUM, "Track": REPEAT_SONG}
COMMANDS = {"None": "off", "Playlist": "playlist", "Album": "album", "Track": "track"}
FROM = (0, 13)  # the first one with commands for this
OURS = 1        # seconds: what it says right after we changed something is about that

_lock = threading.RLock()
_mode, _since = 0, 0.0   # what we think it's on, and since when we know better than its file
_unsure = False          # shuffle went off, or over to Random. It doesn't say which
_quiet = 0.0             # until then, it's only answering us
_owner = None            # its address on the bus
_able = None             # does it have the commands? None: not asked yet


def mine(name):
    return name.lower().split(".")[3:4] == ["fooyin"]


def files():
    return [os.path.join(su.HOME, ".config/fooyin/fooyin.conf"), os.path.join(su.HOME, ".var/app/org.fooyin.fooyin/config/fooyin/fooyin.conf")]


def saved():
    """(mode, when it was written) from its settings file, or None. It writes there when it closes, and every five minutes if something
    changed."""
    best = None
    for path in files():
        try:
            when = os.stat(path).st_mtime
            with open(path, encoding="utf-8", errors="replace") as f:
                part = re.search(r"^\[Player\]$(.*?)(?=^\[|\Z)", f.read(), re.M | re.S)
        except OSError:
            continue
        m = part and re.search(r"^PlayMode=(\d+)$", part[1], re.M)
        if m and (best is None or when > best[1]):
            best = int(m[1]), when
    return best


def _with(base, shuffle, loop):
    """What it's on: what it told, and from base what it doesn't tell."""
    out = (base & (TRACKS | ALBUMS) or TRACKS) if shuffle else base & RANDOM
    return out | (LOOPS[loop] if loop in LOOPS else base & REPEAT_ALBUM)


def heard(sender, said):
    """It says its mode changed. If nothing you can see did, it's one of the two it doesn't tell."""
    global _mode, _since, _unsure
    with _lock:
        if sender != _owner or not isinstance(said.get("Shuffle"), bool) or time.time() < _quiet:
            return
        was_on = bool(_mode & (TRACKS | ALBUMS))
        was_loop = next((k for k in ("Playlist", "Track") if _mode & LOOPS[k]), "None")
        shuffle, loop = said["Shuffle"], said.get("LoopStatus", was_loop)
        base = _mode
        if shuffle:
            _unsure = False
        elif was_on:
            _unsure = True
        if (shuffle, loop) == (was_on, was_loop) and not _unsure:
            base ^= REPEAT_ALBUM if base & REPEAT_ALBUM else TRACKS | ALBUMS if shuffle else RANDOM
        _mode, _since = _with(base, shuffle, loop), time.time()


def complete(p, owner=None):
    """Adds to a player from players.py what it left out: the real shuffle and loop, which kind, and what the loop button can do."""
    global _mode, _unsure, _owner
    if p["shuffle"] is None or p["loop"] is None:
        return p
    able, file = modern(), saved()
    with _lock:
        _owner = owner or _owner
        if file and file[1] > _since:
            _mode, _unsure = file[0], False
        _mode = _with(_mode, p["shuffle"], p["loop"])
        kind = next((k for k in ("random", "albums", "tracks") if _mode & KINDS[k]), "")
        p.update(shuffle=bool(kind), kind=kind, unsure=_unsure and not kind, loop=next((k for k in LOOPS if _mode & LOOPS[k]), "None"))
        if able:
            p["loops"] = tuple(COMMANDS)
    return p


# ------------------------------------------------------------------ changing it. Not on the GTK thread
def command():
    return ["fooyin"] if shutil.which("fooyin") else ["flatpak", "run", "org.fooyin.fooyin"] if os.path.exists(files()[1]) else None


def modern():
    """Does it have the commands? Asked once."""
    global _able
    if _able is None:
        cmd = command()
        m = re.search(r"(\d+)\.(\d+)", su.run([*cmd, "--version"], timeout=6)[1]) if cmd else None
        _able = bool(m) and (int(m[1]), int(m[2])) >= FROM
    return _able


def able():
    """The same, without asking: for windows."""
    return bool(_able)


def choose(kind=None, loop=None):
    """kind: "tracks", "albums", "random" or "" for off. True if that worked."""
    global _mode, _since, _quiet, _unsure
    if not modern():
        return False
    args = (["--shuffle", kind or "off"] if kind is not None else []) + (["--repeat", COMMANDS[loop]] if loop else [])
    with _lock:
        old = _mode, _since, _quiet, _unsure
        if kind is not None:
            _mode, _unsure = _mode & ~(TRACKS | ALBUMS | RANDOM) | KINDS.get(kind, 0), False
        if loop:
            _mode = _mode & ~(REPEAT | REPEAT_ALBUM | REPEAT_SONG) | LOOPS.get(loop, 0)
        _since, _quiet = time.time(), time.time() + OURS
    if su.run([*command(), *args], timeout=6)[0] == 0:
        return True
    with _lock:
        _mode, _since, _quiet, _unsure = old
    return False


def switch_kind(kind):
    """Another kind of shuffle. Only if it's shuffling now."""
    if _mode & (TRACKS | ALBUMS | RANDOM):
        choose(kind=kind)
