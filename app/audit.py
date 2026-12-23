"""How private is this PC? Looks at its settings and says what could be better, with a score. No windows in here.

It only looks: nothing is sent anywhere, and nothing changes unless you flip one of SWITCHES. What it can't check is
"unknown", is shown as that, and is left out of the score, because a guess that looks like a pass is worse than no answer.
File names are never listed, only counted, so a screenshot of the page gives nothing away."""
import getpass
import glob
import ipaddress
import json
import os
import re
import shutil
import socket
import stat

import netcheck as nc
import sysutil as su

WHO = [("network", "The network you're on"), ("apps", "Companies and programs"), ("people", "Someone at your PC")]
WORTH = {"ok": 1.0, "warn": 0.4, "bad": 0.0}
NM_CHECK_CONF = "/etc/NetworkManager/conf.d/90-jays-tech-station-connectivity.conf"
RECENT = os.path.join(su.HOME, ".local", "share", "recently-used.xbel")
THUMBS = os.path.join(su.HOME, ".cache", "thumbnails")


def row(rid, who, level, title, detail, weight=0, fix=None):
    """level: ok, warn, bad, info (your call, never scored) or unknown. fix: (button text, action) or None."""
    return {"id": rid, "who": who, "level": level, "title": title, "detail": detail, "weight": weight, "fix": fix}


# ---------------------------------------------------------------- system settings you can switch here
def _desktop():
    d = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    return "org.cinnamon" if "cinnamon" in d else "org.gnome" if "gnome" in d or "unity" in d else ""


def _gs(schema, key):
    """A desktop setting as text, or None if this desktop doesn't have it."""
    if not _desktop():
        return None
    rc, out, _ = su.run(["gsettings", "get", f"{_desktop()}.{schema}", key], timeout=5)
    return out.strip().split()[-1] if rc == 0 and out.strip() else None  # numbers come as "uint32 300"


def _gs_set(schema, key, value):
    rc, out, err = su.run(["gsettings", "set", f"{_desktop()}.{schema}", key, value], timeout=5)
    return rc == 0, "Changed." if rc == 0 else (err or out).strip()[:140]


def _flag(schema, key, private):
    """A yes/no desktop setting, where `private` ("true" or "false") is the private one."""
    other = "false" if private == "true" else "true"

    def get():
        v = _gs(schema, key)
        return None if v not in ("true", "false") else v == private
    return get, lambda on: _gs_set(schema, key, private if on else other)


def _idle_get():
    v = _gs("desktop.session", "idle-delay")
    return None if v is None or not v.isdigit() else 0 < int(v) <= 900


def _idle_set(on):
    if on:
        su.conf_set("audit_idle_before", _gs("desktop.session", "idle-delay"))
        return _gs_set("desktop.session", "idle-delay", "600")
    before = str(su.conf_get("audit_idle_before") or "0")
    return _gs_set("desktop.session", "idle-delay", before if before.isdigit() and not 0 < int(before) <= 900 else "0")


def _home_get():
    return not stat.S_IMODE(os.stat(su.HOME).st_mode) & stat.S_IRWXO


def _home_set(on):
    mode = stat.S_IMODE(os.stat(su.HOME).st_mode)
    try:
        os.chmod(su.HOME, mode & ~stat.S_IRWXO if on else mode | stat.S_IROTH | stat.S_IXOTH)
    except OSError as e:
        return False, str(e)
    return True, "Only you can open your home folder now." if on else "Other accounts can look in your home folder again."


HOST_KEYS = ("ipv4.dhcp-send-hostname", "ipv6.dhcp-send-hostname")


def _name_get():
    con = nc.active_wifi().get("con")
    if not con:
        return None
    rc, out, _ = su.run(["nmcli", "-g", ",".join(HOST_KEYS), "con", "show", con], timeout=5)
    said = out.split()
    return None if rc != 0 or len(said) != 2 else all(v in ("no", "false", "0") for v in said)


