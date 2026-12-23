"""What is that Bluetooth thing? Works out the kind of device (phone, earbuds, watch, tracker…)
from what it broadcasts, and reads battery levels where the device puts them on the air:

  * AirPods / Beats: Apple's proximity-pairing advert (left, right, case, charging, in-ear)
  * Fast Pair earbuds (Pixel Buds, Sony, JBL, …): battery block in the 0xFE2C service data,
    usually only while the case is open
  * AirTags / Find My items: battery state (full … very low) and whether it's away from its owner
  * Your own paired gear: BlueZ's Battery1 and the kernel's power_supply (DS4, mice, …)

Phones, watches and Galaxy Buds don't broadcast their battery, so there's nothing to read.
"""
import re

import broadcast

FASTPAIR = "0000fe2c-0000-1000-8000-00805f9b34fb"
SMARTTAG = "0000fd5a-0000-1000-8000-00805f9b34fb"
TILE = ("0000feed-0000-1000-8000-00805f9b34fb", "0000feec-0000-1000-8000-00805f9b34fb")
FINDHUB = "0000feaa-0000-1000-8000-00805f9b34fb"
HEART_RATE = "0000180d-0000-1000-8000-00805f9b34fb"

KINDS = [  # id, label, emoji
    ("phone", "Phones", "📱"), ("earbuds", "Earbuds", "🎧"), ("headphones", "Headphones", "🎧"),
    ("speaker", "Speakers", "🔊"), ("watch", "Watches", "⌚"), ("fitness", "Fitness bands", "💪"),
    ("tracker", "Trackers", "📍"), ("computer", "Computers", "💻"), ("tablet", "Tablets", "📲"),
    ("tv", "TVs & streamers", "📺"), ("gaming", "Game gear", "🎮"), ("input", "Keyboards & mice", "⌨"),
    ("car", "Cars", "🚗"), ("health", "Health gadgets", "🩺"), ("smart", "Smart home", "💡"), ("other", "Everything else", "📡")]
ONE = {"phone": "phone", "earbuds": "earbuds or headset", "headphones": "headphones", "speaker": "speaker", "watch": "watch",
       "fitness": "fitness band", "computer": "computer", "tablet": "tablet", "tv": "TV or streamer", "gaming": "game gear",
       "input": "keyboard, mouse or remote", "car": "car", "health": "health gadget"}
KIND_NAME = {k: n for k, n, _ in KINDS}
KIND_EMOJI = {k: e for k, _, e in KINDS}

COMPANIES = {0x004C: "Apple", 0x0006: "Microsoft", 0x0075: "Samsung", 0x00E0: "Google", 0x012D: "Sony",
             0x009E: "Bose", 0x0057: "Harman (JBL)", 0x0087: "Garmin", 0x027D: "Huawei", 0x038F: "Xiaomi",
             0x0171: "Amazon", 0x0157: "Huami (Amazfit)", 0x000F: "Broadcom", 0x0059: "Nordic",
             0x02E5: "Espressif", 0x0131: "Cypress", 0x0002: "Intel", 0x001D: "Qualcomm", 0x0499: "Ruuvi"}

# Apple proximity-pairing model byte (data[3], with data[4] == 0x20)
APPLE_MODELS = {0x02: "AirPods (1st gen)", 0x0F: "AirPods (2nd gen)", 0x13: "AirPods (3rd gen)",
                0x0E: "AirPods Pro", 0x14: "AirPods Pro 2", 0x24: "AirPods Pro 2 (USB-C)",
                0x0A: "AirPods Max", 0x1F: "AirPods Max (USB-C)", 0x19: "AirPods 4", 0x1B: "AirPods 4 (ANC)",
                0x03: "Powerbeats3", 0x05: "BeatsX", 0x06: "Beats Solo3", 0x09: "Beats Studio3",
                0x0B: "Powerbeats Pro", 0x0C: "Beats Solo Pro", 0x0D: "Powerbeats", 0x10: "Beats Flex",
                0x11: "Beats Studio Buds", 0x12: "Beats Fit Pro", 0x16: "Beats Studio Buds+",
                0x17: "Beats Studio Pro", 0x1D: "Powerbeats Pro 2"}
APPLE_SINGLE = {0x0A, 0x1F, 0x06, 0x09, 0x0C, 0x17, 0x05, 0x10, 0x03, 0x0D}   # one battery (headphones / neckband)
APPLE_OVER_EAR = {0x0A, 0x1F, 0x06, 0x09, 0x0C, 0x17}

