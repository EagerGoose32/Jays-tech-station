"""Talk to OpenRGB, the free app that knows how to light hundreds of RGB keyboards (and mice, RAM,
fans…). Tech Station runs it quietly in the background and speaks its network protocol on this
computer only (127.0.0.1); nothing here talks to other machines.

OpenRGB: https://openrgb.org  ·  protocol notes: https://gitlab.com/OpenRGBDevelopers/OpenRGB-Wiki
"""
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import time

import sysutil as su

HOST, PORT = "127.0.0.1", 6742
PROTO = 4                      # newest protocol we understand; we use min(ours, OpenRGB's)
FLATPAK_ID = "org.openrgb.OpenRGB"
KEYBOARD_TYPES = {5: "keyboard", 18: "keypad"}
TYPE_NAMES = {0: "motherboard", 1: "RAM", 2: "graphics card", 3: "cooler", 4: "LED strip", 5: "keyboard",
              6: "mouse", 7: "mouse pad", 8: "headset", 9: "headset stand", 10: "controller", 11: "light",
              12: "speaker", 13: "virtual", 14: "drive", 15: "case", 16: "microphone", 17: "accessory",
              18: "keypad"}

# packet ids
COUNT, DATA, VERSION, NAME = 0, 1, 40, 50
UPDATE_LEDS, CUSTOM_MODE, UPDATE_MODE, SAVE_MODE = 1050, 1100, 1101, 1102
# mode flags / colour modes
HAS_SPEED, DIR_LR, DIR_UD, DIR_HV, HAS_BRIGHT = 1, 2, 4, 8, 16
HAS_PER_LED, HAS_MODE_COLOR, HAS_RANDOM, MANUAL_SAVE = 32, 64, 128, 256
CM_NONE, CM_PER_LED, CM_MODE, CM_RANDOM = 0, 1, 2, 3
DIRECTIONS = ["Left", "Right", "Up", "Down", "Horizontal", "Vertical"]

PID_FILE = os.path.join(su.HOME, ".cache", "jays-tech-station", "openrgb.pid")
LOG_FILE = os.path.join(su.HOME, ".cache", "jays-tech-station", "openrgb.log")


# ------------------------------------------------------------------ finding / running OpenRGB
def command():
    """How to start OpenRGB here: ['openrgb'] / ['flatpak', 'run', 'org.openrgb.OpenRGB'] / None."""
    if su.FAKE:
        return ["openrgb"]
    if shutil.which("openrgb"):
        return ["openrgb"]
    for base in ("/var/lib/flatpak/app", os.path.join(su.HOME, ".local/share/flatpak/app")):
        if os.path.isdir(os.path.join(base, FLATPAK_ID)):
            return ["flatpak", "run", "--command=openrgb", FLATPAK_ID]
    return None


def running():
    if su.FAKE:
        return True
    try:
        with socket.create_connection((HOST, PORT), timeout=0.5):
            return True
    except OSError:
        return False


def ours():
    """The pid of the OpenRGB we started, if it's still going."""
    try:
        pid = int(open(PID_FILE).read().strip())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def can_limit_to_this_pc(cmd):
    """Newer OpenRGB can be told to listen on this computer only (--server-host)."""
    try:
        p = subprocess.run(cmd + ["--help"], capture_output=True, text=True, timeout=20)
        return "--server-host" in (p.stdout + p.stderr)
    except Exception:  # noqa: BLE001
        return False


def start():
    """Start OpenRGB's background server. Returns (ok, message).
    Never leaves it reachable from the network: either OpenRGB itself listens on 127.0.0.1 only,
    or the firewall is on (which blocks everyone else)."""
    if su.FAKE or running():
        return True, "OpenRGB is running."
    cmd = command()
    if not cmd:
        return False, "OpenRGB isn't installed yet."
    import netcheck
    args = cmd + ["--server", "--server-port", str(PORT), "--noautoconnect"]
    if can_limit_to_this_pc(cmd):
        args += ["--server-host", HOST]
    elif not netcheck.firewall_on():
        return False, ("This OpenRGB can only listen on every network, so it won't start while the firewall is off "
                       "(other people on hotel/café Wi-Fi could change your lights). Turn the firewall on first.")
    os.makedirs(os.path.dirname(PID_FILE), exist_ok=True)
    log = open(LOG_FILE, "w")
    p = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         start_new_session=True)
    with open(PID_FILE, "w") as f:
        f.write(str(p.pid))
    for _ in range(60):  # finding devices takes a few seconds
        time.sleep(0.5)
        if p.poll() is not None:
            tail = open(LOG_FILE).read().strip().splitlines()[-1:] or ["no output"]
            return False, f"OpenRGB stopped right away: {tail[0]}"
        if running():
            time.sleep(2.5)  # let it finish detecting before we ask what it found
            return True, "OpenRGB is running in the background."
    return False, "OpenRGB didn't come up within 30 seconds (see ~/.cache/jays-tech-station/openrgb.log)."


