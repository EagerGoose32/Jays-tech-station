"""Headphone drivers: find the ones that ship with Tech Station and the ones you add, and match them to the
headphones paired with this PC. See base.py for what a driver looks like, and docs/headphone-drivers.md to write one."""
import importlib
import importlib.util
import os
import pkgutil
import sys

import btdev as bt
import sysutil as su
from headphones.base import HeadphoneDriver

USER_DIR = os.path.join(su.CONF_DIR, "headphones")
NOT_DRIVERS = ("base", "link", "gaia", "finder", "quick")
_cache = None


def drivers():
    """[(driver class, where it came from)]: yours first, so you can replace a built-in one."""
    global _cache
    if _cache is not None:
        return _cache
    found = []
    for f in sorted(os.listdir(USER_DIR)) if os.path.isdir(USER_DIR) else []:
        if not f.endswith(".py") or f.startswith(("_", ".")):
            continue
        try:
            spec = importlib.util.spec_from_file_location(f"user_headphones_{f[:-3]}", os.path.join(USER_DIR, f))
            mod = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = mod
            spec.loader.exec_module(mod)
            if isinstance(getattr(mod, "DRIVER", None), type):
                found.append((mod.DRIVER, f"yours ({f})"))
        except Exception as e:  # noqa: BLE001  a broken driver mustn't take the page down
            print("your headphone driver", f, "failed to load:", e, file=sys.stderr)
    for m in pkgutil.iter_modules([os.path.dirname(__file__)]):
        if m.name.startswith("_") or m.name in NOT_DRIVERS:
            continue
        try:
            mod = importlib.import_module(f"headphones.{m.name}")
            if isinstance(getattr(mod, "DRIVER", None), type):
                found.append((mod.DRIVER, "built in"))
        except Exception as e:  # noqa: BLE001
            print("headphone driver", m.name, "failed to load:", e, file=sys.stderr)
    _cache = found
    return found


def reload():
    global _cache
    _cache = None
    return drivers()


def driver_for(d):
    """(driver class, where it came from) for a BlueZ device, or (None, '')."""
    return next(((cls, src) for cls, src in drivers() if cls.matches(d)), (None, ""))


def paired(objs):
    """[(path, BlueZ properties, battery parts, driver class or None, where it came from)] for the headphones and
    speakers paired with this PC. Ones that are connected and have a driver come first."""
    out = []
    for path, d, parts in bt.devices(objs)[0]:
        # phones and computers can play sound to us too: only things that call themselves headphones or speakers
        if bt.plays_sound(d) and not str(d.get("Icon", "")).startswith(("phone", "computer")):
            out.append((path, d, parts, *driver_for(d)))
    out.sort(key=lambda r: (not r[1].get("Connected"), r[3] is None))
    return out


__all__ = ["HeadphoneDriver", "drivers", "driver_for", "paired", "reload", "USER_DIR"]
