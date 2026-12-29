"""Sennheiser ACCENTUM and MOMENTUM headphones (the ones that use the Smart Control Plus phone app). Built around the
ACCENTUM Plus, and the driver to read if you're writing your own.

It asks the headphones about every setting and shows the ones they answer, so one driver covers the family. What the
command numbers mean was worked out by other people and is used here as facts, no code copied:
github.com/Cat-Ling/accentum-plus-linux (ACCENTUM Plus), Oein/sennheiser-desktop-client (ACCENTUM),
Ariazonaa/momentum-control and agrmohit/momentum-menu (MOMENTUM 4, recorded multipoint traffic).

ORDERS lists everything this driver may change. Factory reset, firmware, power and "forget this device" commands aren't
in it, so a bug here can't send them."""
import struct
import threading
import time

from headphones.base import Control, HeadphoneDriver, Trouble
from headphones.gaia import Gaia, Refused, Silent

SENNHEISER = 0x0495
WIND, ADAPTIVE = 1, 3  # entries in the noise cancelling table
CODECS = {0: "SBC", 1: "AAC", 2: "aptX", 3: "aptX LL", 5: "aptX HD", 6: "FastStream", 7: "LHDC", 8: "aptX Adaptive",
          9: "aptX Lossless", 10: "LC3"}
SUBSCRIBE = 0x0007
NEWS_ABOUT = (2, 3, 4, 8, 10, 11, 12, 13)  # wearing, battery, sound, EQ, paired devices, touch, transparency, ANC
SWITCHES = {"on_head": 0x0400, "auto_answer": 0x080A, "smart_pause": 0x080C, "comfort_call": 0x0814, "bass": 0x1008,
            "pause_through": 0x1800}
CONNECT, DISCONNECT = 0x1402, 0x1403
ORDERS = {SUBSCRIBE, 0x0405, 0x0600, 0x0801, 0x0803, 0x0805, 0x1001, 0x1606, 0x1802, 0x1804, 0x1A00, 0x1A02, 0x1A04,
          CONNECT, DISCONNECT, *SWITCHES.values()}


def text(p):
    return bytes(p).split(b"\0")[0].decode("utf-8", "replace").strip()


def one(key, top=1, turn=None):
    """Reads a single number from 0 to top. Anything else is ignored, which leaves that setting off the page."""
    def read(p):
        if len(p) != 1 or p[0] > top:
            return {}
        return {key: turn(p[0]) if turn else p[0]}
    return read


def gains(p):
    return [g / 10 for g in struct.unpack(f">{len(p)}b", p)]


def eq_range(p):
    if len(p) < 3 or not 1 <= p[0] <= 16:
        return {}
    lo, hi = gains(p[1:3])
    return {"eq_n": p[0], "eq_min": lo, "eq_max": hi} if lo < 0 < hi else {}


def device(p):
    """[place, priority, connected, name…]. A place whose device was forgotten answers FF FF FF."""
    if len(p) < 4 or p[0] == 0xFF or p[2] > 1:
        return None
    return {"place": p[0], "name": text(p[3:]) or f"Device {p[0] + 1}", "on": p[2] == 1}


