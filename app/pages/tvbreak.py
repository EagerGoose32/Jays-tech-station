"""We interrupt this program: a warning for where you are, or a story that every newsroom has. What counts is in breaking.py. The dangerous ones stop your show,
count down and go to the live news, and the rest is a note on the screen. Afterwards you're back in your show, at the second it stopped."""
import time

import breaking
import privacy
import sysutil as su
import tubenews
import tv
import ui
import weather
from pages import tvweather

HOW = {"off": "Off", "note": "Just a note", "cut": "Cut to the news"}
SHORT = {**HOW, "cut": "Cut in"}  # for the TV's own menu, where there's less room
KINDS = {"weather": ("tv_break_weather", "tv_break_weather_how", "cut", 120), "news": ("tv_break_news", "tv_break_news_how", "note", 600)}  # kind: (on?, how, what that is by itself, seconds between two looks)
COUNT = 10             # seconds before it goes there
NOTE = 25              # seconds a note stays
FIRST = 6              # seconds after the TV goes on, before the first look
REWIND = 2             # seconds of your show you see again when you're back
RETURN = 600           # seconds on the news without a button, and your show goes on by itself
WARN = 20              # and so many before that, it says so
LABEL = 12             # seconds you see how to get back, and again after every button
NO_TOWN = "It needs to know your town. Pick one above, under Weather channel."
ABROAD = "The National Weather Service only has warnings for the United States."


def how(kind):
    on, which, usual, _every = KINDS[kind]
    if not su.conf_get(on, False):
        return "off"
    is_ = su.conf_get(which, usual)
    return is_ if is_ in ("note", "cut") else usual


def want(kind, which):
    on, key, _usual, _every = KINDS[kind]
    su.conf_set(on, which != "off")
    if which != "off":
        su.conf_set(key, which)


