"""UtechSmart Venus (wired, Holtek 04D9:FC55) over raw hidraw.

Protocol from Es00bac's MIT-licensed UtechSmart-Venus-Pro-Linux-MMO-Mouse-Utility
(holtek_protocol.py, Copyright (c) 2026 Jarrod Cary), re-implemented on plain
hidraw ioctls so it needs no python3-hid. Interface 2, feature reports
0x02 (16 bytes) / 0x03 (64 bytes):
  F2 read, F3 write (staged in flash), F1 commit per category + exit + reset,
  F5 polling rate (immediate).
Settings live on the mouse's own flash. Every Apply is a flash write and makes
the mouse drop off USB for ~2 s while it reloads, so we only write on Apply.
"""
import fcntl
import glob
import os
import re
import time

VID, PID, IFACE = 0x04D9, 0xFC55, 2
RID_SHORT = 0x02
F1, F2, F3, F5 = 0xF1, 0xF2, 0xF3, 0xF5

PROFILE_BASES = [0x0040, 0x0100, 0x01B0, 0x0260, 0x0310]
LED_ADDRS = [0x0448, 0x0450, 0x0458, 0x0460, 0x0468]
ADDR_ACTIVE_PROFILE = 0x003D
BTN_SLOTS = 20
DPI_STEP = 200
DPI_MAX = 16400  # what the mouse is sold as; the protocol allows more, the sensor doesn't

POLLING = {125: 0x08, 250: 0x04, 500: 0x02, 1000: 0x01}

# LED mode byte on the Holtek Venus. The reference tool borrowed names from the
# Areson chip (2 = neon, 3 = breathing), but on a real Venus 3 cycles colors
# (confirmed 2026-12-21), so on this chip 3 is the cycle and 2 is the other one.
MODE_OFF, MODE_STEADY, MODE_PULSE, MODE_CYCLE = 0x00, 0x01, 0x02, 0x03
LED_MODES = [(MODE_OFF, "Off"), (MODE_STEADY, "Steady"), (MODE_CYCLE, "Color cycle"),
             (MODE_PULSE, "Breathing (not confirmed yet)")]

# --- button slots -> where they are on the mouse -----------------------------
# slot index: (short name, long name, where)
SLOTS = {
    0: ("L", "Left button", "top"),
    1: ("R", "Right button", "top"),
    2: ("Wheel", "Wheel click", "top"),
    3: ("Fire", "Fire button (next to left click)", "top"),
    4: ("DPI +", "DPI up (behind the wheel)", "top"),
    5: ("DPI −", "DPI down (behind the wheel)", "top"),
    19: ("Mode", "Profile / mode button", "top"),
}
for n in range(1, 13):
    SLOTS[5 + n] = (str(n), f"Side button {n}", "side")

# Factory map (profiles 1-4 as read off a real mouse by the reference project)
FACTORY = [
    (0x81, 0, 0, 0), (0x82, 0, 0, 0), (0x83, 0, 0, 0), (0x92, 0x03, 0x01, 0),
    (0x8A, 0, 0, 0), (0x89, 0, 0, 0),
    (0x90, 0, 0x59, 0), (0x90, 0, 0x5A, 0), (0x90, 0, 0x5B, 0), (0x90, 0, 0x5C, 0),
    (0x90, 0, 0x5D, 0), (0x90, 0, 0x5E, 0), (0x90, 0, 0x5F, 0), (0x90, 0, 0x60, 0),
    (0x90, 0, 0x61, 0), (0x90, 0, 0x62, 0), (0x90, 0, 0x56, 0), (0x90, 0, 0x57, 0),
    (0x00, 0, 0, 0), (0x8D, 0, 0, 0),
]

# --- actions -----------------------------------------------------------------
SIMPLE = {  # type byte -> name
    0x81: "Left click", 0x82: "Right click", 0x83: "Middle click",
    0x84: "Back", 0x85: "Forward",
    0x8A: "DPI up", 0x89: "DPI down",
    0x8D: "Profile switch", 0x94: "Profile up", 0x95: "Profile down",
    0x00: "Disabled",
}
ACTIONS = ["Left click", "Right click", "Middle click", "Back", "Forward",
           "Keyboard key", "Media key", "Fire (rapid click)",
           "DPI up", "DPI down", "Profile switch", "Profile up", "Profile down", "Disabled"]
