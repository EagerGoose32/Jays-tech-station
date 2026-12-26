"""Albums from your own music folder, for the shelf on Home: finding them, their names and covers, and playing one. Everything stays
on this PC, and nothing is written down about what you play. No windows in here."""
import os
import random
import re
import stat
import struct

from gi.repository import Gio, GLib

import players as pl
import shelf
import sysutil as su

SONGS = (".flac", ".mp3", ".m4a", ".ogg", ".opus", ".oga", ".wav", ".aac", ".wma", ".aiff", ".aif", ".ape", ".wv", ".alac")
FEWEST, MOST = 2, 120     # songs in a folder that still looks like one album
DISC = re.compile(r"(cd|dis[ck]|disque|disco)\s*[-_.#]?\s*\d{1,2}\b", re.I)  # "CD1" belongs to the album it's in
FRONTS = ("cover", "folder", "front", "albumart", "album")
PICTURES = (".jpg", ".jpeg", ".png", ".webp")
TAG = 24 * 2**20          # bytes of names and cover we'll read from one song
TYPES = ("audio/flac", "audio/mpeg")


# ------------------------------------------------------------------ finding them
def folder():
    return su.conf_get("music_dir") or GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_MUSIC) or os.path.join(su.HOME, "Music")


def scan(top):
    """The folders in there that look like an album. Only their paths, so a big collection stays small in memory."""
    found = {}
    for here, dirs, files in os.walk(top):
        dirs[:] = [d for d in dirs if not d.startswith((".", "$")) and d != "System Volume Information"]
        n = sum(f.lower().endswith(SONGS) and not f.startswith(".") for f in files)
        if n:
            home = os.path.dirname(here) if here != top and DISC.match(os.path.basename(here)) else here
            found[home] = found.get(home, 0) + n
    return sorted(p for p, n in found.items() if FEWEST <= n <= MOST)


def _natural(name):
    """So track 10 comes after track 9."""
    return [(0, int(x), "") if x.isdecimal() else (1, 0, x.lower()) for x in re.split(r"(\d+)", name) if x]


def songs(album):
    """Its songs, in order, disc after disc."""
    out = []

    def add(where):
        names = [f for f in os.listdir(where) if f.lower().endswith(SONGS) and not f.startswith(".")]
        out.extend(os.path.join(where, f) for f in sorted(names, key=_natural))
    add(album)
    for d in sorted((d for d in os.listdir(album) if DISC.match(d)), key=_natural):
        if os.path.isdir(os.path.join(album, d)):
            add(os.path.join(album, d))
    return out


# ------------------------------------------------------------------ what a song says about itself
def _syncsafe(b):
    return (b[0] & 127) << 21 | (b[1] & 127) << 14 | (b[2] & 127) << 7 | b[3] & 127


def _text(b):
    if not b:
        return ""
    kind = {0: "latin-1", 1: "utf-16", 2: "utf-16-be", 3: "utf-8"}.get(b[0], "latin-1")
    return b[1:].decode(kind, "replace").split("\0")[0].strip()


def _id3(f):
    """MP3: (names, picture)."""
    head = f.read(10)
    if len(head) < 10 or head[:3] != b"ID3":
        return {}, None
    ver, flags, size = head[3], head[5], _syncsafe(head[6:10])
    data = f.read(min(size, TAG))
    if flags & 0x80 and ver < 4:
        data = data.replace(b"\xff\x00", b"\xff")
    at, short = 0, ver == 2
    if flags & 0x40 and not short and len(data) >= 4:
        at = _syncsafe(data[:4]) if ver == 4 else struct.unpack(">I", data[:4])[0] + 4
    names, pics = {}, {}
    want = {"TAL": "album", "TALB": "album", "TP1": "artist", "TPE1": "artist", "TP2": "by", "TPE2": "by"}
    while at + (6 if short else 10) <= len(data) and data[at] != 0:
        if short:
            fid, n, mark, at = data[at:at + 3], int.from_bytes(data[at + 3:at + 6], "big"), 0, at + 6
        else:
            fid, raw, mark = data[at:at + 4], data[at + 4:at + 8], data[at + 9]
            n, at = _syncsafe(raw) if ver == 4 else struct.unpack(">I", raw)[0], at + 10
        body, at = data[at:at + n], at + n
        fid = fid.decode("latin-1")
        if fid not in want and fid not in ("APIC", "PIC"):
            continue
        if ver == 4 and mark & 0x01:
            body = body[4:]
        if ver == 4 and (mark & 0x02 or flags & 0x80):
            body = body.replace(b"\xff\x00", b"\xff")
        if fid in want:
            names[want[fid]] = _text(body)
        elif len(body) > 6:
            cut = 4 if short else body.find(b"\0", 1) + 1  # past what kind of file it is
            wide = body[0] in (1, 2)
            kind, end = body[cut], cut + 1
            while end < len(body) and body[end:end + 1 + wide] != b"\0" * (1 + wide):
                end += 1 + wide
            pics.setdefault(kind, body[end + 1 + wide:])
    return names, pics.get(3) or next(iter(pics.values()), None)


