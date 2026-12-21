"""What a keyboard lighting driver looks like. Copy docs/examples/keyboard_driver_template.py to start.

Most RGB keyboards already work through OpenRGB (the Keyboard page sets it up for you), so you only
need a driver for a keyboard OpenRGB doesn't know. A driver is a Python file (or folder) that defines
DRIVER = YourDriverClass. Built-in drivers live in app/keyboards/drivers/, yours in
~/.config/jays-tech-station/keyboards/. Tech Station finds them by themselves.

Fill in `caps`, write read() and apply(), and the Keyboard page draws the controls for you.
"""
from hiddev import HidDevice, hidraw_devices

__all__ = ["KeyboardDriver", "DriverLight", "hidraw_devices"]  # drivers can import hidraw_devices from here


class KeyboardDriver(HidDevice):
    name = "Unnamed keyboard"
    ids = []            # [(vendor_id, product_id)], e.g. [(0x258A, 0x0049)]
    interface = None    # USB interface number that takes the lighting commands (None = the first one)
    notes = ""          # shown under the keyboard's name
    caps = {
        # "effects": [(0, "Off"), (1, "Static"), (2, "Breathing"), (3, "Rainbow wave")],
        # "color_effects": [1, 2],       # effects that use the colour you pick
        # "speed": (0, 4),               # slowest, fastest
        # "brightness": (0, 4),          # darkest, brightest
        # "per_key": {"effect": 9,       # the effect that shows painted keys
        #             "keys": [("Esc", 0, 0, 0, 1), ("F1", 1, 2, 0, 1)]},  # (label, led, x, y, width)
    }

    def read(self):
        """What's on the keyboard now: {"effect": 1, "colors": [(255, 0, 0)], "speed": 2, "brightness": 4,
        "keys": {led: (r, g, b)}}. Leave out what you can't read."""
        return {}

    def apply(self, state):
        """Put `state` (same shape as read()) on the keyboard. Called shortly after every change."""
        raise NotImplementedError


class DriverLight:
    """Wraps a KeyboardDriver so the Keyboard page can drive it like any other light."""
    source = "driver"

    def __init__(self, cls, node, where):
        self.cls, self.node = cls, node
        self.name = cls.name
        self.key = f"driver:{cls.__name__}"
        self.notes = f"Lit through a driver ({where})" + (f" · {cls.notes}" if cls.notes else "")

    def info(self):
        c = self.cls.caps or {}
        pk = c.get("per_key") or {}
        effects = []
        for eid, name in c.get("effects", []):
            per_key = pk.get("effect") == eid
            effects.append({"id": eid, "name": name, "colors": 1 if eid in c.get("color_effects", []) else 0,
                            "speed": c.get("speed"), "brightness": c.get("brightness"), "directions": None,
                            "random": False, "per_key": per_key, "saveable": False})
        layout = [{"label": k[0], "led": k[1], "x": k[2], "y": k[3], "w": k[4] if len(k) > 4 else 1}
                  for k in pk.get("keys", [])]
        return {"effects": effects, "layout": layout}

    def read(self):
        import sysutil as su
        if su.FAKE:
            return {}
        with self.cls(self.node) as d:
            return d.read() or {}

    def apply(self, state, save=False):
        import sysutil as su
        if su.FAKE:
            return
        with self.cls(self.node) as d:
            d.apply(state)
