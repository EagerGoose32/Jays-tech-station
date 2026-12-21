"""Shared bits for the Android dev pages: which device you're working on, which app, and the
adb commands developers reach for (app info, permissions, crash history, developer options)."""
import os
import re
import time

from gi.repository import Gtk

import adb
import sysutil as su
import ui


# ------------------------------------------------------------------ device + app pickers
class DeviceBar:
    """'Device: [Samsung SM-S721U (USB) ▾]' — remembers your pick across the dev pages."""

    def __init__(self, page, on_change=None):
        self.page, self.on_change = page, on_change
        self.serial, self.devs = None, []
        self._loading = False
        self.combo = ui.combo([], None, self._pick)
        self.note = ui.label("", "dim", "small", wrap=True)
        self.widget = Gtk.Box(spacing=8)
        self.widget.pack_start(ui.label("Device", "b"), False, False, 0)
        self.widget.pack_start(self.combo, False, False, 0)
        self.widget.pack_start(self.note, True, True, 0)

    def refresh(self):
        su.background(lambda: [d for d in adb.devices() if d["state"] == "device"], self._got)

    def _got(self, devs):
        if isinstance(devs, Exception):
            devs = []
        if [d["serial"] for d in devs] == [d["serial"] for d in self.devs] and (self.serial or not devs):
            return
        self.devs = devs
        self._loading = True
        self.combo.remove_all()
        for d in devs:
            kind = {"quest": "headset", "watch": "watch"}.get(d.get("kind"), "phone")
            self.combo.append(d["serial"], f"{d.get('maker', '').title()} {d.get('model', '')} "
                                           f"({kind}, {'Wi-Fi' if d.get('wifi') else 'USB'})")
        want = su.conf_get("dev_serial")
        pick = want if any(d["serial"] == want for d in devs) else \
            next((d["serial"] for d in devs if d.get("kind") == "phone"), devs[0]["serial"] if devs else None)
        if pick:
            self.combo.set_active_id(pick)
        self._loading = False
        self.note.set_text("" if devs else "Nothing connected. Plug in a phone with USB debugging on (or pair over "
                                           "Wi-Fi on Build & install).")
        self._set(pick)

    def _pick(self, serial):
        if not self._loading:
            su.conf_set("dev_serial", serial)
            self._set(serial)

    def _set(self, serial):
        changed = serial != self.serial
        self.serial = serial
        if changed and self.on_change:
            self.on_change(serial)

    def need(self):
        if not self.serial:
            self.page.status("Connect a phone first (USB debugging on).")
        return self.serial


class PackagePicker:
    """A package box with your installed apps in the list; shared between the dev pages."""

    def __init__(self, on_change=None):
        self.combo = Gtk.ComboBoxText.new_with_entry()
        self.entry = self.combo.get_child()
        self.entry.set_placeholder_text("com.example.app")
        self.entry.set_width_chars(34)
        self.entry.set_text(su.conf_get("dev_pkg", "") or "")
        if on_change:
            self.combo.connect("changed", lambda *_: self.combo.get_active() >= 0 and on_change(self.get()))
            self.entry.connect("activate", lambda *_: on_change(self.get()))
        ui.no_wheel(self.combo)

    def fill(self, serial):
        if not serial:
            return

        def done(pkgs):
            if isinstance(pkgs, Exception):
                return
            cur = self.entry.get_text()
            self.combo.remove_all()
            for p in sorted(pkgs or []):
                self.combo.append_text(p)
            self.entry.set_text(cur)
        su.background(lambda: adb.packages(serial, "-3"), done)

    def sync(self):
        """Pick up the app chosen on another dev page."""
        want = su.conf_get("dev_pkg", "") or ""
        if want and not self.entry.has_focus() and self.entry.get_text() != want:
            self.entry.set_text(want)

    def get(self, page=None):
        p = self.entry.get_text().strip()
        if p and re.fullmatch(r"[A-Za-z0-9_.]+", p):
            su.conf_set("dev_pkg", p)
            return p
        if page:
            page.status("Type or pick the app's package first (like com.example.app).")
        return None


