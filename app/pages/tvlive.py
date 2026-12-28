"""The live news channel of the TV tab. Live video: starting a station, going to the next one if it's off the air, and noticing when it stops. Or headlines with
news radio: because you want those, or because no station answers (they often refuse a VPN). Which ones there are is in livenews.py, how headlines look in
tubenews.py. mpv goes online by itself for this, so it only gets an address after privacy.py said yes, and we keep asking for as long as it's on."""
import time

from gi.repository import GLib

import livenews
import privacy
import sysutil as su
import tube
import tubenews
import tubeweather as looks
import tv
import ui
import weather
from pages import tvweather

SERVICE = livenews.SERVICE
START = 20             # seconds a station gets to come on
STUCK = 20             # seconds without a new picture (or sound), and it's gone
STEADY = 60            # it was on for this long: then try the same one again first
WAIT, MOST = 60, 600   # seconds until we look again if a station answers. Twice as long every time, and no more than this
SOON = 10              # seconds until it asks again if it isn't allowed online
ASK = 5                # seconds between two looks if it may still go online
BEHIND = 30            # seconds on pause. After longer than that you're back at live, or you'd be watching old news
SPEED = 3500000        # bits a second at most: that's 720 lines. More is a lot of work for your PC, and nobody sees it on this set
PAGE = 14              # seconds a headline stays
NEWER = 600            # seconds between two looks at the feeds,
RETRY = 60             # and if that didn't work, or no radio did
ABOUT = "Live local news, all day. L1 and R1 are the other stations. Hold one for the headlines with news radio."
READS = "Headlines from around here and the rest of the world, with live news radio. Hold L1 or R1 for live video."
VPN = "YOUR VPN IS ON, AND STATIONS OFTEN REFUSE THOSE", "Pause it for the picture. It comes back by itself then."
AWAY = "NO STATION ANSWERS RIGHT NOW", "It keeps looking, and the picture comes back by itself."
MINE = "YOUR OWN STATION DOESN'T PLAY", "Its address is in TV setup, under Live news."


