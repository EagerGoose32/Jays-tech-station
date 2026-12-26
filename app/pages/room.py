"""What Media and Lab share with Home: a warm room with a light in it, and things that move over when the window gets narrow."""
from gi.repository import GLib

import daily
import ui

LEAST = 80     # letters: the narrowest a room gets
WIDEST = 1400  # on a big screen everything stays together in the middle


class Room(ui.Page):
    def __init__(self, app):
        super().__init__(app)
        self.widget.remove(self.widget.get_child())
        self.widget = ui.Shrinks(self.body, LEAST)
        ui.cls(self.body, "lamp").set_spacing(22)
        self.light = ui.Light(self.body)
        self._lit, self._size, self._waiting = None, (0, 0), 0
        self.widget.connect("size-allocate", self._resized)

    def lit(self, css):
        """Other lamps. None: the time of day."""
        if css != self._lit:
            self._lit = css
            self.light.set(css or b"")

    def daylight(self):
        self.light.set(part=daily.part())

    def _resized(self, _w, a):
        if (a.width, a.height) != self._size:
            self._size = a.width, a.height
            self.rearrange()

    def rearrange(self):
        if not self._waiting:
            self._waiting = GLib.idle_add(self._settle)  # not while GTK is still handing out sizes

    def _settle(self):
        self._waiting = 0
        width, high = self._size
        edge = max(0, (width - ui.px(60) - ui.px(WIDEST)) // 2)
        for ch in self.body.get_children():
            if ch.get_margin_start() != edge:
                ch.set_margin_start(edge)
                ch.set_margin_end(edge)
        self.arrange(max(1, min(width - ui.px(60), ui.px(WIDEST))), high)
        return False

    def arrange(self, room, high):
        pass
