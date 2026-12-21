"""Key bindings: changing what a key does (stored in the system's key database, so it works
everywhere: desktop, games, login screen), quick Caps Lock fixes, and shortcuts that run stuff."""
import json
import re
import shlex

import sysutil as su

REMAPS_FILE = "/etc/jays-tech-station/keymaps.json"   # written by the helper, readable by everyone

# USB/Bluetooth keyboards report HID usages (page 7). evdev key code → usage, from Linux's hid-input.c
_HID = {30: 0x04, 48: 0x05, 46: 0x06, 32: 0x07, 18: 0x08, 33: 0x09, 34: 0x0a, 35: 0x0b, 23: 0x0c, 36: 0x0d,
        37: 0x0e, 38: 0x0f, 50: 0x10, 49: 0x11, 24: 0x12, 25: 0x13, 16: 0x14, 19: 0x15, 31: 0x16, 20: 0x17,
        22: 0x18, 47: 0x19, 17: 0x1a, 45: 0x1b, 21: 0x1c, 44: 0x1d, 2: 0x1e, 3: 0x1f, 4: 0x20, 5: 0x21, 6: 0x22,
        7: 0x23, 8: 0x24, 9: 0x25, 10: 0x26, 11: 0x27, 28: 0x28, 1: 0x29, 14: 0x2a, 15: 0x2b, 57: 0x2c,
        12: 0x2d, 13: 0x2e, 26: 0x2f, 27: 0x30, 43: 0x31, 39: 0x33, 40: 0x34, 41: 0x35, 51: 0x36, 52: 0x37,
        53: 0x38, 58: 0x39, 59: 0x3a, 60: 0x3b, 61: 0x3c, 62: 0x3d, 63: 0x3e, 64: 0x3f, 65: 0x40, 66: 0x41,
        67: 0x42, 68: 0x43, 87: 0x44, 88: 0x45, 99: 0x46, 70: 0x47, 119: 0x48, 110: 0x49, 102: 0x4a, 104: 0x4b,
        111: 0x4c, 107: 0x4d, 109: 0x4e, 106: 0x4f, 105: 0x50, 108: 0x51, 103: 0x52, 69: 0x53, 98: 0x54,
        55: 0x55, 74: 0x56, 78: 0x57, 96: 0x58, 79: 0x59, 80: 0x5a, 81: 0x5b, 75: 0x5c, 76: 0x5d, 77: 0x5e,
        71: 0x5f, 72: 0x60, 73: 0x61, 82: 0x62, 83: 0x63, 86: 0x64, 127: 0x65, 116: 0x66, 117: 0x67,
        29: 0xe0, 42: 0xe1, 56: 0xe2, 125: 0xe3, 97: 0xe4, 54: 0xe5, 100: 0xe6, 126: 0xe7}
_HID.update({183 + i: 0x68 + i for i in range(12)})  # F13–F24

