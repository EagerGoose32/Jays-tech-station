"""Mouse drivers: find the ones that ship with Tech Station and the ones you add, and match them
to the mice that are plugged in. See base.py for how to write one."""
import importlib
import importlib.util
import os
import pkgutil
import sys

import sysutil as su
from mice.base import MouseDriver, hidraw_devices

USER_DIR = os.path.join(su.CONF_DIR, "mice")
_cache = None


def drivers():
    """[(driver class, where it came from)] — built-in first, then yours."""
    global _cache
    if _cache is not None:
        return _cache
    found = []
    here = os.path.dirname(__file__)
    for m in pkgutil.iter_modules([here]):
        if m.name.startswith("_") or m.name in ("base", "generic"):
            continue
        try:
            mod = importlib.import_module(f"mice.{m.name}")
            if isinstance(getattr(mod, "DRIVER", None), type):
                found.append((mod.DRIVER, "built in"))
        except Exception as e:  # noqa: BLE001  a broken driver mustn't take the page down
            print("mouse driver", m.name, "failed to load:", e, file=sys.stderr)
    if os.path.isdir(USER_DIR):
        for f in sorted(os.listdir(USER_DIR)):
            path = os.path.join(USER_DIR, f)
            if f.startswith(("_", ".")):
                continue
            if f.endswith(".py"):
                spec = importlib.util.spec_from_file_location(f"user_mouse_{f[:-3]}", path)
            elif os.path.isfile(os.path.join(path, "__init__.py")):
                spec = importlib.util.spec_from_file_location(f"user_mouse_{f}", os.path.join(path, "__init__.py"),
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
                print("your mouse driver", f, "failed to load:", e, file=sys.stderr)
    _cache = found
    return found


def reload():
    global _cache
    _cache = None
    return drivers()


def detect():
    """[(driver class, hidraw info, where)] for supported mice that are plugged in (one entry per mouse)."""
    if su.FAKE:
        return [(cls, {"node": "/dev/hidraw-fake", "vid": cls.ids[0][0], "pid": cls.ids[0][1], "interface": 2,
                       "name": cls.name}, src) for cls, src in drivers()[:1] if cls.ids]
    res, seen = [], set()
    devs = hidraw_devices()
    for cls, src in drivers():
        for vid, pid in cls.ids:
            matches = [d for d in devs if d["vid"] == vid and d["pid"] == pid]
            if cls.interface is not None:
                matches = [d for d in matches if d["interface"] == cls.interface]
            if matches and (vid, pid) not in seen:
                seen.add((vid, pid))
                res.append((cls, matches[0], src))
    return res


def unknown_mice():
    """USB mice that are plugged in but have no driver yet: [(vid, pid, name)]."""
    if su.FAKE:
        return [(0x046D, 0xC08B, "Logitech G502 HERO Gaming Mouse")]
    known = {i for cls, _src in drivers() for i in cls.ids}
    out, seen = [], set()
    for d in hidraw_devices():
        key = (d["vid"], d["pid"])
        if key in known or key in seen:
            continue
        if "mouse" in d["name"].lower() or "mice" in d["name"].lower():
            seen.add(key)
            out.append((d["vid"], d["pid"], d["name"]))
    return out


__all__ = ["MouseDriver", "drivers", "detect", "unknown_mice", "reload", "USER_DIR"]
