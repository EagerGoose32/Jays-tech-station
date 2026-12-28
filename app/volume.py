"""How loud, and where the sound goes. The Audio page, the music card and the strip on Home all use this, through pactl, which
PipeWire answers on modern Linux. Everything that asks waits for an answer, so not on the GTK thread. No windows in here."""
import json
import re

from gi.repository import GLib

import eqapps
import sysutil as su

NOW = "@DEFAULT_SINK@"  # pactl's name for the output in use
SETTLE = 120            # ms: one change comes as several events


def pj(kind):
    rc, out, _ = su.run(["pactl", "-f", "json", "list", kind], timeout=5)
    try:
        return json.loads(out) if rc == 0 else []
    except ValueError:
        return []


def default(kind):
    rc, out, _ = su.run(["pactl", f"get-default-{kind}"], timeout=4)
    return out.strip()


def vol_pct(obj):
    v = obj.get("volume") or {}
    vals = []
    for ch in v.values():
        try:
            vals.append(int(str(ch.get("value_percent", "0")).rstrip("%")))
        except ValueError:
            pass
    return max(vals) if vals else 0


def nice(o):
    d = o.get("description") or o.get("name", "")
    n = o.get("name", "")
    if n.startswith("bluez_"):
        return d, "🎧"
    if ".usb-" in n:  # 'Sonova Consumer Hearing ACCENTUM Plus Analog Stereo': only the middle says something
        import usbaudio  # (it needs this file too)
        d = usbaudio.clean(re.sub(r"( (Analog|Digital))? (Stereo|Mono)( \(IEC958\))?$", "", d))
        return d, "🎙" if "alsa_input" in n else "🎧" if usbaudio.kind_of(d) in ("headphones", "dongle") else "🔈"
    if "hdmi" in n and "pci-0000_01_00" in n:
        return "TV / monitor (HDMI)", "📺"
    if re.search(r"HDMI / DisplayPort \d", d):
        return d.replace("Comet Lake PCH cAVS ", "Intel "), "🖥"
    if n in eqapps.SINKS:
        return eqapps.SINKS[n].name.removesuffix(" Effects") + " effects", "✨"
    if n.endswith("sofhdadsp__sink") or "Speaker" in d:
        return "Laptop speakers / headphone jack", "🔊"
    if "source" in n and "sofhdadsp" in n:
        return ("Laptop microphone" if "_6__" in n else "Headset mic (jack)"), "🎙"
    return d.replace("Comet Lake PCH cAVS ", ""), "🔈"


def unused_port(s, dsink):
    """An HDMI/DisplayPort output with nothing on it (laptops list several)."""
    return bool(re.search(r"HDMI / DisplayPort \d", s.get("description", ""))
                and s.get("state") == "SUSPENDED" and s["name"] != dsink)


DRAWINGS = {"🎧": "headphones", "📺": "monitor", "🖥": "monitor"}  # the rest gets a speaker


def now():
    """{pct, mute, name, title, icon, outputs: [(name, title)]} for the output in use, or None if there's no sound to speak of.
    outputs: the ones you'd pick. Not an equalizer's, and no HDMI ports with nothing on them."""
    sinks, cur = pj("sinks"), default("sink")
    s = next((x for x in sinks if x.get("name") == cur), None)
    if s is None:
        return None
    title, mark = nice(s)
    return {"pct": vol_pct(s), "mute": bool(s.get("mute")), "name": cur, "title": title, "icon": DRAWINGS.get(mark, "speaker"),
            "outputs": [(x["name"], nice(x)[0]) for x in sinks if x["name"] not in eqapps.SINKS and not unused_port(x, cur)]}


def goes_to():
    """(its name, what we call it) of what you hear it from. Behind an equalizer that's a real output again: the one that's at work, and Bluetooth first."""
    sinks, cur = pj("sinks"), default("sink")
    real = [s for s in sinks if s.get("name") not in eqapps.SINKS]
    s = next((s for s in real if s.get("name") == cur), None) or min((s for s in real if s.get("state") == "RUNNING"), key=lambda s: not s["name"].startswith("bluez_"), default=None)
    return (s["name"], nice(s)[0]) if s else (cur, "")


def set_to(pct, name=NOW):
    su.run(["pactl", "set-sink-volume", name, f"{int(max(0, min(150, pct)))}%"])


def mute(on, name=NOW):
    su.run(["pactl", "set-sink-mute", name, "1" if on else "0"])


def send_to(name):
    """Sound goes there from now on. Apps that were on a real device move along; ones going through an effects app don't."""
    su.run(["pactl", "set-default-sink", name])
    sinks = {s["index"]: s["name"] for s in pj("sinks")}
    for i in pj("sink-inputs"):
        if sinks.get(i.get("sink")) not in eqapps.SINKS:
            su.run(["pactl", "move-sink-input", str(i["index"]), name])


class Watcher:
    """Says when something about the sound changed: the keys on your keyboard, headphones coming or going. Nothing is asked
    in between."""

    def __init__(self, changed):
        self.changed, self.p, self._due, self._round = changed, None, 0, 0

    def start(self):
        if self.p is None and not su.FAKE:
            self._round += 1
            me = self._round
            self.p = su.stream(["pactl", "subscribe"], lambda line: self._heard(line, me), lambda _rc: self._over(me))

    def stop(self):
        p, self.p = self.p, None
        self._round += 1
        su.stop(p)
        if self._due:
            GLib.source_remove(self._due)
            self._due = 0

    def _heard(self, line, me):
        # (every program that asks something shows up as a 'client'. We'd be answering ourselves)
        if me == self._round and re.search(r" on (sink|server|card) ", line) and not self._due:
            self._due = GLib.timeout_add(SETTLE, self._tell)

    def _tell(self):
        self._due = 0
        self.changed()
        return False

    def _over(self, me):
        if me == self._round:  # the sound system restarted. Home starts it again the next time it shows
            self.p = None
