"""The Wi-Fi around you: which network you're on, which others there are, and how strong they come in. No windows in here."""
import os
import re

import btdev as bt
import sysutil as su

ENGLISH = {"LC_ALL": "C.UTF-8", "LANGUAGE": ""}  # so the answers can be read, with ’ and é left alone
GRADES = [(75, "Excellent", "q-excellent"), (58, "Good", "q-good"), (42, "Okay", "q-okay"), (30, "Weak", "q-weak"), (0, "Rough", "q-rough")]
HIDDEN = ""  # the name of a network that doesn't tell


def _run(*cmd, timeout=8):
    return su.run(list(cmd), timeout=timeout, env=dict(os.environ, **ENGLISH), errors="replace")


def split(line):
    """One line of `nmcli -t`: a : or \\ that's part of a name has a \\ in front."""
    parts = [""]
    for esc, plain in re.findall(r"\\(.)|([^\\])", line):
        if plain == ":":
            parts.append("")
        else:
            parts[-1] += esc or plain
    return parts


def tidy(name):
    """Anybody can call their network anything, also with line breaks in it."""
    return "".join(c if c.isprintable() else " " for c in name).strip()


def percent(dbm):
    """The way NetworkManager counts, so the network you're on compares with the rest: -40 dBm is all of it, -100 nothing."""
    return round(max(0, min(100, (dbm + 100) / 0.6)))


def grade(pct):
    """(word, style class)"""
    return next((word, css) for least, word, css in GRADES if pct >= least)


def band(mhz):
    return "2.4" if mhz < 3000 else "5" if mhz < 5925 else "6"


def channel(mhz):
    return 14 if mhz == 2484 else (mhz - 2407) // 5 if mhz < 3000 else (mhz - 5000) // 5 if mhz < 5925 else (mhz - 5950) // 5


def cards():
    """[(iface, state)] of every Wi-Fi card, or None without NetworkManager."""
    rc, out, _ = _run("nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "dev")
    rows = [split(ln) for ln in out.splitlines()]
    return [(r[0], r[2]) for r in rows if len(r) >= 3 and r[1] == "wifi"] if rc == 0 else None


def link(iface):
    """What this card is connected to right now, straight from the card: {name, dbm, signal, band, channel}, or None."""
    _rc, out, _ = _run("iw", "dev", iface, "link", timeout=4)
    if not out.startswith("Connected to"):
        return None
    get = lambda rx: (re.search(rx, out, re.M) or [None, ""])[1]  # noqa: E731
    raw = re.sub(rb"\\x([0-9a-fA-F]{2})", lambda m: bytes([int(m[1], 16)]), get(r"^\s*SSID: (.*)$").strip().encode())  # iw's way to write é
    dbm, mhz = get(r"^\s*signal: (-?\d+)"), get(r"^\s*freq: (\d+)")
    return {"name": tidy(raw.decode(errors="replace")), "dbm": int(dbm) if dbm else None, "signal": percent(int(dbm)) if dbm else 0,
            "band": band(int(mhz)) if mhz else "", "channel": channel(int(mhz)) if mhz else 0}


def heard(iface):
    """[{name, signal, bands, points, open, on}], one for each name, strongest first. What NetworkManager heard last: this doesn't scan."""
    _rc, out, _ = _run("nmcli", "-t", "-f", "IN-USE,SSID,FREQ,SIGNAL,SECURITY", "dev", "wifi", "list", "ifname", iface, "--rescan", "no")
    nets = {}
    for ln in out.splitlines():
        r = split(ln)
        try:
            on, name, mhz, signal, safe = r[0] == "*", tidy(r[1]), int(r[2].split()[0]), int(r[3]), r[4]
        except (ValueError, IndexError):
            continue
        n = nets.setdefault(name, {"name": name, "signal": 0, "bands": set(), "points": 0, "open": False, "on": False})
        n["signal"], n["points"], n["on"] = max(n["signal"], signal), n["points"] + 1, n["on"] or on
        n["bands"].add(band(mhz))
        n["open"] = n["open"] or safe in ("", "--")
    for n in nets.values():
        n["bands"] = sorted(n["bands"], key=float)
    return sorted(nets.values(), key=lambda n: (-n["signal"], n["name"].lower()))


def look():
    """{card, on, nets}. card: the one to scan with, "" if they're all off. on: the network you're connected to, or None. nets: the
    others. None if there's no Wi-Fi here at all. Not on the GTK thread."""
    have = cards()
    if not have:
        return None
    awake = [i for i, state in have if not state.startswith(("unmanaged", "unavailable"))]  # a parked one hears nothing
    links = {i: link(i) for i in awake}
    card = next((i for i in awake if links[i]), next(iter(awake), ""))
    nets = heard(card) if card else []
    on = links.get(card)
    if on is None:  # no `iw` here? Then what NetworkManager says
        n = next((n for n in nets if n["on"]), None)
        on = n and {"name": n["name"], "dbm": None, "signal": n["signal"], "band": " / ".join(n["bands"]), "channel": 0}
    return {"card": card, "on": on, "nets": [n for n in nets if not n["on"] and not (on and on["name"] and n["name"] == on["name"])]}


def ears():
    """Are Bluetooth headphones or a speaker connected? Not on the GTK thread."""
    try:
        return any(d.get("Connected") and bt.plays_sound(d) for d in (i.get(bt.DEV) or {} for i in bt.objects().values()))
    except Exception as e:  # noqa: BLE001  (no Bluetooth here)
        print("lab headphones:", e)
        return False


def scan(iface):
    """Goes round all the channels. Takes up to 15 seconds or so."""
    return _run("nmcli", "-t", "-f", "SSID", "dev", "wifi", "list", "ifname", iface, "--rescan", "yes", timeout=30)[0] == 0
