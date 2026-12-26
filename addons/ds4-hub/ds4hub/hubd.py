#!/usr/bin/python3
"""DS4 Hub engine. Sits in the background, reads the controller, and runs your rules.

It reads the pad through /dev/hidraw (the raw data the controller sends). The mouse and
keyboard part lives in desk.py, closing and reopening AntiMicroX in amx.py.
"""
import collections, fcntl, json, os, queue, random, re, select, signal, socket, struct, subprocess
import sys, tempfile, threading, time, wave, zlib
import amx
import desk
import hubcore as core

HAT = [("up",), ("up", "right"), ("right",), ("right", "down"), ("down",), ("down", "left"), ("left",), ("left", "up")]
BITS0 = {0x10: "square", 0x20: "cross", 0x40: "circle", 0x80: "triangle"}
BITS1 = {0x01: "l1", 0x02: "r1", 0x04: "l2", 0x08: "r2", 0x10: "share", 0x20: "options", 0x40: "l3", 0x80: "r3"}
BITS2 = {0x01: "ps", 0x02: "touchpad"}
DEFAULT_LIGHT = (0, 0, 64)   # what Linux sets on its own
UNTIL_ORDER = ["button", "battery", "full", "wall", "plugged", "idle"]   # who wins if several want the light
TALK = 0xC0                  # in every Bluetooth message: keep sending buttons (0x80), checksum (0x40), + the ms between reports
USUAL, CALM = 4, 12          # those ms: normally, and with headphones on the same Bluetooth radio (a third of the traffic)
BYE = 15                     # seconds a goodbye sound gets before the pad goes off anyway
GRACE = 2.0                  # seconds gone before it counts as a disconnect
DROP_G = 0.35                # below this many g = falling
DROP_SECS = 0.16


def log(msg):
    print(msg, flush=True)


def decode_buttons(b0, b1, b2):
    held = set()
    if b0 & 15 < 8:
        held.update(HAT[b0 & 15])
    for bits, byte in ((BITS0, b0), (BITS1, b1), (BITS2, b2)):
        held.update(name for bit, name in bits.items() if byte & bit)
    return frozenset(held)


def parse(r):
    """One raw report -> dict, or None if it's not something we understand."""
    if not r:
        return None
    if 0x11 <= r[0] <= 0x19 and len(r) >= 78:            # Bluetooth, full report
        n = len(r)
        if zlib.crc32(b"\xa1" + r[:n - 4]) != int.from_bytes(r[n - 4:n], "little"):
            return None                                  # damaged in transit, ignore it
        c, t = r[3:35], r[35:45]
    elif r[0] == 0x01 and len(r) >= 64:                  # USB
        c, t = r[1:33], r[33:43]
    elif r[0] == 0x01 and len(r) >= 10:                  # Bluetooth, short report: buttons only
        return {"held": decode_buttons(r[5], r[6], r[7]), "sticks": tuple(r[1:5])}
    else:
        return None
    ax, ay, az = struct.unpack_from("<hhh", c, 18)
    return {"held": decode_buttons(c[4], c[5], c[6]), "sticks": tuple(c[0:4]),
            "g2": (ax * ax + ay * ay + az * az) / (8192.0 * 8192.0), "power": c[29] & 0x1F,
            "finger": bool(t[0]) and min(t[2], t[6]) < 0x80}     # top bit off = a finger is on the touchpad


def find_pads():
    """[(is_bluetooth, '/dev/hidrawN', mac)], Bluetooth first."""
    out, base = [], "/sys/class/hidraw"
    try:
        names = os.listdir(base)
    except OSError:
        return out
    for n in names:
        try:
            with open(f"{base}/{n}/device/uevent") as f:
                info = dict(x.strip().split("=", 1) for x in f if "=" in x)
        except OSError:
            continue
        m = re.match(r"(000[35]):0000054C:0000(05C4|09CC)$", info.get("HID_ID", "").upper())
        if m:
            out.append((m[1] == "0005", "/dev/" + n, info.get("HID_UNIQ", "")))
    return sorted(out, reverse=True)