# ------------------------------------------------------------------ app info
def app_info(serial, pkg):
    """What `dumpsys package` knows: versions, SDKs, dates, installer, debuggable, permissions."""
    rc, out, _ = adb.sh(serial, "dumpsys", "package", pkg, timeout=20)
    if f"Package [{pkg}]" not in out:
        return None
    sect = out.split(f"Package [{pkg}]", 1)[1]

    def grab(key):
        m = re.search(rf"\b{key}=([^\s]+)", sect)
        return m.group(1) if m else ""
    info = {"versionName": grab("versionName"), "versionCode": grab("versionCode"),
            "minSdk": grab("minSdk"), "targetSdk": grab("targetSdk"), "installer": grab("installerPackageName"),
            "firstInstall": re.search(r"firstInstallTime=([^\n]+)", sect),
            "lastUpdate": re.search(r"lastUpdateTime=([^\n]+)", sect),
            "debuggable": "DEBUGGABLE" in (re.search(r"pkgFlags=\[([^\]]*)\]", sect) or [None, ""])[1],
            "dataDir": grab("dataDir")}
    for k in ("firstInstall", "lastUpdate"):
        info[k] = info[k].group(1).strip() if info[k] else ""
    perms = {}
    for title, runtime in (("runtime permissions:", True), ("install permissions:", False),
                           ("requested permissions:", False)):
        for p, g in _section(sect, title):
            if title.startswith("requested"):
                perms.setdefault(p, {"granted": False, "runtime": False})
            else:
                perms.setdefault(p, {"granted": g == "true", "runtime": runtime})
    info["permissions"] = perms
    rc, pid, _ = adb.sh(serial, "pidof", pkg, timeout=6)
    info["running"] = pid.strip().split()[0] if rc == 0 and pid.strip() else ""
    if info["running"]:
        rc, mem, _ = adb.sh(serial, "dumpsys", "meminfo", pkg, timeout=15)
        mm = re.search(r"TOTAL(?: PSS)?:?\s+(\d+)", mem)
        info["ram"] = int(mm.group(1)) * 1024 if mm else None
    return info


def _section(text, title):
    """[(permission, granted)] listed under a heading like 'runtime permissions:' in dumpsys output."""
    out = []
    for block in text.split(title)[1:2]:
        indent = None
        for line in block.splitlines()[1:]:
            if not line.strip():
                break
            ind = len(line) - len(line.lstrip())
            indent = ind if indent is None else indent
            if ind < indent or line.strip().endswith(":"):
                break
            m = re.match(r"\s*([\w.]+)(?::\s*granted=(\w+))?", line)
            if m:
                out.append((m.group(1), m.group(2) or ""))
    return out


def short_perm(p):
    """android.permission.ACCESS_FINE_LOCATION → Access fine location."""
    tail = p.rsplit(".", 1)[-1].replace("_", " ").lower()
    return tail[:1].upper() + tail[1:]


# ------------------------------------------------------------------ crash history the phone keeps
def crash_history(serial, pkg=None, limit=20):
    """Crashes / freezes (ANRs) the phone recorded, newest first: [(when, kind, process, text)]."""
    res = []
    for tag, kind in (("data_app_crash", "crash"), ("data_app_anr", "froze (ANR)"),
                      ("data_app_native_crash", "native crash")):
        rc, out, _ = adb.sh(serial, "dumpsys", "dropbox", "--print", tag, timeout=25)
        for chunk in out.split("========================================")[1:]:
            head = chunk.strip().splitlines()
            if not head:
                continue
            when = head[0].split(" " + tag)[0].strip()
            text = "\n".join(head[1:]).strip()
            proc = re.search(r"^(?:Process|Package): ([\w.:]+)", text, re.M)
            proc = proc.group(1).split(" ")[0] if proc else "?"
            if pkg and not proc.startswith(pkg):
                continue
            res.append((when, kind, proc, text))
    res.sort(key=lambda r: r[0], reverse=True)
    return res[:limit]


# ------------------------------------------------------------------ developer options
def setting(serial, ns, key):
    rc, out, _ = adb.sh(serial, "settings", "get", ns, key, timeout=8)
    v = out.strip()
    return None if rc != 0 or v in ("", "null") else v


def put(serial, ns, key, value):
    if value is None:
        return adb.sh(serial, "settings", "delete", ns, key, timeout=8)
    return adb.sh(serial, "settings", "put", ns, key, str(value), timeout=8)


def poke_props(serial):
    """Make running apps pick up debug.* property changes (layout bounds etc.) without a restart."""
    adb.sh(serial, "service", "call", "activity", "1599295570", timeout=8)


def demo_mode(serial, on):
    """A clean status bar for store screenshots: 12:00, full battery and signal, no notifications."""
    b = ["am", "broadcast", "-a", "com.android.systemui.demo", "-e", "command"]
    if not on:
        adb.sh(serial, *b, "exit")
        return put(serial, "global", "sysui_demo_allowed", None)
    put(serial, "global", "sysui_demo_allowed", 1)
    for extra in (["enter"], ["clock", "-e", "hhmm", "1200"],
                  ["battery", "-e", "level", "100", "-e", "plugged", "false"],
                  ["network", "-e", "wifi", "show", "-e", "level", "4"],
                  ["network", "-e", "mobile", "show", "-e", "datatype", "none", "-e", "level", "4"],
                  ["notifications", "-e", "visible", "false"]):
        adb.sh(serial, *b, *extra)
    return 0, "", ""


def save_dir(*parts):
    d = os.path.join(su.HOME, "Documents", "Android dev", *parts)
    os.makedirs(d, exist_ok=True)
    return d


def stamp():
    return time.strftime("%Y-%m-%d_%H-%M-%S")
