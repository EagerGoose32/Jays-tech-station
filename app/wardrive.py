"""Wardriving core: Wi-Fi scanning (iw through the root helper, or nmcli), Bluetooth
scanning (BlueZ), GPS (gpsd or the phone over ADB), the local database, and WiGLE
CSV import / export / upload.

Everything here only listens to what networks and devices broadcast anyway; nothing
connects to or touches anyone else's network.
"""
import base64
import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
import socket
import sqlite3
import subprocess
import threading
import time
import urllib.request

from gi.repository import GLib

import broadcast
import places
import privacy
import sysutil as su

DATA_DIR = os.path.join(su.HOME, ".local", "share", "jays-tech-station")
DB_PATH = os.path.join(DATA_DIR, "wardrive.db")
EXPORT_DIR = os.path.join(su.HOME, "Documents", "Wardriving")
OUI_FILES = ["/usr/share/ieee-data/oui.csv", "/usr/share/ieee-data/oui.txt", "/usr/share/misc/oui.txt"]
WIGLE_API = "https://api.wigle.net/api/v2"
FRESH_FIX = 8.0  # seconds: a GPS fix older than this isn't used to place networks
WIFI_FIX_TTL = 120.0  # a Wi-Fi-based position stays usable this long (you're not moving fast at home)
BEACONDB = "https://api.beacondb.net/v1/geolocate"
UA = "JaysTechStation/2.9 (Linux desktop app)"
CSV_HEADER = ("MAC,SSID,AuthMode,FirstSeen,Channel,Frequency,RSSI,CurrentLatitude,CurrentLongitude,"
              "AltitudeMeters,AccuracyMeters,RCOIs,MfgrId,Type")
MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")

SEC_ORDER = ["Open", "OWE", "WEP", "WPA", "WPA2", "WPA2/3", "WPA3", "Enterprise"]
SEC_COLORS = {"Open": "#7ee0a1", "OWE": "#4fd1b0", "WEP": "#ffcf6e", "WPA": "#ff9f5a", "WPA2": "#e5484d",
              "WPA2/3": "#d86ad6", "WPA3": "#b48cff", "Enterprise": "#5aa9ff", "BT": "#4fd1e8", "BLE": "#8aa0b4"}


# ---------------------------------------------------------------- small helpers
def now():
    return time.time()


def my_spot():
    """Your saved spot as {"lat", "lon"}, or None. Older versions could save one from a repeat of the map, with a
    longitude no other program understands, so it's put right here."""
    s = su.conf_get("wd_home")
    try:
        lat, lon = float(s["lat"]), float(s["lon"])
    except (TypeError, KeyError, ValueError):
        return None
    if not (abs(lat) <= 90 and abs(lon) < 1e6):  # also catches "not a number"
        return None
    return {"lat": lat, "lon": (lon + 180) % 360 - 180}


def utc_text(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t))


def freq_to_channel(f):
    f = int(f or 0)
    if f == 2484:
        return 14
    if 2412 <= f < 2484:
        return (f - 2407) // 5
    if 5150 <= f <= 5895:
        return (f - 5000) // 5
    if 5925 <= f <= 7125:
        return 2 if f == 5935 else (f - 5950) // 5
    return None


def band(f):
    f = int(f or 0)
    if not f:
        return ""
    return "2.4 GHz" if f < 3000 else ("5 GHz" if f < 5925 else "6 GHz")


def sec_class(auth, kind="WIFI"):
    """Sort a capabilities string ('[WPA2-PSK-CCMP][RSN-SAE-CCMP][ESS]') into one word."""
    if kind != "WIFI":
        return kind
    a = (auth or "").upper()
    if "EAP" in a or "802.1X" in a:
        return "Enterprise"
    if "SAE" in a:
        return "WPA2/3" if re.search(r"PSK(?!-SHA)", a.replace("FT/PSK", "")) or "WPA2-PSK" in a else "WPA3"
    if "OWE" in a:
        return "OWE"
    if "WPA2" in a or "RSN" in a:
        return "WPA2"
    if "WPA" in a:
        return "WPA"
    if "WEP" in a:
        return "WEP"
    return "Open"


def randomized(mac):
    try:
        return bool(int(mac[:2], 16) & 0x02)
    except ValueError:
        return False


_oui = None


def vendor(mac):
    """Maker from the MAC's first half (IEEE list), or a note that the address is randomized."""
    global _oui
    if randomized(mac):
        return "(private address)"
    if _oui is None:
        _oui = {}
        for path in OUI_FILES:
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    if path.endswith(".csv"):
                        for row in csv.reader(f):
                            if len(row) >= 3 and len(row[1]) == 6:
                                _oui[row[1].upper()] = row[2].strip()
                    else:
                        for line in f:
                            m = re.match(r"^([0-9A-F]{6})\s+\(base 16\)\s+(.+)$", line.strip())
                            if m:
                                _oui[m.group(1)] = m.group(2).strip()
                if _oui:
                    break
            except OSError:
                continue
    return _oui.get(mac.replace(":", "")[:6].upper(), "") or broadcast.maker_of(mac)


def maker(n):
    """The same for a device we heard. Bluetooth says outright when an address is made up; the address alone can't tell."""
    return "(private address)" if n.get("random") else vendor(n["mac"])


def haversine(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371000 * 2 * math.asin(min(1.0, math.sqrt(h)))


# ---------------------------------------------------------------- parsing scans
def _unescape_ssid(s):
    try:
        raw = re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), s)
        raw = raw.encode("latin-1", "replace")
        if raw.strip(b"\x00") == b"":
            return ""
        return raw.decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return s


_AKM = {"PSK": "PSK", "IEEE 802.1X": "EAP", "SAE": "SAE", "FT/PSK": "FT/PSK", "FT/SAE": "FT/SAE",
        "OWE": "OWE", "IEEE 802.1X/SHA-256": "EAP-SHA256", "PSK/SHA-256": "PSK-SHA256",
        "FT/IEEE 802.1X": "FT/EAP", "SuiteB-192": "EAP-SUITE-B-192", "SAE-EXT-KEY": "SAE-EXT-KEY"}


def _caps(rsn, wpa, privacy, ibss=False, wps=False):
    out = []
    if wpa:
        out.append(f"[WPA-{'+'.join(wpa['akm']) or '?'}-{'+'.join(wpa['ciph']) or '?'}]")
    if rsn:
        akm = rsn["akm"]
        ciph = "+".join(rsn["ciph"]) or "CCMP"
        if any(a in ("PSK", "EAP", "FT/PSK", "FT/EAP") for a in akm):
            legacy = [a for a in akm if a in ("PSK", "EAP", "FT/PSK", "FT/EAP")]
            out.append(f"[WPA2-{'+'.join(legacy)}-{ciph}]")
        if any(a not in ("PSK", "EAP", "FT/PSK", "FT/EAP") for a in akm) or not akm:
            out.append(f"[RSN-{'+'.join(akm) or '?'}-{ciph}]")
    if privacy and not rsn and not wpa:
        out.append("[WEP]")
    if wps:
        out.append("[WPS]")
    out.append("[IBSS]" if ibss else "[ESS]")
    return "".join(out)


