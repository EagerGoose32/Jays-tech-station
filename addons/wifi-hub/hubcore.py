"""Wi-Fi Hub core — talks to NetworkManager (nmcli) and iw. No GUI code in here.

Swapping model:
  * the adapter in use is "managed" by NetworkManager and connected
  * the other adapter is parked ("unmanaged") so it can't grab the network
  * runtime-only, so a background watcher re-applies your choice at login
"""
import fcntl
import json
import math
import os
import re
import subprocess
import threading
import time
from pathlib import Path

APP = "wifi-hub"
CONFIG_DIR = Path.home() / ".config" / APP
CONFIG_PATH = CONFIG_DIR / "config.json"
STATE_DIR = Path.home() / ".cache" / APP
LOG_PATH = STATE_DIR / "watch.log"
AUTOSTART = Path.home() / ".config" / "autostart" / "wifi-hub-watch.desktop"

USB_DRIVERS = {"mt7921u"}  # known USB Wi-Fi chips (MediaTek MT7921)
ROLES = ("usb", "onboard")
ROLE_LABEL = {"usb": "USB Wi-Fi adapter", "onboard": "Onboard Wi-Fi"}
ROLE_SHORT = {"usb": "USB adapter", "onboard": "Onboard"}

DEFAULTS = {
    "preferred": "usb",      # which adapter you want to be on
    "auto_fallback": True,    # USB adapter unplugged -> jump to onboard
    "auto_return": True,      # USB adapter plugged back in -> jump back
    "last_conn": None,        # UUID of the Wi-Fi network last moved
    "usb_iface": None,       # optional manual override, e.g. "wlx001122334455"
    "onboard_iface": None,    # optional manual override, e.g. "wlo1"
    "bt_mode": "both",        # Bluetooth: "onboard", "usb" or "both"
    "bt_off": {},             # radios you switched off yourself: {address: when}
}
BT_MODES = ("onboard", "usb", "both")
BT_MODE_LABEL = {"onboard": "Onboard Bluetooth only", "usb": "USB adapter Bluetooth only", "both": "Both on"}


# ---------------------------------------------------------------- config
_last = {}  # the settings we last read or saved
_told = -1e9  # when we last said that saving went wrong


def read_config():
    """The settings. An OSError if the file is there but can't be read, a ValueError if it's damaged. Never save the defaults
    over it because of the first one."""
    global _last
    cfg = dict(DEFAULTS)
    try:
        got = json.loads(CONFIG_PATH.read_text())
    except FileNotFoundError:
        return cfg
    if not isinstance(got, dict):
        raise ValueError("not a list of settings")
    cfg.update(got)
    _last = dict(cfg)
    return cfg


def load_config():
    """The settings, or what we last knew if they can't be read right now."""
    try:
        return read_config()
    except (OSError, ValueError):
        return {**DEFAULTS, **_last}


def keep_damaged():
    """Keep a damaged settings file next to the new one."""
    changed = time.strftime("%Y-%m-%d-%H%M%S", time.localtime(CONFIG_PATH.stat().st_mtime))
    n = 1
    while True:
        kept = CONFIG_PATH.with_name(f"{CONFIG_PATH.name}.damaged-{changed}" + (f"-{n}" if n > 1 else ""))
        try:
            os.link(CONFIG_PATH, kept)
            return kept
        except FileExistsError:
            if kept.samefile(CONFIG_PATH):  # kept already, but the save after it didn't work
                return kept
            n += 1


def save_config(cfg):
    global _last
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2))
    os.replace(tmp, CONFIG_PATH)
    _last = dict(cfg)


def update_config(**changes):
    """Change some settings. If that can't be saved, the file stays as it is and you get a notification."""
    kept = None
    try:
        try:
            cfg = read_config()
        except ValueError:
            kept, cfg = keep_damaged(), load_config()
        cfg.update(changes)
        save_config(cfg)
    except OSError as e:
        couldnt_save(e)
        return {**load_config(), **changes}
    if kept:
        log(f"the settings file was damaged. It's kept as {kept.name}")
    return cfg


def couldnt_save(e):
    global _told
    text = f"Your settings file can't be read or saved right now ({e.strerror or e}). It's left as it was."
    if time.monotonic() - _told > 300:  # the watcher tries every few seconds
        _told = time.monotonic()
        log(text)
        threading.Thread(target=notify, args=("Wi-Fi Hub couldn't save that", text)).start()  # can take seconds


def other_role(role):
    return "onboard" if role == "usb" else "usb"


