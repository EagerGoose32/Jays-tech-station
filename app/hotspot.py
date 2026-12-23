"""Your own Wi-Fi hotspot, on whichever Wi-Fi card isn't carrying your internet (the built-in one or a
USB adapter). Phone Keys uses the same network, so your phone, watch, VR headset and anything else
all meet on it. Devices on it get internet through the PC."""
import os
import re
import secrets
import time

import sysutil as su

CON = "tech-station-hotspot"


def _default_ssid():
    mid = (su.read("/etc/machine-id") or "0000").strip()
    return "TechStation-" + mid[-4:].upper()


DEFAULT_SSID = _default_ssid()
WIFI_HUB = os.path.join(su.HOME, ".local", "share", "wifi-hub")
CH24 = [1, 6, 11]
CH5 = [36, 40, 44, 48, 149, 153, 157, 161, 165]
DEFAULTS = {"ssid": DEFAULT_SSID, "band": "bg", "channel": 0, "hidden": False, "sec": "wpa2", "radio": "auto",
            "autostart": False}


def conf():
    c = dict(DEFAULTS)
    c.update(su.conf_get("hotspot", {}) or {})
    return c


def save_conf(c):
    su.conf_set("hotspot", {k: c[k] for k in DEFAULTS})


def new_password():
    abc = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # nothing that looks alike
    return "".join(secrets.choice(abc) for _ in range(14))


def _nm(*args, timeout=15):
    return su.run(["nmcli", *args], timeout=timeout)


# ------------------------------------------------------------------ radios
def driver(dev):
    if su.FAKE:
        return su.read(f"/sys/class/net/{dev}/driver_name")
    p = os.path.realpath(f"/sys/class/net/{dev}/device/driver")
    return os.path.basename(p) if os.path.exists(p) else ""


def nice_radio(dev, drv=None):
    return su.nic_name(dev)


def phy_caps(dev):
    """{'ap': bool, '5ghz_ok': [channels allowed for a hotspot], 'no_ir_5': bool}"""
    phy = su.read(f"/sys/class/net/{dev}/phy80211/name")
    rc, out, _ = su.run(["iw", "phy", phy, "info"], timeout=6) if phy else (1, "", "")
    caps = {"ap": False, "ch5": [], "ch24": []}
    m = re.search(r"Supported interface modes:\n((?:\s+\* .+\n)+)", out)
    caps["ap"] = bool(m and re.search(r"\* AP\n", m.group(1) + "\n"))
    for mhz, ch, rest in re.findall(r"\* (\d{4}(?:\.\d)?) MHz \[(\d+)\](.*)", out):
        if "disabled" in rest or "no IR" in rest or "radar" in rest.lower():
            continue
        f, c = float(mhz), int(ch)
        if f < 3000 and c in CH24:
            caps["ch24"].append(c)
        elif 5000 < f < 5900 and c in CH5:
            caps["ch5"].append(c)
    if not out:  # couldn't ask the card: assume the usual
        caps.update(ap=True, ch24=list(CH24), ch5=[])
    return caps


def region():
    rc, out, _ = su.run(["iw", "reg", "get"], timeout=5)
    m = re.search(r"country (\w\w):", out)
    return m.group(1) if m else ""


