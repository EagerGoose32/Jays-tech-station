"""Finding headphones you've put down somewhere. They have no GPS, so there are three ways: how strong their Bluetooth
signal is, playing a sound through them, and remembering where this PC last had them (off until you switch it on)."""
import math
import os
import re
import struct
import tempfile
import time
import wave

import btdev as bt
import gadgets
import sysutil as su
import wardrive as wd

SAVE_EVERY = 300  # seconds between notes of the same place


# ------------------------------------------------------------------ signal
def signal(path, d):
    """The signal right now, or None. Connected headphones: asked from the radio. Others: what a search last heard."""
    if not d.get("Connected"):
        return d.get("RSSI")
    hci = bt.adapter_of(path).rsplit("/", 1)[-1]
    rc, out, _ = su.run(["hcitool", "-i", hci, "rssi", d.get("Address", "")], timeout=4)
    m = re.search(r"RSSI return value:\s*(-?\d+)", out) if rc == 0 else None
    return int(m[1]) if m else None


def closeness(rssi):
    """(0 to 1, in words). While connected, many radios don't give a real level but how far it is from "just right",
    where 0 is fine and -10 is getting weak. Real levels are around -30 (touching) to -95 (almost gone)."""
    if rssi is None:
        return 0.0, "No signal"
    if rssi > -25:
        f = max(0.0, min(1.0, 1 + rssi / 20))
        return f, "Very close" if rssi >= -1 else "Close" if rssi >= -6 else "A room or a wall away" if rssi >= -13 else "Far off"
    return max(0.02, min(1.0, (rssi + 95) / 60)), gadgets.nearness(rssi).capitalize()


def trend(seen):
    """'warmer', 'colder' or '' from the last few signals (oldest first)."""
    if len(seen) < 6:
        return ""
    old, new = sum(seen[-6:-3]) / 3, sum(seen[-3:]) / 3
    return "warmer" if new - old >= 2 else "colder" if old - new >= 2 else ""


# ------------------------------------------------------------------ sound
def sink_of(mac, sinks):
    """The output that plays through these headphones ('' if there isn't one)."""
    m = mac.replace(":", "_").lower()
    return next((s["name"] for s in sinks if s["name"].startswith("bluez_") and m in s["name"].lower()), "")


def make_chirp(path, rate=44100):
    """Three rising chirps: easy to place by ear, unlike a steady tone."""
    out = bytearray()
    for _ in range(3):
        phase = 0.0
        n = int(rate * 0.45)
        for i in range(n):
            phase += 2 * math.pi * (1200 + 2300 * i / n) / rate
            out += struct.pack("<h", int(24000 * math.sin(phase) * min(1, i / 400, (n - i) / 400)))
        out += bytes(2 * int(rate * 0.2))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(out))


def play(sink):
    """Chirps at full volume, then puts the volume back. Returns '' or what went wrong."""
    rc, out, _ = su.run(["pactl", "get-sink-volume", sink], timeout=4)
    was = re.search(r"(\d+)%", out) if rc == 0 else None
    fd, path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        make_chirp(path)
        su.run(["pactl", "set-sink-volume", sink, "100%"], timeout=4)
        rc, _, err = su.run(["paplay", f"--device={sink}", path], timeout=15)
        return "" if rc == 0 else err.strip() or "the sound didn't play"
    finally:
        if was:
            su.run(["pactl", "set-sink-volume", sink, f"{was[1]}%"], timeout=4)
        os.unlink(path)


# ------------------------------------------------------------------ last seen
def remembering():
    return bool(su.conf_get("headphones_remember", False))


def remember(on):
    su.conf_set("headphones_remember", bool(on))
    if not on:
        su.conf_set("headphones_seen", {})


def last_seen(mac):
    return (su.conf_get("headphones_seen", {}) or {}).get(mac)


def wifi_name():
    rc, out, _ = su.run(["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi", "list", "--rescan", "no"], timeout=6)
    lines = out.splitlines() if rc == 0 else []
    return next((x[4:].replace("\\:", ":") for x in lines if x.startswith("yes:")), "")


def place():
    """Where this PC is, only from networks you've logged yourself in Wardriving. Nothing is looked up online."""
    try:
        fix, _how = wd.locate(wd.nm_scan(), online=False)
    except Exception as e:  # noqa: BLE001  a missing or locked log only means no position
        print("headphones, last seen:", e)
        fix = None
    return {k: round(fix[k], 5) for k in ("lat", "lon", "acc")} if fix else {}


def note(rows):
    """Write down the connected ones. rows: [(address, name)]. Runs in the background once a minute."""
    if not rows or not remembering():
        return
    seen, now, wifi, where = dict(su.conf_get("headphones_seen", {}) or {}), int(time.time()), wifi_name(), None
    due = [r for r in rows if now - seen.get(r[0], {}).get("t", 0) >= SAVE_EVERY or seen[r[0]].get("wifi") != wifi]
    for mac, name in due:
        where = place() if where is None else where
        seen[mac] = {"name": name, "t": now, "wifi": wifi, **where}
    if due and remembering():  # you may have switched it off meanwhile
        su.conf_set("headphones_seen", seen)
