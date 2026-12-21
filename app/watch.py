"""Wear OS watch (Galaxy Watch, Pixel Watch…) over Wi-Fi ADB: pairing, files, settings, apps, faces and tiles."""
import os
import posixpath
import re
import shlex
import time

import adb
import sysutil as su

HOME_DIR = "/sdcard"
PLACES = [("Home", "/sdcard"), ("Music", "/sdcard/Music"), ("Pictures", "/sdcard/Pictures"),
          ("Screenshots", "/sdcard/DCIM/Screenshots"), ("Download", "/sdcard/Download"),
          ("Ringtones", "/sdcard/Ringtones"), ("Alarms", "/sdcard/Alarms"), ("Documents", "/sdcard/Documents")]
SHOTS = os.path.join(su.HOME, "Pictures", "Watch")
PULLS = os.path.join(su.HOME, "Downloads", "Watch")
DEBLOAT = os.path.join(su.CONF_DIR, "watch-debloat.txt")
WEAR = {"13": "Wear OS 4", "14": "Wear OS 5", "15": "Wear OS 5.1", "16": "Wear OS 6"}
# Never offer to turn these off: the watch can stop booting, pairing or showing anything.
CORE = re.compile(r"(systemui|launcher|setupwizard|\.settings$|bluetooth|nfc|inputmethod|keyboard|providers|"
                  r"\.shell$|packageinstaller|permissioncontroller|wearable\.app|wearable\.services|\.gms$|\.gsf$|"
                  r"wearablebackup|watchmanager|companion|telephony|\.phone$|webview|android$|^android\.|"
                  r"networkstack|wifi|connectivity|ext\.services|\.home$|sysui|\.wcs|watchface$|healthservices)")


def q(path):
    return shlex.quote(path)


def sh(serial, script, timeout=20):
    """Run a little shell script on the watch (adb joins and hands it to the watch's sh)."""
    return su.run(["adb", "-s", serial, "shell", script], timeout=timeout)


# ------------------------------------------------------------------ connecting
def mdns_services():
    """[(name, kind, host:port)] for Wireless debugging services adb can see on this network."""
    env = dict(os.environ, ADB_MDNS_OPENSCREEN="1")
    rc, out, _ = su.run(["adb", "mdns", "services"], timeout=8, env=env)
    res = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1].startswith("_adb-tls-") and re.fullmatch(r"[\d.]+:\d+", parts[2]):
            res.append((parts[0], parts[1].split("._")[0].replace("_adb-tls-", ""), parts[2]))
    return res


def pair(hostport, code):
    if not re.fullmatch(r"[\d.]+:\d{2,5}", hostport) or not re.fullmatch(r"\d{6}", code):
        return False, "Type the IP address and port, and the 6-digit code, exactly as the watch shows them."
    rc, out, err = su.run(["adb", "pair", hostport, code], timeout=25)
    txt = (out + err).strip()
    if "Successfully paired" in txt:
        return True, "Paired. Connecting…"
    return False, "Pairing didn't work: " + (txt.splitlines()[-1] if txt else "no answer") + \
        ". The code only lasts while that screen is open; tap 'Pair new device' again for a fresh one."


def connect(hostport=None):
    """Connect to the watch: the given address, else whatever Wireless debugging service is announced
    (preferring the one we used last), else the last address."""
    cands = []
    if hostport:
        cands.append(hostport)
    last = su.conf_get("watch_last", {}) or {}
    for name, kind, hp in mdns_services():
        if kind == "connect":
            (cands.insert(0, hp) if name == last.get("name") else cands.append(hp))
    if last.get("host") and last["host"] not in cands:
        cands.append(last["host"])
    if not cands:
        return False, ("Didn't find the watch on the network. On the watch: Settings → Developer options → "
                       "Wireless debugging must be on, and both need to be on the same Wi-Fi.")
    for hp in cands:
        rc, out, err = su.run(["adb", "connect", hp], timeout=12)
        if "connected to" in out and "cannot" not in out and "failed" not in out:
            names = {h: n for n, _k, h in mdns_services()}
            su.conf_set("watch_last", {"host": hp, "name": names.get(hp, last.get("name", ""))})
            return True, f"Connected to the watch at {hp}."
    return False, ("Couldn't reach the watch. Public Wi-Fi (hotels, dorms, cafés) usually blocks devices from "
                   "seeing each other: join the watch to your own hotspot (Wi-Fi → Hotspot) and try again.")