NAME_TO_TYPE = {v: k for k, v in SIMPLE.items()}

MODS = [(0x01, "Ctrl"), (0x02, "Shift"), (0x04, "Alt"), (0x08, "Super")]

# Consumer (media) usages. Encoding 8E 01 lo hi is from the vendor utility's
# function table, documented by the reference project but not yet exposed there:
# treat as experimental.
MEDIA = [(0x00CD, "Play / pause"), (0x00B5, "Next track"), (0x00B6, "Previous track"),
         (0x00B7, "Stop"), (0x00E9, "Volume up"), (0x00EA, "Volume down"), (0x00E2, "Mute")]
MEDIA_NAME = dict(MEDIA)

# HID keyboard usages, with names
KEYS = {}
for i, ch in enumerate("abcdefghijklmnopqrstuvwxyz"):
    KEYS[0x04 + i] = ch.upper()
for i, ch in enumerate("1234567890"):
    KEYS[0x1E + i] = ch
KEYS.update({0x28: "Enter", 0x29: "Esc", 0x2A: "Backspace", 0x2B: "Tab", 0x2C: "Space",
             0x2D: "-", 0x2E: "=", 0x2F: "[", 0x30: "]", 0x31: "\\", 0x33: ";", 0x34: "'",
             0x35: "`", 0x36: ",", 0x37: ".", 0x38: "/", 0x39: "Caps Lock",
             0x46: "Print Screen", 0x47: "Scroll Lock", 0x48: "Pause", 0x49: "Insert",
             0x4A: "Home", 0x4B: "Page Up", 0x4C: "Delete", 0x4D: "End", 0x4E: "Page Down",
             0x4F: "Right", 0x50: "Left", 0x51: "Down", 0x52: "Up", 0x53: "Num Lock",
             0x54: "Numpad /", 0x55: "Numpad *", 0x56: "Numpad -", 0x57: "Numpad +",
             0x58: "Numpad Enter", 0x63: "Numpad .", 0x65: "Menu"})
for i in range(12):
    KEYS[0x3A + i] = f"F{i + 1}"
for i in range(12):
    KEYS[0x68 + i] = f"F{i + 13}"
for i in range(9):
    KEYS[0x59 + i] = f"Numpad {i + 1}"
KEYS[0x62] = "Numpad 0"

# GDK keyval name -> HID usage (for "press a key")
GDK_TO_HID = {v.lower(): k for k, v in KEYS.items() if len(v) == 1 and v.isalnum()}
GDK_TO_HID.update({
    "return": 0x28, "escape": 0x29, "backspace": 0x2A, "tab": 0x2B, "iso_left_tab": 0x2B, "space": 0x2C,
    "minus": 0x2D, "equal": 0x2E, "bracketleft": 0x2F, "bracketright": 0x30, "backslash": 0x31,
    "semicolon": 0x33, "apostrophe": 0x34, "grave": 0x35, "comma": 0x36, "period": 0x37,
    "slash": 0x38, "caps_lock": 0x39, "print": 0x46, "scroll_lock": 0x47, "pause": 0x48,
    "insert": 0x49, "home": 0x4A, "page_up": 0x4B, "prior": 0x4B, "delete": 0x4C, "end": 0x4D,
    "page_down": 0x4E, "next": 0x4E, "right": 0x4F, "left": 0x50, "down": 0x51, "up": 0x52,
    "num_lock": 0x53, "kp_divide": 0x54, "kp_multiply": 0x55, "kp_subtract": 0x56, "kp_add": 0x57,
    "kp_enter": 0x58, "kp_decimal": 0x63, "kp_delete": 0x63, "menu": 0x65,
    "kp_1": 0x59, "kp_2": 0x5A, "kp_3": 0x5B, "kp_4": 0x5C, "kp_5": 0x5D, "kp_6": 0x5E,
    "kp_7": 0x5F, "kp_8": 0x60, "kp_9": 0x61, "kp_0": 0x62,
    "kp_end": 0x59, "kp_down": 0x5A, "kp_next": 0x5B, "kp_left": 0x5C, "kp_begin": 0x5D,
    "kp_right": 0x5E, "kp_home": 0x5F, "kp_up": 0x60, "kp_prior": 0x61, "kp_insert": 0x62,
})
for i in range(24):
    GDK_TO_HID[f"f{i + 1}"] = 0x3A + i if i < 12 else 0x68 + (i - 12)