# key name (as the key database spells it) → what people call it. Also the evdev code, for the table above.
KEYS = [
    ("esc", "Esc", 1), ("f1", "F1", 59), ("f2", "F2", 60), ("f3", "F3", 61), ("f4", "F4", 62), ("f5", "F5", 63),
    ("f6", "F6", 64), ("f7", "F7", 65), ("f8", "F8", 66), ("f9", "F9", 67), ("f10", "F10", 68), ("f11", "F11", 87),
    ("f12", "F12", 88), ("grave", "` ~", 41), ("1", "1", 2), ("2", "2", 3), ("3", "3", 4), ("4", "4", 5),
    ("5", "5", 6), ("6", "6", 7), ("7", "7", 8), ("8", "8", 9), ("9", "9", 10), ("0", "0", 11),
    ("minus", "- _", 12), ("equal", "= +", 13), ("backspace", "Backspace", 14), ("tab", "Tab", 15),
    ("q", "Q", 16), ("w", "W", 17), ("e", "E", 18), ("r", "R", 19), ("t", "T", 20), ("y", "Y", 21),
    ("u", "U", 22), ("i", "I", 23), ("o", "O", 24), ("p", "P", 25), ("leftbrace", "[ {", 26),
    ("rightbrace", "] }", 27), ("backslash", "\\ |", 43), ("capslock", "Caps Lock", 58), ("a", "A", 30),
    ("s", "S", 31), ("d", "D", 32), ("f", "F", 33), ("g", "G", 34), ("h", "H", 35), ("j", "J", 36),
    ("k", "K", 37), ("l", "L", 38), ("semicolon", "; :", 39), ("apostrophe", "' \"", 40), ("enter", "Enter", 28),
    ("leftshift", "Left Shift", 42), ("z", "Z", 44), ("x", "X", 45), ("c", "C", 46), ("v", "V", 47),
    ("b", "B", 48), ("n", "N", 49), ("m", "M", 50), ("comma", ", <", 51), ("dot", ". >", 52),
    ("slash", "/ ?", 53), ("rightshift", "Right Shift", 54), ("leftctrl", "Left Ctrl", 29),
    ("leftmeta", "Left Super (Windows)", 125), ("leftalt", "Left Alt", 56), ("space", "Space", 57),
    ("rightalt", "Right Alt (AltGr)", 100), ("rightmeta", "Right Super (Windows)", 126),
    ("compose", "Menu", 127), ("rightctrl", "Right Ctrl", 97), ("sysrq", "Print Screen", 99),
    ("scrolllock", "Scroll Lock", 70), ("pause", "Pause", 119), ("insert", "Insert", 110), ("home", "Home", 102),
    ("pageup", "Page Up", 104), ("delete", "Delete", 111), ("end", "End", 107), ("pagedown", "Page Down", 109),
    ("up", "Up", 103), ("down", "Down", 108), ("left", "Left", 105), ("right", "Right", 106),
    ("numlock", "Num Lock", 69), ("kpslash", "Numpad /", 98), ("kpasterisk", "Numpad *", 55),
    ("kpminus", "Numpad -", 74), ("kpplus", "Numpad +", 78), ("kpenter", "Numpad Enter", 96),
    ("kp1", "Numpad 1", 79), ("kp2", "Numpad 2", 80), ("kp3", "Numpad 3", 81), ("kp4", "Numpad 4", 75),
    ("kp5", "Numpad 5", 76), ("kp6", "Numpad 6", 77), ("kp7", "Numpad 7", 71), ("kp8", "Numpad 8", 72),
    ("kp9", "Numpad 9", 73), ("kp0", "Numpad 0", 82), ("kpdot", "Numpad .", 83), ("102nd", "Extra \\ key", 86),
] + [(f"f{13 + i}", f"F{13 + i}", 183 + i) for i in range(12)] + [
    ("playpause", "Play/Pause", 164), ("nextsong", "Next track", 163), ("previoussong", "Previous track", 165),
    ("stopcd", "Stop", 166), ("mute", "Mute", 113), ("volumedown", "Volume down", 114),
    ("volumeup", "Volume up", 115), ("calc", "Calculator", 140), ("www", "Web browser", 150),
    ("mail", "Email", 155), ("homepage", "Home page", 172), ("search", "Search", 217),
    ("brightnessdown", "Screen dimmer", 224), ("brightnessup", "Screen brighter", 225),
    ("reserved", "Nothing (turn the key off)", 0),
]
NAME = {k: label for k, label, _c in KEYS}
BY_CODE = {c: k for k, _l, c in KEYS if c}


def label(keyname):
    return NAME.get(keyname, keyname)


def scancode_for(kb, evdev_code):
    """The scancode the key database wants for a key on this keyboard, or None if we can't tell
    from here (then the helper reads it from the keyboard directly)."""
    if kb["kind"] in ("usb", "bluetooth") and evdev_code in _HID:
        return f"{0x70000 | _HID[evdev_code]:x}"
    return None


def remaps():
    """{keyboard id: {scancode: keyname}} as saved on this PC."""
    try:
        return json.loads(su.read(REMAPS_FILE) or "{}")
    except ValueError:
        return {}


def remap_label(kb, scancode):
    """Which key a scancode is, in words (best effort)."""
    sc = int(scancode, 16)
    if kb["kind"] in ("usb", "bluetooth") and sc >> 16 == 7:
        code = next((c for c, u in _HID.items() if u == sc & 0xFFFF), None)
        if code in BY_CODE:
            return label(BY_CODE[code])
    return f"key {scancode}"