def _name_set(on):
    con = nc.active_wifi().get("con")
    if not con:
        return False, "You're not on Wi-Fi right now."
    args = [x for k in HOST_KEYS for x in (k, "no" if on else "yes")]
    rc, out, err = su.run(["nmcli", "con", "modify", con, *args], timeout=10)
    return rc == 0, f"Changed for '{con}'. It counts from the next time you connect." if rc == 0 else (err or out).strip()[:140]


def _probe_get():
    rc, out, _ = su.run(["busctl", "get-property", "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager",
                         "org.freedesktop.NetworkManager", "ConnectivityCheckEnabled"], timeout=5)
    return {"b true": False, "b false": True}.get(out.strip()) if rc == 0 else None


def _wifi_get():
    if not any(os.path.isdir(f"/sys/class/net/{d}/wireless") for d in su.listdir("/sys/class/net")):
        return None
    return su.exists(nc.WIFI_ADDRESS_CONF)


def _root(verb):
    return lambda on: su.helper(verb, "on" if on else "off")


class Switch:
    """One system setting. get() is True (private), False, or None if this PC doesn't have it."""

    def __init__(self, sid, who, title, hint, weight, get, put, admin=False):
        self.id, self.who, self.title, self.hint, self.weight = sid, who, title, hint, weight
        self.get, self.set, self.admin = get, put, admin


SWITCHES = [
    Switch("firewall", "network", "Firewall", "Stops other devices on the network connecting to this PC. Everything you do "
           "yourself still works.", 10, nc.firewall_on, _root("firewall"), True),
    Switch("wifi-address", "network", "Made-up address on every Wi-Fi", "Each network sees a different made-up address, so your "
           "PC can't be recognised from one to the next. A network that only lets in known devices, or has a login page, may "
           "ask you to sign in again.", 8, _wifi_get, _root("wifi-address"), True),
    Switch("pc-name", "network", "Keep your PC's name from this Wi-Fi", "Normally your PC introduces itself by name to every "
           "network it joins. This is for the Wi-Fi you're on now.", 4, _name_get, _name_set),
    Switch("connectivity", "network", "No \"is the internet up?\" checks", "Linux asks a web server every few minutes if you're "
           "online, which shows it your internet address. Without it, login pages on hotel or café Wi-Fi won't pop up by "
           "themselves. Your call, so it's not in the score.", 0, _probe_get, _root("connectivity"), True),
    Switch("lock", "people", "Ask for your password after the screen turns off", "Without it, anyone can wake the screen and "
           "carry on as you.", 10, *_flag("desktop.screensaver", "lock-enabled", "true")),
    Switch("idle", "people", "Turn the screen off by itself", "After 10 minutes. Together with the one above, it locks when you "
           "walk away and forget.", 6, _idle_get, _idle_set),
    Switch("suspend", "people", "Lock when it goes to sleep", "So opening the lid asks for your password.", 6,
           *_flag("settings-daemon.plugins.power", "lock-on-suspend", "true")),
    Switch("recent", "people", "Don't keep a list of recent files", "The Recent list in menus and file windows stays empty.", 3,
           *_flag("desktop.privacy", "remember-recent-files", "false")),
    Switch("home", "people", "Close your home folder to other accounts", "Only matters if someone else has an account on this "
           "PC, but costs nothing.", 5, _home_get, _home_set),
]


# ---------------------------------------------------------------- things it can only look at
def look_vpn():
    c = nc.check_vpn()
    level = "warn" if c["title"] == "VPN is off" else c["level"]  # not having one is a choice; one that isn't used is a fault
    return row("vpn", "network", level, c["title"], c["detail"], 10, c["fix"])


VPN_ITSELF = re.compile(r"openvpn|charon|proton|mullvad|nordvpn|wireguard|tailscale", re.I)


