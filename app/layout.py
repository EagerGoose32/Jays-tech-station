"""The categories and page order that Home and the page list show: the defaults, your own arrangement (saved in the
settings), and the moves the drag-and-drop editor makes."""
import copy
import secrets

import sysutil as su

DEFAULT = [
    {"id": "system", "name": "System", "pages": ["health", "drives", "backups", "power", "display"]},
    {"id": "wireless", "name": "Wireless", "pages": ["network", "bluetooth", "wardrive", "scanlab"]},
    {"id": "security", "name": "Security", "pages": ["netwatch", "sniffer", "pentest", "safety", "crypto",
                                                     "wallet", "privacy"]},
    {"id": "devices", "name": "Devices", "pages": ["audio", "mouse", "keyboard", "controller", "capture", "phone",
                                                   "keys", "watch", "quest", "androiddev", "flipper"]},
    {"id": "work", "name": "Repair kit", "pages": ["jobs", "repairkit", "transfer"]},
]
# Pages that share one spot in the sidebar: {the spot: (its title, [(page, tab label)])}. The spot goes by its
# first page's id, so it stays where you had that page.
TABS = {
    "audio": ("Audio", [("audio", "Sound"), ("headphones", "Headphones")]),
    "power": ("Power & restart", [("power", "Power"), ("boot", "Restart into…")]),
    "display": ("Display & graphics", [("display", "Display"), ("graphics", "Graphics")]),
    "androiddev": ("Android dev", [("androiddev", "Build & install"), ("devlogs", "Logs & crashes"),
                                   ("devapp", "App inspector"), ("devtools", "Device tools")]),
    "privacy": ("Privacy", [("privacy", "Dashboard"), ("online", "Going online")]),
    "jobs": ("Jobs", [("jobs", "Jobs"), ("customers", "Customers")]),
}
INSIDE = {p: spot for spot, (_t, parts) in TABS.items() for p, _l in parts if p != spot}
INSIDE["channels"] = "network"  # the Wi-Fi page builds its own tabs (embed.py)
INSIDE["toolbox"] = "settings"  # one of the sections there (pages/settings.py)
ROOMS = ["home", "media", "tv", "lab", "ask"]  # the tabs in the title bar
OFF_SIDEBAR = {*ROOMS, "settings"}  # they have buttons in the title bar
REVISION = 5  # bump when DEFAULT moves pages between categories, and teach _migrate about it
HOME_OF = {p: g["id"] for g in DEFAULT for p in g["pages"]}  # where a page lives by default
MAX_NAME = 24


def _migrate(stored):
    return _tidy(_regroup(stored))


def _tidy(stored):
    """3.16 put related pages together as tabs, moved Settings to the gear button, Phone Keys next to Phone, and
    the Android dev page into Devices. Same rule as before: what you arranged yourself stays put."""
    groups = {g.get("id"): g for g in stored if isinstance(g, dict)}
    hide = set(su.conf_get("side_hidden", []) or [])
    for spot in set(INSIDE.values()):  # one of them was still showing? then the page they share shows
        # (Headphones is newer than this, so nobody could have hidden it)
        if any(p not in hide for p, s in INSIDE.items() if s == spot and p != "headphones"):
            hide.discard(spot)
    su.conf_set("side_hidden", sorted(hide - set(INSIDE) - OFF_SIDEBAR))
    for g in groups.values():
        g["pages"] = [p for p in g.get("pages", []) if p not in INSIDE and p not in OFF_SIDEBAR]
    dev = groups.get("devices")
    wl, ad, hub = groups.get("wireless"), groups.get("androiddev"), groups.get("hub")
    if dev and wl and "keys" in wl["pages"]:
        wl["pages"].remove("keys")
        dev["pages"].insert(dev["pages"].index("phone") + 1 if "phone" in dev["pages"] else len(dev["pages"]), "keys")
    if dev and ad and ad["pages"] == ["androiddev"] and ad.get("name") == "Android dev":
        stored.remove(ad)
        dev["pages"].append("androiddev")
    if hub and not hub["pages"]:
        stored.remove(hub)
    return stored


def _regroup(stored):
    """Tech Station 3.12 split a Security category out of Wireless (Network watch, Packet sniffer, Pentest,
    Safety check, Crypto, Toolbox). Earlier, 3.2 reshuffled the sidebar: Phone, Watch and VR Headset into Devices, Phone Keys into
    Wireless, and Android dev got its own category. Move pages only if they're still where the old
    default put them (anything you moved yourself stays put)."""
    groups = {g.get("id"): g for g in stored if isinstance(g, dict)}
    work = groups.get("work")
    if work is not None and "jobs" not in work.get("pages", []):  # 3.3: the Repair kit grew into a category
        work["pages"] = ["jobs", "customers"] + [p for p in work["pages"] if p not in ("jobs", "customers")] \
            + ["transfer"]
        if work.get("name") == "Work":
            work["name"] = "Repair kit"
    if "security" not in groups:  # 3.12: a Security category split out of Wireless
        wl = groups.get("wireless")
        sec = {"id": "security", "name": "Security", "pages": []}
        for pid in ("netwatch", "sniffer", "pentest", "safety", "crypto", "toolbox"):
            if wl and pid in wl.get("pages", []):
                wl["pages"].remove(pid)
                sec["pages"].append(pid)
        stored.insert((stored.index(wl) + 1) if wl in stored else len(stored), sec)
        groups["security"] = sec
    old = groups.get("phonevr")
    if old is None:
        return stored
    moves = {"phone": "devices", "watch": "devices", "quest": "devices", "keys": "wireless",
             "androiddev": "androiddev"}
    if "androiddev" in old.get("pages", []) and "androiddev" not in groups:
        dev = {"id": "androiddev", "name": "Android dev", "pages": []}
        stored.insert(stored.index(old) + 1, dev)
        groups["androiddev"] = dev
    for pid, gid in moves.items():
        if pid in old.get("pages", []) and gid in groups:
            old["pages"].remove(pid)
            if gid == "wireless" and "bluetooth" in groups[gid]["pages"]:
                groups[gid]["pages"].insert(groups[gid]["pages"].index("bluetooth") + 1, pid)
            else:
                groups[gid]["pages"].append(pid)
    if not old["pages"]:
        stored.remove(old)
    return stored