def disconnect(serial):
    return su.run(["adb", "disconnect", serial], timeout=6)


# ------------------------------------------------------------------ info
def info(serial):
    ver = adb.prop(serial, "ro.build.version.release")
    oneui = adb.prop(serial, "ro.build.version.oneui")
    try:
        oneui = f"One UI {int(oneui) // 10000} Watch" if oneui else ""
    except ValueError:
        oneui = ""
    rc, out, _ = sh(serial, "date +%s; dumpsys battery | grep -E 'health|voltage|level|temperature'")
    lines = out.splitlines()
    try:
        skew = int(lines[0]) - int(time.time())
    except (ValueError, IndexError):
        skew = None
    health = next((l.split(":")[1].strip() for l in lines if l.strip().startswith("health")), "")
    return {"bat": adb.battery(serial), "sto": adb.storage(serial), "ver": ver,
            "wear": WEAR.get(ver.split(".")[0], f"Android {ver}"), "oneui": oneui, "ip": adb.ip(serial),
            "skew": skew, "health": {"2": "good", "3": "overheating", "4": "dead", "5": "over voltage",
                                     "7": "cold"}.get(health, "")}


# ------------------------------------------------------------------ files
def listdir(serial, path):
    """[{name, dir, size, mtime, link}] for a folder on the watch, or raise OSError."""
    script = (f"cd -- {q(path)} 2>/dev/null || exit 3; for f in * .[!.]* ..?*; do "
              "[ -e \"$f\" ] || [ -L \"$f\" ] || continue; stat -L -c '%F|%s|%Y|%n' -- \"$f\" 2>/dev/null "
              "|| echo \"broken|0|0|$f\"; done")
    rc, out, err = sh(serial, script, timeout=30)
    if rc == 3:
        raise OSError(f"Can't open {path} on the watch.")
    if rc not in (0, 1) and not out:
        raise OSError((err or "The watch didn't answer.").strip())
    res = []
    for line in out.splitlines():
        parts = line.split("|", 3)
        if len(parts) != 4:
            continue
        kind, size, mtime, name = parts
        try:
            res.append({"name": name, "dir": kind == "directory", "size": int(size), "mtime": int(mtime)})
        except ValueError:
            continue
    res.sort(key=lambda e: (not e["dir"], e["name"].lower()))
    return res


def safe_target(path):
    """Only touch things inside the watch's shared storage, never the storage root itself."""
    norm = posixpath.normpath(path)
    return norm.startswith(HOME_DIR + "/") and norm != HOME_DIR and "/../" not in norm + "/"


def upload(serial, files, remote_dir):
    ok, failed = 0, []
    for f in files:
        rc, out, err = su.run(["adb", "-s", serial, "push", f, remote_dir.rstrip("/") + "/"], timeout=3600)
        if rc == 0:
            ok += 1
        else:
            failed.append(os.path.basename(f))
    sh(serial, "content call --method scan_volume --uri content://media --arg external_primary >/dev/null 2>&1",
       timeout=30)  # so Samsung Music / Gallery on the watch see new files right away
    return ok, failed


def download(serial, remote_paths, local_dir):
    os.makedirs(local_dir, exist_ok=True)
    ok = 0
    for rp in remote_paths:
        rc, _o, _e = su.run(["adb", "-s", serial, "pull", "-a", rp, local_dir], timeout=3600)
        ok += rc == 0
    return ok


def mkdir(serial, parent, name):
    if not valid_name(name):
        return False, "Use a plain name (no slashes)."
    rc, _o, err = sh(serial, f"mkdir -p -- {q(posixpath.join(parent, name))}")
    return rc == 0, (err.strip() or "Folder made.")


def rename(serial, path, new):
    if not valid_name(new) or not safe_target(path):
        return False, "Use a plain name (no slashes)."
    dst = posixpath.join(posixpath.dirname(path), new)
    rc, _o, err = sh(serial, f"[ -e {q(dst)} ] && exit 4; mv -- {q(path)} {q(dst)}")
    if rc == 4:
        return False, f"There's already something called {new} there."
    return rc == 0, (err.strip() or f"Renamed to {new}.")


