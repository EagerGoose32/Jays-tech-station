"""Headphones that hold on to more than one device at once (multipoint): connecting, disconnecting and swapping the others.
Home and the Headphones page both go by this. No windows in here. connect(), drop() and swap() wait for the headphones, so
they belong in the background."""
from dataclasses import dataclass
from typing import Any

import sysutil as su
from headphones.base import Trouble

KNOWN = "headphones_forget"  # setting: {version: does "disconnect" make them forget the device?}


@dataclass(frozen=True)
class Done:
    state: dict
    text: str         # what happened, in plain English
    kept: Any = None  # False if they forgot the one you disconnected, None if there was nothing to learn
    ok: bool = True


def version(state):
    return f"{state.get('model', '')}|{state.get('firmware', '')}"


def learn(state, kept):
    if kept is not None:
        su.conf_set(KNOWN, {**(su.conf_get(KNOWN, {}) or {}), version(state): not kept})


def warning(state):
    """What to say before disconnecting something. "" if this firmware is known to be fine."""
    forgets = (su.conf_get(KNOWN, {}) or {}).get(version(state))
    if forgets is False:
        return ""
    return ("With this firmware the headphones also forget it, so you'd have to pair it again to use it." if forgets else
            "On some Sennheiser firmware this also makes the headphones forget the device, and you'd have to pair it again. Nobody "
            "has written down which kind yours is. Tech Station checks afterwards and remembers, so it only asks once if it's "
            "fine. To be safe, switch off Bluetooth on the other device instead.")


def in_the_way(state):
    """Is there room for one more? None if there is, else the ones you could disconnect for it (never this PC)."""
    on = [d for d in state.get("devices", ()) if d["on"]]
    return None if len(on) < state.get("devices_max", 2) else [d for d in on if not d["here"]]


def connect(drv, d):
    return Done(drv.connect_device(d), f"{d['name']} connected.")


def drop(drv, d):
    s, kept = drv.disconnect_device(d)
    learn(s, kept)
    return Done(s, f"{d['name']} disconnected." if kept is not False else
                f"{d['name']} disconnected, and this firmware made the headphones forget it. Pair it again to use it.", kept)


def swap(drv, old, new):
    """If the new one doesn't answer, the old one comes back. Also fine if the old one has gone by itself meanwhile."""
    there = any(d["name"] == old["name"] and d["on"] for d in drv.state().get("devices", ()))
    kept = drop(drv, old).kept if there else None
    try:
        s = drv.connect_device(new)
    except Trouble as e:
        if kept:
            try:
                return Done(drv.connect_device(old), f"{e} {old['name']} is connected again.", kept, False)
            except Trouble:
                pass
        return Done(drv.state(), f"{old['name']} disconnected, but: {e}", kept, False)
    return Done(s, f"{new['name']} connected instead of {old['name']}.", kept)
