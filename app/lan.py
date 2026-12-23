"""Who's on the local network, and whether it's a network you're allowed to manage.

Finding devices is read-only (it reads the neighbour table and pings the subnet). The managing
tools (measuring another device's bandwidth, pausing it) redirect that device's traffic through this
PC, which is only OK on a network you own or run — see owns()/approve()."""
import ipaddress
import json
import os
import re
import socket

import privacy
import sysutil as su

OUI = "/usr/share/ieee-data/oui.csv"
_oui = None


# ------------------------------------------------------------------ this machine / this network
def _j(cmd, timeout=6):
    rc, out, _ = su.run(cmd, timeout=timeout)
    try:
        return json.loads(out) if rc == 0 and out.strip() else []
    except ValueError:
        return []


FAKE_DEVICES = [
    {"ip": "192.168.1.1", "mac": "a0:63:91:12:34:56", "vendor": "Netgear", "name": "", "self": False, "gateway": True},
    {"ip": "192.168.1.14", "mac": "00:1a:11:aa:bb:cc", "vendor": "Google", "name": "living-room-tv", "self": False, "gateway": False},
    {"ip": "192.168.1.22", "mac": "dc:a6:32:de:ad:01", "vendor": "Raspberry Pi", "name": "octopi", "self": False, "gateway": False},
    {"ip": "192.168.1.37", "mac": "f0:18:98:77:66:55", "vendor": "Apple", "name": "roommate-iphone", "self": False, "gateway": False},
    {"ip": "192.168.1.51", "mac": "48:9e:bd:11:22:33", "vendor": "Samsung", "name": "", "self": False, "gateway": False},
]


def active():
    """{dev, ip, prefix, gateway, kind} for the connection you're using, or {}."""
    if su.FAKE:
        return {"dev": "wlan0", "ip": "192.168.1.9", "prefix": 24, "gateway": "192.168.1.1", "wifi": True}
    routes = _j(["ip", "-j", "route", "get", "1.1.1.1"])
    if not routes:
        return {}
    r = routes[0]
    dev, ip, gw = r.get("dev"), r.get("prefsrc"), r.get("gateway")
    prefix = 24
    for a in _j(["ip", "-j", "addr", "show", "dev", dev]):
        for info in a.get("addr_info", []):
            if info.get("local") == ip:
                prefix = info.get("prefixlen", 24)
    wifi = os.path.isdir(f"/sys/class/net/{dev}/wireless") if dev else False
    return {"dev": dev, "ip": ip, "prefix": prefix, "gateway": gw, "wifi": wifi}


def _oui_name(mac):
    global _oui
    if _oui is None:
        _oui = {}
        try:
            with open(OUI, encoding="utf-8", errors="replace") as f:
                for line in f:
                    m = re.search(r'MA-L,([0-9A-F]{6}),"?([^,"]+)', line)
                    if m:
                        _oui[m.group(1)] = m.group(2).strip()
        except OSError:
            _oui = {}
    return _oui.get(mac.replace(":", "").upper()[:6], "")


def hostname(ip):
    try:
        return socket.gethostbyaddr(ip)[0]
    except (OSError, socket.herror):
        return ""


def scan(net):
    """Ping every address on the subnet, then read the neighbour table.
    net: {dev, ip, prefix}. Returns [{ip, mac, vendor, name, self, gateway}]."""
    if su.FAKE:
        import copy
        rows = copy.deepcopy(FAKE_DEVICES)
        rows.append({"ip": net["ip"], "mac": "ac:de:48:00:11:22", "vendor": "", "name": "This computer",
                     "self": True, "gateway": False})
        return rows
    dev, ip, prefix = net["dev"], net["ip"], net.get("prefix", 24)
    try:
        subnet = ipaddress.ip_network(f"{ip}/{prefix}", strict=False)
    except ValueError:
        return []
    if subnet.num_addresses > 1024:  # keep the sweep sane
        subnet = ipaddress.ip_network(f"{ip}/24", strict=False)
    if not su.FAKE:
        hosts = " ".join(str(h) for h in subnet.hosts())
        # fping if present (fast), else a short parallel ping sweep
        if su.have("fping"):
            su.run(["fping", "-q", "-c1", "-t200", "-r0"] + str(hosts).split(), timeout=25)
        else:
            su.run(["sh", "-c", f"for a in {hosts}; do ping -c1 -W1 $a >/dev/null 2>&1 & done; wait"],
                   timeout=25)
    rows = []
    for n in _j(["ip", "-j", "neigh", "show", "dev", dev]):
        dst, mac = n.get("dst"), (n.get("lladdr") or "").lower()
        if not dst or ":" in dst or not mac or n.get("state") in ("FAILED", "INCOMPLETE"):
            continue
        rows.append({"ip": dst, "mac": mac, "vendor": _oui_name(mac), "name": "",
                     "self": False, "gateway": dst == net.get("gateway")})
    rows.append({"ip": ip, "mac": _self_mac(dev), "vendor": "", "name": "This computer",
                 "self": True, "gateway": False})
    rows.sort(key=lambda r: (not r["self"], not r["gateway"], ipaddress.ip_address(r["ip"])))
    return rows


