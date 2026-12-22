"""Reads the Wi-Fi management frames the monitor mode engine passes on. No GTK in here, so it's easy to test.

Turns them into the same kind of entries the Wardriving scanner makes (networks), plus the things an ordinary scan
can't hear: a Flock camera's "any networks here?" calls, drones' Wi-Fi Remote ID, and deauth attacks. Other people's
devices are only checked against the rules; which networks they ask for is never kept.

The deauth thresholds and the Flock probe rules are ported from RF Sentinel (github.com/CIS-C0/RFSentinel, GPL-3.0).
"""
import base64
import struct
from collections import deque

AKM = {1: "EAP", 2: "PSK", 3: "FT/EAP", 4: "FT/PSK", 5: "EAP-SHA256", 6: "PSK-SHA256", 8: "SAE", 9: "FT/SAE",
       12: "EAP-SUITE-B-192", 18: "OWE", 24: "SAE-EXT-KEY"}
CIPHER = {2: "TKIP", 4: "CCMP", 8: "GCMP", 9: "GCMP-256", 10: "CCMP-256"}
WFA_FLOCK = bytes.fromhex("506f9a16030103")   # the Wi-Fi Alliance element Flock cameras put in their probes
WPA_OUI, WPS_OUI = bytes.fromhex("0050f201"), bytes.fromhex("0050f204")
REMOTE_ID = bytes.fromhex("fa0bbc0d")


def mac(b):
    return ":".join(f"{x:02x}" for x in b)


def unpack(text):
    return base64.b64decode(text, validate=True)


def elements(b):
    """The (id, data) pieces after a frame's fixed part. Stops at the first one that doesn't fit."""
    out, i = [], 0
    while i + 2 <= len(b) and i + 2 + b[i + 1] <= len(b):
        out.append((b[i], b[i + 2:i + 2 + b[i + 1]]))
        i += 2 + b[i + 1]
    return out


def _suites(d, off, names, oui):
    """A counted list of 4-byte suite ids → (names, next offset)."""
    if off + 2 > len(d):
        return [], len(d)
    n = struct.unpack_from("<H", d, off)[0]
    got = []
    for i in range(min(n, 16)):
        s = d[off + 2 + 4 * i:off + 6 + 4 * i]
        if len(s) == 4 and s[:3] == oui and s[3] in names:
            got.append(names[s[3]])
    return got, off + 2 + 4 * n


def security(d, oui):
    """An RSN (WPA2/3) or old WPA element's body, from the version on → {'akm': [...], 'ciph': [...]}."""
    ciph, off = _suites(d, 6, CIPHER, oui)
    akm, _ = _suites(d, off, AKM, oui)
    return {"akm": akm, "ciph": ciph}


def channel_freq(ch, tuned):
    """A 2.4 GHz network leaks into neighbouring channels, so trust the channel it names over the one we're on."""
    if tuned < 2500 and ch and 1 <= ch <= 14:
        return 2484 if ch == 14 else 2407 + 5 * ch
    return tuned