def parse_iw(text):
    """`iw dev X scan` output → list of network dicts."""
    nets, cur, section = [], None, None
    for raw in text.splitlines():
        line = raw.rstrip()
        m = re.match(r"^BSS ([0-9a-fA-F:]{17})", line)
        if m:
            if cur:
                nets.append(cur)
            cur = {"mac": m.group(1).lower(), "ssid": "", "freq": 0, "rssi": -100, "rsn": None, "wpa": None,
                   "privacy": False, "ibss": False, "wps": False, "type": "WIFI"}
            section = None
            continue
        if cur is None:
            continue
        s = line.strip()
        if line.startswith("\t") and not line.startswith("\t\t"):
            section = None
        if s.startswith("freq:"):
            try:
                cur["freq"] = int(float(s.split()[1]))
            except (IndexError, ValueError):
                pass
        elif s.startswith("signal:"):
            try:
                cur["rssi"] = int(round(float(s.split()[1])))
            except (IndexError, ValueError):
                pass
        elif s.startswith("SSID:"):
            cur["ssid"] = _unescape_ssid(s[5:].strip())
        elif s.startswith("capability:"):
            cur["privacy"] = " Privacy" in s or s.endswith("Privacy")
            cur["ibss"] = " IBSS" in s
        elif s.startswith("RSN:") or s.startswith("WPA:"):
            section = "rsn" if s.startswith("RSN") else "wpa"
            cur[section] = {"akm": [], "ciph": []}
            s = s[4:].strip()
        elif s.startswith("WPS:"):
            cur["wps"] = True
            section = None
        if section and "Authentication suites:" in s:
            cur[section]["akm"] = [_AKM.get(x, x) for x in
                                   re.split(r"\s+(?=[A-Z])", s.split(":", 1)[1].strip()) if x]
        elif section and "Pairwise ciphers:" in s:
            cur[section]["ciph"] = s.split(":", 1)[1].split()
    if cur:
        nets.append(cur)
    for n in nets:
        n["auth"] = _caps(n.pop("rsn"), n.pop("wpa"), n.pop("privacy"), n.pop("ibss"), n.pop("wps"))
        n["channel"] = freq_to_channel(n["freq"])
    return nets


def parse_nmcli(text):
    """`nmcli -t -e yes -f BSSID,SSID,FREQ,SIGNAL,SECURITY,WPA-FLAGS,RSN-FLAGS dev wifi list` → nets."""
    nets = []
    for line in text.splitlines():
        parts = [p.replace("\\:", ":").replace("\\\\", "\\") for p in re.split(r"(?<!\\):", line)]
        if len(parts) < 7:
            continue
        mac = parts[0].lower()
        if not MAC_RE.match(mac):
            continue
        ssid, freq, signal, security, wpaf, rsnf = (parts[1:] + [""] * 6)[:6]
        try:
            f = int(freq.split()[0])
            sig = int(signal)
        except (ValueError, IndexError):
            continue
        rsn = None
        if rsnf and rsnf != "(none)":
            akm = [a for a, k in (("PSK", "psk"), ("EAP", "802.1X"), ("SAE", "sae"), ("OWE", "owe"))
                   if k in rsnf.split()]
            ciph = ["CCMP"] if "pair_ccmp" in rsnf else (["TKIP"] if "pair_tkip" in rsnf else [])
            rsn = {"akm": akm, "ciph": ciph}
        wpa = None
        if wpaf and wpaf != "(none)":
            wpa = {"akm": ["EAP"] if "802.1X" in wpaf else ["PSK"], "ciph": ["TKIP"]}
        privacy = "WEP" in security
        nets.append({"mac": mac, "ssid": ssid, "freq": f, "channel": freq_to_channel(f),
                     "rssi": int(sig / 2 - 100), "type": "WIFI",
                     "auth": _caps(rsn, wpa, privacy)})
    return nets


# ---------------------------------------------------------------- radios
def wifi_radios():
    """[(iface, nice name, info)] for every Wi-Fi card."""
    out = []
    for iface in sorted(su.listdir("/sys/class/net")):
        if not su.exists(f"/sys/class/net/{iface}/wireless") and not su.exists(f"/sys/class/net/{iface}/phy80211"):
            continue
        drv = os.path.basename(os.path.realpath(f"/sys/class/net/{iface}/device/driver")) if not su.FAKE else \
            su.read(f"/fake/net/{iface}/driver").strip()
        state = su.read(f"/sys/class/net/{iface}/operstate").strip()
        bands = "2.4 / 5 / 6 GHz" if su.exists(f"/sys/class/net/{iface}/phy80211") and _has_6ghz(iface) else ""
        nice = ("USB Wi-Fi adapter" if su.nic_name(iface) == "USB adapter" or iface.startswith("wlx")
                else "Built-in Wi-Fi") + (f" ({bands})" if bands else "")
        out.append((iface, nice, {"driver": drv, "state": state}))
    out.sort(key=lambda r: 0 if r[1].startswith("USB") else 1)  # a USB adapter is usually the better ear
    return out


LISTEN_RULES = "/etc/udev/rules.d/90-jays-tech-station-listen-only.rules"


def listen_only(iface):
    """Is this card kept for listening, so nothing connects with it? (The root helper writes the rule.)"""
    phy = su.read(f"/sys/class/net/{iface}/phy80211/name").strip() if iface else ""
    mac = su.read(f"/sys/class/ieee80211/{phy}/macaddress").strip().lower() if phy else ""
    return bool(mac) and f'"{mac}"' in su.read(LISTEN_RULES)


def _has_6ghz(iface):
    phy = su.read(f"/sys/class/net/{iface}/phy80211/name").strip()
    if not phy:
        return False
    rc, out, _ = su.run(["iw", "phy", phy, "info"], timeout=5)
    return "Band 4:" in out or " 5955" in out


def reg_country():
    rc, out, _ = su.run(["iw", "reg", "get"], timeout=4)
    m = re.search(r"country (\w\w)", out or "")
    return m.group(1) if m else ""


def bt_adapters():
    """[(path, address, name, busy)] busy = something's connected to it (e.g. headphones)."""
    objs = bluez_objects()
    out = []
    for path, ifs in objs.items():
        a = ifs.get("org.bluez.Adapter1")
        if not a:
            continue
        busy = any(p.startswith(path + "/") and d.get("org.bluez.Device1", {}).get("Connected")
                   for p, d in objs.items())
        usb = su.bus_of(f"/sys/class/bluetooth/{path.rsplit('/', 1)[-1]}/device") == "usb" and \
            not _internal_usb(path.rsplit("/", 1)[-1])
        out.append((path, a.get("Address", ""), "USB Bluetooth" if usb else "Built-in Bluetooth", busy))
    return sorted(out, key=lambda r: (r[3], r[0]))


def _internal_usb(hci):
    """Laptops wire their own Bluetooth to an internal USB port, so "it's USB" isn't enough: the kernel
    knows whether that port has a socket on the outside."""
    if su.FAKE:
        return su.read(f"/sys/class/bluetooth/{hci}/internal") == "1"
    p = os.path.realpath(f"/sys/class/bluetooth/{hci}/device")
    while len(p) > 5:
        try:
            with open(os.path.join(p, "removable")) as f:
                return f.read().strip() == "fixed"
        except OSError:
            p = os.path.dirname(p)
    return False


