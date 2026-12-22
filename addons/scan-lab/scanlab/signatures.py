"""What is that signal? Flags police, surveillance, tracker and drone gear in the Wi-Fi networks and
Bluetooth devices Tech Station's Wardriving scanner already hears. No GTK in here, so it's easy to test.

The rules, scores and address tables are ported from RF Sentinel (github.com/CIS-C0/RFSentinel, GPL-3.0),
which collected them from public registries and community research. See NOTICE.md.

A flag is a guess with a score, never proof:
  80 and up  strong    the device says what it is, in a way ordinary gadgets don't
  50 to 79   probable  a maker or name that's rarely anything else
  under 50   weak      the same clue shows up on plenty of ordinary gear
"""
import os
import re
import time
from collections import namedtuple

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
STRONG, PROBABLE = 80, 50

Hit = namedtuple("Hit", "cat label score why")

CATS = [  # id, name, emoji, colour on the map, on by default, may pop up a notification
    ("BODY_CAM", "Body cameras", "📹", "#ff5a5f", True, True),
    ("ALPR", "Plate readers", "🚘", "#ff9f5a", True, True),
    ("AUDIO_SENSOR", "Gunshot sensors", "🎙", "#ffcf6e", True, True),
    ("PUBLIC_SAFETY", "Police / EMS gear", "🚓", "#5aa9ff", True, True),
    ("DRONE", "Drones", "🛸", "#b48cff", True, True),
    ("GLASSES", "Camera glasses", "🕶", "#d86ad6", True, False),
    ("TRACKER", "Trackers away from owner", "📍", "#4fd1e8", True, False),
    ("ATTACK", "Wi-Fi attacks", "💥", "#ff5a5f", True, True),
    ("SKIMMER", "Card skimmers", "💳", "#ff7b7f", True, True),
    ("HACKER", "Hacking tools", "🐬", "#7ee0a1", True, False),
    ("PRINTER", "Ticket printers", "🧾", "#a79fab", False, False),
]
CAT = {c[0]: c for c in CATS}
DEFAULT_ON = [c[0] for c in CATS if c[4]]


def strength(score):
    return "strong" if score >= STRONG else ("probable" if score >= PROBABLE else "weak")


# ---------------------------------------------------------------- little helpers
def _b(v):
    try:
        return bytes(v)
    except (TypeError, ValueError):
        return b""


_BASE = "-0000-1000-8000-00805f9b34fb"


def short_uuid(u):
    """'0000fd5a-0000-1000-8000-00805f9b34fb' → 0xFD5A (None for a maker's own 128-bit UUID)."""
    u = str(u).lower()
    if u.endswith(_BASE) and u.startswith("0000"):
        try:
            return int(u[:8], 16)
        except ValueError:
            return None
    return None


def private_mac(mac):
    """A made-up (randomized) address: it says nothing about who built the device."""
    try:
        return bool(int(mac[:2], 16) & 0x02)
    except ValueError:
        return True


_makers = None


