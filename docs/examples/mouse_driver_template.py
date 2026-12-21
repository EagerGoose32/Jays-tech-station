"""Template for a simple mouse driver. Copy it to ~/.config/jays-tech-station/mice/my_mouse.py,
fill in the parts marked TODO, then press "Look again" on the Mouse page.

This example pretends to be a mouse that takes 8-byte feature reports with report ID 0x04.
Your mouse will be different: see docs/mouse-drivers.md for how to find out what it speaks.
"""
from mice.base import MouseDriver


class MyMouse(MouseDriver):
    name = "Example Gaming Mouse"           # TODO: what people call it
    ids = [(0x1234, 0x5678)]                # TODO: from `lsusb`, e.g. "ID 1234:5678 Example Corp. Mouse"
    interface = 1                           # TODO: which USB interface takes settings (None = first found)
    notes = "DPI and polling rate. Lighting not done yet."

    # Only list what you've actually got working. Each key adds a section to the page.
    caps = {
        "dpi": {"min": 400, "max": 12000, "step": 100, "max_stages": 4},
        "polling": [125, 500, 1000],
        "live": ["polling"],                # polling changes right away; DPI waits for "Apply to mouse"
    }

    POLLING_CODE = {125: 0x08, 500: 0x02, 1000: 0x01}   # TODO: whatever your mouse expects

    def read(self):
        """Ask the mouse what it's set to. Return only what you can read; the rest starts at defaults."""
        reply = self.get_feature(0x04, 8)   # TODO: your mouse's "read settings" request
        stages = [b * 100 for b in reply[2:6] if b]
        return {"dpi": {"stages": stages or [800, 1600], "current": reply[1]}}

    def apply(self, changes):
        """Write only what changed. `changes` looks like what read() returns."""
        if "dpi" in changes:
            d = changes["dpi"]
            pkt = [0x04, 0x01, d["current"]] + [s // 100 for s in d["stages"]] + [0] * 8
            self.send_feature(pkt[:8])      # TODO: your mouse's "write DPI" packet
        if "polling" in changes:
            self.send_feature([0x04, 0x02, self.POLLING_CODE[changes["polling"]], 0, 0, 0, 0, 0])


DRIVER = MyMouse                            # Tech Station looks for this name
