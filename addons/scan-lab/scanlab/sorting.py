"""What kind of thing is it? Sorts everything Scan Lab hears into a few groups, and folds copies together (a hotel's
nine access points with one name are one row). Mostly it goes by names and makers, so treat a group as a good guess.
No GTK in here, so it's easy to test."""
import re

GROUPS = [  # id, name, emoji: the order they're shown in. It stays put, so groups don't jump around while you read
    ("flag", "On the watch list", "🚨"),
    ("mine", "Your gear", "⭐"),
    ("tracker", "Trackers", "📍"),
    ("phone", "Phones & computers", "📱"),
    ("audio", "Headphones & speakers", "🎧"),
    ("wear", "Watches & health", "⌚"),
    ("car", "Cars", "🚗"),
    ("tv", "TVs & streamers", "📺"),
    ("game", "Game gear", "🎮"),
    ("smart", "Smart home & printers", "💡"),
    ("open", "Open Wi-Fi", "🔓"),
    ("wifi", "Home & business Wi-Fi", "📶"),
    ("hidden", "Hidden Wi-Fi", "👻"),
    ("other", "Not sure", "❔"),
]
NAMES = {g: n for g, n, _e in GROUPS}

# the Gadgets tab's kinds (app/gadgets.py) → our groups
KIND = {"phone": "phone", "tablet": "phone", "computer": "phone", "input": "phone", "earbuds": "audio",
        "headphones": "audio", "speaker": "audio", "watch": "wear", "fitness": "wear", "health": "wear",
        "tracker": "tracker", "tv": "tv", "gaming": "game", "car": "car", "smart": "smart"}

SMART = (r"\bmelk\b|triones|\belk-|ledble|ihoment|govee|\bhue\b|lifx|switchbot|tuya|smart ?life|\besp[_-]|espressif|"
         r"tasmota|shelly|\bring[ -]|\bblink-|wyze|\bnest\b|ecobee|\barlo\b|\bwemo|kasa|\btapo|irobot|roomba|"
         r"hp-(print|setup)|\bepson|\bcanon|\bbrother|laserjet|officejet|envy photo|printer|^direct-")
WIFI_RULES = [(re.compile(rx, re.I), g) for rx, g in (  # on a network's name; the first match wins
    (r"iphone|ipad|androidap|android ?(ap|hotspot)|galaxy (s|a|z|note|xcover|tab)|pixel[ _]\d|oneplus|\bmoto ?[gez]|"
     r"mifi|jetpack", "phone"),
    (r"\b(toyota|lexus|honda|acura|hyundai|kia|nissan|subaru|ford|fordpass|chevy|chevrolet|gmc|buick|cadillac|bmw|audi|"
     r"mercedes|jeep|uconnect|volkswagen|vw|mazda|volvo|rivian|carplay)\b|^mb hotspot|^wifi hotspot \d{4}$|tesla model",
     "car"),
    (r"roku|bravia|chromecast|fire ?tv|\btv\b|vizio|webos|apple ?tv", "tv"),
    (r"\bxbox|playstation|\bps[45]-|nintendo", "game"),
    (SMART, "smart"))]
MAKER_RULES = [(re.compile(rx, re.I), g) for rx, g in (
    (r"^roku|vizio", "tv"), (r"nintendo|sony interactive", "game"),
    (r"^(toyota|tesla|honda|ford motor|harman/becker|continental auto)", "car"),
    (r"espressif|tuya|^ring\b|^wyze|^sonos|^ecobee|signify|philips lighting|seiko epson|^canon|^brother|hewlett|"
     r"^hp inc|irobot|^blink|^nest labs", "smart"))]
SMART_RE = re.compile(SMART, re.I)
SUFFIX = re.compile(r"[, ]+(inc|llc|ltd|corp|corporation|co|company|gmbh|limited|technologies|electronics)\.?$", re.I)


def is_open(n):
    a = n.get("auth") or ""
    return not re.search(r"WPA|WEP|RSN|SAE|EAP|PSK", a)


def short(maker):
    """'Adtran Inc' → 'Adtran'. A made-up address has no maker to show."""
    if not maker or maker.startswith("("):
        return ""
    for _ in range(3):
        maker = SUFFIX.sub("", maker).strip(" ,.")
    return maker[:1].upper() + maker[1:]


def group(n, flagged=False, mine=False):
    if flagged:
        return "flag"
    if mine:
        return "mine"
    name, maker = n.get("ssid") or "", n.get("maker") or ""
    if n["type"] == "WIFI":
        for rx, g in WIFI_RULES:
            if name and rx.search(name):
                return g
        for rx, g in MAKER_RULES:
            if rx.search(maker):
                return g
        return "hidden" if not name else "open" if is_open(n) else "wifi"
    g = KIND.get((n.get("gadget") or {}).get("kind"))
    if g:
        return g
    return "smart" if SMART_RE.search(name) else next((k for rx, k in MAKER_RULES if rx.search(maker)), "other")


def _split(mac):
    return mac[:15], int(mac[15:17], 16)


def _twin(a, b):
    """Routers also make up an address for an extra network by flipping bits near the front: bc:af:6e:5b:82:57 and
    be:af:6e:7b:82:57. One of them is marked as made up, the maker's part otherwise matches, and so does the end."""
    x, y = (bytes.fromhex(m.replace(":", "")) for m in (a, b))
    return (bool((x[0] ^ y[0]) & 2) and x[1:3] == y[1:3] and x[4:] == y[4:] and bin(x[3] ^ y[3]).count("1") <= 1
            and not (x[0] ^ y[0]) & 1)


