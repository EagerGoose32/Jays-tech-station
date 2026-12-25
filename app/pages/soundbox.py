"""How loud and where to, for Home: one reader of the sound system, and as many volume sliders as you like that all show the
same thing."""
import time

from gi.repository import GLib, Gtk, Pango

import sysutil as su
import ui
import volume

TOUCHED = 1.2  # seconds you have the slider to yourself after moving it: what we read meanwhile is older than what you did


class Sound:
    """What we know about the sound, and the one place that changes it."""

    def __init__(self, app):
        self.app, self.on, self.state, self.views = app, False, None, []
        self._loading = self._again = False
        self.touched = self._later = 0
        self.watch = volume.Watcher(self.refresh)
        self._send = su.Latest(volume.set_to, lambda _r: self.refresh())

    def shown(self):
        self.on = True
        self.watch.start()
        self.refresh()

    def hidden(self):
        self.on = False
        self.watch.stop()

    def refresh(self):
        if self._loading:
            self._again = True
            return
        self._loading = True
        su.background(volume.now, self._got)

    def _got(self, r):
        self._loading = False
        if self._again:
            self._again = False
            GLib.idle_add(lambda: (self.refresh(), False)[1])
        r = None if isinstance(r, Exception) else r
        if r and self.state and time.monotonic() - self.touched < TOUCHED:
            if (r["pct"], r["mute"]) != (self.state["pct"], self.state["mute"]) and not self._later:
                self._later = GLib.timeout_add(int(TOUCHED * 1000), self._look_again)  # it may have been the volume keys after all
            r["pct"], r["mute"] = self.state["pct"], self.state["mute"]
        self.state = r
        self.show()

    def _look_again(self):
        self._later = 0
        if self.on:
            self.refresh()
        return False

    def show(self):
        for v in self.views:
            v.update(self.state)

    # ------------------------------------------------------------ changing it
    def set(self, pct):
        if not self.state:
            return
        self.touched = time.monotonic()
        self.state["pct"] = int(pct)
        if self.state["mute"]:
            self.mute(False)
        self._send(pct)
        self.show()

    def mute(self, on=None):
        if not self.state:
            return
        on = not self.state["mute"] if on is None else on
        self.touched = time.monotonic()
        self.state["mute"] = on
        self.show()
        su.background(lambda: volume.mute(on))

    def send_to(self, name, title):
        def done(r):
            self.app.say(f"Couldn't change it: {r}" if isinstance(r, Exception) else f"Sound goes to {title} now.")
            self.touched = 0
            self.refresh()
        su.background(lambda: volume.send_to(name), done)


class VolumeRow(Gtk.Box):
    """Mute, a slider, and where the sound goes."""

    def __init__(self, sound, wide=130, pick_here=True):
        super().__init__(spacing=8, valign=Gtk.Align.CENTER)
        self.sound, self._filling, self._outs = sound, False, None
        self.mark = ui.Icon("volume-1", 18)
        self.mute = Gtk.Button(valign=Gtk.Align.CENTER)
        self.mute.add(self.mark)
        self.mute.connect("clicked", lambda *_: sound.mute())
        ui.cls(self.mute, "quiet", "round")
        self.slider = ui.slider(0, 0, 100, 1, self._moved, width=wide)
        self.slider.set_draw_value(False)
        self.slider.get_adjustment().set_page_increment(5)
        ui.describe(self.slider, "Volume")
        self.out_icon, self.out_name = ui.Icon("speaker", 15), ui.label("", "small")
        self.out_name.set_ellipsize(Pango.EllipsizeMode.END)
        self.out_name.set_max_width_chars(20)
        self.menu = Gtk.Menu()
        self.pick = ui.hideable(Gtk.MenuButton(popup=self.menu, valign=Gtk.Align.CENTER))
        self.pick.add(ui.hbox(self.out_icon, self.out_name, ui.Icon("chevron-down", 13), gap=7))
        self.pick.get_child().show_all()
        ui.cls(self.pick, "outpick")
        for w in (self.mute, self.slider, self.pick)[:3 if pick_here else 2]:  # (the music card puts the last one in a corner)
            self.pack_start(w, False, False, 0)
        ui.cls(self, "volume")
        ui.hideable(self)
        self.with_pick = True
        sound.views.append(self)

    def show_pick(self, on):
        self.with_pick = on
        self.pick.set_visible(on and self.sound.state is not None)

    def update(self, s):
        if self.get_visible() != (s is not None):
            self.set_visible(s is not None)
        if s is None:
            return
        self._filling = True
        if round(self.slider.get_value()) != min(100, s["pct"]):
            self.slider.set_value(s["pct"])
        self._filling = False
        self.mark.change("volume-x" if s["mute"] else "volume-2" if s["pct"] > 50 else "volume-1")
        word = "Unmute" if s["mute"] else "Mute"
        if self.mute.get_tooltip_text() != word:
            self.mute.set_tooltip_text(word)
            ui.describe(self.mute, word)
        tip = "Muted" if s["mute"] else f"Volume {s['pct']}%"
        if self.slider.get_tooltip_text() != tip:
            self.slider.set_tooltip_text(tip)
        self.slider.set_opacity(0.45 if s["mute"] else 1)
        self.pick.set_visible(self.with_pick)
        key = (s["name"], tuple(s["outputs"]))
        if key != self._outs:
            self._outs = key
            self.out_name.set_text(s["title"])
            self.out_icon.change(s["icon"])
            self.pick.set_tooltip_text(f"Sound goes to {s['title']}. Click to send it somewhere else")
            ui.describe(self.pick, f"Sound goes to {s['title']}")
            for c in self.menu.get_children():
                c.destroy()
            for name, title in s["outputs"]:
                it = Gtk.MenuItem(label=("●  " if name == s["name"] else "     ") + title)
                it.connect("activate", lambda _i, name=name, title=title: self.sound.send_to(name, title))
                self.menu.append(it)
            self.menu.append(Gtk.SeparatorMenuItem())
            it = Gtk.MenuItem(label="     Sound settings…")
            it.connect("activate", lambda *_: self.sound.app.open_page("audio"))
            self.menu.append(it)
            self.menu.show_all()

    def _moved(self, v):
        if not self._filling:
            self.sound.set(v)
