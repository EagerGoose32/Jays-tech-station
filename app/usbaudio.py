"""Sound over a USB cable: headphones, dongles, DACs and microphones. Who's plugged in, what they can do, and a few settings the
sound settings don't show. Works for any maker; Sennheisers are recognized by name. Asking takes a moment, so not on the GTK
thread. No windows in here."""
import os
import re

from gi.repository import GLib

import sysutil as su
import volume

ASOUND = "/proc/asound"
# who makes it, by USB maker number. Sonova has made the ones with the Sennheiser name since 2022, EPOS made the office and gaming ones
SENNHEISER = {"1377": "Sennheiser", "3542": "Sennheiser", "1395": "Sennheiser / EPOS"}
MAKERS = r"^(sonova consumer hearing( gmbh)?|sennheiser( electronic| communications)?( gmbh)?( & co\.? kg)?|dsea a/s|epos)\b[\s,:-]*"
ON_HEAD = r"head(phone|set)|ear(phone|bud)|\bbuds\b|accentum|momentum|\bhdb? ?\d{3}"
DONGLE = r"\bbtd[ -]?\d{3}|dongle|bluetooth"
GAMEPADS = {"054c"}  # a PlayStation controller has a headphone jack, so it's a sound card too
USUAL = 48000        # what Linux plays everything at unless it's told otherwise
RATES = (44100, 48000, 88200, 96000, 176400, 192000)
DROPIN = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(su.HOME, ".config"), "pipewire", "pipewire.conf.d",
                      "60-jays-tech-station-rates.conf")


# ------------------------------------------------------------------ what a card can do
def formats(num):
    """{"play": [(bits, [rates])], "rec": […]} for ALSA card number num, from the kernel's own list."""
    out, side, bits = {"play": [], "rec": []}, None, 0
    for path in su.listdir(f"{ASOUND}/card{num}"):
        if not re.fullmatch(r"stream\d+", path):
            continue
        for line in su.read(f"{ASOUND}/card{num}/{path}").splitlines():
            word, _, rest = line.strip().partition(":")
            if word in ("Playback", "Capture"):
                side = "play" if word == "Playback" else "rec"
            elif word == "Format":
                m = re.search(r"\b[SU](\d+)", rest)
                bits = int(m[1]) if m else 0
            elif word == "Rates" and side:
                rates = [int(r) for r in re.findall(r"\d+", rest)]
                if "continuous" in rest:  # "8000 - 48000 (continuous)": anything in between
                    rates = [r for r in RATES if rates[0] <= r <= rates[-1]]
                out[side].append([bits, rates])
            elif word == "Bits" and side and out[side] and rest.strip().isdigit():
                out[side][-1][0] = int(rest)  # (24 bits often travel in a 32-bit box)
    return out


def khz(rate):
    return f"{rate / 1000:g} kHz"


def best(fmts):
    """'up to 24-bit, 96 kHz', or '' if the kernel doesn't say."""
    fmts = [(b, r) for b, r in fmts if b and r]
    if not fmts:
        return ""
    b, rates = max(fmts, key=lambda f: (f[0], max(f[1])))
    return f"up to {b}-bit, {khz(max(rates))}"


def rates_of(num):
    return sorted({r for _b, rates in formats(num)["play"] for r in rates})


def playing(num):
    """What's going over the cable this moment: '24-bit, 44.1 kHz', or '' when it's quiet."""
    text = su.read(f"{ASOUND}/card{num}/pcm0p/sub0/hw_params")
    rate, fmt = re.search(r"^rate: (\d+)", text, re.M), re.search(r"^format: [SU](\d+)", text, re.M)
    if not rate:
        return ""
    return (f"{fmt[1]}-bit, " if fmt else "") + khz(int(rate[1]))


# ------------------------------------------------------------------ who's there
def clean(name):
    """The model, without the maker's paperwork: 'Sonova Consumer Hearing ACCENTUM Plus' -> 'ACCENTUM Plus'."""
    name = " ".join((name or "").replace("_", " ").split())
    return re.sub(MAKERS, "", name, flags=re.I) or name