_bus = None


def _system_bus():
    global _bus
    if _bus is None:
        from gi.repository import Gio
        _bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    return _bus


def bluez_objects():
    if su.FAKE:
        try:
            with open(os.path.join(su.FAKE, "bluez.json")) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}
    try:
        from gi.repository import Gio
        res = _system_bus().call_sync("org.bluez", "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects",
                                      None, None, Gio.DBusCallFlags.NONE, 3000, None)
        return res.unpack()[0]
    except Exception:  # noqa: BLE001
        return {}


def _bluez_call(path, iface, method, args=None, fine=None):
    """True if it worked. fine: part of an error that's as good as a yes (e.g. it was already on)."""
    if su.FAKE:
        return True
    try:
        from gi.repository import Gio
        _system_bus().call_sync("org.bluez", path, iface, method, args, None, Gio.DBusCallFlags.NONE, 3000, None)
        return True
    except Exception as e:  # noqa: BLE001
        if fine and fine in str(e):
            return True
        print("bluez", method, e)
        return False


class BtScanner:
    """Keeps BlueZ discovering on one adapter; poll() lists what's in range right now."""

    def __init__(self, adapter):
        self.adapter = adapter
        self.address = ""     # tells adapters apart: Linux can hand out hci0, hci1… differently after a replug
        self.on = False
        self._quiet = 0

    def start(self):
        from gi.repository import GLib as G
        me = bluez_objects().get(self.adapter, {}).get("org.bluez.Adapter1", {})
        self.address = me.get("Address", "") or self.address
        if not me.get("Powered", True):
            _bluez_call(self.adapter, "org.freedesktop.DBus.Properties", "Set",
                        G.Variant("(ssv)", ("org.bluez.Adapter1", "Powered", G.Variant("b", True))))
        flt = G.Variant("(a{sv})", ({"Transport": G.Variant("s", "auto"),
                                      "DuplicateData": G.Variant("b", True)},))
        _bluez_call(self.adapter, "org.bluez.Adapter1", "SetDiscoveryFilter", flt)
        self.on = _bluez_call(self.adapter, "org.bluez.Adapter1", "StartDiscovery", fine="InProgress")
        return self.on

    def present(self, objs):
        """Is the adapter we started on still there, under the same name?"""
        a = objs.get(self.adapter, {}).get("org.bluez.Adapter1")
        return a is not None and (not self.address or a.get("Address") == self.address)

    def keep_going(self, objs):
        """Bluetooth restarting (or being switched off and on) ends our search without a word: start it again."""
        self._quiet = 0 if objs[self.adapter]["org.bluez.Adapter1"].get("Discovering", True) else self._quiet + 1
        if self._quiet >= 2:  # it can say no for a moment between rounds
            self._quiet = 0
            self.start()

    def stop(self):
        if self.on:
            _bluez_call(self.adapter, "org.bluez.Adapter1", "StopDiscovery")
            from gi.repository import GLib as G
            _bluez_call(self.adapter, "org.bluez.Adapter1", "SetDiscoveryFilter", G.Variant("(a{sv})", ({},)))
        self.on = False

    def poll(self, objs=None):
        out = []
        for path, ifs in (bluez_objects() if objs is None else objs).items():
            d = ifs.get("org.bluez.Device1")
            if not d or not path.startswith(self.adapter + "/") or "RSSI" not in d:
                continue
            bat = ifs.get("org.bluez.Battery1", {}).get("Percentage")
            mac = (d.get("Address") or "").lower()
            if not MAC_RE.match(mac):
                continue
            classic = "Class" in d
            name = d.get("Name") or ""
            mfg = d.get("ManufacturerData") or {}
            out.append({"mac": mac, "ssid": name, "type": "BT" if classic else "BLE", "rssi": int(d["RSSI"]),
                        "freq": 0, "channel": None,
                        "auth": "Misc [BT]" if classic else "Misc [LE]",
                        "mfgr": int(next(iter(mfg))) if mfg else None,
                        "random": d.get("AddressType") == "random",
                        "raw": dict(d, Battery=bat)})
        return out


def own_devices():
    """Your paired Bluetooth gear (connected or not), with battery where BlueZ knows it."""
    out = []
    for path, ifs in bluez_objects().items():
        d = ifs.get("org.bluez.Device1")
        if not d or not d.get("Paired"):
            continue
        bat = ifs.get("org.bluez.Battery1", {}).get("Percentage")
        out.append(dict(d, Battery=bat, path=path))
    return sorted(out, key=lambda d: (not d.get("Connected"), (d.get("Alias") or d.get("Name") or "").lower()))


def _close(pipe):
    try:
        pipe.close()
    except OSError:
        pass


class WifiScanner:
    """Scans one card over and over in a background thread and calls on_scan(nets) /
    on_error(text) on the GTK thread. Uses the root helper (real dBm, every band, works on a
    parked card); falls back to nmcli if the helper isn't there or you cancel the password."""

    def __init__(self, iface, interval, on_scan, on_error, use_root=True, after=None):
        self.iface, self.interval = iface, max(2, int(interval))
        self.on_scan, self.on_error = on_scan, on_error
        self.use_root = use_root
        self.after = after      # the scanner this one replaces: it has to let go of the card first
        self.thread = None
        self.proc = None
        self.stopped = False
        self.mode = ""

    def start(self):
        self.thread = threading.Thread(target=self._go, daemon=True)
        self.thread.start()

    def _go(self):
        if self.after:
            self.after.wait()
            self.after = None
        if not self.stopped:
            self._run()

    def stop(self):
        self.stopped = True
        p = self.proc
        if p:  # the helper notices on its next write and exits. Closing can block for a moment, so not here
            threading.Thread(target=_close, args=(p.stdout,), daemon=True).start()

    def wait(self, secs=45):
        """Until this scanner is really done with the card (never call it on the GTK thread)."""
        if self.thread:
            self.thread.join(secs)
        if self.proc:
            try:
                self.proc.wait(secs)
            except subprocess.TimeoutExpired:
                pass

    def _emit(self, nets):
        GLib.idle_add(lambda: (self.on_scan(nets), False)[1])

    def _err(self, text):
        GLib.idle_add(lambda: (self.on_error(text), False)[1])

    def _run(self):
        if su.FAKE:
            self.mode = "fake"
            rc, out, _ = su.run(["iw", "dev", self.iface, "scan"])
            while not self.stopped:
                self._emit(parse_iw(out))
                time.sleep(self.interval)
            return
        if self.use_root and os.path.exists(su.HELPER):
            self.mode = "root"
            try:
                self.proc = subprocess.Popen(["pkexec", su.HELPER, "wifi-scan", self.iface, str(self.interval)],
                                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                             errors="replace", bufsize=1)
                buf, inside = [], False
                for line in self.proc.stdout:
                    if self.stopped:
                        break
                    if line.startswith("@@SCAN"):
                        buf, inside = [], True
                    elif line.startswith("@@END"):
                        inside = False
                        self._emit(parse_iw("".join(buf)))
                    elif line.startswith("@@ERR"):
                        self._err(line[5:].strip())
                    elif inside:
                        buf.append(line)
                    else:
                        last = line.strip()
                        if last:
                            self._err(last)
                rc = self.proc.wait()
                if self.stopped:
                    return
                if rc in (126, 127):
                    self._err("No password given: scanning with NetworkManager instead (less detail).")
                else:
                    self._err("The scanner stopped; carrying on with NetworkManager.")
            except (OSError, ValueError) as e:
                if self.stopped:
                    return
                self._err(str(e))
        self.mode = "nmcli"
        while not self.stopped:
            rc, out, err = su.run(["nmcli", "-t", "-e", "yes", "-f",
                                   "BSSID,SSID,FREQ,SIGNAL,SECURITY,WPA-FLAGS,RSN-FLAGS",
                                   "dev", "wifi", "list", "ifname", self.iface, "--rescan", "yes"], timeout=30)
            if rc == 0:
                self._emit(parse_nmcli(out))
            else:
                self._err((err or out).strip()[:200] or "nmcli scan failed")
            for _ in range(self.interval * 2):
                if self.stopped:
                    return
                time.sleep(0.5)


