"""Plain backlights: a laptop's keyboard light (/sys/class/leds/*kbd_backlight), and the trick a lot
of cheap 'rainbow' keyboards need on Linux: their lights only come on with the Scroll Lock light."""
import os

import sysutil as su

LEDS = "/sys/class/leds"


class LaptopBacklight:
    source = "backlight"

    def __init__(self, led):
        self.led = led
        self.name = "Built-in keyboard light"
        self.key = "kbd:" + led
        self.notes = f"Laptop backlight ({led})"
        self.max = int(su.read(f"{LEDS}/{led}/max_brightness", "1") or 1)

    def info(self):
        return {"effects": [{"id": 0, "name": "On", "colors": 0, "speed": None, "brightness": (0, self.max),
                             "directions": None, "random": False, "per_key": False, "saveable": False}],
                "layout": []}

    def read(self):
        return {"effect": 0, "brightness": int(su.read(f"{LEDS}/{self.led}/brightness", "0") or 0)}

    def apply(self, state, save=False):
        if su.FAKE:
            return
        # logind lets the person at the keyboard change their own lights, no password needed
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        bus.call_sync("org.freedesktop.login1", "/org/freedesktop/login1/session/auto",
                      "org.freedesktop.login1.Session", "SetBrightness",
                      GLib.Variant("(ssu)", ("leds", self.led, int(state.get("brightness", self.max)))),
                      None, Gio.DBusCallFlags.NONE, 3000, None)


def laptop_lights():
    return [LaptopBacklight(n) for n in su.listdir(LEDS) if "kbd_backlight" in n]


# ------------------------------------------------------------------ Scroll Lock trick
def scroll_lock_trick(on):
    """Turn the Scroll Lock light on/off for every keyboard (X11 desktops like Cinnamon)."""
    if os.environ.get("XDG_SESSION_TYPE") == "wayland":
        return False, "This trick needs an X11 session (Cinnamon is X11)."
    if not su.have("xset"):
        return False, "xset isn't installed (sudo apt install x11-xserver-utils)."
    rc, _o, err = su.run(["xset", "led" if on else "-led", "named", "Scroll Lock"], timeout=4)
    if rc != 0:  # some layouts don't name it; LED 3 is Scroll Lock almost everywhere
        rc, _o, err = su.run(["xset", "led" if on else "-led", "3"], timeout=4)
    su.conf_set("kb_scroll_trick", bool(on))
    return rc == 0, ("Backlight trick on: Scroll Lock light is lit." if on else "Backlight trick off.") \
        if rc == 0 else f"xset failed: {err.strip()}"
