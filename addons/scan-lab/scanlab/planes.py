"""Planes around you, from the free community ADS-B feeds (adsb.fi, then adsb.lol). No key, no account.

Every plane that flies near a US airport broadcasts its position; volunteers' receivers pass it on. The police
list (FAA and Transport Canada registries) and the circling check are ported from RF Sentinel
(github.com/CIS-C0/RFSentinel, GPL-3.0). No GTK in here, so it's easy to test.
"""
import json
import math
import os
import re
import time
import urllib.error
import urllib.request

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
UA = "JaysTechStation-ScanLab/1.0 (+https://github.com/EagerGoose32/Jays-tech-station)"
FEEDS = [  # both answer in the same format; adsb.fi also knows owners and full type names
    ("adsb.fi", "https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{nm}"),
    ("adsb.lol", "https://api.adsb.lol/v2/point/{lat}/{lon}/{nm}"),
]
MILE = 1609.344
BOX, SLACK = 0.25, 13  # the feeds are asked about the middle of a box this many degrees wide; you're within this many miles

KINDS = {  # id: (name, emoji, colour on the map)
    "police": ("Police", "🚨", "#ff5a5f"),
    "gov": ("Government", "🏛", "#ff9f5a"),
    "military": ("Military", "🪖", "#ffcf6e"),
    "heli": ("Helicopter", "🚁", "#b48cff"),
    "airline": ("Airliner", "✈", "#5aa9ff"),
    "jet": ("Private jet", "🛩", "#4fd1e8"),
    "small": ("Small plane", "🛩", "#7ee0a1"),
    "other": ("Aircraft", "✈", "#a79fab"),
}

LE_OWNER = re.compile(
    r"\bPOLICE\b|\bSHERIFF|HIGHWAY PATROL|STATE PATROL|STATE TROOPER|PUBLIC SAFETY|CONSTABULARY|MARSHALS? SERVICE|"
    r"CUSTOMS (AND|&) BORDER|BORDER (PROTECTION|PATROL|SERVICES)|HOMELAND SECURITY|FEDERAL BUREAU OF INVESTIGATION|"
    r"DRUG ENFORCEMENT|LAW ENFORCEMENT", re.I)
GOV_OWNER = re.compile(
    r"\bGOVERNMENT\b|\bDEPARTMENT OF\b|\bDEPT OF\b|^STATE OF |\bCOMMONWEALTH OF\b|\bCOUNTY OF\b|^CITY OF |"
    r"NATIONAL GUARD|COAST GUARD|FEDERAL AVIATION ADMINISTRATION|NATIONAL AERONAUTICS|\bCITY COUNCIL\b|"
    r"^(?!.*\b(LLC|INC|CORP|CLUB|AVIATION|FLYING|FLYERS|LINE)\b).*\bCOUNTY( [A-Z]+)?$", re.I)

# callsign prefix → who flies it, and whether it's an airline or a private-jet company
OPERATORS = {
    "AAL": ("American Airlines", "airline"), "UAL": ("United Airlines", "airline"), "DAL": ("Delta Air Lines", "airline"),
    "JBU": ("JetBlue", "airline"), "SWA": ("Southwest", "airline"), "FFT": ("Frontier", "airline"),
    "ASA": ("Alaska Airlines", "airline"), "RPA": ("Republic Airways", "airline"), "SKW": ("SkyWest", "airline"),
    "EDV": ("Endeavor Air (Delta Connection)", "airline"), "JIA": ("PSA Airlines (American Eagle)", "airline"),
    "ENY": ("Envoy Air (American Eagle)", "airline"), "PDT": ("Piedmont (American Eagle)", "airline"),
    "GJS": ("GoJet (United Express)", "airline"), "ACA": ("Air Canada", "airline"), "BAW": ("British Airways", "airline"),
    "DLH": ("Lufthansa", "airline"), "AFR": ("Air France", "airline"), "KLM": ("KLM", "airline"),
    "UAE": ("Emirates", "airline"), "VIR": ("Virgin Atlantic", "airline"), "FDX": ("FedEx", "airline"),
    "UPS": ("UPS", "airline"), "EJA": ("NetJets", "jet"), "LXJ": ("Flexjet", "jet"), "JTZ": ("Nicholas Air", "jet"),
    "WUP": ("Wheels Up", "jet"),
}
AIRLINER_TYPE = re.compile(r"^(A(19|20|21|2[0-9]N|3[0-9])|A3[0-9]{2}|B(37|38|39|7)[0-9A-Z]|B7[0-9]{2}|BCS[13]|CRJ|"
                           r"E(135|145|45X|170|175|75[LS]|190|195|290|295)|AT[47]|DH8|MD(8|9|1)|A[34][0-9]{2})")
JET_TYPE = re.compile(r"^(C(25[0-9ABCM]|5[0-9]{2}|56X|68[0A]|700|750|510)|LJ|GL(F|5|6|7|EX)|G(150|280|A[5-8])|CL(30|35|60)|"
                      r"E(50|55|545|550|35L)|F(2TH|900|A[5-8]|A7X|A8X|A50|A20|A10)|H25|HDJT|PRM1|BE40|ASTR|GALX|PC24|SF50|EA50)")