def radios():
    """[{dev, name, driver, state, conn, internet, ap, ch24, ch5}] for the Wi-Fi cards."""
    rc, out, _ = _nm("-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "dev")
    res = []
    for line in out.splitlines():
        parts = re.split(r"(?<!\\):", line)
        if len(parts) < 4 or parts[1] != "wifi" or parts[0].startswith("p2p"):
            continue
        dev, state, conn = parts[0], parts[2], parts[3].replace("\\:", ":")
        drv = driver(dev)
        caps = phy_caps(dev)
        res.append({"dev": dev, "name": nice_radio(dev, drv), "driver": drv, "state": state, "conn": conn,
                    "internet": state.startswith("connected") and conn != CON, **caps})
    res.sort(key=lambda r: r["name"] != "USB adapter")
    return res


def pick_radio(c, rads=None):
    rads = rads if rads is not None else radios()
    if c["radio"] != "auto":
        return next((r for r in rads if r["dev"] == c["radio"]), None)
    free = [r for r in rads if r["ap"] and not r["internet"] and r["state"] != "unavailable"]
    return free[0] if free else None


# ------------------------------------------------------------------ state
def status():
    """{'on': bool, 'dev', 'ssid', 'ip', 'channel', 'freq', 'band'} for the running hotspot."""
    rc, out, _ = _nm("-t", "-f", "NAME,DEVICE", "con", "show", "--active")
    dev = next((l.rsplit(":", 1)[1] for l in out.splitlines() if l.rsplit(":", 1)[0] == CON), None)
    st = {"on": bool(dev), "dev": dev}
    if not dev:
        return st
    rc, out, _ = _nm("-g", "802-11-wireless.ssid,802-11-wireless.band,802-11-wireless-security.key-mgmt",
                     "con", "show", CON)
    vals = (out.strip().splitlines() + ["", "", ""])[:3]
    st.update(ssid=vals[0], band=vals[1], sec="wpa3" if vals[2] == "sae" else "wpa2")
    rc, out, _ = _nm("-g", "IP4.ADDRESS", "dev", "show", dev)
    st["ip"] = out.strip().split("/")[0] if out.strip() else "10.42.0.1"
    rc, out, _ = su.run(["iw", "dev", dev, "info"], timeout=5)
    m = re.search(r"channel (\d+) \((\d+) MHz\)", out)
    if m:
        st["channel"], st["freq"] = int(m.group(1)), int(m.group(2))
    st["name"] = nice_radio(dev)
    return st


def password():
    rc, out, _ = _nm("-s", "-g", "802-11-wireless-security.psk", "con", "show", CON)
    return out.strip() if rc == 0 else ""


def exists():
    rc, out, _ = _nm("-t", "-f", "NAME", "con", "show")
    return CON in out.splitlines()


def clients(dev):
    """[{mac, ip, name, signal, connected_s, rx, tx}] for devices on the hotspot."""
    if not dev:
        return []
    rc, out, _ = su.run(["iw", "dev", dev, "station", "dump"], timeout=5)
    sta = {}
    cur = None
    for line in out.splitlines():
        m = re.match(r"Station ([0-9a-f:]{17})", line)
        if m:
            cur = sta.setdefault(m.group(1), {"mac": m.group(1)})
            continue
        if cur is None:
            continue
        kv = line.strip().split(":", 1)
        if len(kv) == 2:
            k, v = kv[0].strip(), kv[1].strip()
            if k == "signal":
                cur["signal"] = int(v.split()[0]) if v.split()[0].lstrip("-").isdigit() else None
            elif k == "connected time":
                cur["connected_s"] = int(v.split()[0]) if v.split()[0].isdigit() else 0
            elif k in ("rx bytes", "tx bytes") and v.isdigit():
                cur[k.split()[0]] = int(v)
    leases = {}
    for path in (f"/var/lib/NetworkManager/dnsmasq-{dev}.leases",):
        for line in su.read(path).splitlines():
            p = line.split()
            if len(p) >= 4:
                leases[p[1].lower()] = (p[2], "" if p[3] == "*" else p[3])
    rc, out, _ = su.run(["ip", "neigh", "show", "dev", dev], timeout=4)
    for line in out.splitlines():
        p = line.split()
        if "lladdr" in p:
            mac = p[p.index("lladdr") + 1].lower()
            if mac in sta and mac not in leases:
                leases[mac] = (p[0], "")
    res = []
    for mac, c in sta.items():
        ip, name = leases.get(mac, ("", ""))
        c.update(ip=ip, name=name)
        res.append(c)
    res.sort(key=lambda c: -(c.get("signal") or -100))
    return res


# ------------------------------------------------------------------ start / stop
def auto_channel(band, allowed):
    """The allowed channel with the least Wi-Fi around it, from NetworkManager's last scan (no new scan)."""
    rc, out, _ = _nm("-t", "-f", "CHAN,SIGNAL", "dev", "wifi", "list", "--rescan", "no", timeout=8)
    seen = []
    for line in out.splitlines():
        p = line.split(":")
        if len(p) >= 2 and p[0].isdigit() and p[1].isdigit():
            seen.append((int(p[0]), int(p[1])))

    def load(c):
        if band == "a":
            return sum(sig for ch, sig in seen if ch == c)
        return sum(sig * (5 - abs(ch - c)) / 5 for ch, sig in seen if ch <= 14 and abs(ch - c) < 5)
    prefer = [36, 40, 44, 48, 149, 153, 157, 161, 165] if band == "a" else [6, 1, 11]
    order = [c for c in prefer if c in allowed] or list(allowed)
    return min(order, key=lambda c: (load(c), order.index(c)))


def read_connection():
    """What the saved hotspot connection in NetworkManager is set to (to fill the form the first time)."""
    if not exists():
        return None
    rc, out, _ = _nm("-g", "802-11-wireless.ssid,802-11-wireless.band,802-11-wireless.channel,"
                           "802-11-wireless.hidden,802-11-wireless-security.key-mgmt", "con", "show", CON)
    v = (out.strip().splitlines() + [""] * 5)[:5]
    if not v[0]:
        return None
    return {"ssid": v[0], "band": "a" if v[1] == "a" else "bg", "channel": int(v[2]) if v[2].isdigit() else 0,
            "hidden": v[3] == "yes", "sec": "wpa3" if v[4] == "sae" else "wpa2"}


def _wait_managed(dev):
    for _ in range(20):
        rc, out, _ = _nm("-t", "-f", "DEVICE,STATE", "dev")
        st = next((l.split(":", 1)[1] for l in out.splitlines() if l.split(":", 1)[0] == dev), "")
        if st.startswith(("disconnected", "connected")):
            return True
        time.sleep(0.5)
    return False


def start(c, pw=None):
    """Bring the hotspot up with settings c. Returns (ok, message)."""
    rads = radios()
    r = pick_radio(c, rads)
    if not r:
        busy = ", ".join(f"{x['name']} ({x['conn'] or x['state']})" for x in rads) or "no Wi-Fi cards found"
        return False, ("No free Wi-Fi card for the hotspot: one has to carry your internet and the other hosts "
                       f"the hotspot. Right now: {busy}. Plug in a USB Wi-Fi adapter or turn the other card on.")
    if r["internet"]:
        return False, (f"The {r['name']} card is carrying your internet ({r['conn']}). Pick the other card, "
                       "or Auto.")
    if not r["ap"]:
        return False, f"The {r['name']} card says it can't host a hotspot."
    band = c["band"]
    ch = int(c.get("channel") or 0)
    allowed = r["ch5"] if band == "a" else CH24
    if band == "a" and not allowed:
        return False, ("5 GHz isn't allowed on that card until Linux knows your country. Press 'Set my "
                       "region' (one-time), or use 2.4 GHz.")
    picked = ""
    if ch not in allowed:
        # NetworkManager refuses channel 0 ("auto") in a saved hotspot, so Auto means: we pick the quietest
        # allowed channel from the last scan, right now.
        ch = auto_channel(band, allowed)
        picked = " (Auto picked the quietest)"
    pw = pw or (password() if exists() else "") or new_password()
    if len(pw) < 8 or len(pw) > 63:
        return False, "The password needs 8 to 63 characters."
    if not re.fullmatch(r"[^\x00-\x1f]{1,32}", c["ssid"]) or len(c["ssid"].encode()) > 32:
        return False, "The name can be up to 32 characters."
    dev = r["dev"]
    parked = r["state"].startswith("unmanaged")
    if parked:
        _nm("dev", "set", dev, "managed", "yes")
        _wait_managed(dev)
        su.conf_set("hotspot_parked", dev)
    sec = (["wifi-sec.key-mgmt", "sae", "wifi-sec.pmf", "required"] if c["sec"] == "wpa3"
           else ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.pmf", "optional", "wifi-sec.proto", "rsn",
                 "wifi-sec.pairwise", "ccmp", "wifi-sec.group", "ccmp"])
    props = ["connection.interface-name", dev, "connection.autoconnect", "no",
             "802-11-wireless.ssid", c["ssid"], "802-11-wireless.mode", "ap",
             "802-11-wireless.band", band, "802-11-wireless.channel", str(ch),
             "802-11-wireless.hidden", "yes" if c["hidden"] else "no",
             "802-11-wireless.powersave", "2",
             "802-11-wireless.cloned-mac-address", "permanent",  # "made-up address" is for joining, and trips some cards here
             "ipv4.method", "shared", "ipv6.method", "ignore", *sec, "wifi-sec.psk", pw]
    if exists():
        _nm("con", "down", CON, timeout=15)
        rc, out, err = _nm("con", "modify", CON, *props)
    else:
        rc, out, err = _nm("con", "add", "type", "wifi", "con-name", CON, "ifname", dev, "ssid", c["ssid"], *props)
    if rc != 0:
        _repark(dev, parked)
        return False, "NetworkManager didn't take the settings: " + (err or out).strip().splitlines()[-1]
    rc, out, err = _nm("--wait", "30", "con", "up", CON, "ifname", dev, timeout=40)
    if rc != 0:
        _repark(dev, parked)
        msg = (err or out).strip().splitlines()
        hint = (" WPA3 needs a card and driver that support it: try WPA2." if c["sec"] == "wpa3" else
                " Try the other card, 2.4 GHz, or channel Auto.")
        return False, "The hotspot didn't start: " + (msg[-1] if msg else "no reason given") + "." + hint
    st = status()
    where = (f"channel {st.get('channel') or ch}" + picked) + (" · 5 GHz" if band == "a" else " · 2.4 GHz")
    return True, f"Hotspot '{c['ssid']}' is up on the {r['name']} card, {where}. PC address {st.get('ip', '10.42.0.1')}."


