"""What the Lab shows: the gear you plugged in, what this PC is made of, and what you've been up to. Only reads what Linux already
knows, so looking never wakes a gadget or gets in the way of its own app. No windows in here."""
import datetime as dt
import os
import platform
import re
import sqlite3
import time

import capture
import hwinfo
import longterm
import sysutil as su
import usbaudio
import wardrive

USB = "/sys/bus/usb/devices"
PHONES = {"04e8": "Samsung", "18d1": "Google", "22b8": "Motorola", "2a70": "OnePlus", "2717": "Xiaomi", "12d1": "Huawei", "0fce": "Sony",
          "1004": "LG", "0bb4": "HTC", "05ac": "Apple"}
PADS = {("054c", "05c4"): "DualShock 4", ("054c", "09cc"): "DualShock 4", ("054c", "0ba0"): "DualShock 4 adapter", ("054c", "0ce6"): "DualSense",
        ("054c", "0df2"): "DualSense Edge", ("057e", "2009"): "Switch Pro Controller", ("045e", "028e"): "Xbox controller",
        ("045e", "02ea"): "Xbox controller", ("045e", "0b12"): "Xbox controller"}
RADIOS = {("0bda", "2832"): "RTL-SDR radio stick", ("0bda", "2838"): "RTL-SDR radio stick", ("1d50", "6089"): "HackRF One",
          ("1d50", "6002"): "Ubertooth One", ("1d50", "60a1"): "Airspy"}
BOARDS = {"2341": "Arduino", "2a03": "Arduino", "303a": "ESP32 board", "2e8a": "Raspberry Pi Pico", "239a": "Adafruit board",
          "10c4": "Serial board (CP210x)", "1a86": "Serial board (CH340)", "0403": "Serial board (FTDI)"}
KEYS = {"1050": "YubiKey"}


# ------------------------------------------------------------------ on the bench
def plugged():
    """[{at, vid, pid, maker, name}] for everything on USB, straight from the kernel."""
    out = []
    for d in su.listdir(USB):
        if ":" in d or d.startswith("usb"):
            continue
        get = lambda k, d=d: su.read(f"{USB}/{d}/{k}").strip()  # noqa: E731
        if get("idVendor"):
            out.append({"at": d, "vid": get("idVendor").lower(), "pid": get("idProduct").lower(), "maker": get("manufacturer"), "name": get("product")})
    return out


def _parts(d):
    return [f"{USB}/{d['at']}/{x}" for x in su.listdir(f"{USB}/{d['at']}") if x.startswith(d["at"] + ":")]


def port(d):
    """/dev/ttyACM0, if it talks like a serial port."""
    for p in _parts(d):
        name = next((x for x in su.listdir(p) if re.fullmatch(r"ttyUSB\d+", x)), None) or next(iter(su.listdir(p + "/tty")), None)
        if name:
            return "/dev/" + name
    return ""


def _android(d):
    """(is it a phone that shows its files, may we debug it?)"""
    files = debug = False
    for p in _parts(d):
        kind = tuple(su.read(f"{p}/{k}").strip().lower() for k in ("bInterfaceClass", "bInterfaceSubClass"))
        debug = debug or kind == ("ff", "42")
        files = files or kind[0] == "06" or "mtp" in su.read(f"{p}/interface").lower()
    return files, debug


def _card(d):
    """{kind, icon, name, line, say, do} for one thing, or None if it's nothing for the Lab (a mouse, a hub, a stick)."""
    who, vid = (d["vid"], d["pid"]), d["vid"]
    if "flipper" in d["maker"].lower():  # (its number is shared with other boards, its maker's name isn't)
        return {"kind": "flipper", "icon": "nfc", "name": "Flipper Zero", "line": "Plugged in" + (f" · {port(d)}" if port(d) else ""), "say": "Open",
                "do": "page:flipper"}
    if vid == "2833":
        return {"kind": "headset", "icon": "rectangle-goggles", "name": d["name"] or "VR headset", "line": "Ready for apps" if _android(d)[1] else
                "Plugged in", "say": "Open", "do": "page:quest"}
    if who in PADS:
        return {"kind": "controller", "icon": "gamepad-2", "name": PADS[who], "line": "On a cable", "say": "Open", "do": "page:controller"}
    if who in RADIOS:
        return {"kind": "sdr", "icon": "radar", "name": RADIOS[who], "line": "Plugged in", "say": "Tools", "do": "page:toolbox"}
    if vid in PHONES:
        files, debug = _android(d)
        if files or debug:
            return {"kind": "phone", "icon": "smartphone", "name": f"{PHONES[vid]} phone", "line": "Ready to debug" if debug else "Charging, files only",
                    "say": "Open", "do": "page:phone"}
    if vid in KEYS:
        return {"kind": "key", "icon": "lock", "name": KEYS[vid], "line": "Plugged in", "do": ""}
    if vid in BOARDS and (port(d) or vid not in ("10c4", "1a86", "0403")):
        at = port(d)
        return {"kind": "board", "icon": "code", "name": BOARDS[vid], "line": at or "Plugged in", "say": "Copy port", "do": f"copy:{at}" if at else ""}
    does = {su.read(p + "/bInterfaceClass").strip().lower() for p in _parts(d)}
    if "01" in does and "0e" not in does:  # sound, and no picture: webcams and capture cards have a sound part too
        name = usbaudio.clean(d["name"]) or "USB sound device"
        if vid in usbaudio.SENNHEISER or usbaudio.kind_of(name) == "headphones":
            return {"kind": "headphones", "icon": "headphones", "name": name, "line": "On a USB cable", "say": "Open", "do": "page:headphones"}
        return {"kind": "sound", "icon": "speaker", "name": name, "line": "Plugged in", "say": "Open", "do": "page:audio"}
    return None


