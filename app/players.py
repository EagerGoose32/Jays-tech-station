"""What's playing on this PC, from any player: Spotify, Strawberry, VLC, a video in Firefox… They all announce it the same
way (MPRIS, on the session bus). This reads and controls them, and keeps nothing. No windows in here."""
import base64
import json
import os
import stat
import time
import urllib.parse

from gi.repository import Gio, GLib

import fooyin
import privacy
import sysutil as su

NAME = "org.mpris.MediaPlayer2"
PATH = "/org/mpris/MediaPlayer2"
PLAYER = NAME + ".Player"
PROPS = "org.freedesktop.DBus.Properties"
BUS = ("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus")
ECHOES = (NAME + ".playerctld",)  # repeats what the others say
WAIT = 1500                       # ms for a player to answer
LONGEST = 100 * 3600              # seconds. A live stream says something silly instead of a length
BIGGEST = 10 * 2**20              # bytes for a cover
LOOPS = ("None", "Playlist", "Track")  # off, all of it, this song. In the order the button goes through them


def bus():
    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


def call(name, iface, method, args=None, path=PATH):
    r = bus().call_sync(name, path, iface, method, args, None, Gio.DBusCallFlags.NO_AUTO_START, WAIT, None)
    return r.unpack()


# ------------------------------------------------------------------ reading what they say
def words(v):
    """Players disagree on text or a list of texts. One tidy line either way."""
    if isinstance(v, (list, tuple)):
        v = ", ".join(x for x in (words(i) for i in v) if x)
    return " ".join(v.split()) if isinstance(v, str) else ""


def seconds(v):
    try:
        s = float(v) / 1e6  # they count in microseconds
    except (TypeError, ValueError):
        return 0
    return s if 0 < s < LONGEST else 0


def local(url):
    """The file behind file://… on this PC, or ""."""
    try:
        at = urllib.parse.urlsplit(url)
    except ValueError:  # not an address at all
        return ""
    return urllib.parse.unquote(at.path) if at.scheme == "file" and at.netloc in ("", "localhost") else ""


def track(meta):
    """{title, artist, album, album_artist, year, length, cover, file} from what a player says about the song. "" or 0 = didn't say."""
    get = meta.get
    title, url = words(get("xesam:title")), get("xesam:url")
    url = url if isinstance(url, str) else ""  # exactly as it is: a file can have two spaces in its name
    if not title and url:
        title = os.path.basename(urllib.parse.unquote(url.split("?")[0].split("#")[0]))
    year = words(get("xesam:contentCreated"))[:4]
    return {"title": title, "artist": words(get("xesam:artist")), "album": words(get("xesam:album")),
            "album_artist": words(get("xesam:albumArtist")), "year": year if year.isdigit() and year != "0000" else "",
            "length": seconds(get("mpris:length")), "cover": get("mpris:artUrl") if isinstance(get("mpris:artUrl"), str) else "", "file": local(url)}


def album_line(t):
    """'Abbey Road · by The Beatles · 1969'. Who the album is by is only said when it isn't who you're listening to."""
    by = t["album_artist"] if t["album_artist"].casefold() != t["artist"].casefold() else ""
    return " · ".join(x for x in (t["album"], by and f"album by {by}", t["year"]) if x) if t["album"] or by else ""


def player(name, props, app, now=None):
    """One player, tidied up. props: its org.mpris.MediaPlayer2.Player properties. app: its own ones."""
    can = props.get("CanControl", True)
    playing = props.get("PlaybackStatus") == "Playing"
    rate = props.get("Rate", 1.0)
    return {"name": name, "app": words(app.get("Identity")) or name[len(NAME) + 1:].split(".")[0].title(),
            "status": props.get("PlaybackStatus", "Stopped"), "playing": playing,
            "track": track(props.get("Metadata") or {}),
            "at": seconds(props.get("Position")) if "Position" in props else None,
            "read": time.time() if now is None else now, "rate": rate if isinstance(rate, float) and rate > 0 else 1.0,
            "toggle": bool(can and props.get("CanPause" if playing else "CanPlay", True)),
            "next": bool(can and props.get("CanGoNext")), "back": bool(can and props.get("CanGoPrevious")),
            "raise": bool(app.get("CanRaise")), "desktop": words(app.get("DesktopEntry")),
            # None: this player can't, or doesn't say
            "shuffle": props["Shuffle"] if can and isinstance(props.get("Shuffle"), bool) else None,
            "loop": props["LoopStatus"] if can and props.get("LoopStatus") in LOOPS else None,
            "loops": LOOPS, "kind": "", "unsure": False}  # (only Fooyin has more to say: fooyin.py)


def position(p, now=None):
    """Seconds into the song right now, or None. Players only say it when asked, so count along in between."""
    if p["at"] is None or not p["track"]["length"]:
        return None
    ran = ((time.time() if now is None else now) - p["read"]) * p["rate"] if p["playing"] else 0
    return max(0, min(p["track"]["length"], p["at"] + ran))


def clock(s):
    m, s = divmod(int(s), 60)
    return f"{m // 60}:{m % 60:02}:{s:02}" if m >= 60 else f"{m}:{s:02}"


