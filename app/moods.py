"""Screen moods on Home: one press sets the screen for a movie or the night, the next press puts it back how it was. They're
the presets from the Display page, yours included. No windows in here except the page's own 'keep this?' question."""
import sysutil as su

ICONS = {"Movie": "clapperboard", "Night": "moon", "Gaming": "gamepad-2", "Quiet": "leaf"}
FIRST = ["Movie", "Night", "Gaming", "Quiet"]  # in this order on Home


class Moods:
    def __init__(self, app):
        self.app = app
        self.on, self.before = None, None  # which one is on, and how things were
        self._awake = 0

    def page(self):
        p = self.app.page("display")
        return p if hasattr(p, "apply_preset") else None  # (it's a plain message if the page crashed)

    def names(self):
        """(the four that come with the app, your own)"""
        p = self.page()
        every = list(p.presets()) if p else []
        return [n for n in FIRST if n in every], [n for n in every if n not in FIRST]

    def press(self, name):
        """Turn it on, or off again if it's on. Returns what to say. On the GTK thread: it may ask if the screen looks right."""
        page = self.page()
        want = page.presets().get(name) if page else None
        if want is None:
            return "The Display page didn't load, so moods don't work right now."
        if name == self.on:
            before, self.on, self.before = self.before, None, None
            self._stay_awake(False)
            return f"{name} is off. Back to how it was: {page.put_back(before)}."
        if self.on is None:
            self.before = page.snapshot(want)
        else:  # straight from one to the other: 'before' stays the real before, plus what only this one touches
            self.before = {**page.snapshot(want), **self.before}
        said = page.apply_preset(name)
        self.on = name
        self._stay_awake(bool(want.get("awake")))
        return said + (". The screen stays awake" if self._awake else "") + ". Press it again to go back."

    def _stay_awake(self, on):
        if self._awake:
            self.app.uninhibit(self._awake)
            self._awake = 0
        if on and not su.FAKE:
            from gi.repository import Gtk
            self._awake = self.app.inhibit(self.app.win, Gtk.ApplicationInhibitFlags.IDLE | Gtk.ApplicationInhibitFlags.SUSPEND, "Movie mood")


def about(name, p):
    """'Brightness 35%, night light on' for the tooltip."""
    bits = []
    if p.get("brightness"):
        bits.append(f"brightness {p['brightness']}%")
    if p.get("night_light") is not None:
        bits.append("night light " + ("on" if p["night_light"] else "off"))
    if p.get("profile"):
        bits.append({"power-saver": "power saver", "performance": "full speed"}.get(p["profile"], "normal speed"))
    if p.get("max_refresh"):
        bits.append("the screen's fastest refresh rate")
    if p.get("screens"):
        bits.append("your saved screens")
    if p.get("awake"):
        bits.append("the screen stays awake")
    text = ", ".join(bits)
    return f"{text[:1].upper() + text[1:]}. Press again to go back."