def stop():
    pid = ours()
    if not pid:
        return False, "Tech Station didn't start this OpenRGB, so it's left alone (close it from its own window)."
    try:
        os.killpg(pid, signal.SIGTERM)
    except OSError:
        os.kill(pid, signal.SIGTERM)
    try:
        os.remove(PID_FILE)
    except OSError:
        pass
    return True, "OpenRGB stopped."


# ------------------------------------------------------------------ the protocol
class Client:
    """One short conversation with OpenRGB. Use as `with Client() as c: …`."""

    def __enter__(self):
        self.sock = socket.create_connection((HOST, PORT), timeout=4)
        self.version = 0
        self._send(0, VERSION, struct.pack("<I", PROTO))
        try:  # very old OpenRGB never answers this
            self.sock.settimeout(1.0)
            _dev, data = self._recv(VERSION)
            self.version = min(PROTO, struct.unpack("<I", data[:4])[0])
        except (socket.timeout, OSError):
            self.version = 0
        self.sock.settimeout(6)
        self._send(0, NAME, b"Jay's Tech Station\x00")
        return self

    def __exit__(self, *exc):
        try:
            self.sock.close()
        except OSError:
            pass

    def _send(self, dev, kind, payload=b""):
        self.sock.sendall(struct.pack("<4sIII", b"ORGB", dev, kind, len(payload)) + payload)

    def _exact(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("OpenRGB closed the connection")
            buf += chunk
        return buf

    def _recv(self, want):
        while True:  # skip anything else OpenRGB sends us (like "device list changed")
            magic, dev, kind, size = struct.unpack("<4sIII", self._exact(16))
            if magic != b"ORGB":
                raise ConnectionError("That isn't OpenRGB on port 6742")
            data = self._exact(size) if size else b""
            if kind == want:
                return dev, data

    def count(self):
        self._send(0, COUNT)
        return struct.unpack("<I", self._recv(COUNT)[1][:4])[0]

    def device(self, idx):
        self._send(idx, DATA, struct.pack("<I", self.version))
        return parse_device(self._recv(DATA)[1], self.version, idx)

    def devices(self):
        return [self.device(i) for i in range(self.count())]

    def set_mode(self, dev, mode, save=False):
        body = struct.pack("<i", mode["index"]) + pack_mode(mode, self.version)
        payload = struct.pack("<I", len(body) + 4) + body
        self._send(dev["index"], UPDATE_MODE, payload)
        if save and self.version >= 3:
            self._send(dev["index"], SAVE_MODE, payload)

    def custom_mode(self, dev):
        self._send(dev["index"], CUSTOM_MODE)

    def set_leds(self, dev, colors):
        body = struct.pack("<H", len(colors)) + b"".join(struct.pack("<BBBx", *c) for c in colors)
        self._send(dev["index"], UPDATE_LEDS, struct.pack("<I", len(body) + 4) + body)


class _Reader:
    def __init__(self, data):
        self.d, self.i = data, 0

    def get(self, fmt):
        v = struct.unpack_from("<" + fmt, self.d, self.i)
        self.i += struct.calcsize("<" + fmt)
        return v if len(v) > 1 else v[0]

    def string(self):
        n = self.get("H")
        s = self.d[self.i:self.i + n].split(b"\x00", 1)[0].decode("utf-8", "replace")
        self.i += n
        return s

    def colors(self):
        return [self.get("BBBx") for _ in range(self.get("H"))]


def parse_device(data, version, idx):
    r = _Reader(data)
    r.get("I")  # size
    dev = {"index": idx, "type": r.get("i"), "name": r.string()}
    dev["vendor"] = r.string() if version >= 1 else ""
    dev["description"], dev["version"], dev["serial"], dev["location"] = (r.string() for _ in range(4))
    nmodes = r.get("H")
    dev["active_mode"] = r.get("i")
    modes = []
    for m in range(nmodes):
        mode = {"index": m, "name": r.string(), "value": r.get("i"), "flags": r.get("I"),
                "speed_min": r.get("I"), "speed_max": r.get("I")}
        mode["bright_min"], mode["bright_max"] = r.get("II") if version >= 3 else (0, 0)
        mode["colors_min"], mode["colors_max"], mode["speed"] = r.get("III")
        mode["brightness"] = r.get("I") if version >= 3 else 0
        mode["direction"], mode["color_mode"] = r.get("II")
        mode["colors"] = r.colors()
        modes.append(mode)
    dev["modes"] = modes
    zones, start = [], 0
    for _z in range(r.get("H")):
        z = {"name": r.string(), "type": r.get("i")}
        z["leds_min"], z["leds_max"], z["leds"] = r.get("III")
        z["matrix"] = None
        if r.get("H"):
            h, w = r.get("II")
            z["matrix"] = [[r.get("I") for _x in range(w)] for _y in range(h)]
        if version >= 4:
            for _s in range(r.get("H")):
                r.string()
                r.get("iII")
        z["start"] = start
        start += z["leds"]
        zones.append(z)
    dev["zones"] = zones
    dev["led_names"] = []
    for _l in range(r.get("H")):
        dev["led_names"].append(r.string())
        r.get("I")
    dev["colors"] = r.colors()
    return dev


def pack_mode(m, version):
    out = _string(m["name"]) + struct.pack("<iIII", m["value"], m["flags"], m["speed_min"], m["speed_max"])
    if version >= 3:
        out += struct.pack("<II", m["bright_min"], m["bright_max"])
    out += struct.pack("<III", m["colors_min"], m["colors_max"], m["speed"])
    if version >= 3:
        out += struct.pack("<I", m["brightness"])
    out += struct.pack("<II", m["direction"], m["color_mode"])
    out += struct.pack("<H", len(m["colors"])) + b"".join(struct.pack("<BBBx", *c) for c in m["colors"])
    return out


def _string(s):
    b = s.encode("utf-8") + b"\x00"
    return struct.pack("<H", len(b)) + b


# ------------------------------------------------------------------ as a "light" for the Keyboard page
def key_label(name):
    """'Key: Left Shift' → 'L Shift'; short enough for a key cap."""
    n = re.sub(r"^(Key|LED)\s*:\s*", "", name).strip()
    for a, b in (("Left ", "L "), ("Right ", "R "), ("Number Pad ", "Num "), ("Numpad ", "Num "),
                 ("Page Up", "PgUp"), ("Page Down", "PgDn"), ("Backspace", "Bksp"), ("Escape", "Esc"),
                 ("Caps Lock", "Caps"), ("Scroll Lock", "ScrLk"), ("Print Screen", "PrtSc"),
                 ("Insert", "Ins"), ("Delete", "Del"), ("Windows", "Win"), ("Control", "Ctrl"),
                 ("Media ", ""), ("Up Arrow", "↑"), ("Down Arrow", "↓"), ("Left Arrow", "←"),
                 ("Right Arrow", "→"), ("Pause/Break", "Pause")):
        n = n.replace(a, b)
    return n


class OpenRGBLight:
    source = "OpenRGB"

    def __init__(self, dev):
        self.dev = dev
        self.name = dev["name"]
        self.key = "openrgb:" + (dev["serial"] or dev["location"] or dev["name"])
        self.notes = TYPE_NAMES.get(dev["type"], "device").capitalize() + " · lit through OpenRGB"

    # what the page can show
    def info(self):
        effects = []
        for m in self.dev["modes"]:
            f = m["flags"]
            dirs = []
            if f & DIR_LR:
                dirs += [0, 1]
            if f & DIR_UD:
                dirs += [2, 3]
            if f & DIR_HV:
                dirs += [4, 5]
            per_key = m["color_mode"] == CM_PER_LED or (f & HAS_PER_LED and not f & HAS_MODE_COLOR)
            n = 0
            if f & HAS_MODE_COLOR:
                n = max(1, min(4, m["colors_max"] or len(m["colors"]) or 1))
            effects.append({"id": m["index"], "name": m["name"], "colors": 0 if per_key else n,
                            "speed": (m["speed_min"], m["speed_max"]) if f & HAS_SPEED else None,
                            "brightness": (m["bright_min"], m["bright_max"]) if f & HAS_BRIGHT else None,
                            "directions": [(d, DIRECTIONS[d]) for d in dirs] or None,
                            "random": bool(f & HAS_RANDOM), "per_key": bool(per_key),
                            "saveable": bool(f & MANUAL_SAVE)})
        return {"effects": effects, "layout": self.layout()}

    def layout(self):
        """Keys to draw for painting: [{label, led, x, y, w}] in key units."""
        cells, used = [], set()
        y0 = 0
        for z in self.dev["zones"]:
            if not z["matrix"]:
                continue
            for y, row in enumerate(z["matrix"]):
                for x, v in enumerate(row):
                    if v == 0xFFFFFFFF or v >= z["leds"]:
                        continue
                    led = z["start"] + v
                    if led in used:  # wide keys show up twice in some maps
                        continue
                    used.add(led)
                    name = self.dev["led_names"][led] if led < len(self.dev["led_names"]) else f"LED {led}"
                    cells.append({"label": key_label(name), "led": led, "x": x, "y": y0 + y, "w": 1})
            y0 += len(z["matrix"]) + 1
        rest = [i for i in range(len(self.dev["led_names"])) if i not in used]
        for n, led in enumerate(rest):  # side strips, logos…: a row of their own
            cells.append({"label": key_label(self.dev["led_names"][led]), "led": led, "x": n % 22,
                          "y": y0 + n // 22, "w": 1})
        return cells

    def read(self):
        if not su.FAKE:
            with Client() as c:
                self.dev = c.device(self.dev["index"])
        m = self.dev["modes"][self.dev["active_mode"]] if self.dev["modes"] else None
        st = {"effect": m["index"] if m else 0, "keys": {i: tuple(c) for i, c in enumerate(self.dev["colors"])}}
        if m:
            st.update(colors=[tuple(c) for c in m["colors"]], speed=m["speed"], brightness=m["brightness"],
                      direction=m["direction"], random=m["color_mode"] == CM_RANDOM)
        return st

    def apply(self, st, save=False):
        if su.FAKE:
            return
        modes = self.dev["modes"]
        if not modes:
            return
        m = dict(modes[int(st.get("effect", 0))])
        info = next(e for e in self.info()["effects"] if e["id"] == m["index"])
        if info["speed"] and "speed" in st:
            m["speed"] = max(min(*info["speed"]), min(max(*info["speed"]), int(st["speed"])))
        if info["brightness"] and "brightness" in st:
            m["brightness"] = max(info["brightness"][0], min(info["brightness"][1], int(st["brightness"])))
        if info["directions"] and st.get("direction") is not None:
            m["direction"] = int(st["direction"])
        if info["colors"]:
            if st.get("random") and info["random"]:
                m["color_mode"] = CM_RANDOM
            else:
                want = [tuple(c) for c in (st.get("colors") or [(255, 255, 255)])]
                n = max(m["colors_min"] or 1, min(len(m["colors"]) or info["colors"], m["colors_max"] or 1))
                m["colors"] = (want * n)[:n]
                m["color_mode"] = CM_MODE
        with Client() as c:
            c.set_mode(self.dev, m, save=save and info["saveable"])
            if info["per_key"] and st.get("keys"):
                n = len(self.dev["led_names"])
                cols = [tuple(st["keys"].get(i, st["keys"].get(str(i), (0, 0, 0)))) for i in range(n)]
                c.set_leds(self.dev, cols)
        self.dev["active_mode"] = m["index"]
        self.dev["modes"] = [m if x["index"] == m["index"] else x for x in modes]


def lights():
    """(keyboard lights, [names of other OpenRGB devices]) — empty if OpenRGB isn't running."""
    if su.FAKE:
        return [OpenRGBLight(fake_device())], ["UtechSmart Venus (mouse)"]
    if not running():
        return [], []
    with Client() as c:
        devs = c.devices()
    kb = [OpenRGBLight(d) for d in devs if d["type"] in KEYBOARD_TYPES]
    other = [f"{d['name']} ({TYPE_NAMES.get(d['type'], 'device')})" for d in devs if d["type"] not in KEYBOARD_TYPES]
    return kb, other


def fake_device():
    """A pretend full-size RGB keyboard for screenshots and tests."""
    rows = [["Escape", None, "F1", "F2", "F3", "F4", None, "F5", "F6", "F7", "F8", None, "F9", "F10", "F11", "F12",
             "Print Screen", "Scroll Lock", "Pause/Break"],
            ["`", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", "Backspace", None, "Insert", "Home",
             "Page Up", "Num Lock", "Number Pad /", "Number Pad *", "Number Pad -"],
            ["Tab", "Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "[", "]", "\\", None, "Delete", "End",
             "Page Down", "Number Pad 7", "Number Pad 8", "Number Pad 9", "Number Pad +"],
            ["Caps Lock", "A", "S", "D", "F", "G", "H", "J", "K", "L", ";", "'", "Enter", None, None, None, None,
             None, "Number Pad 4", "Number Pad 5", "Number Pad 6"],
            ["Left Shift", "Z", "X", "C", "V", "B", "N", "M", ",", ".", "/", "Right Shift", None, None, None, None,
             "Up Arrow", None, "Number Pad 1", "Number Pad 2", "Number Pad 3", "Number Pad Enter"],
            ["Left Control", "Left Windows", "Left Alt", None, None, "Space", None, None, "Right Alt", "Right Fn",
             "Menu", "Right Control", None, None, None, "Left Arrow", "Down Arrow", "Right Arrow", "Number Pad 0",
             None, "Number Pad ."]]
    names, matrix = [], []
    for row in rows:
        mrow = []
        for k in row + [None] * (22 - len(row)):
            if k is None:
                mrow.append(0xFFFFFFFF)
            else:
                mrow.append(len(names))
                names.append("Key: " + k)
        matrix.append(mrow)
    import colorsys
    colors = []
    for i, _n in enumerate(names):
        x = next(xx for yy in matrix for xx, v in enumerate(yy) if v == i)
        r, g, b = colorsys.hsv_to_rgb(x / 22, 1, 1)
        colors.append((int(r * 255), int(g * 255), int(b * 255)))
    base = {"speed_min": 0, "speed_max": 4, "bright_min": 0, "bright_max": 4, "colors_min": 0, "colors_max": 0,
            "speed": 2, "brightness": 4, "direction": 0, "color_mode": CM_NONE, "colors": [], "value": 0}

    def mode(i, name, flags, **kw):
        d = dict(base, index=i, name=name, flags=flags)
        d.update(kw)
        return d
    modes = [mode(0, "Direct", HAS_PER_LED, color_mode=CM_PER_LED),
             mode(1, "Static", HAS_MODE_COLOR | HAS_BRIGHT | MANUAL_SAVE, colors_min=1, colors_max=1,
                  color_mode=CM_MODE, colors=[(140, 80, 255)]),
             mode(2, "Breathing", HAS_MODE_COLOR | HAS_RANDOM | HAS_SPEED | HAS_BRIGHT, colors_min=1, colors_max=2,
                  color_mode=CM_MODE, colors=[(255, 0, 60), (0, 200, 255)]),
             mode(3, "Rainbow Wave", HAS_SPEED | HAS_BRIGHT | DIR_LR | DIR_UD),
             mode(4, "Reactive", HAS_MODE_COLOR | HAS_SPEED, colors_min=1, colors_max=1, color_mode=CM_MODE,
                  colors=[(255, 255, 255)]),
             mode(5, "Off", 0)]
    return {"index": 0, "type": 5, "name": "RGB Mechanical Keyboard (example)", "vendor": "Example", "description": "",
            "version": "", "serial": "FAKE123", "location": "HID: /dev/hidraw3", "active_mode": 0, "modes": modes,
            "zones": [{"name": "Keyboard", "type": 2, "leds_min": len(names), "leds_max": len(names),
                       "leds": len(names), "matrix": matrix, "start": 0}],
            "led_names": names, "colors": colors}