class Live:
    def __init__(self, page):
        self.page, self.n = page, tv.NEWS
        self.some, self.at = [], 0          # livenews.line(), and which one of those it is
        self.file = 0                       # what mpv calls the one we started
        self.since = 0.0                    # when it came on, or was asked for
        self.seen = (0.0, 0.0)              # (how far it was, when we last saw it move)
        self.stopped = self.looked = 0.0    # when you pressed pause, and when we asked if it may go online
        self.set_up = None                  # the mpv that has our options, so not for shows
        self.round = 0                      # which time we're asking who answers
        self.yes, self.no = set(), set()    # who does, and who doesn't
        # and without a picture:
        self.why = None                     # (big, small): there should be one, but nobody answers. None: you want it like this
        self.wait = self.again = 0          # seconds until the next look, and when that is
        self.vpn = False                    # was the VPN on when nobody answered
        self.stories, self.trouble = [], False
        self.newer = 0.0                    # when to ask the feeds again
        self.item, self.turned, self.was = 0, 0.0, None  # which headline, since when, and the one before it while that fades
        self.waves, self.wave, self.sound = [], 0, False  # livenews.radio(), which of those, and do you hear it
        self.tries, self.radio_at = 0, 0.0  # how many in a row didn't play, and when to try them again
        self.minute, self._timer, self._kept = "", 0, {}

    @staticmethod
    def there():
        """Is it one of your channels? Only if you switched it on: it has to go online for it."""
        return livenews.on()

    @property
    def here(self):
        """Are you on it?"""
        return self.page.on and self.page.n == self.n and self.there()

    @property
    def reading(self):
        return self.page.mode == "read"

    @property
    def waiting(self):
        """A station was asked for, and it isn't there yet."""
        return bool(self.file) and self.page._playing == self.file and self.page.mode not in ("live", "read")

    @property
    def name(self):
        """What the station is called."""
        if self.reading or livenews.show() == "read" and self.page.mode != "live":
            return "Headlines"
        return self.some[self.at][1] if self.some else dict(livenews.choices())[livenews.station()]

    @property
    def radio(self):
        return (self.waves or livenews.radio())[self.wave][1]

    def number(self, taken):
        """The number it's on: 3, unless one of yours is there already (with few shows, those are all on 3)."""
        self.n = tv.NEWS if tv.NEWS not in taken else tv.NEWS_THEN
        return self.n

    # ------------------------------------------------------------ coming on
    def start(self):
        """You flipped to it, or it's time to try again."""
        def look():  # (is the VPN on: that takes a moment)
            privacy.check(SERVICE)
            return livenews.line()

        def found(r):
            if isinstance(r, Exception):
                if not isinstance(r, privacy.Blocked):
                    print("tv, live:", repr(r))
                self.page._nothing(f"{r}." if isinstance(r, privacy.Blocked) else "Something went wrong. It tries again by itself.")
                self.page._again = time.monotonic() + SOON
                return
            self.some, self.at = r, 0
            if livenews.show() == "read":
                return self.read()
            self.ask()
            self.play()
        self.page._job(look, found)

    def ask(self):
        """Who answers? All of them at once, so a VPN that nobody wants doesn't cost you a minute of static."""
        self.round += 1
        self.yes, self.no, mine = set(), set(), self.round
        self.since = time.monotonic()
        for key, _name, _about, url in self.some:
            su.background(lambda url=url: livenews.answers(url), lambda r, key=key: self.heard_of(mine, key, r is True))

    def heard_of(self, mine, key, there):
        if mine != self.round or not self.here:
            return
        (self.yes if there else self.no).add(key)
        if self.reading:
            if there and self.why:
                self.picture()
        elif self.waiting and self.some[self.at][0] in self.no:
            self.heard("bad")

    def play(self):
        page, p = self.page, self.page.player
        if not p:
            return
        url = self.some[self.at][3]
        privacy.note(SERVICE, livenews.host(url))
        page.now, page.paused, page.shifted, page._hissing, page._over = None, False, False, False, None
        page.weather.leave(p)
        self.set_up = p
        p.put("vid", "auto")
        p.put("hls-bitrate", SPEED)
        p.put("network-timeout", START)
        p.put("sub-create-cc-track", "yes")  # (the captions of American TV are inside the picture)
        page.repaint()
        p.put("af", page._chain())
        page._late = time.monotonic() + START
        self.file = page._playing = p.play(url)

    def heard(self, what):
        """From mpv, or because it took too long: "playing", "over" or "bad"."""
        page, now = self.page, time.monotonic()
        if self.reading:
            return self._radio_said(what)
        if what == "playing":
            if page.mode == "live":
                return page._redraw()  # (it was catching up)
            page.mode, page.wrong, page._late, page._hello, self.why = "live", "", 0, False, None
            self.since, self.seen, self.looked, self.wait = now, (page.player.at, now), now, 0
            page._write("banner")
            self.tell()
            page._teaches()
            if page.changed:
                page.changed()
            return page._redraw()
        steady = page.mode == "live" and now - self.since > STEADY
        page._late, page.paused = 0, False
        page._stay()
        if steady:
            self.ask()  # (your internet can be gone, or your VPN came on)
        else:
            self.at += 1
        while self.at < len(self.some) and self.some[self.at][0] in self.no:
            self.at += 1
        if self.at < len(self.some):
            page._snow()
            if not steady:
                page.say(f"TRYING {self.some[self.at][1].upper()}")
            return self.play()
        self.give_up()

    def give_up(self):
        """No picture. Then it's the headlines, with the radio."""
        self.at = self.file = 0
        self.page._playing = 0
        own = livenews.station() == livenews.OWN
        self.wait = min(MOST, max(WAIT, self.wait * 2))
        self.again = time.monotonic() + (1e9 if self.yes else self.wait)  # (it answers, but it doesn't play. Looking again wouldn't change that)
        self.read(MINE if own else AWAY)
        self._vpn()

    def _vpn(self):
        def found(on):
            was, self.vpn = self.vpn, on is True
            if not self.reading or not self.why:
                return
            if was and not self.vpn:  # you paused it: that's what we were waiting for. (It takes a moment until the normal way out works again)
                self.why, self.again, self.wait = AWAY if self.why == VPN else self.why, time.monotonic() + 3, 0
                self._fresh()
            elif self.vpn and self.why == AWAY:
                self.why = VPN
                self._fresh()
                ui.announce(self.page.area, f"{VPN[0].capitalize()}. {VPN[1]}")
        su.background(livenews.vpn, found)

    def look(self):
        """Is there a station by now?"""
        self.wait = min(MOST, max(WAIT, self.wait * 2))
        self.again = time.monotonic() + self.wait
        self.ask()

    def picture(self):
        """Somebody answered. Back to live video."""
        self.why = None
        self.at = next((i for i, x in enumerate(self.some) if x[0] in self.yes), 0)
        self.page._snow()
        self.play()
        self.page.say("THE PICTURE IS BACK")

    def tell(self):
        """For a screen reader."""
        page, said = self.page, f"Channel {self.n}, News: " + (f"headlines, with {self.radio}" if self.reading else f"{self.name}, live")
        does = "N and P for the headlines, H for live video" if self.reading else "N and P for the other stations, H for the headlines with news radio"
        ui.describe(page.area, f"TV. {said}", f"Arrow up and down for channels, left and right for volume, {does}, Enter for the guide, O for the menu")
        ui.announce(page.area, said)

    # ------------------------------------------------------------ headlines and radio
    def read(self, why=None):
        """why: there should have been a picture."""
        page, now = self.page, time.monotonic()
        page.mode, page.now, page.wrong, page._late, page._fails, page.paused, page._hissing, page.shifted, page._over = "read", None, "", 0, 0, False, False, False, None
        self.why, self.item, self.turned, self.was, self.looked, self.trouble = why, 0, now, None, now, False
        self._kept.clear()
        self.waves, self.wave, self.tries = livenews.radio(), 0, 0
        self.feeds()
        self.listen()
        self.tell()
        page._teaches()
        if page.changed:
            page.changed()
        page._redraw()

    def feeds(self):
        self.newer = time.monotonic() + NEWER

        def found(r):
            if isinstance(r, Exception):
                if not isinstance(r, privacy.Blocked):
                    print("tv, headlines:", repr(r))
                self.newer, self.trouble = time.monotonic() + RETRY, not self.stories
            else:
                on = self.stories[self.item % len(self.stories)]["title"] if self.stories else ""
                self.stories, self.trouble = r, False
                self.item, self.was = next((i for i, s in enumerate(r) if s["title"] == on), 0), None
            self._fresh()
        su.background(livenews.headlines, found)

    def _fresh(self):
        self._kept.clear()
        if self.reading:
            self.page._redraw()

    def listen(self):
        page, p = self.page, self.page.player
        if not p:
            return
        _key, _name, url = self.waves[self.wave]
        privacy.note(SERVICE, livenews.host(url))
        page.weather.leave(p)
        self.set_up, self.sound = p, False
        p.put("vid", "no")
        p.put("network-timeout", START)
        p.put("af", page._chain())
        self.seen = 0.0, time.monotonic()
        self.file = page._playing = p.play(url)

    def _radio_said(self, what):
        page, now = self.page, time.monotonic()
        if what == "playing":
            self.sound, self.tries, self.seen = True, 0, (page.player.at, now)
            return page._redraw()
        self.sound, self.tries = False, self.tries + 1
        if self.tries < len(self.waves):
            self.wave = (self.wave + 1) % len(self.waves)
            self.listen()
        else:
            self.file = page._playing = 0
            self.tries, self.radio_at = 0, now + RETRY
        page._redraw()

    def want_radio(self, key):
        su.conf_set("tv_live_radio", key)
        self.waves, self.wave, self.tries = livenews.radio(), 0, 0
        if self.reading:
            self.listen()
            self.page.paused = False
            self.page._redraw()

    def swap(self):
        """From live video to the headlines with the radio, or back."""
        self.want_show("video" if self.reading else "read")

    def want_show(self, which):
        su.conf_set("tv_live_show", which)
        self.wait = 0
        if self.here:
            self.page.tune(self.n)
            self.page.say(livenews.SHOWS[which].upper())

    def flip(self, by=1):
        """The next headline, or the one before."""
        if not self.stories:
            return
        many = len(self.stories)
        self.was, self.item, self.turned = None if ui.calm() else self.item % many, (self.item + by) % many, time.monotonic()
        self._timer = self._timer or (0 if ui.calm() else GLib.timeout_add(tvweather.STEP, self._step))
        self.page._redraw()

    def _step(self):
        if self.was is not None and time.monotonic() - self.turned >= looks.TURN:
            self.was = None
        self.page._redraw()
        if self.was is None or not self.reading or not self.page.visible:
            self._timer = 0
            return False
        return True

    # ------------------------------------------------------------ while it's on
    def second(self):
        """Once a second."""
        page, now = self.page, time.monotonic()
        if not page.on:
            return
        if self.waiting and not self.yes and now - self.since > livenews.GIVE and len(self.no) < len(self.some):
            self.no = {x[0] for x in self.some}  # (still nothing from anyone)
            return self.heard("bad")
        if page.mode not in ("live", "read"):
            return
        if not self.there():  # you switched it off, on the Privacy page or in TV setup
            return page.rechannel()
        if now - self.looked > ASK:
            self.looked = now
            su.background(lambda: privacy.why_not(SERVICE), self._may)
            if self.why and self.vpn:
                self._vpn()
        if page.paused:
            self.seen = page.player.at, now
        elif self.file and page.player.at != self.seen[0]:
            self.seen = page.player.at, now
        elif self.file and now - self.seen[1] > STUCK:
            self.heard("bad")
        if not self.reading:
            return
        if not self.file and not page.paused and now > self.radio_at:
            self.listen()
        if now > self.newer:
            self.feeds()
        if self.why and now > self.again:
            self.look()
        if self.stories and not page.paused and now - self.turned >= PAGE:
            self.flip()
        minute = tube.clock(time.time(), weather.fahrenheit())
        if minute != self.minute:
            self.minute = minute
            page._redraw()

    def _may(self, why):
        """The answer to: may it still go online? Your VPN can have stopped."""
        page = self.page
        if why and isinstance(why, str) and page.on and page.mode in ("live", "read"):
            page._nothing(f"{why}.")
            page._again = time.monotonic() + SOON

    def pause(self):
        page, now = self.page, time.monotonic()
        if not page.paused:
            page.paused, self.stopped = True, now
            page.player.put("pause", "yes")
            for what in ("message", "banner"):
                page.until.pop(what, None)
            ui.announce(page.area, "Paused")
            if not self.reading:
                page._shakes()
            return page._redraw(True)
        page.paused, self.seen, self.turned = False, (page.player.at, now), now
        page._stay_awake(True)
        if now - self.stopped > BEHIND:
            if self.reading:
                self.listen()
            else:
                page._snow()
                self.play()
            return page.say("BACK TO LIVE")
        page.player.put("pause", "no")
        page.say("PLAY")

    def turn(self, by=1):
        """The next station, or the one before. That's the one you get from now on. Without a picture it's the next headline."""
        if self.reading:
            return self.flip(by)
        all_ = [k for k, _name in livenews.choices()]
        self.want(all_[(all_.index(livenews.station()) + by) % len(all_)])

    def want(self, key):
        """Another station, so you want to see it."""
        su.conf_set("tv_live_station", key)
        su.conf_set("tv_live_show", "video")
        self.some, self.at, self.wait = [], 0, 0
        if self.here:
            self.page.tune(self.n)
            self.page.say(self.name.upper())

    def leave(self, player):
        """A show comes on, or a song."""
        if self.set_up is player:
            player.put("sub-create-cc-track", "no")
            player.put("vid", "auto")
        self.set_up, self.file, self.why = None, 0, None
        self._kept.clear()

    # ------------------------------------------------------------ drawing
    _layer, _put = tvweather.Show._layer, staticmethod(tvweather.Show._put)

    def draw(self, cr, w, sharp):
        """The headlines. Each is drawn once and then stands still."""
        now, low, some = time.monotonic(), bool(self.why), self.stories
        self._put(cr, self._layer(("behind",), lambda c: tubenews.backdrop(c, w), w, sharp), sharp)
        if low:
            self._put(cr, self._layer(("why", self.why), lambda c: tubenews.warning(c, w, *self.why), w, sharp), sharp)
        if not some:
            big, small = ("No headlines", "None of the feeds answer. Are you online? It tries again by itself.") if self.trouble else ("One moment", "Getting the headlines")
            self._put(cr, self._layer(("words", big), lambda c: (looks.title(c, w, "News", ""), tubenews.words(c, w, big, small, low)), w, sharp), sharp)
        else:
            many, wall = len(some), time.time()

            def page(i):
                s = some[i]
                return (self._layer(("title", s["local"]), lambda c: looks.title(c, w, "Around here" if s["local"] else "Top stories", ""), w, sharp),
                        self._layer(("story", i, int(wall // 60)), lambda c: tubenews.story(c, w, s, wall, f"{i + 1} of {many}", low), w, sharp))
            t, i, old = now - self.turned, self.item % many, self.was if self.was is not None and self.was < many else None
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
        said = "Paused" if self.page.paused else f"{self.radio}, live radio" if self.sound else "The radio is coming on" if self.file else "No radio right now"
        looks.bar(cr, w, "", (("♪  " if self.sound and not self.page.paused else "") + said, 1), tube.clock(time.time(), weather.fahrenheit()))

    @staticmethod
    def light():
        """The color it gives the room."""
        return 0.36, 0.07, 0.08