def _flac(f):
    if f.read(4) != b"fLaC":
        return {}, None
    names, pics, last = {}, {}, False
    while not last:
        head = f.read(4)
        if len(head) < 4:
            break
        last, kind, n = bool(head[0] & 128), head[0] & 127, int.from_bytes(head[1:], "big")
        if kind not in (4, 6) or n > TAG:
            f.seek(n, 1)
            continue
        b = f.read(n)
        if kind == 4:
            at = 4 + int.from_bytes(b[:4], "little")
            count, at = int.from_bytes(b[at:at + 4], "little"), at + 4
            for _ in range(min(count, 2000)):
                size = int.from_bytes(b[at:at + 4], "little")
                key, _eq, value = b[at + 4:at + 4 + size].decode("utf-8", "replace").partition("=")
                key = {"album": "album", "artist": "artist", "albumartist": "by", "album artist": "by"}.get(key.lower())
                if key and value.strip():
                    names.setdefault(key, value.strip())
                at += 4 + size
        else:
            what, at = int.from_bytes(b[:4], "big"), 4
            for _ in range(2):  # what kind of file, and a description
                at += 4 + int.from_bytes(b[at:at + 4], "big")
            size = int.from_bytes(b[at + 16:at + 20], "big")
            pics.setdefault(what, b[at + 20:at + 20 + size])
    return names, pics.get(3) or next(iter(pics.values()), None)


def _m4a(f):
    names, pic = {}, None
    end = f.seek(0, 2)
    f.seek(0)

    def boxes(stop):
        while f.tell() + 8 <= stop:
            at, head = f.tell(), f.read(8)
            size = int.from_bytes(head[:4], "big")
            if size == 1:
                size = int.from_bytes(f.read(8), "big")
            size = size or stop - at
            if size < 8 or at + size > stop:
                return
            yield head[4:], at + size
            f.seek(at + size)

    def into(stop, path):
        for kind, till in boxes(stop):
            if kind == path[0]:
                if kind == b"meta":
                    f.seek(4, 1)
                return into(till, path[1:]) if path[1:] else till
        return None
    till = into(end, [b"moov", b"udta", b"meta", b"ilst"])
    want = {b"\xa9alb": "album", b"\xa9ART": "artist", b"aART": "by"}
    for kind, stop in boxes(till) if till else ():
        if kind in want or kind == b"covr" and pic is None:
            data = f.read(min(stop - f.tell(), TAG))[16:]
            if kind == b"covr":
                pic = data
            else:
                names[want[kind]] = data.decode("utf-8", "replace").strip()
    return names, pic


def tags(path):
    """({album, artist, by}, its picture or None). Empty if it's another kind of file, or a broken one."""
    read = {".mp3": _id3, ".flac": _flac, ".m4a": _m4a}.get(os.path.splitext(path)[1].lower())
    try:
        if read and stat.S_ISREG(os.stat(path).st_mode):
            with open(path, "rb") as f:
                return read(f)
    except (OSError, ValueError, IndexError, struct.error, RecursionError) as e:
        print("song:", os.path.basename(path), e)
    return {}, None


