"""The weather channel of the TV tab: which page is on, for how long, how one goes over into the next, and the music with it. What it knows comes from forecast.py,
how it looks is in tubeweather.py, and the songs are from tunes.py. Pages are drawn once and then stand still, so between two of them it does next to nothing."""
import time

import cairo
from gi.repository import GLib

import forecast
import sysutil as su
import tube
import tubeweather as looks
import tunes
import tvlook
import ui
import weather

STEP = 33              # ms between two pictures, while something moves
SAID = 8               # seconds each of the lines in the bar stays
SEEN = 0.35            # seconds it takes to come up
RETRY, WAIT = 300, 20  # seconds until it asks again: after it couldn't be reached, and while something is missing (your town, a VPN)
LATE = (23, 5)         # between these hours it's darker and softer
DARKER, SOFTER = 0.26, -5  # how much, and in dB
WRONG = 5              # so many songs in a row that don't play, and it's quiet
ABOUT = "Right now, the next hours, the towns around you and the next 7 days. With music, all day."
NO_TOWN = "Which town?", "This PC doesn't recognise where it is. Pick your town in TV setup, under Weather channel."


def there():
    """Is it one of your channels? Only if you switched the weather on: it has to go online for it."""
    return weather.on() and bool(su.conf_get("tv_weather", True))


def late():
    h = time.localtime().tm_hour
    return h >= LATE[0] or h < LATE[1]