def bt_paths(mac):
    """Where BlueZ keeps this controller: once for every Bluetooth adapter that knows it."""
    try:
        p = subprocess.run(["busctl", "--list", "tree", "org.bluez"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return []
    end = "/dev_" + mac.upper().replace(":", "_")
    return [x.strip() for x in p.stdout.splitlines() if x.strip().endswith(end)]


def bt_connected(path):
    try:
        p = subprocess.run(["busctl", "get-property", "org.bluez", path, "org.bluez.Device1", "Connected"],
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return p.stdout.strip() == "b true"


def radios_of(mac):
    """{"hci0"}: the Bluetooth adapter this device is connected to."""
    return {p.split("/")[3] for p in bt_paths(mac) if bt_connected(p)}


def off_commands(mac):
    """bluetoothctl only looks on the first Bluetooth adapter. With two, the pad can be on the other one."""
    return [["busctl", "call", "org.bluez", p, "org.bluez.Device1", "Disconnect"] for p in bt_paths(mac) if bt_connected(p)] \
        or [["bluetoothctl", "disconnect", mac]]


def who_else(path):
    """Other programs of yours that have the pad open. They can change the light behind our back (Steam does)."""
    out = set()
    for p in os.listdir("/proc"):
        if not p.isdigit() or int(p) == os.getpid():
            continue
        try:
            if any(os.readlink(f"/proc/{p}/fd/{n}") == path for n in os.listdir(f"/proc/{p}/fd")):
                with open(f"/proc/{p}/comm") as f:
                    out.add(f.read().strip())
        except OSError:
            pass                             # not yours, or just closed
    return sorted(out - {"ds4speak"})


def open_pad(path):
    return os.open(path, os.O_RDWR | os.O_NONBLOCK)


def out_report(bt, flags, rgb=(0, 0, 0), weak=0, strong=0, ms=USUAL):
    """Lights + rumble. flags: 1 = rumble, 2 = lightbar. ms: how often it reports back, Bluetooth only."""
    if bt:
        r = bytearray(78)
        r[0:5] = bytes((0x11, TALK | ms, 0xA0, flags, 0x04))
        r[6], r[7] = weak, strong
        r[8:11] = bytes(rgb)
        r[74:78] = zlib.crc32(b"\xa2" + bytes(r[:74])).to_bytes(4, "little")
    else:
        r = bytearray(32)
        r[0:3] = bytes((0x05, flags, 0x04))
        r[4], r[5] = weak, strong
        r[6:9] = bytes(rgb)
    return bytes(r)


def wake_usb_speaker(fd, volume):
    """Wired pads send sound to the headphone jack unless told otherwise. Point it at the speaker and set the volume."""
    route = bytes((0xE0, 0x00, 0x03))
    fcntl.ioctl(fd, 0xC0004806 | len(route) << 16, route)     # "set feature report"
    r = bytearray(32)
    r[0:3] = bytes((0x05, 0xF0, 0x04))                        # volumes only, not lights or rumble
    r[19] = r[20] = 0x43
    r[22], r[23] = round(0x4D * volume / 100), 0x85
    os.write(fd, r)


def wav_secs(path):
    """How long a sound is. None if we can't tell."""
    try:
        with wave.open(path) as w:
            return w.getnframes() / w.getframerate()
    except (OSError, EOFError, wave.Error, ZeroDivisionError):
        return None


def desktop_env():
    """Keys, popups and apps need to know which screen is yours. Ask systemd if we weren't told."""
    env = dict(os.environ)
    if "DISPLAY" not in env:
        try:
            got = subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True, text=True, timeout=3)
            for line in got.stdout.splitlines():
                k, _, v = line.partition("=")
                if k in ("DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "XDG_CURRENT_DESKTOP"):
                    env[k] = v
        except (OSError, subprocess.SubprocessError):
            pass
        env.setdefault("DISPLAY", ":0")
        auth = os.path.expanduser("~/.Xauthority")
        if os.path.exists(auth):
            env.setdefault("XAUTHORITY", auth)
    return env


class Audio(threading.Thread):
    """One speaker, one line: sounds wait their turn. Button presses cut in."""
    def __init__(self, eng):
        super().__init__(daemon=True)
        self.eng, self.cv, self.jobs = eng, threading.Condition(), collections.deque()
        self.proc, self.busy, self.gen = None, False, 0

    def add(self, action, urgent=False):
        with self.cv:
            if urgent:
                self._stop()
            self.jobs.append(action)
            self.cv.notify_all()

    def _stop(self):
        self.gen += 1
        self.jobs.clear()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def stop(self):
        with self.cv:
            self._stop()
            self.cv.notify_all()

    def wait_quiet(self, limit=60):
        with self.cv:
            self.cv.wait_for(lambda: not self.busy and not self.jobs, limit)

    def run(self):
        while True:
            with self.cv:
                self.busy = False
                self.cv.notify_all()
                self.cv.wait_for(lambda: self.jobs)
                job, gen, self.busy = self.jobs.popleft(), self.gen, True
            try:
                self.play(job, gen)
            except Exception as e:
                self.eng.note(f"Sound problem: {e}")

    def play(self, a, gen):
        eng, cfg = self.eng, self.eng.cfg
        with tempfile.TemporaryDirectory(prefix="ds4hub") as d:
            wav = os.path.join(d, "say.wav")
            sbc = None
            if a["type"] == "say":
                if a.get("random"):
                    lines = core.read_lines()
                    if not lines:
                        return eng.note("The ghost has no lines")
                    text = random.choice(lines)
                else:
                    text = eng.fill(a.get("text", ""))
                if not text.strip():
                    return
                core.speak_to_wav(text, cfg["voice"], wav)
            else:
                sid = a.get("sound")
                if sid == "random":
                    sid = random.choice(list(cfg["sounds"]) or [None])
                if sid not in cfg["sounds"]:
                    return eng.note("That sound was deleted")
                wav, sbc = core.sound_path(sid, "wav"), core.sound_path(sid)

            pad = eng.pad
            on_pad = bool(a.get("where") != "pc" and pad and pad["bt"])
            phones = core.bt_headphones() if a.get("where") != "pc" and cfg["use_phones"] else None
            if pad and not pad["bt"] and not phones and a.get("where") != "pc" and self.play_wired(wav, gen):
                return
            if phones:
                cmd = ["paplay", f"--device={phones[0]}", f"--volume={round(655.36 * cfg['phones_volume'])}", wav]
            elif not on_pad:
                cmd = ["paplay", wav]
                if a.get("where") != "pc":
                    eng.note("Couldn't reach the pad's speaker, used the PC instead")
            else:
                if not sbc:
                    sbc = os.path.join(d, "say.sbc")
                    core.wav_to_sbc(wav, sbc)
                full = os.path.join(d, "full.sbc")
                with open(full, "wb") as out, open(sbc, "rb") as f:
                    out.write(core.silence(cfg["wake_ms"] / 1000))
                    out.write(f.read())
                cmd = [os.path.join(core.HERE, "ds4speak"), pad["path"], full, str(round(cfg["volume"] / 100 * 0x4F)), str(eng.every)]
            with self.cv:
                if gen != self.gen:      # got cancelled while we were converting
                    return
                self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                             stderr=subprocess.PIPE, env=desktop_env())
            try:
                err = self.proc.communicate(timeout=(wav_secs(wav) or 600) + 10)[1].decode(errors="replace").strip()
            except subprocess.TimeoutExpired:            # headphones that went away can leave the player hanging forever
                self.proc.kill()
                self.proc.communicate()
                return eng.note("A sound got stuck, stopped it")
            finally:
                if on_pad and not phones:
                    eng.write(0)         # the last thing it heard was sound, which doesn't ask for buttons. Ask again
            if self.proc.returncode > 0:
                eng.note("Sound problem: " + (err.splitlines()[-1] if err else "player failed"))


    def play_wired(self, wav, gen):
        """Try the wired pad's own speaker. False = no luck, use the PC."""
        for _ in range(6):                       # just plugged in? its sound card needs a moment
            pad, card = self.eng.pad, core.usb_speaker()
            if not pad or pad["bt"]:
                return False
            if card:
                try:
                    wake_usb_speaker(pad["fd"], self.eng.cfg["volume"])
                except OSError:
                    return False
                with self.cv:
                    if gen != self.gen:
                        return True              # cancelled
                    self.proc = subprocess.Popen(["aplay", "-q", "-D", f"plughw:{card},0", wav], stdin=subprocess.DEVNULL,
                                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.proc.wait()
                if self.proc.returncode <= 0:    # played, or got cut off on purpose
                    return True
            time.sleep(0.4)
        return False


class Light(threading.Thread):
    """The only thing that touches the lightbar. Every moment it asks: who wants the light right now?
       1. a timed color (newest first)   2. an "until it's over" color   3. a color told to stay
       4. your everyday light"""
    def __init__(self, eng):
        super().__init__(daemon=True)
        self.eng, self.lock, self.timed, self.stay = eng, threading.Lock(), [], None
        self.now, self.sent, self.sent_at, self.began = DEFAULT_LIGHT, None, 0, {}
        self.wake = threading.Event()

    def add(self, a, rule=None):
        color, effect, last, secs = core.light_parts(a)
        if last == "until":
            if rule:
                return                       # pick() below watches those by itself
            secs = 3                         # "Try it now": just show it for a bit
        with self.lock:
            if last == "stay":
                self.stay, self.timed = (color, effect, time.monotonic()), []
            else:
                t = time.monotonic()
                self.timed = self.timed[-7:] + [(color, effect, t, t + secs)]
        self.wake.set()

    def reset(self):
        with self.lock:
            self.timed, self.stay, self.sent, self.began = [], None, None, {}

    def holds(self, r):
        """Is the thing this rule waits for still going on?"""
        e, t = self.eng, r["trigger"]
        kind = t.get("type")
        if kind == "button":
            want = set(t.get("buttons", []))
            return bool(want) and want <= e.held and not e.recording and (t.get("mode") != "hold" or r["id"] in e.holding)
        if kind == "plugged":
            return bool(e.charging)
        if kind == "wall":
            return e.wall
        if kind == "full":
            return e.full
        if kind == "battery":
            return e.battery is not None and not e.charging and e.battery < t.get("limit", 50)
        return kind == "idle" and r["id"] in e.idle_done

    def pick(self, t):
        """-> (r, g, b), or None for "leave the light alone"."""
        e, cfg = self.eng, self.eng.cfg
        with self.lock:
            self.timed = [x for x in self.timed if x[3] > t]
            if self.timed:
                color, effect, start, _ = self.timed[-1]
                return core.effect_rgb(effect, core.rgb(color), t - start)
            stay = self.stay
        live = []
        for r in [] if cfg["paused"] else cfg["rules"]:
            if r.get("enabled", True) and r["trigger"].get("type") in UNTIL_ORDER:
                for a in r.get("actions", []):
                    if a.get("type") == "light" and core.light_parts(a)[2] == "until" and self.holds(r):
                        # between two battery rules the lower limit is the urgent one
                        live.append((UNTIL_ORDER.index(r["trigger"]["type"]), r["trigger"].get("limit", 0), r["id"], a))
                        break
        self.began = {x[2]: self.began.get(x[2], t) for x in live}
        if live:
            _, _, rid, a = min(live, key=lambda x: x[:3])
            color, effect, _, _ = core.light_parts(a)
            return core.effect_rgb(effect, core.rgb(color), t - self.began[rid])
        if stay:
            return core.effect_rgb(stay[1], core.rgb(stay[0]), t - stay[2])
        every = cfg["light"]
        mode = every["mode"]
        if mode == "default" and every["bright"] < 100:
            return DEFAULT_LIGHT
        if mode == "battery":
            if e.battery is None:
                return None
            return core.battery_rgb(e.battery)
        if mode in ("solid", "pulse", "rainbow"):
            return core.effect_rgb(mode, core.rgb(every["color"]), t, every["speed"])
        return None

    def level(self, t):
        """How bright the light may be right now, 0 to 1."""
        bright, s, e = self.eng.cfg["light"]["bright"], self.eng.cfg["saver"], self.eng
        if self.timed or not s["on"] or e.charging:
            return bright / 100                  # short flashes always show, and charging is free power
        if s["sleep"] and t - e.touched >= s["sleep"]:
            return 0
        if e.battery is not None and e.battery < s["below"]:
            bright = min(bright, s["dim"])
        return bright / 100

    def run(self):
        while True:
            self.wake.wait(0.06)
            self.wake.clear()
            if not self.eng.pad:
                continue
            t = time.monotonic()
            want = self.pick(t)
            k = self.level(t)
            if want or k < 1:
                want = want or DEFAULT_LIGHT
                want = tuple(round(v * k) for v in want)
            elif self.sent in (None, DEFAULT_LIGHT):
                self.now = DEFAULT_LIGHT
                continue                     # never touched it, or already put it back
            else:
                want = DEFAULT_LIGHT
            self.now = want
            # sounds and light share the same Bluetooth link, so go easy while a sound is playing, here or on your headphones
            gap = 0.2 if self.eng.audio.busy or self.eng.every != USUAL else 0.05
            if (want != self.sent and t - self.sent_at >= gap) or t - self.sent_at > (0.3 if self.eng.rivals else 2):
                self.eng.write(2, rgb=want)
                self.sent, self.sent_at = want, t


class Engine:
    def __init__(self):
        self.cfg, self.cfg_time = core.load_config(), None
        self.pad = None              # {"bt", "path", "mac", "fd"}
        self.wired = False           # last seen on a cable
        self.present = False         # connected, as far as your rules are concerned
        self.gone_at = 0
        self.battery, self.charging, self.full = None, None, False
        self.wall = False            # charging, but not from this PC
        self.power_raw, self.power_since = None, 0
        self.held, self.sticks = frozenset(), None
        self.pending, self.hold_jobs = None, []
        self.touched = self.connected_at = time.monotonic()
        self.timers, self.idle_done, self.fall_at, self.drop_at = {}, set(), None, -99.0
        self.recording, self.saver_off = None, False
        self.every, self.look = USUAL, threading.Event()    # ms between the pad's reports; set = check the headphones now
        self.rivals = []             # other programs that have the pad open
        self.holding = set()         # "hold" keybinds that have gone off and are still held
        self.notes = collections.deque(maxlen=30)
        self.todo = queue.Queue()    # work for the main loop from the app
        self.access_warned = None
        self.phones, self.phones_checked = None, -99.0
        try:
            with open(core.STATE) as f:
                self.begged = set(json.load(f)["begged"])
        except (OSError, ValueError, KeyError):
            self.begged = set()
        self.audio, self.lights = Audio(self), Light(self)
        self.desk = desk.Desk(self, desktop_env)

    # ----- small helpers -----
    def note(self, msg):
        log(msg)
        self.notes.append([time.strftime("%H:%M:%S"), msg])

    def fill(self, text):
        return text.replace("{battery}", "unknown" if self.battery is None else str(self.battery))

    def rules(self, kind):
        if self.cfg["paused"]:
            return []
        return [r for r in self.cfg["rules"] if r.get("enabled", True) and r["trigger"].get("type") == kind]

    def save_begged(self, new):
        if new != self.begged:
            self.begged = new
            core.save_json(core.STATE, {"begged": sorted(new)})

    def reload(self):
        try:
            t = os.stat(core.CONFIG).st_mtime_ns
        except OSError:
            return
        if t == self.cfg_time:
            return
        try:
            old, self.cfg = self.cfg, core.load_config()
        except (ValueError, TypeError, AttributeError) as e:
            self.cfg_time = t
            return self.note(f"Settings file is broken, keeping the old ones: {e}")
        if old["light"] != self.cfg["light"]:
            self.lights.stay = None          # you just picked a new everyday light, so show it
        if old["desk"]["on"] != self.cfg["desk"]["on"]:
            self.desk.override = None        # the switch in the app wins
        self.desk.wake.set()
        self.cfg_time = t
        if old["rules"] != self.cfg["rules"]:
            self.timers.clear()

    # ----- doing things -----
    def fire(self, rule, why=None):
        self.note(f"{why or core.trigger_text(rule['trigger'])} → {core.rule_text(rule, self.cfg)}")
        self.do(rule.get("actions", []), rule["trigger"].get("type") == "button", rule)

    def do(self, actions, urgent=False, rule=None):
        off = False
        for a in actions:
            kind = a.get("type")
            if kind in ("sound", "say"):
                self.audio.add(a, urgent)
                urgent = False        # only the first one cuts in; the rest of this rule queues behind it
            elif kind == "light":
                self.lights.add(a, rule)
            elif kind == "rumble":
                threading.Thread(target=self.rumble, args=(a,), daemon=True).start()
            elif kind == "desk":
                self.note(self.desk.switch(a.get("mode", "toggle")))
            elif kind == "off":
                off = True
            else:
                threading.Thread(target=self.desktop, args=(a,), daemon=True).start()
        if off:
            says = any(a.get("type") in ("sound", "say") for a in actions)
            threading.Thread(target=self.turn_off, args=(says,), daemon=True).start()

    def write(self, flags, **kw):
        pad = self.pad
        if pad:
            try:
                os.write(pad["fd"], out_report(pad["bt"], flags, ms=self.every, **kw))
            except OSError:
                pass

    def rumble(self, a):
        v = max(0, min(255, round(float(a.get("strength", 70)) * 2.55)))
        self.write(1, weak=v, strong=v)
        time.sleep(min(10.0, float(a.get("seconds", 0.5))))
        self.write(1)

    def turn_off(self, goodbye=False):
        """goodbye: this same event plays something, so let that finish first. Any other sound gets cut off:
        waiting for one that's stuck meant the pad stayed on until you'd held PS for 10 seconds."""
        time.sleep(0.2)
        if goodbye:
            self.audio.wait_quiet(BYE)
        self.audio.stop()
        pad = self.pad
        if not pad or not pad["bt"] or not pad["mac"]:
            return self.note("Can only turn the pad off over Bluetooth")
        for cmd in off_commands(pad["mac"]):
            self.call(cmd)
        time.sleep(3)
        if self.pad is pad:
            self.note("The controller is still on, trying once more")
            for cmd in off_commands(pad["mac"]):
                self.call(cmd)

    def call(self, cmd):
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=10, env=desktop_env())
            if p.returncode:
                self.note(f"{cmd[0]}: {(p.stderr or p.stdout).strip()[:120] or 'failed'}")
        except FileNotFoundError:
            self.note(f"{cmd[0]} isn't installed")
        except subprocess.TimeoutExpired:
            self.note(f"{cmd[0]} took too long")

    def desktop(self, a):
        kind = a["type"]
        if kind == "key" and a.get("key"):
            self.call(["xdotool", "key", "--clearmodifiers", a["key"]])
        elif kind == "notify":
            self.call(["notify-send", "-i", "input-gaming", "DS4 Hub", self.fill(a.get("text", ""))])
        elif kind == "app" and a.get("app"):
            self.spawn(["gtk-launch", a["app"]])
        elif kind == "command" and a.get("command", "").strip():
            self.spawn(["bash", "-c", a["command"]])
        elif kind == "amx":
            said = amx.act(a.get("mode", "toggle"), desktop_env())
            self.desk.amx_at = -99.0         # look again now, don't wait for the next check
            self.desk.wake.set()
            if said:
                self.note(said)

    def spawn(self, cmd):
        try:
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 env=desktop_env(), cwd=os.path.expanduser("~"), start_new_session=True)
            if p.wait() not in (0, -15):
                self.note(f"“{cmd[-1][:40]}” ended with error {p.returncode}")
        except OSError as e:
            self.note(f"Couldn't start {cmd[0]}: {e}")

    # ----- connecting -----
    def scan(self, now):
        pads = find_pads()
        if self.pad and self.pad["path"] not in [p[1] for p in pads]:
            self.drop_pad(now)
        if not self.pad:
            for bt, path, mac in pads:
                try:
                    fd = open_pad(path)
                except OSError as e:
                    if self.access_warned != path:
                        self.access_warned = path
                        self.note(f"Can't open the controller ({e.strerror}). Turn it off and on again.")
                    continue
                self.access_warned = None
                self.pad, self.wired = {"bt": bt, "path": path, "mac": mac, "fd": fd}, not bt
                self.held, self.sticks, self.fall_at = frozenset(), None, None
                self.power_raw = None
                self.look.set()                          # Linux just told it to report at the usual pace
                self.touched, self.saver_off = now, False
                if not self.present:
                    self.present, self.connected_at = True, now
                    self.battery = self.charging = None
                    self.full = self.wall = False
                    self.timers.clear()
                    self.idle_done.clear()
                    self.lights.reset()
                    self.desk.override = None
                    self.note("Controller connected over " + ("Bluetooth" if bt else "USB"))
                    threading.Timer(0.8, self.hello).start()
                break
        if not self.pad and self.present and now - self.gone_at > GRACE:
            self.present = False
            if self.wired:                       # it went away because you pulled the cable
                for r in self.rules("unplugged"):
                    self.fire(r)
            self.battery = self.charging = None
            self.full = self.wall = False
            self.note("Controller disconnected")
            for r in self.rules("disconnect"):
                self.fire(r)

    def hello(self):
        if not self.pad:
            return
        for r in self.rules("connect"):
            self.fire(r)

    def drop_pad(self, now):
        try:
            os.close(self.pad["fd"])
        except OSError:
            pass
        self.pad, self.gone_at, self.held = None, now, frozenset()
        self.pending, self.hold_jobs, self.holding = None, [], set()
        self.lights.sent = None
        self.desk.sticks(None)
        self.desk.feed(frozenset())

    def read(self, now):
        try:
            for _ in range(64):
                p = parse(os.read(self.pad["fd"], 600))
                if p:
                    self.on_report(p, now)
        except BlockingIOError:
            pass
        except OSError:
            self.drop_pad(now)

    def on_report(self, p, now):
        if p["held"] != self.held:
            self.desk.feed(p["held"])
            self.on_buttons(p["held"], now)
        s = p["sticks"]
        self.desk.sticks(s)
        if self.sticks is None or any(abs(x - y) > 14 for x, y in zip(s, self.sticks, strict=True)):
            self.sticks = s
            self.touch(now)
        if p.get("finger"):
            self.touch(now)
        if "power" in p:
            if p["power"] != self.power_raw:
                self.power_raw, self.power_since = p["power"], now
            if p["g2"] < DROP_G * DROP_G:
                if self.fall_at is None:
                    self.fall_at = now
                elif now - self.fall_at >= DROP_SECS and now - self.drop_at > 4:
                    self.drop_at = now
                    for r in self.rules("drop"):
                        self.fire(r)
            else:
                self.fall_at = None

    def touch(self, now):
        if now - self.touched > 1:
            self.lights.wake.set()           # the light may be asleep
        self.touched, self.saver_off = now, False
        self.idle_done.clear()

    # ----- buttons -----
    def on_buttons(self, held, now):
        before, self.held = self.held, held
        self.touch(now)
        if self.recording:
            rec = self.recording
            if now > rec["until"]:
                self.recording = None
            else:
                if len(held) >= len(rec["best"]):
                    rec["best"] = held
                if not held and rec["best"]:
                    rec["done"] = True
                return
        self.hold_jobs, self.holding = [], set()
        self.lights.wake.set()
        if held - before:                                    # something new went down
            self.pending = None
            mine = [r for r in self.rules("button") if set(r["trigger"].get("buttons", [])) == held]
            press = [r for r in mine if r["trigger"].get("mode") != "hold"]
            self.hold_jobs = [(now + float(r["trigger"].get("hold", 1)), r) for r in mine if r not in press]
            # "PS" and "PS + □" can both exist: then plain PS waits for release to see what you meant
            bigger = any(held < set(r["trigger"].get("buttons", [])) for r in self.rules("button"))
            if press and (bigger or self.hold_jobs):
                self.pending = press
            else:
                for r in press:
                    self.fire(r)
        elif self.pending:                                   # let go
            press, self.pending = self.pending, None
            for r in press:
                self.fire(r)

    # ----- things that depend on the clock -----
    def tick(self, now):
        for due, r in list(self.hold_jobs):
            if now >= due:
                self.hold_jobs.remove((due, r))
                self.pending = None
                self.holding.add(r["id"])
                self.fire(r)
        if not self.pad:
            return
        if self.power_raw is not None and now - self.power_since > 1.0:
            self.on_power(self.power_raw, now)
        for r in self.rules("timer"):
            gap = max(0.1, float(r["trigger"].get("minutes", 30))) * 60
            due = self.timers.setdefault(r["id"], now + gap)
            if now >= due:
                self.timers[r["id"]] = now + gap
                if not self.audio.busy:
                    self.fire(r)
        s = self.cfg["saver"]
        if s["on"] and s["off"] and self.pad["bt"] and not self.charging and now - self.touched >= s["off"] * 60 and not self.saver_off:
            self.saver_off = True
            self.note(f"Battery saver: untouched for {s['off']} min, turning the controller off")
            threading.Thread(target=self.turn_off, daemon=True).start()
        for r in self.rules("idle"):
            if r["id"] not in self.idle_done and now - self.touched >= float(r["trigger"].get("minutes", 15)) * 60:
                self.idle_done.add(r["id"])
                self.fire(r)

    def on_power(self, raw, now):
        level, cable = raw & 15, bool(raw & 16)
        if cable and level > 11:
            return                                           # charging fault codes, not a level
        full = cable and level >= 11
        was, was_full = self.charging, self.full
        self.battery = 100 if level >= 10 else level * 10 + 5
        self.charging, self.full = cable, full
        if cable != was:
            was_wall, self.wall = self.wall, cable and self.pad["bt"] and not core.on_usb()
        if was is None:
            if cable and not self.pad["bt"]:                 # plugging in is what turned it on
                for r in self.rules("plugged"):
                    self.fire(r)
        elif cable != was:
            for r in self.rules("plugged" if cable else "unplugged") + (self.rules("wall" if cable else "wall_off") if self.wall or was_wall else []):
                self.fire(r)
        if full and not was_full and was is not None:
            for r in self.rules("full"):
                self.fire(r)
        # low battery: each rule goes off once per drain, charging resets them
        low = [r for r in self.rules("battery") if self.battery < r["trigger"].get("limit", 50)]
        if cable:
            self.save_begged(set())
            return
        keep = {r["id"] for r in self.rules("battery") if self.battery < r["trigger"].get("limit", 50) + 15}
        fresh = [r for r in low if r["id"] not in self.begged]
        if fresh and now - self.connected_at < 6:
            return                                           # let the hello sound go first
        self.save_begged((self.begged & keep) | {r["id"] for r in low})
        if fresh:                                            # 50% and 20% both due? only the urgent one talks
            lowest = min(r["trigger"].get("limit", 50) for r in fresh)
            for r in fresh:
                if r["trigger"].get("limit", 50) == lowest:
                    self.fire(r)

    # ----- the app talks to us here -----
    def answer(self, q):
        cmd = q.get("cmd")
        if cmd == "status":
            pad, now = self.pad, time.monotonic()
            if q.get("phones") and now - self.phones_checked > 3:      # only while the window is open
                self.phones_checked = now
                threading.Thread(target=self.check_phones, daemon=True).start()
            return {"ok": True, "phones": self.phones, "connected": bool(pad), "bt": bool(pad and pad["bt"]), "battery": self.battery,
                    "charging": bool(self.charging), "wall": self.wall, "full": self.full, "held": sorted(self.held), "notes": list(self.notes)[-12:],
                    "light": "#%02x%02x%02x" % self.lights.now, "desk": self.desk.state(), "saver": self.saver_state(now), "rivals": self.rivals, "desk_on": bool(self.desk.wanted())}
        if cmd == "do":
            self.todo.put(lambda: (self.reload(), self.do(q["actions"], True)))
        elif cmd == "stop":
            self.audio.stop()
        elif cmd == "record":
            self.recording = {"best": frozenset(), "done": False, "until": time.monotonic() + 20}
        elif cmd == "recorded":
            rec = self.recording or {"best": frozenset(), "done": True}
            if rec["done"]:
                self.recording = None
            return {"ok": True, "done": rec["done"], "buttons": sorted(rec["best"])}
        elif cmd == "record_cancel":
            self.recording = None
        else:
            return {"ok": False}
        return {"ok": True}

    def saver_state(self, now):
        """One line for the app's Lights tab."""
        s = self.cfg["saver"]
        if not s["on"]:
            return "Off"
        if not self.pad:
            return "Waiting for the controller"
        if self.charging:
            return "Charging, so nothing to save"
        if s["sleep"] and now - self.touched >= s["sleep"]:
            return "Light is asleep, touch the pad to wake it"
        if self.battery is not None and self.battery < s["below"]:
            return "Battery is low, light is dimmed"
        return "Watching"

    def check_phones(self):
        got = core.bt_headphones()
        self.phones = got and got[1]

    def watch_rivals(self):
        while True:
            pad = self.pad
            now = who_else(pad["path"]) if pad else []
            if now and now != self.rivals:
                self.note(f"{', '.join(now)} also has the pad open and may change its light")
            self.rivals = now
            time.sleep(10)

    def shares_air(self):
        """Are your Bluetooth headphones on the same adapter as the pad?"""
        pad = self.pad
        phones = core.bt_headphones() if pad and pad["bt"] else None
        if not phones:
            return False
        mac = re.search(r"[0-9A-F]{2}(?:[_:][0-9A-F]{2}){5}", phones[0].upper())
        theirs, ours = radios_of(mac[0].replace("_", ":")) if mac else set(), radios_of(pad["mac"])
        return not theirs or not ours or bool(theirs & ours)      # can't tell? Then better safe than stuttering

    def pace(self):
        """The pad reports 250 times a second. One radio has to fit that in between your music, so ask for less then."""
        was, self.every = self.every, CALM if self.shares_air() else USUAL
        if self.every != was:
            self.note("Your headphones share the pad's Bluetooth, so it reports less often" if self.every == CALM else "The pad reports at full speed again")
        if self.every != was or self.every == CALM:              # again each time: a game's rumble puts it back to the usual pace
            self.write(0)

    def watch_air(self):
        while True:
            self.look.wait(10)
            self.look.clear()
            try:
                self.pace()
            except Exception as e:
                log(f"headphones check: {e}")

    def serve(self):
        try:
            os.unlink(core.SOCK)
        except OSError:
            pass
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old = os.umask(0o177)           # only you may talk to it
        srv.bind(core.SOCK)
        os.umask(old)
        srv.listen(8)
        while True:
            c, _ = srv.accept()
            try:
                c.settimeout(1)
                with c, c.makefile("rb") as f:
                    line = f.readline(1 << 20)
                    if line:
                        c.sendall(json.dumps(self.answer(json.loads(line))).encode() + b"\n")
            except (OSError, ValueError, KeyError, TypeError) as e:
                log(f"bad request: {e}")

    def loop(self):
        self.audio.start()
        self.lights.start()
        self.desk.start()
        threading.Thread(target=self.watch_rivals, daemon=True).start()
        threading.Thread(target=self.watch_air, daemon=True).start()
        threading.Thread(target=self.serve, daemon=True).start()
        self.note("Hub engine started")
        next_scan = 0
        while True:
            now = time.monotonic()
            if now >= next_scan:
                next_scan = now + 0.5
                self.reload()
                self.scan(now)
            if self.pad:
                try:
                    ready = select.select([self.pad["fd"]], [], [], 0.05)[0]
                except (OSError, ValueError):
                    ready = []
                if ready:
                    self.read(time.monotonic())
            else:
                time.sleep(0.05)
            while not self.todo.empty():
                self.todo.get()()
            self.tick(time.monotonic())


if __name__ == "__main__":
    if core.ask("status"):
        sys.exit("The hub engine is already running.")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    engine = Engine()
    try:
        engine.loop()
    finally:
        engine.desk.let_go()