def gear():
    """The cards for everything on the bench. Not on the GTK thread."""
    out = []
    for d in plugged():
        c = _card(d)
        if c:
            out.append({"id": d["at"], "say": "", **c})
    for iface, nice, _info in wardrive.wifi_radios():
        if nice.startswith("USB"):
            ear = su.read(f"/sys/class/net/{iface}/type").strip() == "803"
            line = "Listening to everything (monitor mode)" if ear else "Kept for listening" if wardrive.listen_only(iface) else "Ready to scan"
            out.append({"id": "net:" + iface, "kind": "wifi", "icon": "wifi", "name": nice, "line": f"{line} · {iface}", "say": "Start a drive", "do": "page:wardrive"})
    for d in capture.devices():
        if d["vid"] and not d["webcam"]:
            out.append({"id": "cap:" + d["node"], "kind": "capture", "icon": "video", "name": capture.nice_name(d), "line": f"Plugged in · {d['node']}", "say": "Watch",
                        "do": "page:capture"})
    return out


# ------------------------------------------------------------------ this machine
def _os():
    m = re.search(r'^PRETTY_NAME="?([^"\n]+)', su.read("/etc/os-release"), re.M)
    return m.group(1) if m else "Linux"


def since(secs):
    days, hours, mins = int(secs // 86400), int(secs % 86400 // 3600), int(secs % 3600 // 60)
    bits = [f"{days} day{'s' if days != 1 else ''}"] * bool(days) + [f"{hours} h"] * bool(hours) + [f"{mins} min"] * (not days)
    return " ".join(bits)


def specs():
    """[(what, which)]. Nothing in it that tells who you are, so it's fine to post. Not on the GTK thread."""
    mem = re.search(r"MemTotal:\s*(\d+)", su.read("/proc/meminfo"))
    gb = f"{round(int(mem.group(1)) / 2**20)} GB" if mem else ""
    card, chips = hwinfo.nvidia_name(), list(hwinfo.gpus())
    if card:  # the driver knows its name better than the list does
        chips = [c for c in chips if "geforce" not in c.lower() and "nvidia" not in c.lower()] + [card]
    look = os.environ.get("XDG_CURRENT_DESKTOP", "").replace("X-", "").split(":")[-1]
    up = su.read("/proc/uptime").split()
    rows = [("PC", hwinfo.machine() if su.read("/sys/class/dmi/id/product_name").strip() else ""), ("System", _os()), ("Desktop", look),
            ("Kernel", platform.release()), ("Processor", hwinfo.cpu_name()), ("Graphics", " + ".join(dict.fromkeys(chips))), ("Memory", gb),
            ("Drive", hwinfo.system_drive()), ("Awake for", since(float(up[0])) if up else "")]
    return [(k, v) for k, v in rows if v]


def as_text(rows):
    wide = max(len(k) for k, _v in rows)
    return "\n".join(f"{k + ':':<{wide + 1}} {v}" for k, v in rows)


# ------------------------------------------------------------------ the log
def when(t, now=None):
    a, b = dt.datetime.fromtimestamp(t), dt.datetime.fromtimestamp(time.time() if now is None else now)
    days = (b.date() - a.date()).days
    return "today" if days <= 0 else "yesterday" if days == 1 else f"on {a:%A}" if days < 7 else f"on {a:%B} {a.day}"


def drives_log(path=None, now=None):
    """What your last drive found, and how big your map is."""
    path = path or wardrive.DB_PATH
    if su.FAKE:
        path = os.path.join(su.FAKE, "wardrive.db")
    if not os.path.exists(path):
        return []
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)  # only to read: a drive may be going on
    try:
        last = db.execute("SELECT started, distance, new_wifi, new_bt FROM sessions WHERE kind='live' AND ended IS NOT NULL ORDER BY started DESC "
                          "LIMIT 1").fetchone()
        wifi, bt = (db.execute(f"SELECT COUNT(*) FROM networks WHERE type{x}'WIFI'").fetchone()[0] for x in ("=", "!="))
    except sqlite3.Error:
        return []
    finally:
        db.close()
    out = []
    if last:
        started, far, nw, nb = last
        miles = f" · {far / 1609.34:.1f} mi" if far else ""
        out.append(("map-pin", f"{nw or 0:,} new networks", f"Your last drive, {when(started, now)}{miles} · {nb or 0:,} new Bluetooth", "wardrive"))
    if wifi or bt:
        out.append(("radar", f"{wifi:,} networks on your map", f"And {bt:,} Bluetooth devices", "wardrive"))
    return out


def log(vitals):
    """[(icon, headline, small print, page)], only what there is to tell. Not on the GTK thread."""
    out = drives_log()
    hot = vitals.peak("cpu_t")
    if hot:
        out.append(("heart-pulse", f"{hot[0]:.0f}°C at its hottest", f"The processor, in the last hour (at {dt.datetime.fromtimestamp(hot[1]):%-I:%M %p})", "health"))
    for d in longterm.drives():
        _level, head, text = longterm.outlook(d["log"])
        out.append(("hard-drive", head, f"{d.get('name') or d.get('model') or 'Drive'} · {text}", "health"))
    return out