def kind_of(name, vid="", form="", plays=True):
    """'headphones', 'dongle', 'gamepad', 'sound' (a DAC, speakers…) or 'mic'."""
    if vid in GAMEPADS:
        return "gamepad"
    if not plays:
        return "mic"
    if re.search(DONGLE, name, re.I):
        return "dongle"
    if form in ("headset", "headphone") or re.search(ON_HEAD, name, re.I):
        return "headphones"
    return "sound"


def _jobs(card):
    """[(profile, what it's called here)]: what the card can be used for."""
    out, said = [], set()
    for p, info in (card.get("profiles") or {}).items():
        info = info if isinstance(info, dict) else {}
        if str(info.get("available", "yes")).lower() in ("no", "false"):
            continue
        play, rec = "output:" in p, "input:" in p
        text = ("Off" if p == "off" else "Raw, for music software (Pro Audio)" if p == "pro-audio" else "Sound and microphone" if play and rec
                else "Sound only" if play else "Microphone only" if rec else info.get("description") or p)
        if text in said:  # several ways to play sound: say which
            text = f"{text}: {info.get('description') or p}"
        said.add(text)
        out.append((p, text))
    return out


def _of(card, things, prefix):
    """The output or microphone that belongs to a card. Its name has the card's name in it."""
    stem = f"{prefix}.{card.get('name', '').partition('.')[2]}."
    return next((t["name"] for t in things if t.get("name", "").startswith(stem) and not t["name"].endswith(".monitor")), "")


def any_plugged():
    """Is there a USB sound card at all? Costs next to nothing, so everything else can wait for a yes."""
    return any(re.fullmatch(r"card\d+", c) and su.exists(f"{ASOUND}/{c}/usbid") for c in su.listdir(ASOUND))


def devices():
    """Everything that does sound over USB, headphones first and Sennheisers before the rest:
    [{id, card, num, name, maker, sennheiser, kind, sink, source, here, pct, jobs, job, best, rates}]. here: sound goes there now."""
    if not any_plugged():
        return []
    sinks, sources, now, out = volume.pj("sinks"), volume.pj("sources"), volume.default("sink"), []
    for c in volume.pj("cards"):
        p = c.get("properties") or {}
        if not (str(c.get("name", "")).startswith("alsa_card.usb-") or p.get("device.bus") == "usb"):
            continue
        num = str(p.get("alsa.card", p.get("api.alsa.card", "")))
        vid, _, pid = su.read(f"{ASOUND}/card{num}/usbid").strip().lower().partition(":")
        full = p.get("device.product.name") or p.get("device.description") or c["name"]
        name = "DualShock 4" if full == "Wireless Controller" else clean(full)
        fmts, sink, jobs = formats(num), _of(c, sinks, "alsa_output"), _jobs(c)
        plays = bool(sink or fmts["play"] or any("output:" in j for j, _t in jobs))
        senn = vid in SENNHEISER or "sennheiser" in f"{full} {p.get('device.vendor.name', '')}".lower()
        out.append({"id": f"{vid}:{pid}" if vid else c["name"], "card": c["name"], "num": num, "name": name, "sennheiser": senn,
                    "maker": SENNHEISER.get(vid, "Sennheiser") if senn else p.get("device.vendor.name", ""),
                    "kind": kind_of(name, vid, p.get("device.form_factor", ""), plays), "sink": sink,
                    "source": _of(c, sources, "alsa_input"), "here": bool(sink) and sink == now,
                    "pct": volume.vol_pct(next((x for x in sinks if x["name"] == sink), {})), "jobs": jobs,
                    "job": c.get("active_profile") or "", "best": best(fmts["play"] or fmts["rec"]), "rates": rates_of(num)})
    order = ("headphones", "dongle", "sound", "gamepad", "mic")
    return sorted(out, key=lambda d: (order.index(d["kind"]), not d["sennheiser"], d["name"]))


