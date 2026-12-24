"""What's playing, at the top of Home: the cover, the song, who it's by and the album, with back, pause and next. Only there
while a player is open."""
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango

import players as pl
import sysutil as su
import ui
from pages.devicebox import put

COVER = 92         # pixels
SETTLE = 200       # ms: a new song comes as several changes in a row
MOST = 50e6        # pixels in a cover before we refuse to open it


def picture(data, size):
    """The middle square of a picture, about size pixels wide. None if it can't be read. (Fine off the GTK thread.)"""
    loader = GdkPixbuf.PixbufLoader()

    def sized(_l, w, h):
        if w * h > MOST:
            return loader.set_size(1, 1)
        k = size / max(1, min(w, h))
        if k < 1:
            loader.set_size(max(1, round(w * k)), max(1, round(h * k)))
    loader.connect("size-prepared", sized)
    try:
        loader.write(data)
        loader.close()
    except GLib.Error as e:
        print("cover:", e)
        try:
            loader.close()
        except GLib.Error:
            pass
        return None
    pix = loader.get_pixbuf()
    if pix is None or pix.get_width() < 2:
        return None
    side = min(pix.get_width(), pix.get_height())
    return pix.new_subpixbuf((pix.get_width() - side) // 2, (pix.get_height() - side) // 2, side, side)


class Cover(Gtk.DrawingArea):
    """The album cover with round corners, or a note when there isn't one."""

    def __init__(self):
        super().__init__(valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        self.set_size_request(COVER, COVER)
        self.pix = None
        self.note = ui.Icon("music", 36)
        self.connect("draw", self._draw)

    def set(self, pix):
        self.pix = pix
        self.queue_draw()

    def _draw(self, w, cr):
        a, r, turn = w.get_allocation(), 8, 3.14159 / 2
        for i, (x, y) in enumerate(((a.width - r, r), (a.width - r, a.height - r), (r, a.height - r), (r, r))):
            cr.arc(x, y, r, (i - 1) * turn, i * turn)
        cr.close_path()
        cr.clip()
        if self.pix is None:
            Gdk.cairo_set_source_rgba(cr, Gdk.RGBA(0.16, 0.15, 0.18, 1))
            cr.paint()
            shape = self.note.shape(w.get_scale_factor())
            if shape is not None:
                ctx = w.get_style_context()
                Gdk.cairo_set_source_rgba(cr, ctx.get_color(ctx.get_state()))
                cr.mask_surface(shape, (a.width - 36) / 2, (a.height - 36) / 2)
            return
        k = a.width / self.pix.get_width()
        cr.scale(k, k)
        Gdk.cairo_set_source_pixbuf(cr, self.pix, 0, 0)
        cr.paint()


class PlayerBox:
    def __init__(self, app):
        self.app, self.on, self.now = app, False, None
        self.chooser, self.watch = pl.Chooser(), pl.Watcher(self._changed)
        self._due = self._tick = 0
        self._loading = self._again = False
        self._art = None  # the cover that's showing, or on its way
        self.cover = Cover()
        self.open = Gtk.Button()
        self.open.add(self.cover)
        self.open.set_valign(Gtk.Align.CENTER)
        self.open.connect("clicked", lambda *_: self._ask(pl.show))
        ui.cls(self.open, "cover")
        self.where, self.title = ui.label("", "side-head"), ui.label("", "h")
        self.artist, self.album = ui.label(""), ui.label("", "dim", "small")
        for w in (self.where, self.title, self.artist, self.album):
            w.set_ellipsize(Pango.EllipsizeMode.END)
        self.at, self.length = ui.label("", "dim", "small"), ui.label("", "dim", "small")
        self.bar = ui.cls(ui.level(0), "thin")
        self.time = ui.hideable(ui.hbox(self.at, self.bar, self.length, gap=10))
        self.time.set_child_packing(self.bar, True, True, 0, Gtk.PackType.START)
        self.time.set_margin_top(4)
        for w in (self.artist, self.album):
            ui.hideable(w)
        text = ui.vbox(self.where, self.title, self.artist, self.album, self.time, gap=2)
        text.set_valign(Gtk.Align.CENTER)
        self.back = self._button("skip-back", "Previous", lambda: self._ask(lambda n: pl.skip(n, False)))
        self.play = self._button("pause", "Pause", lambda: self._ask(pl.toggle), 24)
        self.next = self._button("skip-forward", "Next", lambda: self._ask(pl.skip))
        keys = ui.hbox(self.back, self.play, self.next, gap=4)
        keys.set_valign(Gtk.Align.CENTER)
        row = Gtk.Box(spacing=16)
        row.pack_start(self.open, False, False, 0)
        row.pack_start(text, True, True, 0)
        row.pack_end(keys, False, False, 0)
        self.widget = ui.hideable(ui.cls(row, "card"))

    @staticmethod
    def _button(icon, name, fn, size=20):
        b = Gtk.Button(valign=Gtk.Align.CENTER)
        b.icon = ui.Icon(icon, size)
        b.add(b.icon)
        b.connect("clicked", lambda *_: fn())
        b.set_tooltip_text(name)
        return ui.describe(ui.cls(b, "quiet", "round"), name)

    # ------------------------------------------------------------ staying up to date
    def shown(self):
        self.on = True
        if not su.conf_get("home_music", True):
            self.watch.stop()
            return self._show(None)
        try:
            self.watch.start()
        except GLib.Error as e:
            print("home players:", e)
        if self.cover.pix is None:
            self._art = None  # try again: you may be online by now
        self.refresh()

    def hidden(self):
        self.on = False
        self.watch.stop()
        for src in (self._due, self._tick):
            if src:
                GLib.source_remove(src)
        self._due = self._tick = 0

    def _changed(self):
        if self.on and not self._due:
            self._due = GLib.timeout_add(SETTLE, self._settled)

    def _settled(self):
        self._due = 0
        self.refresh()
        return False

    def refresh(self):
        if self._loading:
            self._again = True
            return
        self._loading = True
        su.background(pl.everyone, self._got)

    def _got(self, all_):
        self._loading = False
        if self.on:
            self._show(None if isinstance(all_, Exception) or not su.conf_get("home_music", True) else self.chooser.pick(all_))
        if self._again:
            self._again = False
            self._changed()

    # ------------------------------------------------------------ drawing
    def _show(self, p):
        self.now = p
        self.widget.set_visible(p is not None)
        if p is not None:
            t, playing = p["track"], p["playing"]
            put(self.where, ("NOW PLAYING" if playing else "PAUSED") + " · " + p["app"].upper())
            put(self.title, t["title"])
            for w, text in ((self.artist, t["artist"]), (self.album, pl.album_line(t))):
                put(w, text)
                w.set_visible(bool(text))
            for w in (self.title, self.album):  # long ones are cut off
                w.set_tooltip_text(w.get_text())
            word = "Pause" if playing else "Play"
            if self.play.get_tooltip_text() != word:
                self.play.set_tooltip_text(word)
                ui.describe(self.play, word)
                self.play.icon.change("pause" if playing else "play")
            self.play.set_sensitive(p["toggle"])
            self.back.set_sensitive(p["back"])
            self.next.set_sensitive(p["next"])
            self.open.set_sensitive(p["raise"])
            self.open.set_tooltip_text(f"Open {p['app']}" if p["raise"] else None)
            ui.describe(self.open, f"Open {p['app']}")
            put(self.length, pl.clock(t["length"]))
            self._fetch(t["cover"])
        self._count()
        moving = p is not None and p["playing"] and pl.position(p) is not None
        if moving and not self._tick:
            self._tick = GLib.timeout_add(1000, self._count)
        elif not moving and self._tick:
            GLib.source_remove(self._tick)
            self._tick = 0

    def _count(self):
        at = pl.position(self.now) if self.now else None
        self.time.set_visible(at is not None)
        if at is not None:
            put(self.at, pl.clock(at))
            self.bar.set_value(at / self.now["track"]["length"])
        return True

    def _fetch(self, url):
        if url == self._art:
            return
        self._art = url
        if not url:
            return self.cover.set(None)
        size = COVER * max(1, self.cover.get_scale_factor())

        def work():
            data = pl.cover(url)
            return picture(data, size) if data else None

        def done(pix):
            if url == self._art:  # not if the song changed meanwhile
                self.cover.set(None if isinstance(pix, Exception) else pix)
        su.background(work, done)

    # ------------------------------------------------------------ the buttons
    def _ask(self, what):
        if self.now is None:
            return
        name, app = self.now["name"], self.now["app"]

        def done(r):
            if isinstance(r, Exception):
                self.app.say(f"{app} didn't answer.")
            self._changed()
        su.background(lambda: what(name), done)
