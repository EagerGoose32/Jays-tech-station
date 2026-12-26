"""Media: what's playing, big. Under it your own albums, the posters of your movies and shows, and what you have to watch with. "Dim the lights" makes it the whole screen."""
from gi.repository import Gio, Gtk

import capture
import shelf
import sysutil as su
import ui
from pages import playerbox
from pages.albumbox import AlbumBox
from pages.dimmed import Dimmed
from pages.room import Room
from pages.shelfbox import Tile, picture
from pages.soundbox import Sound
from pages.watchbox import WatchBox

# Programs for films, shows and music, by what their menu entry is called
WATCH = ("kodi", "jellyfin", "plex", "stremio", "hypnotix", "freetube", "steamlink", "moonlight", "vlc", "mpv", "celluloid", "totem")
LISTEN = ("fooyin", "spotify", "strawberry", "rhythmbox", "elisa", "lollypop", "tidal", "feishin", "supersonic", "audacious", "clementine")
MOST = 8
COVERS = ((760, 340), (640, 270), (0, 200))  # (how high the page is, how big the cover)


class BigPlayer(playerbox.PlayerBox):
    decode, always, without = 800, True, 200

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        for c in ("card", "song-card"):
            self.widget.get_style_context().remove_class(c)
        self.widget.set_spacing(36)
        for w, old, new in ((self.title, "song", "huge"), (self.artist, None, "mid")):
            if old:
                w.get_style_context().remove_class(old)
            ui.cls(w, new)
        self.play.icon.resize(34)

    def _paint(self, _w, _cr):
        return False  # no card: the whole room is lit


def players():
    """Your apps for watching and listening, in that order."""
    names = [(a, (a.get_id() or "").lower()) for a in shelf.apps()]
    out = []
    for word in WATCH + LISTEN:
        a = next((a for a, i in names if word in i and a not in out), None)
        if a:
            out.append(a)
    return out


class MediaPage(Room):
    id = "media"
    title = "Media"
    icon = "applications-multimedia"
    poll_ms = 30000

    def __init__(self, app):
        super().__init__(app)
        self.sound = Sound(app)
        self.music = BigPlayer(app, self._moved, self.sound, self._tint)
        self.quiet = ui.hideable(ui.vbox(ui.label("Nothing's playing", "hello"), ui.label("Pick something below, or start any player.", "dim"), gap=3))
        self.quiet.set_valign(Gtk.Align.CENTER)
        self.dim_btn = Gtk.Button(valign=Gtk.Align.START, tooltip_text="Only the music and a clock, on the whole screen (Shift+F11). Any key brings the "
                                  "lights back")
        self.dim_btn.add(ui.hbox(ui.Icon("lamp", 16), ui.label("Dim the lights"), gap=7))
        self.dim_btn.connect("clicked", lambda *_: self.dim.open())
        top = Gtk.Box(spacing=20)
        top.pack_start(self.music.widget, True, True, 0)
        top.pack_start(self.quiet, True, True, 0)
        top.pack_end(self.dim_btn, False, False, 0)
        self.albums = AlbumBox(app, self.rearrange, lambda: None, roomy=True)
        self.music.mix = self.albums.shuffle_options
        self.tiles = ui.Tiles(gap=12, row_gap=12)
        self.apps = ui.hideable(ui.vbox(ui.label("Something to watch or hear", "h"), self.tiles, gap=12))
        self.watch = WatchBox(app, self.rearrange, self._poster_tint, self.widget.reveal, roomy=True)  # (the controller looks for this name)
        for w in (top, self.albums.widget, self.watch.widget, self.apps):
            self.body.pack_start(w, False, False, 0)
        self.dim = Dimmed(app, self)
        self.monitor, self._made = None, None
        self._cover_colors = self._poster_colors = None

    # ------------------------------------------------------------ when it shows
    def shown(self):
        super().shown()
        for part in (self.sound, self.albums, self.music, self.watch):
            part.shown()
        self._look()

    def hidden(self):
        super().hidden()
        self.dim.close()
        for part in (self.sound, self.albums, self.music, self.watch):
            part.hidden()

    def refresh(self):
        self.daylight()
        self.watch.look()

    def _moved(self):
        there = self.music.widget.get_visible()
        self.quiet.set_visible(self.music.asked and not there)
        self.albums.want(self.music.asked)
        self.rearrange()

    def _tint(self, colors):
        """The room in the cover's colors, or in those of the poster you're on."""
        self._cover_colors = colors
        self._light_up()

    def _poster_tint(self, colors):
        self._poster_colors = colors
        self._light_up()

    def _light_up(self):
        colors = (self._poster_colors or self._cover_colors) if su.conf_get("home_glow", True) else None
        self.lit(ui.lamps(*colors, by_cover=not self._poster_colors) if colors else None)

    # ------------------------------------------------------------ what you have to watch with
    def _look(self):
        if self.monitor is None and not su.FAKE:
            self.monitor = Gio.VolumeMonitor.get()
        drives, films = shelf.plugged(self.monitor), dict((i, p) for p, i in shelf.usual()).get("clapperboard")

        def work():
            return any(d["vid"] and not d["webcam"] for d in capture.devices()), {d["path"]: shelf.room(d["path"]) for d in drives}

        def done(r):
            card, free = (False, {}) if isinstance(r, Exception) else r
            self._fill(drives, films, card, free)
        su.background(work, done)

    def _fill(self, drives, films, card, free):
        apps = players()
        key = ([a.get_id() for a in apps], [(d["path"], free.get(d["path"])) for d in drives], films, card)
        if key == self._made:
            return
        self._made = key
        self.tiles.clear()
        got = []
        for d in drives:
            t = Tile(ui.Icon("usb", 22), d["name"], f"Open {d['path']}")
            t.say(free.get(d["path"]) or "Plugged in")
            got.append((t, lambda p=d["path"]: self._open(p)))
        if films:
            got.append((Tile(ui.Icon("clapperboard", 22), shelf.folder_name(films), films), lambda: self._open(films)))
        if card:
            t = Tile(ui.Icon("video", 22), "Your console", "Play or record it through the capture card")
            t.say("Through the capture card")
            got.append((t, lambda: self.app.open_page("capture")))
        for a in apps:
            got.append((Tile(picture(a), a.get_display_name(), a.get_description() or ""), lambda a=a: self.app.page("home").shelf.start(a)))
        for t, fn in got[:MOST]:
            t.btn.connect("clicked", lambda _b, fn=fn: fn())
            self.tiles.put(t.widget)
        self.tiles.show_all()
        self.apps.set_visible(bool(got))
        self.rearrange()

    def _open(self, path):
        self.app.say(f"Opening {shelf.folder_name(path)}…")
        su.background(lambda: shelf.open_folder(path), lambda r: r and self.app.say(str(r)))

    # ------------------------------------------------------------ fitting in
    def arrange(self, room, high):
        big = next(ui.px(size) for least, size in COVERS if high >= ui.px(least))
        self.music.cover.resize(min(big, max(140, room // 3)))
        self.music.fit(room - self.dim_btn.get_preferred_width()[0] - 20)
        self.albums.fit(room, high >= ui.px(700))
        self.watch.arrange(room)
        n = len(self.tiles.tiles)
        most = max(1, int((room + 12) // (ui.chars_wide(self.tiles, 15) + 82)))
        self.tiles.set_columns(max(min(4, most), ui.even_columns(n, most)))