class Break:
    def __init__(self, page):
        self.page = page
        self.next, self.busy = dict.fromkeys(KINDS, 0.0), set()  # when to look again, and what we're asking about now
        self.checked = {}                    # {kind: (did it work, when, for where or why not)}, for TV setup
        self.told = None                     # breaking.told(), once we need it
        self.waits = []                      # what to say once there's room
        self.card = None                     # what's on the screen: breaking's, with "until" (when it goes), "cut" and "try"
        self.back = None                     # where you were: {"n", "now", "at": seconds, "since", "extreme", "near": is it about your town}
        self.seen = 0.0                      # you see how to get back until then
        self._count = None

    @property
    def on(self):
        return self.card is not None

    @property
    def away(self):
        """Are you on the news because of us?"""
        return self.back is not None and self.page.on and self.page.n == self.page.live.n

    @property
    def near(self):
        """Are you there for something in your town? Then you need a station from around here, also if you usually watch another one."""
        return self.away and self.back["near"]

    def wide(self):
        """You picked a station yourself, so it's that one."""
        if self.back:
            self.back["near"] = False

    # ------------------------------------------------------------ what's going on
    def second(self):
        """Once a second, while the TV is on."""
        page, now = self.page, time.monotonic()
        if self.back and not self.away:      # you went somewhere else
            self.back = None
        for kind, (_on, _how, _usual, every) in KINDS.items():
            if kind not in self.busy and now >= self.next[kind] and page.live.there() and how(kind) != "off":
                self.busy.add(kind)
                self.next[kind] = now + every
                look = {"weather": breaking.warnings, "news": breaking.stories}[kind]
                su.background(look, lambda r, kind=kind: self._got(kind, r))
        if self.card:
            left = self.card["until"] - now
            if left <= 0:
                self.go() if self.card["cut"] else self.stay()
            elif self.card["cut"] and int(left) != self._count:
                self._count = int(left)
                page._redraw()
        elif self.waits and self._room():
            x = self.waits.pop(0)
            if self._still(x):
                self.show(x)
        elif self.away:
            self._long(now)

    def _long(self, now):
        """You're still on the news. Not touched anything? Then your show goes on by itself."""
        page, since = self.page, self.back["since"]
        if self.back["extreme"] or page.paused or page.pressed > since:
            return
        if now - since >= RETURN:
            self.home()
        elif now - since >= RETURN - WARN and "message" not in page.until:
            page.say("YOUR SHOW IN A MOMENT. PRESS TO STAY")
            page.until["message"] = since + RETURN + 1

    def _got(self, kind, r):
        self.busy.discard(kind)
        if isinstance(r, Exception):
            if not isinstance(r, (weather.NoPlace, breaking.Abroad, privacy.Blocked)):
                print("tv break:", kind, repr(r))
            why = NO_TOWN if isinstance(r, weather.NoPlace) else ABROAD if isinstance(r, breaking.Abroad) else f"{r}." if isinstance(r, privacy.Blocked) else "Couldn't check just now."
            self.checked[kind] = False, time.time(), why
            return
        some, where = r if kind == "weather" else (r, "")
        self.checked[kind] = True, time.time(), where
        if self.told is None:
            self.told = breaking.told()
        if kind == "news":
            self.told = breaking.still(self.told, some)
        self.waits = [x for x in self.waits if x["kind"] != kind]  # (as it is now)
        if self.page.on and how(kind) != "off":
            self.waits += [x for x in some if breaking.fresh(x, self.told)]
            self.waits.sort(key=lambda x: (not x["extreme"], x["kind"] != "weather"))

    def _still(self, x):
        """Haven't you heard it meanwhile?"""
        return how(x["kind"]) != "off" and breaking.fresh(x, self.told)

    def _room(self):
        p = self.page
        return not p.rain.on and p.rain.room()

    def cuts(self, x):
        """Does this one stop your show? Only what can't wait, and at night only the worst: you may be asleep."""
        return x["cut"] and how(x["kind"]) == "cut" and not (self.page.live.here or tvweather.late() and not x["extreme"])

    # ------------------------------------------------------------ on the screen
    def show(self, x, cut=None):
        """cut: you want to see one like that, so it doesn't count as told."""
        page, trial = self.page, cut is not None
        if not trial:
            self.told = breaking.tell(self.told or [], x)
        cut = self.cuts(x) if cut is None else cut
        self.card = {**x, "cut": cut, "try": trial, "until": time.monotonic() + (COUNT if cut else NOTE)}
        for what in ("message", "banner", "volume", "controls"):
            page.until.pop(what, None)
        if cut:
            page.player.put("pause", "yes")
        if not tvweather.late() or x["extreme"] or trial:
            page.rain.ring("break")
        yes, no = page._labels()[:2]
        ui.announce(page.area, f"{'We interrupt this program. ' * cut}{x['big']}. {x['small']}. " + (f"{no}: stay with your show" if cut else "" if page.live.here else f"{yes}: go to the news"))
        page._redraw(True)

    def sample(self):
        """You want to see it. It really goes to the news, and back."""
        self.show({"kind": "weather", "key": "try", "id": "", "big": "This is only a test", "small": "Nothing is going on", "extreme": False,
                   "about": "A real one says what it is, for which town, and until when. Let it count down to see the news come on, and your show come back."}, cut=not self.page.live.here)

    def stay(self):
        """Your show goes on."""
        page, card = self.page, self.card
        self.card = None
        if card and card["cut"] and page.player and not page.paused:
            page.player.put("pause", "no")
        page._redraw(True)

    def go(self):
        """To the news. Your show waits."""
        page, card = self.page, self.card
        self.card = None
        if page.live.here:
            return page._redraw(True)
        at = max(0.0, page._where() - REWIND) if page.now else 0.0
        self.back = {"n": page.n, "now": page.now, "at": at, "since": time.monotonic(), "extreme": card["extreme"], "near": card["kind"] == "weather"}
        page.before = page.n
        self.seen = time.monotonic() + LABEL + 5   # (it takes a moment to come on)
        page.tune(page.live.n)

    def home(self):
        """Back to your show, where it stopped."""
        page, was = self.page, self.back
        self.back = None
        page.before = page.live.n
        if was["now"] is None or was["n"] != tv.VIDEO and was["n"] not in page.channels():
            return page.tune(was["n"])  # (the weather, or a channel that's gone: then it's where that is now)
        page.tune(was["n"])
        page._hop_off()
        page.shifted, page._hello = True, True
        page._start(*was["now"], secs=was["at"])
        page.say("BACK TO YOUR SHOW")

    def forget(self):
        """The TV goes off."""
        self.card, self.waits, self.back = None, [], None
        self.next = dict.fromkeys(KINDS, time.monotonic() + FIRST)

    def press(self, key, held=False):
        """A button. True: it was for us."""
        if self.card:
            cut = self.card["cut"]
            if key == "open" or key == "pause" and cut:
                self.stay() if self.page.live.here else self.go()
            elif key == "back":
                self.stay()
            elif cut and key not in ("left", "right"):
                self.stay()              # (you're doing something else with it)
                return False
            else:
                return False
            return True
        if self.away:
            if key in ("back", "last") or key == "north" and held:
                self.home()
                return True
            self.seen = time.monotonic() + LABEL
        return False

    # ------------------------------------------------------------ drawing
    def draw(self, cr, w):
        """What it adds to the screen. Returns what the mouse can press."""
        page, now = self.page, time.monotonic()
        yes, no = page._labels()[:2]
        if self.card:
            x = self.card
            if x["cut"]:
                return tubenews.card(cr, w, x, max(1, int(x["until"] - now) + 1), [(yes, "Go now"), (no, "Stay")])
            return tubenews.note(cr, w, x, [(no, "OK")] if page.live.here else [(yes, "Go to the news"), (no, "Stay")])
        if self.away and now < self.seen and page.mode in ("live", "read") and not (page.guide or page.menu):
            return tubenews.way_back(cr, w, no, "Back to your show")
        return []

    @property
    def labelled(self):
        """Is there something of ours the mouse can press?"""
        return self.on or self.away and time.monotonic() < self.seen and self.page.mode in ("live", "read") and not (self.page.guide or self.page.menu)
