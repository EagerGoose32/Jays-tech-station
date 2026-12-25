"""Shared stuff for the DS4 Hub: settings file, sound conversion, talking to the engine."""
import colorsys, copy, glob, json, math, os, re, shutil, socket, subprocess, tempfile, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "1.2.1"
# your stuff lives outside the code, so updating or sharing the code can't touch it
SETTINGS = os.path.expanduser("~/.config/ds4-hub")
SOUNDS = os.path.expanduser("~/.local/share/ds4-hub/sounds")
CONFIG = os.path.join(SETTINGS, "config.json")
STATE = os.path.join(SETTINGS, "state.json")
LINES = os.path.join(SETTINGS, "lines.txt")                # what the ghost says
DEFAULTS = os.path.join(HERE, "default-config.json")
DEFAULT_LINES = os.path.join(HERE, "default-lines.txt")
# private to you. Never /tmp: anyone on the computer could leave us a fake note there
RUNTIME = os.environ.get("XDG_RUNTIME_DIR") or SETTINGS
SOCK = os.path.join(RUNTIME, "ds4hub.sock")

# button id -> what we call it on screen
BUTTONS = {
    "cross": "✕", "circle": "○", "square": "□", "triangle": "△",
    "up": "↑", "down": "↓", "left": "←", "right": "→",
    "l1": "L1", "r1": "R1", "l2": "L2", "r2": "R2", "l3": "L3", "r3": "R3",
    "share": "Share", "options": "Options", "ps": "PS", "touchpad": "Touchpad",
}
# when several are pressed, show them in this order ("PS + □", not "□ + PS")
ORDER = ["ps", "share", "options", "touchpad", "l1", "r1", "l2", "r2", "l3", "r3",
         "up", "down", "left", "right", "square", "triangle", "circle", "cross"]

EVENTS = {
    "connect": "Controller connects",
    "disconnect": "Controller disconnects",
    "plugged": "Cable plugged in",
    "unplugged": "Cable unplugged",
    "wall": "Put on a USB charger",
    "wall_off": "Taken off the USB charger",
    "full": "Fully charged",
    "battery": "Battery gets low",
    "timer": "Every so often",
    "idle": "Nobody touches it",
    "drop": "It gets dropped",
}
ACTIONS = {
    "sound": "Play a sound",
    "say": "Say something",
    "light": "Change the lightbar",
    "rumble": "Rumble",
    "key": "Press a keyboard key",
    "app": "Open an app",
    "command": "Run a command",
    "notify": "Show a popup",
    "desk": "Desktop controls",
    "amx": "AntiMicroX",
    "off": "Turn the controller off",
}
DESK_MODES = {"toggle": "Turn on or off", "on": "Turn on", "off": "Turn off"}
AMX_MODES = {"close": "Close it", "back": "Bring it back, if the hub closed it", "toggle": "Close it, or open it if it's closed"}
VOICES = {
    "en": "Normal", "en+whisper": "Whisper", "en+croak": "Croak", "en+f3": "Woman",
    "en+m7": "Deep man", "en-us": "American", "en+klatt2": "Old robot",
}
# the light you see when nothing special is going on
EVERYDAY = {
    "default": "Leave it alone", "solid": "One color", "pulse": "Breathing",
    "rainbow": "Rainbow", "battery": "Show the battery level",
}
EFFECTS = {"flash": "Flash", "pulse": "Breathe", "rainbow": "Rainbow", "solid": "Solid"}
# some things have an end, so a color can last exactly that long
UNTIL = {
    "button": "while it's held", "plugged": "until unplugged", "full": "until unplugged", "wall": "until unplugged",
    "battery": "until you charge it", "idle": "until it's touched",
}
# what a pad button can do on the desktop
DESK_DO = {
    "": "Nothing", "mouse:1": "Left click", "mouse:3": "Right click", "mouse:2": "Middle click",
    "mouse:8": "Back", "mouse:9": "Forward", "key:Return": "Enter", "key:Escape": "Escape",
    "key:Up": "Arrow up", "key:Down": "Arrow down", "key:Left": "Arrow left", "key:Right": "Arrow right",
    "key:f": "F (fullscreen video)", "key:F11": "F11 (fullscreen window)", "key:ctrl+t": "New tab", "key:ctrl+w": "Close tab",
    "key:space": "Space", "key:BackSpace": "Backspace", "key:alt+Tab": "Switch window",
    "key:XF86AudioPlay": "Play / pause", "key:XF86AudioNext": "Next track", "key:XF86AudioPrev": "Previous track",
    "key:XF86AudioRaiseVolume": "Volume up", "key:XF86AudioLowerVolume": "Volume down", "key:XF86AudioMute": "Mute",
    "osk": "On-screen keyboard",
}
DESK_ORDER = ["r2", "l2", "l3", "r3", "l1", "r1", "up", "down", "left", "right", "cross", "circle", "square", "triangle", "share", "options"]
# "hold" = while PS is held. Off until you ask for it, or the pad would move your mouse in games.
DESK = {
    "on": False, "mouse": 45, "scroll": 10, "kodi_aside": True,
    "map": {"r2": "mouse:1", "l2": "mouse:3", "l3": "mouse:2", "r3": "key:F11", "l1": "mouse:8", "r1": "mouse:9",
            "up": "key:Up", "down": "key:Down", "left": "key:Left", "right": "key:Right",
            "cross": "key:Return", "circle": "key:Escape", "square": "key:f", "triangle": "key:XF86AudioPlay",
            "share": "key:ctrl+t", "options": "osk"},
    "hold": {"up": "key:XF86AudioRaiseVolume", "down": "key:XF86AudioLowerVolume", "left": "key:XF86AudioPrev",
             "right": "key:XF86AudioNext", "cross": "key:XF86AudioMute", "triangle": "key:XF86AudioPlay"},
}
OSK = ("dbus-send --print-reply --type=method_call --dest=org.onboard.Onboard /org/onboard/Onboard/Keyboard "
       "org.onboard.Onboard.Keyboard.ToggleVisible >/dev/null 2>&1 || onboard")