def _repark(dev, parked):
    if parked and os.path.isdir(WIFI_HUB):
        _nm("dev", "set", dev, "managed", "no")
        su.conf_set("hotspot_parked", None)


def stop():
    st = status()
    if not st["on"]:
        return True, "The hotspot wasn't running."
    rc, out, err = _nm("con", "down", CON, timeout=20)
    if rc != 0:
        return False, (err or out).strip() or "Couldn't stop it."
    parked = su.conf_get("hotspot_parked")
    if parked and parked == st["dev"]:
        _repark(parked, True)  # give the spare card back to Wi-Fi Hub the way it was
    return True, "Hotspot stopped."


def change_password(c, pw):
    """New password (everyone has to rejoin). Restarts the hotspot if it was on."""
    if not 8 <= len(pw) <= 63:
        return False, "The password needs 8 to 63 characters."
    if not exists():
        return False, "Start the hotspot once first: it makes its password then."
    was_on = status()["on"]
    rc, out, err = _nm("con", "modify", CON, "wifi-sec.psk", pw)
    if rc != 0:
        return False, (err or out).strip()
    if was_on:
        return start(c, pw)
    return True, "New password saved."


def qr_text(ssid, pw, hidden, sec):
    def esc(s):
        return re.sub(r'([\\;,:"])', r"\\\1", s)
    t = "SAE" if sec == "wpa3" else "WPA"
    return f"WIFI:T:{t};S:{esc(ssid)};P:{esc(pw)};" + ("H:true;" if hidden else "") + ";"


def qr_png(text, scale=7):
    """PNG bytes of a QR code (qrencode reads the text from stdin, so the password never hits argv)."""
    import subprocess
    try:
        p = subprocess.run(["qrencode", "-o", "-", "-t", "PNG", "-s", str(scale), "-m", "2",
                            "--foreground=15131A", "--background=FFFFFF"], input=text.encode(),
                           capture_output=True, timeout=10)
        return p.stdout if p.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None
