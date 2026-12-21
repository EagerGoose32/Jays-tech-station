"""What a mouse driver looks like. Copy docs/examples/mouse_driver_template.py to get started.

A driver is a Python file (or folder) that defines DRIVER = YourDriverClass. Built-in drivers live in
app/mice/, your own in ~/.config/jays-tech-station/mice/. Tech Station finds them by themselves.

Two ways to make one:
  * Simple: fill in `caps`, write read() and apply(). Tech Station builds the settings page for you
    (DPI steps, polling rate, lighting, button mapping, whichever you list).
  * Custom: also write panel(page, node) and return your own GTK panel (see mice/venus/).
"""
from hiddev import HidDevice, hidraw_devices

__all__ = ["MouseDriver", "hidraw_devices"]  # drivers can import hidraw_devices from here


class MouseDriver(HidDevice):
    name = "Unnamed mouse"
    ids = []            # [(vendor_id, product_id)], e.g. [(0x04D9, 0xFC55)]
    interface = None    # USB interface number that takes the settings (None = the first one found)
    notes = ""          # shown under the mouse's name, e.g. "Wired only. Lighting not supported yet."
    # What the automatic page shows. Leave a key out if the mouse can't do it.
    caps = {
        # "dpi": {"min": 200, "max": 16000, "step": 100, "max_stages": 5},
        # "polling": [125, 250, 500, 1000],
        # "led": {"modes": [(0, "Off"), (1, "Steady"), (2, "Breathing")], "color": True,
        #         "brightness": (0, 100)},
        # "buttons": {"slots": {0: "Left", 1: "Right", 2: "Wheel"},
        #             "actions": ["Left click", "Right click", "Middle click", "Back", "Forward", "Disabled"]},
        # "live": ["polling"],   # settings that change right away (no Apply)
    }

    # --- the two things a simple driver has to write
    def read(self):
        """Return what's on the mouse now, using the same keys as caps:
        {"dpi": {"stages": [800, 1600], "current": 0}, "polling": 1000,
         "led": {"mode": 1, "rgb": (255, 0, 0), "brightness": 50}, "buttons": {0: "Left click", …}}
        Leave out anything you can't read; the page then starts from defaults."""
        return {}

    def apply(self, changes):
        """Write `changes` (same shape as read(), only the parts that changed) to the mouse."""
        raise NotImplementedError

    # --- optional
    def panel(self, page):
        """Return an object with .body (a Gtk widget) and .refresh() to replace the automatic page."""
        return None