# ---------------------------------------------------------------- GPS
def _dur(s):
    """Android '+3d21h54m53s533ms' → seconds."""
    total = 0.0
    for num, unit in re.findall(r"(\d+)(ms|d|h|m|s)", s or ""):
        total += int(num) * {"d": 86400, "h": 3600, "m": 60, "s": 1, "ms": 0.001}[unit]
    return total


def parse_dumpsys_location(text):
    """'uptime\\n...Location[gps 40.1,-74.2 hAcc=4.0 et=+1h2m3s alt=50.0 ...]' → freshest fix or None."""
    lines = text.splitlines()
    try:
        uptime = float(lines[0].split()[0])
    except (IndexError, ValueError):
        uptime = None
    best = None
    for m in re.finditer(r"Location\[(gps|fused) (-?\d+\.\d+),\s*(-?\d+\.\d+)([^\]]*)", text):
        prov, lat, lon, rest = m.group(1), float(m.group(2)), float(m.group(3)), m.group(4)
        acc = re.search(r"hAcc=([\d.]+)", rest)
        alt = re.search(r"alt=(-?[\d.]+)", rest)
        et = re.search(r"et=\+?([\dhmsd]+)", rest)
        age = (uptime - _dur(et.group(1))) if (uptime is not None and et) else 999
        acc = float(acc.group(1)) if acc else 50.0
        if prov == "fused" and acc > 25:
            continue
        fix = {"lat": lat, "lon": lon, "alt": float(alt.group(1)) if alt else 0.0, "acc": acc,
               "age": max(0.0, age), "src": "phone"}
        if best is None or fix["age"] < best["age"] or (fix["age"] == best["age"] and prov == "gps"):
            best = fix
    return best


class Gps(threading.Thread):
    """Best available position: gpsd (any GPS puck) first, else the phone over ADB."""

    def __init__(self, prefer="auto"):
        super().__init__(daemon=True)
        self.prefer = prefer
        self.fix = None          # {lat, lon, alt, acc, t, src}
        self.state = "Looking for GPS…"
        self.stopped = False

    def stop(self):
        self.stopped = True

    aps_fn = None        # () -> current Wi-Fi scan (list of nets), set by the page
    online = False       # may ask beaconDB / WiGLE
    _wifi_next = 0

    def fresh(self):
        f = self.fix
        return f if f and now() - f["t"] <= f.get("ttl", FRESH_FIX) else None

    def run(self):
        while not self.stopped:
            if self.prefer in ("auto", "gpsd") and self._gpsd():
                continue
            if self.prefer in ("auto", "phone") and self._phone():
                continue
            if self.prefer in ("auto", "wifi"):
                self._wifi()
            else:
                self.state = "gpsd isn't running (install gpsd and plug in a GPS puck)"
                time.sleep(3)

    def _wifi(self):
        """No GPS: work out roughly where we are from the Wi-Fi around us (every 45 s)."""
        if now() >= self._wifi_next:
            self._wifi_next = now() + 45
            nets = self.aps_fn() if self.aps_fn else nm_scan()
            fix, how = locate(nets, online=self.online)
            if fix:
                fix.update(t=now(), ttl=WIFI_FIX_TTL)
                self.fix = fix
                self.state = f"Wi-Fi position ±{fix['acc']:.0f} m ({how})"
            elif not self.fresh():
                self.state = "No GPS, and the Wi-Fi around here isn't in any database yet: " + how
        time.sleep(2)

    def _gpsd(self):
        if su.FAKE:
            return False
        try:
            s = socket.create_connection(("127.0.0.1", 2947), timeout=2)
        except OSError:
            return False
        s.settimeout(5)
        s.sendall(b'?WATCH={"enable":true,"json":true};\n')
        self.state = "gpsd: waiting for a fix…"
        buf = b""
        try:
            while not self.stopped:
                chunk = s.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    if msg.get("class") == "TPV" and msg.get("mode", 0) >= 2 and "lat" in msg:
                        acc = max(msg.get("epx", 10) or 10, msg.get("epy", 10) or 10)
                        self.fix = {"lat": msg["lat"], "lon": msg["lon"], "alt": msg.get("altMSL", msg.get("alt", 0)) or 0,
                                    "acc": acc, "t": now(), "src": "gpsd"}
                        self.state = f"GPS puck · ±{acc:.0f} m" + (" · 3D" if msg.get("mode") == 3 else "")
                    elif msg.get("class") == "TPV":
                        self.state = "GPS puck: no fix yet (needs a view of the sky)"
        except OSError:
            pass
        finally:
            s.close()
        return True

    def _phone(self):
        import adb
        dev = adb.find("phone")
        serial = dev["serial"] if dev else None
        if not serial:
            if self.prefer == "phone":
                self.state = "No GPS: plug the phone in (USB debugging) or start gpsd"
                time.sleep(3)
                return True
            return False
        rc, out, err = su.run(["adb", "-s", serial, "shell",
                               "cat /proc/uptime; dumpsys location | grep -o 'Location\\[[a-z]* [^]]*'"], timeout=8)
        fix = parse_dumpsys_location(out) if rc == 0 else None
        if fix and fix["age"] <= FRESH_FIX:
            fix["t"] = now() - fix["age"]
            self.fix = fix
            self.state = f"Phone GPS · ±{fix['acc']:.0f} m"
        elif fix:
            self.state = (f"Phone GPS is idle (last fix {int(fix['age'])} s ago): open Maps or WiGLE on the "
                          "phone so its GPS stays on")
        else:
            self.state = "Phone connected, no GPS fix yet"
        time.sleep(1.5)
        return True


# ---------------------------------------------------------------- where am I (no GPS)
def usable_aps(nets):
    """Fixed access points worth asking about: no phone hotspots (randomized MACs), no '_nomap' opt-outs."""
    aps = [n for n in nets or [] if n.get("type", "WIFI") == "WIFI" and not randomized(n["mac"])
           and not (n.get("ssid") or "").lower().endswith("_nomap")]
    return sorted(aps, key=lambda n: -n.get("rssi", -100))[:25]


