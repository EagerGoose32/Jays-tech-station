"""The weather in Home's top corner, and the little window where you pick your town."""
import time

from gi.repository import GLib, Gtk, Pango

import privacy
import sysutil as su
import ui
import weather

RETRY = 600   # seconds after it couldn't be reached
WAIT = 30     # seconds between checks whether it's allowed yet (VPN)


class WeatherBox:
    def __init__(self, app):
        self.app, self.busy, self.next, self.again = app, False, 0, False
        self.icon = Gtk.Image()
        self.icon.set_pixel_size(34)
        self.big, self.small = ui.label("", "b"), ui.label("", "dim", "small")
        self.small.set_ellipsize(Pango.EllipsizeMode.END)  # a long town name mustn't make the window wider
        row = ui.hbox(self.icon, ui.vbox(self.big, self.small, gap=1), gap=12)
        self.widget = Gtk.Button()
        self.widget.set_relief(Gtk.ReliefStyle.NONE)
        self.widget.set_valign(Gtk.Align.CENTER)
        self.widget.add(row)
        self.widget.connect("clicked", lambda *_: self.ask())
        ui.cls(self.widget, "tile")
        self.widget = ui.hideable(self.widget)
        self.tick()

    def tick(self):
        """Every few seconds while Home is open. Does nothing at all when the weather is switched off."""
        if not weather.on():
            offer = not su.conf_get("weather_no_thanks")
            self.widget.set_visible(offer)
            if offer:
                self._say("weather-few-clouds", "Show my weather", "Off. Nothing is sent until you turn it on")
            self.next = 0
            return
        self.widget.set_visible(True)
        if self.busy or time.time() < self.next:
            return
        if not self.next:
            self._say("weather-overcast", "Checking the weather…", "")
        self.busy, self.again = True, False
        su.background(weather.get, self._got)

    def reload(self):
        """You changed the town, the units or the switch."""
        tv = self.app.page("tv") if hasattr(self.app, "page") else None
        if tv:
            tv.weather.again()
            tv.rain.again()
        self.next, self.again = 0, True
        self.tick()

    def _got(self, w):
        self.busy = False
        if self.again or not weather.on():  # something changed while it was asking
            return self.reload() if weather.on() else self.tick()
        if isinstance(w, weather.NoPlace):
            self.next = time.time() + WAIT
            self._say("weather-overcast", "Weather: pick your town", "This PC doesn't recognise where it is")
        elif isinstance(w, privacy.Blocked):
            self.next = time.time() + WAIT
            self._say("weather-overcast", "No weather right now", str(w))
        elif isinstance(w, Exception):
            print("weather:", repr(w))
            self.next = time.time() + RETRY
            self._say("weather-overcast", "Couldn't get the weather", "Trying again in a few minutes")
        else:
            self.next = min(weather.due(), time.time() + weather.EVERY)
            self._say(w["icon"], f"{weather.degrees(w['temp'])}  {w['words']}", weather.small_print(w))

    def _say(self, icon, big, small):
        self.icon.set_from_icon_name(icon + "-symbolic", Gtk.IconSize.DND)
        self.icon.set_pixel_size(34)
        self.big.set_text(big)
        self.small.set_text(small)
        self.small.set_visible(bool(small))
        self.widget.set_tooltip_text(weather.CREDIT + " Click to change your town, or turn it off.")

    # ------------------------------------------------------------ the window
    def ask(self):
        TownWindow(self.app, self)


