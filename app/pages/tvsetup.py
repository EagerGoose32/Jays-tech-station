"""TV setup: which language you hear, the sound of what's on now, and which channels there are. Kept as you change it."""
from gi.repository import Gtk

import kodi
import mpvlib
import sysutil as su
import tv
import ui

MANY = 10       # with more shows than this you can search
NO_ROOM = "All the numbers are taken. Switch another one off first."
AS_IS = "file"  # (a dropdown needs a name for "whatever the file says")


class TvSetup:
    def __init__(self, parent, page):
        self.page = page
        d = self.d = Gtk.Dialog(title="TV setup", transient_for=parent, modal=True, resizable=False)
        d.add_button("Close", Gtk.ResponseType.CANCEL)
        area = ui.vbox(gap=14)
        area.set_margin_end(16)  # (room for the scroll bar)
        d.get_content_area().set_border_width(18)
        d.get_content_area().set_spacing(12)
        scroll = ui.scrolled(area)
        high = parent.get_allocated_height() if parent else 700
        scroll.set_size_request(ui.px(600), max(360, min(ui.px(640), int(high * 0.8))))
        d.get_content_area().pack_start(scroll, True, True, 0)
        area.add(ui.label("Sound", "h"))
        langs = [(k, name) for k, (name, _codes, _called) in mpvlib.LANGUAGES.items()] + [(AS_IS, "Whatever the file says")]
        self.speak = ui.combo(langs, su.conf_get("tv_audio", tv.SPEAK) or AS_IS, self._speak)
        d.start_at = self.speak
        area.add(ui.setting_row("Language", self.speak, "If a movie or episode has it. If it doesn't, you get the original. English also gets you English subtitles then, "
                                "if there are any."))
        self.now, self.holder = None, Gtk.Box()
        self.row = ui.hideable(ui.setting_row("What's on now", self.holder, "Still the wrong language? Then its tracks are mixed up. Pick another, and it's kept for this file."))
        area.add(self.row)
        self.subs = ui.switch(page.cc, page.want_subs)
        area.add(ui.setting_row("Subtitles", self.subs, "English ones, on everything that has them."))
        self.lists = ui.vbox(gap=14)
        self.lists.add(ui.label("Looking at your Kodi library…", "dim", "small"))
        area.add(self.lists)
        self.lib, self.open, self.rows = None, True, {}
        d.show_all()
        self._tracks()
        if page.lib:
            self._channels(page.lib)
        else:  # (from Settings, before the TV was ever open)
            su.background(kodi.read, lambda r: self.open and self._channels(None if isinstance(r, Exception) else r))

    # ------------------------------------------------------------ channels
    def _channels(self, lib):
        self.lib = lib
        for w in self.lists.get_children():
            w.destroy()
        some = tv.choices(lib) if lib else {"own": [], "net": [], "show": []}
        self.lists.add(ui.label("Channels", "h"))
        if not some["own"] and not some["show"]:
            self.lists.add(ui.label("They're made of the shows and movies in your Kodi library, and there's nothing in it yet.", "dim", "small", wrap=True))
        for kind, title, more in (("own", "", ""), ("net", "By network", "Everything of yours that was on it, dramas too."),
                                  ("show", "One show, all day", "In order, and round again.")):
            if title and some["show"]:
                if kind == "net" and not some["net"]:
                    more = "Kodi doesn't know who aired your shows. It looks that up when you refresh a show there."
                self.lists.add(ui.vbox(ui.label(title, "b"), ui.label(more, "dim", "small", wrap=True), gap=2))
            if kind == "show" and len(some["show"]) > MANY:
                find = Gtk.SearchEntry(placeholder_text="Find a show")
                find.aside = True  # (the controller doesn't start in it)
                find.connect("search-changed", lambda w: self._find(w.get_text()))
                self.lists.add(find)
            for k, name, what, n in some[kind]:
                self.lists.add(self._row(kind, k, name, what, n))
        self.lists.show_all()

    def _row(self, kind, k, name, what, n):
        said = lambda n: f"{what} · channel {n}" if n else what  # noqa: E731
        sw = Gtk.Switch(active=n is not None)
        ui.describe(sw, name, what)
        row = ui.setting_row(name, sw, said(n))
        small = row.get_children()[0].get_children()[1]

        def flip(*_):
            on = sw.get_active()
            if on == sw.was:
                return
            n = tv.choose(self.lib, kind, k, on)
            small.set_text(NO_ROOM if on and n is None else said(n))
            sw.was = n is not None
            if on and n is None:
                sw.set_active(False)
        sw.was = n is not None
        sw.connect("notify::active", flip)
        self.rows[kind, k] = row, sw
        return row

    def _find(self, text):
        want = tv.key(text)
        for (kind, k), (row, *_rest) in self.rows.items():
            if kind == "show":
                row.set_visible(want in k)

    # ------------------------------------------------------------ sound

    def _tracks(self):
        """The sound tracks of what's on, if there's something to pick."""
        p = self.page.player
        some = mpvlib.heard_as(p.tracks) if p and self.page.mode == "video" else []
        self.row.set_visible(len(some) > 1)
        if self.now:
            self.now.destroy()
            self.now = None
        if len(some) > 1:
            file = p.path

            def pick(k):
                if p is self.page.player and p.path == file:  # (or the next one started already)
                    self.page.hear(int(k))
            self.now = ui.combo([(str(n), name) for n, name in some], str(p.track), pick)
            self.holder.add(self.now)
            self.now.show()

    def _speak(self, k):
        self.page.speak("" if k == AS_IS else k)
        self._tracks()

    def run(self):
        self.d.run()
        self.open = False
        self.d.destroy()