def nm_scan():
    """What NetworkManager last heard (no root, no new scan)."""
    rc, out, _ = su.run(["nmcli", "-t", "-e", "yes", "-f", "BSSID,SSID,FREQ,SIGNAL,SECURITY,WPA-FLAGS,RSN-FLAGS",
                         "dev", "wifi", "list", "--rescan", "no"], timeout=10)
    return parse_nmcli(out) if rc == 0 else []


def _centroid(pts):
    """[(lat, lon, rssi)] → weighted middle (stronger = closer = more weight)."""
    w = [(max(1.0, n + 100.0)) ** 2 for _a, _b, n in pts]
    tot = sum(w)
    return sum(p[0] * x for p, x in zip(pts, w)) / tot, sum(p[1] * x for p, x in zip(pts, w)) / tot


def _spread(pts, c):
    return max([haversine(c, (p[0], p[1])) for p in pts] + [0.0])


def locate_local(db, aps):
    """From networks you've already logged with a real GPS position."""
    pts = []
    for n in aps:
        r = db.execute("SELECT lat, lon FROM networks WHERE mac=? AND type='WIFI' AND lat IS NOT NULL "
                       "AND (acc IS NULL OR acc <= 40)", (n["mac"],)).fetchone()
        r = r or db.execute("SELECT lat, lon FROM geocache WHERE mac=? AND lat IS NOT NULL", (n["mac"],)).fetchone()
        if r:
            pts.append((r[0], r[1], n.get("rssi", -90)))
    if not pts:
        return None
    c = _centroid(pts)
    # one known network = within its range; several = better; far-apart answers = someone moved a router
    acc = 80.0 if len(pts) == 1 else max(25.0, min(150.0, _spread(pts, c) * 0.6))
    return {"lat": c[0], "lon": c[1], "alt": 0.0, "acc": acc, "src": "wifi", "via": f"{len(pts)} you've logged"}


_unknown = {}  # the strongest few routers → when beaconDB last didn't know them


