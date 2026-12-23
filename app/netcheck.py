"""'Am I safe on this network?' Each check returns a dict:
  {id, level: ok|info|warn|bad, title, detail, fix: (label, action-id) or None}
Nothing here sends your data anywhere: the only lookups are a made-up DNS name and
NetworkManager's own connectivity check."""
import json
import random
import re
import socket
import string
import threading

import privacy
import sysutil as su

VPN_DEV = re.compile(r"^(proton|tun|tap|wg|ppp|ipsec|nordlynx|mullvad|pvpn|vpn)", re.I)
PHONE_KEYS_PORT = 47010


def _j(cmd):
    rc, out, _ = su.run(cmd, timeout=6)
    try:
        return json.loads(out) if rc == 0 and out.strip() else []
    except ValueError:
        return []


def active_wifi():
    """{dev, ssid, bssid, security, con, signal} of the Wi-Fi you're on, or {}."""
    rc, out, _ = su.run(["nmcli", "-t", "-e", "yes", "-f", "IN-USE,BSSID,SSID,CHAN,SIGNAL,SECURITY,DEVICE",
                         "dev", "wifi", "list", "--rescan", "no"], timeout=8)
    for line in out.splitlines():
        if not line.startswith("*"):
            continue
        p = [x.replace("\\:", ":") for x in re.split(r"(?<!\\):", line)]
        if len(p) >= 7:
            info = {"bssid": p[1].lower(), "ssid": p[2], "chan": p[3], "signal": p[4], "security": p[5], "dev": p[6]}
            rc2, con, _ = su.run(["nmcli", "-t", "-g", "GENERAL.CONNECTION", "dev", "show", info["dev"]], timeout=5)
            info["con"] = con.strip()
            return info
    return {}


def scan_list():
    """[(bssid, ssid, security)] NetworkManager last heard."""
    rc, out, _ = su.run(["nmcli", "-t", "-e", "yes", "-f", "BSSID,SSID,SECURITY", "dev", "wifi", "list",
                         "--rescan", "no"], timeout=8)
    res = []
    for line in out.splitlines():
        p = [x.replace("\\:", ":") for x in re.split(r"(?<!\\):", line)]
        if len(p) >= 3:
            res.append((p[0].lower(), p[1], p[2]))
    return res


# ---------------------------------------------------------------- checks
def check_vpn():
    r = _j(["ip", "-j", "route", "get", "1.1.1.1"])
    dev = r[0].get("dev", "") if r else ""
    links = [l.get("ifname", "") for l in _j(["ip", "-j", "link"])]
    vpn_links = [l for l in links if VPN_DEV.match(l)]
    if dev and VPN_DEV.match(dev):
        leak = ""
        r6 = _j(["ip", "-j", "-6", "route", "get", "2606:4700:4700::1111"])
        d6 = r6[0].get("dev", "") if r6 else ""
        if d6 and not VPN_DEV.match(d6) and not d6.startswith("ipv6leak"):
            leak = f" But IPv6 traffic goes around it (through {d6})."
            return {"id": "vpn", "level": "warn", "title": "VPN is on, IPv6 leaks",
                    "detail": f"Normal traffic goes through {dev}." + leak +
                              " Turn on your VPN app's IPv6 leak protection / kill switch in its settings.", "fix": None}
        return {"id": "vpn", "level": "ok", "title": "VPN is on",
                "detail": f"Everything goes through {dev}, so the network only sees scrambled traffic.",
                "fix": None}
    if vpn_links:
        return {"id": "vpn", "level": "bad", "title": "VPN is connected but not in use",
                "detail": f"{', '.join(vpn_links)} exists, yet traffic goes out through {dev or 'the normal network'}.",
                "fix": ("Open your VPN app", "vpn")}
    return {"id": "vpn", "level": "bad", "title": "VPN is off",
            "detail": "Everything you do goes out over the network as-is. Websites are still HTTPS, but the "
                      "network can see which sites you visit.", "fix": ("Open your VPN app", "vpn")}