NAME_RULES = [  # (regex on the name, kind) first match wins
    (r"airpods max|wh-1000|wh-ch|qc ?(35|45|ultra) headphones|accentum|momentum [34]|studio ?3|solo ?3|"
     r"solo pro|studio pro|headphone|over-?ear|\bh9\d0n|tune \d{3}bt|live \d{3}bt", "headphones"),
    (r"buds|airpods|pods|earbud|wf-|tws|earfun|soundcore (liberty|life|space a)|jabra elite|qc ?earbuds|"
     r"ultra open|beats (fit|flex|studio buds)|powerbeats|pixel buds|nothing ear|\bear ?\(", "earbuds"),
    (r"jbl (flip|charge|go|clip|xtreme|boombox|partybox)|soundlink|boom ?\d|megaboom|wonderboom|"
     r"srs-|soundcore (motion|flare)|speaker|echo|homepod|sonos|soundbar|bar \d|\bbeam\b", "speaker"),
    (r"watch|gear s\d|fenix|forerunner|venu|vivoactive|instinct|amazfit (gtr|gts|bip|balance|active)|"
     r"versa|sense|ticwatch|\bgt ?\d\b", "watch"),
    (r"fitbit|charge ?\d|inspire|luxe|mi ?band|smart ?band|band \d|whoop|oura|polar|\bhr\b|wahoo", "fitness"),
    (r"airtag|smarttag|\btile\b|chipolo|tracker|pebblebee|nut ?find", "tracker"),
    (r"\[tv\]|\btv\b|bravia|roku|fire ?tv|firestick|chromecast|google tv|apple tv|shield|vizio|"
     r"lg webos|\[av\]", "tv"),
    (r"iphone|galaxy (s|a|z|note)\d|galaxy z|pixel \d|oneplus|moto|motorola|redmi|poco|xperia|"
     r"\bphone\b|nokia|realme|oppo|vivo", "phone"),
    (r"ipad|galaxy tab|\btab \w|tablet|kindle|surface go", "tablet"),
    (r"macbook|imac|mac mini|thinkpad|laptop|desktop|\bpc\b|surface (pro|laptop|book)|"
     r"chromebook|-pc\b|^desktop-|^laptop-", "computer"),
    (r"controller|dualshock|dualsense|wireless controller|xbox|joy-con|pro controller|8bitdo|gamepad|"
     r"switch|playstation|ps[45]", "gaming"),
    (r"keyboard|keys|mouse|mx (master|anywhere|keys)|trackpad|magic (mouse|keyboard)|logi|k\d{3}", "input"),
    (r"\bcar\b|carplay|uconnect|sync|my ?car|toyota|honda|hyundai|kia|ford|chevy|chevrolet|nissan|"
     r"subaru|tesla|\bvw\b|volkswagen|bmw|audi|mazda|jeep|\bram\b|\bgmc|lexus|acura|infiniti|mbux|bluelink|"
     r"hands-?free", "car"),
    (r"scale|thermometer|blood|glucose|oximeter|bp ?monitor|toothbrush|sonicare|oral-?b|hearing", "health"),
]


NAME_MAKERS = [(r"galaxy|\[tv\] samsung|samsung", "Samsung"), (r"\bjbl\b", "JBL"), (r"fitbit|charge \d|versa|inspire",
               "Fitbit"), (r"pixel", "Google"), (r"^wh-|^wf-|^srs-|xperia|bravia", "Sony"), (r"bose|soundlink|qc ",
               "Bose"), (r"garmin|fenix|forerunner|venu|vivoactive|instinct", "Garmin"), (r"amazfit", "Amazfit"),
              (r"accentum|momentum|sennheiser", "Sennheiser"), (r"soundcore|anker", "Anker"), (r"jabra", "Jabra"),
              (r"beats|powerbeats", "Apple (Beats)"), (r"oneplus", "OnePlus"), (r"\btile\b", "Tile"),
              (r"xbox|surface", "Microsoft"), (r"roku", "Roku"), (r"echo|fire ?tv|kindle", "Amazon"),
              (r"nothing", "Nothing"), (r"dualshock|dualsense|wireless controller|playstation", "Sony")]