def around_vpn():
    """{program: how many} connections to the internet that don't use the VPN. None if there's no VPN in use."""
    r = nc._j(["ip", "-j", "route", "get", "1.1.1.1"])
    if not r or not nc._in_vpn(r[0].get("dev", "")):
        return None
    mine = {i.get("local"): a.get("ifname", "") for a in nc._j(["ip", "-j", "addr"]) for i in a.get("addr_info", [])}
    rc, out, err = su.run(["ss", "-Htunp"], timeout=6)
    if rc != 0:
        raise OSError(err or "ss didn't answer")
    found = {}
    for line in out.splitlines():
        p = line.split()
        if len(p) < 6 or p[1] != "ESTAB":
            continue
        here, there = (re.sub(r"%.*", "", x.rpartition(":")[0].strip("[]")).replace("::ffff:", "") for x in p[4:6])
        try:
            if not ipaddress.ip_address(there).is_global or ipaddress.ip_address(there).is_multicast:
                continue
        except ValueError:
            continue
        name = re.search(r'\(\("([^"]+)"', line)
        name = name[1] if name else "a system program"
        if mine.get(here) and not nc._in_vpn(mine[here]) and not VPN_ITSELF.search(name):
            found[name] = found.get(name, 0) + 1
    return found


def look_around_vpn():
    f = around_vpn()
    if f is None:
        return None
    if not f:
        return row("bypass", "apps", "ok", "Nothing is going around your VPN", "Every open connection to the internet uses it.", 10)
    names = ", ".join(sorted(f, key=lambda n: -f[n])[:6])
    return row("bypass", "apps", "bad", f"{len(f)} program{'' if len(f) == 1 else 's'} going around your VPN",
               f"{names}. Whoever they talk to sees your real address. If it was already running when the VPN came on, "
               "restart it. If it comes back, look for a network or \"interface\" setting in that program.", 10)


def look_ports():
    c = nc.check_exposed()
    return row("ports", "network", c["level"], c["title"], c["detail"], 6 if c["level"] != "info" else 0)


def look_pc_name():
    host, me = socket.gethostname().lower(), getpass.getuser().lower()
    real = su.run(["getent", "passwd", me], timeout=5)[1].split(":")
    words = {me} | {w for w in re.split(r"\W+", real[4].lower() if len(real) > 4 else "") if w}
    if any(len(w) >= 3 and w in host for w in words):
        return row("hostname", "network", "warn", "Your PC's name has your name in it", "Networks you join, and Bluetooth devices "
                   "nearby, can see it. To change it, in a terminal: hostnamectl set-hostname a-new-name", 3)
    return row("hostname", "network", "ok", "Your PC's name doesn't give you away", "It doesn't contain your name.", 3)


def look_reporters():
    pkgs = su.run(["dpkg-query", "-W", "-f", "${Package} ${db:Status-Status}\n", "whoopsie", "popularity-contest",
                   "ubuntu-report", "ubuntu-insights"], timeout=8)[1]
    have = {p[0] for p in (line.split() for line in pkgs.splitlines()) if len(p) == 2 and p[1] == "installed"}
    on = []
    if "popularity-contest" in have and re.search(r'^PARTICIPATE="?yes', su.read("/etc/popularity-contest.conf"), re.M):
        on.append("a weekly list of your installed programs (popularity-contest)")
    if "whoopsie" in have and "enabled" in su.run(["systemctl", "is-enabled", "whoopsie.path", "whoopsie.service"],
                                                  timeout=5)[1].split():
        on.append("crash reports (whoopsie)")
    if on:
        return row("reports", "apps", "warn", "This PC sends reports", f"It can send {' and '.join(on)}. To stop it, remove "
                   "that package in Software Manager.", 6)
    asks = have & {"ubuntu-report", "ubuntu-insights"}
    return row("reports", "apps", "ok", "No usage or crash reports go out", "None of the usual Ubuntu reporters is switched on." +
               (f" {' and '.join(sorted(asks))} is installed, but only sends if you said yes when it asked." if asks else ""), 6)