def check_portal():
    rc, out, _ = su.run(["nmcli", "networking", "connectivity"] + ([] if privacy.why_not() else ["check"]), timeout=12)
    state = out.strip()
    if state == "full":
        return {"id": "portal", "level": "ok", "title": "Internet works normally",
                "detail": "No login page is getting in the way.", "fix": None}
    if state == "portal":
        return {"id": "portal", "level": "warn", "title": "A login page is in the way",
                "detail": "The network wants you to sign in or accept terms. Until then pages get redirected; don't "
                          "type passwords into anything that pops up except the network's own login page.",
                "fix": ("Open the login page", "portal")}
    if state in ("limited", "none"):
        return {"id": "portal", "level": "warn", "title": "No internet",
                "detail": f"NetworkManager says connectivity is '{state}'.", "fix": None}
    return {"id": "portal", "level": "info", "title": "Couldn't check the internet connection",
            "detail": state or "nmcli didn't answer.", "fix": None}


def _resolve(name, timeout=5):
    res = {}

    def go():
        try:
            res["a"] = sorted({ai[4][0] for ai in socket.getaddrinfo(name, 80)})
        except OSError as e:
            res["e"] = e
    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(timeout)
    return res


def dns_servers():
    rc, out, _ = su.run(["resolvectl", "dns"], timeout=5)
    servers = []
    for line in out.splitlines():
        if ":" in line:
            servers += [s for s in line.split(":", 1)[1].split() if s]
    return list(dict.fromkeys(servers))


def check_dns():
    fake = "th-" + "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(14)) + ".example.com"
    why = privacy.why_not("dns")
    if why:
        return {"id": "dns", "level": "info", "title": "Skipped the DNS test", "detail": why + ".", "fix": None}
    r = {} if su.FAKE else _resolve(fake)
    servers = dns_servers()
    who = (" Asking: " + ", ".join(servers[:4]) + ".") if servers else ""
    if r.get("a"):
        return {"id": "dns", "level": "bad", "title": "The network is tampering with DNS",
                "detail": f"A made-up name ({fake}) got an answer ({', '.join(r['a'][:2])}). Something is rewriting "
                          "lookups (ad injection, a portal, or worse)." + who, "fix": ("Open your VPN app", "vpn")}
    if "e" in r and isinstance(r["e"], socket.gaierror) and r["e"].errno in (socket.EAI_NONAME, -2, -5):
        return {"id": "dns", "level": "ok", "title": "DNS answers honestly",
                "detail": "A made-up name correctly came back as 'doesn't exist'." + who, "fix": None}
    if not r:
        return {"id": "dns", "level": "ok", "title": "DNS answers honestly", "detail": "Made-up names don't resolve." +
                who, "fix": None}
    return {"id": "dns", "level": "info", "title": "Couldn't test DNS",
            "detail": f"{r.get('e', 'no answer')}" + who, "fix": None}


def gateway(dev):
    for r in _j(["ip", "-j", "route", "show", "default"]):
        if r.get("dev") == dev and r.get("gateway"):
            return r["gateway"]
    rc, out, _ = su.run(["nmcli", "-t", "-g", "IP4.GATEWAY", "dev", "show", dev], timeout=5)
    return out.strip() or None


