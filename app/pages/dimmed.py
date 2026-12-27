"""The lights dimmed: the cover, the song and a clock on the whole screen. Any key or click brings the lights back."""
import time

from gi.repository import Gdk, GLib, Gtk, Pango

import players as pl
import sysutil as su
import ui
import weather
from pages.devicebox import put
from pages.playerbox import Cover


class Dimmed:
    def __init__(self, app, media):
        self.app, self.media, self.on = app, media, False
        self._tick = self._awake = 0
        self._full, self._lit, self._song = False, None, None
        self.cover = Cover()
        self.clock, self.day = ui.label("", "clock"), ui.label("", "dim", "mid")
        self.half = ui.label("", "dim", "huge")  # AM or PM, on the line the clock stands on
        for w in (self.clock, self.half):
            w.set_valign(Gtk.Align.BASELINE)
        self.title, self.by = ui.label("", "huge"), ui.label("", "mid")
        for w in (self.title, self.by):
            w.set_ellipsize(Pango.EllipsizeMode.END)
        self.bar = ui.cls(ui.level(0), "thin")
        self.bar.set_margin_top(18)
        self.song = ui.vbox(self.title, self.by, self.bar, gap=4)
        self.song.set_margin_top(56)
        text = ui.vbox(ui.hbox(self.clock, self.half, gap=18), self.day, self.song, gap=0)
        text.set_valign(Gtk.Align.CENTER)
        self.row = Gtk.Box(spacing=80, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.row.pack_start(self.cover, False, False, 0)
        self.row.pack_start(text, False, False, 0)
        self.widget = Gtk.EventBox()
        self.widget.add(self.row)
        self.widget.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.widget.connect("button-press-event", lambda *_: (self.close(), True)[1])
        ui.cls(self.widget, "lamp", "night")
        self.light = Gtk.CssProvider()
        self.widget.get_style_context().add_provider(self.light, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.widget.show_all()

    def attach(self, win):
        self.win = win
        win.view.add_named(self.widget, "dimmed")
        win.connect("window-state-event", self._state)

    def _state(self, _w, ev):
        """The desktop's own shortcut can end full screen too."""
        full = bool(ev.new_window_state & Gdk.WindowState.FULLSCREEN)
        if self.on and self._full and not full:
            self.close()
        self._full = full
        return False

    # ------------------------------------------------------------ on and off
    def open(self):
        if self.on:
            return
        self.on, self._before = True, self._full
        self.win.view.set_visible_child_name("dimmed")
        self.win.bottom.hide()
        self._bar(False)
        self.win.fullscreen()
        gdk = self.win.get_window()
        if gdk:
            gdk.set_cursor(Gdk.Cursor.new_from_name(self.win.get_display(), "none"))
        self._show()
        self._tick = GLib.timeout_add(1000, self._show)

    def close(self):
        if not self.on:
            return
        self.on = False
        GLib.source_remove(self._tick)
        self._tick = 0
        self._stay_awake(False)
        self.cover.resize(160)  # or it stays the widest thing here, and the window can't get as small as it was
        self.bar.set_size_request(-1, -1)
        if not self._before:
            self.win.unfullscreen()
        gdk = self.win.get_window()
        if gdk:
            gdk.set_cursor(None)
        self.win.bottom.show()
        self._bar(True)
        self.win.view.set_visible_child_name("pages")
        if self.media.dim_btn.get_mapped():
            self.media.dim_btn.grab_focus()

    def _bar(self, on):
        """The tabs and the search box, which are up there when the window was full screen already."""
        if getattr(self.win, "full", False):
            self.win.full_bar.set_visible(on)

    def key(self, ev):
        """Space and the arrows are for the music. Anything else is you coming back."""
        music = self.media.music
        if ev.is_modifier:
            return
        if ev.keyval == Gdk.KEY_space and music.now:
            music.play.clicked()
        elif ev.keyval in (Gdk.KEY_Left, Gdk.KEY_Right) and music.now:
            (music.next if ev.keyval == Gdk.KEY_Right else music.back).clicked()
        else:
            self.close()

    def _stay_awake(self, on):
        """Only while something plays. Quiet for long enough, and your screen goes to sleep like it always does."""
        if on and not self._awake:
            self._awake = self.app.inhibit(self.win, Gtk.ApplicationInhibitFlags.IDLE, "The lights are dimmed and music is playing")
        elif not on and self._awake:
            self.app.uninhibit(self._awake)
            self._awake = 0

    # ------------------------------------------------------------ what's on it
    def _show(self):
        now, music = time.time(), self.media.music
        put(self.clock, time.strftime("%-I:%M" if weather.fahrenheit() else "%H:%M", time.localtime(now)))
        put(self.half, time.strftime("%p", time.localtime(now)) if weather.fahrenheit() else "")
        put(self.day, time.strftime("%A, %B ", time.localtime(now)) + str(time.localtime(now).tm_mday))
        p, a = music.now, self.widget.get_allocation()
        size = max(160, min(int(a.height * 0.54), int(a.width * 0.36))) if a.height > 1 else 400
        self.song.set_visible(p is not None)
        self.cover.set_visible(p is not None)
        if self.cover.full is not music.cover.full:
            self.cover.set(music.cover.full)
        self.cover.resize(size)
        if p is not None:
            put(self.title, p["track"]["title"])
            put(self.by, p["track"]["artist"])
            wide = max(260, a.width - size - 80 - 160)
            for w in (self.title, self.by):
                w.set_max_width_chars(max(8, int(wide / max(1, ui.chars_wide(w, 1)))))
            self.bar.set_size_request(min(520, wide), -1)
            at = pl.position(p)
            self.bar.set_opacity(0 if at is None else 1)
            if at is not None:
                self.bar.set_value(at / p["track"]["length"])
        colors = music.colors if p is not None and su.conf_get("home_glow", True) else None
        if colors != self._lit:
            self._lit = colors
            self.light.load_from_data(ui.lamps(*colors, by_cover=True) if colors else b"")
        self._stay_awake(bool(p and p["playing"]))
        return True