def delete(serial, paths):
    bad = [p for p in paths if not safe_target(p)]
    if bad:
        return False, "Refused: that's outside the watch's storage."
    rc, _o, err = sh(serial, "rm -rf -- " + " ".join(q(p) for p in paths), timeout=120)
    return rc == 0, (err.strip() or f"Deleted {len(paths)} item(s).")


def valid_name(name):
    return bool(name) and "/" not in name and name not in (".", "..") and len(name) <= 200 and "\n" not in name


# ------------------------------------------------------------------ settings
# (namespace, key) pairs; a setting only shows if the watch actually has that key.
KEYS = {
    "brightness": ("system", "screen_brightness"), "auto_bright": ("system", "screen_brightness_mode"),
    "timeout": ("system", "screen_off_timeout"), "font": ("system", "font_scale"),
    "anim": ("global", "window_animation_scale"), "saver": ("global", "low_power"),
    "theater": ("global", "theater_mode_on"), "stay_on": ("global", "stay_on_while_plugged_in"),
    "aod_ambient": ("global", "ambient_enabled"), "aod_doze": ("secure", "doze_always_on"),
    "aod_samsung": ("system", "aod_mode"), "tilt": ("global", "ambient_tilt_to_wake"),
    "wifi": ("global", "wifi_on"), "bt": ("global", "bluetooth_on"), "airplane": ("global", "airplane_mode_on"),
    "location": ("secure", "location_mode"), "auto_time": ("global", "auto_time"),
    "auto_zone": ("global", "auto_time_zone"),
}


def read_settings(serial):
    names = list(KEYS)
    script = "; ".join(f"settings get {ns} {k}" for ns, k in (KEYS[n] for n in names))
    script += "; echo ---; cmd wifi status 2>/dev/null | grep -m1 -o 'SSID: [^,]*'; echo ---; " \
              "dumpsys nfc 2>/dev/null | grep -m1 -o 'mState=[a-z_]*'"
    rc, out, _ = sh(serial, script, timeout=25)
    chunks = out.split("---")
    vals = chunks[0].strip().splitlines()
    res = {}
    for n, v in zip(names, vals):
        v = v.strip()
        res[n] = None if v in ("null", "") else v
    res["ssid"] = chunks[1].strip().replace("SSID: ", "").strip('"') if len(chunks) > 1 else ""
    nfc = chunks[2].strip() if len(chunks) > 2 else ""
    res["nfc"] = None if not nfc else ("1" if nfc.endswith("on") else "0")
    return res


