"""What Home can keep at the top besides pages: your own folders and apps, and USB drives while they're plugged in. You put
the folders and apps there yourself, and nothing is written down about what you open or how often. No windows in here."""
import json
import os
import shutil
import time

from gi.repository import Gio, GLib

import sysutil as su

DIR, APP = "dir:", "app:"  # how they're written down among the pinned pages
OUTSIDE = ("/media/", "/run/media/", "/mnt/")  # a folder here may only be gone because its drive is
FEW = 4                    # apps, at most, among the search results
_G = GLib.UserDirectory
KNOWN = [(_G.DIRECTORY_DOWNLOAD, "download"), (_G.DIRECTORY_PICTURES, "image"), (_G.DIRECTORY_MUSIC, "music"),
         (_G.DIRECTORY_DOCUMENTS, "file-text"), (_G.DIRECTORY_VIDEOS, "clapperboard")]
STARTERS = 4               # how many of those someone new gets
WORDS = [(("movie", "film", "show", "series", "video", "tv"), "clapperboard"), (("music", "album", "song", "flac"), "music"),
         (("photo", "picture", "image", "wallpaper"), "image"), (("game", "rom"), "gamepad-2"), (("download",), "download"),
         (("doc", "note", "book"), "file-text")]


# ------------------------------------------------------------------ folders
def ours(pid):
    return pid.startswith((DIR, APP))


def usual():
    """[(its path, its drawing)] for Downloads, Pictures and so on, whatever they're called in your language."""
    out = []
    for which, icon in KNOWN:
        p = GLib.get_user_special_dir(which)
        if p and os.path.realpath(p) != os.path.realpath(su.HOME) and os.path.isdir(p):  # (one you don't have is your home folder)
            out.append((p, icon))
    return out


def starters():
    """What someone who never pinned anything sees."""
    return [DIR + p for p, _i in usual()[:STARTERS]]


def folder_name(path):
    return os.path.basename(path.rstrip("/")) or path


def folder_icon(path):
    icon = dict(usual()).get(path)
    name = folder_name(path).lower()
    return icon or next((i for words, i in WORDS if any(w in name for w in words)), "folder")


def there(path):
    """"" if you can open it, or why not. A sleeping drive takes seconds to answer, so not on the GTK thread."""
    if os.path.isdir(path):
        return ""
    return "Not plugged in" if path.startswith(OUTSIDE) else "It isn't there any more"


def open_folder(path):
    """In your file manager. "" or what went wrong. Not on the GTK thread."""
    why = there(path)
    if why:
        return f"{folder_name(path)}: {why[0].lower() + why[1:]}."
    rc, _out, err = su.run(["xdg-open", path], timeout=8)
    return "" if rc in (0, 124) else f"Couldn't open {folder_name(path)}: {err.strip()[:120]}"  # (124: it opened, and stays open)


# ------------------------------------------------------------------ apps
_apps, _watch = None, None


def apps():
    """Every app in your menu, by name. Kept until you install or remove one."""
    global _apps, _watch
    if su.FAKE:
        return []
    if _watch is None:
        _watch = Gio.AppInfoMonitor.get()
        _watch.connect("changed", lambda *_: _forget())
    if _apps is None:
        _apps = sorted((a for a in Gio.AppInfo.get_all() if a.get_id() and a.should_show()),
                       key=lambda a: a.get_display_name().lower())
    return _apps


def _forget():
    global _apps
    _apps = None


def app(desktop):
    return next((a for a in apps() if a.get_id() == desktop), None)


def find(query, most=FEW):
    """Apps that match what you typed: names that start with it first, then ones that have it somewhere."""
    q = " ".join(query.lower().split())
    if len(q) < 2:
        return []
    ranked = []
    for a in apps():
        name = a.get_display_name().lower()
        at = 0 if name.startswith(q) else 1 if f" {q}" in f" {name}" else 2 if len(q) > 3 and q in name else None
        if at is not None:
            ranked.append((at, len(name), name, a))
    return [r[3] for r in sorted(ranked, key=lambda r: r[:3])[:most]]


def start(info, context=None):
    """Open an app. "" or what went wrong."""
    if su.FAKE:
        return ""
    try:
        info.launch([], context)
    except GLib.Error as e:
        return f"Couldn't open {info.get_display_name()}: {e.message}"
    return ""


# ------------------------------------------------------------------ drives
def plugged(monitor=None):
    """[{name, path, dev}] for the USB drives you can open now. On the GTK thread (it already knows, so it's quick)."""
    if su.FAKE:
        try:
            with open(os.path.join(su.FAKE, "plugged.json")) as f:
                return json.load(f)
        except OSError:
            return []
    out = []
    for m in (monitor or Gio.VolumeMonitor.get()).get_mounts():
        drive, vol, path = m.get_drive(), m.get_volume(), m.get_root().get_path()
        if m.is_shadowed() or not path or drive is None or not drive.is_removable():
            continue  # (a phone or a network folder has no drive, and what's inside the PC stays there)
        dev = vol.get_identifier("unix-device") if vol else None
        if dev:
            out.append({"name": m.get_name() or folder_name(path), "path": path, "dev": dev})
    return sorted(out, key=lambda d: d["name"].lower())


def room(path):
    """'212.0 GB free', or "" if it won't say. Not on the GTK thread."""
    if su.FAKE:
        return su.read("/fake/room" + path)
    try:
        return f"{su.human(shutil.disk_usage(path).free)} free"
    except OSError:
        return ""


# ------------------------------------------------------------------ what a pinned page says about itself
def ago(then, at=None):
    days = int(((time.time() if at is None else at) - then) // 86400)
    return "today" if days < 1 else "yesterday" if days == 1 else f"{days} days ago"


def page_line(pid, drives=(), last_backup=None, found=None, last_scan=None, at=None):
    """The small line under a pinned page, only from what we already know. "" if there's nothing worth saying.
    found: the Health page's findings, or None if it hasn't looked yet."""
    if pid == "drives":
        home = next((d for want in ("/home", "/") for d in drives if d["mount"] == want), None)
        return f"{su.human(home['free'])} free" if home else ""
    if pid == "backups":
        if not last_backup:
            return "None yet"
        return "Last one " + ago(last_backup, at)
    if pid == "pentest" and last_scan:
        return "Last scan " + ago(last_scan, at)
    if pid == "health" and found is not None:
        n = sum(f["level"] in ("bad", "warn") for f in found)
        return "All good" if not n else "1 thing to look at" if n == 1 else f"{n} things to look at"
    return ""