def describe(entry):
    """4 raw bytes -> (action name, short text for the blueprint)."""
    t, a, b, c = entry
    if t == 0x90:
        k = KEYS.get(b, f"key 0x{b:02X}")
        return "Keyboard key", k
    if t == 0x8F:
        mods = "+".join(n for bit, n in MODS if a & bit)
        k = KEYS.get(b, f"0x{b:02X}")
        return "Keyboard key", f"{mods}+{k}" if mods else k
    if t == 0x8E:
        u = b | (c << 8)
        return "Media key", MEDIA_NAME.get(u, f"media 0x{u:04X}")
    if t == 0x92:
        return "Fire (rapid click)", f"Fire ×{a}"
    if t in SIMPLE:
        n = SIMPLE[t]
        short = {"Left click": "Left click", "Right click": "Right click", "Middle click": "Middle",
                 "Profile switch": "Profile", "Disabled": "—"}.get(n, n)
        return n, short
    return "Unknown", f"0x{t:02X}"


def encode(action, key=0, mods=0, media=0x00CD, repeat=3):
    """Action -> 4 raw bytes."""
    if action == "Keyboard key":
        if mods:
            return (0x8F, mods & 0x0F, key & 0xFF, 0)
        return (0x90, 0, key & 0xFF, 0)
    if action == "Media key":
        return (0x8E, 0x01, media & 0xFF, (media >> 8) & 0xFF)
    if action == "Fire (rapid click)":
        return (0x92, max(2, min(10, int(repeat))), 0x01, 0)
    return (NAME_TO_TYPE[action], 0, 0, 0)


# --- hidraw ------------------------------------------------------------------
def _ioc(nr, size):
    return (3 << 30) | (size << 16) | (ord("H") << 8) | nr


def find_node():
    """/dev/hidrawN for the Venus's config interface, or None."""
    for d in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        try:
            with open(os.path.join(d, "device", "uevent")) as f:
                ue = f.read()
        except OSError:
            continue
        if f"HID_ID=0003:{VID:08X}:{PID:08X}" not in ue.upper():
            continue
        real = os.path.realpath(os.path.join(d, "device"))
        m = re.findall(r":\d+\.(\d+)/", real + "/")
        if m and int(m[-1]) == IFACE:
            return "/dev/" + os.path.basename(d)
    return None


def plugged_in():
    for d in glob.glob("/sys/bus/usb/devices/*"):
        try:
            with open(os.path.join(d, "idVendor")) as a, open(os.path.join(d, "idProduct")) as b:
                if int(a.read(), 16) == VID and int(b.read(), 16) == PID:
                    return True
        except (OSError, ValueError):
            continue
    return False