class TownWindow:
    def __init__(self, app, box, parent=None, then=None):
        """box: Home's (None: we look for it). parent: the window this belongs to. then: called once it's closed."""
        self.box = box or app.page("home").weather
        d = self.d = Gtk.Dialog(title="Weather", transient_for=parent or app.win, modal=True)
        d.set_default_size(480, -1)
        area = d.get_content_area()
        inside = ui.vbox(gap=10)
        for side in ("start", "end", "top", "bottom"):
            getattr(inside, f"set_margin_{side}")(16)
        area.pack_start(inside, True, True, 0)
        inside.pack_start(ui.label("Your weather", "h"), False, False, 0)
        inside.pack_start(ui.label(
            "It comes from Norway's weather service, which covers the whole world. They see your internet address (a VPN hides that) "
            "and a spot within about 5 miles of you, only while Home is open or the TV is on. The TV's weather channel also asks for a few bigger towns around you.", "dim", "small", wrap=True), False, False, 0)
        self.entry = Gtk.Entry(placeholder_text="Your town or ZIP code", hexpand=True)
        self.entry.connect("activate", lambda *_: self.look())
        self.find = ui.button("Find", self.look, "go")
        inside.pack_start(ui.hbox(self.entry, self.find, expand_first=True), False, False, 0)
        self.found = ui.vbox(gap=4)
        inside.pack_start(self.found, False, False, 0)
        self.auto = ui.button("Use where this PC is", self.use_here, tip="Goes by places this PC already knows. Nobody is asked")
        inside.pack_start(ui.hbox(self.auto), False, False, 0)
        now = weather.town()
        self.say = ui.label("" if not weather.on() else f"Now showing: {now['name']}." if now else "Now showing: where this PC is.",
                            "dim", "small", wrap=True)
        inside.pack_start(self.say, False, False, 0)
        unit = ui.combo([("f", "Fahrenheit"), ("c", "Celsius")], "f" if weather.fahrenheit() else "c", self._unit)
        inside.pack_start(ui.setting_row("Degrees", unit), False, False, 0)
        inside.pack_start(ui.label(weather.CREDIT + " Finding a town sends what you type to OpenStreetMap, once.", "dim", "small",
                                   wrap=True), False, False, 0)
        off = ui.button("Turn off", self.off) if weather.on() else ui.button("No thanks, hide this", self.no_thanks)
        foot = Gtk.Box(spacing=8)
        foot.pack_start(off, False, False, 0)
        foot.pack_end(ui.button("Close", d.destroy), False, False, 0)
        inside.pack_start(foot, False, False, 0)
        self.open = True
        d.connect("destroy", lambda *_: setattr(self, "open", False))
        if then:
            d.connect("destroy", lambda *_: GLib.idle_add(lambda: (then(), False)[1]))
        d.show_all()

    def _unit(self, u):
        su.conf_set("weather_unit", u)
        if weather.on():
            self.box.reload()

    def look(self):
        text = self.entry.get_text().strip()
        if not text:
            return
        self.find.set_sensitive(False)
        self.say.set_text("Looking…")
        su.background(lambda: weather.find_town(text), self._towns)

    def _towns(self, res):
        if not self.open:
            return
        self.find.set_sensitive(True)
        for ch in self.found.get_children():
            ch.destroy()
        if isinstance(res, privacy.Blocked):
            return self.say.set_text(f"{res}.")
        if isinstance(res, Exception):
            print("town:", repr(res))
            return self.say.set_text("Couldn't look that up. Are you online?")
        self.say.set_text("Which one?" if res else "Nothing by that name. Try adding the state or country.")
        for t in res:
            b = ui.button(t["full"], lambda t=t: self.use(t))
            b.get_child().set_line_wrap(True)
            b.get_child().set_xalign(0)
            b.get_child().set_max_width_chars(60)
            self.found.pack_start(b, False, False, 0)
        self.found.show_all()

    def use(self, t):
        weather.set_town(t)
        su.conf_set("home_weather", True)
        self.d.destroy()
        self.box.reload()

    def use_here(self):
        self.auto.set_sensitive(False)
        self.say.set_text("Checking the Wi-Fi around you…")
        su.background(weather.here, self._here)

    def _here(self, at):
        if not self.open:
            return
        self.auto.set_sensitive(True)
        if not at or isinstance(at, Exception):
            return self.say.set_text("This PC doesn't recognise this place yet. Type your town instead.")
        self.use(None)

    def off(self):
        su.conf_set("home_weather", False)
        self.d.destroy()
        self.box.reload()

    def no_thanks(self):
        su.conf_set("weather_no_thanks", True)
        self.d.destroy()
        self.box.reload()
