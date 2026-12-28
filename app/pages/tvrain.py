"""Rain or snow on the way: the TV says so on any channel, with the time and a little chime. Once when it's in the forecast for the next hours, and once more
shortly before it starts. When that is comes from forecast.py (the same forecast as the weather channel), how it looks is in tubeweather.py."""
import threading
import time

from gi.repository import GLib

import forecast
import mpvlib
import sysutil as su
import tubeweather as looks
import ui
import weather
from pages import tvweather

HOW = {"chime": "Chime", "quiet": "No sound", "off": "Off"}
AHEAD = 12 * 3600      # so long before, it says so for the first time
SOON = 65 * 60         # and for the second. (They say it by the hour, so it can't be more exact than that)
SAME = 3 * 3600        # a forecast changes a bit all the time: this much earlier or later is still the same rain
SHOWN, SLIDE = 9.0, 0.4  # seconds
STEP = 33              # ms between two pictures while it slides
BUSY = ("number", "banner", "message", "position", "controls", "volume")  # something else is written on the screen: it waits for that
SOFT, SOFTER = 0.8, 0.45  # how loud the chime is next to the show, and at night


def _bell(at, hz, loud, long):
    """One note: it rings out, the high parts of it first."""
    t = f"(t-{at})"
    return f"gte(t,{at})*{loud}*(1-exp(-400*{t}))*(exp(-{long}*{t})*sin(2*PI*{hz}*{t})+0.35*exp(-{long * 1.8}*{t})*sin(2*PI*{hz * 2}*{t})+0.12*exp(-{long * 3}*{t})*sin(2*PI*{hz * 3.01}*{t}))"


def _chime(*notes):
    return f"av://lavfi:aevalsrc=exprs='{'+'.join(_bell(*n) for n in notes)}':s=48000:d=2.4"


# Rain comes down, like drops. Snow is higher and slower, like little bells. Nothing like the tones of a real alarm: this isn't one
CHIMES = {"rain": _chime((0.02, 880, 0.16, 5), (0.20, 739.99, 0.16, 5), (0.38, 587.33, 0.18, 3.2)),
          "snow": _chime((0.02, 1174.66, 0.10, 4), (0.28, 1479.98, 0.09, 4), (0.54, 1760, 0.10, 2.6))}
CHIMES["sleet"] = CHIMES["rain"]
# "We interrupt this program" (tvbreak.py): four low notes going up, like the start of an old newscast. Never the two tones or the buzz of the real
# emergency system, please, or anything like it: it's against the law to imitate those, and for a good reason
CHIMES["break"] = _chime((0.02, 146.83, 0.24, 6), (0.20, 196, 0.24, 6), (0.38, 246.94, 0.24, 5), (0.58, 293.66, 0.30, 2.2))


def how():
    is_ = su.conf_get("tv_rain", "chime")
    return is_ if is_ in HOW else "chime"


def said(s, now, soon=False):
    """('Heavy snow around 11 PM', 'Until around 4 AM')"""
    what = ("Heavy " if s["heavy"] else "") + s["what"] + (" and thunder" if s["thunder"] else "")
    big = f"{what[0].upper()}{what[1:]}{' soon,' if soon else ''} around {weather.clock(s['from'])}"
    if s["to"] is None:
        return big, "And it goes on for a day or more"
    far = time.localtime(s["to"]).tm_yday != time.localtime(now).tm_yday and s["to"] - now > 18 * 3600
    return big, f"Until around {weather.clock(s['to'])}" + time.strftime(" on %A", time.localtime(s["to"])) * far


