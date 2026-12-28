"""The live news channel of the TV tab: starting a station, going to the next one if it's off the air, and noticing when it stops. Which ones there are is in livenews.py.
mpv goes online by itself for this, so it only gets an address after privacy.py said yes, and we keep asking for as long as it's on."""
import time

import livenews
import privacy
import sysutil as su
import tv
import ui

SERVICE = "livenews"
START = 20             # seconds a station gets to come on
STUCK = 20             # seconds without a new picture, and it's gone
STEADY = 60            # it was on for this long: then try the same one again first
WAIT, MOST = 10, 120   # seconds until it tries again when nobody answers. Twice as long every time, and no more than this
ASK = 5                # seconds between two looks if it may still go online
BEHIND = 30            # seconds on pause. After longer than that you're back at live, or you'd be watching old news
SPEED = 3500000        # bits a second at most: that's 720 lines. More is a lot of work for your PC, and nobody sees it on this set
ABOUT = "Live local news, all day. L1 and R1 are the other stations."


class Live:
    def __init__(self, page):
        self.page, self.n = page, tv.NEWS
        self.some, self.at = [], 0          # livenews.line(), and which one of those it is
        self.file = 0                       # what mpv calls the one we started
        self.since = 0.0                    # when it came on
        self.seen = (0.0, 0.0)              # (how far it was, when we last saw it move)
        self.stopped = self.looked = 0.0    # when you pressed pause, and when we asked if it may go online
        self.wait = 0                       # seconds until the next try
        self.set_up = None                  # the mpv that has our options, so not for shows

    @staticmethod
    def there():
        """Is it one of your channels? Only if you switched it on: it has to go online for it."""
        return livenews.on()

    @property
    def here(self):
        """Are you on it?"""
        return self.page.on and self.page.n == self.n and self.there()

    @property
    def waiting(self):
        """A station was asked for, and it isn't there yet."""
        return bool(self.file) and self.page._playing == self.file and self.page.mode != "live"

    @property
    def name(self):
        """What the station is called."""
        return self.some[self.at][1] if self.some else dict(livenews.choices())[livenews.station()]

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
                self.page._again = time.monotonic() + WAIT
                return
            self.some, self.at = r, 0
            self.play()
        self.page._job(look, found)

    def play(self):
        page, p = self.page, self.page.player
        if not p:
            return
        _key, _name, _about, url = self.some[self.at]
        privacy.note(SERVICE, livenews.host(url))
        page.now, page.paused, page.shifted, page._hissing, page._over = None, False, False, False, None
        page.weather.leave(p)
        self.set_up = p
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
        if what == "playing":
            if page.mode == "live":
                return page._redraw()  # (it was catching up)
            page.mode, page.wrong, page._late, page._hello = "live", "", 0, False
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
        if not steady:
            self.at += 1
        if self.at < len(self.some):
            if page.mode != "blue":  # (that says why, until there's something to see)
                page._snow()
            return self.play()
        self.at = self.file = 0
        self.wait = min(MOST, max(WAIT, self.wait * 2))
        page._nothing("That address doesn't play. It's in TV setup, under Live news." if livenews.station() == livenews.OWN else "None of the news stations answer. Are you online?")
        page._again = now + self.wait

    def tell(self):
        """For a screen reader."""
        page, said = self.page, f"Channel {self.n}, News: {self.name}, live"
        ui.describe(page.area, f"TV. {said}", "Arrow up and down for channels, left and right for volume, N and P for the other stations, Enter for the guide, O for the menu")
        ui.announce(page.area, said)

    # ------------------------------------------------------------ while it's on
    def second(self):
        """Once a second."""
        page, now = self.page, time.monotonic()
        if not page.on or page.mode != "live":
            return
        if not self.there():  # you switched it off, on the Privacy page or in TV setup
            return page.rechannel()
        if now - self.looked > ASK:
            self.looked = now
            su.background(lambda: privacy.why_not(SERVICE), self._may)
        if page.paused:
            self.seen = page.player.at, now
        elif page.player.at != self.seen[0]:
            self.seen = page.player.at, now
        elif now - self.seen[1] > STUCK:
            self.heard("bad")

    def _may(self, why):
        """The answer to: may it still go online? Your VPN can have stopped."""
        page = self.page
        if why and isinstance(why, str) and page.on and page.mode == "live":
            page._nothing(f"{why}.")
            page._again = time.monotonic() + WAIT

    def pause(self):
        page, now = self.page, time.monotonic()
        if not page.paused:
            page.paused, self.stopped = True, now
            page.player.put("pause", "yes")
            for what in ("message", "banner"):
                page.until.pop(what, None)
            ui.announce(page.area, "Paused")
            page._shakes()
            return page._redraw(True)
        page.paused, self.seen = False, (page.player.at, now)
        page._stay_awake(True)
        if now - self.stopped > BEHIND:
            page._snow()
            self.play()
            return page.say("BACK TO LIVE")
        page.player.put("pause", "no")
        page.say("PLAY")

    def turn(self, by=1):
        """The next station, or the one before. That's the one you get from now on."""
        all_ = [k for k, _name in livenews.choices()]
        self.want(all_[(all_.index(livenews.station()) + by) % len(all_)])

    def want(self, key):
        su.conf_set("tv_live_station", key)
        self.some, self.at, self.wait = [], 0, 0
        if self.here:
            self.page.tune(self.n)
            self.page.say(self.name.upper())

    def leave(self, player):
        """A show comes on, or a song."""
        if self.set_up is player:
            player.put("sub-create-cc-track", "no")
        self.set_up, self.file = None, 0