def load(available):
    """Your categories (list of {id, name, pages}), cleaned up against the pages that exist.
    Pages added in a newer Tech Station go to the category they'd be in by default."""
    stored = su.conf_get("side_layout")
    if stored and (su.conf_get("side_layout_rev") or 1) < REVISION:
        stored = _migrate(copy.deepcopy(stored))
        su.conf_set("side_layout", stored)
        su.conf_set("side_layout_rev", REVISION)
    stored = stored or copy.deepcopy(DEFAULT)
    available = [p for p in available if p not in OFF_SIDEBAR]
    groups, seen = [], set()
    for g in stored:
        if not isinstance(g, dict) or not g.get("id"):
            continue
        pages = [p for p in g.get("pages", []) if p in available and p not in seen]
        seen.update(pages)
        groups.append({"id": str(g["id"]), "name": str(g.get("name") or "Untitled")[:MAX_NAME], "pages": pages})
    for p in available:
        if p in seen:
            continue
        home = next((g for g in groups if g["id"] == HOME_OF.get(p)), None)
        if home is None:
            home = next((g for g in groups if g["id"] == "more"), None)
            if home is None:
                home = {"id": "more", "name": "More", "pages": []}
                groups.append(home)
        home["pages"].append(p)
        seen.add(p)
    return groups


def hidden():
    return set(su.conf_get("side_hidden", []) or [])


def save(groups, hide=None):
    su.conf_set("side_layout_rev", REVISION)
    su.conf_set("side_layout", [{"id": g["id"], "name": g["name"], "pages": list(g["pages"])} for g in groups])
    if hide is not None:
        su.conf_set("side_hidden", sorted(hide))


def reset():
    su.conf_set("side_layout", None)
    su.conf_set("side_hidden", [])


def is_custom():
    return bool(su.conf_get("side_layout")) or bool(hidden())


def new_group(groups, name="New category"):
    g = {"id": "g" + secrets.token_hex(3), "name": name, "pages": []}
    groups.append(g)
    return g


def group_of(groups, pid):
    return next((g for g in groups if pid in g["pages"]), None)


def move(groups, kind, key, target_kind, target_key, after):
    """Apply one drag-and-drop. kind/target_kind are 'page' or 'group'. Returns True if anything moved."""
    if kind == target_kind and key == target_key:
        return False
    if kind == "page":
        src = group_of(groups, key)
        if src is None:
            return False
        if target_kind == "page":
            dst = group_of(groups, target_key)
            if dst is None:
                return False
            src["pages"].remove(key)
            i = dst["pages"].index(target_key) + (1 if after else 0)
        else:
            gi = next((i for i, g in enumerate(groups) if g["id"] == target_key), None)
            if gi is None:
                return False
            if after or gi == 0:  # dropped on/below a header: first in that category
                dst, i = groups[gi], 0
            else:  # dropped above a header: last in the category before it
                dst = groups[gi - 1]
                i = len(dst["pages"])
            src["pages"].remove(key)
            if dst is src:
                i = min(i, len(dst["pages"]))
        dst["pages"].insert(i, key)
        return True
    # moving a whole category
    gi = next((i for i, g in enumerate(groups) if g["id"] == key), None)
    if gi is None:
        return False
    g = groups.pop(gi)
    if target_kind == "page":
        tg = group_of(groups, target_key)
        ti = groups.index(tg) + 1 if tg is not None else len(groups)
    else:
        ti = next((i for i, x in enumerate(groups) if x["id"] == target_key), len(groups))
        if after:
            ti += 1
    groups.insert(ti, g)
    return True


def step(groups, kind, key, delta):
    """Move a page or category one place up (-1) or down (+1); pages cross into the next category."""
    if kind == "group":
        i = next((i for i, g in enumerate(groups) if g["id"] == key), None)
        j = i + delta if i is not None else None
        if j is None or not 0 <= j < len(groups):
            return False
        groups[i], groups[j] = groups[j], groups[i]
        return True
    g = group_of(groups, key)
    if g is None:
        return False
    gi = groups.index(g)
    i = g["pages"].index(key)
    j = i + delta
    if 0 <= j < len(g["pages"]):
        g["pages"][i], g["pages"][j] = g["pages"][j], g["pages"][i]
        return True
    nb = gi + delta
    if not 0 <= nb < len(groups):
        return False
    g["pages"].remove(key)
    if delta < 0:
        groups[nb]["pages"].append(key)
    else:
        groups[nb]["pages"].insert(0, key)
    return True


def to_group(groups, pid, gid):
    src, dst = group_of(groups, pid), next((g for g in groups if g["id"] == gid), None)
    if src is None or dst is None or src is dst:
        return False
    src["pages"].remove(pid)
    dst["pages"].append(pid)
    return True


def delete_group(groups, gid):
    """Remove a category; its pages move to the one above it (or below, for the first)."""
    i = next((i for i, g in enumerate(groups) if g["id"] == gid), None)
    if i is None or len(groups) < 2:
        return False
    g = groups.pop(i)
    if g["pages"]:
        dst = groups[i - 1] if i > 0 else groups[0]
        if i > 0:
            dst["pages"].extend(g["pages"])
        else:
            dst["pages"][:0] = g["pages"]
    return True