def check_gateway(wifi):
    if not wifi:
        return {"id": "gw", "level": "info", "title": "Not on Wi-Fi", "detail": "Router check skipped.", "fix": None}
    gw = gateway(wifi["dev"])
    if not gw:
        return {"id": "gw", "level": "info", "title": "No router found", "detail": "", "fix": None}
    su.run(["ping", "-c", "1", "-W", "1", gw], timeout=3)  # make sure it's in the neighbour table
    neigh = _j(["ip", "-j", "neigh", "show", "dev", wifi["dev"]])
    mac = next((n.get("lladdr", "").lower() for n in neigh if n.get("dst") == gw), "")
    if not mac:
        return {"id": "gw", "level": "info", "title": "Couldn't see the router's address", "detail": gw, "fix": None}
    twins = sorted({n["dst"] for n in neigh if n.get("lladdr", "").lower() == mac and n.get("dst") != gw
                    and ":" not in n.get("dst", "")})
    known = su.conf_get("safety_gw", {}) or {}
    key = wifi.get("ssid") or wifi.get("con") or "?"
    before = known.get(key)
    if twins:
        return {"id": "gw", "level": "bad", "title": "Something is pretending to be the router",
                "detail": f"{', '.join(twins)} uses the router's hardware address ({mac}). That's how someone on the "
                          "same Wi-Fi reroutes your traffic through their laptop (ARP spoofing).",
                "fix": ("Open your VPN app", "vpn")}
    if before and before != mac:
        return {"id": "gw", "level": "warn", "title": "The router's hardware address changed",
                "detail": f"Last time on '{key}' the router was {before}, now it's {mac}. Could be a new router, or "
                          "a fake one. With the VPN on you're covered either way.",
                "fix": ("This is fine, remember the new one", "gw-accept")}
    if not before:
        known[key] = mac
        su.conf_set("safety_gw", known)
    return {"id": "gw", "level": "ok", "title": "Router looks like the real one",
            "detail": f"{gw} at {mac}, same as {'before' if before else 'now (remembered for next time)'}; nobody else "
                      "is claiming its address.", "fix": None}


def check_twin(wifi):
    if not wifi or not wifi.get("ssid"):
        return None
    same = [(b, sec) for b, ssid, sec in scan_list() if ssid == wifi["ssid"]]
    secs = {sec or "open" for _b, sec in same}
    mine = wifi.get("security") or "open"
    odd = [b for b, sec in same if (sec or "open") != mine]
    if odd:
        return {"id": "twin", "level": "warn", "title": f"Another '{wifi['ssid']}' with different security",
                "detail": f"You're on the {mine} one, but {len(odd)} access point(s) with the same name use "
                          f"{', '.join(sorted(secs - {mine}))}. A copycat network is the classic fake-hotspot trick. "
                          "Don't let your laptop or phone join the other one.", "fix": None}
    extra = f" ({len(same)} access points share it, normal for a big network like a hotel, campus or café)" if len(same) > 1 else ""
    return {"id": "twin", "level": "ok", "title": "No copycat networks", "detail": f"'{wifi['ssid']}' looks "
            f"consistent{extra}.", "fix": None}


def check_open(wifi, vpn_ok):
    if not wifi:
        return None
    sec = wifi.get("security") or ""
    if not sec or sec in ("--", ""):
        if vpn_ok:
            return {"id": "open", "level": "info", "title": "Open Wi-Fi (no password)",
                    "detail": "Anyone nearby could read unencrypted traffic; your VPN covers that.", "fix": None}
        return {"id": "open", "level": "warn", "title": "Open Wi-Fi and no VPN",
                "detail": "Anyone nearby can see which sites you visit. Turn the VPN on.",
                "fix": ("Open your VPN app", "vpn")}
    return {"id": "open", "level": "ok", "title": f"Wi-Fi is encrypted ({sec})",
            "detail": "Though everyone with the Wi-Fi password shares that key, so the VPN still matters.", "fix": None}


def check_mac(wifi):
    if not wifi or not wifi.get("con"):
        return None
    rc, out, _ = su.run(["nmcli", "-g", "802-11-wireless.cloned-mac-address", "con", "show", wifi["con"]], timeout=5)
    v = out.strip() or "default"
    if v in ("random", "stable"):
        return {"id": "mac", "level": "ok", "title": "Your Wi-Fi card hides its real address",
                "detail": f"This network sees a {v} made-up address, not your card's.", "fix": None}
    return {"id": "mac", "level": "info", "title": "The network sees your card's real address",
            "detail": "Harmless for safety, but it lets the network owner (and anyone logging) recognise your laptop over "
                      "time. 'Stable' gives each network its own made-up address. You may have to click through "
                      "the Wi-Fi login page once after changing it.",
            "fix": ("Use a made-up address here", "mac-stable")}


