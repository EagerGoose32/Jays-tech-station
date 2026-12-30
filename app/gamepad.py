"""Reading game controllers: any the kernel knows as a joystick, over USB or Bluetooth, with nothing extra to install.
Only while someone listens. No windows in here."""
import array
import fcntl
import glob
import os
import struct

AXMAP, BTNMAP, NAME = 0x80406A32, 0x84006A34, 0x80806A13  # joystick.h: which axis and button is which, and what it's called
EVENT = struct.Struct("IhBB")                             # when, how far, what kind, which one
BUTTON, AXIS, FIRST = 1, 2, 0x80  # FIRST: how it is now, not something you just did. Sent when we open it, and after Linux had to skip some
SOUTH = 0x130
BUTTONS = {SOUTH: "open", 0x131: "back", 0x133: "north", 0x134: "west", 0x136: "l1", 0x137: "r1", 0x13B: "start",
           0x220: "up", 0x221: "down", 0x222: "left", 0x223: "right"}
LEVERS = {0x138: "l2", 0x139: "r2"}
SQUEEZES = ("l2", "r2")
TWITCH, WORN = 30, 3         # ms: no finger lets go of L2 or R2 this fast. That often, and it's the controller
PUSH, REST = 20000, 13000   # a stick counts as pushed from the first and as let go below the second (of 32767)
LABELS = {"playstation": ("✕", "○", "□", "△"), "nintendo": ("B", "A", "Y", "X"), "xbox": ("A", "B", "X", "Y")}
MORE = ("right", "down", "ahead")
WINDS = ("rewind", "ahead")  # a stick to the left and to the right, while it does that on the TV
START = {"playstation": "OPTIONS", "nintendo": "+", "xbox": "☰"}
VENDORS = {"054c": "playstation", "057e": "nintendo"}