# ------------------------------------------------------------------ quick fixes (XKB options, no password)
CAPS_CHOICES = [("", "Caps Lock (normal)"), ("caps:ctrl_modifier", "Another Ctrl"),
                ("caps:escape", "Escape"), ("caps:swapescape", "Escape, and Esc becomes Caps Lock"),
                ("ctrl:swapcaps", "Ctrl, and Left Ctrl becomes Caps Lock"), ("caps:backspace", "Backspace"),
                ("caps:none", "Nothing")]
EXTRA = [("shift:breaks_caps", "Shift turns Caps Lock off", "Tap Shift to get out of ALL CAPS."),
         ("compose:ralt", "Right Alt types accents (Compose)", "Right Alt, then ' then e gives é; "
                                                               "\" then u gives ü."),
         ("numpad:mac", "Numpad always types numbers", "Num Lock can't switch it to arrows by accident.")]


def _xkb_stores():
    """Where this desktop keeps keyboard options: [(settings, key, style)]."""
    out = []
    s = su.gsettings("org.gnome.libgnomekbd.keyboard")      # Cinnamon / MATE
    if s:
        out.append((s, "options", "grouped"))
    s = su.gsettings("org.gnome.desktop.input-sources")     # GNOME
    if s:
        out.append((s, "xkb-options", "plain"))
    return out


def xkb_options():
    opts = set()
    for s, key, style in _xkb_stores():
        for v in s.get_strv(key):
            opts.add(v.split("\t", 1)[-1])
    return opts


def set_xkb_option(option, on, family=None):
    """Turn one option on/off. family ('caps:' / 'ctrl:swapcaps' etc.) clears its rivals first."""
    stores = _xkb_stores()
    if not stores:
        return False, "This desktop doesn't keep keyboard options where Tech Station can reach them."
    rivals = {o for o, _l in CAPS_CHOICES if o} if family == "caps" else set()
    for s, key, style in stores:
        cur = [v for v in s.get_strv(key) if v.split("\t", 1)[-1] not in rivals | {option}]
        if on and option:
            grp = option.split(":", 1)[0]
            cur.append(f"{grp}\t{option}" if style == "grouped" else option)  # libgnomekbd: 'group<TAB>option'
        s.set_strv(key, cur)
    if su.have("setxkbmap") and not su.FAKE:  # take effect now on X11 even if the desktop is slow to notice
        opts = sorted(xkb_options())
        su.run(["setxkbmap", "-option", ""] + sum((["-option", o] for o in opts), []), timeout=4)
    return True, "Done. It works in every app now."


# ------------------------------------------------------------------ shortcuts that run stuff
CIN = ("org.cinnamon.desktop.keybindings", "custom-list", "org.cinnamon.desktop.keybindings.custom-keybinding",
       "/org/cinnamon/desktop/keybindings/custom-keybindings/{}/")
GNOME = ("org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings",
         "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding", None)


def _desktop():
    if su.gsettings(CIN[0]):
        return "cinnamon"
    if su.gsettings(GNOME[0]):
        return "gnome"
    return None


def _relocatable(schema, path):
    from gi.repository import Gio
    src = Gio.SettingsSchemaSource.get_default()
    sch = src.lookup(schema, True) if src else None
    return Gio.Settings.new_full(sch, None, path) if sch else None


def shortcuts():
    """[{id, name, command, accel}] — your desktop's custom shortcuts (ours and ones made elsewhere)."""
    d = _desktop()
    out = []
    if d == "cinnamon":
        for name in su.gsettings(CIN[0]).get_strv(CIN[1]):
            s = _relocatable(CIN[2], CIN[3].format(name))
            if s:
                b = s.get_strv("binding")
                out.append({"id": name, "name": s.get_string("name"), "command": s.get_string("command"),
                            "accel": b[0] if b else ""})
    elif d == "gnome":
        for path in su.gsettings(GNOME[0]).get_strv(GNOME[1]):
            s = _relocatable(GNOME[2], path)
            if s:
                out.append({"id": path, "name": s.get_string("name"), "command": s.get_string("command"),
                            "accel": s.get_string("binding")})
    return out