# ---------------------------------------------------------------- tables
def cod_kind(cod):
    """Classic Bluetooth Class of Device → kind."""
    if not cod:
        return None
    major = (cod >> 8) & 0x1F
    minor = (cod >> 2) & 0x3F
    if major == 1:
        return "tablet" if minor == 7 else "computer"
    if major == 2:
        return "phone"
    if major == 4:
        if minor == 1:   # "wearable headset": most true-wireless earbuds say this
            return "earbuds"
        if minor == 2:   # hands-free
            return "headphones"
        if minor == 6:
            return "headphones"
        if minor in (5, 7, 10):
            return "speaker"
        if minor == 8:
            return "car"
        if minor in (9, 14, 15):
            return "tv"
        if minor == 18:
            return "gaming"
        return "other"
    if major == 5:
        sub = minor & 0x0F
        return "gaming" if sub in (1, 2) else "input"
    if major == 7:
        return "watch" if (minor & 0x3F) == 1 else "other"
    if major == 9:
        return "health"
    return None


def appearance_kind(a):
    """BLE GAP Appearance → kind."""
    if not a:
        return None
    cat = a >> 6
    sub = a & 0x3F
    table = {1: "phone", 2: "computer", 3: "watch", 5: "tv", 6: "tv", 7: "other", 8: "tracker", 9: "tracker",
             10: "speaker", 12: "health", 13: "fitness", 14: "health", 16: "health", 17: "fitness",
             18: "fitness", 49: "health", 52: "health", 40: "health", 42: "gaming", 33: "speaker"}
    if cat == 15:  # HID
        return "gaming" if sub in (3, 4) else "input"
    if cat == 37:  # wearable audio
        return "earbuds" if sub in (1, 4) else "headphones"
    if cat == 2 and sub in (7,):
        return "tablet"
    return table.get(cat)


def icon_kind(icon):
    """BlueZ's own guess (the Icon property)."""
    return {"phone": "phone", "audio-headset": "headphones", "audio-headphones": "headphones",
            "audio-card": "speaker", "computer": "computer", "input-gaming": "gaming", "input-keyboard": "input",
            "input-mouse": "input", "input-tablet": "input", "video-display": "tv", "multimedia-player": "speaker",
            "camera-video": "other"}.get(icon or "")


# ---------------------------------------------------------------- decoders
def _lvl(n):
    return n * 10 if 0 <= n <= 10 else None


def apple(data):
    """Walk Apple's Continuity TLVs. Returns a dict of what we learned (may be empty)."""
    out = {}
    i = 0
    while i + 2 <= len(data):
        t, ln = data[i], data[i + 1]
        body = data[i + 2:i + 2 + ln]
        if t == 0x07 and len(body) >= 6 and body[0] == 0x01 and body[2] == 0x20:
            model = body[1]
            st, pods, chg_case = body[3], body[4], body[5]
            left_talks = bool(st & 0x20)
            cur, other = pods & 0x0F, (pods >> 4) & 0x0F
            chg, case = (chg_case >> 4) & 0x0F, chg_case & 0x0F
            name = APPLE_MODELS.get(model, "AirPods / Beats")
            out.update(kind="headphones" if model in APPLE_OVER_EAR else "earbuds", model=name, maker="Apple")
            if model in APPLE_SINGLE:
                v = _lvl(cur) if cur else _lvl(other)
                if v is not None:
                    out["battery"] = [("Battery", v, bool(chg & 0x01))]
            else:
                lv, rv = (_lvl(cur), _lvl(other)) if left_talks else (_lvl(other), _lvl(cur))
                lc = bool(chg & (0x01 if left_talks else 0x02))
                rc = bool(chg & (0x02 if left_talks else 0x01))
                bat = []
                if lv is not None:
                    bat.append(("Left", lv, lc))
                if rv is not None:
                    bat.append(("Right", rv, rc))
                if _lvl(case) is not None:
                    bat.append(("Case", _lvl(case), bool(chg & 0x04)))
                out["battery"] = bat
                l_ear = bool(st & (0x02 if left_talks else 0x08))
                r_ear = bool(st & (0x08 if left_talks else 0x02))
                out["in_ear"] = {"Left": l_ear and not lc, "Right": r_ear and not rc}
        elif t == 0x12 and len(body) >= 1:
            st = body[0]
            dev = {0x10: "AirTag", 0x20: "Find My tracker", 0x30: "AirPods (Find My)"}.get(st & 0x30, "Apple device")
            out.setdefault("kind", "tracker" if dev != "Apple device" else "other")
            out.setdefault("model", dev)
            out["maker"] = "Apple"
            out["tracker"] = {"battery": ["Full", "Medium", "Low", "Very low"][(st >> 6) & 0x03],
                              "away": ln >= 0x19}  # the long form = separated from its owner
        elif t == 0x10 and "kind" not in out:
            out.update(kind="phone", model="iPhone / iPad / Mac / Watch", maker="Apple", apple_nearby=True)
        elif t == 0x0D and "kind" not in out:
            out.update(kind="phone", model="iPhone (hotspot)", maker="Apple")
        elif t == 0x09 and "kind" not in out:
            out.update(kind="tv", model="AirPlay device", maker="Apple")
        elif t == 0x0B and "kind" not in out:
            out.update(kind="watch", model="Apple Watch", maker="Apple")
        i += 2 + ln
    return out