class Pad:
    """One controller. feed() turns what it sends into [(key, True for pressed)]; `scroll` is the right stick, -1 to 1.
    `winds` is the stick that rewinds and fast forwards now: "left", "right" or "". padnav.py says so."""

    def __init__(self, axes, buttons, brand="xbox", name="", fd=None, node=""):
        self.axes, self.brand, self.name, self.fd, self.node = list(axes), brand, name, fd, node
        self.buttons = [BUTTONS.get(b) for b in buttons]
        if brand == "xbox":  # that driver has its X and Y the other way round
            self.buttons = [{"north": "west", "west": "north"}.get(b, b) for b in self.buttons]
        self.right = 4 if 4 in self.axes else 5
        self.side = 3 if self.right == 4 else 2  # the right stick, left and right
        self.winds = ""
        # L2 and R2 are levers here. (On older pads the right stick sits on one of those numbers, and they're buttons)
        self.levers = {2: "l2", 5: "r2"} if self.right == 4 else {}
        if not self.levers:
            self.buttons = [LEVERS.get(b, k) for b, k in zip(buttons, self.buttons)]
        self.at, self.pushed, self.scroll, self.rest = {}, {}, 0.0, b""
        self.down = set()    # buttons we said were pressed
        self.since, self.lasted = {}, {}  # L2 and R2, in the kernel's ms: when it went down, and how long it was the last time
        self.twitches = {}   # and how often it was too short to be you
        self.told = set()    # which of them we told you about

    def worn(self, key):
        """Does L2 or R2 press itself? A broken D-pad can do that: it leaks into the trigger next to it."""
        return self.twitches.get(key, 0) >= WORN

    def _time(self, key, down, when):
        if down:
            self.since[key] = when
        elif key in self.since:
            self.lasted[key] = (when - self.since.pop(key)) & 0xFFFFFFFF
            if self.lasted[key] < TWITCH:
                self.twitches[key] = self.twitches.get(key, 0) + 1

    def labels(self):
        """What's printed on the buttons for (open, back, west, north)."""
        return LABELS[self.brand]

    def feed(self, data):
        out, data = [], self.rest + data
        whole = len(data) // EVENT.size * EVENT.size
        self.rest = data[whole:]
        for when, value, kind, n in EVENT.iter_unpack(data[:whole]):
            first, kind, had = kind & FIRST, kind & ~FIRST, len(out)
            if kind == BUTTON and n < len(self.buttons) and self.buttons[n]:
                if not first or (not value and n in self.down):  # we missed it being let go
                    out.append((self.buttons[n], bool(value)))
                    (self.down.add if value else self.down.discard)(n)
            elif kind == AXIS and n < len(self.axes):
                code = self.axes[n]
                self.at[code] = value
                if code == self.right:
                    self.scroll = 0.0 if abs(value) < 6000 else value / 32767
                elif code in self.levers:
                    out += self._lever(code, value, first)
                elif code in (0, 1, 0x10, 0x11, self.side):  # the left stick and the d-pad, and the right stick for winding
                    out += self._push(code, value, first)
            for key, down in out[had:]:
                if key in SQUEEZES:
                    self._time(key, down, when)
        return out

    def _lever(self, code, value, first):
        """Half way down counts as pressed."""
        was = bool(self.pushed.get(code))
        now = value > (-REST if was else 0)
        if now == was:
            return []
        self.pushed[code] = now
        return [] if first and now else [(self.levers[code], now)]

    def _push(self, code, value, first):
        was = self.pushed.get(code)
        if was and abs(value) > REST and (value > 0) == (was in MORE):
            return []
        now = None if abs(value) < PUSH else self._means(code, value > 0)
        self.pushed[code] = now
        # a missed release still counts, or the ring would keep running that way
        return [] if now == was else [(was, False)] * bool(was) + [(now, True)] * bool(now and not first)

    def _means(self, code, more):
        """What pushing it that way is."""
        if code in (0, self.side):
            if self.winds == ("left" if code == 0 else "right"):
                other = self.at.get(1 if code == 0 else self.right, 0)
                return WINDS[more] if abs(self.at[code]) > abs(other) else None  # (mostly up or down isn't meant for this)
            if code == self.side:
                return None
        return (("left", "right") if code in (0, 0x10) else ("up", "down"))[more]


def _ask(fd, what, buf):
    fcntl.ioctl(fd, what, buf)
    return buf


def open_pad(node):
    """The controller behind /dev/input/jsN. None if it isn't one: motion sensors and some keyboards look like joysticks too."""
    fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK)
    try:
        axes = _ask(fd, AXMAP, array.array("B", bytes(64)))
        buttons = _ask(fd, BTNMAP, array.array("H", bytes(1024)))
        name = _ask(fd, NAME, array.array("B", bytes(128))).tobytes().split(b"\0")[0].decode(errors="replace")
        axes, buttons = axes[:axes_of(fd, 0x80016A11)], buttons[:axes_of(fd, 0x80016A12)]
        if SOUTH not in buttons:
            os.close(fd)
            return None
        try:
            with open(f"/sys/class/input/{os.path.basename(node)}/device/id/vendor") as f:
                brand = VENDORS.get(f.read().strip().lower(), "xbox")
        except OSError:
            brand = "xbox"
        return Pad(axes, buttons, brand, name, fd, node)
    except OSError:
        os.close(fd)
        raise


def axes_of(fd, what):
    """How many axes (or buttons) it has."""
    return _ask(fd, what, array.array("B", [0]))[0]


def nodes():
    return sorted(glob.glob("/dev/input/js*"))


def mapper_open():
    """Is AntiMicroX running? It turns the pad into keys and a mouse, so everything would happen twice."""
    for p in glob.glob("/proc/[0-9]*/comm"):
        try:
            with open(p) as f:
                if f.read().strip() == "antimicrox" and os.stat(p).st_uid == os.getuid():
                    return True
        except OSError:
            pass
    return False