EMPTY = {
    "desk": DESK,
    "paused": False, "rules": [], "sounds": {}, "volume": 100, "use_phones": False, "phones_volume": 40, "wake_ms": 600,
    "light": {"mode": "default", "color": "#ff0000", "speed": 4, "bright": 100},
    # sleep: light off after this many seconds untouched. below/dim: at this battery %, no brighter than this.
    # off: pad off after this many minutes untouched. 0 = never, for all of them but dim.
    "saver": {"on": False, "sleep": 60, "below": 30, "dim": 20, "off": 0},
    "voice": {"style": "en", "speed": 135, "pitch": -300, "reverb": 65},
}


# ---------- settings ----------
def new_id():
    return uuid.uuid4().hex[:8]


def load_config():
    os.makedirs(SETTINGS, mode=0o700, exist_ok=True)
    for mine, first in ((CONFIG, DEFAULTS), (LINES, DEFAULT_LINES)):
        if not os.path.exists(mine) and os.path.exists(first):
            shutil.copyfile(first, mine)
    cfg = copy.deepcopy(EMPTY)
    if os.path.exists(CONFIG):
        with open(CONFIG, encoding="utf-8") as f:
            got = json.load(f)
        voice = dict(cfg["voice"], **got.get("voice", {}))
        light = dict(cfg["light"], **got.get("light", {}))
        saver = dict(cfg["saver"], **got.get("saver", {}))
        desk = dict(cfg["desk"], **got.get("desk", {}))
        cfg.update(got)
        cfg["voice"], cfg["light"], cfg["desk"], cfg["saver"] = voice, light, desk, saver
    return cfg


def save_json(path, data):
    # write to a temp file, then swap it in, so a crash can't leave half a file
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def read_lines():
    try:
        with open(LINES, encoding="utf-8") as f:
            return [x.strip() for x in f if x.strip() and not x.strip().startswith("#")]
    except OSError:
        return []


# ---------- quick "play this when..." pickers (they edit the same rules the Events tab shows) ----------
def event_sound(cfg, event):
    """Which sound an event plays: a sound id, "random", or "" for none."""
    for r in cfg["rules"]:
        if r["trigger"].get("type") == event and r.get("enabled", True):
            for a in r.get("actions", []):
                if a.get("type") == "sound":
                    return a.get("sound") or ""
    return ""