class Deauth:
    """Floods of "get off this network" frames. Networks send a handful; an attack never stops sending.
    Two ways to call it, because hopping means we only hear part of it: a burst (30 in 5 s, a frame to everybody
    counting double) or a stream (25 in 30 s, spread over at least 3 separate 5 s slices)."""
    WINDOW, REPEAT = 30, 300

    def __init__(self):
        self.nets, self.told = {}, {}

    def frame(self, bssid, everybody, now):
        """Returns the number of frames heard if this is (still) an attack, else 0."""
        if len(self.nets) > 500:
            self.nets = {k: q for k, q in self.nets.items() if q and now - q[-1][0] <= self.WINDOW}
        q = self.nets.setdefault(bssid, deque(maxlen=4000))
        q.append((now, everybody))
        while now - q[0][0] > self.WINDOW:
            q.popleft()
        burst = sum(2 if e else 1 for t, e in q if now - t <= 5) >= 30
        slices = {}
        for t, _e in q:
            slices[int((now - t) // 5)] = slices.get(int((now - t) // 5), 0) + 1
        stream = len(q) >= 25 and sum(1 for n in slices.values() if n >= 4) >= 3
        return len(q) if burst or stream else 0


class Reader:
    """Feed it frames; take() returns what's new since last time."""

    def __init__(self):
        self.aps = {}        # bssid -> entry like the ordinary scanner's
        self.extras = {}     # things only monitor mode hears, by key
        self.names = {}      # bssid -> network name, for naming an attack's target
        self.deauth = Deauth()
        self.frames = 0

    def frame(self, f, freq, dbm, now):
        if len(f) < 24:
            return
        self.frames += 1
        sub, dbm = f[0] >> 4, -90 if dbm is None else dbm
        a1, a2, a3 = f[4:10], f[10:16], f[16:22]
        if sub in (8, 5) and len(f) >= 36:
            self._network(f, a3, freq, dbm)
        elif sub == 4 and not a2[0] & 1:
            self._probe(elements(f[24:]), a2, freq, dbm)
        elif sub in (12, 10) and not f[1] & 0x40 and not a3[0] & 1:  # 0x40: signed ones can't be faked
            n = self.deauth.frame(a3, a1 == b"\xff" * 6, now)
            if n:
                b = mac(a3)
                self._extra("attack-" + b, {"mac": b, "ssid": self.names.get(b, ""), "type": "ATTACK", "rssi": dbm,
                                            "freq": freq, "count": n})

    def _extra(self, key, e):
        old = self.extras.get(key)
        if len(self.extras) < 2000 or old:
            e["key"] = key
            e["rssi"] = max(e["rssi"], old["rssi"]) if old else e["rssi"]
            self.extras[key] = e

    def _network(self, f, bssid, freq, dbm):
        cap = struct.unpack_from("<H", f, 34)[0]
        ssid, ds, rsn, wpa, wps, rid = "", 0, None, None, False, None
        for eid, d in elements(f[36:]):
            if eid == 0 and not ssid and d.strip(b"\0"):
                ssid = d[:32].decode("utf-8", "replace")
            elif eid == 3 and d:
                ds = d[0]
            elif eid == 61 and d and not ds:
                ds = d[0]
            elif eid == 48:
                rsn = security(d, b"\x00\x0f\xac")
            elif eid == 221 and d[:4] == WPA_OUI:
                wpa = security(d[4:], b"\x00\x50\xf2")
            elif eid == 221 and d[:4] == WPS_OUI:
                wps = True
            elif eid == 221 and d[:4] == REMOTE_ID:
                rid = bytes(d[3:])
        m = mac(bssid)
        real = channel_freq(ds, freq)
        old = self.aps.get(m)
        if old:
            ssid, dbm = ssid or old["ssid"], max(dbm, old["rssi"])
        elif len(self.aps) >= 5000:
            return
        self.aps[m] = {"mac": m, "ssid": ssid, "freq": real, "rssi": dbm, "type": "WIFI", "privacy": bool(cap & 0x10),
                       "ibss": bool(cap & 2), "rsn": rsn, "wpa": wpa, "wps": wps, "rid": rid or (old or {}).get("rid"),
                       "pwnagotchi": b"pwnd_tot" in f}
        if ssid and (m in self.names or len(self.names) < 5000):
            self.names[m] = ssid

    def _probe(self, els, who, freq, dbm):
        if who[0] & 2:
            return  # a phone's made-up address: tells us nothing, so don't keep it
        wildcard = any(e == 0 and not d for e, d in els)
        m = mac(who)
        old = self.extras.get("probe-" + m) or {}
        self._extra("probe-" + m, {"mac": m, "ssid": "", "type": "PROBE", "rssi": dbm, "freq": freq,
                                   "wildcard": wildcard or old.get("wildcard", False),
                                   "flock_ie": any(e == 221 and d == WFA_FLOCK for e, d in els) or old.get("flock_ie", False)})

    def take(self):
        """(networks, extras) heard since the last take()."""
        aps, extras = list(self.aps.values()), list(self.extras.values())
        self.aps, self.extras = {}, {}
        return aps, extras
