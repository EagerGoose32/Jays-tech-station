"""The real light behind the laptop's own screen, for while the TV is on it. It's put back when you leave the TV, and if we never got to that (a crash,
an empty battery), the next time Tech Station starts. A screen on a cable isn't in here: those that listen want ddcutil, and many TVs don't listen at all."""
import threading

from gi.repository import Gdk

import sysutil as su
from pages import display

LEAST = 10        # percent. With less you can't find the menu any more
CLOSE = 6         # percent it may be off from what we asked: some screens only have a few steps
OURS = ("eDP", "LVDS", "DSI")  # what the screen of a laptop is called


def now():
    """How bright it is, in percent, or None. (A file that's free to read)"""
    b = display.backlight()
    return round(b[1] / b[2] * 100) if b and b[2] else None


class Light:
    def __init__(self):
        self._send = su.Latest(self._work)

    @staticmethod
    def there(widget):
        """Is it on a screen we can do this for?"""
        win = widget.get_window()
        if not win or now() is None:
            return False
        screen = Gdk.Screen.get_default()
        return (screen.get_monitor_plug_name(screen.get_monitor_at_window(win)) or "").startswith(OURS)

    @staticmethod
    def _work(what):
        """In the background. what: (percent, are we done with it then?)"""
        pct, over = what
        if display.set_backlight_pct(pct) and over:
            su.conf_set("tv_glow_was", None)

    def want(self):
        """What you picked for the TV, or None."""
        v = su.conf_get("tv_glow", None)
        return max(LEAST, min(100, round(v))) if isinstance(v, (int, float)) else None

    def pick(self, pct):
        su.conf_set("tv_glow", max(LEAST, min(100, round(pct))))
        self.on()

    def forget(self):
        su.conf_set("tv_glow", None)
        self.back()

    def on(self):
        want = self.want()
        if want is None:
            return
        was = self._was()
        su.conf_set("tv_glow_was", {"was": was["was"] if was else now(), "set": want})  # (first this, so it can always be put back)
        self._send((want, False))

    @staticmethod
    def _was():
        was = su.conf_get("tv_glow_was", None)
        return was if isinstance(was, dict) and all(isinstance(was.get(k), (int, float)) for k in ("was", "set")) else None

    def _to(self):
        """What it was before the TV, if it's still what we made it. Or None: you changed it since, and that stays."""
        was, is_ = self._was(), now()
        if was and is_ is not None and (self._send.busy or abs(is_ - was["set"]) <= CLOSE):
            return was["was"]
        if was and is_ is not None:
            su.conf_set("tv_glow_was", None)
        return None

    def back(self):
        to = self._to()
        if to is not None:
            self._send((to, True))

    def quit(self):
        """The app is closing, so now or never. (Never: then it's the first thing next time)"""
        to = self._to()
        if to is not None:
            t = threading.Thread(target=self._work, args=((to, True),), daemon=True)
            t.start()
            t.join(2.5)