def set_event_sound(cfg, event, sid):
    """Change only the sound. Lights, popups and anything else on that event stay as they are."""
    mine = [r for r in cfg["rules"] if r["trigger"].get("type") == event and r.get("enabled", True)]
    for r in mine:
        had = len(r.get("actions", []))
        r["actions"] = [a for a in r.get("actions", []) if a.get("type") != "sound"]
        if had and not r["actions"]:
            cfg["rules"].remove(r)               # it only played a sound
    if sid:
        cfg["rules"].append({"id": new_id(), "enabled": True, "trigger": {"type": event},
                             "actions": [{"type": "sound", "sound": sid, "where": "pad"}]})


# ---------- ready-made: one switch each (they're ordinary events, so the Events tab shows and edits them too) ----------
READY = {
    "ready-say": ("Say it out loud", "Through its own speaker, when it goes on a USB charger", {"type": "wall"},
                  {"type": "say", "random": False, "text": "Charging. {battery} percent.", "where": "pad"}),
    "ready-breathe": ("Breathe green", "Its light, for as long as it charges", {"type": "plugged"},
                      {"type": "light", "color": "#00ff40", "effect": "pulse", "last": "until", "seconds": 3}),
    "ready-popup": ("Tell me when it's full", "A popup on the PC", {"type": "full"},
                    {"type": "notify", "text": "The controller is full. You can unplug it."}),
    "ready-buzz": ("Buzz when it's full", "A short rumble", {"type": "full"}, {"type": "rumble", "strength": 60, "seconds": 0.6}),
}


def is_ready(cfg, rid):
    return any(r["id"] == rid and r.get("enabled", True) for r in cfg["rules"])


def set_ready(cfg, rid, on):
    """Off only switches it off, so what you changed about it is still there next time."""
    r = next((r for r in cfg["rules"] if r["id"] == rid), None)
    if r:
        r["enabled"] = on
    elif on:
        _name, _about, trigger, action = READY[rid]
        cfg["rules"].append({"id": rid, "enabled": True, "trigger": dict(trigger), "actions": [dict(action)]})


def on_usb():
    """Is a DualShock 4 on one of this PC's own USB ports? If one charges and this says no, it's on a charger. (Linux doesn't
    make a second controller of one that's on Bluetooth already, so looking for its hidraw isn't enough.)"""
    for path in glob.glob("/sys/bus/usb/devices/*/idVendor"):
        try:
            with open(path) as f, open(path[:-len("idVendor")] + "idProduct") as g:
                if f.read().strip() == "054c" and g.read().strip() in ("05c4", "09cc"):
                    return True
        except OSError:
            pass                                 # unplugged while we looked
    return False


# ---------- words for the screen ----------
def combo_text(buttons):
    return " + ".join(BUTTONS[b] for b in ORDER if b in buttons) or "No buttons yet"


def num(x):
    return f"{x:g}"


def trigger_text(t):
    kind = t.get("type")
    if kind == "button":
        s = combo_text(t.get("buttons", []))
        return f"Hold {s} for {num(t.get('hold', 1))}s" if t.get("mode") == "hold" else s
    if kind == "battery":
        return f"Battery drops below {t.get('limit', 50)}%"
    if kind == "timer":
        n = t.get("minutes", 30)
        return "Every minute" if n == 1 else f"Every {num(n)} minutes"
    if kind == "idle":
        return f"Untouched for {num(t.get('minutes', 15))} min"
    return EVENTS.get(kind, "?")


def light_parts(a):
    """A light action -> (color, effect, how long: secs / until / stay, seconds). Reads old saves too."""
    if "effect" not in a:
        flash = a.get("mode") == "flash"
        return a.get("color", "#ff0000"), "flash" if flash else "solid", "secs" if flash else "stay", float(a.get("seconds", 3))
    return a.get("color", "#ff0000"), a["effect"], a.get("last", "secs"), float(a.get("seconds", 3))


def rgb(hexcolor):
    m = re.fullmatch(r"#([0-9a-fA-F]{6})", hexcolor or "")
    return tuple(bytes.fromhex(m[1])) if m else (0, 0, 64)


