"""What a mouse driver looks like. Copy docs/examples/mouse_driver_template.py to get started.

A driver is a Python file (or folder) that defines DRIVER = YourDriverClass. Built-in drivers live in
app/mice/, your own in ~/.config/jays-tech-station/mice/. Tech Station finds them by themselves.

Two ways to make one:
  * Simple: fill in `caps`, write read() and apply(). Tech Station builds the settings page for you
    (DPI steps, polling rate, lighting, button mapping, whichever you list).
  * Custom: also write panel(page, node) and return your own GTK panel (see mice/venus/).
"""
import fcntl
import glob
import os
import re


class MouseDriver:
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

    def __init__(self, node):
        self.node = node      # /dev/hidrawN
        self.fd = None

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

    # --- helpers for talking to hidraw
    def __enter__(self):
        self.fd = os.open(self.node, os.O_RDWR)
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def send_feature(self, data):
        """HIDIOCSFEATURE: data[0] is the report ID."""
        buf = bytearray(data)
        fcntl.ioctl(self.fd, _ioc(0x06, len(buf)), buf)

    def get_feature(self, report_id, size):
        """HIDIOCGFEATURE: returns `size` bytes starting with the report ID."""
        buf = bytearray(size)
        buf[0] = report_id
        fcntl.ioctl(self.fd, _ioc(0x07, size), buf)
        return bytes(buf)

    def write(self, data):
        """An output report (plain write)."""
        os.write(self.fd, bytes(data))

    def read_report(self, size=64):
        return os.read(self.fd, size)


def _ioc(nr, size):
    return (3 << 30) | (size << 16) | (ord("H") << 8) | nr


def hidraw_devices():
    """[{node, vid, pid, interface, name}] for every hidraw device plugged in."""
    out = []
    for d in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        try:
            with open(os.path.join(d, "device", "uevent")) as f:
                ue = f.read()
        except OSError:
            continue
        m = re.search(r"HID_ID=\w+:([0-9A-Fa-f]{8}):([0-9A-Fa-f]{8})", ue)
        if not m:
            continue
        name = re.search(r"HID_NAME=(.*)", ue)
        real = os.path.realpath(os.path.join(d, "device"))
        iface = re.findall(r":\d+\.(\d+)/", real + "/")
        out.append({"node": "/dev/" + os.path.basename(d), "vid": int(m.group(1), 16), "pid": int(m.group(2), 16),
                    "interface": int(iface[-1]) if iface else None, "name": name.group(1).strip() if name else ""})
    return out
