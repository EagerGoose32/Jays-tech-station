"""UtechSmart Venus / Venus Pro (wired) — a full custom driver with its own page."""
from mice.base import MouseDriver
from mice.venus import protocol


class Venus(MouseDriver):
    name = "UtechSmart Venus (wired)"
    ids = [(protocol.VID, protocol.PID)]
    interface = protocol.IFACE
    notes = "Buttons, DPI steps, lighting and polling rate, saved on the mouse itself."

    def panel(self, page):
        from mice.venus.panel import Panel
        return Panel(page, self.node)


DRIVER = Venus
