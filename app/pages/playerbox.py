"""What's playing, at the top of Home: the cover, the song, who it's by and the album, with back, pause and next. Only there
while a player is open."""
import colorsys
import math

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango

import albums
import players as pl
import privacy
import ratings
import sysutil as su
import ui
from pages.devicebox import put
from pages.soundbox import VolumeRow

COVER, BIG = 176, 240  # pixels, and when there's plenty of room
NONE = 96          # and without a cover: no need for a big empty square
SHORT, LONG = 56, 130  # the volume slider
NOTE = 56          # and the drawing when there is none
SETTLE = 60        # ms: a new song comes as several changes in a row
GLOW = 0.42        # how strongly the cover shines through the card, at most
BASE = (31, 24, 27)  # the card without it, the same as .card
BRIGHTEST = 52     # of 255: any lighter and the small text gets hard to read
SLICES, GREY = 24, 0.012  # hues we tell apart, and how little color still counts as black and white
LOOP_SAYS = {"None": "Loop is off", "Playlist": "Loops all of it", "Album": "Loops this album", "Track": "Loops this song"}
SHUFFLE_SAYS = {"tracks": "Shuffle is on: by song", "albums": "Shuffle is on: by album", "random": "Shuffle is on: random, so a song can come back soon"}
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


def glow(pix):
    """(a blurry little copy of the cover, how strongly to paint it). A white cover is held back so the text stays readable."""
    for n in (24, 5, 9, 18, 48):
        pix = pix.scale_simple(n, n, GdkPixbuf.InterpType.BILINEAR)
    px, row, n = pix.get_pixels(), pix.get_rowstride(), pix.get_n_channels()
    light = max(0.2126 * px[i] + 0.7152 * px[i + 1] + 0.0722 * px[i + 2]
                for y in range(48) for i in range(y * row, y * row + 48 * n, n))
    dark = 0.2126 * BASE[0] + 0.7152 * BASE[1] + 0.0722 * BASE[2]
    return pix, min(GLOW, (BRIGHTEST - dark) / max(1, light - dark)) if light > dark else GLOW