def effect_rgb(effect, color, t, speed=4):
    """What the light looks like t seconds into an effect. speed: 1 (slow) to 10 (fast)."""
    if effect == "flash":
        return color if int(t / 0.22) % 2 == 0 else (0, 0, 0)
    if effect == "pulse":
        level = 0.06 + 0.94 * (0.5 + 0.5 * math.cos(t * math.tau / (9.0 / speed)))
        return tuple(round(v * level) for v in color)
    if effect == "rainbow":
        return tuple(round(v * 255) for v in colorsys.hsv_to_rgb(t / (36.0 / speed) % 1, 1, 1))
    return color


def battery_rgb(percent):
    """Green when full, through yellow, to red when empty."""
    return tuple(round(v * 255) for v in colorsys.hsv_to_rgb(max(0, min(100, percent)) / 300, 1, 1))


def action_text(a, cfg, trigger=None):
    kind = a.get("type")
    if kind == "sound":
        if a.get("sound") == "random":
            s = "play a random sound"
        else:
            s = "play " + cfg["sounds"].get(a.get("sound"), {}).get("name", "(missing sound)")
        return s + (" on the PC" if a.get("where") == "pc" else "")
    if kind == "say":
        return "say a random ghost line" if a.get("random") else f"say “{a.get('text', '')}”"
    if kind == "light":
        _, effect, last, secs = light_parts(a)
        s = {"flash": "flash the light", "pulse": "breathe the light", "rainbow": "rainbow light",
             "solid": "light up"}[effect]
        if last == "until":
            return f"{s} {UNTIL.get(trigger, 'for 3s')}"
        return s + (" and keep it" if last == "stay" else f" for {num(secs)}s")
    if kind == "rumble":
        return "rumble"
    if kind == "key":
        return f"press {a.get('key') or '(no key)'}"
    if kind == "app":
        return f"open {a.get('name') or '(no app)'}"
    if kind == "command":
        return f"run “{a.get('command', '')}”"
    if kind == "notify":
        return f"popup “{a.get('text', '')}”"
    if kind == "desk":
        return {"on": "desktop controls on", "off": "desktop controls off"}.get(a.get("mode"), "switch desktop controls on or off")
    if kind == "amx":
        return {"close": "close AntiMicroX", "back": "bring AntiMicroX back"}.get(a.get("mode"), "close or open AntiMicroX")
    if kind == "off":
        return "turn the controller off"
    return "?"


def rule_text(rule, cfg):
    s = ", ".join(action_text(a, cfg, rule["trigger"].get("type")) for a in rule.get("actions", [])) or "nothing yet"
    return s[0].upper() + s[1:]


# ---------- sound conversion ----------
# The pad only understands one exact flavour of SBC audio: 32 kHz, bitpool 25, dual channel.
FRAME = 112             # bytes in one SBC frame
FRAME_SEC = 128 / 32000  # seconds of audio in one frame


def run(cmd, **kw):
    p = subprocess.run(cmd, capture_output=True, **kw)
    if p.returncode:
        err = p.stderr.decode(errors="replace").strip().splitlines()
        raise RuntimeError(err[-1] if err else f"{cmd[0]} failed")
    return p.stdout


def wav_to_sbc(wav, out):
    with tempfile.TemporaryDirectory() as d:
        au = os.path.join(d, "x.au")
        run(["sox", wav, "-r", "32000", "-c", "2", "-b", "16", "-e", "signed-integer", "-t", "au", au])
        data = run(["sbcenc", "-s", "8", "-b", "25", "-B", "16", "-d", au])
    if not data or data[0] != 0x9C or len(data) % FRAME:
        raise RuntimeError("the sound converter gave back junk")
    with open(out, "wb") as f:
        f.write(data)


def sound_path(sid, ext="sbc"):
    return os.path.join(SOUNDS, f"{sid}.{ext}")


