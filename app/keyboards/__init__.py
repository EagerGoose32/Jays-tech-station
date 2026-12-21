"""Keyboards: which ones are plugged in, and every way Tech Station can light them up:
OpenRGB (hundreds of RGB keyboards), drivers (built in or yours), and plain laptop backlights."""
import importlib
import importlib.util
import os
import pkgutil
import re
import sys
import threading
import time

import sysutil as su
from hiddev import hidraw_devices
from keyboards.base import DriverLight, KeyboardDriver

USER_DIR = os.path.join(su.CONF_DIR, "keyboards")
_cache = None


# ------------------------------------------------------------------ keyboards that are plugged in
def keyboards():
    """[{name, bus, vid, pid, event, kind, id}] from /proc/bus/input/devices.
    kind: 'usb' / 'bluetooth' / 'builtin' / 'other'. id is what key changes are stored under."""
    out, seen = [], set()
    for block in su.read("/proc/bus/input/devices").split("\n\n"):
        m = re.search(r"I: Bus=(\w+) Vendor=(\w+) Product=(\w+)", block)
        name = re.search(r'N: Name="(.*)"', block)
        handlers = re.search(r"H: Handlers=(.*)", block)
        ev = re.search(r"B: EV=(\w+)", block)
        if not (m and name and handlers and ev):
            continue
        n = name.group(1)
        # a real keyboard: has the kbd handler and key repeat; skip mice, power buttons, media remotes
        if "kbd" not in handlers.group(1) or not int(ev.group(1), 16) & 0x100000:
            continue
        if re.search(r"mouse|consumer control|system control|video bus|hotkeys|wmi|button|webcam|headset",
                     n, re.I):
            continue
        bus, vid, pid = (int(x, 16) for x in m.groups())
        event = re.search(r"\b(event\d+)\b", handlers.group(1))
        kind = {0x03: "usb", 0x05: "bluetooth", 0x11: "builtin"}.get(bus, "other")
        kid = "atkbd" if kind == "builtin" else f"b{bus:04x}:{vid:04x}:{pid:04x}"
        if kid in seen:  # many USB keyboards show up 2-3 times (one per interface)
            continue
        seen.add(kid)
        out.append({"name": n.strip(), "bus": bus, "vid": vid, "pid": pid, "kind": kind, "id": kid,
                    "event": "/dev/input/" + event.group(1) if event else None})
    return out


# ------------------------------------------------------------------ lighting drivers
def drivers():
    """[(driver class, where it came from)] — built in first, then yours."""
    global _cache
    if _cache is not None:
        return _cache
    found = []
    here = os.path.join(os.path.dirname(__file__), "drivers")
    for m in pkgutil.iter_modules([here]):
        if m.name.startswith("_"):
            continue
        try:
            mod = importlib.import_module(f"keyboards.drivers.{m.name}")
            if isinstance(getattr(mod, "DRIVER", None), type):
                found.append((mod.DRIVER, "built in"))
        except Exception as e:  # noqa: BLE001  a broken driver mustn't take the page down
            print("keyboard driver", m.name, "failed to load:", e, file=sys.stderr)
    if os.path.isdir(USER_DIR):
        for f in sorted(os.listdir(USER_DIR)):
            path = os.path.join(USER_DIR, f)
            if f.startswith(("_", ".")):
                continue
            if f.endswith(".py"):
                spec = importlib.util.spec_from_file_location(f"user_kb_{f[:-3]}", path)
            elif os.path.isfile(os.path.join(path, "__init__.py")):
                spec = importlib.util.spec_from_file_location(f"user_kb_{f}", os.path.join(path, "__init__.py"),
                                                              submodule_search_locations=[path])
            else:
                continue
            try:
                mod = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = mod
                spec.loader.exec_module(mod)
                if isinstance(getattr(mod, "DRIVER", None), type):
                    found.append((mod.DRIVER, f"yours ({f})"))
            except Exception as e:  # noqa: BLE001
                print("your keyboard driver", f, "failed to load:", e, file=sys.stderr)
    _cache = found
    return found


def reload():
    global _cache
    _cache = None
    return drivers()


def driver_lights():
    if su.FAKE:
        return []
    res, devs = [], hidraw_devices()
    for cls, src in drivers():
        for vid, pid in cls.ids:
            hits = [d for d in devs if d["vid"] == vid and d["pid"] == pid
                    and (cls.interface is None or d["interface"] == cls.interface)]
            if hits:
                res.append(DriverLight(cls, hits[0]["node"], src))
                break
    return res


def lights():
    """Everything that can be lit: ([lights], [other OpenRGB devices], openrgb error or None)."""
    from keyboards import backlight, openrgb
    found, other, err = [], [], None
    try:
        found, other = openrgb.lights()
    except Exception as e:  # noqa: BLE001
        err = str(e)
    found += driver_lights() + backlight.laptop_lights()
    return found, other, err


# ------------------------------------------------------------------ remembering looks
def remember(light, state):
    last = su.conf_get("kb_last", {}) or {}
    last[light.key] = _jsonable(state)
    su.conf_set("kb_last", last)


def _jsonable(state):
    st = dict(state)
    if "keys" in st:
        st["keys"] = {str(k): list(v) for k, v in st["keys"].items()}
    if "colors" in st:
        st["colors"] = [list(c) for c in st["colors"]]
    return st


def from_json(state):
    st = dict(state or {})
    if "keys" in st:
        st["keys"] = {int(k): tuple(v) for k, v in st["keys"].items()}
    if "colors" in st:
        st["colors"] = [tuple(c) for c in st["colors"]]
    return st


def restore_at_login():
    """Put your last lighting back (OpenRGB forgets it when the PC restarts). Runs in a thread."""
    def go():
        from keyboards import backlight, openrgb
        if su.conf_get("kb_scroll_trick"):
            backlight.scroll_lock_trick(True)
        last = su.conf_get("kb_last", {}) or {}
        if not su.conf_get("kb_restore", True) or not last:
            return
        if any(k.startswith("openrgb:") for k in last) and openrgb.command() and not openrgb.running():
            ok, msg = openrgb.start()
            if not ok:
                print("lighting at login:", msg, file=sys.stderr)
        for _ in range(10):  # devices can take a moment to appear
            try:
                found, _o, _e = lights()
            except Exception:  # noqa: BLE001
                found = []
            pending = [li for li in found if li.key in last]
            if pending:
                for li in pending:
                    try:
                        li.apply(from_json(last[li.key]))
                    except Exception as e:  # noqa: BLE001
                        print("lighting at login:", li.name, e, file=sys.stderr)
                return
            time.sleep(3)
    threading.Thread(target=go, daemon=True).start()


__all__ = ["KeyboardDriver", "keyboards", "drivers", "reload", "lights", "remember", "from_json",
           "restore_at_login", "USER_DIR"]