def tint(pix):
    """The cover's two strongest colors as [(r, g, b), (r, g, b)], or None if it's black and white. Only the color itself counts,
    not how light it is: a lamp in that color is always as bright, so what's written over it stays easy to read."""
    pix = pix.scale_simple(24, 24, GdkPixbuf.InterpType.BILINEAR)
    px, row, n = pix.get_pixels(), pix.get_rowstride(), pix.get_n_channels()
    much, strong = [0.0] * SLICES, [0.0] * SLICES  # by hue, all the way round
    for y in range(24):
        for i in range(y * row, y * row + 24 * n, n):
            h, s, v = colorsys.rgb_to_hsv(px[i] / 255, px[i + 1] / 255, px[i + 2] / 255)
            w = s * s * v
            much[int(h * SLICES) % SLICES] += w
            strong[int(h * SLICES) % SLICES] += w * s
    if sum(much) < 24 * 24 * GREY:
        return None

    def lamp(k):
        return tuple(round(c * 255) for c in colorsys.hsv_to_rgb((k + 0.5) / SLICES, min(0.8, max(0.45, strong[k] / much[k])), 1))
    first = max(range(SLICES), key=much.__getitem__)
    far = [k for k in range(SLICES) if min((k - first) % SLICES, (first - k) % SLICES) > SLICES // 8]
    second = max(far, key=much.__getitem__)
    return [lamp(first), lamp(second if much[second] > much[first] * 0.12 else first)]


def rounded(cr, w, h, r):
    turn = math.pi / 2
    for i, (x, y) in enumerate(((w - r, r), (w - r, h - r), (r, h - r), (r, r))):
        cr.arc(x, y, r, (i - 1) * turn, i * turn)
    cr.close_path()


class Cover(Gtk.DrawingArea):
    """The album cover with round corners, or a note when there isn't one."""

    def __init__(self):
        super().__init__(valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        self.set_size_request(COVER, COVER)
        self.wants, self.without = COVER, None  # how big it should be, and how big when there's no cover (None: the same)
        self.full = self.pix = self._ready = None  # (as big as it can get, the size it has now, and that the way the screen wants it)
        self.bare = False            # we looked, and there is none
        self.note = ui.Icon("music", NOTE)
        self.connect("draw", self._draw)

    def set(self, pix):
        self.full, self.bare = pix, pix is None
        self.resize(self.wants)
        self._fit()

    def resize(self, size):
        self.wants = size
        if self.bare and self.without:
            size = min(size, ui.px(self.without))
        if size != self.get_size_request()[0]:
            self.set_size_request(size, size)
            self._fit()

    def _fit(self):
        """Made smaller once and well, instead of roughly on every draw."""
        px = self.get_size_request()[0] * self.get_scale_factor()
        self.pix = self.full if self.full is None or self.full.get_width() <= px else \
            self.full.scale_simple(px, px, GdkPixbuf.InterpType.HYPER)
        self._ready = self.pix and Gdk.cairo_surface_create_from_pixbuf(self.pix, 1, None)
        self.queue_draw()

    def _draw(self, w, cr):
        a = w.get_allocation()
        rounded(cr, a.width, a.height, 14)
        cr.clip()
        if self.pix is None:
            Gdk.cairo_set_source_rgba(cr, Gdk.RGBA(0.2, 0.155, 0.17, 1))
            cr.paint()
            shape = self.note.shape(w.get_scale_factor())
            if shape is not None:
                ctx = w.get_style_context()
                Gdk.cairo_set_source_rgba(cr, ctx.get_color(ctx.get_state()))
                cr.mask_surface(shape, (a.width - ui.px(NOTE)) / 2, (a.height - ui.px(NOTE)) / 2)
            return
        k = a.width / self.pix.get_width()
        cr.scale(k, k)
        cr.set_source_surface(self._ready, 0, 0)
        cr.paint()


class Rating(Gtk.Box):
    """A heart and five stars for the song that's playing. The star you gave last, once more, takes them off again."""

    def __init__(self, app, song):
        """song(): what's playing now, the way players.track() says it, or None."""
        super().__init__(spacing=0, halign=Gtk.Align.START)
        self.app, self.song, self.love, self.stars = app, song, False, 0
        self.heart = self._button("heart", "love", self._love)
        self.star = [self._button("star", "star", lambda n=n: self._rate(n)) for n in range(1, ratings.STARS + 1)]
        ui.cls(self, "rating")

    def _button(self, icon, name, fn):
        b = Gtk.Button(valign=Gtk.Align.CENTER)
        b.icon = ui.Icon(icon, 19)
        b.add(b.icon)
        b.connect("clicked", lambda *_: fn())
        self.pack_start(ui.cls(b, name), False, False, 0)
        return b

    def look(self):
        """What you said about this song, if anything."""
        t = self.song()
        self.set_visible(bool(t and ratings.key(t)))
        self.love, self.stars = ratings.of(t) if t else (False, 0)
        self._mark(self.heart, self.love, "You love this. Press to take the heart off" if self.love else "Love this song")
        for n, b in enumerate(self.star, 1):
            some = f"{n} star{'s' * (n > 1)}"
            self._mark(b, n <= self.stars, f"{some}. Press to take them off" if n == self.stars else some)

    @staticmethod
    def _mark(b, on, words):
        b.icon.fill(on)
        ctx = b.get_style_context()
        (ctx.add_class if on else ctx.remove_class)("on")
        if b.get_tooltip_text() != words:
            b.set_tooltip_text(words)
            ui.describe(b, words)

    def _love(self):
        self._put(love=not self.love)

    def _rate(self, n):
        self._put(stars=0 if n == self.stars else n)

    def _put(self, **what):
        t = self.song()
        if t:
            try:
                ratings.put(t, **what)
            except OSError as e:
                print("ratings:", e)
                self.app.say("Couldn't write that down. Is your disk full?")
        self.look()


class PlayerBox:
    decode, always = 2 * BIG, False  # how big a cover we need (a full screen shows it bigger), and whether the switch for Home counts here
    without = NONE               # how big the square is when there's no cover

    def __init__(self, app, moved=lambda: None, sound=None, tinted=lambda _c: None):
        """tinted(two colors or None) is called when another cover shows, so the room can follow. moved() is called when the card comes or goes, so Home can share out the space again."""
        self.app, self.on, self.now, self.moved, self.tinted = app, False, None, moved, tinted
        self.colors = None
        self.turn = self.step_aside
        self.asked = self.aside = False  # do we know yet whether anything plays, and is the album shelf in our place for now?
        self.chooser, self.watch = pl.Chooser(), pl.Watcher(self._changed)
        self._due = self._tick = 0
        self._loading = self._again = False
        self._art = None  # the cover that's showing, or on its way
        self.cover = Cover()
        self.cover.without = self.without
        self.open = Gtk.Button()
        self.open.add(self.cover)
        self.open.set_valign(Gtk.Align.CENTER)
        self.open.connect("clicked", lambda *_: self._ask(pl.show))
        ui.cls(self.open, "cover")
        self.where, self.title = ui.label("", "side-head"), ui.label("", "song")
        self.artist, self.album = ui.label(""), ui.label("", "dim", "small")
        for w in (self.where, self.title, self.artist, self.album):
            w.set_ellipsize(Pango.EllipsizeMode.END)
        self.album.set_line_wrap(True)
        self.album.set_lines(2)
        self.at, self.length = ui.label("", "dim", "small"), ui.label("", "dim", "small")
        self.bar = ui.cls(ui.level(0), "thin")
        self.time = ui.hideable(ui.hbox(self.at, self.bar, self.length, gap=10))
        self.time.set_child_packing(self.bar, True, True, 0, Gtk.PackType.START)
        self.time.set_margin_top(4)
        for w in (self.artist, self.album):
            ui.hideable(w)
        self.back = self._button("skip-back", "Previous", lambda: self._ask(lambda n: pl.skip(n, False)))
        self.play = self._button("pause", "Pause", self._toggle, 24)
        self.next = self._button("skip-forward", "Next", lambda: self._ask(pl.skip))
        keys = ui.hbox(self.back, self.play, self.next, gap=4)
        self.volume = VolumeRow(sound, pick_here=False) if sound else None
        if sound:
            self.volume.set_margin_start(6)
            keys.pack_start(self.volume, False, False, 0)
        self.rating = Rating(app, lambda: self.now and self.now["track"])
        self.shuffle = self._button("shuffle", "Shuffle", self._shuffle, 17)
        self.loop = self._button("repeat", "Loop", self._loop, 17)
        self.options = self._button("sliders-horizontal", "Shuffle options", lambda: self.mix(), 17)
        for b in (self.shuffle, self.loop):
            ui.hideable(b)
        for b in (self.shuffle, self.loop, self.options):
            ui.cls(b, "mode")
        modes = ui.cls(ui.hbox(self.shuffle, self.loop, self.options, gap=2), "modes")
        self.mix = lambda: None  # the page says what the options button opens
        # Spotify and other streamers only say where the cover is on the web. That's off until you say so
        self.online = ui.hideable(ui.button("Get its cover online", self._allow, "quiet", tip="Asks the place your player says it's at, like "
                                            "Spotify. The Privacy page can turn it off again"))
        self.online.set_halign(Gtk.Align.START)
        self.online.set_margin_start(-8)
        keys.set_margin_top(4)
        ui.cls(keys, "keys")
        self.flip = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text="Pick another album from your music folder")
        self.flip.add(ui.hbox(ui.Icon("disc-3", 15), ui.label("Albums", "small"), gap=6))
        self.flip.connect("clicked", lambda *_: self.turn(True))
        ui.hideable(ui.cls(self.flip, "quiet"))
        top = Gtk.Box(spacing=12)
        top.pack_start(self.where, True, True, 0)
        top.pack_end(self.flip, False, False, 0)
        if sound:
            top.pack_end(self.volume.pick, False, False, 0)
        text = ui.vbox(top, self.title, self.artist, self.album, self.online, ui.hbox(self.rating, modes, gap=14), self.time, keys, gap=2)
        text.set_valign(Gtk.Align.CENTER)
        row = Gtk.Box(spacing=18)
        row.pack_start(self.open, False, False, 0)
        row.pack_start(text, True, True, 0)
        self.shine = None  # (the blurry cover, how strongly)
        row.connect("draw", self._paint)
        self.widget = ui.hideable(ui.cls(row, "card", "song-card"))

    def step_aside(self, on):
        """Make room for the album shelf, or come back."""
        self.aside = on
        self._show(self.now)
        self.moved()

    def fit(self, room):
        """The volume slider gives way first when the card gets narrow."""
        if self.volume:
            s = self.volume.slider
            now = s.get_size_request()[0]
            over = self.widget.get_preferred_width()[0] - room
            want = max(SHORT, min(LONG, now - over))
            if want != now:
                s.set_size_request(want, -1)

    def _paint(self, w, cr):
        """The card itself, with the cover's colors shining through. The rest is drawn on top."""
        a = w.get_allocation()
        cr.save()
        rounded(cr, a.width, a.height, 18)
        cr.clip()
        cr.set_source_rgb(*(c / 255 for c in BASE))
        cr.paint()
        if self.shine:
            pix, much = self.shine
            k = a.width / (pix.get_width() - 4)  # the outermost pixels fade out, so they stay outside
            cr.translate(-2 * k, (a.height - pix.get_height() * k) / 2)
            cr.scale(k, k)
            Gdk.cairo_set_source_pixbuf(cr, pix, 0, 0)
            cr.paint_with_alpha(much)
        cr.restore()
        return False

    def _wear(self, pix):
        """Put this cover on, or None for the note."""
        self.shine = glow(pix) if pix is not None else None
        self.colors = tint(pix) if pix is not None else None
        self.tinted(self.colors)
        was = self.cover.get_size_request()
        self.cover.set(pix)
        if self.cover.get_size_request() != was:
            self.moved()
        self.widget.queue_draw()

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
        if not self.always and not su.conf_get("home_music", True):
            self.watch.stop()
            self.asked = True
            self._show(None)
            return self.moved()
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
        first, self.asked = not self.asked, True
        if self.on:
            self._show(None if isinstance(all_, Exception) or not (self.always or su.conf_get("home_music", True)) else self.chooser.pick(all_))
        if first:
            self.moved()
        if self._again:
            self._again = False
            self._changed()

    # ------------------------------------------------------------ drawing
    def _show(self, p):
        had, self.now = self.now is not None, p
        if p is None:
            self.aside = False
        show = p is not None and not self.aside
        if self.widget.get_visible() != show or had != (p is not None):
            self.widget.set_visible(show)
            self.moved()
            self.tinted(self.colors if p is not None else None)
        if p is not None:
            t, playing = p["track"], p["playing"]
            put(self.where, ("NOW PLAYING" if playing else "PAUSED") + " · " + p["app"].upper())
            put(self.title, t["title"])
            for w, text in ((self.artist, t["artist"]), (self.album, pl.album_line(t))):
                put(w, text)
                w.set_visible(bool(text))
            for w in (self.title, self.album):  # long ones are cut off
                w.set_tooltip_text(w.get_text())
            self._say_play(playing)
            self.play.set_sensitive(p["toggle"])
            self.back.set_sensitive(p["back"])
            self.next.set_sensitive(p["next"])
            self._modes(p)
            self.open.set_sensitive(p["raise"])
            self.open.set_tooltip_text(f"Open {p['app']}" if p["raise"] else None)
            ui.describe(self.open, f"Open {p['app']}")
            put(self.length, pl.clock(t["length"]))
            self._fetch(t)
            self.rating.look()
        self._count()
        moving = p is not None and p["playing"] and pl.position(p) is not None
        if moving and not self._tick:
            self._tick = GLib.timeout_add(1000, self._count)
        elif not moving and self._tick:
            GLib.source_remove(self._tick)
            self._tick = 0

    def _modes(self, p):
        """Shuffle and loop, if this player has them."""
        on, how = p["shuffle"], p["loop"]
        for b, there, lit, words in ((self.shuffle, on is not None, on, SHUFFLE_SAYS.get(p["kind"], "Shuffle is on") if on else
                                      "Shuffle is off, or on Random: Fooyin doesn't say right away" if p["unsure"] else "Shuffle is off"),
                                     (self.loop, how is not None, how not in (None, "None"), LOOP_SAYS.get(how, ""))):
            b.set_visible(there)
            ctx = b.get_style_context()
            (ctx.add_class if lit else ctx.remove_class)("on")
            (ctx.add_class if b is self.shuffle and p["unsure"] else ctx.remove_class)("maybe")
            if there and b.get_tooltip_text() != words:
                b.set_tooltip_text(words)
                ui.describe(b, words)
        self.loop.icon.change("repeat-1" if how == "Track" else "repeat")

    def _count(self):
        at = pl.position(self.now) if self.now else None
        self.time.set_visible(at is not None)
        if at is not None:
            put(self.at, pl.clock(at))
            self.bar.set_value(at / self.now["track"]["length"])
        return True

    def _fetch(self, t):
        """The cover your player points at, or else the one in the song's own file or folder."""
        url, song = t["cover"], t["file"]
        away = url.lower().startswith("https:")
        want = url if url and not away else (url, song)  # (two songs without a cover aren't the same)
        if want == self._art:
            return
        self._art = want
        self.online.set_visible(away and not song and not su.conf_get("net_covers", False) and privacy.mode() != "off")
        if not url and not song:
            return self._wear(None)
        size = self.decode * max(1, self.cover.get_scale_factor())

        def work():
            data = (pl.cover(url) if url else None) or (albums.cover_of(song) if song else None)
            return picture(data, size) if data else None

        def done(pix):
            if want == self._art:  # not if the song changed meanwhile
                self._wear(None if isinstance(pix, Exception) else pix)
        su.background(work, done)

    def _allow(self):
        su.conf_set("net_covers", True)
        self._art = None
        if self.now:
            self._fetch(self.now["track"])
        self.app.say("Covers from the web are on. The Privacy page can turn them off again.")

    # ------------------------------------------------------------ the buttons
    def _say_play(self, playing):
        word = "Pause" if playing else "Play"
        if self.play.get_tooltip_text() != word:
            self.play.set_tooltip_text(word)
            ui.describe(self.play, word)
            self.play.icon.change("pause" if playing else "play")

    def _toggle(self):
        """The button turns over right away, and once the player answers for real. (Space and △ get here too, also when it can't.)"""
        if self.now and self.now["toggle"]:
            self._say_play(not self.now["playing"])
            self._ask(pl.toggle)

    def _shuffle(self):
        if self.now and self.now["shuffle"] is not None:
            on = not self.now["shuffle"]
            self.now.update(shuffle=on, kind=pl.kind() if on and self.now["kind"] else "", unsure=False)
            self._modes(self.now)  # right away, and once it answers for real
            self._ask(lambda name: pl.shuffle(name, on))

    def _loop(self):
        """Off, all of it, this song, and round again."""
        if self.now and self.now["loop"]:
            all_ = self.now["loops"]
            how = self.now["loop"] = all_[(all_.index(self.now["loop"]) + 1) % len(all_)] if self.now["loop"] in all_ else "None"
            self._modes(self.now)
            self._ask(lambda name: pl.loop(name, how))

    def _ask(self, what):
        if self.now is None:
            return
        name, app = self.now["name"], self.now["app"]

        def done(r):
            if isinstance(r, Exception):
                self.app.say(f"{app} didn't answer.")
            self._changed()
        su.background(lambda: what(name), done)