class Venus:
    def __init__(self, node):
        self.node = node
        self.fd = None

    def __enter__(self):
        self.fd = os.open(self.node, os.O_RDWR)
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def _send(self, data):
        buf = bytes(data)
        fcntl.ioctl(self.fd, _ioc(0x06, len(buf)), buf)
        time.sleep(0.008)

    def _get(self, size=16):
        buf = bytearray(size)
        buf[0] = RID_SHORT
        fcntl.ioctl(self.fd, _ioc(0x07, size), buf, True)
        return bytes(buf)

    def read(self, addr, length):
        req = bytearray(16)
        req[0], req[1], req[2], req[3], req[4] = RID_SHORT, F2, addr & 0xFF, addr >> 8, length
        self._send(req)
        time.sleep(0.005)
        resp = self._get(16)
        return resp[8:8 + length]

    def read_block(self, addr, length):
        out = bytearray()
        for off in range(0, length, 8):
            out += self.read(addr + off, min(8, length - off))
        return bytes(out)

    def write(self, addr, data):
        pkt = bytearray(16)
        pkt[0], pkt[1], pkt[2], pkt[3], pkt[4] = RID_SHORT, F3, addr & 0xFF, addr >> 8, len(data)
        pkt[8:8 + len(data)] = data
        self._send(pkt)

    def ctrl(self, b2, b3):
        pkt = bytearray(16)
        pkt[0], pkt[1], pkt[2], pkt[3] = RID_SHORT, F1, b2, b3
        self._send(pkt)
        time.sleep(0.01)

    # ---- high level --------------------------------------------------------
    def read_profile(self, profile=None):
        active = self.read(ADDR_ACTIVE_PROFILE, 1)[0] & 0x7F
        p = active if profile is None else profile
        p = p if 0 <= p <= 4 else 0
        base = PROFILE_BASES[p]
        head = self.read(base, 4)
        n = head[0] if 1 <= head[0] <= 10 else 5
        raw = self.read_block(base + 4, n * 6)
        stages, colors = [], []
        for i in range(n):
            e = raw[i * 6:(i + 1) * 6]
            if len(e) < 3 or e[1] == 0:
                break
            stages.append(e[1] * DPI_STEP)
            colors.append(e[2])
        led = self.read(LED_ADDRS[p], 8)
        braw = self.read_block(base + 0x40, 2 + BTN_SLOTS * 4)
        buttons = [tuple(braw[2 + i * 4: 6 + i * 4]) for i in range(BTN_SLOTS)]
        return {
            "active": active, "profile": p,
            "stages": stages, "colors": colors,
            "current": min(head[2], max(0, len(stages) - 1)),
            "led": {"r": led[1], "g": led[2], "b": led[3], "mode": led[4],
                    "brightness": led[5], "speed": led[6]},
            "buttons": buttons,
        }

    def apply(self, profile, stages=None, current=0, colors=None, led=None, buttons=None):
        """Write whatever is given, commit those categories, reset the mouse."""
        base = PROFILE_BASES[profile]
        cats = 0
        self.ctrl(0x02, 0x01)  # enter write mode
        if stages:
            colors = list(colors or [])
            self.write(base, bytes([len(stages), 0, current & 0xFF, 0]))
            data = bytearray()
            for i, dpi in enumerate(stages):
                raw = max(1, min(DPI_MAX // DPI_STEP, int(dpi) // DPI_STEP))
                data += bytes([0x01, raw, colors[i] if i < len(colors) else 0, 0, 0, 0])
            for off in range(0, len(data), 8):
                self.write(base + 4 + off, bytes(data[off:off + 8]))
            cats |= 0x04
        if led:
            self.write(LED_ADDRS[profile], bytes([
                0x80, led["r"] & 0xFF, led["g"] & 0xFF, led["b"] & 0xFF,
                led["mode"] & 0xFF, led["brightness"] & 0xFF, led["speed"] & 0xFF, 0x03]))
            cats |= 0x08
        if buttons:
            self.write(base + 0x40, bytes([BTN_SLOTS & 0xFF, 0]))
            for i, e in enumerate(buttons[:BTN_SLOTS]):
                self.write(base + 0x40 + 2 + i * 4, bytes(e))
            cats |= 0x02
        for bit in (0x02, 0x04, 0x08):
            if cats & bit:
                self.ctrl(0x02, bit)
        self.ctrl(0x02, 0x10)  # exit write mode
        pkt = bytearray(16)
        pkt[0], pkt[1] = RID_SHORT, F1  # reset: mouse reloads from flash, drops off USB
        try:
            self._send(pkt)
        except OSError:
            pass

    def set_polling(self, hz):
        pkt = bytearray(16)
        pkt[0], pkt[1], pkt[2] = RID_SHORT, F5, POLLING[hz]
        self._send(pkt)
        time.sleep(0.1)


def wait_back(timeout=10.0):
    """After a reset the mouse re-enumerates; wait for its node to come back."""
    time.sleep(1.5)
    end = time.time() + timeout
    while time.time() < end:
        n = find_node()
        if n and os.access(n, os.R_OK | os.W_OK):
            time.sleep(0.4)
            return n
        time.sleep(0.3)
    return None