def fastpair(sd):
    """Google Fast Pair service data. Returns {'battery': [...]} when it carries battery levels."""
    if len(sd) == 3:
        return {"fastpair": "pairing", "model_id": sd.hex()}
    out = {"fastpair": "in use"}
    i = 1  # flags byte
    while i < len(sd):
        ln, t = sd[i] >> 4, sd[i] & 0x0F
        i += 1
        if t in (3, 4) and ln == 3 and i + 3 <= len(sd):
            bat = []
            for part, b in zip(("Left", "Right", "Case"), sd[i:i + 3]):
                v = b & 0x7F
                if v != 0x7F and v <= 100:
                    bat.append((part, v, bool(b & 0x80)))
            if bat:
                out["battery"] = bat
                out["case_open"] = t == 3
        i += ln
    return out


def microsoft(data):
    if len(data) >= 2 and data[0] == 0x01:
        dt = data[1] & 0x1F
        kind, model = {1: ("gaming", "Xbox One"), 6: ("phone", "iPhone"), 7: ("tablet", "iPad"),
                       8: ("phone", "Android phone"), 9: ("computer", "Windows PC"), 11: ("phone", "Windows phone"),
                       12: ("computer", "Linux PC"), 13: ("other", "Windows IoT"), 14: ("tv", "Surface Hub"),
                       15: ("computer", "Windows laptop"), 16: ("tablet", "Windows tablet")}.get(dt, ("computer", "Windows device"))
        return {"kind": kind, "model": model, "maker": "Microsoft"}
    if len(data) >= 1 and data[0] == 0x03:
        return {"kind": "input", "model": "Swift Pair accessory", "maker": "Microsoft"}
    return {}


def name_kind(name):
    n = (name or "").lower()
    if not n:
        return None
    for rx, kind in NAME_RULES:
        if re.search(rx, n):
            return kind
    return None


def _bytes(v):
    try:
        return bytes(v)
    except (TypeError, ValueError):
        return b""