class Show:
    def __init__(self, page):
        self.page, self.data, self.trouble = page, None, None    # trouble: (what, why), if there's nothing to show
        self.at, self.since = 0, 0.0                             # which page, and since when
        self.was = None                                          # the page before it, while it fades: how it's drawn
        self.busy, self.next = False, 0                          # are we asking right now, and when to ask again (time.time())
        self.held = 0.0                                          # on pause: how long this page had been on
        self.deck, self.song, self.bad = tunes.Deck(), None, 0   # song: (title, by whom)
        self._looks = 0                                          # the newest look at which songs there are
        self.line, self.lined, self.turn_ = "", 0.0, 0           # what the bar says, since when, and which one that is
        self.minute = ""
        self._timer, self._kept = 0, {}
        self.set_up = None                                       # the mpv that's ready for songs, so not for shows

    @property
    def on(self):
        return self.page.on and self.page.mode == "weather"

    # ------------------------------------------------------------ coming and going
    def start(self):
        """You flipped to it."""
        page, now = self.page, time.monotonic()
        page.mode, page.now, page.wrong, page._late, page._fails, page.paused = "weather", None, "", 0, 0, False
        self.at, self.since, self.was, self.bad = 0, now, None, 0
        self.line, self.lined, self.turn_ = "", now, 0
        self._kept.clear()
        self.ask()
        self.music()
        self.tell()
        page._redraw()

    def tell(self):
        """For a screen reader."""
        d, page = self.data, self.page
        said = f"Channel {page.n}, Weather" + (f": {d['name']}, {weather.degrees(d['now']['temp'])}, {d['now']['words']}" if d else "")
        ui.describe(page.area, f"TV. {said}", "Arrow up and down for channels, left and right for volume, N and P for the pages, Enter for the guide, O for the menu")
        ui.announce(page.area, said)

    def ask(self):
        """For the weather, if what we have is too old."""
        if self.busy or time.time() < self.next:
            return
        self.busy = True
        su.background(forecast.get, self._got)

    def again(self):
        """You changed the town, or the weather's switch."""
        self.data, self.next = None, 0
        self._kept.clear()
        if self.on:
            self.at, self.since, self.was = 0, time.monotonic(), None
            self.ask()
            self.page._redraw()

    def _got(self, r):
        self.busy, now, had = False, time.time(), self.data
        if isinstance(r, weather.NoPlace):
            self.data, self.trouble, self.next = None, NO_TOWN, now + WAIT
        elif isinstance(r, weather.privacy.Blocked):
            self.data, self.trouble, self.next = None, ("No weather right now", f"{r}."), now + WAIT
        elif isinstance(r, Exception):
            print("weather channel:", repr(r))
            self.next, self.trouble = now + RETRY, ("Couldn't get the weather", "Are you online? It tries again by itself in a few minutes.")
            if had and now - had["made"] > forecast.OLD:
                self.data = None
        else:
            self.data, self.trouble, self.next = r, None, r["due"]
        if self.on and (self.data is None) != (had is None):  # from or to a page with only words
            self.was, self.at, self.since = None, 0, time.monotonic()
            self.tell()
        self._kept.clear()
        self.page._redraw()

    # ------------------------------------------------------------ the pages
    def _pages(self):
        return looks.pages(self.data) if self.data else []

    def turn(self, by=1):
        """The next page, or the one before."""
        some = self._pages()
        if not some or not self.on:
            return
        self.was, self.at, self.since, self.held = self.at % len(some), (self.at + by) % len(some), time.monotonic(), 0.0
        if ui.calm():
            self.was = None
            return self.page._redraw()
        self._move()

    def _move(self):
        self._timer = self._timer or GLib.timeout_add(STEP, self._step)
        self.page._redraw()

    def _step(self):
        now = time.monotonic()
        going = self.on and self.page.visible and (self.was is not None and now - self.since < looks.TURN or now - self.lined < SEEN)
        if self.was is not None and now - self.since >= looks.TURN:
            self.was = None
        self.page._redraw()
        if not going:
            self._timer = 0
        return bool(going)

    def second(self):
        """Once a second."""
        if not self.on:
            return
        self.ask()
        now, some = time.monotonic(), self._pages()
        if some and not self.page.paused and now - self.since >= some[self.at % len(some)][1]:
            self.turn()
        if now - self.lined >= SAID:
            self._say()
        minute = tube.clock(time.time(), weather.fahrenheit())
        if minute != self.minute:
            self.minute = minute
            self.page._redraw()

    def pause(self):
        """This page stays, and the music waits."""
        page, now = self.page, time.monotonic()
        page.paused = not page.paused
        if page.paused:
            self.held, self.was = now - self.since, None
        else:
            self.since, self.held = now - self.held, 0.0
            page._stay_awake(True)
        if page.player:
            page.player.put("pause", "yes" if page.paused else "no")
        page.say("PLAY") if not page.paused else ui.announce(page.area, "Paused")
        page._redraw(True)

    # ------------------------------------------------------------ what the bar says
    def _lines(self):
        d, f = self.data, weather.fahrenheit()
        out = [f"{d['now']['words']}  ·  Wind {forecast.wind(d['now']['wind'], d['now']['from'], f)}"] if d else []
        if self.song:
            out.append("♪  " + "  ·  ".join(x for x in self.song if x))
        if d:
            out.append(f"Updated {tube.clock(d['made'], f)}  ·  MET Norway")
        return out

    def _say(self, which=None):
        some = self._lines()
        self.turn_ = (self.turn_ + 1 if which is None else which) % max(1, len(some))
        line = some[self.turn_] if some else ""
        self.lined = time.monotonic()
        if line != self.line:
            self.line = line
            self.page._redraw() if ui.calm() else self._move()

    # ------------------------------------------------------------ the music
    def chain(self):
        """What a song goes through. No leveling, like a show gets: that would pull at the quiet parts."""
        tone = tvlook.sound_chain()[bool(tvlook.voices()):]  # (the voices are for shows)
        return ",".join(["aformat=channel_layouts=stereo", *[f"volume={SOFTER}dB"] * late(), *tone, *[self.page.speaker()] * bool(su.conf_get("tv_speaker", False))])

    def want_music(self, which):
        su.conf_set("tv_weather_music", which)
        if self.on:
            self.music()
            self._say(0)

    def music(self):
        """Look what there is to play, and start. Also when you changed what that is."""
        page = self.page
        page._hissing, page._playing, self.song, self._looks = False, 0, None, self._looks + 1
        if page.player:
            page.player.do("stop")

        def found(some, mine=self._looks):
            if self.on and mine == self._looks:
                self.deck.fill([] if isinstance(some, Exception) else some)
                self.play()
        su.background(tunes.songs, found)

    def play(self):
        """The next song."""
        page, path = self.page, self.deck.next()
        self.song = None
        if not page.player or path is None:
            page._playing = 0
            return
        p, ours = page.player, path.startswith(tunes.HERE)
        self.set_up = p
        p.put("vid", "no")  # (a cover isn't a video)
        p.put("replaygain", "no" if ours else "track")   # ours are as loud as each other already. Yours: what their tags say,
        p.put("replaygain-fallback", "0" if ours else "-8")  # and if they have none, about what new songs need
        p.put("af", f"lavfi=[{self.chain()}]")
        page._playing = p.play(path)
        if page.paused:
            p.put("pause", "yes")

        def found(r, mine=page._playing):
            if self.on and page._playing == mine and not isinstance(r, Exception):
                self.song = r
                self._say(1 if self.data else 0)
        su.background(lambda: tunes.called(path), found)

    def heard(self, what):
        """From mpv, about the song."""
        if what == "playing":
            self.bad = 0
            return
        self.bad += what == "bad"
        if self.bad < WRONG:
            self.play()
        else:
            self.page._playing, self.song = 0, None

    def leave(self, player):
        """Something with pictures comes on again."""
        if self.set_up is player:
            for k, v in (("vid", "auto"), ("replaygain", "no")):
                player.put(k, v)
        self.set_up = None
        self._kept.clear()

    # ------------------------------------------------------------ drawing
    def _layer(self, key, draw, w, sharp):
        """Something that stays the same for a while, drawn once."""
        key = (*key, w, sharp)
        s = self._kept.pop(key, None)
        if s is None:
            s = cairo.ImageSurface(cairo.FORMAT_ARGB32, round(w * sharp), round(tube.H * sharp))
            cr = cairo.Context(s)
            cr.scale(sharp, sharp)
            draw(cr)
        self._kept[key] = s  # (the last one used is the last to go)
        while len(self._kept) > 7:
            self._kept.pop(next(iter(self._kept)))
        return s

    @staticmethod
    def _put(cr, s, sharp, x=0.0, alpha=1.0):
        if alpha <= 0:
            return
        cr.save()
        cr.translate(x, 0)
        cr.scale(1 / sharp, 1 / sharp)
        cr.set_source_surface(s, 0, 0)
        cr.paint_with_alpha(alpha) if alpha < 1 else cr.paint()
        cr.restore()

    def draw(self, cr, w, sharp):
        d, f, some, now = self.data, weather.fahrenheit(), self._pages(), time.monotonic()
        sky = looks.sky_for(d)
        self._put(cr, self._layer(("sky", sky), lambda c: looks.backdrop(c, w, sky), w, sharp), sharp)
        where = (d["name"] or "Your weather") if d and "number" not in self.page.until else ""  # (the channel's number is there first)
        if not some:
            big, small = self.trouble or ("One moment", "Getting your weather")
            self._put(cr, self._layer(("words", big, small), lambda c: (looks.title(c, w, "Your weather", ""), looks.words(c, w, big, small)), w, sharp), sharp)
        else:
            def page(i):
                name, _secs, draw = some[i]
                return (self._layer(("title", name, where), lambda c: looks.title(c, w, name, where), w, sharp),
                        self._layer(("page", name, f), lambda c: draw(c, w, d, f), w, sharp))
            t = now - self.since
            i, old = self.at % len(some), self.was if self.was is not None and self.was < len(some) else None
            if old is None or t >= looks.TURN:
                for s in page(i):
                    self._put(cr, s, sharp)
            elif t < looks.OUT:
                for s in page(old):
                    self._put(cr, s, sharp, alpha=1 - t / looks.OUT)
            else:
                k = (t - looks.OUT) / looks.IN
                name, inside = page(i)
                self._put(cr, name, sharp, alpha=min(1, k * 1.6))
                self._put(cr, inside, sharp, x=looks.SLIDE * (1 - looks.ease(k)), alpha=min(1, k * 1.6))
        seen = 1 if ui.calm() else (now - self.lined) / SEEN
        temp = weather.degrees(d["now"]["temp"], f) if d else ""
        line = self.line or next(iter(self._lines()), "")
        if self.page.paused:
            line, seen = "Paused", 1
        looks.bar(cr, w, temp, (line, seen), tube.clock(time.time(), f))
        if late():
            cr.set_source_rgba(0, 0, 0.02, DARKER)
            cr.paint()

    def light(self):
        """The color it gives the room. (Working it out from the picture would cost more than the picture does)"""
        c = {"day": (0.10, 0.34, 0.62), "grey": (0.24, 0.32, 0.42), "night": (0.06, 0.09, 0.26)}[looks.sky_for(self.data)]
        return tuple(v * (0.7 if late() else 1) for v in c)
