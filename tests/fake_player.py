"""A pretend music player on a bus, for tests and demo pictures: speaks MPRIS like the real ones."""
from gi.repository import Gio, GLib

import players as pl

XML = """<node><interface name="org.mpris.MediaPlayer2"><method name="Raise"/><property name="Identity" type="s" access="read"/>
<property name="CanRaise" type="b" access="read"/></interface><interface name="org.mpris.MediaPlayer2.Player"><method name="PlayPause"/>
<method name="Next"/><method name="Previous"/><property name="PlaybackStatus" type="s" access="read"/>
<property name="Metadata" type="a{sv}" access="read"/><property name="Position" type="x" access="read"/>
<property name="CanGoNext" type="b" access="read"/><property name="CanGoPrevious" type="b" access="read"/>
<property name="CanPlay" type="b" access="read"/><property name="Shuffle" type="b" access="readwrite"/>
<property name="LoopStatus" type="s" access="readwrite"/><property name="CanPause" type="b" access="read"/></interface></node>"""


def song(title, artist, album, by=None, year="", cover="", length=240):
    """The song the way players say it."""
    v = GLib.Variant
    m = {"xesam:title": v("s", title), "xesam:artist": v("as", [artist]), "xesam:album": v("s", album),
         "xesam:albumArtist": v("as", [by or artist]), "mpris:length": v("x", int(length * 1e6)), "mpris:artUrl": v("s", cover)}
    if year:
        m["xesam:contentCreated"] = v("s", year)
    return m


class Player:
    def __init__(self, bus, short, identity, songs, status="Playing", at=61):
        self.bus, self.identity, self.songs, self.i, self.status, self.at, self.told = bus, identity, songs, 0, status, at, []
        self.shuffle, self.loop = False, "None"
        self.name = f"{pl.NAME}.{short}"
        self.regs = [bus.register_object(pl.PATH, i, self._method, self._get, self._set) for i in Gio.DBusNodeInfo.new_for_xml(XML).interfaces]
        self.own = Gio.bus_own_name_on_connection(bus, self.name, Gio.BusNameOwnerFlags.NONE, None, None)

    def close(self):
        if not self.own:
            return
        Gio.bus_unown_name(self.own)
        self.own = 0
        for r in self.regs:
            self.bus.unregister_object(r)

    def _get(self, _c, _who, _path, _iface, prop):
        return {"Identity": lambda: GLib.Variant("s", self.identity), "PlaybackStatus": lambda: GLib.Variant("s", self.status),
                "Metadata": lambda: GLib.Variant("a{sv}", self.songs[self.i]),
                "Shuffle": lambda: GLib.Variant("b", self.shuffle), "LoopStatus": lambda: GLib.Variant("s", self.loop),
                "Position": lambda: GLib.Variant("x", int(self.at * 1e6))}.get(prop, lambda: GLib.Variant("b", True))()

    def _method(self, _c, _who, _path, _iface, method, _args, inv):
        self.told.append(method)
        if method == "PlayPause":
            self.set(status="Paused" if self.status == "Playing" else "Playing")
        elif method in ("Next", "Previous"):
            self.set(i=(self.i + (1 if method == "Next" else -1)) % len(self.songs), at=0)
        inv.return_value(None)

    def _set(self, _c, _who, _path, _iface, prop, value):
        self.set(**{{"Shuffle": "shuffle", "LoopStatus": "loop"}[prop]: value.unpack()})
        return True

    def set(self, **kw):
        self.__dict__.update(kw)
        new = {"PlaybackStatus": self._get(*[None] * 4, "PlaybackStatus"), "Metadata": self._get(*[None] * 4, "Metadata"),
               "Shuffle": self._get(*[None] * 4, "Shuffle"), "LoopStatus": self._get(*[None] * 4, "LoopStatus")}
        self.bus.emit_signal(None, pl.PATH, pl.PROPS, "PropertiesChanged", GLib.Variant("(sa{sv}as)", (pl.PLAYER, new, [])))