def identify(d):
    """d: a raw BlueZ Device1 dict (+ 'Battery' from Battery1). Returns a profile dict:
    kind, model, maker, battery [(part, %, charging)], in_ear, tracker, fastpair, how (what gave it away)."""
    name = d.get("Name") or ""
    mfg = {int(k): _bytes(v) for k, v in (d.get("ManufacturerData") or {}).items()}
    sd = {str(k).lower(): _bytes(v) for k, v in (d.get("ServiceData") or {}).items()}
    uuids = [u.lower() for u in d.get("UUIDs") or []]
    p = {"kind": None, "model": "", "maker": "", "battery": [], "how": ""}

    if 0x004C in mfg:
        a = apple(mfg[0x004C])
        p.update({k: v for k, v in a.items() if v is not None})
        p["how"] = "Apple broadcast"
    if 0x0006 in mfg and not p["kind"]:
        p.update(microsoft(mfg[0x0006]))
        p["how"] = p["how"] or "Microsoft broadcast"
    if FASTPAIR in sd:
        f = fastpair(sd[FASTPAIR])
        p["fastpair"] = f.get("fastpair")
        if f.get("battery"):
            p["battery"] = f["battery"]
            p["case_open"] = f.get("case_open")
        p["how"] = p["how"] or "Google Fast Pair"
    if SMARTTAG in sd:
        p.update(kind="tracker", model="Galaxy SmartTag", maker="Samsung", how="SmartTag broadcast")
        p.setdefault("tracker", {})
    elif any(u in uuids or u in sd for u in TILE):
        p.update(kind="tracker", model="Tile", maker="Tile", how="Tile broadcast")
        p.setdefault("tracker", {})
    elif FINDHUB in sd and sd[FINDHUB][:1] in (b"\x40", b"\x41"):
        p.update(kind="tracker", model="Find Hub tracker", how="Google Find Hub broadcast")
        p.setdefault("tracker", {})

    by_name = name_kind(name)
    says = appearance_kind(d.get("Appearance")) or cod_kind(d.get("Class"))  # the device's own word for what it is
    guesses = [(by_name, "its name"), (appearance_kind(d.get("Appearance")), "its appearance code"),
               (cod_kind(d.get("Class")), "its device class"), (icon_kind(d.get("Icon")), "BlueZ")]
    if not p["kind"] or (p["kind"] == "other" and by_name):
        for k, how in guesses:
            if k:
                p["kind"], p["how"] = k, p["how"] or how
                break
    if p.get("fastpair") and not p["kind"]:
        p["kind"] = "earbuds" if p.get("battery") and len(p["battery"]) > 1 else "headphones"
    if HEART_RATE in uuids and not p["kind"]:
        p["kind"] = "fitness"
    if not name and not p["model"] and p.get("fastpair") != "pairing":  # no name: go by who made it and what it offers
        kind, model, maker = broadcast.guess(d)
        if model:
            p["model"], p["maker"], p["how"] = model, p["maker"] or maker, p["how"] or "what it broadcasts"
            p["kind"] = p["kind"] if p["kind"] not in (None, "other") else kind or p["kind"]
    p["kind"] = p["kind"] or "other"

    if not p["maker"]:
        for rx, mk in NAME_MAKERS:
            if re.search(rx, name.lower()):
                p["maker"] = mk
                break
    if not p["maker"]:
        for cid in mfg:
            if cid in COMPANIES:
                p["maker"] = COMPANIES[cid]
                break
    if not p["model"] and not name and p.get("fastpair") == "pairing":
        p["model"] = "Fast Pair headphones (pairing mode)"
    if not p["model"]:
        p["model"] = name or (p["maker"] + " device" if p["maker"] else "Unnamed device")
    if not name and says in ONE and p["model"] in ("Unnamed device", p["maker"] + " device") and p["maker"] != "Apple":
        p["model"] = f"{p['maker']} {ONE[says]}".strip()  # "Samsung TV or streamer" beats "Samsung device"
        p["model"] = p["model"][:1].upper() + p["model"][1:]
    elif name and name.lower() not in p["model"].lower() and p["maker"] != "Apple":
        p["model"] = name
    if p["maker"] == "Apple" and name and "airpods" in name.lower():
        p["owner_name"] = name  # e.g. "Sam's AirPods" (only shown for your own, which are paired)
    if d.get("Battery") is not None:  # your own paired gear
        p["battery"] = [("Battery", int(d["Battery"]), False)] + [b for b in p["battery"] if b[0] != "Battery"]
    return p


def nearness(rssi):
    if rssi is None:
        return ""
    if rssi >= -55:
        return "right here"
    if rssi >= -68:
        return "a few metres"
    if rssi >= -80:
        return "nearby"
    return "far off"


def fingerprint(p, d):
    """Rotating-address devices (AirPods, trackers) show up under new addresses; this lets the
    list merge copies of the same thing seen within a few seconds."""
    if p.get("maker") == "Apple" and p["kind"] in ("earbuds", "headphones"):
        return ("apple", p["model"], tuple(p.get("battery") or ()))
    return ("mac", (d.get("Address") or "").lower())


def power_supplies(listdir, read):
    """Battery-powered gear plugged into this PC (DS4, wireless mice, …) from /sys/class/power_supply."""
    out = []
    for n in listdir("/sys/class/power_supply"):
        base = f"/sys/class/power_supply/{n}"
        if read(f"{base}/scope").strip() != "Device" or read(f"{base}/type").strip() != "Battery":
            continue
        cap = read(f"{base}/capacity").strip()
        if not cap.isdigit():
            continue
        name = read(f"{base}/model_name").strip() or n
        if n.startswith("sony_controller_battery"):
            name = "DualShock 4"
        status = read(f"{base}/status").strip()
        m = re.search(r"([0-9a-f]{2}(?:[_:][0-9a-f]{2}){5})", n.lower())
        out.append({"name": name, "battery": int(cap), "charging": status in ("Charging", "Full"), "via": "USB/BT",
                    "mac": m.group(1).replace("_", ":") if m else ""})
    return out