# ---------------------------------------------------------------- helpers
def run(cmd, timeout=20):
    """Run a command, never raise. Returns (returncode, stdout, stderr)."""
    env = dict(os.environ, LC_ALL="C.UTF-8", LANGUAGE="")  # English, so parsing works, but with ’ and é left alone
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout, env=env)
        return p.returncode, p.stdout, p.stderr.strip()
    except FileNotFoundError:
        return 127, "", f"{cmd[0]} is not installed"
    except subprocess.TimeoutExpired:
        return 124, "", f"'{' '.join(cmd[:4])}' timed out"


def split_terse(line):
    """Split one line of `nmcli -t` output (colons inside values are escaped as \\:)."""
    parts = re.findall(r"((?:\\.|[^:\\])*)(?::|$)", line)
    parts = parts[:-1] if len(parts) > 1 and not line.endswith(":") else parts  # findall adds an empty match at the end
    return [re.sub(r"\\(.)", r"\1", p) for p in parts]


def log(msg):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] {msg}"
    print(line, flush=True)
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > 256_000:
            os.replace(LOG_PATH, LOG_PATH.with_suffix(".old"))
        with open(LOG_PATH, "a") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def notify(title, body):
    run(["notify-send", "-a", "Wi-Fi Hub", "-i", "network-wireless", title, body], timeout=5)