HELI_TYPE = re.compile(r"^(H(60|64|47|500|125|130|135|145|160|175)|EC|AS(3|5|6)|A(109|119|139|169|189)|B(06|105|407|412|"
                       r"427|429|430|505|212|222|230)|R(22|44|66)|S(76|92|61|64)|BK17|MD(52|60)|UH|CH(47|53)|EN(28|48)|G2CA)")


# ---------------------------------------------------------------- where things are
def metres(a_lat, a_lon, b_lat, b_lon):
    la1, lo1, la2, lo2 = map(math.radians, (a_lat, a_lon, b_lat, b_lon))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371000 * 2 * math.asin(min(1.0, math.sqrt(h)))


def bearing(a_lat, a_lon, b_lat, b_lon):
    la1, la2, dlo = math.radians(a_lat), math.radians(b_lat), math.radians(b_lon - a_lon)
    return math.degrees(math.atan2(math.sin(dlo) * math.cos(la2), math.cos(la1) * math.sin(la2) -
                                   math.sin(la1) * math.cos(la2) * math.cos(dlo))) % 360


def compass(deg):
    return ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][int((deg + 22.5) // 45) % 8]


# ---------------------------------------------------------------- the feeds
def urls(lat, lon, miles):
    """The feeds don't get your spot, only the middle of the box (about 15 miles wide) you're in, and a circle wide enough
    to cover you anywhere in it. The circle is always the same size for a given range: if it shrank when you're near the
    middle, that would give you away. parse() then measures from where you really are."""
    nm = max(1, min(250, math.ceil((miles + SLACK) / 1.15078)))
    la, lo = (max(-hi, min(hi, round(v / BOX) * BOX)) for v, hi in ((lat, 90), (lon, 180)))
    return [(n, u.format(lat=f"{la:.2f}", lon=f"{lo:.2f}", nm=nm)) for n, u in FEEDS]


def fetch(lat, lon, miles, opener, timeout=12):
    """opener(request, timeout) does the asking (the app's privacy gate). → (raw aircraft list, feed name). Raises OSError with a readable message if neither feed answers."""
    errs = []
    for name, url in urls(lat, lon, miles):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with opener(req, timeout) as r:
                d = json.load(r)
            rows = d.get("ac") if isinstance(d.get("ac"), list) else d.get("aircraft")
            if isinstance(rows, list):
                return rows, name
            errs.append(f"{name}: unexpected answer")
        except urllib.error.HTTPError as e:
            errs.append(f"{name}: " + (
                "asked us to slow down" if e.code == 429 else "didn't accept your position (error 400)" if e.code == 400
                else f"error {e.code}"))
        except (OSError, ValueError) as e:
            errs.append(f"{name}: {getattr(e, 'reason', e)}")
    raise OSError("; ".join(errs))


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _txt(v):
    return v.strip() if isinstance(v, str) else ""


_police = None


def police_list():
    global _police
    if _police is None:
        _police = {}
        try:
            with open(os.path.join(DATA, "law_enforcement.tsv"), encoding="utf-8") as f:
                for line in f:
                    p = line.rstrip("\n").split("\t")
                    if len(p) >= 3 and not line.startswith("#"):
                        _police[p[0].lower()] = (p[1], p[2], p[3] if len(p) > 3 else "")
        except OSError as e:
            print("scan-lab: police aircraft list:", e)
    return _police


def nice(s):
    """'STATE OF NEW JERSEY' → 'State of New Jersey' (short codes and initials stay as they are)."""
    small = {"of", "and", "the", "for"}
    keep = {"LLC", "US", "USA", "FBI", "DEA", "CBP", "DPS", "NASA", "FAA", "II", "III", "LP", "NYC", "NJ", "NY", "PA"}
    out = []
    for i, w in enumerate(s.split()):
        if w.strip(",.") in keep or any(c.isdigit() for c in w):
            out.append(w)
        elif w.lower() in small and i:
            out.append(w.lower())
        else:
            out.append(w[:1].upper() + w[1:].lower())
    return " ".join(out)


def classify(typ, cat, call, owner, listed, military):
    if listed or LE_OWNER.search(owner):
        return "police"
    if GOV_OWNER.search(owner):
        return "gov"
    if military:
        return "military"
    if cat == "A7" or HELI_TYPE.match(typ):
        return "heli"
    m = re.match(r"^([A-Z]{3})\d", call)
    if m and m.group(1) in OPERATORS:
        return OPERATORS[m.group(1)][1]
    if JET_TYPE.match(typ):
        return "jet"
    if AIRLINER_TYPE.match(typ) or cat in ("A3", "A4", "A5"):
        return "airline"
    return "small" if cat in ("A1", "B1") or typ else "other"


def parse(rows, lat, lon):
    """Feed rows → our planes, nearest first."""
    out = []
    for a in rows:
        if not isinstance(a, dict):
            continue
        la, lo, hx = _num(a.get("lat")), _num(a.get("lon")), _txt(a.get("hex")).lower().lstrip("~")
        if la is None or lo is None or not hx or _txt(a.get("category")).startswith("C"):
            continue  # no position, or an airport truck (they broadcast too)
        call, reg, typ = _txt(a.get("flight")).upper(), _txt(a.get("r")), _txt(a.get("t")).upper()
        if typ in ("TWR", "GND"):
            continue
        ground = a.get("alt_baro") == "ground"
        alt = 0.0 if ground else (_num(a.get("alt_baro")) if _num(a.get("alt_baro")) is not None else _num(a.get("alt_geom")))
        listed = police_list().get(hx)
        owner = listed[1] if listed else _txt(a.get("ownOp"))
        op = OPERATORS.get(call[:3]) if re.match(r"^[A-Z]{3}\d", call) else None
        flags = a.get("dbFlags") if isinstance(a.get("dbFlags"), int) else 0
        d = metres(lat, lon, la, lo)
        out.append({
            "hex": hx, "call": call or reg or hx.upper(), "reg": reg or (listed[0] if listed else ""),
            "type": _txt(a.get("desc")) or (listed[2] if listed else "") or typ, "code": typ,
            "owner": nice(owner) if owner else (op[0] if op else ""), "operator": op[0] if op else "",
            "lat": la, "lon": lo, "alt": alt, "ground": ground, "kt": _num(a.get("gs")), "track": _num(a.get("track")),
            "climb": _num(a.get("baro_rate")) or 0.0, "miles": d / MILE, "dir": compass(bearing(lat, lon, la, lo)),
            "kind": classify(typ, _txt(a.get("category")), call, owner, listed, bool(flags & 1)),
            "listed": bool(listed), "circling": False,
        })
    out.sort(key=lambda p: p["miles"])
    return out


# ---------------------------------------------------------------- circling
class Loiter:
    """Spots planes going round and round: in the last 12 minutes, at least 1½ full turns while staying within
    4 km of the middle, below 8,000 ft and slower than 180 kt. Police and news do it. So do student pilots."""
    WINDOW, GAP = 12 * 60, 5

    def __init__(self):
        self.tracks = {}

    def update(self, p, now=None):
        now = now or time.time()
        q = self.tracks.setdefault(p["hex"], [])
        flying = not p["ground"] and (p["alt"] is None or p["alt"] > 0) and (p["kt"] is None or p["kt"] >= 30)
        moved = not q or (now - q[-1][0] >= self.GAP and (q[-1][1], q[-1][2]) != (p["lat"], p["lon"]))
        if flying and moved and p["track"] is not None:
            q.append((now, p["lat"], p["lon"], p["track"]))
        while q and now - q[0][0] > self.WINDOW:
            q.pop(0)
        if not flying or len(q) < 6 or now - q[0][0] < 5 * 60 or (p["alt"] or 0) > 8000 or (p["kt"] or 0) > 180:
            return False
        turned = sum(_wrap(b[3] - a[3]) for a, b in zip(q, q[1:]))
        c_la, c_lo = sum(f[1] for f in q) / len(q), sum(f[2] for f in q) / len(q)
        dist = [metres(c_la, c_lo, f[1], f[2]) for f in q]
        if max(dist) > 4000 or sum(dist) / len(dist) < 150:
            return False
        # the heading alone can lie (hovering, taxiing): the positions must go around the middle too
        b = [bearing(c_la, c_lo, f[1], f[2]) for f in q]
        around = sum(_wrap(y - x) for x, y in zip(b, b[1:]))
        return abs(turned) >= 540 and abs(around) >= 360 and turned * around > 0

    def prune(self, now=None):
        now = now or time.time()
        for k in [k for k, q in self.tracks.items() if not q or now - q[-1][0] > self.WINDOW]:
            del self.tracks[k]


def _wrap(d):
    return (d + 180) % 360 - 180


# ---------------------------------------------------------------- words
def altitude(p):
    if p["ground"]:
        return "on the ground"
    if p["alt"] is None:
        return "?"
    if p["alt"] < 100:  # it's pressure altitude, so close to the ground it can even read below zero
        return "very low"
    arrow = " ↑" if p["climb"] > 300 else (" ↓" if p["climb"] < -300 else "")
    return f"{p['alt']:,.0f} ft{arrow}"


def speed(p):
    return "" if p["kt"] is None else f"{p['kt'] * 1.15078:.0f} mph"


def describe(p):
    """One plain-English line about a plane."""
    bits = [f"{KINDS[p['kind']][1]} {p['call']}"]
    if p["reg"] and p["reg"] != p["call"]:
        bits.append(p["reg"])
    bits += [x for x in (p["type"], p["owner"], f"{p['miles']:.1f} mi {p['dir']} of you", altitude(p), speed(p)) if x]
    if p["circling"]:
        bits.append("going in circles")
    return " · ".join(bits)