def _load_makers():
    global _makers
    _makers = {}
    try:
        with open(os.path.join(DATA, "makers.tsv"), encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\n").split("\t")
                if len(p) == 4 and not line.startswith("#"):
                    _makers[p[0]] = ("PRINTER" if p[1] == "MOBILE_PRINTER" else p[1], p[2], int(p[3]))
    except OSError as e:
        print("scan-lab: makers list:", e)
    return _makers


def maker_hit(mac, name=""):
    """The address block's owner, if they make this kind of gear. Longest (most exact) block wins."""
    m = _makers if _makers is not None else _load_makers()
    h = mac.replace(":", "").lower()
    for n in (9, 7, 6):
        r = m.get(h[:n])
        if r:
            if r[0] == "DRONE" and DJI_HANDHELD.search(name):
                return None  # DJI's pocket cameras, gimbals and mics share its address blocks
            return Hit(r[0], r[1], r[2], "Its address belongs to this maker")
    return None


# ---------------------------------------------------------------- Bluetooth
DJI_HANDHELD = re.compile(r"^(dji ?)?(osmo|om ?\d|rs ?\d|ronin|mic\b|mic ?(mini|\d))", re.I)
FLOCK_GATT = {"e8ccbb38-9532-46a8-9fe5-1814df172e6f", "20c944c1-add2-42d7-a638-967ee9a26ff6"}
HEYCYAN = "7905fff0-b5ce-4e99-a40f-4b1e122d00d0"
RAVEN_MAIN = {0x3100, 0x3200, 0x3300, 0x3400, 0x3500}
AXON_UUIDS = {0xFC81, 0xFE6B, 0xFE6C}
FLIPPER_UUIDS = {0x3081, 0x3082, 0x3083}
ZEBRA_SERIAL = re.compile(r"^[A-Z0-9]{2}[A-Z]{3}\d{9}$")
SKIMMER_NAME = re.compile(r"^(HC-0[356]|RN42|BT04-A)\b", re.I)
IDO_WATCH = re.compile(r"^ID[A-Z]?\d{2,4}[A-Z]?$")


def check_bluetooth(mac, name, raw):
    name = (name or "").strip()
    mfg = {int(k): _b(v) for k, v in (raw.get("ManufacturerData") or {}).items()}
    sd_full = {str(k).lower(): _b(v) for k, v in (raw.get("ServiceData") or {}).items()}
    sd = {short_uuid(k): v for k, v in sd_full.items() if short_uuid(k) is not None}
    uuids = {str(u).lower() for u in raw.get("UUIDs") or []}
    shorts = {short_uuid(u) for u in uuids} - {None}
    known = shorts | set(sd)
    hits = []

    def hit(cat, label, score, why):
        hits.append(Hit(cat, label, score, why))

    # ---- body cameras
    if any(b"BWCDEVICE" in v or b"ECIVEDCWB" in v for v in list(mfg.values()) + list(sd_full.values())):
        hit("BODY_CAM", "Axon body camera", 90, "Its broadcast carries Axon's own \"BWCDEVICE\" tag")
    own = bytes(int(x, 16) for x in mac.split(":")) if re.match(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$", mac) else b""
    cheap_watch = own and mfg.get(0x034D, b"").startswith(own) and (0x0AF0 in known or IDO_WATCH.match(name))
    if 0x034D in mfg and not cheap_watch:
        hit("BODY_CAM", "Axon / TASER equipment", 60, "TASER's company ID: a body camera, holster sensor, TASER or battery")
    if known & AXON_UUIDS:
        hit("BODY_CAM", "Axon / TASER equipment", 60, "Axon's Bluetooth service")
    if "bodyworn remote" in name.lower():
        hit("BODY_CAM", "Utility BodyWorn camera remote", 80, "Its name says so")

    # ---- police and ambulance gear
    if 0x04EC in mfg or known & {0xFD8E, 0xFE04}:
        hit("PUBLIC_SAFETY", "Motorola Solutions gear", 45, "Radio, camera or accessory. Stores, schools and "
                                                           "venues use Motorola radios too")
    if 0x04BC in mfg or 0xFCDA in known:
        hit("PUBLIC_SAFETY", "Dräger device", 35, "Roadside breath and drug testers, but also hospital gear")
    if known & {0xFE22, 0xFE23}:
        hit("PUBLIC_SAFETY", "ZOLL medical device", 40, "Ambulance heart monitors, but also hospitals and wearable ones")
    if 0x0A5F in mfg or 0xFC6E in known:
        hit("PUBLIC_SAFETY", "Stryker medical device", 35, "Ambulance stretchers and heart monitors, and lots of hospital gear")

    # ---- ticket printers
    if known & {0xFE79, 0xFD66}:
        if ZEBRA_SERIAL.match(name):
            hit("PRINTER", "Zebra mobile printer", 65 if name.startswith("XXRB") else 50,
                "The kind patrol cars print e-tickets on. Parking officers and couriers use them too")
        else:
            hit("PRINTER", "Zebra printer", 30, "Mostly shops, warehouses and deliveries")

    # ---- Flock plate readers and gunshot sensors
    xun = mfg.get(0x09C8)
    also = " and it uses the same radio module as Flock's" if xun is not None else ""
    if "fs ext battery" in name.lower():
        hit("ALPR", "Flock Safety camera battery", 80, "Named \"FS Ext Battery\", like Flock's own packs")
    elif re.match(r"^Penguin-\d+$", name) or re.match(r"^FS-[0-9A-Fa-f]+$", name):
        hit("ALPR", "Flock Safety device", 80 if also else 70, "Its name follows Flock's pattern" + also)
    elif xun is not None and (re.match(r"^\d{8,12}$", name) or re.search(rb"TN\d{4,}", xun)):
        hit("ALPR", "Flock Safety battery", 80, "A Flock-style serial number from the radio module Flock uses")
    elif name.lower().startswith("flock") or "pigvision" in name.lower():
        hit("ALPR", "Possible Flock Safety device", 55, "Its name mentions Flock. Anyone can pick a name")
    elif xun is not None:
        hit("ALPR", "Radio module Flock uses", 45, "XUNTONG module: in Flock gear, and in other products")
    if (uuids | set(sd_full)) & FLOCK_GATT:
        hit("ALPR", "Flock Safety device", 80, "Flock's own Bluetooth service")
    if shorts & RAVEN_MAIN:
        hit("AUDIO_SENSOR", "Flock Raven gunshot sensor", 80, "Raven's own Bluetooth services")

    # ---- drones
    if is_remote_id(sd.get(0xFFFA, b"")):
        hit("DRONE", "Drone broadcasting Remote ID", 95, "The ID signal US drones are required to send")

    # ---- trackers, only when they're away from their owner
    if mfg.get(0x004C, b"")[:2] == b"\x12\x19":
        hit("TRACKER", "AirTag or Find My tracker", 70, "It's telling the world it's away from its owner")
    if sd.get(0xFEAA, b"")[:1] == b"\x41":
        hit("TRACKER", "Google Find Hub tracker", 70, "It's telling the world it's away from its owner")
    if len(sd.get(0xFCB2, b"")) >= 2 and not sd[0xFCB2][1] & 1:
        hit("TRACKER", "Location tracker", 70, "It's telling the world it's away from its owner")
    if sd.get(0xFD5A):
        hit("TRACKER", "Samsung SmartTag", 55, "SmartTag broadcast (its owner may be right here)")
    if sd.get(0xFEED) or sd.get(0xFEEC):
        hit("TRACKER", "Tile tracker", 55, "Tile broadcast (its owner may be right here)")
    if 0xFE33 in known:
        hit("TRACKER", "Chipolo tracker", 55, "Chipolo broadcast (its owner may be right here)")

    # ---- camera glasses
    quest = re.search(r"quest|oculus", name, re.I)
    if 0x0D53 in mfg or b"META_RB_GLASS" in mfg.get(0x058E, b""):
        hit("GLASSES", "Ray-Ban / Oakley Meta glasses", 72, "The maker's own ID")
    elif re.search(r"ray-?ban", name, re.I):
        hit("GLASSES", "Ray-Ban Meta glasses", 55, "Its name says so. Names can be changed")
    elif (0x01AB in mfg or known & {0xFEB7, 0xFEB8}) and not quest:
        hit("GLASSES", "Meta hardware", 45, "Could be Ray-Ban Meta glasses, but Quest headsets look the same")
    if 0x03C2 in mfg or 0xFE45 in known:
        hit("GLASSES", "Snap Spectacles", 70, "Snapchat's own ID")
    if 0x060C in mfg:
        hit("GLASSES", "Vuzix AR glasses", 70, "Vuzix's own ID")
    if HEYCYAN in uuids | set(sd_full):
        hit("GLASSES", "Camera smart glasses (HeyCyan)", 68, "The service budget AI glasses use")

    # ---- skimmers and hacking tools
    if SKIMMER_NAME.match(name):
        hit("SKIMMER", "Cheap Bluetooth serial module", 55, "The kind hidden in gas-pump skimmers, and in every "
                                                            "Arduino project ever. Matters at a pump or ATM")
    if known & FLIPPER_UUIDS or 0x0E29 in mfg:
        hit("HACKER", "Flipper Zero", 90, "Flipper's own ID")
    elif name.startswith("Flipper "):
        hit("HACKER", "Flipper Zero", 60, "Its name says so. Owners can change it")

    if raw.get("AddressType") != "random" and not private_mac(mac):
        m = maker_hit(mac, name)
        if m:
            hits.append(m)
    return fuse(hits)


# ---------------------------------------------------------------- Wi-Fi
AXON_FLEET = re.compile(r"^axon[-_ ]?\d{1,6}[-_ ]?5g$", re.I)
VEHICLE_5G = re.compile(r"^\d{2,6}[-_ ]5g$", re.I)
CRADLEPOINT = re.compile(r"^(ibr\d{3,4}[a-z]{0,4}|r1900|r2100)-[0-9a-f]{3}(-5g)?$", re.I)
POLICE_WORDS = {"police", "pd", "sheriff", "trooper", "patrol", "k9"}


def names_police(ssid):
    """A police word standing on its own ("SHERIFF-12", "PD_Unit4"), not buried in another word."""
    if re.search(r"paw[^a-z0-9]*patrol", ssid, re.I):
        return False
    for w in re.split(r"[^a-z0-9]+", ssid.lower()):
        if w in POLICE_WORDS or re.fullmatch(r"pd\d+", w):
            return True
        if any(p != "pd" and p in POLICE_WORDS for p in re.findall(r"[a-z]+|\d+", w)):
            return True
    return False


def check_wifi(mac, ssid):
    ssid = (ssid or "").strip()
    low = ssid.lower()
    hits = []

    def hit(cat, label, score, why):
        hits.append(Hit(cat, label, score, why))

    if low.startswith("flock-") or low.startswith("flock camera"):
        hit("ALPR", "Flock Safety camera", 88 if low.startswith("flock-") else 85, "Flock names its cameras' Wi-Fi like this")
    elif re.search(r"flockos|flocksafety|pigvision|fs ext battery", low) or re.match(r"^Penguin-\d+$", ssid):
        hit("ALPR", "Possible Flock Safety device", 60, "Uses a Flock product name. Anyone can pick a name")

    m = re.match(r"^AB([234])-", ssid, re.I)
    if AXON_FLEET.match(ssid):
        hit("PUBLIC_SAFETY", "Police car network (Axon Fleet)", 80, "Named the way Axon sets up in-car video")
    elif m:
        hit("BODY_CAM", f"Axon Body {m.group(1)} camera (pairing)", 80, "The Wi-Fi these cameras open while pairing")
    elif low.startswith("axon-"):
        hit("BODY_CAM", "Axon device hotspot", 75, "Body cameras and in-car units open an \"AXON-\" network")
    elif VEHICLE_5G.match(ssid):
        hit("PUBLIC_SAFETY", "Possible police car network", 45, "A vehicle number plus \"-5g\" is how Axon Fleet names "
                                                               "them, but it's an easy name to hit by accident")
    elif CRADLEPOINT.match(ssid):
        hit("PUBLIC_SAFETY", "Vehicle router (Cradlepoint)", 40, "In police cars, and in ambulances, buses and work vans")
    elif names_police(ssid):
        hit("PUBLIC_SAFETY", "Network named after police", 45, "Just a name. Could easily be somebody's joke router")
    if low.startswith("expresslrs"):
        hit("DRONE", "FPV drone radio in setup mode", 50, "ExpressLRS's setup Wi-Fi")
    if ssid.startswith("Pineapple_"):
        hit("HACKER", "Wi-Fi Pineapple", 60, "The default name of Hak5's fake-hotspot box. Don't join networks around here")
    elif ssid.startswith("pwned"):
        hit("HACKER", "Wi-Fi deauther", 55, "The default name of a cheap board that kicks people off Wi-Fi")
    if not private_mac(mac):
        mh = maker_hit(mac, ssid)
        if mh:
            hits.append(mh)
    return fuse(hits)


# Wi-Fi modules found in Flock cameras. Ordinary gadgets use the same chips, so these only count together with the
# "any networks here?" call below (RF Sentinel's list, without the blocks known to be all over the place).
FLOCK_MODULES = set((
    "00f48d 040d84 083a88 145afc 14b5cd 1c34f1 24b2b9 385b44 3c9180 4827ea 5800e3 588e81 5c93a2 646e69 "
    "700894 70c94e 744ca1 803049 9035ea 940853 943469 9c2f9d b4e3f9 b81ea4 b83532 c03532 d03957 d8f3bc "
    "e00af6 e04f43 e4aaea e8d0fc ec1bbd f082c0 f46add"
).split())


def check_probe(net):
    """A device calling out for networks, heard in monitor mode."""
    mac = net["mac"].lower()
    if private_mac(mac):
        return []
    hits = []
    if net.get("wildcard") and mac.replace(":", "")[:6] in FLOCK_MODULES:
        if net.get("flock_ie"):
            hits.append(Hit("ALPR", "Flock Safety camera", 75, "It calls out for networks the way Flock cameras do, from a "
                                                               "Wi-Fi module they use"))
        else:
            hits.append(Hit("ALPR", "Possible Flock camera", 60, "It calls out for networks from a Wi-Fi module Flock uses. "
                                                                 "In field tests that caught 11 of 12 cameras, with 2 false alarms"))
    if not hits:  # (the maker list knows Flock's modules too: that would be counting one clue twice)
        m = maker_hit(mac)
        if m:
            hits.append(m)
    return hits


def fuse(hits):
    """Two different clues that agree make each other likelier; one alone stays as it is. Best guess first."""
    hits = sorted(hits, key=lambda h: -h.score)
    if len(hits) < 2 or hits[0].score >= 90:
        return hits
    top = hits[0]
    support = {h.label: h for h in hits[1:] if h.cat == top.cat and h.score >= 30 and h.label != top.label}
    if not support:
        return hits
    miss = 1 - top.score / 100
    for h in support.values():
        miss *= 1 - 0.5 * h.score / 100
    score = max(top.score, min(90, round((1 - miss) * 100)))
    why = top.why + ". Backed up by: " + ", ".join(support)
    return [top._replace(score=score, why=why)] + hits[1:]


def check(net):
    """net: one entry from the Wardriving scanner. Returns [Hit], best first."""
    mac = (net.get("mac") or "").lower()
    if net.get("type") == "WIFI":
        hits = check_wifi(mac, net.get("ssid"))
        if is_remote_id(net.get("rid") or b""):
            hits.insert(0, Hit("DRONE", "Drone broadcasting Remote ID", 95, "The ID signal US drones are required to send"))
        if net.get("pwnagotchi"):
            hits.insert(0, Hit("HACKER", "Pwnagotchi", 90, "A pocket gadget that collects Wi-Fi handshakes, saying hi to others"))
        return hits
    if net.get("type") == "PROBE":
        return check_probe(net)
    if net.get("type") == "ATTACK":
        return [Hit("ATTACK", "Someone's kicking devices off Wi-Fi", 85,
                    f"{net.get('count', 0)} \"get off this network\" messages in 30 seconds, aimed at "
                    + (f"\"{net['ssid']}\"" if net.get("ssid") else "a network nearby")
                    + ". Networks only ever send a few. If yours keeps dropping, this is why")]
    return check_bluetooth(mac, net.get("ssid"), net.get("raw") or {})


# ---------------------------------------------------------------- drone Remote ID (ASTM F3411)
UA_TYPES = ["", "Plane", "Multirotor", "Gyroplane", "VTOL", "Ornithopter", "Glider", "Kite", "Balloon",
            "Captive balloon", "Airship", "Parachute", "Rocket", "Tethered drone", "Ground obstacle", "Other"]


def is_remote_id(sd):
    return len(sd) >= 27 and sd[0] == 0x0D


def _i32(b, o):
    return int.from_bytes(b[o:o + 4], "little", signed=True)


def _pos(b, o):
    la, lo = _i32(b, o) * 1e-7, _i32(b, o + 4) * 1e-7
    if not (la or lo) or not (-90 <= la <= 90 and -180 <= lo <= 180):
        return None  # (0, 0) is how a drone says "no GPS yet"
    return la, lo


def remote_id(sd, info=None):
    """Decode one Remote ID broadcast into info (messages arrive one kind at a time, so keep passing it back)."""
    info = dict(info or {})
    if not is_remote_id(sd):
        return info
    msgs = [sd[2:27]]
    if sd[2] >> 4 == 0xF and len(sd) >= 5 and sd[3] == 25:  # a pack of up to 9 messages
        msgs = [sd[5 + i * 25:30 + i * 25] for i in range(min(sd[4], 9))]
    for m in msgs:
        if len(m) < 25:
            continue
        kind = m[0] >> 4
        if kind == 0:
            uid = m[2:22].split(b"\0")[0].decode("ascii", "replace").strip()
            if uid:
                info["id"] = uid
            ua = m[1] & 0x0F
            if UA_TYPES[ua]:
                info["type"] = UA_TYPES[ua]
        elif kind == 1:
            p = _pos(m, 5)
            if p:
                info["lat"], info["lon"] = p
            height = int.from_bytes(m[17:19], "little")
            if height:
                info["height_ft"] = round((height * 0.5 - 1000) * 3.28084)
            if m[3] != 255:
                ms = m[3] * 0.75 + 63.75 if m[1] & 1 else m[3] * 0.25
                info["mph"] = round(ms * 2.23694)
            info["airborne"] = m[1] >> 4 == 2
    return info


# ---------------------------------------------------------------- keeping track
class Watcher:
    """Everything flagged this session. feed() takes each scan and returns what's worth an alert."""
    HOLD = 120         # seconds a device stays "here now" after it was last heard
    REPEAT = 30 * 60   # don't alert about the same thing again for this long

    def __init__(self):
        self.seen = {}       # mac -> dict
        self.alerted = {}    # mac -> time

    def feed(self, nets, fix=None, skip=(), now=None):
        now = now or time.time()
        fresh = []
        for n in nets:
            mac = n.get("key") or (n.get("mac") or "").lower()  # an attack isn't the network it's aimed at
            if not mac or mac in skip or n.get("mac") in skip:
                continue
            hits = check(n)
            d = self.seen.get(mac)
            if not hits and not d:
                continue
            rssi = n.get("rssi") if n.get("rssi") is not None else -100
            if d is None:
                d = self.seen[mac] = {"mac": mac, "addr": (n.get("mac") or "").lower(), "first": now, "best": -999, "lat": None, "lon": None, "drone": None,
                                      "name": "", "hits": [], "hit_t": 0}
            d["last"], d["rssi"], d["type"] = now, rssi, n.get("type")
            d["name"] = n.get("ssid") or d["name"]
            # some gear only shows its tag now and then: keep the best answer for a while
            if hits and (not d["hits"] or hits[0].score >= d["hits"][0].score or now - d["hit_t"] > self.HOLD):
                d["hits"], d["hit_t"] = hits, now
            if rssi > d["best"]:
                d["best"] = rssi
                if fix:
                    d["lat"], d["lon"] = fix["lat"], fix["lon"]  # where YOU were when it was loudest
            if d["hits"][0].cat == "DRONE":
                sd = {short_uuid(k): _b(v) for k, v in ((n.get("raw") or {}).get("ServiceData") or {}).items()}
                rid = sd.get(0xFFFA) or n.get("rid") or b""
                if is_remote_id(rid):
                    d["drone"] = remote_id(rid, d["drone"])
            fresh.append(d)
        return fresh

    def alerts(self, devices, cats, min_score, now=None):
        """The ones that deserve a notification: a category you want, sure enough, and not already told."""
        now = now or time.time()
        out = []
        for d in devices:
            h = d["hits"][0]
            if h.cat in cats and CAT[h.cat][5] and h.score >= min_score and \
                    now - self.alerted.get(d["mac"], -self.REPEAT) > self.REPEAT - 1:
                self.alerted[d["mac"]] = now
                out.append(d)
        return out

    def here(self, now=None):
        now = now or time.time()
        return [d for d in self.seen.values() if now - d["last"] <= self.HOLD]
