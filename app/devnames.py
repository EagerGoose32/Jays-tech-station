"""What to call a wireless device: the name you gave it, its own name, or what it seems to be. No windows in here."""
import re

import broadcast
import sysutil as su

KEY = "air_names"  # {address: name}. In places.TRACES, so "Forget where I've been" clears it
MAC = re.compile(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}")


def saved():
    got = su.conf_get(KEY, {})
    return got if isinstance(got, dict) else {}


def set_name(mac, name):
    names, name = dict(saved()), " ".join(name.split())[:40]
    names.pop(mac, None)
    if name:
        names[mac] = name
    su.conf_set(KEY, names)


def can_name(n):
    """(can it be named?, a word about that). A name sticks to an address, so one that keeps changing can't hold it."""
    if not MAC.fullmatch(n["mac"]):
        return False, "This one has no address of its own to put a name on."
    if n["type"] in ("BT", "BLE") and n.get("random"):
        if broadcast.address_kind(n["mac"], True)[0] != "static":
            return False, "Its address changes every few minutes, so a name wouldn't stick."
        return True, "The name stays until the gadget restarts and makes up a new address."
    return True, "Only you see this name. It's kept on this PC."


def title(n, called="", box=""):
    """box = the named network a hidden one seems to share a router with."""
    if called or n.get("ssid"):
        return called or n["ssid"]
    if n["type"] in ("BT", "BLE"):
        return (n.get("gadget") or {}).get("model") or "Unnamed device"
    return f"(hidden, same box as {box}?)" if box else "(hidden)"
