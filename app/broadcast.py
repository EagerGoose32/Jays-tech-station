"""What is that nameless Bluetooth thing saying? Reads the bits it broadcasts (who made it, what it can do) and puts them
in plain words. All from lists on this PC, nothing is looked up online.

It says what something is, not whose it is. Phones and trackers swap their address every few minutes so they can't be
followed, and nothing here tries to link one address to the next. No windows in here."""
import re
import struct

from btnumbers import MEMBERS, SERVICES

BASE = re.compile(r"^0000([0-9a-f]{4})-0000-1000-8000-00805f9b34fb$", re.I)
HWDB = ("/usr/lib/udev/hwdb.d", "/lib/udev/hwdb.d")

# Apple's message types (from published research on its Continuity protocol): byte → (kind, name, what it means)
APPLE = {
    0x02: ("other", "iBeacon", "a fixed beacon, the kind shops and venues put up"),
    0x03: ("other", "AirPrint printer", "a printer"), 0x05: ("phone", "Apple device sharing with AirDrop", "looking for AirDrop"),
    0x06: ("smart", "HomeKit gadget", "a smart home accessory"), 0x07: ("earbuds", "AirPods / Beats", "earbuds or headphones"),
    0x08: ("phone", "Apple device", "listening for Siri"), 0x09: ("tv", "AirPlay device", "can play AirPlay"),
    0x0A: ("phone", "Apple device", "sending AirPlay"), 0x0B: ("watch", "Apple Watch", "a watch"),
    0x0C: ("phone", "Apple device", "ready to hand off what it's doing"), 0x0D: ("phone", "Apple device", "looking for a hotspot"),
    0x0E: ("phone", "iPhone offering a hotspot", "offering its hotspot"), 0x0F: ("phone", "Apple device", "busy with something nearby"),
    0x10: ("phone", "Apple device", "a phone, tablet, Mac or watch saying it's around"),
    0x12: ("other", "Apple Find My item", "findable through Apple's Find My"),
    0x16: ("other", "Apple device", "an unfinished pairing"),
}
MAKER_KIND = {  # service number → (kind, name): these say more than who made it
    "FEF3": ("phone", "Android phone or tablet"), "FCF1": ("phone", "Android phone or tablet"), "FE9F": ("phone", "Google device"),
    "FD6F": ("phone", "Phone (health alerts)"), "FEAA": ("other", "Eddystone beacon"), "FE95": ("smart", "Xiaomi gadget"),
    "FE07": ("speaker", "Sonos speaker"), "FE0F": ("smart", "Philips Hue light"), "FFF6": ("smart", "Smart home gadget (Matter)"),
    "FEB9": ("tv", "LG device"), "FEA6": ("other", "GoPro camera"), "FE61": ("input", "Logitech keyboard or mouse"),
    "FEE0": ("watch", "Amazfit / Mi band"), "FD5F": ("gaming", "Meta headset or glasses"), "FEBE": ("headphones", "Bose headphones"),
    "FCB2": ("tracker", "Item tracker"), "1812": ("input", "Keyboard, mouse or remote"), "1826": ("fitness", "Exercise machine"),
    "1816": ("fitness", "Bike sensor"), "1818": ("fitness", "Bike power meter"), "1814": ("fitness", "Running sensor"),
    "1809": ("health", "Thermometer"), "1810": ("health", "Blood pressure monitor"), "181D": ("health", "Scale"),
    "181A": ("smart", "Room sensor"), "184E": ("headphones", "Headphones or speaker"), "1853": ("headphones", "Headphones or speaker"),
    "1854": ("headphones", "Hearing aid"), "FDF0": ("headphones", "Hearing aid"), "180D": ("fitness", "Heart rate monitor"),
}
EXTRA = {"FD6F": "Phone exposure alerts", "FFF6": "Matter smart home setup", "FCB2": "Unwanted tracker detection", "FDF0": "Hearing aids",
         "FE2C": "Google Fast Pair", "FEAA": "Google Eddystone"}
BORROWED = (0x0000, 0x0001, 0xFFFF)  # numbers no-name gadgets use without owning them
_lists = {}


def _hwdb(name, pattern):
    """systemd's own list as {number: name}. Read once, when first needed."""
    if name not in _lists:
        out = {}
        for folder in HWDB:
            try:
                with open(f"{folder}/{name}", encoding="utf-8", errors="replace") as f:
                    key = None
                    for line in f:
                        m = pattern.match(line)
                        if m:
                            key = m[1].upper()
                        elif key and "_FROM_DATABASE=" in line:
                            out[key] = line.split("=", 1)[1].strip()
                            key = None
                break
            except OSError:
                continue
        _lists[name] = out
    return _lists[name]


def company(number):
    return _hwdb("20-bluetooth-vendor-product.hwdb", re.compile(r"^bluetooth:v([0-9A-F]{4})\*\s*$")).get(f"{number:04X}", "")


def maker_of(mac):
    """Who the address block belongs to. Some blocks are cut smaller, so the longest match wins."""
    table, h = _hwdb("20-OUI.hwdb", re.compile(r"^OUI:([0-9A-F]{6,9})\*\s*$")), mac.replace(":", "").upper()
    return next((table[h[:n]] for n in (9, 7, 6) if h[:n] in table), "")


def short_id(uuid):
    m = BASE.match(uuid or "")
    return m[1].upper() if m else ""


def _bytes(v):
    try:
        return bytes(v)
    except (TypeError, ValueError):
        return b""