def locate_beacondb(aps):
    if len(aps) < 2:
        return None, "needs at least 2 networks"
    these = frozenset(n["mac"] for n in aps[:4])
    if now() - _unknown.get(these, 0) < 600:
        return None, "not in beaconDB"  # no point telling them again so soon
    body = json.dumps({"considerIp": False, "fallbacks": {"ipf": False, "lacf": False},
                       "wifiAccessPoints": [{"macAddress": n["mac"], "signalStrength": int(n.get("rssi", -90)),
                                             **({"frequency": int(n["freq"])} if n.get("freq") else {})}
                                            for n in aps]}).encode()
    req = urllib.request.Request(BEACONDB, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    try:
        with privacy.urlopen(req, "place", timeout=12) as r:
            j = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            _unknown[these] = now()
        return None, "not in beaconDB" if e.code == 404 else f"beaconDB said {e.code}"
    except privacy.Blocked as e:
        return None, str(e)
    except (OSError, ValueError) as e:
        return None, f"couldn't reach beaconDB ({e.__class__.__name__})"
    loc = j.get("location") or {}
    if j.get("fallback") or "lat" not in loc:
        _unknown[these] = now()
        return None, "not in beaconDB"
    return {"lat": loc["lat"], "lon": loc["lng"], "alt": 0.0, "acc": float(j.get("accuracy") or 100), "src": "wifi",
            "via": "beaconDB"}, ""


def locate_wigle(db, aps, budget=3):
    """Ask WiGLE about the strongest few (answers are cached forever, so each network costs one query once)."""
    auth = _auth_header()
    if not auth:
        return None, "no WiGLE token"
    asked = 0
    for n in aps:
        if asked >= budget:
            break
        if db.execute("SELECT 1 FROM geocache WHERE mac=?", (n["mac"],)).fetchone():
            continue
        asked += 1
        req = urllib.request.Request(f"{WIGLE_API}/network/search?netid={n['mac']}",
                                     headers={"Authorization": auth, "Accept": "application/json", "User-Agent": UA})
        try:
            with privacy.urlopen(req, "place", timeout=15) as r:
                res = (json.loads(r.read().decode()).get("results") or [])
        except urllib.error.HTTPError as e:
            if e.code == 429:
                return None, "WiGLE's daily lookup limit is used up"
            continue
        except (OSError, ValueError):
            return None, "couldn't reach WiGLE"
        lat = res[0].get("trilat") if res else None
        lon = res[0].get("trilong") if res else None
        db.execute("INSERT OR REPLACE INTO geocache VALUES(?,?,?,?)", (n["mac"], lat, lon, now()))
    db.commit()
    fix = locate_local(db, aps)
    if fix:
        fix["via"] = "WiGLE"
    return fix, "" if fix else "not on WiGLE either"


def save_spot(lat, lon, nets):
    """You said "I'm here": keep the spot, and learn its Wi-Fi so this PC knows it next time. Returns how many routers."""
    su.conf_set("wd_home", {"lat": lat, "lon": lon})
    return places.learn(lat, lon, usable_aps(nets), "you marked it")


def somewhere_new(nets):
    """Clearly not at your saved spot: it knows that spot's Wi-Fi, hears plenty here, and none of it is familiar."""
    s, aps = my_spot(), usable_aps(nets)
    return bool(s and len(aps) >= 3 and places.known_at(s["lat"], s["lon"]) and not places.recognise(aps))


def locate(nets, online=False, db=None):
    """(fix, how) from Wi-Fi alone: places this PC knows, then your own logs. Only if online: beaconDB, then WiGLE."""
    aps = usable_aps(nets)
    if not aps:
        return None, "no Wi-Fi networks heard"
    fix = places.recognise(aps)
    if fix:
        return fix, "a place this PC knows"
    own = db is None
    db = db or connect()
    try:
        fix = locate_local(db, aps)
        if fix:
            return fix, f"from networks {fix['via']}"
        if not online:
            return None, "this PC doesn't know this place yet (online lookups are off)"
        fix, why = locate_beacondb(aps)
        if fix:
            places.learn(fix["lat"], fix["lon"], aps, "beaconDB")  # so nobody has to be asked about this place again
            return fix, "beaconDB"
        fix, why2 = locate_wigle(db, aps)
        if fix:
            return fix, "WiGLE"
        return None, f"{why}; {why2}"
    finally:
        if own:
            db.close()


# ---------------------------------------------------------------- database
SCHEMA = """
CREATE TABLE IF NOT EXISTS networks(mac TEXT, type TEXT, ssid TEXT, auth TEXT, sec TEXT, channel INT,
  freq INT, first_seen REAL, last_seen REAL, best_rssi INT, lat REAL, lon REAL, alt REAL, acc REAL,
  vendor TEXT, mfgr INT, PRIMARY KEY(mac, type));
CREATE TABLE IF NOT EXISTS sightings(mac TEXT, type TEXT, t REAL, rssi INT, lat REAL, lon REAL, alt REAL,
  acc REAL, session INT);
CREATE INDEX IF NOT EXISTS sight_session ON sightings(session);
CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, kind TEXT, name TEXT, started REAL, ended REAL,
  distance REAL DEFAULT 0, new_wifi INT DEFAULT 0, new_bt INT DEFAULT 0, seen INT DEFAULT 0,
  hash TEXT UNIQUE, uploaded REAL);
CREATE TABLE IF NOT EXISTS track(session INT, t REAL, lat REAL, lon REAL);
CREATE TABLE IF NOT EXISTS geocache(mac TEXT PRIMARY KEY, lat REAL, lon REAL, t REAL);
"""

UPSERT = """
INSERT INTO networks(mac,type,ssid,auth,sec,channel,freq,first_seen,last_seen,best_rssi,lat,lon,alt,acc,vendor,mfgr)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
ON CONFLICT(mac,type) DO UPDATE SET
  ssid = CASE WHEN excluded.ssid != '' THEN excluded.ssid ELSE ssid END,
  auth = CASE WHEN excluded.auth != '' THEN excluded.auth ELSE auth END,
  sec = CASE WHEN excluded.auth != '' THEN excluded.sec ELSE sec END,
  channel = COALESCE(excluded.channel, channel), freq = CASE WHEN excluded.freq THEN excluded.freq ELSE freq END,
  first_seen = MIN(first_seen, excluded.first_seen), last_seen = MAX(last_seen, excluded.last_seen),
  lat = CASE WHEN excluded.lat IS NOT NULL AND (lat IS NULL OR excluded.best_rssi > best_rssi) THEN excluded.lat ELSE lat END,
  lon = CASE WHEN excluded.lat IS NOT NULL AND (lat IS NULL OR excluded.best_rssi > best_rssi) THEN excluded.lon ELSE lon END,
  alt = CASE WHEN excluded.lat IS NOT NULL AND (lat IS NULL OR excluded.best_rssi > best_rssi) THEN excluded.alt ELSE alt END,
  acc = CASE WHEN excluded.lat IS NOT NULL AND (lat IS NULL OR excluded.best_rssi > best_rssi) THEN excluded.acc ELSE acc END,
  best_rssi = CASE WHEN excluded.lat IS NOT NULL OR lat IS NULL THEN MAX(best_rssi, excluded.best_rssi) ELSE best_rssi END,
  mfgr = COALESCE(excluded.mfgr, mfgr)
"""


def connect(path=DB_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    try:
        os.chmod(path, 0o600)  # where you've been is nobody else's business
    except OSError:
        pass
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    return db


def _row(n, t, fix):
    lat = fix["lat"] if fix else None
    return (n["mac"], n["type"], n.get("ssid") or "", n.get("auth") or "", sec_class(n.get("auth"), n["type"]),
            n.get("channel"), int(n.get("freq") or 0), t, t, int(n.get("rssi", -100)),
            lat, fix["lon"] if fix else None, fix.get("alt") if fix else None, fix.get("acc") if fix else None,
            maker(n), n.get("mfgr"))


class Drive:
    """One wardriving run: takes scans + GPS, writes the database, keeps live counters."""

    def __init__(self, db, name=""):
        self.db = db
        cur = db.execute("INSERT INTO sessions(kind,name,started) VALUES('live',?,?)", (name, now()))
        self.id = cur.lastrowid
        db.commit()
        self.known = set()     # (mac,type) seen this drive
        self.new = {"WIFI": 0, "BT": 0}
        self.last_pos = None
        self.distance = 0.0
        self.live = {}         # (mac,type) -> net dict with 'seen'

    def add(self, nets, fix):
        t = now()
        if fix and fix.get("src") == "wifi":
            fix = dict(fix, acc=max(50.0, fix.get("acc") or 50.0))  # rough: on your map, never sent to WiGLE
        new_here = 0
        for n in nets:
            key = (n["mac"], n["type"])
            n["seen"] = t
            self.live[key] = n
            if key not in self.known:
                self.known.add(key)
                exists = self.db.execute("SELECT 1 FROM networks WHERE mac=? AND type=?", key).fetchone()
                if not exists:
                    self.new["WIFI" if n["type"] == "WIFI" else "BT"] += 1
                    new_here += 1
                    n["new"] = True
            self.db.execute(UPSERT, _row(n, t, fix))
            if fix:
                self.db.execute("INSERT INTO sightings VALUES(?,?,?,?,?,?,?,?,?)",
                                (n["mac"], n["type"], t, int(n.get("rssi", -100)), fix["lat"], fix["lon"],
                                 fix.get("alt"), fix.get("acc"), self.id))
        self.db.commit()
        return new_here

    def move(self, fix):
        if not fix or fix.get("src") == "wifi":  # Wi-Fi positions wobble; don't count that as driving
            return
        p = (fix["lat"], fix["lon"])
        if self.last_pos is None or haversine(self.last_pos, p) >= 10:
            if self.last_pos is not None:
                step = haversine(self.last_pos, p)
                if step < 2000:  # ignore GPS jumps
                    self.distance += step
            self.last_pos = p
            self.db.execute("INSERT INTO track VALUES(?,?,?,?)", (self.id, now(), p[0], p[1]))
            self.db.commit()

    def around(self, max_age=45):
        t = now()
        for k in [k for k, n in self.live.items() if t - n["seen"] > max_age]:
            del self.live[k]
        return list(self.live.values())

    def finish(self):
        self.db.execute("UPDATE sessions SET ended=?, distance=?, new_wifi=?, new_bt=?, seen=? WHERE id=?",
                        (now(), self.distance, self.new["WIFI"], self.new["BT"], len(self.known), self.id))
        self.db.commit()


# ---------------------------------------------------------------- import / export
_COLS = {"mac": ("mac", "bssid", "address", "mac address"), "ssid": ("ssid", "name", "network", "essid"),
         "auth": ("authmode", "capabilities", "security", "encryption", "auth"),
         "first": ("firstseen", "time", "timestamp", "date", "first seen"),
         "channel": ("channel", "chan", "ch"), "freq": ("frequency", "freq"),
         "rssi": ("rssi", "signal", "level", "dbm"), "lat": ("currentlatitude", "latitude", "lat"),
         "lon": ("currentlongitude", "longitude", "lon", "lng"), "alt": ("altitudemeters", "altitude", "alt"),
         "acc": ("accuracymeters", "accuracy", "acc"), "type": ("type",), "mfgr": ("mfgrid",)}


def _num(v, cast=float):
    try:
        return cast(float(v))
    except (TypeError, ValueError):
        return None


def _when(v):
    v = (v or "").strip()
    if not v:
        return None
    if re.fullmatch(r"\d{10,13}", v):
        x = int(v)
        return x / 1000 if x > 1e11 else x
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%Y/%m/%d %H:%M:%S"):
        try:
            import calendar
            return calendar.timegm(time.strptime(v[:19] if "T" in v else v, fmt))
        except ValueError:
            continue
    return None


def read_rows(path):
    """Rows from a WiGLE CSV (.csv or .csv.gz), or any CSV with similar column names."""
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", errors="replace", newline="") as f:
        text = f.read()
    lines = text.splitlines()
    if lines and lines[0].lower().startswith("wiglewifi"):
        lines = lines[1:]
    reader = csv.reader(lines)
    try:
        header = [h.strip().lower() for h in next(reader)]
    except StopIteration:
        return [], "The file is empty."
    idx = {}
    for key, names in _COLS.items():
        for i, h in enumerate(header):
            if h in names:
                idx[key] = i
                break
    if "mac" not in idx or "lat" not in idx or "lon" not in idx:
        return [], "This doesn't look like a WiGLE CSV (no MAC/latitude/longitude columns)."
    rows = []
    for r in reader:
        def g(k):
            i = idx.get(k)
            return r[i] if i is not None and i < len(r) else ""
        mac = g("mac").strip().lower().replace("-", ":")
        typ = (g("type") or "WIFI").strip().upper()
        if typ not in ("WIFI", "BT", "BLE"):
            continue  # cell towers etc.
        if not MAC_RE.match(mac):
            continue
        lat, lon = _num(g("lat")), _num(g("lon"))
        if lat is None or lon is None or (abs(lat) < 0.001 and abs(lon) < 0.001) or abs(lat) > 90 or abs(lon) > 180:
            lat = lon = None
        freq = _num(g("freq"), int) or 0
        ch = _num(g("channel"), int)
        if not freq and ch and typ == "WIFI":
            freq = 2407 + ch * 5 if ch <= 13 else (2484 if ch == 14 else 5000 + ch * 5)
        rows.append({"mac": mac, "type": typ, "ssid": g("ssid"), "auth": g("auth"),
                     "t": _when(g("first")) or now(), "channel": ch if typ == "WIFI" else None,
                     "freq": freq if typ == "WIFI" else 0, "rssi": _num(g("rssi"), int) or -100,
                     "lat": lat, "lon": lon, "alt": _num(g("alt")), "acc": _num(g("acc")),
                     "mfgr": _num(g("mfgr"), int)})
    return rows, ""


def import_file(path, db=None):
    """Import a CSV into the database. Returns (ok, message, session_id)."""
    own = db is None
    db = db or connect()
    try:
        with open(path, "rb") as f:
            digest = hashlib.sha1(f.read()).hexdigest()
        if db.execute("SELECT 1 FROM sessions WHERE hash=?", (digest,)).fetchone():
            return False, f"{os.path.basename(path)} was already imported.", None
        rows, err = read_rows(path)
        if err:
            return False, err, None
        if not rows:
            return False, "No Wi-Fi or Bluetooth rows in that file.", None
        before = {r[0] for r in db.execute("SELECT mac||type FROM networks")}
        t0, t1 = min(r["t"] for r in rows), max(r["t"] for r in rows)
        cur = db.execute("INSERT INTO sessions(kind,name,started,ended,hash) VALUES('import',?,?,?,?)",
                         (os.path.basename(path), t0, t1, digest))
        sid = cur.lastrowid
        new = {"WIFI": 0, "BT": 0}
        seen = set()
        for r in rows:
            fix = {"lat": r["lat"], "lon": r["lon"], "alt": r["alt"], "acc": r["acc"]} if r["lat"] is not None else None
            db.execute(UPSERT, _row(r, r["t"], fix))
            k = r["mac"] + r["type"]
            if k not in seen:
                seen.add(k)
                if k not in before:
                    new["WIFI" if r["type"] == "WIFI" else "BT"] += 1
            if fix:
                db.execute("INSERT INTO sightings VALUES(?,?,?,?,?,?,?,?,?)",
                           (r["mac"], r["type"], r["t"], r["rssi"], r["lat"], r["lon"], r["alt"], r["acc"], sid))
        db.execute("UPDATE sessions SET new_wifi=?, new_bt=?, seen=? WHERE id=?", (new["WIFI"], new["BT"], len(seen), sid))
        db.commit()
        return True, (f"Imported {len(seen):,} devices from {os.path.basename(path)}: {new['WIFI']:,} new Wi-Fi, "
                      f"{new['BT']:,} new Bluetooth."), sid
    except (OSError, sqlite3.Error, csv.Error) as e:
        return False, f"Couldn't import: {e}", None
    finally:
        if own:
            db.close()


def export_session(db, sid, folder=EXPORT_DIR, gz=True):
    """WiGLE 1.6 CSV of one live run (only sightings that have a GPS position). Returns (path, rows)."""
    os.makedirs(folder, exist_ok=True)
    started = db.execute("SELECT started FROM sessions WHERE id=?", (sid,)).fetchone()
    stamp = time.strftime("%Y%m%d%H%M%S", time.localtime(started[0] if started else now()))
    path = os.path.join(folder, f"WigleWifi_{stamp}_TechStation.csv" + (".gz" if gz else ""))
    q = db.execute("""SELECT s.mac, n.ssid, n.auth, s.t, n.channel, n.freq, s.rssi, s.lat, s.lon, s.alt, s.acc,
                      n.mfgr, s.type FROM sightings s JOIN networks n ON n.mac=s.mac AND n.type=s.type
                      WHERE s.session=? AND s.lat IS NOT NULL AND (s.acc IS NULL OR s.acc <= 40)
                      ORDER BY s.t""", (sid,))
    buf = io.StringIO()
    buf.write("WigleWifi-1.6,appRelease=TechStation-2.1,model=Linux,release=Linux,device=TechStation,"
              "display=,board=,brand=TechStation,star=Sol,body=3,subBody=0\n")
    buf.write(CSV_HEADER + "\n")
    w = csv.writer(buf, lineterminator="\n")
    n = 0
    for mac, ssid, auth, t, ch, freq, rssi, lat, lon, alt, acc, mfgr, typ in q:
        w.writerow([mac, ssid or "", auth or "", utc_text(t), ch if ch is not None else "", freq or "", rssi,
                    f"{lat:.8f}", f"{lon:.8f}", int(alt or 0), f"{acc or 0:.1f}", "", mfgr or "", typ])
        n += 1
    data = buf.getvalue().encode("utf-8")
    if gz:
        with gzip.open(path, "wb") as f:
            f.write(data)
    else:
        with open(path, "wb") as f:
            f.write(data)
    return path, n


def export_kml(db, folder=EXPORT_DIR, only_open=False):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"TechStation_networks_{time.strftime('%Y%m%d')}.kml")
    from xml.sax.saxutils import escape as esc

    def escape(text):  # a network can put anything in its name, and some characters aren't allowed in this file at all
        return esc(re.sub("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "\ufffd", text))
    q = "SELECT mac, ssid, sec, lat, lon, type, best_rssi FROM networks WHERE lat IS NOT NULL"
    if only_open:
        q += " AND sec IN ('Open','OWE')"
    with open(path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
                "<name>Tech Station wardriving</name>\n")
        for mac, ssid, sec, lat, lon, typ, rssi in db.execute(q):
            f.write(f"<Placemark><name>{escape(ssid or mac)}</name><description>{escape(mac)} · {sec} · "
                    f"{rssi} dBm</description><Point><coordinates>{lon:.7f},{lat:.7f}</coordinates></Point>"
                    "</Placemark>\n")
        f.write("</Document></kml>\n")
    return path


# ---------------------------------------------------------------- WiGLE account
def wigle_creds():
    c = su.conf_get("wigle", {}) or {}
    return c.get("name", ""), c.get("token", "")


def save_wigle_creds(name, token):
    su.conf_set("wigle", {"name": name.strip(), "token": token.strip()})
    try:
        os.chmod(su.CONF_PATH, 0o600)  # the token lives here
    except OSError:
        pass


def _auth_header():
    name, token = wigle_creds()
    if not name or not token:
        return None
    return "Basic " + base64.b64encode(f"{name}:{token}".encode()).decode()


def wigle_upload(path, donate=False):
    """POST a CSV to WiGLE. Returns (ok, message)."""
    auth = _auth_header()
    if not auth:
        return False, "Add your WiGLE API name and token first."
    boundary = "----techstation" + hashlib.md5(str(now()).encode()).hexdigest()
    with open(path, "rb") as f:
        data = f.read()
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{os.path.basename(path)}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + \
        (f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"donate\"\r\n\r\n"
         f"{'on' if donate else 'off'}\r\n--{boundary}--\r\n").encode()
    req = urllib.request.Request(WIGLE_API + "/file/upload", data=body, method="POST",
                                 headers={"Authorization": auth, "Accept": "application/json",
                                          "Content-Type": f"multipart/form-data; boundary={boundary}",
                                          "User-Agent": "TechStation/2.1"})
    try:
        with privacy.urlopen(req, "wigle", timeout=120) as r:
            res = json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return False, "WiGLE said no: " + (e.read().decode(errors="replace")[:200] or str(e))
    except (OSError, ValueError) as e:
        return False, f"Couldn't reach WiGLE: {e}"
    if res.get("success"):
        return True, "Uploaded to WiGLE. It shows up in your account once their queue processes it."
    return False, "WiGLE said: " + str(res.get("message") or res)[:200]


def wigle_stats():
    auth = _auth_header()
    if not auth:
        return None
    req = urllib.request.Request(WIGLE_API + "/stats/user", headers={"Authorization": auth,
                                                                     "Accept": "application/json",
                                                                     "User-Agent": "TechStation/2.1"})
    try:
        with privacy.urlopen(req, "wigle", timeout=20) as r:
            return json.loads(r.read().decode())
    except (OSError, ValueError) as e:
        return {"error": str(e)}


# ---------------------------------------------------------------- phone runs
PHONE_DIRS = ["/sdcard/Android/data/net.wigle.wigleandroid/files", "/sdcard/wiglewifi", "/sdcard/Download",
              "/sdcard/Documents"]


def phone_csvs(serial):
    """WiGLE CSV exports sitting on the phone: [(remote_path, size)]."""
    import shlex
    cmd = "for d in " + " ".join(shlex.quote(d) for d in PHONE_DIRS) + \
        "; do [ -d \"$d\" ] && find \"$d\" -maxdepth 3 -type f \\( -iname 'wigle*.csv' -o -iname 'wigle*.csv.gz' " \
        "-o -iname '*wiglewifi*.csv*' \\) -exec ls -ln {} \\; 2>/dev/null; done"
    rc, out, _ = su.run(["adb", "-s", serial, "shell", cmd], timeout=20)
    found = {}
    for line in out.splitlines():
        parts = line.split(None, 7)
        if len(parts) >= 8 and parts[0].startswith("-"):
            try:
                found[parts[7].strip()] = int(parts[4])
            except ValueError:
                pass
    return sorted(found.items())


# ---------------------------------------------------------------- stats
def stats(db):
    s = {}
    s["wifi"] = db.execute("SELECT COUNT(*) FROM networks WHERE type='WIFI'").fetchone()[0]
    s["bt"] = db.execute("SELECT COUNT(*) FROM networks WHERE type!='WIFI'").fetchone()[0]
    s["mapped"] = db.execute("SELECT COUNT(*) FROM networks WHERE lat IS NOT NULL").fetchone()[0]
    day = time.time() - 86400
    s["today"] = db.execute("SELECT COUNT(*) FROM networks WHERE first_seen>=?", (day,)).fetchone()[0]
    s["sec"] = dict(db.execute("SELECT sec, COUNT(*) FROM networks WHERE type='WIFI' GROUP BY sec").fetchall())
    s["band"] = {"2.4 GHz": 0, "5 GHz": 0, "6 GHz": 0}
    for f, c in db.execute("SELECT freq, COUNT(*) FROM networks WHERE type='WIFI' GROUP BY freq"):
        b = band(f)
        if b:
            s["band"][b] += c
    s["ssids"] = db.execute("SELECT ssid, COUNT(*) c FROM networks WHERE type='WIFI' AND ssid!='' GROUP BY ssid "
                            "ORDER BY c DESC LIMIT 8").fetchall()
    s["vendors"] = db.execute("SELECT vendor, COUNT(*) c FROM networks WHERE type='WIFI' AND vendor!='' AND "
                              "vendor NOT LIKE '(%' GROUP BY vendor ORDER BY c DESC LIMIT 8").fetchall()
    s["hidden"] = db.execute("SELECT COUNT(*) FROM networks WHERE type='WIFI' AND ssid=''").fetchone()[0]
    days = []
    for i in range(29, -1, -1):
        t0 = time.mktime(time.localtime(time.time() - i * 86400)[:3] + (0, 0, 0, 0, 0, -1))
        c = db.execute("SELECT COUNT(*) FROM networks WHERE first_seen>=? AND first_seen<?",
                       (t0, t0 + 86400)).fetchone()[0]
        days.append((time.strftime("%m/%d", time.localtime(t0)), c))
    s["days"] = days
    s["sessions"] = db.execute("SELECT id, kind, name, started, ended, distance, new_wifi, new_bt, seen, uploaded "
                               "FROM sessions ORDER BY started DESC LIMIT 40").fetchall()
    return s


def delete_session(db, sid):
    """Remove a run. Networks that no other run saw go with it."""
    only = [r for r in db.execute(
        "SELECT DISTINCT mac, type FROM sightings s WHERE session=? AND NOT EXISTS "
        "(SELECT 1 FROM sightings o WHERE o.mac=s.mac AND o.type=s.type AND o.session!=?)", (sid, sid))]
    db.executemany("DELETE FROM networks WHERE mac=? AND type=?", only)
    db.execute("DELETE FROM sightings WHERE session=?", (sid,))
    db.execute("DELETE FROM track WHERE session=?", (sid,))
    db.execute("DELETE FROM sessions WHERE id=?", (sid,))
    db.commit()


def points(db, kinds=("WIFI", "BT", "BLE"), secs=None, limit=60000):
    q = "SELECT lat, lon, sec, mac, ssid, type, best_rssi, first_seen, vendor, channel, freq FROM networks " \
        "WHERE lat IS NOT NULL AND type IN (%s)" % ",".join("?" * len(kinds))
    args = list(kinds)
    if secs:
        q += " AND sec IN (%s)" % ",".join("?" * len(secs))
        args += list(secs)
    q += " ORDER BY last_seen DESC LIMIT ?"
    return db.execute(q, args + [limit]).fetchall()


def track(db, sid):
    return db.execute("SELECT lat, lon FROM track WHERE session=? ORDER BY t", (sid,)).fetchall()
