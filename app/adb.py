"""Tiny ADB layer shared by the VR headset, Phone and Watch pages."""
import os
import re
import shutil

import sysutil as su

_props = {}


def devices():
    """[{serial, state, model, maker, kind, wifi}] for everything adb sees."""
    rc, out, _ = su.run(["adb", "devices", "-l"], timeout=8)
    res = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        info = dict(p.split(":", 1) for p in parts[2:] if ":" in p)
        d = {"serial": serial, "state": state, "model": info.get("model", "").replace("_", " "),
             "wifi": ":" in serial or serial.startswith("adb-")}
        if state == "device":
            if serial not in _props:
                _props[serial] = (prop(serial, "ro.product.manufacturer"), prop(serial, "ro.product.model"),
                                  prop(serial, "ro.build.characteristics"))
            maker, model, chars = _props[serial]
            d["maker"], d["model"] = maker, model or d["model"]
            quest = maker.lower() in ("oculus", "meta", "pico", "htc") or any(
                w in (model or "").lower() for w in ("quest", "pico", "vive focus", "xr elite"))
            watch = "watch" in chars.split(",") or (model or "").upper().startswith("SM-R") \
                or (model or "").upper().startswith("SM-L")
            d["kind"] = "quest" if quest else ("watch" if watch else "phone")
        else:
            d["maker"], d["kind"] = "", "unknown"
        res.append(d)
    return res


def find(kind):
    """Best device of a kind: prefer USB over Wi-Fi."""
    ds = [d for d in devices() if d.get("kind") == kind]
    ds.sort(key=lambda d: d["wifi"])
    return ds[0] if ds else None


def pending():
    return [d for d in devices() if d["state"] in ("unauthorized", "offline", "no", "authorizing")]


def sh(serial, *cmd, timeout=15):
    return su.run(["adb", "-s", serial, "shell", *cmd], timeout=timeout)


def prop(serial, key):
    rc, out, _ = sh(serial, "getprop", key, timeout=6)
    return out.strip() if rc == 0 else ""


def battery(serial):
    rc, out, _ = sh(serial, "dumpsys", "battery")
    b = {}
    for line in out.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            b[k.strip()] = v.strip()
    try:
        temp = int(b.get("temperature", "0")) / 10
    except ValueError:
        temp = None
    charging = b.get("status") == "2" or any(b.get(k) == "true" for k in ("AC powered", "USB powered", "Wireless powered"))
    return {"level": b.get("level"), "charging": charging, "temp": temp}


def storage(serial):
    rc, out, _ = sh(serial, "df", "-k", "/sdcard")
    lines = out.strip().splitlines()
    if len(lines) >= 2:
        f = lines[-1].split()
        try:
            total, used, free = int(f[1]) * 1024, int(f[2]) * 1024, int(f[3]) * 1024
            return total, used, free
        except (ValueError, IndexError):
            pass
    return None


def ip(serial):
    rc, out, _ = sh(serial, "ip", "-f", "inet", "addr", "show", "wlan0")
    m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", out)
    return m.group(1) if m else None


def wireless(serial):
    """Switch a USB-connected device to ADB over Wi-Fi and connect to it."""
    addr = ip(serial)
    if not addr:
        return False, "It isn't on Wi-Fi."
    su.run(["adb", "-s", serial, "tcpip", "5555"], timeout=10)
    import time
    time.sleep(1.5)
    rc, out, err = su.run(["adb", "connect", f"{addr}:5555"], timeout=12)
    ok = "connected" in out and "failed" not in out and "cannot" not in out
    if ok:
        return True, f"Connected over Wi-Fi at {addr}. You can unplug the cable."
    return False, (f"Couldn't reach {addr}. Public Wi-Fi (hotels, dorms, cafés) usually blocks devices from seeing each other; "
                   "it works on your own hotspot (Wi-Fi → Hotspot).")


def install_apk(serial, path):
    return su.run(["adb", "-s", serial, "install", "-r", "-g", path], timeout=600)


def pull_new(serial, remote_dir, local_dir):
    """Copy files from remote_dir that aren't already in local_dir. Returns (copied, skipped)."""
    os.makedirs(local_dir, exist_ok=True)
    rc, out, _ = sh(serial, "ls", "-1", remote_dir)
    if rc != 0:
        return 0, 0
    have = set(os.listdir(local_dir))
    copied = skipped = 0
    for name in (x.strip() for x in out.splitlines()):
        if not name or name.startswith("."):
            continue
        if name in have:
            skipped += 1
            continue
        r, _o, _e = su.run(["adb", "-s", serial, "pull", "-a", f"{remote_dir}/{name}", local_dir], timeout=600)
        copied += r == 0
    return copied, skipped


def push(serial, paths, remote="/sdcard/Download/"):
    ok = 0
    for p in paths:
        r, _o, _e = su.run(["adb", "-s", serial, "push", p, remote], timeout=1800)
        ok += r == 0
    return ok


def mirror(serial, title, extra=()):
    if not shutil.which("scrcpy") and not su.FAKE:
        return False, "scrcpy isn't installed yet. Run Tech Station's install.sh again."
    import subprocess
    subprocess.Popen(["scrcpy", "-s", serial, "--window-title", title, "--stay-awake", *extra],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return True, "Mirroring started. Close the window to stop."


def screen_size(serial):
    rc, out, _ = sh(serial, "wm", "size")
    m = re.findall(r"(\d+)x(\d+)", out)
    return (int(m[-1][0]), int(m[-1][1])) if m else None


def packages(serial, flag=""):
    args = ["pm", "list", "packages"] + ([flag] if flag else [])
    rc, out, _ = sh(serial, *args, timeout=25)
    return {line.split(":", 1)[1].strip() for line in out.splitlines() if line.startswith("package:")}
