"""Template keyboard lighting driver for Jay's Tech Station.

1. Copy this file to ~/.config/jays-tech-station/keyboards/my_keyboard.py
2. Fill in name, ids and caps, and write apply() (and read() if the keyboard can report its state).
3. On the Keyboard page press 'Allow lighting access' next to your keyboard, replug it, press 'Look again'.

Most RGB keyboards already work through OpenRGB: check https://openrgb.org/devices.html first.
See docs/keyboards.md for how to find the bytes your keyboard wants.
"""
from keyboards.base import KeyboardDriver


class TemplateKeyboard(KeyboardDriver):
    name = "My RGB keyboard"
    ids = [(0x0000, 0x0000)]  # (vendor, product) from `lsusb`, e.g. "ID 258a:0049" → (0x258A, 0x0049)
    interface = None           # the USB interface that takes lighting commands (None = first found)
    notes = "Made with the template; replace me."
    caps = {
        "effects": [(0, "Off"), (1, "Static"), (2, "Breathing"), (3, "Rainbow wave")],
        "color_effects": [1, 2],
        "speed": (0, 4),
        "brightness": (0, 4),
        # per-key keyboards: the effect that shows painted keys, and where each key sits
        # "per_key": {"effect": 4, "keys": [("Esc", 0, 0, 0, 1), ("F1", 1, 2, 0, 1), ("Space", 80, 3, 5, 6)]},
    }

    def read(self):
        # If the keyboard can tell you its current settings, ask it here, e.g.:
        #   reply = self.get_feature(0x07, 64)
        #   return {"effect": reply[2], "colors": [tuple(reply[3:6])], "brightness": reply[6]}
        return {}

    def apply(self, state):
        effect = state.get("effect", 1)
        r, g, b = (state.get("colors") or [(255, 255, 255)])[0]
        speed = state.get("speed", 2)
        bright = state.get("brightness", 4)
        # Replace with your keyboard's real command (this made-up one won't do anything):
        packet = [0x07, 0x01, effect, r, g, b, speed, bright] + [0] * 56
        self.send_feature(packet)
        # per-key: state["keys"] is {led_number: (r, g, b)}


DRIVER = TemplateKeyboard