class FileLock:
    """Cross-process lock so the GUI and the watcher never swap at the same time."""

    def __init__(self, name):
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.path = STATE_DIR / f"{name}.lock"
        self.fh = None

    def acquire(self, blocking=True):
        self.fh = open(self.path, "w")
        try:
            fcntl.flock(self.fh, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
            return True
        except BlockingIOError:
            self.fh.close()
            self.fh = None
            return False

    def release(self):
        if self.fh:
            fcntl.flock(self.fh, fcntl.LOCK_UN)
            self.fh.close()
            self.fh = None

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


# ---------------------------------------------------------------- hardware
def _link_name(path):
    return os.path.basename(os.path.realpath(path)) if os.path.exists(path) else ""


def wifi_ifaces():
    base = Path("/sys/class/net")
    if not base.exists():
        return []
    return [d.name for d in sorted(base.iterdir())
            if (d / "wireless").exists() or (d / "phy80211").exists()]


def iface_driver(iface):
    return _link_name(f"/sys/class/net/{iface}/device/driver")


def iface_bus(iface):
    return _link_name(f"/sys/class/net/{iface}/device/subsystem")  # "usb" or "pci"


def detect(cfg=None):
    """Work out which interface is the USB adapter and which is the onboard card."""
    cfg = cfg or load_config()
    ifaces = wifi_ifaces()
    usbad = cfg.get("usb_iface") if cfg.get("usb_iface") in ifaces else None
    onboard = cfg.get("onboard_iface") if cfg.get("onboard_iface") in ifaces else None
    for i in ifaces:
        if usbad is None and i != onboard and (iface_driver(i) in USB_DRIVERS or iface_bus(i) == "usb"):
            usbad = i
    for i in ifaces:
        if onboard is None and i != usbad and iface_bus(i) != "usb":
            onboard = i
    return {"usb": usbad, "onboard": onboard}


LISTEN_RULES = Path("/etc/udev/rules.d/90-jays-tech-station-listen-only.rules")


def listen_only(iface):
    """Tech Station's Scan Lab can set a card aside for listening. Then it's not ours to put online."""
    try:
        phy = os.path.basename(os.path.realpath(f"/sys/class/net/{iface}/phy80211"))
        mac = Path(f"/sys/class/ieee80211/{phy}/macaddress").read_text().strip().lower()
        return bool(iface and mac) and f'"{mac}"' in LISTEN_RULES.read_text()
    except OSError:
        return False


def vendor_hint(driver):
    d = driver or ""
    if d.startswith("iwl"):
        return "Intel"
    if d.startswith(("rtw", "rtl", "r8")):
        return "Realtek"
    if d.startswith("ath"):
        return "Qualcomm Atheros"
    if d.startswith("mt7"):
        return "MediaTek"
    if d.startswith(("brcm", "b43", "wl")):
        return "Broadcom"
    return ""


# ---------------------------------------------------------------- NetworkManager
def nm_running():
    rc, out, _ = run(["nmcli", "-t", "-f", "RUNNING", "general"], timeout=5)
    return rc == 0 and "running" in out


def device_states():
    """{iface: {"type", "state", "connection"}} for every device NM knows."""
    rc, out, _ = run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"], timeout=8)
    res = {}
    if rc != 0:
        return res
    for line in out.splitlines():
        f = split_terse(line)
        if len(f) >= 4:
            res[f[0]] = {"type": f[1], "state": f[2],
                         "connection": f[3] if f[3] not in ("", "--") else None}
    return res


def active_conn_uuid(iface):
    rc, out, _ = run(["nmcli", "-g", "GENERAL.CON-UUID", "device", "show", iface], timeout=8)
    u = out.strip()
    return u if rc == 0 and u and u != "--" else None


def wifi_connections():
    """Saved Wi-Fi networks, most recently used first."""
    rc, out, _ = run(["nmcli", "-t", "-f", "NAME,UUID,TYPE,TIMESTAMP", "connection", "show"], timeout=8)
    conns = []
    if rc != 0:
        return conns
    for line in out.splitlines():
        f = split_terse(line)
        if len(f) >= 4 and f[2] in ("802-11-wireless", "wifi"):
            try:
                ts = int(f[3])
            except ValueError:
                ts = 0
            conns.append({"name": f[0], "uuid": f[1], "ts": ts})
    return sorted(conns, key=lambda c: c["ts"], reverse=True)


def hosting_hotspot(iface):
    """True if `iface` is running a hotspot (AP mode, e.g. a private link for your phone)
    rather than carrying your internet. Such an adapter is busy, not parked."""
    if not iface:
        return False
    uuid = active_conn_uuid(iface)
    if not uuid:
        return False
    rc, out, _ = run(["nmcli", "-g", "802-11-wireless.mode", "connection", "show", uuid], timeout=8)
    return rc == 0 and out.strip() == "ap"


def stop_hotspot(iface, say=lambda m: None):
    uuid = active_conn_uuid(iface)
    if uuid:
        say(f"Stopping the hotspot on {iface}…")
        run(["nmcli", "connection", "down", "uuid", uuid], timeout=20)
        notify("Hotspot stopped", f"{iface} is needed for internet, so the private hotspot was turned off.")


def conn_ifname(uuid):
    rc, out, _ = run(["nmcli", "-g", "connection.interface-name", "connection", "show", uuid], timeout=8)
    return out.strip() if rc == 0 else ""


def wait_state(iface, wanted, timeout=15):
    end = time.time() + timeout
    st = ""
    while time.time() < end:
        st = device_states().get(iface, {}).get("state", "")
        if any(st.startswith(w) for w in wanted):
            return st
        time.sleep(0.5)
    return st


def config_locks(iface):
    """NetworkManager config files that permanently unmanage this interface."""
    files = sorted(Path("/etc/NetworkManager/conf.d").glob("*.conf"))
    files.append(Path("/etc/NetworkManager/NetworkManager.conf"))
    hits = []
    for f in files:
        try:
            txt = f.read_text(errors="ignore")
        except OSError:
            continue
        for line in txt.splitlines():
            if line.strip().startswith("unmanaged-devices") and iface in line:
                hits.append(str(f))
                break
    return hits


# ---------------------------------------------------------------- link info (iw)
def band_of(freq):
    if freq < 3000:
        return "2.4 GHz"
    if freq < 5925:
        return "5 GHz"
    return "6 GHz"


def channel_of(freq):
    f = int(round(freq))
    if f == 2484:
        return 14
    if 2412 <= f <= 2472:
        return (f - 2407) // 5
    if 5000 < f < 5925:
        return (f - 5000) // 5
    if f >= 5955:
        return (f - 5950) // 5
    return None


def wifi_gen(extra):
    if "EHT-" in extra:
        return "Wi-Fi 7"
    if "HE-" in extra:
        return "Wi-Fi 6"
    if "VHT-" in extra:
        return "Wi-Fi 5"
    if "MCS" in extra:
        return "Wi-Fi 4"
    return "legacy"


def nss_of(extra):
    m = re.search(r"(?:EHT|HE|VHT)-NSS (\d+)", extra)
    if m:
        return int(m.group(1))
    m = re.search(r"\bMCS (\d+)", extra)  # 802.11n: MCS 0-7 = 1 stream, 8-15 = 2 ...
    if m:
        return int(m.group(1)) // 8 + 1
    return None


def iw_text(name):
    """A network's name the way iw writes it (\\xe2\\x80\\x99 for ’) as people, and nmcli, write it."""
    raw = re.sub(rb"\\x([0-9a-fA-F]{2})", lambda m: bytes([int(m[1], 16)]), name.encode())
    return raw.decode(errors="replace")


def parse_iw_link(text):
    if "Connected to" not in text:
        return {"connected": False}
    info = {"connected": True}
    m = re.search(r"Connected to ([0-9a-fA-F:]{17})", text)
    info["bssid"] = m.group(1).lower() if m else None
    m = re.search(r"^\s*SSID: (.*)$", text, re.M)
    info["ssid"] = iw_text(m.group(1).strip()) if m else None
    m = re.search(r"^\s*freq: ([\d.]+)", text, re.M)
    if m:
        f = float(m.group(1))
        info.update(freq=f, band=band_of(f), channel=channel_of(f))
    m = re.search(r"^\s*signal: (-?\d+) dBm", text, re.M)
    info["signal"] = int(m.group(1)) if m else None
    for key, name in (("rx", "rx bitrate"), ("tx", "tx bitrate")):
        m = re.search(rf"^\s*{name}: ([\d.]+) MBit/s(.*)$", text, re.M)
        if m:
            info[key] = float(m.group(1))
            info[key + "_gen"] = wifi_gen(m.group(2))
            info[key + "_nss"] = nss_of(m.group(2))
    return info


def link_info(iface):
    rc, out, err = run(["iw", "dev", iface, "link"], timeout=5)
    if rc != 0:
        return {"connected": False, "error": err}
    return parse_iw_link(out)


def quality(dbm):
    """(label, css-class, percent) for a signal in dBm."""
    if dbm is None:
        return "No signal", "q-none", 0
    pct = max(0, min(100, 2 * (dbm + 100)))
    if dbm >= -55:
        return "Excellent", "q-excellent", pct
    if dbm >= -65:
        return "Good", "q-good", pct
    if dbm >= -75:
        return "Okay", "q-okay", pct
    if dbm >= -82:
        return "Weak", "q-weak", pct
    return "Rough", "q-rough", pct


def signal_bars(pct):
    n = max(1, min(4, math.ceil(pct / 25))) if pct > 0 else 0
    return "▂▄▆█"[:n] + "·" * (4 - n)


# ---------------------------------------------------------------- scanning
def scan_iface(dev, states, active=None):
    """The card to look around with: the one you're online with, or any that's awake. A parked one never sees anything."""
    if active:
        return active
    asleep = ("unmanaged", "unavailable")
    return next((dev[r] for r in ("onboard", "usb") if dev.get(r) in states
                 and not states[dev[r]]["state"].startswith(asleep)), None)


def scan(iface, rescan=True):
    """Nearby access points seen by `iface`, strongest first. `rescan` waits until the card has been round all the
    channels, which can take 10 seconds or more while it's also keeping you online."""
    def ask(how):
        return run(["nmcli", "-t", "-f", "IN-USE,BSSID,SSID,CHAN,FREQ,SIGNAL,SECURITY",
                    "device", "wifi", "list", "ifname", iface, "--rescan", how], timeout=30)
    rc, out, err = ask("yes" if rescan else "no")
    if rc != 0 and rescan:  # no new scan? Then what it heard a moment ago is better than nothing
        rc, out, _ = ask("no")
    if rc != 0:
        return [], err or "scan failed"
    aps = []
    for line in out.splitlines():
        f = split_terse(line)
        if len(f) < 7:
            continue
        try:
            freq = float(f[4].split()[0])
            sig = int(f[5])
        except (ValueError, IndexError):
            continue
        aps.append({"in_use": f[0].strip() == "*", "bssid": f[1].lower(), "ssid": f[2] or "(hidden)",
                    "chan": f[3], "band": band_of(freq), "signal": sig, "security": f[6] or "open"})
    aps.sort(key=lambda a: a["signal"], reverse=True)
    return aps, None


# ---------------------------------------------------------------- the swap
def swap_to(role, remember=True, progress=None):
    """Move Wi-Fi onto `role` ("usb" or "onboard") and park the other adapter.
    Returns (ok, message)."""
    say = progress or (lambda m: None)
    with FileLock("swap"):
        cfg = load_config()
        dev = detect(cfg)
        target, other = dev.get(role), dev.get(other_role(role))
        if not target:
            return False, f"{ROLE_LABEL[role]} isn't plugged in (or Linux can't see it)."
        if listen_only(target):
            return False, f"{ROLE_LABEL[role]} is kept for listening. Switch that off in Scan Lab's settings first."
        states = device_states()
        if not states:
            return False, "Can't talk to NetworkManager (is it running?)."
        if target not in states:
            return False, f"NetworkManager doesn't see {target} yet — give it a few seconds."
        other_known = bool(other) and other in states
        other_hosting = other_known and hosting_hotspot(other)

        if hosting_hotspot(target):
            stop_hotspot(target, say)
            wait_state(target, ("disconnected",), 10)
            states = device_states()

        already = (states[target]["state"].startswith("connected")
                   and active_conn_uuid(target) is not None)
        conn = active_conn_uuid(target) if already else None
        if not already:
            saved = {c["uuid"] for c in wifi_connections()}
            conn = ((active_conn_uuid(other) if other_known else None)
                    or (cfg.get("last_conn") if cfg.get("last_conn") in saved else None)
                    or next(iter(c["uuid"] for c in wifi_connections()), None))
            if not conn:
                return False, "No saved Wi-Fi network to move over. Connect once from the network menu first."

        # 1. wake the target up if it's parked
        if states[target]["state"].startswith("unmanaged"):
            say(f"Waking up {target}…")
            rc, _, err = run(["nmcli", "device", "set", target, "managed", "yes"])
            st = wait_state(target, ("disconnected", "connected", "connecting"), 15)
            if rc != 0 or st.startswith("unmanaged"):
                locks = config_locks(target)
                if locks:
                    return False, (f"{target} is locked off by {locks[0]}. Delete that file "
                                   f"(sudo rm {locks[0]}) and restart NetworkManager.")
                return False, f"Couldn't wake {target}: {err or st or 'unknown error'}"

        # 2. a network pinned to the old adapter can't come up on the new one — unpin it
        if not already:
            pinned = conn_ifname(conn)
            if pinned and pinned != target:
                say("Unpinning the saved network from the old adapter…")
                rc, _, err = run(["nmcli", "connection", "modify", conn, "connection.interface-name", ""])
                if rc != 0:
                    return False, f"Couldn't edit the saved network: {err}"

        # 3. drop the old adapter
        if other_known and not other_hosting and not states[other]["state"].startswith("unmanaged"):
            say(f"Disconnecting {other}…")
            run(["nmcli", "device", "disconnect", other])

        # 4. connect on the new one (roll back if it fails so you're never stranded)
        if not already:
            say(f"Connecting on {target}…")
            rc, _, err = run(["nmcli", "--wait", "45", "connection", "up", "uuid", conn, "ifname", target],
                             timeout=60)
            if rc != 0:
                if other_known and not other_hosting and not listen_only(other):
                    say(f"That failed — rolling back to {other}…")
                    run(["nmcli", "device", "set", other, "managed", "yes"])
                    wait_state(other, ("disconnected", "connected"), 10)
                    run(["nmcli", "--wait", "45", "connection", "up", "uuid", conn, "ifname", other], timeout=60)
                    return False, f"Couldn't connect on {target} ({err or 'unknown error'}). Rolled back to {other}."
                return False, f"Couldn't connect on {target}: {err or 'unknown error'}"

        # 5. park the old adapter so it doesn't sneak back on (unless it's hosting a hotspot)
        if other_known and not other_hosting:
            run(["nmcli", "device", "set", other, "managed", "no"])

        # only what changed here: a swap takes a while, and you may have changed something else meanwhile
        changes = {"preferred": role} if remember else {}
        if conn:
            changes["last_conn"] = conn
        update_config(**changes)
        return True, f"Now on {ROLE_LABEL[role]} ({target})."


def wanted_role(cfg):
    """The adapter you prefer, unless it's kept for listening: then the other one."""
    pref = cfg["preferred"]
    return other_role(pref) if listen_only(detect(cfg).get(pref)) else pref


def in_preferred_state(cfg=None):
    cfg = cfg or load_config()
    dev = detect(cfg)
    pref = wanted_role(cfg)
    target, other = dev.get(pref), dev.get(other_role(pref))
    states = device_states()
    if not target or target not in states:
        return None  # preferred adapter missing
    ok_target = states[target]["state"].startswith("connected")
    ok_other = ((not other) or other not in states or states[other]["state"].startswith("unmanaged")
                or hosting_hotspot(other))
    if ok_target and hosting_hotspot(target):
        ok_target = False  # "connected" to its own hotspot isn't internet
    return ok_target and ok_other


def apply_preference(progress=None):
    """Make reality match the saved preference (used at login)."""
    cfg = load_config()
    pref = wanted_role(cfg)
    state = in_preferred_state(cfg)
    if state is True:
        return True, f"Already on {ROLE_LABEL[pref]}."
    if state is None:
        # preferred adapter isn't here — make sure the other one is usable
        dev = detect(cfg)
        backup = dev.get(other_role(pref))
        st = device_states().get(backup, {}).get("state", "") if backup else ""
        if backup and (not st.startswith("connected") or hosting_hotspot(backup)):
            return swap_to(other_role(pref), remember=False, progress=progress)
        return True, f"{ROLE_LABEL[pref]} not found; staying on what's connected."
    return swap_to(pref, remember=False, progress=progress)


# ---------------------------------------------------------------- Bluetooth
def _read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def usb_device_of(sys_path):
    """USB interface dirs look like .../2-1/2-1:1.3 — the physical device is the parent."""
    if not sys_path:
        return None
    p = Path(sys_path)
    return str(p.parent) if ":" in p.name else str(p)


def bt_controllers():
    """Bluetooth controllers from sysfs: hci name, rfkill id, block state, USB device."""
    base = Path("/sys/class/bluetooth")
    out = []
    if not base.exists():
        return out
    for d in sorted(base.iterdir()):
        if not re.fullmatch(r"hci\d+", d.name):
            continue
        rf = next((p for p in d.glob("rfkill*")), None)
        dev = os.path.realpath(d / "device") if (d / "device").exists() else ""
        out.append({
            "hci": d.name,
            "rfkill": int(rf.name[6:]) if rf else None,
            "soft": _read(rf / "soft") == "1" if rf else False,
            "hard": _read(rf / "hard") == "1" if rf else False,
            "usb_dev": usb_device_of(dev),
        })
    return out


def bt_detect(cfg=None):
    """Which controller lives on the USB adapter (same USB device as its Wi-Fi) and which is onboard."""
    cfg = cfg or load_config()
    wifi = detect(cfg)
    usb_dev = None
    if wifi["usb"]:
        usb_dev = usb_device_of(os.path.realpath(f"/sys/class/net/{wifi['usb']}/device"))
    ctrls = bt_controllers()
    usbad = next((c for c in ctrls if usb_dev and c["usb_dev"] == usb_dev), None)
    onboard = next((c for c in ctrls if c is not usbad), None)
    return {"usb": usbad, "onboard": onboard}


def bluez_objects():
    """Everything BlueZ (Linux's Bluetooth service) knows. Asked over D-Bus itself, not with `busctl --json`: that one gives up
    ("Invalid argument") as soon as any device nearby broadcasts manufacturer data, and many do."""
    from gi.repository import Gio
    return Gio.bus_get_sync(Gio.BusType.SYSTEM, None).call_sync(
        "org.bluez", "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None, None,
        Gio.DBusCallFlags.NO_AUTO_START, 4000, None).unpack()[0]


def bluez_info():
    """({hci: {address, powered}}, [devices]) from BlueZ, or (None, []) if it doesn't answer. That's not the same as "off"."""
    try:
        objs = bluez_objects()
    except Exception:  # noqa: BLE001  (no gi, no bus, no BlueZ, or it's stuck)
        return None, []
    adapters, devices = {}, []
    for path, ifaces in objs.items():
        a = ifaces.get("org.bluez.Adapter1")
        if a:
            adapters[path.rsplit("/", 1)[-1]] = {"address": a.get("Address"), "powered": bool(a.get("Powered"))}
        d = ifaces.get("org.bluez.Device1")
        if d:
            devices.append({
                "adapter": str(d.get("Adapter", "")).rsplit("/", 1)[-1],
                "name": d.get("Alias") or d.get("Name") or d.get("Address") or "?",
                "paired": bool(d.get("Paired") or d.get("Bonded")),  # some only say Bonded after a restart
                "connected": bool(d.get("Connected")),
            })
    return adapters, devices


def paired_on(hci, devices):
    """Your devices on this radio, the connected ones first."""
    return sorted((d for d in devices if d["adapter"] == hci and (d["paired"] or d["connected"])),
                  key=lambda d: (not d["connected"], d["name"].lower()))


def rfkill_set(rfid, block):
    cmd = ["rfkill", "block" if block else "unblock", str(rfid)]
    rc, _, err = run(cmd)
    if rc != 0:  # no direct access to /dev/rfkill → ask for the password once
        rc, _, err = run(["pkexec"] + cmd, timeout=90)
    return rc == 0, err


def bt_power_on(hci):
    """Switches a radio on. Returns (whether it's really on now, what went wrong)."""
    rc, _, err = run(["busctl", "set-property", "org.bluez", f"/org/bluez/{hci}",
                      "org.bluez.Adapter1", "Powered", "b", "true"], timeout=15)
    for n in range(10):
        if n:
            time.sleep(0.5)
        adapters = bluez_info()[0]
        if adapters is None and rc == 0:
            return True, ""  # it said yes, and there's no way to look
        if (adapters or {}).get(hci, {}).get("powered"):
            return True, ""
    return False, err or "it stays off"


def bt_note_off(address, off):
    """Remembers that you switched a radio off (or on again) yourself, so the watcher leaves it that way."""
    try:
        cfg = read_config()
    except ValueError:
        cfg = load_config()
    except OSError as e:  # saving a list we can't see would forget the other radios
        return couldnt_save(e)
    mine = dict(cfg.get("bt_off") or {})
    if off:
        mine[address] = time.time()
    elif mine.pop(address, None) is None:
        return
    update_config(bt_off=mine)


def bt_apply(mode=None, progress=None):
    """Turn on the Bluetooth controller(s) for `mode` and soft-block the rest.
    Never leaves you with zero Bluetooth: if the one you want is missing, the other stays on."""
    say = progress or (lambda m: None)
    cfg = load_config()
    asked = mode is not None  # you picked it just now. Otherwise it's the watcher, which respects what you switched off
    mode = mode or cfg.get("bt_mode", "both")
    if mode not in BT_MODES:
        return False, f"Unknown Bluetooth mode {mode!r}"
    b = bt_detect(cfg)
    if not b["usb"] and not b["onboard"]:
        return False, "No Bluetooth controllers found."
    want = ["onboard", "usb"] if mode == "both" else [mode]
    want = [r for r in want if b[r]] or [r for r in ("onboard", "usb") if b[r]]

    adapters = bluez_info()[0] or {}
    problems = []
    for role in want:  # switch on first…
        c = b[role]
        a = adapters.get(c["hci"])
        if asked and a and a["address"]:
            bt_note_off(a["address"], False)
        if c["hard"]:
            problems.append(f"{ROLE_SHORT[role]} Bluetooth is hard-blocked (hardware switch/BIOS)")
            continue
        elif c["soft"]:
            say(f"Turning on {ROLE_SHORT[role]} Bluetooth ({c['hci']})…")
            ok, err = rfkill_set(c["rfkill"], block=False)
            if not ok:
                problems.append(f"couldn't unblock {c['hci']}: {err}")
                continue
            time.sleep(1.5)
        elif not a or a["powered"] or (not asked and a["address"] in (cfg.get("bt_off") or {})):
            continue
        else:  # allowed to be on, but it isn't
            say(f"Turning on {ROLE_SHORT[role]} Bluetooth ({c['hci']})…")
        ok, err = bt_power_on(c["hci"])
        if not ok:
            problems.append(f"{ROLE_SHORT[role]} Bluetooth ({c['hci']}) didn't switch on: {err}")
    for role in ("onboard", "usb"):  # …then switch off, so there's never a gap
        if problems:
            break  # the one you want isn't working, so keep the other
        c = b[role]
        if c and role not in want and not c["soft"] and c["rfkill"] is not None:
            say(f"Turning off {ROLE_SHORT[role]} Bluetooth ({c['hci']})…")
            ok, err = rfkill_set(c["rfkill"], block=True)
            if not ok:
                problems.append(f"couldn't block {c['hci']}: {err}")

    if problems:
        return False, "; ".join(problems)
    on = " + ".join(ROLE_SHORT[r] for r in want)
    return True, f"Bluetooth: {on}."


class BtKeeper:
    """Some USB adapters' Bluetooth goes off by itself, for example at the moment a controller disconnects, and nothing in Linux
    switches it on again. This does. It only steps in when one radio goes off while the other stays on: if they're both off,
    that was you (or airplane mode). Radios are told apart by address, because their hci number can change."""
    TRIES, WINDOW = 3, 600   # this many times in this many seconds. After that it's really broken
    SETTLE = 15              # seconds before a note that you switched it off can be out of date

    def __init__(self):
        self.on, self.off, self.had = set(), set(), {}   # was on / off last time too / which devices it had
        self.tried, self.told = {}, set()

    def step(self, cfg, b, adapters, devices, now=None):
        now = time.time() if now is None else now
        if adapters is None:          # BlueZ doesn't answer: that says nothing about the radios
            return
        mode, mine = cfg.get("bt_mode", "both"), cfg.get("bt_off") or {}
        seen = [(role, c, adapters[c["hci"]]) for role, c in b.items() if c and adapters.get(c["hci"], {}).get("address")]
        lit = {a["address"] for _r, _c, a in seen if a["powered"]}
        for role, c, a in seen:
            addr = a["address"]
            if a["powered"]:
                self.on.add(addr)
                self.off.discard(addr)
                names = [d["name"] for d in devices if d["adapter"] == c["hci"] and d["connected"]]
                if names:
                    self.had[addr] = (now, names)
                if addr in mine and now - mine[addr] > self.SETTLE:
                    bt_note_off(addr, False)      # it's on again, so that note is old
                continue
            if addr not in self.on:
                continue
            if c["soft"] or c["hard"] or addr in mine or mode not in ("both", role) or not lit - {addr}:
                self.on.discard(addr)             # off on purpose
                self.off.discard(addr)
                continue
            if addr not in self.off:
                self.off.add(addr)                # give it one more round: it may be starting up
                continue
            self.revive(role, c, addr, now)

    def revive(self, role, c, addr, now):
        tried = self.tried[addr] = [t for t in self.tried.get(addr, []) if now - t < self.WINDOW]
        if len(tried) >= self.TRIES:
            if addr not in self.told:
                self.told.add(addr)
                log(f"{ROLE_SHORT[role]} Bluetooth keeps going off, giving up for now")
                notify(f"{ROLE_SHORT[role]} Bluetooth keeps going off",
                       "It was switched on again a few times, but it doesn't last. Unplug it and plug it back in."
                       if role == "usb" else "It was switched on again a few times, but it doesn't last. Restarting the PC may help.")
            return
        self.told.discard(addr)
        tried.append(now)
        when, names = self.had.get(addr, (0, []))
        last = f" (last connected: {', '.join(names)}, {now - when:.0f} s ago)" if names else ""
        ok, err = bt_power_on(c["hci"])
        log(f"{ROLE_SHORT[role]} Bluetooth ({c['hci']}) went off by itself{last} → " + ("on again" if ok else f"didn't come back: {err}"))
        if ok:
            self.off.discard(addr)


# ---------------------------------------------------------------- background watcher
def watcher_running():
    lock = FileLock("watch")
    if lock.acquire(blocking=False):
        lock.release()
        return False
    return True


def watch():
    lock = FileLock("watch")
    if not lock.acquire(blocking=False):
        print("Wi-Fi Hub watcher is already running.")
        return 0
    log("watcher started")
    for _ in range(60):
        if nm_running():
            break
        time.sleep(1)
    time.sleep(4)  # let NetworkManager finish its own autoconnect at login
    ok, msg = apply_preference(progress=log)
    log(f"apply at start: {msg}")
    if load_config().get("bt_mode", "both") != "both":
        log(f"bluetooth at start: {bt_apply(progress=log)[1]}")

    keeper = BtKeeper()
    prev_usb = detect()["usb"] is not None
    prev_bt = {r: c["hci"] if c else None for r, c in bt_detect().items()}
    while True:
        time.sleep(3)
        cfg = load_config()
        dev = detect(cfg)
        usb_now = dev["usb"] is not None

        # Bluetooth: the USB adapter's radio comes and goes with the dongle — re-apply on any change
        bt_now = {r: c["hci"] if c else None for r, c in bt_detect(cfg).items()}
        if bt_now != prev_bt and cfg.get("bt_mode", "both") != "both":
            time.sleep(2)  # let BlueZ register the new controller
            ok, msg = bt_apply(progress=log)
            log(f"bluetooth changed → {msg}")
            if cfg["bt_mode"] == "usb" and not bt_now["usb"]:
                notify("USB adapter Bluetooth gone", "Switched Bluetooth back to onboard.")
        prev_bt = bt_now
        keeper.step(load_config(), bt_detect(cfg), *bluez_info())

        if prev_usb and not usb_now and cfg["auto_fallback"] and dev["onboard"]:
            st = device_states().get(dev["onboard"], {}).get("state", "")
            if not st.startswith("connected") or hosting_hotspot(dev["onboard"]):
                log("USB adapter unplugged → falling back to onboard")
                ok, msg = swap_to("onboard", remember=False, progress=log)
                log(msg)
                notify("USB adapter unplugged" if ok else "Fallback failed", msg)

        elif usb_now and not prev_usb and cfg["preferred"] == "usb" and cfg["auto_return"] and not listen_only(dev["usb"]):
            log("USB adapter plugged in → waiting for NetworkManager")
            wait_state(dev["usb"], ("disconnected", "connected", "unmanaged"), 20)
            ok, msg = swap_to("usb", remember=False, progress=log)
            log(msg)
            notify("USB adapter is back" if ok else "Couldn't switch back", msg)

        prev_usb = usb_now


# ---------------------------------------------------------------- autostart
def autostart_enabled():
    return AUTOSTART.exists()


def set_autostart(enabled, launcher):
    if enabled:
        AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART.write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Wi-Fi Hub watcher\n"
            "Comment=Keeps you on the USB adapter and falls back to onboard if it's unplugged\n"
            f"Exec={launcher} --watch\n"
            "Icon=network-wireless\n"
            "NoDisplay=true\n"
            "X-GNOME-Autostart-enabled=true\n"
        )
    elif AUTOSTART.exists():
        AUTOSTART.unlink()