class Rain:
    def __init__(self, page):
        self.page = page
        self.spells, self.next, self.busy = [], 0, False   # what's coming, and when to ask again (time.time())
        self.told = []                                     # what it said already: [{"what", "from", "to", "soon": also shortly before?}]
        self.note, self.since = None, 0.0                  # what's on the screen: (icon, its words, big, small)
        self._timer, self._ringing = 0, None               # _ringing: (the thread, what ends it)
        self._other = "snow"

    @property
    def on(self):
        return self.note is not None

    # ------------------------------------------------------------ what's coming
    def second(self):
        """Once a second, while the TV is on."""
        if how() == "off" or not weather.on():
            return
        now = time.time()
        if not self.busy and now >= self.next:
            self.busy = True
            su.background(forecast.coming, self._got)
        if self.spells and not self.on and self.room():
            s = self.pick(now)
            if s:
                self.show(s["icon"], s["words"], *said(s, now, s["soon"]), s["what"])

    def again(self):
        """Another town, or the weather was switched on or off."""
        self.spells, self.told, self.next = [], [], 0

    def _got(self, r):
        self.busy, now = False, time.time()
        if isinstance(r, Exception):
            if not isinstance(r, (weather.NoPlace, weather.privacy.Blocked)):
                print("rain:", repr(r))
            self.next = now + (tvweather.WAIT if isinstance(r, (weather.NoPlace, weather.privacy.Blocked)) else tvweather.RETRY)
        else:
            self.spells, self.next = r

    def pick(self, now):
        """The next thing to say, or None. What it returns counts as said."""
        self.told = [m for m in self.told if m["to"] > now - SAME]
        for s in self.spells:
            to = s["to"] or s["from"] + 48 * 3600
            m = next((m for m in self.told if m["what"] == s["what"] and s["from"] <= m["to"] + SAME and to >= m["from"] - SAME), None)
            soon = s["from"] - now <= SOON
            if s["from"] <= now:  # it's going on already, so you know. (Look out of the window)
                if m is None:
                    self.told.append({"what": s["what"], "from": s["from"], "to": to, "soon": True})
                else:
                    m.update({"to": to, "soon": True})
            elif m is None and s["from"] - now <= AHEAD:
                self.told.append({"what": s["what"], "from": s["from"], "to": to, "soon": soon})
                return {**s, "soon": soon}
            elif m is not None:
                m.update({"from": s["from"], "to": to})
                if soon and not m["soon"]:
                    m["soon"] = True
                    return {**s, "soon": True}
        return None

    def room(self):
        """Is there nothing else you're looking at? It can wait."""
        p, now = self.page, time.monotonic()
        return (p.on and p.visible and p.mode in ("video", "live", "read", "weather") and not (p.guide or p.menu or p.offer or p.paused or p._wound or p._flip or p._anim)
                and p._soft == 1.0 and not any(p.until.get(k, 0) > now for k in BUSY))

    # ------------------------------------------------------------ on the screen
    def show(self, icon, words, big, small, what):
        self.note, self.since = (icon, words, big, small), time.monotonic()
        ui.announce(self.page.area, f"{big}. {small}")
        self._timer = self._timer or GLib.timeout_add(STEP, self._step)
        if how() == "chime":
            self.ring(what)
        self.page._redraw()

    def sample(self):
        """You want to see one. Rain and snow in turn."""
        self._other = what = "rain" if self._other == "snow" else "snow"
        self.show(f"weather-{'showers' if what == 'rain' else 'snow'}", what.capitalize(), f"{what.capitalize()} around {weather.clock(time.time() + 3 * 3600)}",
                  "Only a test: this is what it looks like", what)

    def _step(self):
        t = time.monotonic() - self.since
        if self.note is None or not self.page.on or t > SHOWN:
            self.note, self._timer = None, 0
            self.page._redraw()
            return False
        if t < SLIDE + 0.1 or t > SHOWN - SLIDE - 0.1:
            self.page._redraw()
        return True

    def draw(self, cr, w):
        if self.note is None or self.page.menu:  # (that's in the same spot)
            return
        t = time.monotonic() - self.since
        k = 1 if ui.calm() else min(looks.ease(t / SLIDE), looks.ease((SHOWN - t) / SLIDE))
        if k > 0:
            looks.note(cr, w, *self.note, k)

    # ------------------------------------------------------------ the chime
    def ring(self, what):
        """In an mpv of its own, next to the one that plays the show, and through the same door (see SOUND in tvset.py)."""
        page = self.page
        loud = 0 if page.mute else page._loud() * (SOFTER if tvweather.late() else SOFT)
        if not loud or self._ringing and self._ringing[0].is_alive():
            return
        over = threading.Event()

        def go():
            try:
                p = mpvlib.Player(16, 16, lambda: None, lambda said, _n: said in ("over", "bad") and over.set(), volume=round(loud, 1), **page.sound())
            except OSError as e:
                return print("chime:", e)
            p.play(CHIMES[what])
            over.wait(6)
            p.close()
        self._ringing = threading.Thread(target=go, daemon=True), over
        self._ringing[0].start()

    def hush(self):
        """The app is closing: mpv has to be gone before Python is."""
        if self._ringing:
            self._ringing[1].set()
            self._ringing[0].join(2)