def same(d, bluez):
    """Are these the headphones you also paired? The cable and Bluetooth use the same model name (you may have renamed the
    Bluetooth one, but it remembers its own)."""
    def plain(n):
        return re.sub(r"[^a-z0-9]", "", re.sub(r"\bwireless\b", "", clean(n).lower()))
    return d["kind"] == "headphones" and plain(d["name"]) in {plain(bluez.get(k, "")) for k in ("Name", "Alias")} - {""}


# ------------------------------------------------------------------ changing things
def use_for(d, job):
    """'' or what went wrong."""
    if job not in [j for j, _t in d["jobs"]]:
        return "It can't do that."
    rc, _out, err = su.run(["pactl", "set-card-profile", d["card"], job])
    return "" if rc == 0 else err.strip() or "The sound system said no."


def following():
    """Does the sample rate go along with the music? (Saved in a file of our own, so it's there after a restart too.)"""
    return os.path.exists(DROPIN)


def _allowed():
    """The rates PipeWire may use right now, or [] if it can't say."""
    rc, out, _ = su.run(["pw-metadata", "-n", "settings", "0", "clock.allowed-rates"], timeout=4)
    m = re.search(r"key:'clock\.allowed-rates' value:'\[([^\]]*)\]'", out) if rc == 0 else None
    return [int(r) for r in re.findall(r"\d+", m[1])] if m else []


def _allow(rates):
    rc, _out, _err = su.run(["pw-metadata", "-n", "settings", "0", "clock.allowed-rates", f"[ {' '.join(map(str, rates))} ]"], timeout=4)
    return rc == 0


def follow(on, rates=()):
    """Let the rate go along with the music, for the rates your gear can do. Works right away and stays. '' or what to know."""
    if on:
        want = sorted({USUAL, *(r for r in rates if r in RATES)})
        if not following():
            su.conf_set("usb_rates_before", _allowed())
        os.makedirs(os.path.dirname(DROPIN), exist_ok=True)
        with open(DROPIN, "w", encoding="utf-8") as f:
            f.write("# Made by Tech Station: Audio > Match the music's sample rate. Switch it off there, or delete this file.\n"
                    f"context.properties = {{\n    default.clock.allowed-rates = [ {' '.join(map(str, want))} ]\n}}\n")
    else:
        want = su.conf_get("usb_rates_before") or [USUAL]
        if following():
            os.remove(DROPIN)
    return "" if _allow(want) else "Saved. It starts the next time you log in."


# ------------------------------------------------------------------ moving the sound over when you plug something in
def auto():
    return [i for i in su.conf_get("usb_audio_auto") or [] if isinstance(i, str)]


def set_auto(which, on):
    su.conf_set("usb_audio_auto", [i for i in auto() if i != which] + [which] * bool(on))


class Arrivals:
    """Sends the sound to the ones you picked when they get plugged in. Only listens if you picked any, and only acts on
    what's new: moving the sound somewhere else yourself afterwards stays that way."""
    AGAIN = 30  # seconds: is the sound system still talking to us?

    def __init__(self, tell):
        self.tell, self.known, self._tick, self._busy, self._more = tell, None, 0, False, False
        self.watch = volume.Watcher(self.look)

    def settle(self):
        """Start or stop, depending on whether you picked any."""
        if auto() and not self._tick:
            self._tick = GLib.timeout_add_seconds(self.AGAIN, lambda: (self.watch.start(), True)[1])
            self.watch.start()
            self.look()
        elif not auto() and self._tick:
            self.stop()

    def stop(self):
        if self._tick:
            GLib.source_remove(self._tick)
        self._tick, self.known = 0, None
        self.watch.stop()

    def look(self):
        if self._busy:
            self._more = True
            return
        self._busy = True
        su.background(devices, self._got)

    def _got(self, devs):
        self._busy = False
        if self._tick and not isinstance(devs, Exception):
            now = {d["sink"]: d for d in devs if d["sink"]}
            new = [d for s, d in now.items() if self.known is not None and s not in self.known and d["id"] in auto()]
            self.known = set(now)
            if new and not new[0]["here"]:
                su.background(lambda: volume.send_to(new[0]["sink"]), lambda _r: self.tell("Sound", f"Sound goes to {new[0]['name']} now."))
        if self._more:
            self._more = False
            self.look()