# question: how to read the answer. The headphones also send these by themselves when something changes
QUESTIONS = {
    0x0603: one("battery", 100),
    0x0602: lambda p: {"charging": p[0] in (1, 2)} if p and p[0] <= 2 else {},
    0x0402: one("worn", 3, lambda v: {2: False, 3: True}.get(v)),
    0x0401: one("on_head", 1, bool),
    0x0406: one("hires", 1, lambda v: not v),  # 1 = "better compatibility"
    0x0601: lambda p: {"power_off": p[1] << 8 | p[2]} if len(p) == 3 and p[0] == 0 else {},
    0x0800: lambda p: {"codec": CODECS.get(p[0], "")} if len(p) == 1 else {},
    0x0802: one("prompts", 2),
    0x0804: lambda p: {"sound": p[1]} if len(p) == 2 and p[0] == 0 else {},
    0x0806: one("sidetone", 5),
    0x080B: one("auto_answer", 1, bool),
    0x080D: one("smart_pause", 1, bool),
    0x0815: one("comfort_call", 1, bool),
    0x1000: eq_range,
    0x1009: one("bass", 1, bool),
    0x1201: lambda p: {"firmware": ".".join(map(str, struct.unpack(">3H", p)))} if len(p) == 6 else {},
    0x1206: lambda p: {"model": text(p)},
    0x1607: one("touch", 1, lambda v: not v),  # 1 = locked
    0x1801: one("pause_through", 1, bool),
    0x1803: one("through_level", 100),
    0x1805: one("through", 1, bool),
    0x1A01: lambda p: {"table": dict(zip(p[::2], p[1::2]))} if p and len(p) % 2 == 0 else {},
    0x1A03: one("blend", 100),
    0x1A05: one("anc", 1, bool),
}
WITH = {0x0601: b"\0"}  # questions that need something said with them
NOISE = (0x1A05, 0x1805, 0x1A01, 0x1A03, 0x1803)
CHECK = {"noise": NOISE, "anc_strength": NOISE, "wind": NOISE, "through_level": NOISE, "sound": (0x0804,),
         "hires": (0x0406, 0x0804), "power_off": (0x0601,), "prompts": (0x0802,), "sidetone": (0x0806,),
         "touch": (0x1607,)}

NOISE_IS, SOUND, WEAR, CALLS, OTHER = "Noise control", "Sound", "Wearing & touch", "Calls", "Power & voice"