def firewall_on():
    txt = su.read("/etc/ufw/ufw.conf")
    return bool(re.search(r"^ENABLED=yes", txt, re.M))


def listening():
    """[(proto, addr, port, process)] reachable from other machines (not localhost)."""
    rc, out, _ = su.run(["ss", "-tulnpH"], timeout=6)
    res = []
    for line in out.splitlines():
        p = line.split()
        if len(p) < 5:
            continue
        local = p[4]
        addr, _, port = local.rpartition(":")
        addr = addr.strip("[]").split("%")[0]
        if addr in ("127.0.0.1", "::1", "127.0.0.53", "127.0.0.54") or addr.startswith("127.") or "%lo" in local:
            continue
        if addr.startswith("10.42."):
            continue  # your own hotspot (Phone Keys)
        proc = re.search(r'users:\(\("([^"]+)"', line)
        res.append((p[0], addr or "*", port, proc.group(1) if proc else "system"))
    return sorted(set(res), key=lambda r: (r[0], int(r[2]) if r[2].isdigit() else 0))


KNOWN = {"5353": "mDNS (finding printers / Chromecasts)", "631": "printing", "22": "SSH (remote login)",
         "139": "Windows file sharing", "445": "Windows file sharing", "8080": "a web server (Kodi?)",
         "1716": "KDE Connect", "68": "DHCP (getting an address)", "5355": "LLMNR name lookup",
         str(PHONE_KEYS_PORT): "Phone Keys"}


def check_exposed():
    fw = firewall_on()
    ports = [r for r in listening() if r[2] not in ("68", "67", "546")]
    names = [f"{p[2]}/{p[0]} {KNOWN.get(p[2], p[3])}" for p in ports]
    if not ports:
        return {"id": "ports", "level": "ok", "title": "Nothing is open to the network",
                "detail": "No program is listening for connections from other devices.", "fix": None,
                "ports": []}
    if fw:
        return {"id": "ports", "level": "ok", "title": f"{len(ports)} service(s) listening, firewall blocks them",
                "detail": "Listening: " + "; ".join(names[:6]) + ". The firewall stops other devices reaching them.",
                "fix": None, "ports": ports}
    risky = [p for p in ports if p[2] not in ("5353", "5355")]
    return {"id": "ports", "level": "warn" if risky else "info",
            "title": f"{len(ports)} service(s) reachable by others on this network",
            "detail": "Listening with no firewall: " + "; ".join(names[:6]) + ".",
            "fix": ("Turn on the firewall", "firewall"), "ports": ports}


def check_firewall():
    if firewall_on():
        return {"id": "fw", "level": "ok", "title": "Firewall is on",
                "detail": "Other devices can't connect in (Phone Keys over your own hotspot is allowed).",
                "fix": ("Turn it off", "firewall-off")}
    return {"id": "fw", "level": "warn", "title": "Firewall is off",
            "detail": "On shared Wi-Fi, a firewall stops other people on the network poking at your laptop. Turning it on blocks "
                      "incoming connections only; everything you do still works, and Phone Keys over your hotspot "
                      "stays allowed.", "fix": ("Turn on the firewall", "firewall")}


def run_all():
    wifi = active_wifi()
    out = [check_vpn()]
    vpn_ok = out[0]["level"] == "ok"
    for c in (check_portal(), check_dns(), check_gateway(wifi), check_twin(wifi), check_open(wifi, vpn_ok),
              check_firewall(), check_exposed(), check_mac(wifi)):
        if c:
            out.append(c)
    return wifi, out


def verdict(checks):
    lv = [c["level"] for c in checks]
    if "bad" in lv:
        return "bad", "Not safe right now"
    if "warn" in lv:
        return "warn", "Mostly OK, a few things to fix"
    return "ok", "Looks safe"
