"""Your movies and shows, on Home (under the categories) and on Media: what you're in the middle of, your shows, your movies. Posters and all of it
come from Kodi's own library (kodi.py). The TV plays them (tvset.py), or Kodi if you'd rather have that."""
import math
import subprocess
import threading

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, PangoCairo

import kodi
import mpvlib
import players
import shelf
import sysutil as su
import tv
import ui
from pages.devicebox import put
from pages.playerbox import rounded, tint

SMALL, GAP, PAD = 138, 14, 4   # pixels: the narrowest poster, between two, and around one (for the ring)
ROOMY, LINES = 168, 2          # on the Media page: the narrowest poster, and how many rows of shows and of movies
FEWEST, MOST = 3, 9            # posters side by side
BIGGEST = 210                  # no poster gets wider than this
EPISODE = 38                   # letters: how wide an episode wants to be
REST = 350                     # ms on a poster before the room takes its colors
SETTLE = 500                   # ms: drives come and go in bursts
OURS = "kodi"
STORY = 400                    # letters of what it's about, in the little box at the mouse
CLOCK = 20                     # seconds between looks at what's on TV


def poster(path, w, h):
    """A picture that fills w x h, with what sticks out cut off. None if it can't be read. (Fine off the GTK thread.)"""
    try:
        _kind, pw, ph = GdkPixbuf.Pixbuf.get_file_info(path)
        if not pw or not ph:
            return None
        k = max(w / pw, h / ph)
        w2, h2 = max(w, math.ceil(pw * k)), max(h, math.ceil(ph * k))
        return GdkPixbuf.Pixbuf.new_from_file_at_scale(path, w2, h2, False).new_subpixbuf((w2 - w) // 2, (h2 - h) // 2, w, h)
    except GLib.Error as e:
        print("poster:", e.message)
        return None


def short(text):
    return text if len(text) <= STORY else text[:STORY].rsplit(" ", 1)[0] + "…"


def tip(t, cut, next_=False):
    """What the mouse says: what it's called and what it's about. None if you can read all there is already."""
    name, about = kodi.told(t, next_)
    return f"{name}\n\n{short(about)}" if about else name if cut else None


class Poster(Gtk.Button):
    """One title. The picture, how far you got, and a line under it."""

    def __init__(self, box, t, text):
        super().__init__(valign=Gtk.Align.START)
        ui.cls(self, "poster")
        self.t, self.box, self.pix, self.away, self._fits = t, box, None, False, None
        self.area = Gtk.DrawingArea()
        self.area.connect("draw", self._draw)
        self.text = ui.label(text, "dim", "small")
        self.text.set_ellipsize(Pango.EllipsizeMode.END)
        self.add(ui.vbox(self.area, self.text, gap=5))
        self.connect("clicked", lambda *_: box.press(self))
        self.connect("button-press-event", lambda _b, ev: ev.button == 3 and box.menu(self, ev))
        self.connect("popup-menu", lambda *_: box.menu(self, None))
        for sig, on in (("focus-in-event", True), ("focus-out-event", False), ("enter-notify-event", True), ("leave-notify-event", False)):
            self.connect(sig, lambda _w, _ev, on=on: (box.rest(self if on else None), False)[1])
        self.about()

    def about(self):
        ui.describe(self, self.t["title"], kodi.line(self.t))
        self.set_tooltip_text(tip(self.t, self.t["title"] != self.text.get_text(), self.text.get_text() == kodi.line(self.t)))

    def name(self):
        return self.t["title"]

    def far(self):
        return kodi.far(kodi.plays(self.t))

    def resize(self, w):
        if self.area.get_size_request()[0] != w:
            self.area.set_size_request(w, w * 3 // 2)
            self._fits = None

    def wear(self, pix):
        self.pix, self._fits = pix, None
        self.area.queue_draw()

    def dim(self, on):
        if on != self.away:
            self.away = on
            self.area.queue_draw()

    def _draw(self, w, cr):
        a = w.get_allocation()
        rounded(cr, a.width, a.height, 11)
        cr.clip()
        if self.pix is not None:
            if self._fits is None:  # made smaller once and well, instead of roughly on every draw
                s = w.get_scale_factor()
                small = self.pix.scale_simple(a.width * s, a.height * s, GdkPixbuf.InterpType.BILINEAR)
                self._fits = Gdk.cairo_surface_create_from_pixbuf(small, s, None)
            cr.set_source_surface(self._fits, 0, 0)
            cr.paint()
        else:  # no picture: its name, on a card
            Gdk.cairo_set_source_rgba(cr, Gdk.RGBA(0.2, 0.155, 0.17, 1))
            cr.paint()
            lay = w.create_pango_layout(self.name())
            lay.set_width((a.width - 20) * Pango.SCALE)
            lay.set_height(-6)
            lay.set_wrap(Pango.WrapMode.WORD_CHAR)
            lay.set_ellipsize(Pango.EllipsizeMode.END)
            lay.set_alignment(Pango.Alignment.CENTER)
            cr.move_to(10, max(10, (a.height - lay.get_pixel_size()[1]) / 2))
            cr.set_source_rgb(0.957, 0.922, 0.902)
            PangoCairo.show_layout(cr, lay)
        far = self.far()
        if far:
            cr.set_source_rgba(0, 0, 0, 0.6)
            cr.rectangle(0, a.height - 6, a.width, 6)
            cr.fill()
            ctx = w.get_style_context()
            found, color = ctx.lookup_color("bright")
            Gdk.cairo_set_source_rgba(cr, color if found else Gdk.RGBA(0.898, 0.282, 0.302, 1))
            cr.rectangle(0, a.height - 6, max(4, a.width * far), 6)
            cr.fill()
        if self.away:
            cr.set_source_rgba(0.08, 0.06, 0.07, 0.68)
            cr.paint()
        return False


class Channel(Poster):
    """A TV channel: the poster of what's on now, with its number in the corner."""

    def about(self):
        ui.describe(self, f"Channel {self.t['id']}, {self.t['title']}", tv.line(self.t))
        about = kodi.told(self.t)[1]
        self.set_tooltip_text(tv.line(self.t) + f"\n\n{short(about)}" * bool(about))

    def name(self):
        return tv.called(self.t["on"], self.t["show"])

    def far(self):
        return tv.far(self.t)

    def now(self, t):
        """What's on may be something else by now. True if it is."""
        new, self.t = t["on"] is not self.t["on"], t
        self.about()
        self.area.queue_draw()
        return new

    def _draw(self, w, cr):
        super()._draw(w, cr)
        lay = w.create_pango_layout("")
        lay.set_markup(f"<b>{self.t['id']}</b>")
        wide, high = lay.get_pixel_size()
        box = max(wide + 14, high + 6)
        cr.translate(7, 7)
        cr.set_source_rgba(0.06, 0.04, 0.05, 0.82)
        rounded(cr, box, high + 6, 7)
        cr.fill()
        cr.move_to((box - wide) / 2, 3)
        cr.set_source_rgb(0.55, 1, 0.55)  # the green of an old TV
        PangoCairo.show_layout(cr, lay)
        return False


class More(Gtk.Button):
    """The last one in a row: all of them."""

    def __init__(self, text, count, fn):
        super().__init__(valign=Gtk.Align.START)
        ui.cls(self, "poster", "more")
        self.area = ui.vbox(ui.label(text, "b", x=0.5), ui.cls(ui.label(str(count), "dim", x=0.5, wrap=True), "small"), gap=4)
        self.area.set_valign(Gtk.Align.CENTER)
        self.face = ui.cls(Gtk.Box(), "more-face")
        self.face.pack_start(self.area, True, True, 0)
        self.add(ui.vbox(self.face, ui.label("", "small"), gap=5))
        self.connect("clicked", lambda *_: fn())
        ui.describe(self, f"{text}: {count}")

    def resize(self, w):
        self.face.set_size_request(w, w * 3 // 2)


class Section:
    """A heading, one row (or a few), and room for all of them once you ask."""
    tile = Poster

    def __init__(self, box, name, title, more="", lines=1):
        self.lines = lines
        self.box, self.name, self.more, self.items, self.extras = box, name, more, [], []
        self.row, self.grid = ui.Tiles(gap=GAP, row_gap=GAP), ui.hideable(ui.vbox(gap=GAP))
        self.shut = ui.hideable(ui.button("Close", box.back, "quiet"))
        self.shown, self.all, self.last = [], [], None  # the posters in the row, those in the grid, and the "All" tile
        self.story = ui.label("", "dim", "small", wrap=True)  # what the one you're on is about. Next to the heading, so nothing moves when it comes and goes
        self.story.set_lines(2)
        self.story.set_ellipsize(Pango.EllipsizeMode.END)
        self.story.set_valign(Gtk.Align.CENTER)
        head = Gtk.Box(spacing=18)
        head.pack_start(ui.label(title, "h"), False, False, 0)
        head.pack_start(self.story, True, True, 0)
        head.pack_end(self.shut, False, False, 0)
        self.widget = ui.hideable(ui.vbox(head, self.row, self.grid, gap=9))
        lay = self.story.create_pango_layout("X\nX")
        self.story.set_size_request(-1, lay.get_pixel_size()[1])

    def tell(self, p):
        """p: the poster you're on, or None."""
        name, about = kodi.told(p.t, self.name == "keep") if p is not None else ("", "")
        self.story.set_markup(f"<b>{GLib.markup_escape_text(name)}</b>  {GLib.markup_escape_text(about)}" if about else "")

    def text(self, t):
        return kodi.line(t) if self.name == "keep" else t["title"]

    def fill(self, first, all_=(), extras=()):
        """first: what goes in the row. all_: everything, for the grid, by name."""
        self.items, self.extras = list(all_), list(extras)
        self.row.clear()
        self.shown = [self.tile(self.box, t, self.text(t)) for t in first[:MOST * self.lines]]
        self.last = self._last()
        for p in self.shown + [self.last] * bool(self.last):
            self.row.put(p)
        self.row.show_all()
        self.widget.set_visible(bool(self.shown))
        if self.open:
            self._fill_grid()

    def _last(self):
        return More(self.more, len(self.items), lambda: self.box.open_all(self)) if self.more and self.items else None

    @property
    def open(self):
        return self.grid.get_visible()

    def _fill_grid(self):
        for c in self.grid.get_children():
            c.destroy()
        self.all = []
        for title, some in (("", self.items), ("Extras", self.extras)):
            if some:
                tiles = ui.Tiles(gap=GAP, row_gap=GAP)
                for t in some:
                    p = Poster(self.box, t, t["title"])
                    self.all.append(p)
                    tiles.put(p)
                if title:
                    self.grid.pack_start(ui.label(title, "b"), False, False, 0)
                self.grid.pack_start(tiles, False, False, 0)
        for c in self.grid.get_children():
            c.show_all()

    def unfold(self, on):
        if on:
            self._fill_grid()
        self.grid.set_visible(on)
        self.row.set_visible(not on)
        self.shut.set_visible(on)
        if not on:
            for c in self.grid.get_children():
                c.destroy()
            self.all = []

    def posters(self):
        return self.all if self.open else self.shown

    def arrange(self, n, w):
        if self.open:
            for tiles in self.grid.get_children():
                if isinstance(tiles, ui.Tiles):
                    tiles.set_columns(n)
            for p in self.all:
                p.resize(w)
        room = n * self.lines - bool(self.last)
        there = self.shown[:room] + [self.last] * bool(self.last)
        for p in self.shown:
            p.set_visible(p in there)
        self.row.tiles = there + [p for p in self.shown if p not in there]  # what doesn't fit goes last, hidden
        self.row.set_columns(n)
        for p in there:
            p.resize(w)


class Channels(Section):
    tile = Channel

    def _last(self):
        return More("TV guide", "All channels", self.box.open_guide) if self.shown and self.box.tv_page() else None


class Panel:
    """What's in a show: go on where you were, or pick a season and an episode."""

    def __init__(self, box):
        self.box, self.t, self.section, self.season = box, None, None, 0
        self.name = ui.label("", "h")
        self.name.set_ellipsize(Pango.EllipsizeMode.END)
        shut = ui.button("Close", box.back, "quiet")
        self.go = Gtk.Button(halign=Gtk.Align.START)
        self.words = ui.label("", "b")
        self.words.set_ellipsize(Pango.EllipsizeMode.END)
        self.go.add(ui.hbox(ui.Icon("play", 18), self.words, gap=10))
        self.go.connect("clicked", lambda *_: box.play(kodi.plays(self.t)))
        ui.cls(self.go, "keep-on")
        self.story = ui.hideable(ui.label("", "dim", wrap=True))  # what the show is about, or the episode you're on
        self.story.set_lines(3)
        self.story.set_ellipsize(Pango.EllipsizeMode.END)
        self.story.set_yalign(0)
        self.seasons, self.tabs = ui.Flow(gap=6, row_gap=6), {}
        self.list, self.rows = ui.Tiles(gap=14, row_gap=2), []
        self.widget = ui.hideable(ui.cls(ui.vbox(ui.hbox(self.name, shut, expand_first=True), self.story, self.go, self.seasons, self.list, gap=12), "card"))
        self._filling = False

    def show(self, t, section):
        self.t, self.section = t, section
        nxt = kodi.plays(t)
        put(self.name, t["title"])
        put(self.words, f"{'Continue' if t['last'] else 'Start with'} {kodi.number(nxt)} · {nxt['title']}" + (f" · {kodi.left(nxt)}" if kodi.far(nxt) else ""))
        ui.describe(self.go, self.words.get_text())
        self.story.set_visible(bool(t["about"]) or any(e["about"] for e in t["episodes"]))
        self.story.set_size_request(-1, self.story.create_pango_layout("X\nX\nX").get_pixel_size()[1])  # (always as high, or the episodes would move)
        self.tell(None)
        self.seasons.clear()
        self.tabs = {}
        for s in sorted({e["season"] for e in t["episodes"]}, key=lambda s: (s == 0, s)):  # the specials last
            b = self.tabs[s] = Gtk.ToggleButton(label=f"Season {s}" if s else "Specials")
            b.connect("toggled", self._picked, s)
            self.seasons.put(ui.cls(b, "chip"))
        self.seasons.show_all()
        was = self.box.seasons.get(t["id"])  # the one you were in last
        self.pick(was if was in self.tabs else nxt["season"])
        self.widget.show()

    def tell(self, e):
        """e: the episode you're on, or None."""
        name, about = kodi.told(e) if e and e["about"] else ("", self.t["about"] if self.t else "")
        self.story.set_markup(f"<b>{GLib.markup_escape_text(name)}</b>  " * bool(name) + GLib.markup_escape_text(about))

    def _picked(self, _b, s):
        if not self._filling:
            self.box.seasons[self.t["id"]] = s
            self.pick(s)

    def pick(self, s):
        self.season = s
        self._filling = True
        for k, b in self.tabs.items():
            b.set_active(k == s)
        self._filling = False
        self.list.clear()
        self.rows = []
        for e in (e for e in self.t["episodes"] if e["season"] == s):
            name = ui.label(f"{e['episode']}.  {e['title']}")
            name.set_ellipsize(Pango.EllipsizeMode.END)
            how = kodi.left(e) if kodi.far(e) else "Seen" if kodi.seen(e) else ""
            b = Gtk.Button()
            b.t = e
            b.add(ui.hbox(name, ui.label(how, "dim", "small"), expand_first=True))
            b.connect("clicked", lambda _b, e=e: self.box.play(e))
            b.connect("button-press-event", lambda b, ev: ev.button == 3 and self.box.menu(b, ev))
            b.connect("popup-menu", lambda b: self.box.menu(b, None))
            for sig, on in (("focus-in-event", True), ("focus-out-event", False), ("enter-notify-event", True), ("leave-notify-event", False)):
                b.connect(sig, lambda _w, _ev, on=on, e=e: (self.tell(e if on else None), False)[1])
            self.rows.append(b)
            self.list.put(ui.describe(ui.cls(b, "tile"), name.get_text(), how))
        self.list.show_all()
        self.box.moved()

    def turn(self, by):
        """The season before or after. Returns its button."""
        keys = list(self.tabs)
        s = self.box.seasons[self.t["id"]] = keys[(keys.index(self.season) + by) % len(keys)]
        self.pick(s)
        return self.tabs[self.season]


class WatchBox:
    # shared by the one on Home and the one on Media
    seasons = {}      # {show: the season you were in last}, until Tech Station closes
    pics = {}         # {path: its picture}
    tv_on = None      # tv.Television while that plays in Kodi
    playing = False   # from the press until it's over

    def __init__(self, app, moved, tinted, reveal, roomy=False):
        """roomy: bigger posters and more of them. moved(): something came, went or changed size. tinted(two colors or None): the room should follow. reveal(widget): bring it
        into view."""
        self.app, self.moved, self.tinted, self.reveal = app, moved, tinted, reveal
        self.on = self._busy = self._again = False
        self.stamp, self.lib, self.key, self.off = None, None, None, set()
        self._batch = 0                       # which round of loading pictures this is
        self._near = self._due = self._rest = self._clock = 0
        self._back_to = None                  # (section, show, episode, when you last played that show): where you land once it's over
        self._land_on = None                  # (section, kind, id): the same for a movie or a channel, from the TV
        self.monitor, self._sigs = None, []
        self.note = ui.hideable(ui.label("", "warnc", "small", wrap=True))
        self.keep, self.tv = Section(self, "keep", "Keep watching"), Channels(self, "tv", "On TV now", lines=3)
        self.small, lines = (ROOMY, LINES) if roomy else (SMALL, 1)
        self.shows = Section(self, "shows", "TV shows", "All shows", lines)
        self.movies = Section(self, "movies", "Movies", "All movies", lines)
        self.sections = (self.keep, self.tv, self.shows, self.movies)
        self.panel, self.came = Panel(self), None  # (which title you came from when something opened)
        self.setup, x = ui.card()  # no Kodi, or nothing in it
        self.set_title, self.set_text = ui.label("", "h"), ui.label("", "dim", wrap=True)
        self.set_go = ui.button("", self._set_up, "go")
        self.set_go.set_halign(Gtk.Align.START)
        for w in (self.set_title, self.set_text, self.set_go):
            x.pack_start(w, False, False, 0)
        ui.hideable(self.setup)
        self.roomy, self.start, self.none = roomy, None, True  # (start: how to start Kodi, none: there isn't one)
        self.widget = ui.hideable(ui.vbox(self.setup, self.note, *[s.widget for s in self.sections], gap=24))
        self.columns, self.wide, self.room = MOST, self.small, 0

    # ------------------------------------------------------------ staying up to date
    def shown(self):
        self.on = True
        if self.monitor is None and not su.FAKE:
            self.monitor = Gio.VolumeMonitor.get()
        if self.monitor and not self._sigs:
            self._sigs = [self.monitor.connect(s, self._changed) for s in ("mount-added", "mount-removed")]
        if not self._clock:
            self._clock = GLib.timeout_add_seconds(CLOCK, self._tick)
        self.look()

    def hidden(self):
        self.on = False
        if self._clock:
            GLib.source_remove(self._clock)
            self._clock = 0
        for s in self._sigs:
            self.monitor.disconnect(s)
        self._sigs = []
        for src in (self._due, self._rest):
            if src:
                GLib.source_remove(src)
        self._due = self._rest = 0
        self.tinted(None)

    def _changed(self, *_):
        if not self._due:
            self._due = GLib.timeout_add(SETTLE, self._settled)

    def _settled(self):
        self._due = 0
        self.look()
        return False

    def _tick(self):
        """Time goes by on TV."""
        if self.lib and not self.playing:
            self._now_on()
        return True

    def _now_on(self):
        on = tv.guide(self.lib)
        if [(c["id"], c["title"]) for c in on] != [(p.t["id"], p.t["title"]) for p in self.tv.shown]:
            here = self._name_of(self.app.win.get_focus()) if self.app.win else None
            self.tv.fill(on)
            if self.room:
                self.arrange(self.room)
            self._load()
            if here and here[0] == "tv":
                self._land(here)
            self.moved()
        elif any([p.now(c) for p, c in zip(self.tv.shown, on)]):
            self._load()
        for p in self.tv.shown:
            p.dim(kodi.outside(p.t["on"]["file"]) in self.off)

    def look(self):
        """Did Kodi write something down, did a drive come or go? Quick when nothing changed."""
        if not su.conf_get("home_watch", True):
            self.stamp = self.lib = self.key = None
            return self._fill()
        if self._busy:
            self._again = True
            return
        self._busy, was, lib = True, self.stamp, self.lib

        def work():
            now = kodi.stamp()
            new = lib if now == was and lib is not None else kodi.read() if now else None
            return now, new, kodi.unplugged(new) if new else set(), None if new else kodi.installed()

        def done(r):
            self._busy = False
            if isinstance(r, Exception):  # Kodi is writing to it right now. Later, then
                print("home movies:", r)
            else:
                self.stamp, self.lib, self.off, self.start = r
                if self.lib and WatchBox.tv_on:  # what's new gets on there too
                    WatchBox.tv_on.lib = self.lib
                if self.on:
                    self._fill()
            if self._again:
                self._again = False
                self.look()
        su.background(work, done)

    # ------------------------------------------------------------ drawing
    def _fill(self):
        lib = self.lib
        there = bool(lib) or self._ask_for_kodi()
        self.setup.set_visible(not lib)
        if self.widget.get_visible() != there:
            self.widget.set_visible(there)
            self.moved()
        if not lib:
            self.back(quiet=True)
            self.key = None
            for w in (self.note, *[s.widget for s in self.sections]):
                w.hide()
            return
        put(self.note, f"{' and '.join(sorted(shelf.folder_name(d) for d in self.off))} isn't plugged in, so what's on it can't play right now." if self.off else "")
        self.note.set_visible(bool(self.off))
        if self.key != id(lib):
            self.key = id(lib)
            here = self._name_of(self.app.win.get_focus()) if self.app.win else None
            new = sorted(lib["movies"], key=lambda m: m["added"], reverse=True)
            recent = sorted(lib["shows"], key=lambda s: (s["last"], s["added"]), reverse=True)
            self.keep.fill(lib["keep"])
            self.tv.fill([])
            self.shows.fill(recent, lib["shows"])
            self.movies.fill(new, lib["movies"], lib["extras"])
            if self.panel.t:  # still open: the same show, as it is now
                t = next((s for s in lib["shows"] if s["id"] == self.panel.t["id"]), None)
                if t:
                    season = self.panel.season
                    self._put_panel(t, self.panel.section)
                    if season in self.panel.tabs:
                        self.panel.pick(season)
                else:
                    self.back(quiet=True)
            if self.room:
                self.arrange(self.room)
            self._load()
            if here and not self._back_to and not self._land_on:
                self._land(here)
            self.moved()
        if self._back_to and not self.playing:
            self._come_back()
        for p in self._posters():
            p.dim(kodi.outside(kodi.plays(p.t)["file"]) in self.off)
        self._now_on()
        if self._land_on and not self.playing:
            name, self._land_on = self._land_on, None
            to = self._spot_of(name) or self._spot_of(("movies", *name[1:]))
            if to is not None:
                self._go_to(to, to)

    def _ask_for_kodi(self):
        """What to do if there's nothing to show. True if there's something to say about it."""
        if su.FAKE or not su.conf_get("home_watch", True):
            return False
        self.none = self.start is None
        if self.none:
            put(self.set_title, "Kodi is missing")
            put(self.set_text, "Your movies, your shows and the TV channels need it. The installer gets it for you, and asks for your password.")
            self.set_go.set_label("Install Kodi")
            return True
        put(self.set_title, "Kodi doesn't know your movies and shows yet")
        put(self.set_text, "In Kodi: Videos → Files → Add videos…, pick the folder they're in, and say if it's movies or TV shows. You do that once. After that, "
            "what's new on your drive gets in by itself.")
        self.set_go.set_label("Open Kodi")
        return self.roomy  # (only on Media: Home doesn't nag)

    def _set_up(self):
        if self.none:
            return self.app.page("settings").run_installer("--yes")
        try:
            subprocess.Popen(self.start, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            self.app.say(f"Couldn't open Kodi: {e.strerror}")

    def _posters(self):
        return [p for s in self.sections for p in s.shown + s.all]

    def _name_of(self, w):
        """(section, kind, id) of the poster you're on, so you can land on it again when they're new ones. In an open show: the episode,
        or the season."""
        for s in self.sections:
            for p in s.posters():
                if p is w:
                    return s.name, p.t["kind"], p.t["id"]
            if w is not None and w is s.last:
                return s.name, "", 0
        if w is None or not w.is_ancestor(self.panel.widget):
            return None
        if w in self.panel.rows:
            return "panel", "episode", w.t["id"]
        return next((("panel", "season", s) for s, b in self.panel.tabs.items() if b is w), ("panel", "", 0))

    def _land(self, name):
        """Back to the same title, or to the first of its row if it moved on."""
        to = self._spot_of(name)
        if to is not None:
            GLib.idle_add(lambda: (to.get_mapped() and self._focus(to), False)[1])

    def _spot_of(self, name):
        """The button of that title, or else the first of its row. None if there's nothing. name: from _name_of()."""
        section = next((s for s in self.sections if s.name == name[0]), None)
        if name[0] == "panel":
            to = self._in_panel(*name[1:]) if self.panel.t else None
        elif section is None:
            to = None
        elif not name[1] and section.last and not section.open:
            to = section.last
        else:
            some = [p for p in section.posters() if p.get_visible()]
            to = next((p for p in some if (p.t["kind"], p.t["id"]) == name[1:]), None) or (some[0] if some else None)
        return to

    def _in_panel(self, kind, i):
        """The button of that episode or season in the open show, or else the one to go on with."""
        return next((b for b in self.panel.rows if b.t["id"] == i), self.panel.go) if kind == "episode" else \
            self.panel.tabs.get(i, self.panel.go) if kind == "season" else self.panel.go

    def _load(self):
        """The pictures, off the GTK thread. Only those of posters that are there."""
        self._batch += 1
        batch, s = self._batch, self.widget.get_scale_factor()
        w, h = BIGGEST * s * 7 // 8, BIGGEST * s * 7 // 8 * 3 // 2
        want = {}
        for p in self._posters():
            path = p.t["poster"]
            if path in self.pics:
                p.wear(self.pics[path])
            elif path:
                want.setdefault(path, []).append(p)

        def work():
            for path in want:
                if batch != self._batch:
                    return
                GLib.idle_add(got, path, poster(path, w, h))

        def got(path, pix):
            self.pics[path] = pix
            if batch == self._batch:
                for p in want[path]:
                    p.wear(pix)
            return False
        if want:
            threading.Thread(target=work, daemon=True).start()

    def arrange(self, room):
        self.room = room
        n = max(FEWEST, min(MOST, int((room + GAP) // (ui.px(self.small) + 2 * ui.px(PAD) + GAP))))
        self.columns, self.wide = n, max(60, min(ui.px(BIGGEST), int((room - GAP * (n - 1)) // n) - 2 * ui.px(PAD)))
        for s in self.sections:
            s.arrange(n, self.wide)
        self.panel.list.set_columns(max(1, int(room // (ui.chars_wide(self.widget, EPISODE) + 30))))

    # ------------------------------------------------------------ opening and closing
    def press(self, p):
        p.grab_focus()  # where you are, so you can come back to it
        if p.t["kind"] == "channel":
            self.switch_on(p.t)
        elif p.t["kind"] == "show" and p in self.shows.shown + self.shows.all:
            self.open_show(p.t, self.shows)
        else:
            self.play(kodi.plays(p.t))

    def open_show(self, t, section):
        self.came = (section.name, "show", t["id"])
        self._put_panel(t, section)
        self.moved()
        self._go_to(self.panel.go, self.panel.widget)

    def _put_panel(self, t, section):
        """Under that row. Or under your shows, if it isn't in that row any more: a show you finished leaves Keep watching."""
        if not any(p.t["kind"] == "show" and p.t["id"] == t["id"] for p in section.posters()):
            section = self.shows
        parent = self.panel.widget.get_parent()
        if parent is not section.widget:
            if parent:
                parent.remove(self.panel.widget)
            section.widget.pack_start(self.panel.widget, False, False, 0)
        self.panel.show(t, section)

    def _come_back(self):
        """You watched an episode, and it's over: the show is open in that season, and you're on the episode you watched last, so the
        next one is a press away. (Kodi may have gone on by itself, so that can be another one than you started.)"""
        (name, show, episode, before), self._back_to = self._back_to, None
        t = next((s for s in self.lib["shows"] if s["id"] == show), None)
        if t is None:
            return
        e = kodi.latest(t)
        if e is None or e["last"] == before:  # Kodi doesn't write down a short look
            e = next((x for x in t["episodes"] if x["id"] == episode), None) or kodi.plays(t)
        self.seasons[show] = e["season"]
        if self.panel.t is None or self.panel.t["id"] != show:
            self.came = (name, "show", show)
        self._put_panel(t, next(s for s in self.sections if s.name == name))
        self.moved()
        self._go_to(self._in_panel("episode", e["id"]), self.panel.widget)

    def open_all(self, section):
        self._shut_panel()
        for s in self.sections:
            if s.open:
                s.unfold(False)
        self.came = (section.name, "", 0)
        section.unfold(True)
        self.arrange(self.room)
        for p in section.all:
            p.dim(kodi.outside(kodi.plays(p.t)["file"]) in self.off)
        self._load()
        self.moved()
        self._go_to(section.all[0], section.all[0])

    def _go_to(self, w, whole):
        """Once it has its place."""
        def go(tries=20):
            if w.get_mapped() and w.get_allocated_width() > 1:
                self._focus(w)
                self.reveal(whole)
                if w is not whole:  # (a long season is higher than the window)
                    self.reveal(w)
            elif tries:
                GLib.timeout_add(30, lambda: go(tries - 1))
            return False
        GLib.timeout_add(30, go)

    def _focus(self, w):
        """The keyboard goes there, and the controller's ring with it."""
        w.grab_focus()
        nav = getattr(self.app, "nav", None)
        if nav:
            nav.follow()

    def _shut_panel(self):
        there = self.panel.t is not None
        self.panel.t = None
        self.panel.widget.hide()
        return there

    def back(self, quiet=False):
        """Close what's open, the last thing first. True if there was something. You land on what you came from."""
        if self._shut_panel():
            to, self.came = self.came, None
            if self.shows.open:
                self.came = ("shows", "", 0)
        else:
            s = next((s for s in self.sections if s.open), None)
            if s is None:
                return False
            s.unfold(False)
            self.arrange(self.room)
            to, self.came = (s.name, "", 0), None
        self.moved()
        if to and not quiet:
            self._land(to)
        return True

    # ------------------------------------------------------------ the controller (padnav.py asks)
    def title_at(self, w):
        """What □ would start over: the movie or episode this button is about."""
        if w is self.panel.go and self.panel.t:
            return kodi.plays(self.panel.t)
        t = getattr(w, "t", None)
        return kodi.plays(t) if t and w.is_ancestor(self.widget) else None

    def inside(self, w):
        """Is w in something ○ can close?"""
        return w is not None and any(w.is_ancestor(x) for x in [self.panel.widget] * bool(self.panel.t) + [s.grid for s in self.sections if s.open])

    def jumps(self, w):
        """What L1 and R1 do here: "Season", "Letter" or ""."""
        if w is None:
            return ""
        return "Season" if self.panel.t and w.is_ancestor(self.panel.widget) else "Letter" if any(w in s.all for s in self.sections) else ""

    def jump(self, w, by):
        """The button to go to: another season, or the first title with the next or previous letter."""
        if self.jumps(w) == "Season":
            return self.panel.turn(by)
        def under(p):
            return "Extras" if p.t.get("extra") else kodi.letter(p.t["title"])
        s = next(s for s in self.sections if w in s.all)
        letters = list(dict.fromkeys(under(p) for p in s.all))
        to = letters[(letters.index(under(w)) + by) % len(letters)]
        return next(p for p in s.all if under(p) == to)

    # ------------------------------------------------------------ playing
    def tv_page(self):
        """The TV tab, if it can play things."""
        page = self.app.page("tv")
        return page if hasattr(page, "put_on") and mpvlib.lib() is not None else None

    def on_tv(self, t=None):
        """The TV page, if that's where t plays. Not if you'd rather have Kodi, or if only Kodi can play it (a disc, or something on your network)."""
        return self.tv_page() if su.conf_get("watch_on", "tv") != "kodi" and (t is None or tv.plain(t)) else None

    def play(self, t, over=False, where=""):
        """where: "tv" or "kodi", if you say so this time. Or else what's in Settings."""
        page = self.tv_page() if where == "tv" else None if where == "kodi" else self.on_tv(t)
        if page:
            return self._play_on_tv(page, t, over)
        if self.playing:
            return self.app.say("Kodi is still busy with the last one.")
        drive = kodi.outside(t["file"])
        if drive in self.off:
            return self.app.say(f"{t['title']} is on {shelf.folder_name(drive)}. Plug it in and try again.")
        WatchBox.playing = True
        self._remember(t)
        self.app.say(f"Starting {t['title']} in Kodi…" if not kodi.far(t) or over else f"Continuing {t['title']} in Kodi…")
        if su.FAKE:
            WatchBox.playing, self._back_to = False, None
            return

        def work():
            quiet_music()
            return kodi.play(t, over, bool(su.conf_get("watch_full", True)))

        def done(r):
            if isinstance(r, Exception):
                WatchBox.playing, self._back_to = False, None
                if not isinstance(r, kodi.Trouble):
                    print("kodi:", r)
                return self.app.say(str(r) if isinstance(r, kodi.Trouble) else "Kodi didn't want to. Try it from Kodi itself.")
            su.background(window_of_kodi, lambda xid: bring_forward(xid, self.app.win))
            su.background(lambda: self._wait(r), self._over)
        su.background(work, done)

    def _remember(self, t):
        """Where you land when an episode is over."""
        self._back_to = self._land_on = None
        if t["kind"] == "episode":
            section = self.panel.section if self.panel.t and self.panel.t["id"] == t["show"] else self._row_you_are_in()
            last = kodi.latest(next((s for s in self.lib["shows"] if s["id"] == t["show"]), {"episodes": []}))
            self.seasons[t["show"]] = t["season"]
            self._back_to = section.name, t["show"], t["id"], last and last["last"]

    def _play_on_tv(self, page, t, over):
        """On our own TV. It goes on from where you were, and you can flip to a channel from there."""
        if self.playing:
            return self.app.say("Kodi is still busy with the last one.")
        drive = kodi.outside(t["file"])
        if drive in self.off:
            return self.app.say(f"{t['title']} is on {shelf.folder_name(drive)}. Plug it in and try again.")
        win = self.app.win
        self._remember(t)
        if t["kind"] == "movie":
            here = self._name_of(win.get_focus())
            self._land_on = here if here and here[1] else ("movies", "movie", t["id"])
        came = win.stack.get_visible_child_name()
        win.go("tv")
        page.put_on(t, next((s for s in self.lib["shows"] if s["id"] == t["show"]), None) if t["kind"] == "episode" else None, over, came)

    def open_guide(self):
        """What's on now and later, on all channels."""
        page = self.tv_page()
        if page and not self.playing:
            self.app.win.go("tv")
            page.come_for_guide()

    def switch_on(self, ch):
        """The TV, on that channel."""
        page = self.on_tv()
        if page and not self.playing:
            self.app.win.go("tv")
            return page.put_channel(ch["id"])
        if self.playing:
            return self.app.say("Kodi is still busy with the last one.")
        drive = kodi.outside(ch["on"]["file"])
        if drive in self.off:
            return self.app.say(f"Most of this is on {shelf.folder_name(drive)}. Plug it in and try again.")
        WatchBox.playing, self._back_to = True, None
        self.app.say(f"Channel {ch['id']}, {ch['title']}…")
        if su.FAKE:
            WatchBox.playing = False
            return
        box = WatchBox.tv_on = tv.Television(self.lib, ch["id"])

        def on_air():
            GLib.idle_add(lambda: (su.background(window_of_kodi, lambda xid: bring_forward(xid, self.app.win)), False)[1])

        def work():
            quiet_music()
            wrong = ""
            try:
                box.watch(bool(su.conf_get("watch_full", True)), on_air)
            except kodi.Trouble as e:
                wrong = str(e)
            closed = box.ours is not None and bool(su.conf_get("watch_back", True))
            if closed:
                kodi.close(box.ours)
            return closed, wrong

        def done(r):
            WatchBox.tv_on = None
            if isinstance(r, Exception):
                print("tv:", r)
                r = False, "The TV didn't want to. Try something from its poster."
            if r[1]:
                self.app.say(r[1])
            self._over(r[0])
            self._now_on()
            if r[0]:  # on the channel you ended on
                self._land(("tv", "channel", box.n))
        su.background(work, done)

    @staticmethod
    def _wait(ours):
        """Until it's over. The Kodi we opened gets closed again; one that was open already stays."""
        kodi.wait_till_over()
        if ours is None or not su.conf_get("watch_back", True):
            return False
        kodi.close(ours)
        return True

    def _over(self, closed):
        WatchBox.playing, win = False, self.app.win
        if closed is True and win:
            win.present_with_time(now_for(win))
        elif win and win.is_active():  # you're back already, and busy with something else
            self._back_to = None
        self.look()

    def _row_you_are_in(self):
        w = self.app.win.get_focus() if self.app.win else None
        return next((s for s in self.sections if w is not None and w.is_ancestor(s.widget)), self.shows)

    def menu(self, w, ev):
        t = self.title_at(w)
        if t is None:
            return False
        w.grab_focus()
        m = Gtk.Menu()
        if isinstance(w, Channel):
            it = Gtk.MenuItem(label="Switch on")
            it.connect("activate", lambda *_: self.switch_on(w.t))
            m.append(it)
            choices = (("Watch this from the start", True),)
        else:
            choices = ((f"Continue, {kodi.left(t)}" if kodi.far(t) else "Play", False), ("Start over", True))
        for text, over in choices:
            it = Gtk.MenuItem(label=text)
            it.connect("activate", lambda *_a, over=over: self.play(t, over))
            m.append(it)
        if self.tv_page() and tv.plain(t):  # the other one, just this time
            other = "kodi" if self.on_tv(t) else "tv"
            it = Gtk.MenuItem(label="Play in Kodi" if other == "kodi" else "Play on the TV")
            it.connect("activate", lambda *_a: self.play(t, False, other))
            m.append(it)
        m.show_all()
        m.attach_to_widget(self.widget)
        m.connect("selection-done", lambda m: GLib.idle_add(lambda: (m.destroy(), False)[1]))
        if ev is not None:
            m.popup_at_pointer(ev)
        else:
            m.popup_at_widget(w, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)
            m.select_first(False)
        return True

    # ------------------------------------------------------------ the room in its colors
    def rest(self, p):
        """You're on this poster, or on none. After a moment the room follows, so passing by doesn't flicker."""
        if self._rest:
            GLib.source_remove(self._rest)

        def now():
            self._rest = 0
            for s in self.sections:
                s.tell(p if p in s.posters() else None)
            self.tinted(tint(p.pix) if p is not None and p.pix is not None else None)
            return False
        self._rest = GLib.timeout_add(REST, now)


# ------------------------------------------------------------------ around it
def quiet_music():
    """Pause what's playing: two soundtracks at once is no fun. Not on the GTK thread."""
    try:
        some = [p["name"] for p in players.everyone() if p["playing"] and OURS not in p["name"].lower()]
    except GLib.Error as e:
        return print("pause for the movie:", e)
    for name in some:  # one that won't doesn't keep the others going
        try:
            players.pause(name)
        except GLib.Error as e:
            print("pause for the movie:", name, e)


def window_of_kodi():
    """The number of Kodi's window, or None. (xprop comes with Mint. Without it, Kodi comes forward by itself or not.)"""
    rc, out, _ = su.run(["xprop", "-root", "_NET_CLIENT_LIST"], timeout=4)
    for xid in reversed([x.strip(" ,") for x in out.partition("#")[2].split()] if rc == 0 else []):
        if OURS in su.run(["xprop", "-id", xid, "WM_CLASS"], timeout=4)[1].lower():
            return int(xid, 16)
    return None


def x11():
    """GDK's X11 half, or None (on Wayland, or without it)."""
    try:
        import gi
        gi.require_version("GdkX11", "3.0")
        from gi.repository import GdkX11
        return GdkX11 if isinstance(Gdk.Display.get_default(), GdkX11.X11Display) else None
    except (ImportError, ValueError):
        return None


def now_for(win):
    """The screen's own clock. Window managers ignore a window that asks for attention without a recent time."""
    gx, w = x11(), win.get_window()
    if gx is None or w is None:
        return Gdk.CURRENT_TIME
    w.set_events(w.get_events() | Gdk.EventMask.PROPERTY_CHANGE_MASK)  # it hears the time that way. Without this it waits forever
    return gx.x11_get_server_time(w)


def bring_forward(xid, win):
    """Kodi's window in front, for when it was open already behind ours. win: a window of our own."""
    gx = x11()
    if gx is None or not isinstance(xid, int) or win is None or win.get_window() is None:
        return
    w = gx.X11Window.foreign_new_for_display(Gdk.Display.get_default(), xid)
    if w is not None:
        w.focus(now_for(win))