def import_sound(path, trim=True):
    """Any audio/video file -> sounds/<id>.wav (for the PC) + sounds/<id>.sbc (for the pad)."""
    os.makedirs(SOUNDS, exist_ok=True)
    sid = new_id()
    chain = ["aformat=channel_layouts=mono", "highpass=f=150"]
    if trim:
        cut = "silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.02"
        chain += [cut, "areverse", cut, "areverse"]
    try:
        with tempfile.TemporaryDirectory() as d:
            raw = os.path.join(d, "raw.wav")
            try:
                run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", path, "-vn", "-af", ",".join(chain),
                     "-ar", "32000", "-ac", "1", "-c:a", "pcm_s16le", raw])
            except RuntimeError:
                raise RuntimeError("that doesn't look like an audio or video file") from None
            if os.path.getsize(raw) < 1000:
                raise RuntimeError("there's no sound in that file")
            run(["sox", raw, sound_path(sid, "wav"), "gain", "-n", "-1", "pad", "0", "0.12"])
        wav_to_sbc(sound_path(sid, "wav"), sound_path(sid))
    except Exception:
        delete_sound_files(sid)
        raise
    name = os.path.splitext(os.path.basename(path))[0]
    name = re.sub(r"[_\s]+", " ", name).strip() or "Sound"
    secs = round(os.path.getsize(sound_path(sid)) / FRAME * FRAME_SEC, 1)
    return sid, {"name": name[:40], "secs": secs}


def delete_sound_files(sid):
    for ext in ("sbc", "wav"):
        try:
            os.remove(sound_path(sid, ext))
        except OSError:
            pass


def silence(seconds):
    """SBC silence. Goes in front of every sound so the pad's speaker is awake for the first word."""
    cache = os.path.join(SOUNDS, "silence.dat")
    if not os.path.exists(cache):
        os.makedirs(SOUNDS, exist_ok=True)
        with tempfile.TemporaryDirectory() as d:
            w = os.path.join(d, "s.wav")
            run(["sox", "-n", "-r", "32000", "-c", "2", "-b", "16", w, "trim", "0", "0.5"])
            wav_to_sbc(w, cache)
    with open(cache, "rb") as f:
        frame = f.read()[-FRAME:]
    return frame * round(seconds / FRAME_SEC)


def speak_to_wav(text, voice, out):
    with tempfile.TemporaryDirectory() as d:
        raw = os.path.join(d, "raw.wav")
        # "--" so a line starting with a dash isn't mistaken for an option
        run(["espeak-ng", "-v", voice["style"], "-s", str(int(voice["speed"])), "-w", raw, "--", text])
        fx = ["pitch", str(int(voice["pitch"]))]
        if voice["reverb"] > 0:
            fx += ["reverb", str(int(voice["reverb"]))]
        run(["sox", raw, "-r", "32000", "-c", "2", "-b", "16", out, *fx, "gain", "-n", "-2", "pad", "0", "0.12"])


def bt_headphones():
    """(sink name, readable name) of Bluetooth headphones connected to the PC, or None."""
    try:
        out = run(["pactl", "-f", "json", "list", "sinks"], timeout=3, env=dict(os.environ, LC_ALL="C.UTF-8"))
        sinks = json.loads(out.decode(errors="replace"))
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
        return None
    for s in sinks:
        p = s.get("properties") or {}
        form = (p.get("device.form_factor") or p.get("device.form-factor") or "").lower()
        # plenty of headphones don't say what they are, so only skip ones that say "speaker" or similar
        if s["name"].startswith("bluez") and form in ("", "headphone", "headset", "hands-free"):
            return s["name"], s.get("description") or s["name"]
    return None


def usb_speaker():
    """The sound card inside a wired DualShock 4, as a number, or None. Only second-generation pads have one."""
    for path in glob.glob("/proc/asound/card*/usbid"):
        try:
            with open(path) as f:
                if f.read().strip() == "054c:09cc":
                    return path.split("/")[3][4:]
        except OSError:
            pass                                 # unplugged while we looked
    return None


# ---------- app <-> engine ----------
def ask(cmd, timeout=1.0, **kw):
    """Send the engine a question, get its answer. None = engine isn't running."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(SOCK)
        s.sendall(json.dumps(dict(kw, cmd=cmd)).encode() + b"\n")
        buf = b""
        while not buf.endswith(b"\n"):
            got = s.recv(65536)
            if not got:
                break
            buf += got
        return json.loads(buf)
    except (OSError, ValueError):
        return None
    finally:
        s.close()
