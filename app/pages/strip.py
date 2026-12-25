"""The strip on Home: volume, brightness, night light and the screen moods, in one slim card. Only shows what this PC has."""
import time

from gi.repository import GLib, Gtk

import moods as md
import sysutil as su
import ui
from pages import display
from pages.soundbox import TOUCHED, VolumeRow

LOOK_EVERY = 3000  # ms. The brightness keys don't tell anyone, but the kernel keeps the number in a file that's free to read
DIMMEST = 5        # %: at 1 you may not find the slider again


class Strip:
    def __init__(self, app, sound):
        self.app, self.sound = app, sound
        self.moods = md.Moods(app)
        self.volume = VolumeRow(sound, 150)
        # brightness
        self._filling, self._touched, self._poll = False, 0, 0
        self.bright = ui.slider(50, DIMMEST, 100, 1, self._brighter, width=150)
        self.bright.set_draw_value(False)
        ui.describe(self.bright, "Brightness")
        self._send = su.Latest(display.set_backlight_pct)
        self.light = ui.hideable(ui.cls(ui.hbox(ui.Icon("sun", 18), self.bright, gap=10), "bright"))
        # night light
        self.cs = None if su.FAKE and not su.exists("/fake/night-light") else display.night_light()
        self.night = Gtk.ToggleButton(valign=Gtk.Align.CENTER)
        self.night.add(ui.hbox(ui.Icon("sunset", 16), ui.label("Night light", "small"), gap=7))
        self.night.set_tooltip_text("Warmer colors, easier on your eyes in the evening")
        ui.cls(self.night, "mood")
        ui.hideable(self.night)
        self.night.connect("toggled", self._night)
        if self.cs:
            self.cs.connect("changed::night-light-enabled", lambda *_: self._show_night())
        self.mood_box = Gtk.Box(spacing=6)
        ui.hideable(self.mood_box)
        self.btns, self._sliders = {}, True
        self.left, self.right = Gtk.Box(spacing=26), Gtk.Box(spacing=6)
        self.left.pack_start(self.volume, False, False, 0)
        self.left.pack_start(self.light, False, False, 0)
        self.right.pack_start(self.night, False, False, 0)
        self.right.pack_start(self.mood_box, False, False, 0)
        self.box = Gtk.Box(spacing=10)
        self.box.pack_start(self.left, False, False, 0)
        self.box.pack_end(self.right, False, False, 0)
        self.widget = ui.hideable(ui.cls(self.box, "card", "slim"))
        self.bare = False  # only the moods: then it's a few buttons and no card, and Home puts them with your devices

    # ------------------------------------------------------------ when it shows
    def shown(self):
        self.refresh()
        if not self._poll:
            self._poll = GLib.timeout_add(LOOK_EVERY, lambda: (self._show_light(), True)[1])

    def hidden(self):
        if self._poll:
            GLib.source_remove(self._poll)
            self._poll = 0

    def refresh(self):
        strip, mood = su.conf_get("home_strip", True), su.conf_get("home_moods", True)
        self._sliders = strip
        if strip:
            self._show_light()
        self._show_night(strip)
        self._fill_moods(mood)
        self.settle()

    def settle(self):
        """Nothing in it? Then no card either."""
        sliders = self._sliders and (self.sound.state is not None or self.light.get_visible())
        self.left.set_visible(sliders)
        moods = self.mood_box.get_visible()
        some = sliders or self.night.get_visible() or moods
        bare = moods and not sliders and not self.night.get_visible()
        if bare != self.bare:
            self.bare = bare
            ctx = self.box.get_style_context()
            for c in ("card", "slim"):
                (ctx.remove_class if bare else ctx.add_class)(c)
            self.box.set_child_packing(self.right, False, False, 0, Gtk.PackType.START if bare else Gtk.PackType.END)
        if self.widget.get_visible() != some:
            self.widget.set_visible(some)

    def arrange(self, room):
        """On one line if it fits, or else the buttons under the sliders."""
        wants = self.left.get_preferred_width()[1] + self.right.get_preferred_width()[1] + 50
        one = wants <= room
        self.box.set_orientation(Gtk.Orientation.HORIZONTAL if one else Gtk.Orientation.VERTICAL)
        self.right.set_halign(Gtk.Align.FILL if one else Gtk.Align.START)

    # ------------------------------------------------------------ brightness
    def _show_light(self):
        bl = display.backlight()
        self.light.set_visible(bl is not None)
        if bl and time.monotonic() - self._touched > TOUCHED:
            pct = round(bl[1] / bl[2] * 100) if bl[2] else 0
            if abs(pct - self.bright.get_value()) >= 2:  # (screens round it to their own steps)
                self._filling = True
                self.bright.set_value(pct)
                self._filling = False
            self.bright.set_tooltip_text(f"Brightness {pct}%")

    def _brighter(self, v):
        if not self._filling:
            self._touched = time.monotonic()
            self.bright.set_tooltip_text(f"Brightness {v:.0f}%")
            self._send(v)

    # ------------------------------------------------------------ night light
    def _show_night(self, on=None):
        on = su.conf_get("home_strip", True) if on is None else on
        self.night.set_visible(bool(on and self.cs))
        if self.cs:
            self._filling = True
            self.night.set_active(self.cs.get_boolean("night-light-enabled"))
            self._filling = False

    def _night(self, w):
        if self.cs and not self._filling:
            self.cs.set_boolean("night-light-enabled", w.get_active())

    # ------------------------------------------------------------ moods
    def _fill_moods(self, on):
        first, mine = self.moods.names() if on else ([], [])
        key = (tuple(first), tuple(mine))
        if key != getattr(self, "_moods_key", None):
            self._moods_key = key
            for c in self.mood_box.get_children():
                c.destroy()
            self.btns = {}
            every = self.moods.page().presets() if first or mine else {}
            for name in first:
                b = Gtk.ToggleButton(valign=Gtk.Align.CENTER)
                b.add(ui.hbox(ui.Icon(md.ICONS[name], 16), ui.label(name, "small"), gap=7))
                b.set_tooltip_text(md.about(name, every[name]))
                b.connect("toggled", lambda w, name=name: self._filling or self.press(name))
                ui.describe(ui.cls(b, "mood"), f"{name} mood", md.about(name, every[name]))
                self.btns[name] = b
                self.mood_box.pack_start(b, False, False, 0)
            if mine:
                menu = Gtk.Menu()
                for name in mine:
                    it = Gtk.MenuItem(label=name)
                    it.connect("activate", lambda _i, name=name: self.press(name))
                    menu.append(it)
                menu.show_all()
                more = Gtk.MenuButton(popup=menu, valign=Gtk.Align.CENTER, tooltip_text="Your own presets from the Display page")
                more.add(ui.hbox(ui.label("Mine", "small"), ui.Icon("chevron-down", 13), gap=6))
                self.btns[None] = more
                self.mood_box.pack_start(ui.cls(more, "mood"), False, False, 0)
            for c in self.mood_box.get_children():
                c.show_all()
        self.mood_box.set_visible(bool(first or mine))
        self._show_mood()

    def press(self, name):
        said = self.moods.press(name)
        self._touched = 0
        self._show_mood()
        self._show_light()
        self.app.say(said)

    def _show_mood(self):
        self._filling = True
        for name, b in self.btns.items():
            if name is not None:
                b.set_active(name == self.moods.on)
        self._filling = False