def put(serial, name, value):
    ns, key = KEYS[name]
    if name == "anim":
        script = "; ".join(f"settings put global {k} {value}" for k in
                           ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"))
    elif name == "saver":
        script = f"cmd power set-mode {value} 2>/dev/null || settings put global low_power {value}"
    else:
        script = f"settings put {ns} {key} {shlex.quote(str(value))}"
    rc, _o, err = sh(serial, script)
    return rc == 0, err.strip()


def radio(serial, what, on):
    word = "enable" if on else "disable"
    script = {
        "wifi": f"svc wifi {word}",
        "bt": f"cmd bluetooth_manager {word} 2>/dev/null || svc bluetooth {word}",
        "nfc": f"svc nfc {word}",
        "location": f"cmd location set-location-enabled {'true' if on else 'false'}",
        "airplane": f"cmd connectivity airplane-mode {word}",
    }[what]
    rc, _o, err = sh(serial, script)
    return rc == 0, err.strip()


def open_on_watch(serial, action):
    return sh(serial, f"am start -a {action} >/dev/null 2>&1")


# ------------------------------------------------------------------ apps
def app_lists(serial):
    every = adb.packages(serial)
    user = adb.packages(serial, "-3")
    disabled = adb.packages(serial, "-d")
    return every, user, disabled


NICE = {"shealth": "Samsung Health", "bixby": "Bixby", "watchmanagerstub": "Galaxy Wearable helper",
        "sysui": "System UI", "spotify.music": "Spotify", "youtube.music": "YouTube Music", "apps.maps": "Google Maps",
        "wearable.assistant": "Google Assistant", "orca": "Messenger", "app.reminder": "Reminders",
        "samsungpay": "Samsung Wallet", "spay": "Samsung Wallet", "walletnfcrel": "Google Wallet",
        "gms": "Google Play services", "vending": "Play Store", "keep": "Google Keep", "gm": "Gmail"}
GENERIC = {"com", "android", "samsung", "google", "apps", "app", "wear", "wearable", "watch", "sec", "android.apps"}


def nice_name(pkg):
    for k, v in NICE.items():
        if pkg.endswith("." + k) or ("." + k + ".") in pkg + ".":
            return v
    parts = [p for p in pkg.split(".") if p not in GENERIC]
    last = parts[-1] if parts else pkg.split(".")[-1]
    last = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", last).replace("_", " ")
    if "watchface" in pkg and last != "watchface":
        return f"Watch face: {last.title()}"
    return last[:1].upper() + last[1:]


def set_enabled(serial, pkg, on):
    if not re.fullmatch(r"[A-Za-z0-9_.]+", pkg):
        return False, "Bad package name."
    if not on and CORE.search(pkg):
        return False, f"{pkg} is part of the watch's core; turning it off could brick the setup."
    cmd = f"pm enable --user 0 {pkg}" if on else f"pm disable-user --user 0 {pkg}"
    rc, out, err = sh(serial, cmd)
    ok = rc == 0 and ("new state" in out or not err)
    return ok, (out or err).strip()


def uninstall(serial, pkg):
    if not re.fullmatch(r"[A-Za-z0-9_.]+", pkg):
        return False, "Bad package name."
    rc, out, err = su.run(["adb", "-s", serial, "uninstall", pkg], timeout=60)
    return "Success" in out, (out or err).strip()


def load_list():
    try:
        with open(DEBLOAT) as f:
            return [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
    except OSError:
        return []


def save_list(pkgs):
    os.makedirs(su.CONF_DIR, exist_ok=True)
    with open(DEBLOAT, "w") as f:
        f.write("# Tech Station: watch apps you turned off (pm disable-user --user 0)\n")
        f.write("".join(p + "\n" for p in sorted(set(pkgs))))


# ------------------------------------------------------------------ faces & tiles
def faces(serial):
    """(component or package, label) for watch faces installed on the watch."""
    rc, out, _ = sh(serial, "cmd package query-services --brief -a android.service.wallpaper.WallpaperService",
                    timeout=20)
    comps = [l.strip() for l in out.splitlines() if "/" in l and not l.startswith(" Service")]
    pk = adb.packages(serial)
    wff = sorted(p for p in pk if "watchface" in p.lower() and not any(c.startswith(p + "/") for c in comps))
    return [(c, c.split("/")[0]) for c in comps] + [(p, p) for p in wff]


def tiles(serial):
    rc, out, _ = sh(serial, "cmd package query-services --brief -a androidx.wear.tiles.action.BIND_TILE_PROVIDER",
                    timeout=20)
    return [l.strip() for l in out.splitlines() if "/" in l and re.fullmatch(r"[\w.]+/[\w.$]+", l.strip())]


def set_face(serial, face):
    """Ask Wear OS to switch faces (developer hook; Samsung's launcher may ignore it)."""
    if not re.fullmatch(r"[\w.]+(/[\w.$]+)?", face):
        return False, "Bad face name."
    if "/" in face:
        arg = f"--ecn component {face}"
    else:
        arg = f"--es watchFaceId {face}"
    rc, out, _ = sh(serial, "am broadcast -a com.google.android.wearable.app.DEBUG_SURFACE "
                            f"--es operation set-watchface {arg}")
    return rc == 0, out.strip()


def add_tile(serial, comp):
    if not re.fullmatch(r"[\w.]+/[\w.$]+", comp):
        return False, "Bad tile name."
    rc, out, _ = sh(serial, "am broadcast -a com.google.android.wearable.app.DEBUG_SURFACE "
                            f"--es operation add-tile --ecn component {comp} --ei index 0")
    return rc == 0, out.strip()


def screenshot(serial):
    os.makedirs(SHOTS, exist_ok=True)
    path = os.path.join(SHOTS, time.strftime("watch-%Y-%m-%d_%H-%M-%S.png"))
    import subprocess
    try:
        with open(path, "wb") as f:
            p = subprocess.run(["adb", "-s", serial, "exec-out", "screencap", "-p"], stdout=f,
                               stderr=subprocess.PIPE, timeout=20)
        if p.returncode != 0 or os.path.getsize(path) < 100:
            os.remove(path)
            return None
    except (OSError, subprocess.TimeoutExpired):
        return None
    return path