def look_mic_and_camera():
    using = set()
    rc, out, _ = su.run(["pactl", "-f", "json", "list", "source-outputs"], timeout=5)
    if rc != 0:
        raise OSError("the sound system didn't say who's using the microphone")
    for s in json.loads(out or "[]"):
        p = s.get("properties", {})
        if "peak detect" not in p.get("media.name", "").lower():
            using.add(f"{p.get('application.name') or p.get('application.process.binary') or 'something'} (sound)")
    for fd in glob.glob("/proc/[0-9]*/fd/*"):
        try:
            if os.readlink(fd).startswith("/dev/video"):
                using.add(su.read(f"/proc/{fd.split('/')[2]}/comm", "something") + " (camera)")
        except OSError:
            pass
    if using:
        return row("listening", "apps", "info", "Microphone or camera in use right now", f"{', '.join(sorted(using))}. Fine if "
                   "that's you. Recording what's playing on the PC shows up here too.")
    return row("listening", "apps", "info", "Microphone and camera are quiet", "None of your programs is using them right now.")


def look_flatpaks():
    if not shutil.which("flatpak") and not su.FAKE:
        return None
    rc, out, err = su.run(["flatpak", "list", "--app", "--columns=application"], timeout=10)
    if rc != 0:
        raise OSError(err)
    apps, wide = out.split(), []
    for a in apps[:80]:
        said = su.run(["flatpak", "info", "--show-permissions", a], timeout=5)[1]
        fs = re.search(r"^filesystems=(.*)$", said, re.M)
        if fs and any(x.split(":")[0] in ("host", "home") for x in fs[1].split(";")):
            wide.append(a.rsplit(".", 1)[-1])
    if not apps:
        return None
    if wide:
        return row("flatpaks", "apps", "info", f"{len(wide)} of {len(apps)} Flatpak apps can open all your files",
                   f"{', '.join(sorted(wide)[:8])}{'…' if len(wide) > 8 else ''}. Some need it. The free app Flatseal lets you "
                   "take it away. Normal (non-Flatpak) programs can always open your files.")
    return row("flatpaks", "apps", "info", "No Flatpak app can open all your files", "Normal programs always can, though.")


def look_autostart():
    n = [f for f in su.listdir(os.path.join(su.HOME, ".config", "autostart")) if f.endswith(".desktop")]
    return row("autostart", "apps", "info", f"{len(n)} program{'' if len(n) == 1 else 's'} you or an app set to start at login",
               "See them in the menu under Startup Applications. Turn off what you don't recognise.")


def look_disk():
    kind = su.run(["findmnt", "-no", "FSTYPE", "--target", su.HOME], timeout=5)[1].strip()
    if kind in ("ecryptfs", "fuse.gocryptfs", "fuse.cryfs"):
        return row("disk", "people", "ok", "Your files are encrypted", "Your home folder is unreadable without your password.", 12)
    src = su.run(["findmnt", "-no", "SOURCE", "--target", su.HOME], timeout=5)[1].strip().split("[")[0]
    rc, out, _ = su.run(["lsblk", "-s", "-n", "-l", "-o", "TYPE", src], timeout=5) if src.startswith("/dev/") else (1, "", "")
    if rc != 0 or not out.strip():
        raise OSError("couldn't tell what kind of drive your files are on")
    if "crypt" in out.split():
        return row("disk", "people", "ok", "Your drive is encrypted", "Someone who steals this PC can't read your files.", 12)
    return row("disk", "people", "warn", "Your drive isn't encrypted", "Someone who takes this PC, or the drive out of it, can read "
               "everything without your password. It can only be switched on while installing Linux (\"Encrypt the new Linux Mint "
               "installation\"), so keep it in mind for next time.", 12)


def look_autologin():
    files = ["/etc/lightdm/lightdm.conf", *("/etc/lightdm/lightdm.conf.d/" + f for f in su.listdir("/etc/lightdm/lightdm.conf.d"))]
    text = "\n".join(su.read(f) for f in files)
    gdm = su.read("/etc/gdm3/custom.conf")
    if not su.exists("/etc/lightdm") and not gdm:
        raise OSError("don't know this PC's login screen")
    if re.search(r"^\s*autologin-user\s*=\s*\S", text, re.M) or re.search(r"^\s*AutomaticLoginEnable\s*=\s*true", gdm, re.M | re.I):
        return row("autologin", "people", "bad", "It logs in without a password", "Switching the PC on is enough to get to your "
                   "files. In the menu: Login Window → Users → Automatic login, and clear the name.", 8)
    return row("autologin", "people", "ok", "Logging in needs your password", "Automatic login is off.", 8)