def save_shortcut(sc):
    """Create or update a shortcut. sc: {id (None for new), name, command, accel}."""
    d = _desktop()
    if not d:
        return False, "This desktop doesn't support custom shortcuts from here; use its Keyboard settings."
    if d == "cinnamon":
        base = su.gsettings(CIN[0])
        names = base.get_strv(CIN[1])
        sid = sc.get("id")
        if not sid:
            n = 0
            while f"custom{n}" in names:
                n += 1
            sid = f"custom{n}"
        s = _relocatable(CIN[2], CIN[3].format(sid))
        s.set_string("name", sc["name"])
        s.set_string("command", sc["command"])
        s.set_strv("binding", [sc["accel"]] if sc["accel"] else [])
        if sid not in names:
            names.append(sid)
        base.set_strv(CIN[1], names)  # Cinnamon reloads its shortcuts when this list is written
    else:
        base = su.gsettings(GNOME[0])
        paths = base.get_strv(GNOME[1])
        sid = sc.get("id")
        if not sid:
            n = 0
            while f"/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom{n}/" in paths:
                n += 1
            sid = f"/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom{n}/"
        s = _relocatable(GNOME[2], sid)
        s.set_string("name", sc["name"])
        s.set_string("command", sc["command"])
        s.set_string("binding", sc["accel"])
        if sid not in paths:
            paths.append(sid)
        base.set_strv(GNOME[1], paths)
    return True, f"Shortcut '{sc['name']}' saved."


def delete_shortcut(sid):
    d = _desktop()
    if d == "cinnamon":
        base = su.gsettings(CIN[0])
        base.set_strv(CIN[1], [n for n in base.get_strv(CIN[1]) if n != sid])
        s = _relocatable(CIN[2], CIN[3].format(sid))
    else:
        base = su.gsettings(GNOME[0])
        base.set_strv(GNOME[1], [p for p in base.get_strv(GNOME[1]) if p != sid])
        s = _relocatable(GNOME[2], sid)
    if s:
        for k in ("name", "command", "binding"):
            s.reset(k)
    return True, "Shortcut removed."


def conflict(accel, ignore_id=None):
    """Name of another shortcut already using this key combo, or None."""
    from gi.repository import Gtk
    want = Gtk.accelerator_parse(accel)
    if not want[0]:
        return None

    def same(a):
        k = Gtk.accelerator_parse(a)
        return k[0] and k == want
    for sc in shortcuts():
        if sc["id"] != ignore_id and sc["accel"] and same(sc["accel"]):
            return sc["name"]
    for schema in ("org.cinnamon.desktop.keybindings.wm", "org.cinnamon.desktop.keybindings.media-keys",
                   "org.gnome.desktop.wm.keybindings", "org.gnome.settings-daemon.plugins.media-keys"):
        s = su.gsettings(schema)
        if not s:
            continue
        for key in s.props.settings_schema.list_keys():
            try:
                v = s.get_value(key).unpack()
            except Exception:  # noqa: BLE001
                continue
            vals = v if isinstance(v, list) else [v] if isinstance(v, str) else []
            if any(isinstance(x, str) and x and same(x) for x in vals):
                return f"the desktop's '{key.replace('-', ' ')}'"
    return None


# what a shortcut can do → (command builder, needs)
def build_command(kind, value):
    if kind == "app":
        return "gtk-launch " + shlex.quote(re.sub(r"\.desktop$", "", value))
    if kind == "open":
        return "xdg-open " + shlex.quote(value)
    if kind == "type":
        return "xdotool type --clearmodifiers --delay 8 -- " + shlex.quote(value)
    if kind == "keys":
        return "xdotool key --clearmodifiers " + " ".join(shlex.quote(k) for k in value.split())
    return value


def describe_command(cmd):
    """(kind, value) for a command we built; ('command', cmd) otherwise."""
    for kind, prefix in (("app", "gtk-launch "), ("open", "xdg-open "),
                         ("type", "xdotool type --clearmodifiers --delay 8 -- "),
                         ("keys", "xdotool key --clearmodifiers ")):
        if cmd.startswith(prefix):
            try:
                parts = shlex.split(cmd[len(prefix):])
            except ValueError:
                break
            return kind, " ".join(parts) if kind == "keys" else (parts[0] if parts else "")
    return "command", cmd