def everyone():
    """Every player on this PC. Waits for them, so not on the GTK thread."""
    if su.FAKE:  # demo pictures must not show what you're really listening to
        try:
            with open(os.path.join(su.FAKE, "players.json")) as f:
                return [player(p["name"], p["player"], p["app"]) for p in json.load(f)]
        except OSError:
            return []
    out = []
    for name in call(BUS[0], BUS[2], "ListNames", path=BUS[1])[0]:
        if not name.startswith(NAME + ".") or name in ECHOES:
            continue
        try:
            props = call(name, PROPS, "GetAll", GLib.Variant("(s)", (PLAYER,)))[0]
        except GLib.Error:  # it just closed, or hangs
            continue
        try:
            app = call(name, PROPS, "GetAll", GLib.Variant("(s)", (NAME,)))[0]
        except GLib.Error:
            app = {}
        out.append(player(name, props, app))
        if fooyin.mine(name):
            try:
                fooyin.complete(out[-1], call(BUS[0], BUS[2], "GetNameOwner", GLib.Variant("(s)", (name,)), path=BUS[1])[0])
            except GLib.Error:
                pass
    return out


class Chooser:
    """Which one to show when several are open: what's playing, the last one started first. Nothing playing? The one that
    played last, so pausing doesn't make it jump to another."""

    def __init__(self):
        self.since, self.was, self.n = {}, set(), 0

    def pick(self, all_):
        now = {p["name"] for p in all_ if p["playing"]}
        for name in sorted(now - self.was):
            self.n += 1
            self.since[name] = self.n
        self.was = now
        self.since = {k: v for k, v in self.since.items() if k in {p["name"] for p in all_}}
        real = [p for p in all_ if p["status"] in ("Playing", "Paused") and p["track"]["title"]]
        return max(real, key=lambda p: (p["playing"], self.since.get(p["name"], 0)), default=None)


class Watcher:
    """Tells you when a player opens, closes, changes song, pauses or jumps."""

    def __init__(self, changed):
        self.changed, self.subs, self.bus, self.files = changed, [], None, []

    def _said(self, _bus, sender, _path, iface, _signal, args):
        if iface == PROPS:
            fooyin.heard(sender, args.unpack()[1])
        self.changed()

    def start(self):
        if su.FAKE or self.subs:
            return
        for path in fooyin.files():  # part of what it's doing is only in there
            if os.path.exists(path):
                m = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
                m.connect("changed", lambda *_: self.changed())
                self.files.append(m)
        self.bus = bus()
        none, space = Gio.DBusSignalFlags.NONE, Gio.DBusSignalFlags.MATCH_ARG0_NAMESPACE
        for sender, iface, signal, path, arg, flags in (
                (BUS[0], BUS[2], "NameOwnerChanged", BUS[1], NAME, space),
                (None, PROPS, "PropertiesChanged", PATH, PLAYER, none), (None, PLAYER, "Seeked", PATH, None, none)):
            self.subs.append(self.bus.signal_subscribe(sender, iface, signal, path, arg, flags, self._said))

    def stop(self):
        for s in self.subs:
            self.bus.signal_unsubscribe(s)
        for m in self.files:
            m.cancel()
        self.subs, self.files = [], []


# ------------------------------------------------------------------ controlling them. Not on the GTK thread either
def toggle(name):
    call(name, PLAYER, "PlayPause")


def skip(name, ahead=True):
    call(name, PLAYER, "Next" if ahead else "Previous")


def show(name):
    call(name, NAME, "Raise")


def pause(name):
    call(name, PLAYER, "Pause")


def shuffle(name, on):
    if fooyin.mine(name) and fooyin.choose(kind=kind() if on else ""):
        return
    call(name, PROPS, "Set", GLib.Variant("(ssv)", (PLAYER, "Shuffle", GLib.Variant("b", on))))


def kind():
    """What the shuffle button does in Fooyin. Other players only know one kind."""
    k = su.conf_get("shuffle_kind", "tracks")
    return k if k in fooyin.KINDS else "tracks"


def loop(name, how):
    if fooyin.mine(name) and fooyin.choose(loop=how):
        return
    call(name, PROPS, "Set", GLib.Variant("(ssv)", (PLAYER, "LoopStatus", GLib.Variant("s", how))))


def in_order(app):
    """Shuffle off in this player (its menu entry): for a list that's shuffled already. The others aren't our business."""
    app = app.lower().removesuffix(".desktop")
    for p in everyone():
        if p["shuffle"] and (app == p["desktop"].lower() or app.split(".")[-1] == p["name"].lower().split(".")[3]):
            shuffle(p["name"], False)


# ------------------------------------------------------------------ the cover
def is_picture(data):
    """JPEG, PNG, GIF or WebP by how it starts. Whatever else it hands over isn't opened."""
    return data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF8")) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")


def cover(url):
    """The picture's bytes, or None. Most players point to a file on this PC; Spotify and other streamers give a web address,
    which goes through the one door to the internet (and not at all if you closed it)."""
    kind = url.split(":", 1)[0].lower()
    data = b""
    try:
        if kind == "file":
            path = GLib.filename_from_uri(url)[0]
            if stat.S_ISREG(os.stat(path).st_mode):  # a pipe would wait forever
                with open(path, "rb") as f:
                    data = f.read(BIGGEST + 1)
        elif kind == "data" and len(url) < BIGGEST * 1.4 and ";base64," in url[:100]:
            data = base64.b64decode(url.split(",", 1)[1])
        elif kind == "https":
            with privacy.urlopen(url, "covers", timeout=10) as r:
                data = r.read(BIGGEST + 1)
    except (OSError, ValueError, GLib.Error) as e:
        print("cover:", e)
    return data if len(data) <= BIGGEST and is_picture(data) else None
