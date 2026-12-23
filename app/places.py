"""Knows where it is without asking anyone. Mark a spot once and Tech Station remembers which routers it could hear there;
next time it hears them, it knows. It all stays in one file on this PC that only you can read.

Router addresses are kept scrambled (a keyed hash), never their names. That stops a casual look or a search through the file,
but the key is on the same PC, so treat the file as private. Positions are rounded to about 100 m. No windows in here."""
import hashlib
import hmac
import json
import math
import os
import secrets
import shutil
import threading
import time

import sysutil as su

PATH = os.path.join(su.HOME, ".local", "share", "jays-tech-station", "places.json")
MOST, MOST_APS, KEEP = 50, 60, 120 * 86400  # places, routers per place, seconds a router is kept without being heard
SAME = 200.0  # metres: marking a spot this close to a known one updates that one
_lock = threading.RLock()


def _load():
    try:
        with open(PATH, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("places"), list) and len(d.get("key", "")) == 64:
            return d
    except (OSError, ValueError):
        pass
    return {"key": secrets.token_hex(32), "places": []}


def _save(d):
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    su.write_private(PATH, json.dumps(d))


def _scramble(key, aps):
    k = bytes.fromhex(key)
    return {hmac.new(k, n["mac"].lower().encode(), hashlib.sha256).hexdigest()[:20]: n.get("rssi", -90) for n in aps}


def metres(a, b):
    la, lb = math.radians(a["lat"]), math.radians(b["lat"])
    h = math.sin((lb - la) / 2) ** 2 + math.cos(la) * math.cos(lb) * math.sin(math.radians(b["lon"] - a["lon"]) / 2) ** 2
    return 12742000 * math.asin(min(1.0, math.sqrt(h)))


def learn(lat, lon, aps, how):
    """Remember the routers heard here. Returns how many, 0 if there was nothing steady to remember."""
    if not aps:
        return 0
    with _lock:
        d, t = _load(), time.time()
        heard = _scramble(d["key"], aps)
        spot = {"lat": round(lat, 3), "lon": round(lon, 3)}
        p = next((p for p in d["places"] if metres(p, spot) <= SAME), None)
        if p is None:
            p = {"aps": {}, "first": t}
            d["places"].append(p)
        for q in d["places"]:  # you're here now: a place that claimed these routers from somewhere else was wrong
            if q is not p:
                q["aps"] = {a: s for a, s in q["aps"].items() if a not in heard}
        p.update(spot, how=how, last=t)
        p["aps"].update({a: t for a in heard})
        _trim(d, t)
        _save(d)
        return len(heard)


def _trim(d, t):
    for p in d["places"]:
        p["aps"] = dict(sorted(((a, s) for a, s in p["aps"].items() if t - s < KEEP), key=lambda x: -x[1])[:MOST_APS])
    d["places"] = sorted((p for p in d["places"] if p["aps"]), key=lambda p: -p["last"])[:MOST]


def recognise(aps):
    """The place these routers belong to, as a position, or None. Two familiar ones settle it (or one, if that's most of
    what there is). Keeps the place up to date as routers come and go."""
    with _lock:
        d, t = _load(), time.time()
        heard = _scramble(d["key"], aps)
        best, known = None, []
        for p in d["places"]:
            k = [a for a in heard if a in p["aps"]]
            if sum(100 + heard[a] for a in k) > sum(100 + heard[a] for a in known):
                best, known = p, k
        if best is None or (len(known) < 2 and len(heard) > 2):
            return None
        if t - best["last"] > 600 or not set(heard) <= set(best["aps"]):
            sure = len(known) >= 3 and len(known) * 2 >= len(heard)  # a new router joins only if we're surely still here
            best["aps"].update({a: t for a in (heard if sure else known)})
            if t - best["last"] > 600 or sure:
                best["last"] = t
                _trim(d, t)
                _save(d)
        return {"lat": best["lat"], "lon": best["lon"], "alt": 0.0, "acc": 150.0, "src": "wifi", "via": "a place this PC knows",
                "known": len(known)}


def known_at(lat, lon):
    """Has it learned this spot?"""
    with _lock:
        return any(metres(p, {"lat": lat, "lon": lon}) <= SAME for p in _load()["places"])


def all_places():
    with _lock:
        return [{"id": i, "lat": p["lat"], "lon": p["lon"], "routers": len(p["aps"]), "last": p["last"], "how": p.get("how", "")}
                for i, p in enumerate(_load()["places"])]


# Settings that say where you've been: your spot, routers by Wi-Fi name, networks you called yours, signal walks, names you
# gave devices, and where your headphones were. A new setting like that belongs here too.
TRACES = {"wd_home": None, "safety_gw": {}, "my_networks": [], "walk_spots": [], "lan_names": {}, "air_names": {},
          "headphones_seen": {}}


def forget_everything(tiles):
    """All of it: places, TRACES, remembered lookups, the backup's leftover database copy, and map pictures (`tiles`)."""
    import backup
    import wardrive as wd
    import weather
    forget()
    weather.forget()  # your town, and the forecast it had for it
    for key, empty in TRACES.items():
        su.conf_set(key, empty)
    if os.path.exists(wd.DB_PATH):
        db = wd.connect()
        try:
            db.execute("PRAGMA secure_delete=ON")  # overwrite it, or it can still be read out of the file
            db.execute("DELETE FROM geocache")
            db.commit()
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            db.close()
    if os.path.exists(backup.WARD_COPY):
        os.remove(backup.WARD_COPY)  # the next backup makes a new one
    shutil.rmtree(tiles, ignore_errors=True)


def forget(lat=None, lon=None):
    """One place, or all of them (which throws the key away too)."""
    with _lock:
        if lat is None:
            if os.path.exists(PATH):
                os.remove(PATH)
            return
        d = _load()
        d["places"] = [p for p in d["places"] if (p["lat"], p["lon"]) != (lat, lon)]
        _save(d)