def parts(raw):
    """({company number: bytes}, {service id: bytes}, [service ids]) from what BlueZ passes on."""
    mfg = {}
    for k, v in (raw.get("ManufacturerData") or {}).items():
        try:
            mfg[int(k)] = _bytes(v)
        except (TypeError, ValueError):
            continue
    data = {short_id(str(k)) or str(k).lower(): _bytes(v) for k, v in (raw.get("ServiceData") or {}).items()}
    ids = [short_id(str(u)) or str(u).lower() for u in raw.get("UUIDs") or []]
    return mfg, data, list(dict.fromkeys(ids + list(data)))


def apple_types(b):
    i, out = 0, []
    while i + 2 <= len(b):
        out.append(b[i])
        i += 2 + b[i + 1]
    return out


def guess(raw):
    """(kind, name, maker) for something that didn't give a name, or ("", "", "") if it gives nothing away."""
    mfg, _data, ids = parts(raw)
    if 0x004C in mfg:
        for t in apple_types(mfg[0x004C]):
            if t in APPLE:
                return APPLE[t][0], APPLE[t][1], "Apple"
        return "other", "Apple device", "Apple"
    for s in ids:
        if s in MAKER_KIND:
            return (*MAKER_KIND[s], MEMBERS.get(s, ""))
    for n in mfg:
        who = tidy(company(n)) if n not in BORROWED else ""
        if who:
            return "", f"{who} device", who
    for s in ids:
        if s in MEMBERS:
            return "", f"{MEMBERS[s]} device", MEMBERS[s]
    return "", "", ""


def tidy(name):
    for _ in range(3):
        name = re.sub(r"[, ]+(inc|llc|ltd|limited|corp|corporation|co|company|gmbh|ag|asa|ab|s\.?a|b\.?v|electronics|"
                      r"technologies|technology|semiconductor|international)\.?,?$", "", name, flags=re.I).strip(" ,.")
    return name


def address_kind(mac, random):
    """What the address itself tells you. Bluetooth puts the type in its first two bits."""
    if not random:
        return "fixed", "its real, permanent address"
    return {3: ("static", "made up by the gadget, and stays the same at least until it restarts"),
            1: ("private", "made up, and changes every few minutes so it can't be followed"),
            0: ("private", "made up, and thrown away after a while")}.get(int(mac[:2], 16) >> 6, ("random", "made up"))


def _hex(b, most=31):
    return b[:most].hex(" ") + (" …" if len(b) > most else "")


def explain_wifi(n):
    mac = n["mac"]
    flip = f"{int(mac[:2], 16) ^ 2:02x}{mac[2:]}"
    made_up = bool(int(mac[:2], 16) & 2)
    who, twin = "" if made_up else maker_of(mac), maker_of(flip) if made_up else ""
    out = [("Address", f"{mac} · " + (
        (f"made up from one that belongs to {twin}, which routers do for extra networks" if twin else
         "made up, not a maker's (extra networks and phone hotspots do that)") if made_up else
        f"block owned by {who}" if who else "maker not in the list"))]
    if n.get("channel"):
        out.append(("Channel", f"{n['channel']} ({n.get('freq')} MHz)"))
    if n.get("auth"):
        out.append(("Security", n["auth"].strip("[]").replace("][", ", ")))
    if not n.get("ssid"):
        out.append(("Name", "hidden, on purpose"))
    return out


def explain(n):
    """[(label, text)]: everything a device gave away, for reading."""
    if not re.fullmatch(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}", n["mac"]):
        return []
    if n["type"] not in ("BT", "BLE"):
        return explain_wifi(n)
    raw, mac = n.get("raw") or {}, n["mac"]
    random = n.get("random", raw.get("AddressType") == "random")
    mfg, data, ids = parts(raw)
    out = []
    _k, why = address_kind(mac, random)
    who = "" if random else maker_of(mac)
    out.append(("Address", f"{mac} · {why}" + (f" · block owned by {who}" if who else "" if random else " · maker not in the list")))
    for num, b in mfg.items():
        out.append(("Maker says", (company(num) or f"unlisted number 0x{num:04X}") + (
            " (cheap gadgets often borrow someone else's number)" if num in BORROWED else "")))
        if num == 0x004C:
            said = list(dict.fromkeys(APPLE[t][2] for t in apple_types(b) if t in APPLE))
            if said:
                out.append(("It's saying", "; ".join(said)))
            if b[:2] == b"\x02\x15" and len(b) >= 23:
                major, minor = struct.unpack(">HH", b[18:22])
                u = b[2:18].hex()
                out.append(("Beacon ID", f"{u[:8]}-{u[8:12]}-{u[12:16]}-{u[16:20]}-{u[20:]} · {major} / {minor}"))
    known = [EXTRA.get(s) or SERVICES.get(s) or (f"{MEMBERS[s]}'s own" if s in MEMBERS else "") for s in ids]
    if any(known):
        out.append(("Services", ", ".join(dict.fromkeys(k for k in known if k))))
    odd = [s for s, k in zip(ids, known) if not k]
    if odd:
        out.append(("Unlisted services", ", ".join(odd[:4]) + (f" and {len(odd) - 4} more" if len(odd) > 4 else "")))
    if raw.get("TxPower") is not None and n.get("rssi") is not None:
        out.append(("Sent at", f"{raw['TxPower']} dBm, heard at {n['rssi']} dBm"))
    if raw.get("Modalias"):
        out.append(("Model code", str(raw["Modalias"])))
    for num, b in mfg.items():
        out.append((f"Raw 0x{num:04X}", _hex(b)))
    for s, b in data.items():
        out.append((f"Raw {s[:8]}", _hex(b)))
    if not mfg and not ids:
        out.append(("Broadcast", "nothing but \"I'm here\": no name, maker or services"))
    return out