def _self_mac(dev):
    try:
        with open(f"/sys/class/net/{dev}/address") as f:
            return f.read().strip()
    except OSError:
        return ""


def names_for(rows):
    """Ask DNS for each device's name (slow-ish, so the page calls this in the background). Your DNS server isn't always
    your router, so it's only asked if the Privacy page allows it."""
    for r in rows:
        if not r["name"] and not r["self"]:
            if privacy.why_not("dns"):
                break
            privacy.note("dns", "your DNS server")
            r["name"] = hostname(r["ip"])
    return rows


def label(r):
    """A friendly label for a device row: saved nickname, else hostname, else vendor, else IP."""
    saved = (su.conf_get("lan_names", {}) or {}).get(r["mac"])
    if saved:
        return saved
    if r["name"]:
        return r["name"].split(".")[0]
    if r["gateway"]:
        return (r["vendor"] + " router").strip() or "Router"
    return r["vendor"] or "Unknown device"


def set_name(mac, name):
    names = su.conf_get("lan_names", {}) or {}
    if name.strip():
        names[mac] = name.strip()[:40]
    else:
        names.pop(mac, None)
    su.conf_set("lan_names", names)


# ------------------------------------------------------------------ "is this my network?"
def gateway_mac(net):
    if su.FAKE:
        return "a0:63:91:12:34:56"
    for n in _j(["ip", "-j", "neigh", "show", "dev", net["dev"]]):
        if n.get("dst") == net.get("gateway"):
            return (n.get("lladdr") or "").lower()
    return ""


def owns(net):
    """Has the user said they own/run this network (remembered by the router's MAC)?"""
    gm = gateway_mac(net)
    return bool(gm) and gm in (su.conf_get("my_networks", []) or [])


def approve(net):
    gm = gateway_mac(net)
    if gm:
        mine = su.conf_get("my_networks", []) or []
        if gm not in mine:
            su.conf_set("my_networks", mine + [gm])
    return bool(gm)


def forget(net):
    gm = gateway_mac(net)
    su.conf_set("my_networks", [m for m in (su.conf_get("my_networks", []) or []) if m != gm])


def looks_public(net):
    """A quick 'this might not be your network' check, so managing tools can refuse by default.
    Returns a reason string, or '' if it looks like an ordinary home/office LAN."""
    if su.FAKE:
        return ""
    try:
        ip = ipaddress.ip_address(net.get("ip") or "0.0.0.0")
    except ValueError:
        return "no address"
    if not (ip.is_private):
        return "this isn't a private network"
    import netcheck
    portal = netcheck.check_portal()
    if portal.get("level") in ("warn", "bad"):
        return "there's a sign-in/captive portal — looks like public Wi-Fi"
    wifi = netcheck.active_wifi()
    if wifi:
        name = (wifi.get("ssid") or "").lower()
        if any(w in name for w in ("guest", "public", "hotel", "airport", "cafe", "coffee", "xfinity",
                                   "optimum", "attwifi", "starbucks", "free")):
            return f"the Wi-Fi name “{wifi.get('ssid')}” looks like a public/guest network"
        if wifi.get("security", "").strip() in ("", "--"):
            return "the Wi-Fi is open (no password) — common on public networks"
    return ""