class Sennheiser(HeadphoneDriver):
    name = "Sennheiser ACCENTUM / MOMENTUM"
    uuid = "a2129ff3-081b-4c45-8afe-469d9c4842ec"
    notes = "Made for the ACCENTUM Plus. Other models show the settings they answer to."
    controls = (
        Control("noise", "buttons", NOISE_IS, "Mode", options=(("anc", "Noise cancelling"), ("adaptive", "Adaptive"),
                                                              ("through", "Transparency"), ("off", "Off"))),
        Control("anc_strength", "level", NOISE_IS, "Strength", "How much noise it takes away.", only=("noise", "anc")),
        Control("through_level", "level", NOISE_IS, "Transparency", "How much of the outside world comes through.",
                only=("noise", "through")),
        Control("wind", "choice", NOISE_IS, "Wind reduction", "Less rumble outdoors.",
                options=((0, "Off"), (2, "Automatic"), (1, "Strongest"))),
        Control("pause_through", "switch", NOISE_IS, "Pause music in transparency", "So you can talk to someone."),
        Control("sound", "choice", SOUND, "Sound mode", "The equalizer below only works in Equalizer mode.",
                options=((0, "Plain"), (1, "Equalizer"), (2, "Podcast (clearer voices)"))),
        Control("eq", "eq", SOUND, "Equalizer", "Runs in the headphones themselves, separately from any equalizer app on this PC."),
        Control("bass", "switch", SOUND, "Bass boost"),
        Control("hires", "switch", SOUND, "High-res audio", "Lets them use their better codecs. If the sound cuts out, "
                                                           "switch it off. Podcast mode needs it off."),
        Control("on_head", "switch", WEAR, "Notice when I'm wearing them"),
        Control("smart_pause", "switch", WEAR, "Pause when I take them off"),
        Control("touch", "switch", WEAR, "Touch controls", "Off = brushing the ear cup does nothing."),
        Control("sidetone", "level", CALLS, "Hear my own voice", "So you don't shout. 0 is off.", lo=0, hi=5),
        Control("comfort_call", "switch", CALLS, "Comfort call", "More natural voices on calls."),
        Control("auto_answer", "switch", CALLS, "Answer calls automatically"),
        Control("power_off", "choice", OTHER, "Switch off by themselves", "When they're not being used.",
                options=((900, "After 15 minutes"), (1800, "After 30 minutes"), (3600, "After an hour"), (0, "Never"))),
        Control("prompts", "choice", OTHER, "Voice and tones", options=((2, "Voice and tones"), (1, "Tones only"), (0, "Silent"))),
    )
    eq_bands = ("Bass", "Low mids", "Mids", "High mids", "Treble")
    eq_presets = {"Flat": (0, 0, 0, 0, 0), "More bass": (4, 2, 0, 0, 0), "Less bass": (-4, -2, 0, 0, 0),
                  "Clear voices": (-3, -1, 2, 3, 0), "Brighter": (0, 0, 0, 2, 4), "Bass and treble": (4, 1, -1, 1, 4),
                  "Late night": (-3, 0, 1, 1, -2)}
    firmware_help = ("Sennheiser only gives updates out through its phone app. Open Smart Control Plus on your phone, connect "
                     "the headphones to it, and start the update there. Keep them charged and nearby until it's done. "
                     "Leave this page first: only one app can use their settings at a time.")
    firmware_links = (("Get the phone app", "https://sennheiser-hearing.com/smart-control-plus-app"),
                      ("What's in each version", "https://www.reddit.com/user/sennheiserconsumer/comments/1ine3u0/"
                                                 "latest_firmware_systems_release_for_sennheiser/"))

    def __init__(self, link):
        super().__init__(link)
        self.raw, self.places, self._lock = {}, {}, threading.RLock()
        self.gaia = Gaia(link, SENNHEISER, self._news)

    def on_data(self, data):
        self.gaia.feed(data)

    # ------------------------------------------------------------ asking
    def _ask(self, question, **kw):
        """Ask one thing and note the answer. Not knowing it is fine: that setting just isn't shown."""
        try:
            answer = self.gaia.ask(question, WITH.get(question, b""), **kw)
        except Refused:
            return
        with self._lock:
            self.raw.update(QUESTIONS[question](answer))

    def _order(self, order, *data):
        if order not in ORDERS:
            raise ValueError(f"{order:04X} isn't something this driver may send")
        return self.gaia.ask(order, bytes(data))

    def read(self):
        for about in NEWS_ABOUT:
            try:
                self._order(SUBSCRIBE, about)
            except Refused:
                pass
        quiet = 0
        for q in QUESTIONS:
            try:
                self._ask(q, wait=1.5)
                quiet = 0
            except Silent:  # some firmware ignores what it doesn't know instead of saying no
                quiet += 1
                if quiet >= 4:
                    raise
        self._read_eq()
        self._read_devices()
        return self.state()

    def glance(self):
        for about in (2, 3, 12, 13):  # wearing, battery, transparency, ANC
            try:
                self._order(SUBSCRIBE, about)
            except Refused:
                pass
        for q in (0x1206, 0x0603, 0x0602, 0x0402, *NOISE):  # (the model decides how the modes work)
            self._ask(q, wait=1.5)
        return self.state()

    def who(self):
        try:
            self._order(SUBSCRIBE, 8)  # paired devices
        except Refused:
            pass
        self._ask(0x1201)  # (what "disconnect" does depends on the firmware)
        self._read_devices()
        return self.state()

    def _read_eq(self):
        n = self.raw.get("eq_n")
        if not n:
            return
        try:
            p = self.gaia.ask(0x1003, b"\0")
            if len(p) != n:
                raise Refused(0x1003, 0)
        except Refused:  # one at a time, then. The answer is [gain], or [band, gain]
            try:
                p = b"".join(self.gaia.ask(0x1002, bytes((i,)))[-1:] for i in range(n))
            except Refused:
                return
        if len(p) == n:
            with self._lock:
                self.raw["eq"] = gains(p)

    def _read_devices(self):
        """Who the headphones know. Places can shift and have gaps, so this is read again before anything is changed."""
        try:
            n = int.from_bytes(self.gaia.ask(0x1400), "big")
            found, place = {}, 0
            while len(found) < n and place < 16:
                try:
                    d = device(self.gaia.ask(0x1401, bytes((place,))))
                except Refused:
                    d = None
                if d:
                    found[place] = d
                place += 1
        except (Refused, Silent):
            return
        extra = {}
        for q, key in ((0x1407, "own"), (0x1409, "most")):
            try:
                p = self.gaia.ask(q)
                if len(p) == 1:
                    extra[key] = p[0]
            except (Refused, Silent):
                pass
        with self._lock:
            self.places = found
            self.raw.update(extra)

    # ------------------------------------------------------------ what the page gets
    def state(self):
        with self._lock:
            r = dict(self.raw)
            here = self._here()
            places = [dict(d, here=p == here) for p, d in sorted(self.places.items())]
        keep = ("battery", "charging", "codec", "firmware", "model", "through_level", "pause_through", "bass", "hires",
                "on_head", "smart_pause", "touch", "sidetone", "comfort_call", "auto_answer", "prompts", "sound")
        s = {k: r[k] for k in keep if k in r}
        if r.get("worn") is not None:
            s["worn"] = r["worn"]
        if r.get("power_off") in (0, 900, 1800, 3600):  # anything else isn't the seconds we expect, so leave it alone
            s["power_off"] = r["power_off"]
        table = r.get("table", {})
        if "anc" in r and "through" in r:
            # on the plain ACCENTUM these are two separate switches; on the others transparency is a kind of ANC
            through = r["through"] and (r["anc"] or self._plain())
            s["noise"] = "through" if through else "off" if not r["anc"] else "adaptive" if table.get(ADAPTIVE) == 1 else "anc"
            if ADAPTIVE not in table or self._plain():
                s["noise_without"] = ("adaptive",)
        if "blend" in r and not self._plain():
            s["anc_strength"] = 100 - r["blend"]  # they count from full noise cancelling (0) to letting it all in (100)
        if table.get(WIND, 9) <= 2:
            s["wind"] = table[WIND]
        if r.get("eq"):
            s["eq"] = {"gains": r["eq"], "min": r["eq_min"], "max": r["eq_max"]}
        if places:
            s["devices"], s["devices_max"] = places, r.get("most") or 2
        return s

    def _here(self):
        """Which place is this PC: the connected one with its name, or else the one the headphones say is asking."""
        named = [p for p, d in self.places.items() if d["on"] and self.pc_name and d["name"] == self.pc_name]
        return named[0] if len(named) == 1 else self.raw.get("own")

    def _plain(self):
        return self.raw.get("model", "").upper().startswith("ACAEBT")

    def _news(self, maker, about, p):
        if maker != SENNHEISER:
            return
        with self._lock:
            if about == 0x1404 and len(p) == 2:
                if p[0] in self.places:
                    self.places[p[0]]["on"] = p[1] == 1
            elif about == 0x1002 and len(p) == self.raw.get("eq_n"):
                self.raw["eq"] = gains(p)
            elif about in QUESTIONS:
                self.raw.update(QUESTIONS[about](p))
            else:
                return
        if self.changed:
            self.changed(self.state())

    # ------------------------------------------------------------ changing things
    def set(self, key, value):
        do = getattr(self, "_set_" + key, None)
        try:
            if do:
                do(value)
            else:
                self._order(SWITCHES[key], int(bool(value)))
        except Refused as e:
            raise Trouble(self._no(key, value, e)) from None
        if key == "eq":
            self._ask(0x0804)
            self._read_eq()
            return self.state()
        check = CHECK.get(key) or (SWITCHES[key] + 1,)
        for wait in (0, 0.2, 0.5):  # some settings take a moment to show up
            time.sleep(wait)
            for q in check:
                self._ask(q)
            s = self.state()
            if s.get(key) == value:
                return s
        if key in ("anc_strength", "through_level"):  # models with fewer steps pick the nearest one
            return s
        raise Trouble("The headphones didn't keep that setting. It may not be possible with what they're doing right now.")

    def _no(self, key, value, e):
        if key == "sound" and value == 2 and self.raw.get("hires"):
            return "They can't do Podcast mode with High-res audio on. Switch that off first."
        if e.code in (0x01, 0x02):
            return "These headphones don't have that setting."
        return "The headphones said no. That can happen during a call, or while another app is changing them."

    def _table(self, entry, value):
        table = dict(self.raw.get("table") or {})
        table[entry] = value
        try:
            self._order(0x1A00, *[b for pair in table.items() for b in pair])
        except Refused:  # some models take one entry at a time
            self._order(0x1A00, entry, value)

    def _set_noise(self, mode):
        if mode == "off":
            self._order(0x1804, 0)
            self._order(0x1A04, 0)
        elif mode == "through":
            self._order(0x1A04, 0 if self._plain() else 1)
            self._order(0x1804, 1)
        else:
            self._order(0x1804, 0)
            self._order(0x1A04, 1)
            if ADAPTIVE in self.raw.get("table", {}) and not self._plain():
                self._table(ADAPTIVE, int(mode == "adaptive"))

    def _set_anc_strength(self, v):
        self._order(0x1A02, 100 - max(0, min(100, int(v))))

    def _set_through_level(self, v):
        self._order(0x1802, max(0, min(100, int(v))))

    def _set_wind(self, v):
        self._table(WIND, int(v))

    def _set_sound(self, v):
        self._order(0x0803, 0, int(v))

    def _set_eq(self, wanted):
        lo, hi, n = self.raw["eq_min"], self.raw["eq_max"], self.raw["eq_n"]
        if len(wanted) != n:
            raise Trouble(f"These headphones have {n} equalizer bands, not {len(wanted)}.")
        if self.raw.get("sound", 1) != 1:
            self._set_sound(1)
        for i, g in enumerate(wanted):
            self._order(0x1001, i, round(max(lo, min(hi, g)) * 10) & 0xFF)

    def _set_hires(self, on):
        if on and self.raw.get("sound", 1) not in (0, 1):
            self._set_sound(1)
        self._order(0x0405, int(not on))

    def _set_touch(self, on):
        self._order(0x1606, int(not on))

    def _set_sidetone(self, v):
        self._order(0x0805, max(0, min(5, int(v))))

    def _set_prompts(self, v):
        self._order(0x0801, int(v))

    def _set_power_off(self, v):
        self._order(0x0600, 0, *int(v).to_bytes(2, "big"))

    # ------------------------------------------------------------ multipoint: the devices they're connected to
    def _find(self, d):
        """Where that device is now. The list is read again, because places move around."""
        self._read_devices()
        same = [x for x in self.places.values() if x["name"] == d["name"]]
        here = next((x for x in same if x["place"] == d["place"]), None)
        if not here and len(same) != 1:
            raise Trouble(f"{d['name']} isn't in the headphones' list any more.")
        return here or same[0]

    def connect_device(self, d):
        now = self._find(d)
        if now["on"]:
            return self.state()
        most = self.raw.get("most") or 2
        if sum(x["on"] for x in self.places.values()) >= most:
            raise Trouble(f"They can only be connected to {most} devices at once. Disconnect one first.")
        try:
            self._order(CONNECT, now["place"])
        except Refused:
            raise Trouble("The headphones said no. Try again in a few seconds.") from None
        if not self._wait_for(now["place"], True, 9):
            raise Trouble(f"{d['name']} didn't answer. Check its Bluetooth is on and it's nearby. If it has forgotten the "
                          "headphones, pair them again from there.")
        return self.state()

    def disconnect_device(self, d):
        """Returns (state, kept): kept is False if this firmware forgot the device instead of only disconnecting it,
        or None if it had already gone, so there was nothing to learn."""
        now = self._find(d)
        if now["place"] == self._here():
            raise Trouble("That's this PC. Use Disconnect on the Bluetooth page.")
        if not now["on"]:
            return self.state(), None
        before = len(self.places)
        try:
            self._order(DISCONNECT, now["place"])
        except Refused:
            raise Trouble("These headphones don't allow that from here. Switch off Bluetooth on the other device instead.") from None
        gone = self._wait_for(now["place"], False, 5)
        self._read_devices()
        kept = len(self.places) >= before
        if kept and not gone:
            raise Trouble(f"{d['name']} is still connected. Try switching off Bluetooth there.")
        return self.state(), kept

    def _wait_for(self, place, on, secs):
        end = time.time() + secs
        while time.time() < end:
            time.sleep(0.4)
            try:
                p = self.gaia.ask(0x1404, bytes((place,)))
            except Refused:
                p = b""
            if len(p) == 2 and p[0] == place and (p[1] == 1) == on:
                self._read_devices()
                return True
            if not p and not on:
                return True  # its place is gone: disconnected, one way or another
        self._read_devices()
        return False


DRIVER = Sennheiser