def front(album):
    """A picture of the front that lies next to the songs."""
    near = {}
    for f in os.listdir(album):
        stem, ext = os.path.splitext(f.lower())
        if ext in PICTURES and not f.startswith("."):
            near.setdefault(stem, f)
    name = next((near[w] for w in FRONTS if w in near), None) or next((f for s, f in sorted(near.items()) if "cover" in s or "front" in s), None)
    try:
        return pl.cover(GLib.filename_to_uri(os.path.join(album, name))) if name else None
    except GLib.Error:
        return None


def cover_of(song):
    """The picture inside a song, or else the front that lies next to it. None if there isn't one."""
    inside = tags(song)[1]
    try:
        return inside if inside and pl.is_picture(inside) else front(os.path.dirname(song))
    except OSError:  # that drive is gone
        return None


def about(album):
    """{path, name, by, cover: bytes or None}, or None if it can't be read any more."""
    try:
        first = songs(album)[:1]
        if not first:
            return None
        names, inside = tags(first[0])
        cover = front(album) or (inside if inside and pl.is_picture(inside) else None)
    except OSError:
        return None
    above = os.path.basename(os.path.dirname(album))
    return {"path": album, "name": names.get("album") or os.path.basename(album), "by": names.get("by") or names.get("artist") or above, "cover": cover}


def some(all_, n, but=()):
    """n of them by chance, not the ones you just saw. Ones with a cover first, or the shelf would be full of gray squares."""
    fresh, old = [a for a in all_ if a not in but], [a for a in all_ if a in but]
    random.shuffle(fresh)
    random.shuffle(old)
    out, plain = [], []
    for path in (fresh + old if len(fresh) < n else fresh)[:n * 4]:
        a = about(path)
        if a:
            (out if a["cover"] else plain).append(a)
        if len(out) == n:
            break
    return (out + plain)[:n]


# ------------------------------------------------------------------ playing one
def apps():
    """The players that can open songs. Real music players first, then the ones that are for video too. No editors."""
    if su.FAKE:
        return []
    out = {}
    for t in TYPES:
        for a in Gio.AppInfo.get_recommended_for_type(t):
            if a.get_id() and a.should_show():
                out.setdefault(a.get_id(), a)

    def kinds(a):
        return set((a.get_categories() or "").split(";")) if hasattr(a, "get_categories") else set()
    ok = [a for a in out.values() if not kinds(a) & {"AudioVideoEditing", "AudioEditing", "Sequencer", "Recorder"} or "Player" in kinds(a)]
    return sorted(ok, key=lambda a: ("Video" in kinds(a), a.get_display_name().lower()))


def chosen(all_):
    """The one you picked, or the only one there is. None: better ask."""
    mine = next((a for a in all_ if a.get_id() == su.conf_get("music_app")), None)
    return mine or (all_[0] if len(all_) == 1 else None)


def is_fooyin(info):
    return "fooyin" in (info.get_id() or "").lower()


def as_list(files):
    """A playlist file with these songs. Returns where it is. There's only ever one."""
    path = os.path.join(GLib.get_user_cache_dir(), "jays-tech-station", "Tech Station.m3u8")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fine = [f for f in files if not re.search("[\n\r\ud800-\udfff]", f)]  # (names a list can't hold)
    su.write_private(path, "\n".join(["#EXTM3U", *fine, ""]))
    return path


def play(info, files, context=None):
    """The whole album, from the first song. "" or what went wrong."""
    if su.FAKE:
        return ""
    try:
        if is_fooyin(info):  # it sorts loose files by their name, and leaves a list the way it is
            files = [as_list(files)]
        info.launch([Gio.File.new_for_path(f) for f in files], context)
    except OSError as e:
        return f"Couldn't write the list for {info.get_display_name()}: {e.strerror}"
    except GLib.Error as e:
        return f"Couldn't open {info.get_display_name()}: {e.message}"
    return ""


def missing(top):
    """"" if the music folder is there, or why not. A sleeping drive takes seconds, so not on the GTK thread."""
    return shelf.there(top)