def sibling(n, named):
    """A hidden network is often one more signal from a box that also has a named one: same address but for the last
    bit, on the same channel. named = [(first five parts, last part, channel, name)]. Returns that name, or ""."""
    try:
        head, last = _split(n["mac"])
    except ValueError:
        return ""
    near = [(abs(l - last), name) for h, l, ch, name in named
            if h == head and ch == n.get("channel") and 0 < abs(l - last) <= 8]
    if near:
        return min(near)[1]
    return next((name for h, l, ch, name in named if ch == n.get("channel") and _twin(n["mac"], f"{h}{l:02x}")), "")


def named_boxes(rows):
    """What sibling() needs, from [(device, its flag or None)]."""
    out = []
    for n, _f in rows:
        if n["type"] == "WIFI" and n.get("ssid"):
            try:
                out.append((*_split(n["mac"]), n.get("channel"), n["ssid"]))
            except ValueError:
                pass
    return out


def bands(devs):
    """'2.4 GHz ch 6 · 5 GHz ch 48, 153'"""
    by = {}
    for d in devs:
        f, ch = d.get("freq") or 0, d.get("channel")
        if ch:
            by.setdefault("2.4 GHz" if f < 3000 else "5 GHz" if f < 5925 else "6 GHz", set()).add(ch)
    return " · ".join(f"{b} ch {', '.join(str(c) for c in sorted(by[b]))}" for b in sorted(by))


class Sorter:
    """Keeps a little memory between updates: when each thing first showed up, and its signal smoothed out, so rows
    drift into order rather than hopping about on every scan."""
    NEW = 30     # seconds something counts as new
    FORGET = 180

    def __init__(self):
        self.reset()

    def reset(self):
        self.first, self.last, self.level, self.began = {}, {}, {}, None

    def _remember(self, k, n, now):
        if k not in self.last or now - self.last[k] > self.FORGET:
            self.first[k] = now
            self.level.pop(k, None)
        r = n.get("rssi") if n.get("rssi") is not None else -100
        if self.last.get(k) != n["seen"]:  # one step per scan, however often the page redraws
            self.level[k] = r if k not in self.level else self.level[k] * 0.6 + r * 0.4
            self.last[k] = n["seen"]
        return self.level[k]

    def sort(self, rows, mine=(), order="signal", now=0):
        """rows = [(device, its flag or None)] → {group: [row, …]}, each row being one or more devices folded together:
        {key, title, sub, level, devs, new, flag}."""
        if self.began is None and rows:
            self.began = now
        named = named_boxes(rows)
        out = {}
        for n, f in rows:
            lvl = self._remember((n["mac"], n["type"]), n, now)
            g = group(n, bool(f), n["mac"] in mine)
            wifi, gad = n["type"] not in ("BT", "BLE"), n.get("gadget") or {}
            title, box = n.get("ssid") or "", ""
            if f:
                title = f["hits"][0].label
                key = ("flag", n["mac"], n["type"])
            elif n.get("called"):  # you named it, so it gets a row to itself
                title, key = n["called"], ("named", n["mac"], n["type"])
            elif wifi and not title:
                box = sibling(n, named)
                title, key = "Hidden network", ("hidden", box or n["mac"])
            elif wifi:
                key = ("wifi", title)
            else:
                title = title or gad.get("model") or "Unnamed device"
                key = ("bt", title)  # nameless ones share a row too: open it to see what each one sends
            r = out.setdefault(g, {}).setdefault(key, {
                "key": (g, *key), "title": title, "level": -999.0, "devs": [], "first": now, "flag": f, "box": box})
            r["level"] = max(r["level"], lvl)
            r["first"] = min(r["first"], self.first[(n["mac"], n["type"])])
            r["devs"].append(n)
        by = {"new": lambda r: (-r["first"], -r["level"]), "name": lambda r: (r["title"].lower(), -r["level"])}.get(
            order, lambda r: (-round(r["level"] / 3), r["title"].lower()))
        done = {}
        for g, rs in out.items():
            for r in rs.values():
                r["devs"].sort(key=lambda d: (-(d.get("rssi") or -100), d["mac"]))
                r["sub"] = self._sub(r)
                r["new"] = r["first"] - self.began > self.NEW / 2 and now - r["first"] < self.NEW
            done[g] = sorted(rs.values(), key=by)
        return done

    @staticmethod
    def _sub(r):
        devs, n = r["devs"], r["devs"][0]
        maker = short(n.get("maker") or "") or (n.get("gadget") or {}).get("maker") or ""
        if n["type"] in ("BT", "BLE"):
            bits = ["Bluetooth", f"{len(devs)} of them" if len(devs) > 1 else "",
                    "gives almost nothing away" if r["title"] == "Unnamed device" else ""]
        else:
            bits = [f"looks like the same box as {r['box']}" if r["box"] else "",
                    f"{len(devs)} signals" if len(devs) > 1 else "", bands(devs)]
        if r["flag"] or n.get("called"):
            bits = [f"\"{n['ssid']}\"" if n.get("ssid") else ""] + bits
        return " · ".join(b for b in bits + [maker] if b)


def summary(rows, most=4):
    """'ESAconnect, GWOZE and 3 more': what a closed group says about itself."""
    names = list(dict.fromkeys(r["title"] for r in rows))
    if len(names) <= most:
        return ", ".join(names)
    return f"{', '.join(names[:most])} and {len(names) - most} more"