def look_traces():
    n = su.read(RECENT).count("<bookmark ")
    t = sum(len(f) for _r, _d, f in os.walk(THUMBS))
    if not n and not t:
        return row("traces", "people", "info", "No recent files or picture previews kept", "Nothing to clean up.")
    return row("traces", "people", "info", f"{n} recent files and {t} picture previews", "Previews of pictures and videos stay even "
               "after you delete the originals. Linux makes new ones as you browse.", 0, ("Clear them", "traces"))


LOOKS = [("VPN", "network", 10, look_vpn), ("Open ports", "network", 6, look_ports), ("PC name", "network", 3, look_pc_name),
         ("Programs going around the VPN", "apps", 0, look_around_vpn), ("Usage reports", "apps", 6, look_reporters),
         ("Microphone and camera", "apps", 0, look_mic_and_camera), ("Flatpak permissions", "apps", 0, look_flatpaks),
         ("Startup programs", "apps", 0, look_autostart), ("Drive encryption", "people", 12, look_disk),
         ("Automatic login", "people", 8, look_autologin), ("Recent files", "people", 0, look_traces)]


# ---------------------------------------------------------------- all of it
def run_all():
    """{"rows": what it saw, "switches": {id: True/False}, "score": 0-100 or None, "skipped": how many it couldn't check}"""
    rows, states = [], {}
    for name, who, weight, fn in LOOKS:
        try:
            r = fn()
        except Exception as e:  # noqa: BLE001 - one check that trips must not take the page down, or pass for a good answer
            r = row(name, who, "unknown", f"{name}: couldn't check", f"{e}"[:160] or type(e).__name__, weight)
        if r:
            rows.append(r)
    for s in SWITCHES:
        try:
            v = s.get()
        except Exception as e:  # noqa: BLE001
            rows.append(row(s.id, s.who, "unknown", f"{s.title}: couldn't check", f"{e}"[:160], s.weight))
            continue
        if v is not None:
            states[s.id] = v
    if not _desktop():
        rows.append(row("desktop", "people", "unknown", "Screen lock: couldn't check", "Tech Station can read these settings on "
                        "Cinnamon and GNOME. Look in your desktop's own screen lock settings.", 22))
    return {"rows": rows, "switches": states, **tally(rows, states)}


def tally(rows, states):
    """The score: how much of what it could check is set the private way, weighted. None if it could check too little."""
    parts = {r["id"]: (r["weight"], WORTH[r["level"]]) for r in rows if r["weight"] and r["level"] in WORTH}
    parts.update({s.id: (s.weight, 1.0 if states[s.id] else 0.0) for s in SWITCHES if s.weight and s.id in states})
    skipped = [r for r in rows if r["level"] == "unknown"]
    total, lost = sum(w for w, _v in parts.values()), sum(r["weight"] for r in skipped)
    points = {i: 100 * w * (1 - v) / total for i, (w, v) in parts.items()} if total else {}
    score = None
    if total and total >= 1.5 * lost:
        score = int(100 - sum(points.values()) + 1e-6)  # rounds down: 100 means everything
        if any(r["level"] == "bad" and r["weight"] for r in rows):
            score = min(score, 69)  # a good score must not hide a red one
    return {"score": score, "skipped": len(skipped), "points": {i: round(p) for i, p in points.items() if p > 0}}


def verdict(score):
    if score is None:
        return "Couldn't check enough to score"
    return ("Buttoned up" if score >= 90 else "Pretty private" if score >= 70 else "Leaky" if score >= 45 else "Wide open")


def clear_traces():
    if os.path.exists(RECENT):
        os.remove(RECENT)
    shutil.rmtree(THUMBS, ignore_errors=True)
