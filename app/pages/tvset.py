"""TV: a set from around 2003 with your own channels on it (tv.py), and it plays what you pick from the posters on Home and Media (tv.Tape, "VIDEO"). In its own
tube (mpvlib.py). What a channel plays never changes how far you are in a show. What you picked yourself does (watched.py)."""
import collections
import queue
import threading
import time

import cairo
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

import kodi
import mpvlib
import rhythm
import subhunt
import subsync
import sysutil as su
import tube
import tv
import ui
import weather
import tvlook
import volume
import watched
from pages import tvbreak, tvlight, tvlive, tvmenu, tvrain, tvsetup, tvweather
from pages.watchbox import quiet_music

HISS = "anoisesrc=color=white:amplitude=0.065:r=48000,highpass=f=120,aemphasis=type=75fm:mode=reproduction,lowpass=f=12000"
NOISE = "av://lavfi:" + HISS  # what an empty channel sounds like: about 20 dB under a show, and softer in the highs, like a small speaker
# Going on: a relay, the hum of the tube, and then the hiss. Going off: the relay, and the glass crackles. Each is one sound, so Bluetooth can't pull it apart
RELAY = "exp(-260*(t-0.03))*(0.10*sin(2*PI*190*(t-0.03))+0.07*sin(2*PI*2300*(t-0.03)))*gte(t,0.03)"
HUM = ("0.16*gte(t,0.05)*(1-exp(-120*(t-0.05)))*exp(-5.5*(t-0.05))*(0.35*sin(2*PI*60*t)+0.6*sin(2*PI*120*t)+0.4*sin(2*PI*240*t+0.6)+0.25*sin(2*PI*360*t+1.1)"
       "+0.12*sin(2*PI*480*t))")
CLICK_ON = f"av://lavfi:aevalsrc=exprs='{RELAY}+{HUM}':s=48000[a];{HISS},afade=t=in:st=0.2:d=0.3[h];[a][h]amix=inputs=2:normalize=0"
CLICK_OFF = (f"av://lavfi:aevalsrc=exprs='{RELAY}':s=48000:d=0.7[a];anoisesrc=color=white:amplitude=0.5:r=48000:d=0.7,highpass=f=1800,lowpass=f=9000,"
             "aeval=exprs='val(0)*0.35*gte(t,0.05)*exp(-9*(t-0.05))*(0.15+1.6*gt(random(0),0.985))'[c];[a][c]amix=inputs=2:normalize=0")
CRACKLE = 0.9                  # seconds that takes, before mpv may go
LEVEL = "aformat=channel_layouts=stereo,dynaudnorm=f=300:g=9:p=0.7:m=6"  # one show isn't twice as loud as the next. (Stereo first, or it could clip)
SPEAKER = ("highpass=f=110:p=2,equalizer=f=190:t=o:w=1:g=3,equalizer=f=2600:t=o:w=1.4:g=2.5,lowpass=f=12500:p=2,stereotools=slev=0.6,"
           "volume=-0.3dB")    # the way those sets sounded: no real bass, no real treble, and hardly any stereo. Just as loud
# Everything leaves as the same plain stereo, through PulseAudio's door (PipeWire has one too). Straight into PipeWire, stereo was silent on a PC with
# JamesDSP and Bluetooth headphones, and only mono came through. The comma: or else whatever mpv finds
SOUND = {"ao": "pulse,", "audio_channels": "stereo", "audio_format": "float", "audio_samplerate": 48000}
# How the subtitles look. Large ones are for the couch
CC = {"sub_font": "DejaVu Sans Mono", "sub_ass_override": "force", "sub_margin_y": 40}
SUB_SIZES = {"normal": ("Normal", 40), "large": ("Large", 54), "huge": ("Huge", 70)}
BOX = {"sub_border_size": 0, "sub_shadow_offset": 3, "sub_back_color": "#FF000000"}
SUB_LOOKS = {"box": ("White on black", {"sub_color": "#FFFFFF", **BOX}), "yellow": ("Yellow on black", {"sub_color": "#FFE14D", **BOX}),
             "edge": ("White with a black edge", {"sub_color": "#FFFFFF", "sub_border_size": 3.5, "sub_shadow_offset": 0, "sub_back_color": "#00000000"})}
# On a full screen: a show that isn't the shape of your screen
FITS = {"": ("The way it was made", "THE WAY IT WAS MADE"), "zoom": ("Zoomed in, no bars", "ZOOMED IN"), "stretch": ("Stretched, no bars", "STRETCHED")}
SHARP = 1.5                  # so much sharper on a full screen: 720 lines
SNOW, STEP = 55, 25          # ms between two pictures of snow, and of the picture opening
OPEN, SHUT = 0.45, 1.9       # seconds. (Off: the picture is gone after tube.OUT of it, and the rest is the glass that glows)
SHOWN = {"number": 3, "volume": 2, "banner": 6, "message": 3, "position": 3, "controls": 6}
TEACH = 3                    # the first times you switch it on, it says what the buttons do
FADE = 0.5                   # seconds, and then it's gone
LIFT = 82                    # where the subtitles go meanwhile: how far down, in percent
WAIT = 45                    # seconds a file gets to start: the drive may be asleep
AGAIN = 6                    # seconds between two tries when there's no signal
SLEEP = (0, 30, 60, 90)      # minutes
SOFTER = 3 * 60                # the last seconds of those: the sound goes down bit by bit
LAMP = 125                     # ms between two looks at how much light the picture gives
SMOOTH = 1.0                   # seconds the room lags behind: a scene that flashes doesn't make the wall flash
GLOW = (0.15, 0.15, 0.17)      # and for who doesn't want things to move: always this
REST_BEAT = 0.5                # seconds without a new picture, and we stop looking for one
LAST_MINUTE = 60
KEPT = 300                   # so many files can have a sound track you picked yourself
SCAN = 400     # milliseconds between two looks at how looking at your drive is going
WARN = "STILL WATCHING? PRESS ANY BUTTON"
NONE_ON = "All channels are off. Switch some on in Setup."
JUMP = 10                    # seconds, for a short press on rewind or fast forward
STICKS = {"right": "Right stick", "left": "Left stick", "": "Only L1 and R1"}  # what rewinds and fast forwards, on a controller
EARLY = 10                   # seconds into a show: before that, "back" is the show before it, and after that its beginning. Like a CD player
WIND = 200                   # ms between two pictures while you wind
GEARS = ((0, 20), (2, 60), (5, 180))  # held for so many seconds: so many times as fast
SHAKE = 120                  # ms between two pictures of a tape on pause
DIM = 5 * 60                 # seconds on pause without a button: the picture goes dark, and your screen may switch off
HUNT = 4                     # seconds on an episode without subtitles before we look for them online. (Flipping past isn't watching)
REST = 300                   # ms without another press before mpv hears about more bass: every time, the sound stops for a moment
WHERE = 5                    # seconds between two looks at where the sound goes, if that matters
BOUNCE = 0.5                 # seconds after the menu closed in which another ○ does nothing: that was one too many, and not "leave the full screen"
LISTEN = 8                   # seconds of an episode before we listen if its subtitles are on time. (The same reason)
LANDS = 3                    # seconds a jump gets, before we ask for the next one anyway
ALWAYS = ("weather", "live") # what these channels have in the guide: one long show, so there's no later on them
OURS = (*ALWAYS, "read")     # and the modes that are theirs
SURE = 3                     # seconds in which a second ○ switches it off
OFFER = 30                   # seconds you can press ✕ to go to what you wanted to be reminded of
LOOK = 10                    # seconds between two looks if there's something to remind you of
SOON = 20                    # and so many before it starts
NOTED = 20                   # seconds between two times we write down how far you are in your own movie
BACK = 3                     # and so many you see again when you go on with it
NAMED = 30                   # seconds between two looks at what the channel is called, while nothing else is on the screen
BIG = 560                    # pixels: with a picture on the set higher than this, it's as sharp as on a full screen


class TvPage(ui.Page):
    id = "tv"
    title = "TV"
    icon = "video-display"
    HOLD = 600                    # ms: this long on □ starts it over, on △ it's the last channel, and L1 and R1 wind (padnav.py)
    HELD = ("west", "north", "l1", "r1", "back", "rewind", "ahead")
    sticks = STICKS
    sub_sizes, sub_looks, fits = SUB_SIZES, SUB_LOOKS, FITS  # (for TV setup)
    changed = None                # TV setup is open: it wants to know when something else is on

    def __init__(self, app):
        super().__init__(app)
        self.area = Gtk.Button()  # (so the keyboard and the controller can find it. It draws itself)
        self.area.set_size_request(420, 300)
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.SCROLL_MASK)
        for sig, fn in (("draw", self._draw), ("button-press-event", self._click), ("button-release-event", self._unclick), ("scroll-event", self._wheel), ("size-allocate", self._sized),
                        ("clicked", lambda *_: self.switch_on())):
            self.area.connect(sig, fn)
        ui.describe(self.area, "TV", "Enter switches it on")
        self.widget = self.area
        self.lib, self.on, self.visible, self.player = None, False, False, None
        self.mode = "snow"                # what the tube shows: "snow", "video", "live" (video too, but nothing of yours), "read" (headlines), "blue" or "weather"
        self.wrong = ""                   # and why, if it's blue
        self.n, self.before, self.now = su.conf_get("tv_last", 0), None, None  # now: (its row, which one)
        self.chan = self.n                # the channel you were on last, for when it plays what you picked yourself (tv.VIDEO)
        self.tape = None                  # tv.Tape: that
        self._spot = (0.0, 0.0)           # how far in it was a second ago, and how long it is: mpv forgets at the end
        self._noted = 0                   # when we wrote that down
        self._filled = False              # we made it full screen for that, so we undo it too
        self._ask_guide = False           # you came for the guide
        self.level, self.mute, self.cc = su.conf_get("tv_volume", 60), False, bool(su.conf_get("tv_subtitles", True))
        self.sleep, self.sleep_at, self.pressed, self._again = 0, 0, 0, 0
        self.until, self.words = {}, ""   # {what's written on the screen: until when}
        self._scan = 0                    # the timer that follows how looking at your drive is going
        self.guide = None                 # {"at": row, "t": when in it, "start": time, "rows": [...]} while it's open
        self.menu = None                  # tvmenu.Menu while that's open
        self._spots = []                  # what the mouse can press on the screen: [((x, y, w, h), what)]
        self._presses = [False, False]    # the last two presses of the mouse: were they for something on the screen?
        self.new = set()                  # {(kind, id)} of what came on your drive in the last few days
        self._stories = None              # does your library say what things are about? (None: haven't looked)
        self._reading = self._waits = False  # are we looking at your library, and is the TV on and waiting for that
        self._named = (0, None, "")       # (when we looked, a channel, its name)
        self._baked = {}                  # {video: (which subtitles, how much later, their number inside it now)}, until it's started again
        self._over = None                 # a time: we want what the guide has then, from its beginning
        self.marks = [m for m in su.conf_get("tv_reminders", []) if m["to"] > time.time()]  # what to remind you of: {"n", "at", "to", "id", "title", "about"}
        self._marker = 0                  # the timer for those
        self.offer = None                 # the one that starts now
        self._ask, self._playing, self._late = 0, 0, 0  # the newest question to the worker, the file we want to hear about, and when to give up on it
        self._fails = self._flip = self._tick = self._awake = self._held = 0
        self._anim = None                 # (going on?, since when)
        self.beat = rhythm.Rhythm()       # when its pictures go on
        self._came, self._beats = collections.deque(), 0  # when the new ones came, and what looks at that with every change of the screen (0: nothing to look at)
        self._k = self._snows = 0
        self.shifted = False              # you skipped or wound, so it isn't what the guide says any more
        self._hop = self._hopping = 0     # shows to skip, and the timer that waits for another press
        self._wound = None                # (which way, since when) while you hold it, and
        self._winder = 0                  # its timer
        self._aim, self._landing = 0.0, 0 # where we jumped to, and when to stop waiting for the picture there (0: it's there)
        self._fresh_one = False           # another file starts, so "playing" isn't about a jump
        self._hello = False               # say what it is once it plays
        self._teach = self._lifted = False  # say what the buttons do once it plays, and are the subtitles higher up for that
        self._hunter = self._hunting = 0  # the timer, and are we looking right now
        self.putting = None               # subhunt.PutInside while it's at work
        self._listening = None            # subsync.Listen while it's at work
        self._lined, self._wait_line = set(), (None, 0)  # {(video, which subtitles)} we listened to since the TV is on, and the one that's next, since when
        self.paused = self._dark = False  # _dark: for so long that your screen may go off
        self._shake = 0                   # its timer
        self.logos = su.conf_get("tv_logos", True)
        self._logo = None                 # (which channel, its picture, or None: then we draw one)
        self._badge = None                # ((channel, its name, how sharp), the one we drew)
        self._pressed_at = None           # (timer, which way): the mouse is down on rewind or fast forward
        self._shape = self._set = self._glass = None
        self.night = False                # it went off on a full screen, and that stays black until you press something
        self._ending = None               # (the last picture, where the show is in it), while it goes off
        self._soft = 1.0                  # how much of the sound is left at the end of the sleep timer
        self._hissing = False             # is the hiss of an empty channel what mpv plays
        self._painted = ""                # what mpv does to the picture now
        self._resting = 0                 # the timer before the sound changes
        self.sink = self.sink_name = ""   # where the sound goes: what the PC calls it, and what we do
        self._looked = self._closed = 0   # when we looked at that, and when the menu closed with ○
        self.glow = tvlight.Light()       # the light behind the laptop's own screen
        self.glow.back()                  # (if the last time ended before we could)
        self._closing = None              # (its thread, what makes it hurry): mpv, while it still crackles
        self.light = su.conf_get("tv_light", True)
        self.lit = self._seen = ((0.0, 0.0, 0.0),) * 2  # the light of the left and right of the picture, and as it was last drawn
        self._lamp, self._shapes = 0, None
        self._shone = None                # (that light, the set in it)
        self._kind = (None, "")           # (a show in the guide, what kind of things its channel has then)
        self.pixels = bytearray(tube.W * tube.H * 4)
        self.w, self.sharp = tube.W, 1    # how wide the picture is (it's always tube.H high), and how many pixels one of those is
        self.video = self._fresh = cairo.ImageSurface.create_for_data(self.pixels, cairo.FORMAT_RGB24, tube.W, tube.H)
        self.screen = cairo.ImageSurface(cairo.FORMAT_RGB24, tube.W, tube.H)
        self.work = queue.Queue()
        self._worker = None
        self.weather, self.live, self.rain = tvweather.Show(self), tvlive.Live(self), tvrain.Rain(self)
        self.brk = tvbreak.Break(self)
        self._watch_marks()

    # ------------------------------------------------------------ coming and going
    def shown(self):
        self.visible = True
        if self._tick == 0:
            self._tick = GLib.timeout_add(1000, self._second)
        self.area.grab_focus()
        self._read()

    def hidden(self):
        self.visible = self.night = False
        self.switch_off(quick=True)
        self.glow.back()
        if self._tick:
            GLib.source_remove(self._tick)
            self._tick = 0

    def shutdown(self):
        """The app is closing. mpv has to be gone before Python is."""
        self._stay()
        if self.putting:
            self.putting.stop()  # (your video stays as it was)
            self.putting.over.wait(3)
        self._hush()
        self.rain.hush()
        self.glow.quit()
        p, self.player, self.on = self.player, None, False
        if self._closing:
            self._closing[1].set()
            self._closing[0].join(2.5)
        if p:
            t = threading.Thread(target=p.close, args=(1,), daemon=True)
            t.start()
            t.join(2.5)

    def _read(self):
        """Your library, as it is now."""
        def done(r):
            self._reading = False
            if isinstance(r, Exception):
                print("tv:", r)
            else:
                self.lib, self._stories, self.new = r, None, tv.new_ones()
                if self.guide:  # it changed while you were looking at it
                    n = self.guide["rows"][self.guide["at"]][0]
                    self._fill_guide()
                    self.guide["at"] = next((i for i, x in enumerate(self.guide["rows"]) if x[0] >= n), len(self.guide["rows"]) - 1)  # on the same channel
                    if not self.guide["rows"]:
                        self.guide = None
            if self.on and self._waits:
                self._begin()
            self._redraw()
        self._reading = True
        su.background(kodi.read, done)

    def library_changed(self, ids, placed=(), moves=None):
        """fresh.py brought it up to date. ids: {(kind, id): (kind, its new id)}. placed, moves: what's new on TV today, and what moved for it (tv.welcome)."""
        for m in self.marks:
            m["id"] = ids.get((m.get("kind"), m["id"]), (0, m["id"]))[1]
            at = (moves or {}).get((m["n"], m.get("kind"), m["id"], m["at"]))  # (those have the new ids)
            if at is not None:
                m["at"], m["to"] = at, m["to"] + at - m["at"]
        if (ids or moves) and self.marks:
            su.conf_set("tv_reminders", self.marks)
        if self.visible:  # (or it reads it when you come back)
            self._read()
            if self.on and placed and not self.offer:
                n, name, at = placed[0]
                said = f"NEW ON {n} AT {tube.clock(at, weather.fahrenheit())}: {name.split(' · ')[0].upper()}"
                self.say(said if len(said) < 39 else said[:37].rstrip() + "…")

    def today_changed(self, placed, moves):
        """Something got on because of what day it is, or what's in the news (tv.today)."""
        if placed:
            self.library_changed({}, (), moves)
            if self.on and self.visible and not self.offer:
                n, name, at = placed[0]
                said = f"TODAY ON {n} AT {tube.clock(at, weather.fahrenheit())}: {name.split(' · ')[0].upper()}"
                self.say(said if len(said) < 39 else said[:37].rstrip() + "…")

    def scanning(self):
        """(is it looking at your drive?, how that's going)"""
        k = getattr(self.app, "keeper", None)
        return (k.looking(), k.status()) if k else (False, "Tech Station just started. Give it a few seconds.")

    def scan(self, then=None, ask=True):
        """Look for changes on your drive now. then(is it still at it?): every time there may be something else to say about that. ask: or only follow the
        look it's at already."""
        k = getattr(self.app, "keeper", None)
        if k and ask:
            k.look()
        if self._scan:
            GLib.source_remove(self._scan)

        def again():
            at_it, said = self.scanning()
            if not at_it:
                self._scan = 0
                ui.announce(self.area, said)
            self._redraw()
            if then:
                then(at_it)
            return at_it
        self._scan = GLib.timeout_add(SCAN, again)

    def want_today(self, key, on):
        """key: "tv_holidays" or "tv_news"."""
        su.conf_set(key, on)
        if on:
            self.look_today()

    def look_today(self):
        """Does something go with today now? You changed what counts."""
        look = getattr(self.app, "look_at_today", None)
        if look:
            look(now=True)

    # ------------------------------------------------------------ on and off
    def switch_on(self):
        if self.on:
            return
        self._dark = self.night = False
        self._soft, self._ending = 1.0, None
        self._teach, self._lifted = su.conf_get("tv_taught", 0) < TEACH, False
        self.on, self._anim, self.mode, self.wrong = True, None if ui.calm() else (True, time.monotonic()), "snow", ""
        self.pressed, self.sleep, self.sleep_at, self._fails, self.guide, self.menu, self.now, self.mute = time.monotonic(), 0, 0, 0, None, None, None, False
        GLib.timeout_add(STEP, self._moving)
        self._bars()
        self._stay_awake(True)
        threading.Thread(target=quiet_music, daemon=True).start()
        try:
            self.player = mpvlib.Player(*self._pixels(), self._picture, self._told, volume=self.level, subs=self.cc, speak=su.conf_get("tv_audio", tv.SPEAK),
                                        mine=su.conf_get("tv_tracks", {}), read=tv.reading(), own=su.conf_get("tv_subs", {}), heard=subsync.known(), **SOUND, **CC, **self._sub_style())
        except OSError as e:
            print("tv:", e)
            return self._nothing("One thing is missing: libmpv. Get it in Settings → Tools, then restart Tech Station")
        self._fit()
        self._painted, self._looked = "", 0
        self.repaint()
        if self.glow.there(self.area):
            self.glow.on()
        self._hiss(CLICK_ON if su.conf_get("tv_clicks", True) else NOISE)
        self._light_up()
        self._waits = self._reading and not self.lib and self.n != tv.VIDEO
        if self._waits:  # you were faster than your library: static until it's there
            return self._snow()
        self._begin()

    def _begin(self):
        self._waits = False
        if self.n == tv.VIDEO or self._any():
            self.tune(self.n)
        if self._ask_guide:
            self._ask_guide = False
            self.open_guide()

    # ------------------------------------------------------------ what you picked yourself
    def put_on(self, x, show=None, over=False, came=""):
        """A movie or episode from its poster (watchbox.py), from where you were in it, or (over) from its beginning. came: the page to go back to."""
        self._note()
        self.tape = tv.Tape(x, show, 0.0 if over or not kodi.far(x) else max(0.0, x["at"] - BACK), came)
        if self.n != tv.VIDEO:
            self.chan = self.n
        self._fill()
        self._hello = True
        if self.on:
            if self.n != tv.VIDEO:
                self.before = self.n
            return self.tune(tv.VIDEO)
        self.n, self.before = tv.VIDEO, self.chan or None
        self.switch_on()

    def put_channel(self, n):
        """That channel, from its poster."""
        self._fill()
        if self.on:
            return self._to(n)
        self.n = n
        self.switch_on()

    def come_for_guide(self):
        """On, with the guide open."""
        self._ask_guide = not self.on
        if self.on:
            self.open_guide()
        else:
            self.switch_on()

    def _fill(self):
        win = self.app.win
        self._filled = bool(su.conf_get("watch_full", True)) and not self._full()
        if self._filled:
            win.toggle_full()

    def _put_in(self):
        """The tape goes in, at the place you were."""
        self.shifted = True  # (so it says how far you are, and not what time it is in the guide)
        if self.tape is None:
            return self.tune(self.chan)
        self._job(self.tape.now, self._found)

    def _note(self, secs=None):
        """Write down how far you are in it. secs: if you know better."""
        if self.n != tv.VIDEO or not self.tape or not self.now or self.mode != "video" or self._fresh_one or not self.player:
            return
        at, long = (self._where(), self.player.long) if secs is None else secs
        if long > 0 and (self._playing or secs is not None):
            self.tape.at, self._noted = at, time.monotonic()
            watched.keep(self.now[0][self.now[1]][2]["file"], at, long)

    def _ended(self, what):
        """What you picked is over, or it won't play."""
        at, long = self._spot
        done = at > 0 and (long - at < 5 or what == "over" and watched.over(at, long))  # (a file with a damaged end ends as "bad")
        if done:
            self._fails = 0
            self._note((long, long))
        elif at:
            self.tape.at = at  # (it stopped halfway: the drive is gone, say. Then it goes on from there)
        self._spot, tape, (row, i) = (0.0, 0.0), self.tape, self.now
        if done and self.sleeping():
            return self.switch_off()

        def look():
            if done:
                return tape.after(row, i)
            tape.now()  # (is it there? Or this says what's wrong)
            raise kodi.Trouble("This one doesn't want to play. Try it in Kodi: click right on its poster.")

        def found(r):
            if r is None:
                return self.eject()
            self._hello = True
            self._found(r)
            if self.mode == "blue":
                self._again = time.monotonic() + 10 * AGAIN
        self._job(look, found)

    def eject(self):
        """You've had enough of it, or it's over: back to where you picked it. The way Kodi did, and the same setting."""
        came, win = self.tape.came if self.tape else "", self.app.win
        if not came or not su.conf_get("watch_back", True) or not hasattr(win, "go"):
            return self.switch_off()
        self._note()
        if self._filled and self._full():
            win.toggle_full()
        self._filled = False
        win.go(came)  # (that switches it off: hidden())

    def _tag(self):
        """What it says where a channel has its number."""
        return "VIDEO" if self.n == tv.VIDEO else self.n

    def channels(self):
        """{number: what it's called} of all there is to flip through."""
        yours = {c["id"]: c["title"] for c in tv.guide(self.lib)}
        more = {**({tv.WEATHER: "Weather"} if tvweather.there() else {}), **({self.live.number(yours): "News"} if self.live.there() else {})}
        return dict(sorted({**more, **yours}.items())) if more else yours

    def _first(self, nums):
        """Where you land if your channel isn't there: on one of your own, if there is one."""
        return next((n for n in nums if n != tv.WEATHER and not (self.live.there() and n == self.live.n)), nums[0])

    @property
    def film(self):
        """Is there a moving picture on?"""
        return self.mode in ("video", "live")

    def _any(self):
        """Is there a channel at all? Also makes sure you're on one. If there's none, it says why."""
        nums = list(self.channels())
        if not nums:
            self._nothing(NONE_ON if self.lib and tv.picks()["off"] else "There are no channels yet. They're made of the shows and movies in your Kodi library.")
        elif self.n not in nums:
            self.n = self._first(nums)
        return bool(nums)

    def switch_off(self, quick=False):
        if not self.on:
            return
        self._note()
        if self.brk.away:  # (the next time you're on your own channel)
            self.n = self.brk.back["n"]
        if self.n == tv.VIDEO:  # (and what you picked yourself is something you pick again)
            self.n = self.chan
        self._ask_guide = False
        self.brk.forget()
        self.on, self.guide, self.menu, self.until, self._playing, self._ask, self._late = False, None, None, {}, 0, self._ask + 1, 0
        for src in (self._flip, self._held, self._resting):
            if src:
                GLib.source_remove(src)
        self._flip = self._held = self._resting = 0
        self.night = self._full() and self.visible and not quick
        where = self._room() if self.player and self.film and not (self.guide or self.menu) else None
        self._ending = self.screen, where
        self.screen = cairo.ImageSurface(cairo.FORMAT_RGB24, *self._pixels())
        self.paused = self._waits = False
        self._stay()
        p, self.player = self.player, None
        self._baked = {}  # (that's in your settings already)
        self._hush()
        self._lined.clear()
        if p:
            self._let_go_of(p, not quick and su.conf_get("tv_clicks", True))
        self._stay_awake(False)
        self._bars()
        ui.describe(self.area, "TV", "Enter switches it on")
        self._anim = None if quick or ui.calm() else (False, time.monotonic())
        if self._anim:
            GLib.timeout_add(STEP, self._moving)
        su.conf_set("tv_last", self.n)
        su.conf_set("tv_volume", self.level)
        if not self.night:  # (or it lights up your bedroom. Then it's when you come back: wake() or hidden())
            self.glow.back()
        self._redraw(True)
        nav = getattr(self.app, "nav", None)
        if nav and self.visible:
            nav.follow()  # the ring is back

    def _let_go_of(self, p, crackle):
        """mpv goes. crackle: with the sound of a set that goes off, as loud as it was."""
        p.told = p.picture = lambda *_a: None  # (the next one counts from 1 again)
        hurry, self._hissing = threading.Event(), False
        if crackle:
            p.put("af", "")
            p.play(CLICK_OFF)
        else:
            p.do("stop")
        t = threading.Thread(target=lambda: (crackle and hurry.wait(CRACKLE), p.close()), daemon=True)
        self._closing = t, hurry
        t.start()

    def wake(self):
        """The screen was black after it went off. You pressed something: there's the room again."""
        self.night, self._anim = False, None
        self.glow.back()
        self._bars()
        self._redraw(True)
        nav = getattr(self.app, "nav", None)
        if nav:
            nav.follow()

    def _stay_awake(self, on):
        if on and not self._awake and self.app.win:
            self._awake = self.app.inhibit(self.app.win, Gtk.ApplicationInhibitFlags.IDLE, "The TV is on")
        elif not on and self._awake:
            self.app.uninhibit(self._awake)
            self._awake = 0

    def _full(self):
        return bool(getattr(self.app.win, "full", False))

    def _bare(self):
        """Only the tube, over all of the screen."""
        return self._full() and (self.on or self.night)

    def _bars(self):
        """On a full screen there's only the tube while it's on."""
        win = self.app.win
        if win is not None:
            bare = self._bare() and self.visible
            win.full_bar.set_visible(self._full() and not bare)
            win.bottom.set_visible(not bare)
        self._shape = None
        self._canvas()
        self.area.queue_draw()

    def _pixels(self):
        return round(self.w * self.sharp), round(tube.H * self.sharp)

    def _canvas(self):
        """The picture is 640 by 480 on the set, and sharper than that if it's a big one. On a full screen it's as wide as that, and always sharp."""
        a, bare = self.area.get_allocation(), self._bare()
        big = bare or tube.Shape(a.width, a.height).tube[3] * self.area.get_scale_factor() > BIG
        w, sharp = tube.wide_for(a.width, a.height) if bare else tube.W, SHARP if big else 1
        if (w, sharp) == (self.w, self.sharp):
            return self._fit()
        self.w, self.sharp = w, sharp
        wide, high = self._pixels()
        self.pixels = bytearray(wide * high * 4)
        self._fresh = cairo.ImageSurface.create_for_data(self.pixels, cairo.FORMAT_RGB24, wide, high)  # (the old one stays until this one has a picture)
        self.screen = cairo.ImageSurface(cairo.FORMAT_RGB24, wide, high)
        if self.player:
            self.player.size(wide, high)
        self._fit()

    def _fit(self):
        """What happens to a show with another shape than your screen. On the set it's always all of it."""
        how = su.conf_get("tv_fit", "") if self._full() else ""
        if self.player:
            self.player.put("panscan", 1 if how == "zoom" else 0)
            self.player.put("keepaspect", "no" if how == "stretch" else "yes")

    def fit(self, how):
        su.conf_set("tv_fit", how)
        self._fit()

    def rearrange(self):  # (the window calls this when a full screen comes or goes)
        self.night = self.night and self._full()
        if self.visible:
            self._bars()

    # ------------------------------------------------------------ tuning
    def _job(self, fn, then):
        """fn off the GTK thread, one at a time: it looks at files, and the drive may be asleep. An answer that comes too late is dropped."""
        self._ask += 1
        mine = self._ask
        if self._worker is None:
            self._worker = threading.Thread(target=self._working, daemon=True)
            self._worker.start()
        self.work.put((mine, fn, then))

    def _working(self):
        while True:
            mine, fn, then = self.work.get()
            if mine != self._ask:
                continue
            try:
                r = fn()
            except Exception as e:  # noqa: BLE001 (it shows on the screen, and the TV stays on)
                r = e
            GLib.idle_add(lambda mine=mine, then=then, r=r: (self.on and mine == self._ask and then(r), False)[1])

    def _snow(self):
        """Static, until the next thing plays. Flip fast and it just goes on."""
        self.mode, self.now = "snow", None
        if self.player and not self._hissing:
            self._hiss(NOISE)
        if not ui.calm():
            self._snows = self._snows or GLib.timeout_add(SNOW, self._snowing)

    def _hiss(self, what):
        self._playing, self._hissing = 0, True
        self.player.put("af", "")
        self.player.play(what)

    def _chain(self):
        """What the sound of a show goes through."""
        return f"lavfi=[{','.join([LEVEL, *tvlook.sound_chain(), *[SPEAKER] * bool(su.conf_get('tv_speaker', False))])}]"

    @staticmethod
    def sound():
        return SOUND

    @staticmethod
    def speaker():
        return SPEAKER

    def want_speaker(self, on):
        """Like the speaker of a TV, or all there is."""
        self.want_sound("tv_speaker", on)

    def want_sound(self, key, value, soon=False):
        """A setting of how it sounds. soon: you may press again, and it's one change then."""
        su.conf_set(key, value)
        if self._resting:
            GLib.source_remove(self._resting)
            self._resting = 0
        if soon:
            self._resting = GLib.timeout_add(REST, self._resound)
        else:
            self._resound()

    def _resound(self):
        self._resting = 0
        if self.player and (self.now or self.mode in OURS) and not self._hissing:  # (or it's for the next show, which starts with it)
            self.player.put("af", f"lavfi=[{self.weather.chain()}]" if self.mode == "weather" else self._chain())
        return False

    # ------------------------------------------------------------ how it looks
    def repaint(self):
        """The look of this channel, if it isn't what mpv does already."""
        want = tvlook.picture_chain(self.n)
        if self.player and want != self._painted:
            self._painted = want
            self.player.put("vf", want)

    def glow_now(self):
        """The light behind the screen in percent, if the TV is on the laptop's own screen."""
        return (self.glow.want() or tvlight.now()) if self.glow.there(self.area) else None

    # ------------------------------------------------------------ sound and picture together
    def look_where(self):
        """Which speakers or headphones it comes out of. Bluetooth is later than a cable, so that's kept for each."""
        self._looked = time.monotonic()

        def found(r):
            if not isinstance(r, Exception) and r[0] != self.sink:
                self.sink, self.sink_name = r
                self._relate()
                if self.menu:
                    self.menu.fill()
                self._redraw()
        su.background(volume.goes_to, found)

    def _relate(self):
        if self.player:
            self.player.put("audio-delay", tvlook.late(self.sink) / 1000)

    def want_late(self, ms):
        tvlook.want_late(self.sink, ms)
        self._relate()

    def tune(self, n, over=None):
        """over: a time. Then it's what the guide has there, from its beginning."""
        self._note()
        if self.n != tv.VIDEO:
            self.chan = self.n
        self.n, self._over, self._spot = n, over, (0.0, 0.0)
        self.paused = False
        self._stay()
        self._ask += 1  # (whatever was looked up for the last channel)
        self._write("number")
        self._redraw(True)  # the box under it says it too
        self._snow()
        if self._flip:
            GLib.source_remove(self._flip)
        self._flip = GLib.timeout_add(int(tv.FLIP * 1000), self._find)
        self._late = time.monotonic() + WAIT

    def _hop_off(self):
        """You know what comes on, so nothing has to be looked up for this channel."""
        if self._flip:
            GLib.source_remove(self._flip)
            self._flip = 0
        self._ask += 1

    def _find(self):
        over = self._over
        self._flip, self.shifted = 0, over is not None and over > time.time() + SOON + 1  # (a few seconds early is live)
        if self.n == tv.VIDEO:
            self._put_in()
            return False
        if not self._any():
            return False
        if self.n == tv.WEATHER:
            self.weather.start()
            self._teaches()
            return False
        if self.live.here:
            self.live.start()
            return False
        tuner = tv.Tuner(self.lib, self.n)
        self._job(lambda: tuner.pick(self.n) if over is None else tuner.later(over), self._found)
        return False

    def _found(self, r):
        if isinstance(r, Exception):
            if not isinstance(r, kodi.Trouble):
                print("tv:", r)
            return self._nothing(str(r) if isinstance(r, kodi.Trouble) else "Something went wrong. Try another channel.")
        self._start(*r)

    def _start(self, row, i, at=0.0, secs=None):
        self._note()
        if self.n == tv.VIDEO:
            self.tape.i, self.tape.at, self._spot, self._noted = i, secs or 0.0, (0.0, 0.0), time.monotonic()
        self.paused = False
        self._stay()
        self._hush(row[i][2]["file"])
        self.now, self.wrong, self._fresh_one, self._over = (row, i), "", True, None
        self._late = time.monotonic() + WAIT
        if self._baked:
            self.player.own, self._baked = self._settled(self.player.own), {}
        self._hissing = False
        self.weather.leave(self.player)
        self.live.leave(self.player)
        self.repaint()
        self.player.put("af", self._chain())
        self._playing = self.player.play(row[i][2]["file"], min(at, 0.97), **({} if secs is None else {"secs": secs}))

    def _nothing(self, why):
        """NO SIGNAL. Looks again by itself, for when you plug the drive in."""
        self.paused = False
        self._stay()
        self.mode, self.wrong, self.now, self._playing, self._late, self._over = "blue", why, None, 0, 0, None  # (the next look is for what's on)
        ui.announce(self.area, f"No signal. {why}")
        self._hissing = False
        if self.player:
            self.player.do("stop")
            self._again = time.monotonic() + AGAIN
        self._redraw()

    def _told(self, what, n):
        """From mpv's own thread."""
        GLib.idle_add(lambda: (self._heard(what, n), False)[1])

    def _heard(self, what, n):
        if self.on and self.mode == "weather" and n == self._playing:
            return self.weather.heard(what)
        if self.on and n and n == self._playing == self.live.file:
            return self.live.heard(what)
        if not self.on or n != self._playing or self.now is None:
            return  # about the snow, or something we aren't waiting for any more
        if what == "playing" and not self._fresh_one:  # the picture of where you jumped to
            self._landing = 0
            return self._redraw()
        if what == "playing":
            self._fresh_one = False
            if self._hello:
                self._hello = False
                self._write("banner")
            self.mode, self._late, self._fails = "video", 0, 0
            self._tell()
            self._teaches()
            self._find_logo()
            self._hunt_soon()
            if self.changed:
                self.changed()
            return self._redraw()
        self._playing = 0
        self.paused = False
        self._stay()
        if self.n == tv.VIDEO:
            return self._ended(what)
        if what == "bad":
            self._fails += 1
        self._next()

    def _teaches(self):
        """The first times: what the buttons do."""
        if self._teach and not (self.guide or self.menu):
            self._teach = False
            su.conf_set("tv_taught", su.conf_get("tv_taught", 0) + 1)
            self.show_controls()

    def _next(self):
        if self._fails >= tv.TRIES:
            self._fails = 0
            return self._nothing("The last few things on this channel didn't want to play.")
        if self.sleeping():
            return self.switch_off()
        row, i = self.now
        drive, tuner = kodi.outside(row[i][2]["file"]), tv.Tuner(self.lib, self.n)

        def look():
            if drive and not tv.os.path.isdir(drive):  # it stopped because you pulled it out
                raise kodi.Trouble(f"{tv.os.path.basename(drive)} isn't plugged in, so there's nothing on.")
            to = tuner.after(row, i)
            if to is None:
                raise kodi.Trouble("That was the last thing on this channel.")
            return to
        self._job(look, self._found)

    def sleeping(self):
        return time.monotonic() - self.pressed > tv.AWAKE

    # ------------------------------------------------------------ time goes by
    def _second(self):
        now = time.monotonic()
        if not self.on:
            self.area.queue_draw()  # the clock on the box
            return True
        if self._late and now > self._late:
            self._late = 0
            if self.live.waiting:
                self.live.heard("bad")
                return True
            if self.n == tv.VIDEO:
                self._ended("bad") if self.now else self._find()
                return True
            self._fails += 1
            self._next() if self.now else self._find()
        elif self.mode == "blue" and self.player and now > self._again and not self.live.waiting:
            self._again = now + AGAIN
            self._find()
        if self.n == tv.VIDEO and self.mode == "video" and self._playing and not self._fresh_one and self.player.long and self.player.at:
            self._spot = self._where(), self.player.long
            if now - self._noted > NOTED and not self.paused:
                self._note()
        self.weather.second()
        self.live.second()
        self.rain.second()
        self.brk.second()
        if not self.on:
            return True
        self._line_soon(now)
        if now - self._looked > WHERE and su.conf_get("tv_lips", {}):
            self.look_where()
        if self._dim() != self._dark:
            self._dark = not self._dark
            self._stay_awake(not self._dark)
        self._lift()
        off = min(self.sleep_at or now + 1e9, self.pressed + tv.AWAKE)
        self._softer(now)
        if now >= off:
            self.switch_off()
        elif now >= off - LAST_MINUTE and off != self.sleep_at:  # (with the sleep timer you said when, so it doesn't ask)
            self.words = WARN
            self.until["message"] = now + 2
            self._redraw()
        elif self.menu and now - self.pressed > tvmenu.IDLE:
            self._no_menu()
            self._redraw()
        elif self.guide or self.menu or self.until or self.paused or now >= off - LAST_MINUTE:
            if self.menu:
                self.menu.fill()  # (the next show can have started)
            self._redraw()
        return True

    # ------------------------------------------------------------ the remote
    def remote(self, key, held=False):
        """A button of the controller or a key. False: not for us."""
        if not self.on:
            if key == "open":
                self.switch_on()
            elif self.night:
                self.wake()
            else:
                return False
            return True
        now = time.monotonic()
        if key == "off" or key == "back" and held:  # whatever is open
            self.eject() if self.n == tv.VIDEO else self.switch_off()
            return True
        if self._still_here():
            return True
        if self.menu:
            menu = self.menu
            if key in ("north", "guide"):
                self.open_guide()
            elif not menu.press(key) and self.menu is menu:
                self._closed = now if key == "back" else 0
                self._no_menu()
            self._lift()
            self._redraw()
            return True
        if self.guide:
            return self._in_guide(key, held)
        if self.brk.press(key, held):
            self._redraw()
            return True
        if self.offer and self.until.get("offer", 0) > now and key in ("open", "back"):
            m, self.offer = self.offer, None
            self.until.pop("offer")
            if key == "open" and m["at"] > time.time():  # (we say it a bit early, and then the end of something else is still on)
                self.play_later(m["n"], m["at"])
            elif key == "open":
                self._to(m["n"], live=True)
            self._redraw()
            return True
        if key in ("up", "down"):
            self._by(1 if key == "up" else -1)
        elif key in ("l1", "r1"):
            way = 1 if key == "r1" else -1
            self.wind(way) if held else self.skip(1) if way > 0 else self.back()
        elif key in ("rewind", "ahead"):  # a stick (padnav.py)
            way = 1 if key == "ahead" else -1
            self.wind(way) if held and self.mode == "video" else self.jump(way * JUMP)
        elif key in ("left", "right"):
            self.louder(4 if key == "right" else -4)
        elif key == "guide" or key == "north" and not held or key == "open" and self.mode == "blue":
            self.open_guide()
        elif key in ("open", "pause"):
            self.pause()
        elif key == "back":
            if now - self._closed < BOUNCE:
                pass
            elif self.n == tv.VIDEO:
                if self.words.startswith("PRESS") and self.until.get("message", 0) > now:
                    self.eject()
                else:
                    self.say(f"PRESS {self._labels()[1]} AGAIN TO STOP".upper())
            elif self._full():
                self.app.win.toggle_full()
            elif self.words.startswith("PRESS") and self.until.get("message", 0) > now:
                self.switch_off()
            else:
                self.say(f"PRESS {self._labels()[1]} AGAIN TO TURN OFF".upper())
        elif key in ("north", "last"):
            if self.before is not None:
                self._to(self.before)
        elif key == "over" or key == "west" and held:
            self.start_over()
        elif key in ("west", "menu"):
            self.open_menu()
        elif key == "info":
            if self.until.get("banner", 0) > now:
                self.until.pop("banner")
                self._redraw()
            else:
                self._write("banner")
        else:
            return False
        return True

    def _still_here(self):
        """You pressed something. True: that was the answer to "still watching?", so it does nothing else."""
        self.pressed = time.monotonic()
        if self.until.pop("controls", None):  # (you know them)
            self._lift()
            self._redraw()
        if self.words != WARN or self.until.get("message", 0) <= self.pressed:
            return False
        self.words, self.sleep, self.sleep_at = "", 0, 0
        self.until.pop("message")
        self._redraw()
        return True

    def _in_guide(self, key, held=False):
        g = self.guide
        many, cell, now = len(g["rows"]), self._cell(), time.time()
        if key in ("up", "down"):
            g["at"] = (g["at"] + (1 if key == "down" else -1)) % many
        elif key in ("l1", "r1"):
            page = tube.ROWS - (self._story(None) is not None)
            g["at"] = max(0, min(many - 1, g["at"] + (page if key == "r1" else -page)))
        elif key == "right":
            to = cell[1] + 1 if cell and cell[2]["kind"] not in ALWAYS else max(g["t"], now) + tube.HALF
            if to < g["first"] + 27 * tube.HALF:
                g["t"] = to
                self._see()
        elif key == "left":
            if not cell or cell[0] > now:  # (what's on now is the first one)
                g["t"] = max(now, cell[0] - 1 if cell else g["t"] - tube.HALF)
                self._see()
            elif cell[2]["kind"] in ALWAYS:
                g["t"] = max(now, g["t"] - tube.HALF)
                self._see()
        elif key == "open":
            n = g["rows"][g["at"]][0]
            self.guide = None
            if cell and cell[0] > now:
                self.play_later(n, cell[0])
            elif n != self.n or self.mode == "blue":
                self._to(n)
            elif cell and self.now and self.now[0][self.now[1]][2]["file"] != cell[2]["file"] and self.shifted:  # you'd skipped to something else
                self.tune(n)
        elif key in ("back", "north", "guide"):
            self.guide = None
        elif key in ("west", "remind"):
            if cell and cell[0] > now:
                self.remind(g["rows"][g["at"]][0], cell)
            else:
                return True
        elif key == "menu":
            self.open_menu()
        elif key == "last":
            pass
        else:
            return False
        if self.guide:
            self._tell_cell()
        self._redraw()
        return True

    def play_later(self, n, t):
        """What that channel has then, now. After it, what comes after it."""
        if n != self.n:
            self.before = self.n
        self._hello = True
        self.tune(n, over=t + 1)

    def _no_menu(self):
        menu, self.menu = self.menu, None
        if menu:
            menu.gone()

    def open_menu(self, where=""):
        """where: with that list open."""
        self.pressed, self.guide, self.menu = time.monotonic(), None, tvmenu.Menu(self)
        if where:
            self.menu.into(where)
        for what in ("message", "banner", "volume"):
            self.until.pop(what, None)
        self.menu.say()
        self._redraw()

    def sleepy(self, way=1):
        """The sleep timer: the next choice, or the one before."""
        self.sleep = SLEEP[(SLEEP.index(self.sleep) + way) % len(SLEEP)]
        self.sleep_at = time.monotonic() + self.sleep * 60 if self.sleep else 0
        self._softer(time.monotonic())

    def _softer(self, now):
        """The sleep timer is almost over: the sound goes down, so it doesn't stop all at once."""
        left = max(0.0, min(1.0, (self.sleep_at - now) / SOFTER)) if self.sleep_at else 1.0
        if left != self._soft:
            self._soft = left
            if self.player:
                self.player.put("volume", self._loud())

    def _loud(self):
        return round(self.level * self._soft, 1) if self._soft < 1 else self.level

    # ------------------------------------------------------------ what the buttons do
    def _controls(self):
        """[(button, what it does)], for what you have in your hands."""
        nav = getattr(self.app, "nav", None)
        if nav and nav.on and getattr(nav, "pad", None):
            yes, no, west, north = nav.pad.labels()
            stick = [(STICKS[self.winds()], "◀◀ ▶▶")] * bool(self.winds() and self.mode == "video")
        else:
            stick = []
            yes, no, west, north = "Space", "Q", "O", "G"
        return [(yes, "Play" if self.paused else "Pause"), (north, "Guide"), (west, "Menu"), ("▲ ▼", "Channel"), ("D-pad ◀ ▶" if stick and self.stick() == "left" else "◀ ▶", "Volume"), *stick, (no, "Stop" if self.n == tv.VIDEO else "Off" if no == "Q" or not self._full() else "Hold: off")]

    def show_controls(self, secs=0):
        """On the screen, for a few seconds or until you press something. secs: you asked for them."""
        self._write("controls")
        if secs:
            self.until["controls"] = time.monotonic() + secs
            ui.announce(self.area, ", ".join(f"{b}: {does}" for b, does in self._controls()))
        self._lift()

    def _lift(self):
        """The subtitles go up for the controls or a slider, and down again."""
        up = self.until.get("controls", 0) > time.monotonic() or bool(self.menu and self.menu.bar)
        if up != self._lifted and self.player:
            self._lifted = up
            self.player.put("sub-pos", LIFT if up else 100)

    def _by(self, step):
        nums = list(self.channels())
        if nums:
            self._to(nums[(nums.index(self.n) + step) % len(nums)] if self.n in nums else self.chan if self.chan in nums else nums[0])

    def _to(self, n, live=False):
        """live: also if you're on it already, but not in step with the guide."""
        if n != self.n:
            mine = self.n == tv.VIDEO and self.mode == "video"
            if not self._flip:  # (flipping past them, those in between don't count)
                self.before = self.n
            self.tune(n)
            if mine:
                self.say(f"{self._back_key()}: BACK TO YOUR {'SHOW' if self.tape.row[self.tape.i][3] else 'MOVIE'}")
        elif self.mode == "blue" or live and self.shifted:
            self.tune(n)

    def _back_key(self):
        """How you get to the last channel."""
        nav = getattr(self.app, "nav", None)
        return f"HOLD {nav.pad.labels()[3]}" if nav and nav.on and getattr(nav, "pad", None) else "TAB"

    # ------------------------------------------------------------ reminders
    def _marked(self, n, start):
        return next((m for m in self.marks if m["n"] == n and abs(m["at"] - start) < 1), None)

    def remind(self, n, cell):
        """Say when that starts. Or don't, if you'd asked already."""
        a, b, x, show = cell
        m = self._marked(n, a)
        if m:
            self.marks.remove(m)
        else:
            self.marks.append({"n": n, "at": a, "to": b, "id": x["id"], "kind": x["kind"], "title": (show or x)["title"], "about": f"{kodi.number(x)} · {x['title']}" if show else str(x.get("year") or "")})
        ui.announce(self.area, "No reminder" if m else "Reminder set")
        self._keep_marks()

    def _keep_marks(self):
        su.conf_set("tv_reminders", self.marks)
        self._watch_marks()

    def _watch_marks(self):
        if self.marks and not self._marker:
            self._marker = GLib.timeout_add_seconds(LOOK, self._look_at_marks)

    def _look_at_marks(self):
        """Does something start that you wanted to be reminded of? Also with the TV off, or the window closed."""
        now = time.time()
        due = [m for m in self.marks if m["at"] - SOON <= now]
        if due and not (self.on and (self.guide or self.menu or self.offer or self.brk.on)):  # (those are over it. It comes after)
            m = due[0]
            self.marks.remove(m)
            su.conf_set("tv_reminders", self.marks)
            if m["to"] - 60 > now and self._still(m):  # (not if your PC slept through it)
                self._offer(m)
        self._marker = self._marker if self.marks else 0
        return bool(self.marks)

    def _still(self, m):
        """Is that still what's on then? You can have changed the channels, or deleted it."""
        if not self.lib:
            return True
        ch = next((c for c in tv.guide(self.lib, m["at"] + 1) if c["id"] == m["n"]), None)
        return ch is not None and ch["on"]["id"] == m["id"]

    def _offer(self, m):
        if self.on and self.visible:
            if m["n"] == self.n and not self.shifted:
                return  # you're there
            self.offer = m
            self.until["offer"] = time.monotonic() + OFFER
            ui.announce(self.area, f"{m['title']} starts on channel {m['n']}")
            return self._redraw()
        if not self.on:  # so that's where it goes on
            self.n = m["n"]
            su.conf_set("tv_last", self.n)
        tell = getattr(self.app, "notify", None)
        if tell:
            tell("jays-tech-station-tv", f"{m['title']} is starting", f"On channel {m['n']} of your TV, {tube.span(m['at'], m['to'], weather.fahrenheit())}.", page="tv")

    def start_over(self):
        if self.mode in ("live", "read"):
            return self.say("THIS IS LIVE")
        if self.now and self.mode == "video":
            self.say("FROM THE START")
            self.shifted = True
            self._start(*self.now)

    # ------------------------------------------------------------ subtitles from the internet
    @property
    def getting(self):  # (the Privacy page has a switch for it too)
        return bool(su.conf_get("tv_sub_get", False))

    def _hunt_soon(self):
        if self._hunter:
            GLib.source_remove(self._hunter)
            self._hunter = 0
        if self.getting and self.mode == "video" and self.player and self.now and self._subs() and self.player.sub is None and self.now[0][self.now[1]][3]:
            self._hunter = GLib.timeout_add(HUNT * 1000, self._hunt_now)

    def _hunt_now(self):
        self._hunter = 0
        if self.on and self.mode == "video" and self.now and self.player and self.player.sub is None and self._subs():
            self.hunt()
        return False

    def hunt(self, another=False, then=None):
        """Subtitles for this episode from the internet, next to the video. another: those it has aren't right. then(what went wrong, or ""): it was you
        who asked, so you hear it either way."""
        p = self.player
        if not p or self.mode != "video" or self._fresh_one or self._hunting:
            return then and then("Still looking…" if self._hunting else "There's nothing on right now.")
        row, i = self.now
        x, show = row[i][2:4]
        read, long = tv.reading(), p.long
        self._hunting = True

        def look():
            f = subhunt.find(x, show, long, read["want"], read["sounds"], another)
            if not f:
                return None
            if p is not self.player or p.path != x["file"]:
                return f, False
            if another:
                subsync.keep(x["file"], None)  # (that was about the last ones)
                p.line_up(x["file"], None, over=True)
                self._lined.discard((x["file"], f))
            return f, p.look_again(f) and (not another or p.show(f))  # (your choice: then it stays with this episode)

        def found(r):
            self._hunting = False
            still = p is self.player and p.path == x["file"] and self.now is not None and self.now[0][self.now[1]][2] is x
            if isinstance(r, Exception) and not isinstance(r, subhunt.Trouble):
                print("tv, subtitles:", repr(r))
                r = subhunt.Trouble("Something went wrong while looking for subtitles.")
            if isinstance(r, tuple) and still:
                if another:
                    self._keep_subs(p)
                if r[1]:
                    self.say("FOUND SUBTITLES")
                self._redraw(True)
            if then:
                then(str(r) if isinstance(r, Exception) else "" if r else "Nobody seems to have subtitles for this one.")
            elif isinstance(r, Exception):
                print("tv, subtitles:", r)
            if self.on and not still and self.mode == "video" and not self._fresh_one:
                self._hunt_soon()
        su.background(look, found)

    def want_getting(self, on):
        su.conf_set("tv_sub_get", on)
        if self.on and self.mode == "video" and self.player and not self._fresh_one:
            self._hunt_soon()

    def put_inside(self, then):
        """What's shown now goes inside the video itself. then(what to tell you), once it's done."""
        p = self.player
        path, which, mine = p.path, p.reads()[0], p.own.get(p.path, {})
        job = self.putting = subhunt.PutInside(path, which, tv.reading()["want"], p.delay())
        self.put_then = then  # (TV setup can be closed and opened again meanwhile)

        def done(r):
            self.putting = None
            if isinstance(r, Exception) and not isinstance(r, subhunt.Trouble):
                print("tv, subtitles inside:", repr(r))
                r = "That didn't work, so your video is as it was."
            if not r and job.shift:  # those inside have the right time already
                self._baked[path] = mine.get("pick"), job.shift, job.number
                su.conf_set("tv_subs", self._settled(self.player.own if self.player else su.conf_get("tv_subs", {})))
                if not self.player:
                    self._baked = {}
            self.put_then(str(r) if r else "Done: they're inside the video now.")
        su.background(job.run, done)

    def _settled(self, own):
        """What you picked for each video, now that some have their subtitles inside: those, and without the timing that's in them already. What's
        on now still plays the old file, so there it only counts from the next time."""
        own = dict(own)
        for path, (pick, secs, number) in self._baked.items():
            mine = own.get(path, {})
            if mine.get("pick") == pick:  # (or you picked others meanwhile)
                own.pop(path, None)
                own[path] = {k: v for k, v in {"pick": number, "shift": round(mine.get("shift", secs) - secs, 1)}.items() if v}  # (not moved by hand: we did)
        return own

    # ------------------------------------------------------------ subtitles that are on time
    @property
    def lining(self):
        return bool(su.conf_get("tv_sub_line", True))

    def want_lining(self, on):
        """Applies to what comes next. What's moved already stays, unless you move it back."""
        su.conf_set("tv_sub_line", on)
        if not on:
            self._hush()

    def _hush(self, but=""):
        """Never mind listening, unless it's to this one."""
        if self._listening and self._listening.video != but:
            self._listening.stop()

    def _line_soon(self, now):
        """Every second: is there something new to listen to? Not if you moved them yourself: then you know better."""
        p = self.player
        if not (self.lining and self.mode == "video" and p and not self._fresh_one and not self.paused and self._subs()) or self._listening or self.putting or self._hunting or p.by_hand():
            return
        to = p.to_hear()
        if not to or to[:2] in self._lined:
            return
        if to[:2] != self._wait_line[0]:
            self._wait_line = to[:2], now
        elif now - self._wait_line[1] >= LISTEN:
            self.line_up()

    def line_up(self, then=None):
        """Listens when people talk, and moves the subtitles of what's on so they fit. then(what to tell you, the same for on
        the TV's screen): it was you who asked."""
        p = self.player
        to = p.to_hear() if p and self.mode == "video" and not self._fresh_one else None
        if not to or self._listening:
            return then and then(*(("Still listening…", "STILL LISTENING") if self._listening else ("There are no subtitles on right now.", "NO SUBTITLES")))
        path, subs, sound, words = to
        self._lined.add((path, subs))
        job = self._listening = subsync.Listen(path, sound, words, p.long)

        def look():
            stamp, was = subsync.stamp(path, subs), subsync.known().get(path, {})
            if not then and (was.get("subs"), was.get("stamp")) == (subs, stamp):
                return was  # (heard it before)
            r = {"subs": subs, "shift": job.run(), "stamp": stamp}
            if job.stopped:
                return None
            subsync.keep(path, r)
            return r

        def done(r):
            self._listening = None
            if isinstance(r, Exception):
                print("tv, timing:", repr(r))
                return then and then("That didn't work: the video can't be read.", "THAT DIDN'T WORK")
            if not r:
                return then and then("Stopped listening.", "STOPPED LISTENING")
            sure = r["shift"] is not None
            moved = p is self.player and p.line_up(path, r if sure else None, over=bool(then) and sure)
            if then and sure and p is self.player:
                self._keep_subs(p)
            if moved and p.path == path and self.mode == "video" and not then:
                self.say(f"SUBTITLES {self.timing().upper()}")
            if then and not sure:
                then("It can't tell, so they're where they were. Maybe they were made for another copy of it. You can also move them yourself.", "CAN'T TELL. MOVE THEM YOURSELF")
            elif then:
                then(*((f"Done: they come {self.timing()} now.", f"SUBTITLES {self.timing().upper()}") if r["shift"] else ("They fit as they are.", "THEY FIT AS THEY ARE")))
            self._redraw(True)
        su.background(look, done)

    def timing(self):
        """Where the subtitles of what's on now are, in words."""
        secs = self.player.delay() if self.player else 0
        return f"{abs(secs):g} s {'later' if secs > 0 else 'sooner'}" if secs else "As they are"

    # ------------------------------------------------------------ pause
    def pause(self):
        """Or on again."""
        if self.mode in OURS:
            return (self.weather if self.mode == "weather" else self.live).pause()
        if self.mode != "video" or self._fresh_one or not self.player or self._wound:
            return
        self.paused = not self.paused
        self.player.put("pause", "yes" if self.paused else "no")
        if not self.paused:
            self._stay_awake(True)
            return self.say("PLAY")
        self.shifted = True
        for what in ("message", "banner"):
            self.until.pop(what, None)
        self._write("position")
        ui.announce(self.area, "Paused")
        self._shakes()
        self._redraw(True)  # (the box says so too)

    def _shakes(self):
        if not ui.calm():
            self._shake = self._shake or GLib.timeout_add(SHAKE, self._shaking)

    def _shaking(self):
        if not self.paused or not self.visible or ui.calm():
            self._shake = 0
            return False
        if not self._wound and not self._dim():
            self._k += 1
            self._redraw()
        return True

    def _dim(self):
        return self.paused and time.monotonic() - self.pressed > DIM

    # ------------------------------------------------------------ the logo in the corner
    def _find_logo(self):
        n, lib = self.n, self.lib
        if n == tv.VIDEO:
            self._logo = None
        if not self.logos or n == tv.VIDEO or self._logo and self._logo[0] == n:
            return
        self._logo = None

        def look():
            path = tv.logo(lib, n)
            if not path:
                return None
            p = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, *(round(v * SHARP) for v in tube.BUG), True)
            p.saturate_and_pixelate(p, 0, False)  # only greys, like they were
            return p

        def found(p):
            if isinstance(p, Exception):  # not a picture after all
                print("tv, logo:", p)
                p = None
            if self.on and n == self.n:
                self._logo = n, p and Gdk.cairo_surface_create_from_pixbuf(p, 1, None)
                self._redraw()
        su.background(look, found)

    def want_logos(self, on):
        self.logos = on
        su.conf_set("tv_logos", on)
        if self.on and self.mode == "video":
            self._find_logo()
        self._redraw()

    def _room(self):
        """Where the show itself is on the screen: (x, y, w, h), without the black next to it."""
        shape, w = self.player.aspect, self.w
        if not shape or self._full() and su.conf_get("tv_fit", ""):
            return 0, 0, w, tube.H
        wide, high = min(w, tube.H * shape), min(tube.H, w / shape)
        return (w - wide) / 2, (tube.H - high) / 2, wide, high

    def _draw_logo(self, cr, name):
        n, s = self._logo
        if s is None:
            if not self._badge or self._badge[0] != (n, name, self.sharp):
                self._badge = (n, name, self.sharp), tube.badge(n, name, self.sharp)
            s = self._badge[1]
        # (not where the subtitles are)
        tube.bug(cr, s, self._room(), top=self._subs() and self.player.sub is not None, drift=int(time.monotonic() / 60))

    # ------------------------------------------------------------ skipping and winding
    def skip(self, by):
        """The next show on this channel, or the one before. Press it a few times and only the last one is looked up. On the weather channel it's a page, and on
        the news another station."""
        if self.mode == "weather":
            return self.weather.turn(by)
        if self.live.here:
            return self.live.turn(1 if by > 0 else -1)
        if not self.now:
            return
        self._stay(hop=False)
        self._hop += by
        if self._hopping:
            GLib.source_remove(self._hopping)
        self._hopping = GLib.timeout_add(int(tv.FLIP * 1000), self._hopped)
        many = f" ×{abs(self._hop)}" if abs(self._hop) > 1 else ""
        self.say(f"{'NEXT' if self._hop > 0 else 'PREVIOUS'} SHOW{many}" if self._hop else "NEVER MIND")

    def back(self):
        """Like on a CD player: to the beginning, and from there to the one before."""
        if self.mode == "video" and not self._hop and self.player.at > EARLY:
            self.start_over()
        else:
            self.skip(-1)

    def _hopped(self):
        by, self._hop, self._hopping = self._hop, 0, 0
        if not by or not self.now:
            return False
        to, tuner = self.now, self.tape if self.n == tv.VIDEO else tv.Tuner(self.lib, self.n)

        def look():
            at = to
            for _ in range(abs(by)):
                at = tuner.after(*at) if by > 0 else tuner.earlier(*at)
                if at is None:
                    return None
            return at

        def found(r):
            if not self.now:
                return
            if r is None or isinstance(r, Exception):
                if r:
                    print("tv, skipping:", r)
                return self.say(f"NOTHING {'AFTER' if by > 0 else 'BEFORE'} THIS")
            self.shifted = self._hello = True
            self._start(*r)
        self._job(look, found)
        return False

    def _where(self):
        """How far in you are, or will be once the picture is there."""
        return self._aim if self._landing or self._wound else self.player.at if self.player else 0.0

    def jump(self, secs):
        """A bit back or ahead. Past the end is the next show."""
        if self.mode in ("live", "read"):
            return self.say("THIS IS LIVE")
        if self.mode != "video" or self._fresh_one or not self.player:
            return
        to = max(0.0, self._where() + secs)
        if self.player.long and to >= self.player.long - 1:
            return self.skip(1)
        self._go(to)

    def _go(self, to, rough=False):
        self._aim, self._landing, self.shifted = to, time.monotonic() + LANDS, True
        self.player.seek(to, rough)
        if not rough:
            self.until.pop("banner", None)
            self._write("position")
            ui.announce(self.area, f"{tube.length(to)} of {tube.length(self.player.long)}")

    def wind(self, way):
        """For as long as you hold it, faster and faster. let_go() ends it. The weather channel: another song. The news: live video,
        or headlines with the radio."""
        if self.mode == "weather":
            return self.weather.play()
        if self.live.here:
            return self.live.swap()
        if self.mode != "video" or self._fresh_one or not self.player:
            return
        if not self.player.long:
            return self.say("THIS ONE CAN'T BE WOUND")
        self._aim = self._where()
        self._stay()
        self._wound = way, time.monotonic()
        self.until.pop("message", None)
        self.player.put("pause", "yes")  # (only the pictures we ask for, and no sound)
        self._winder = GLib.timeout_add(WIND, self._winding)
        self._redraw()

    def _gear(self):
        held = time.monotonic() - self._wound[1]
        return max(i for i, (since, _fast) in enumerate(GEARS) if held >= since)

    def _winding(self):
        self.pressed = now = time.monotonic()
        self._k += 1
        self._aim = max(0.0, self._aim + self._wound[0] * GEARS[self._gear()][1] * WIND / 1000)
        if self._aim >= self.player.long - 1:  # the end of the tape
            self._winder = 0                   # (this timer ends by itself)
            self.skip(1)
            return False
        if now > self._landing:                # one at a time, however slow the drive is
            self._go(self._aim, rough=True)
        self._redraw()
        return True

    def stick(self):
        """The stick you picked for it."""
        now = su.conf_get("tv_stick", "right")
        return now if now in STICKS else "right"

    def winds(self):
        """And the one that does it now. The left one is for getting around as well, and for the volume where there's nothing to wind."""
        which = self.stick()
        return which if self.on and not self.menu and not self.guide and (which == "right" or self.mode == "video") else ""

    def let_go(self):
        if self._wound:
            self._stay()
            self.pressed = time.monotonic()
            self._go(self._aim)

    def _stay(self, hop=True):
        """No more winding, and (hop) no skipping either."""
        if self._winder:
            GLib.source_remove(self._winder)
        if self._wound and self.player:
            self.player.put("pause", "yes" if self.paused else "no")
        self._wound, self._winder, self._landing = None, 0, 0
        if hop:
            if self._hopping:
                GLib.source_remove(self._hopping)
            self._hop = self._hopping = 0

    def louder(self, by):
        if by:
            self.level, self.mute = max(0, min(100, self.level + by)), False
        self._sound()

    def _sound(self):
        if self.player:
            self.player.put("volume", self._loud())
            self.player.put("mute", "yes" if self.mute else "no")
        self._write("volume")

    def setup(self, where=""):
        """TV setup. What's on goes on behind it, so you hear what you change. where: with that list open."""
        self._no_menu()
        self.pressed, self.guide = time.monotonic(), None
        self._redraw()
        was = tv.rules()
        GLib.idle_add(lambda: (tvsetup.TvSetup(self.app.win, self, where).run(), self.rechannel(was), False)[-1])  # (it only returns once you close it)

    def rechannel(self, was=None):
        """You're back from TV setup, maybe with other channels. was: tv.rules() from before."""
        if self.n == tv.VIDEO or not self.on or not self.lib and self.mode not in OURS:
            return
        nums, ch = list(self.channels()), next((c for c in tv.guide(self.lib) if c["id"] == self.n), None)
        if not nums:
            self._nothing(NONE_ON)
        elif self.n not in nums:
            self.tune(self._first(nums))
        elif not ch or self.live.here:  # the weather, or the news
            if self.mode == "blue":
                self.tune(self.n)
        elif self.mode == "blue" or was and not tv.same_rules(was, ch["ours"], ch["title"]) and not (self.now and self.now[0][self.now[1]][2]["file"] == ch["on"]["file"]):
            self.tune(self.n)  # (what's on doesn't belong there now)

    def renumbered(self, now):
        """Channels moved. now: {number before: number now}. What you're watching goes on, under its new number."""
        self.n, self.before, self.chan = (now.get(x, x) for x in (self.n, self.before, self.chan))
        su.conf_set("tv_last", self.chan if self.n == tv.VIDEO else self.n)
        for m in self.marks:
            m["n"] = now.get(m["n"], m["n"])
        self._keep_marks()
        self._logo = None  # (yours can be called after the number)
        if self.on and self.mode == "video":
            self._find_logo()
        self._redraw(True)

    def speak(self, want):
        """The language to hear, from now on."""
        su.conf_set("tv_audio", want)
        if self.player:
            self.player.want_audio(want)
        self._redraw(True)

    def hear(self, track):
        """Another track of what's on now, for a file that has them mixed up. It's kept for that file."""
        if self.player and self.mode == "video":
            path = self.player.hear(track)
            mine = {k: v for k, v in su.conf_get("tv_tracks", {}).items() if k != path}
            su.conf_set("tv_tracks", dict([*mine.items(), (path, track)][-KEPT:]))
            self._redraw(True)

    def _sub_style(self):
        size, look = (some.get(su.conf_get(k, ""), next(iter(some.values())))[1] for k, some in (("tv_sub_size", SUB_SIZES), ("tv_sub_look", SUB_LOOKS)))
        return {"sub_font_size": size, **look}

    def restyle(self, key, value):
        """The subtitles' size or look."""
        su.conf_set(key, value)
        if self.player:
            for k, v in self._sub_style().items():
                self.player.put(k.replace("_", "-"), v)

    def read(self, key, value):
        """Which subtitles you'd rather have, from now on: a setting from tv.READ."""
        su.conf_set(key, value)
        if self.player:
            self.player.want_read(**tv.reading())
        self._redraw(True)

    def show_subs(self, pick, then=lambda ok: None):
        """These subtitles for what's on now: a file, or the number of what's inside it. Kept for this movie or episode. None: whatever is best."""
        p = self.player
        if not p or self.mode != "video":
            return then(False)

        def done(ok):
            ok = ok is True
            if ok:
                self._keep_subs(p)
                if pick is not None and not self.cc and p is self.player:
                    self.want_subs(True)
                self._redraw(True)
            then(ok)
        su.background(lambda: p.show(pick), done)

    def shift_subs(self, secs):
        if self.player and self.mode == "video":
            self.player.shift(secs)
            self._keep_subs(self.player)

    def _keep_subs(self, p):
        su.conf_set("tv_subs", dict(list(self._settled(p.own).items())[-KEPT:]))

    def _subs(self):
        """Are there subtitles now? Also if it's only because this one is in another language."""
        return self.cc or bool(self.player and self.player.foreign)

    def want_subs(self, on):
        self.cc = on
        su.conf_set("tv_subtitles", on)
        if self.player:
            self.player.want_subs(on)
        self._redraw(True)

    def captions(self, quiet=False):
        """On, or off again. quiet: something else says so."""
        if self.player and self.player.foreign and not self.cc:  # only for this one, so that doesn't change what you want
            self.player.want_subs(False)
            if not quiet:
                self.say("SUBTITLES OFF")
            return self._redraw(True)
        if self.mode in ("weather", "read") and not quiet:
            return self.say("THERE'S NOTHING TO READ HERE")
        self.want_subs(not self.cc)
        if quiet:
            self._hunt_soon()
        elif self.cc and self.player and self.mode == "video" and self.player.sub is None:
            self.say("LOOKING FOR SUBTITLES" if self.getting and self.now[0][self.now[1]][3] else "NO SUBTITLES FOR THIS ONE")
            self._hunt_soon()
        elif self.cc and self.player and self.mode == "live" and self.player.sub is None:
            self.say("THIS STATION HAS NO SUBTITLES")
        else:
            self.say(f"SUBTITLES {'ON' if self.cc else 'OFF'}")
        self._redraw(True)  # the light of its button too

    def _labels(self):
        nav = getattr(self.app, "nav", None)
        return nav.pad.labels() if nav and nav.on and getattr(nav, "pad", None) else ("Enter", "Esc", "I", "Tab")

    def hint(self, labels, start):
        """What the controller does here. None: the usual."""
        yes, no, west, north = labels
        if not self.on:
            return f"{yes} Switch it on" if self.night else None
        if self.menu:
            return self.menu.hint(labels)
        if self.guide:
            cell = self._cell()
            later = bool(cell and cell[0] > time.time())
            does = f"{yes} Play it now     {west} Remind me" if later else f"{yes} Watch"
            return f"{does}     ▲ ▼ Channel     ◀ ▶ Earlier, later     L1 R1 Page     {no} Close"
        if self.brk.on:
            return f"{no} OK" if self.live.here else f"{yes} {'Go to the news now' if self.brk.card['cut'] else 'Go to the news'}     {no} Stay with your show"
        if self.brk.away and not self.offer:
            return f"{no} Back to your show     {north} Guide     {west} Menu     ▲ ▼ Channel     ◀ ▶ Volume     L1 R1 {'Headline' if self.mode == 'read' else 'Another station'}"
        if self.offer and "offer" in self.until:
            return f"{yes} Go there     {no} No thanks"
        if self.mode == "weather":
            return (f"{yes} {'Play' if self.paused else 'Pause'}     {north} Guide, hold: last channel     {west} Menu     ▲ ▼ Channel     ◀ ▶ Volume     L1 R1 Page, hold: another song     "
                    f"{start} Full screen     {no} Off, hold: right away")
        if self.mode == "read":
            return (f"{yes} {'Play' if self.paused else 'Pause'}     {north} Guide, hold: last channel     {west} Menu     ▲ ▼ Channel     ◀ ▶ Volume     L1 R1 Headline, hold: live video     "
                    f"{start} Full screen     {no} Off, hold: right away")
        if self.mode == "live":
            return (f"{yes} {'Play' if self.paused else 'Pause'}     {north} Guide, hold: last channel     {west} Menu     ▲ ▼ Channel     ◀ ▶ Volume     L1 R1 Another station, hold: headlines     "
                    f"{start} Full screen     {no} Off, hold: right away")
        by = self.winds()
        level = "D-pad ◀ ▶ Volume" if by == "left" else "◀ ▶ Volume"
        wind = f"     {STICKS[by]} ◀◀ ▶▶" if by else ", hold: ◀◀ ▶▶"
        if self.n == tv.VIDEO:
            return (f"{yes} {'Play' if self.paused else 'Pause'}     {north} Guide     {west} Menu, hold: from the start     ▲ ▼ Channel     {level}     "
                    f"L1 R1 {'Episode' if len(self.tape.row) > 1 else 'Beginning'}{wind}     {start} {'Window' if self._full() else 'Full screen'}     {no} Stop, hold: right away")
        return (f"{yes} {'Play' if self.paused else 'Pause'}     {north} Guide, hold: last channel     {west} Menu, hold: from the start     ▲ ▼ Channel     {level}     "
                f"L1 R1 Skip{wind}     {start} Full screen     {no} Off, hold: right away")

    def key(self, ev):
        """A key of the keyboard. True: it was for us."""
        if ev.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK):
            return False
        name = Gdk.keyval_name(ev.keyval) or ""
        if self.night:
            return self.remote("open" if name in ("Return", "KP_Enter", "space") else "wake")
        if self.on and name in ("q", "Q"):
            return self.remote("off")
        if self.on and self._still_here():
            return True
        if name in ("o", "O"):
            if not self.on:
                self.setup()
                return True
            return self.remote("menu")
        if self.on and name in ("m", "M", "c", "C", "s", "S", "z", "Z", "j", "J", "l", "L", "n", "N", "p", "P", "h", "H"):
            if name in "jJlL":
                self.jump(JUMP if name in "lL" else -JUMP)
            elif name in "hH":
                if self.live.here:
                    self.live.swap()
            elif name in "nN":
                self.skip(1)
            elif name in "pP":
                self.back()
            elif name in "zZ":
                all_ = list(FITS)
                if self._full():
                    self.fit(all_[(all_.index(su.conf_get("tv_fit", "")) + 1) % len(all_)])
                self.say(FITS[su.conf_get("tv_fit", "")][1] if self._full() else "ZOOM: ONLY ON THE FULL SCREEN")
            elif name in "mM":
                self.mute = not self.mute
                self._sound()
            else:
                self.captions()
            self.pressed = time.monotonic()
            return True
        if self.on and name == "space" and not self.guide and not self.menu:
            return self.remote("pause")
        if self.on and name.removeprefix("KP_").isdigit():
            return self._digit(name[-1])
        what = {"Up": "up", "Down": "down", "Left": "left", "Right": "right", "Page_Up": "l1" if self.guide or self.menu else "up", "Page_Down": "r1" if self.guide or self.menu else "down", "Return": "open", "KP_Enter": "open", "g": "guide", "G": "guide",
                "space": "open", "Escape": "back", "Tab": "last", "i": "info", "I": "info"}.get(name)
        if name in ("r", "R"):
            return self.remote("remind" if self.guide else "over") if self.on else False
        if what == "open" and self.on and not (self.guide or self.menu or self.brk.on or self.offer and "offer" in self.until):
            what = "guide"  # (Enter. Space is pause)
        return bool(what) and self.remote("open" if what == "guide" and not self.on else what)

    def _digit(self, d):
        """1 3: channel 13. One digit waits a moment for another, and two do if there's a channel with three."""
        now = time.monotonic()
        self.pressed = now
        text = (self.words[3:] if self.words.startswith("CH ") and self.until.get("message", 0) > now else "") + d
        self.say(f"CH {text}")
        want = int(text)

        def go():
            if self.on and self.words == f"CH {text}":
                self.until.pop("message", None)
                if want in self.channels():
                    self._to(want)
                else:
                    self.say("NO SUCH CHANNEL")
            return False
        more = any(str(c).startswith(text) and len(str(c)) > len(text) for c in self.channels())
        GLib.timeout_add(0 if len(text) > 1 and not more else 1300, go)
        return True

    # ------------------------------------------------------------ the mouse
    def _click(self, _w, ev):
        self.area.grab_focus()
        if self.night:
            if ev.type == Gdk.EventType.BUTTON_PRESS:
                self.wake()
            return True
        what = self._form().key_at(ev.x, ev.y)
        press = ev.type == Gdk.EventType.BUTTON_PRESS and ev.button == 1
        there = what == "tube" and self.on and bool(self.guide or self.menu or self.brk.labelled or self.offer and "offer" in self.until)
        if press:
            asked = self.on and what != "power" and self._still_here()
            self._presses = [self._presses[1], there or asked]
            if asked:
                return True
        if there:
            if press:
                self._press_on_screen(ev.x, ev.y)
            return True
        if ev.type == Gdk.EventType._2BUTTON_PRESS and what == "tube":
            if not any(self._presses):  # (two quick clicks on a show in the guide are for the guide)
                self.app.win.toggle_full()
        elif ev.type != Gdk.EventType.BUTTON_PRESS or ev.button != 1:
            return False
        elif what == "power" or what == "tube" and not self.on:
            (self.eject() if self.n == tv.VIDEO else self.switch_off()) if self.on else self.switch_on()
        elif what == "menu" and not self.on:
            self.setup()
        elif self.on and what in ("menu", "guide"):
            self.remote("back" if what == "guide" and self.guide else what)
        elif self.on and what == "subs":
            self.pressed = time.monotonic()
            self.captions()
        elif self.on and what in ("up", "down", "louder", "softer"):
            self.pressed = time.monotonic()
            self._by(1 if what == "up" else -1) if what in ("up", "down") else self.louder(4 if what == "louder" else -4)
        elif self.on and what == "pause":
            self.pressed = time.monotonic()
            self.pause()
        elif self.on and what in ("before", "after"):
            self.pressed = time.monotonic()
            self.skip(1) if what == "after" else self.back()
        elif self.on and what in ("rewind", "ahead"):  # a click is a bit, and holding it winds
            self._unpress()
            way = 1 if what == "ahead" else -1

            def held():
                self._pressed_at = None
                self.wind(way)
                return False
            self.pressed, self._pressed_at = time.monotonic(), (GLib.timeout_add(self.HOLD, held), way)
        return True

    def _press_on_screen(self, x, y):
        """The mouse on the guide or the menu. In the guide the first click goes there, and the next one is ✕."""
        a, b, w, h = self._form().tube
        x, y = (x - a) * self.w / w, (y - b) * tube.H / h
        what = next((what for (sx, sy, sw, sh), what in self._spots if sx <= x < sx + sw and sy <= y < sy + sh), None)
        self.pressed = time.monotonic()
        if self.menu:
            menu = self.menu
            if not (menu.beside() if what is None else menu.click(*what)) and self.menu is menu:
                self._no_menu()
            self._lift()
        elif self.guide and what:
            g, (at, start) = self.guide, what
            t = max(time.time(), start or 0)
            was, here = self._cell(), g["at"]
            g["at"], g["t"] = at, t
            if at == here and self._cell() == was:
                return self.remote("open")
            self._tell_cell()
        elif not self.guide and what:
            return self.remote(what)
        self._redraw()

    def _unpress(self):
        down, self._pressed_at = self._pressed_at, None
        if down:
            GLib.source_remove(down[0])
        return down

    def _unclick(self, _w, ev):
        if ev.button == 1:
            down = self._unpress()
            self.jump(down[1] * JUMP) if down and self.on else self.let_go()
        return True

    def _wheel(self, _w, ev):
        way = {Gdk.ScrollDirection.UP: 1, Gdk.ScrollDirection.DOWN: -1}.get(ev.direction, 0)
        if self.on and way and self._still_here():
            return True
        if self.on and way and (self.guide or self.menu):
            return self.remote("up" if way > 0 else "down")
        if self.on and way:
            self.pressed = time.monotonic()
            self.louder(4 * way)
        return True

    # ------------------------------------------------------------ what's written on it
    def _write(self, what):
        self.until[what] = time.monotonic() + SHOWN[what]
        self._redraw()

    def say(self, words):
        self.words = words
        ui.announce(self.area, words.capitalize())
        self._write("message")

    def _tell(self):
        """What's on, for a screen reader."""
        if not self.now:
            return
        title, about, _when = self._about(*self._middle())
        name = next((c["title"] for c in tv.guide(self.lib) if c["id"] == self.n), "")
        said = (f"Channel {self.n}, {name}: " if self.n != tv.VIDEO else "") + title + (f", {about}" if about else "")
        ui.describe(self.area, f"TV. {said}", "Arrow up and down for channels, left and right for volume, Enter for the guide, O for the menu")
        ui.announce(self.area, said)

    def _middle(self):
        """What's on, in a way _about() finds it."""
        row, i = self.now
        return row, (row[i][0] + row[i][1]) / 2

    def open_guide(self):
        self._no_menu()
        first = time.time() // tube.HALF * tube.HALF
        self.menu, self.guide = None, {"at": 0, "t": time.time(), "first": first, "start": first, "rows": []}
        self._fill_guide()
        if not self.guide["rows"]:
            self.guide = None
            return self.say("NO CHANNELS")
        self.guide["at"] = next((i for i, r in enumerate(self.guide["rows"]) if r[0] == (self.chan if self.n == tv.VIDEO else self.n)), 0)
        self._redraw()

    def _fill_guide(self):
        g = self.guide
        g["rows"] = tv.listing(self.lib, g["start"], g["start"] + 3 * tube.HALF)
        on = [(tv.WEATHER, "Weather", "weather", "Your weather", tvweather.ABOUT)] * tvweather.there()
        if self.live.there():
            on.append((self.live.number([r[0] for r in g["rows"]]), "News", "live", self.live.name, tvlive.READS if self.live.name == "Headlines" else tvlive.ABOUT))
        for n, name, kind, title, about in on:  # (always on, so it's one long show)
            its = {"kind": kind, "id": 0, "title": title, "year": "", "about": about, "file": "", "genres": set()}
            g["rows"].append((n, name, [(g["first"], g["first"] + 40 * tube.HALF, its, None)]))
        if on:
            g["rows"].sort(key=lambda r: r[0])

    def _cell(self):
        """What you're on in the guide: (from, to, what, its show), or None if that channel has nothing there."""
        g = self.guide
        some, t = g["rows"][g["at"]][2], max(g["t"], time.time())
        return next((c for c in some if c[1] > t), some[-1] if some else None)

    def _see(self):
        """Turn the page until you see what you're on. A whole show, if there's room for it."""
        g, page = self.guide, 3 * tube.HALF
        if not g["start"] <= g["t"] < g["start"] + page:
            g["start"] = max(g["first"], g["t"] // tube.HALF * tube.HALF)
        self._fill_guide()
        cell = self._cell()
        if cell and cell[2]["kind"] not in ALWAYS and (cell[0] < g["start"] or cell[1] > g["start"] + page and cell[0] >= g["start"] + tube.HALF):
            start = max(g["first"], cell[0] // tube.HALF * tube.HALF)
            if start != g["start"]:
                g["start"] = start
                self._fill_guide()

    def _tell_cell(self):
        """For a screen reader."""
        n, name, _some = self.guide["rows"][self.guide["at"]]
        cell = self._cell()
        if cell:
            title, about, when = self._about([cell], cell[0])
            ui.announce(self.area, f"Channel {n}, {name}: {title}, {about}, {when}" + ", reminder set" * bool(self._marked(n, cell[0])))

    def _about(self, some, t):
        """(title, more about it, when) of what's on then."""
        x = next((x for x in some if x[0] <= t < x[1]), None)
        if x is None:
            return "", "", ""
        a, b, what, show = x
        if what["kind"] in ALWAYS:
            return what["title"], "", "Always on" if what["kind"] == "weather" else "Live"
        twelve = weather.fahrenheit()
        return (show or what)["title"], f"{kodi.number(what)} · {what['title']}" if show else what.get("year", ""), tube.span(a, b, twelve)

    def _story(self, cell):
        """What it's about: that episode, or else the show. None if Kodi has no descriptions at all."""
        if self._stories is None:
            self._stories = bool(self.lib) and any(t["about"] for t in self.lib["movies"] + self.lib["shows"] + [e for s in self.lib["shows"] for e in s["episodes"]])
        return (cell[2]["about"] or (cell[3] or cell[2])["about"] if cell else "") if self._stories else None

    def _kind_of(self, n, cell):
        """'Sci-fi cartoons': what that channel always has around then. Or why that one is on today: 'For Christmas'."""
        why = tv.why(cell[2], cell[0]) if cell else ""
        if why:
            return why
        if cell and self._kind[0] != (n, cell[0]):
            self._kind = (n, cell[0]), tv.kind_of(tv.ours(n), cell[0] + tv.LATE_FOR[cell[3] is None])
        return self._kind[1] if cell else ""

    def _times(self, when):
        """When what you're watching is on. Or how far in you are, if you skipped: then the guide's time isn't yours any more."""
        return f"{tube.length(self._where())} / {tube.length(self.player.long)}" if self.shifted and self.player else when

    def _playing_now(self):
        """The strip in the guide: what you're watching, whatever you're looking at in there. See tube.guide()."""
        if self.mode == "weather":
            return "PAUSED" if self.paused else "NOW PLAYING", self.n, "Your weather", " · ".join(x for x in self.weather.song or () if x), "", None
        if self.mode == "read":
            return "PAUSED" if self.paused else "NOW PLAYING", self.n, "Headlines", f"With {self.live.radio}", "Live", None
        if self.mode == "live":
            return "PAUSED" if self.paused else "NOW PLAYING", self.n, self.live.name, "", "Live", None
        if not self.now or self.mode != "video" or not self.player:
            return "NO SIGNAL" if self.mode == "blue" else "ONE MOMENT", self._tag(), self._name(), "", "", None
        title, about, when = self._about(*self._middle())
        return "PAUSED" if self.paused else "NOW PLAYING", self._tag(), title, str(about), self._times(when), self._where() / self.player.long if self.player.long else None

    @staticmethod
    def _until(cell):
        """'12 min left', or 'in 1 h 25 min'"""
        if cell[2:] and cell[2]["kind"] in ALWAYS:
            return "With music" if cell[2]["kind"] == "weather" else "All day"
        now = time.time()
        live = cell[0] <= now
        many = max(1, round(((cell[1] if live else cell[0]) - now) / 60))
        said = " ".join(x for x in (f"{many // 60} h" * (many > 59), f"{many % 60} min" * bool(many % 60)) if x)
        return f"{said} left" if live else f"in {said}"

    # ------------------------------------------------------------ drawing
    def _picture(self):
        """From mpv's own thread: there's a new one."""
        self._came.append(time.monotonic())
        if not self._beats:
            GLib.idle_add(self._watch_beat, priority=GLib.PRIORITY_HIGH_IDLE + 10)

    def _watch_beat(self):
        if not self._beats and self.visible:
            self._beats = self.area.add_tick_callback(self._on_beat)
        return False

    def _on_beat(self, _w, clock):
        """The screen is about to change. Is it time for the next picture? (GTK's clock is the same as time.monotonic())"""
        now = clock.get_frame_time()
        every = clock.get_refresh_info(now)[0] or 16667
        while self._came:
            self.beat.came(self._came.popleft())
        if self.beat.due(now / 1e6, every / 1e6):
            self._show_picture()
        elif not self.beat.waiting and now / 1e6 - (self.beat.last or 0) > REST_BEAT:  # paused, or off
            self._beats = 0
            if self._came:  # (one came just now)
                GLib.idle_add(self._watch_beat)
            return False
        return True

    def _show_picture(self):
        if self.player and self.film and self.player.take(self.pixels):
            self.video = self._fresh
            self.video.mark_dirty()
            self._redraw()
        return False

    # ------------------------------------------------------------ the light it gives
    def _light_up(self):
        if self.light and not self._lamp:
            self._lamp = GLib.timeout_add(LAMP, self._shine)

    def want_light(self, on):
        self.light = on
        su.conf_set("tv_light", on)
        self._shape = None
        self._light_up()
        self._redraw(True)

    def want_beside(self, on):
        su.conf_set("tv_light_full", on)
        self._redraw()

    def _shine(self):
        """The room follows the picture, slowly. On after it went off, until it's dark."""
        if not self.visible or not self.light:
            self.lit = self._seen = ((0.0, 0.0, 0.0),) * 2
            self._lamp = 0
            return False
        want = ((0.0, 0.0, 0.0),) * 2
        if self.on and ui.calm():
            want = GLOW, GLOW
        elif self.on and self.film:
            v = self.video
            want = tube.light_of(v.get_data(), v.get_stride(), v.get_width(), v.get_height())
            if self._dim():
                want = [[c * 0.28 for c in x] for x in want]
        elif self.on and self.mode == "weather":
            want = (self.weather.light(),) * 2
        elif self.on and self.mode == "read":
            want = (self.live.light(),) * 2
        elif self.on:
            want = ((0.36, 0.37, 0.4),) * 2 if self.mode == "snow" else ((0.06, 0.09, 0.62),) * 2
        k = 1 if ui.calm() else LAMP / 1000 / SMOOTH
        self.lit = [[a + (b - a) * k for a, b in zip(x, y)] for x, y in zip(self.lit, want)]
        far = max(abs(a - b) for x, y in zip(self._seen, self.lit) for a, b in zip(x, y))
        if far > 0.008:
            self._seen = self.lit
            if self._shape and not self._shape.bare:
                self._redraw(True)
        if not self.on and max(map(max, self.lit)) < 0.01:
            self.lit = self._seen = ((0.0, 0.0, 0.0),) * 2
            self._lamp = 0
            self._redraw(True)
            return False
        return True

    def _snowing(self):
        if not self.on or self.mode != "snow" or not self.visible:
            self._snows = 0
            return False
        self._k += 1
        self._redraw()
        return True

    def _moving(self):
        if not self._anim:
            return False
        going, since = self._anim
        if time.monotonic() - since > (OPEN if going else SHUT):
            self._anim = None
        self._redraw(not self._anim)
        return bool(self._anim)

    def _redraw(self, all_=False):
        if not self.visible:
            return
        if all_ or self._shape is None:
            return self.area.queue_draw()
        x, y, w, h = self._shape.tube
        self.area.queue_draw_area(int(x), int(y), int(w) + 2, int(h) + 2)

    def _inside(self, cr):
        """What the tube shows without anything written over it."""
        if self.film:
            cr.save()
            cr.scale(self.w / self.video.get_width(), tube.H / self.video.get_height())
            cr.set_source_surface(self.video, 0, 0)
            cr.paint()
            cr.restore()
        elif self.mode == "snow" and ui.calm():
            tube.calm(cr, "ONE MOMENT", self.w)
        elif self.mode == "snow":
            tube.static(cr, self._k)
        elif self.mode == "weather":
            self.weather.draw(cr, self.w, self.sharp)
        elif self.mode == "read":
            self.live.draw(cr, self.w, self.sharp)
        else:
            tube.blue(cr, "NO SIGNAL", self.wrong, self.w)

    def _name(self):
        """What this channel is called. Looked up now and then: the guide of a whole day is too much work for every picture, and the picture waits for it."""
        now = time.monotonic()
        if self._named[1] != self.n or now - self._named[0] > (1 if self.guide or self.until else NAMED):
            self._named = now, self.n, self.channels().get(self.n, "")
        return self._named[2]

    def compose(self):
        """The whole screen, 640 by 480, or wider on a full screen."""
        cr, now = cairo.Context(self.screen), time.monotonic()
        cr.scale(self.sharp, self.sharp)
        self.until = {k: t for k, t in self.until.items() if t > now}
        if self.offer and "offer" not in self.until:
            self.offer = None
        name = self._name() if self.guide or "number" in self.until or "banner" in self.until or self._logo else ""
        if not self.on:
            if self._anim and self._ending:
                tube.going_off(cr, self._ending[0], min(1, (now - self._anim[1]) / SHUT), self.w, self._ending[1])
            else:
                cr.set_source_rgb(*((0, 0, 0) if self.night else (0.025, 0.03, 0.032)))
                cr.paint()
            return self.screen
        if self.guide:
            g, t, cell = self.guide, time.time(), self._cell()
            yes, no, west, north = self._labels()
            rows = [(n, title, [(a, b, tv.called(x, s).split(" · ")[0], not s, bool(self.marks and self._marked(n, a)), "TODAY" if tv.why(x, a) else "NEW" if (x["kind"], x["id"]) in self.new else "") for a, b, x, s in some]) for n, title, some in g["rows"]]
            later, n = bool(cell and cell[0] > t), g["rows"][g["at"]][0]
            keys = [(yes, "PLAY IT NOW"), ("R" if west == "I" else west, "NO REMINDER" if self._marked(n, cell[0]) else "REMIND ME")] if later else [(yes, "WATCH")]
            title, about, when = self._about([cell], cell[0]) if cell else ("", "", "")
            self._spots = tube.guide(cr, self._inside, rows, g["at"], g["start"], t, (title, str(about), f"{when}  ·  {self._until(cell)}" if cell else ""),
                                     [*keys, (no, "CLOSE")], weather.fahrenheit(), self.w, cell and cell[0], self._playing_now(), self._story(cell), self._kind_of(n, cell))
        else:
            shaky = self.paused and self.film and not self._wound and not ui.calm() and not self._dim()
            cr.save()
            if shaky:
                cr.translate(0, (0, 0.8, 0, -0.8, 0.4)[self._k % 5])
            self._inside(cr)
            if self.w > tube.W and self.film and self.player and self.light and su.conf_get("tv_light_full", False):
                tube.beside(cr, self._room(), self.w, self.lit)
            cr.restore()
            if shaky:
                tube.still(cr, self._k, self.w)
            low = self._wound or self.mute or any(k in self.until for k in ("position", "banner", "volume", "controls"))
            if self.logos and not self.rain.on and not self.offer and self._logo and self._logo[0] == self.n and self.mode == "video" and self.player and not low and "number" not in self.until:
                self._draw_logo(cr, name)
            if self._dim():
                tube.dim(cr)
            if self.paused and self.mode not in ("weather", "read") and not self._wound and not self.menu and not self.offer and "message" not in self.until:
                tube.paused(cr)
            self.rain.draw(cr, self.w)
            if "number" in self.until and not (self.offer and self.w == tube.W):
                tube.number(cr, self._tag(), name, self.w)
            if self._wound:
                tube.winding(cr, self._wound[0], self._gear(), self._k, self.w, ui.calm())
            if (self._wound or "position" in self.until) and self.player:
                tube.position(cr, self._where(), self.player.long, self.w)
            elif "banner" in self.until and self.now:
                row, i = self.now
                title, about, when = self._about(*self._middle())
                tube.banner(cr, self._tag(), name, title, about, self._times(when), tv.called(*row[i + 1][2:4]) if i + 1 < len(row) else "", self.w)
            elif "banner" in self.until and self.mode == "weather":
                song = " · ".join(x for x in self.weather.song or () if x)
                tube.banner(cr, self.n, name, "Your weather", f"♪  {song}" if song else "", "Always on", "", self.w)
            elif "banner" in self.until and self.mode == "read":
                tube.banner(cr, self.n, name, "Headlines", f"With {self.live.radio}, live radio", "LIVE", "", self.w)
            elif "banner" in self.until and self.mode == "live":
                key, station, about, _url = self.live.some[self.live.at]
                tube.banner(cr, self.n, name, station, about, "LIVE", "", self.w)
            elif "volume" in self.until or self.mute and "controls" not in self.until:
                tube.volume(cr, self.level, self.mute, self.w)
            if not self.menu:
                ours = self.brk.draw(cr, self.w)
                self._spots = ours or self._spots
            if self.menu:
                title, about, when = self._about(*self._middle()) if self.now else ("", "", "")
                when = self._times(when) if self.now else ""
                self._spots = self.menu.draw(cr, title or ("Your weather" if self.mode == "weather" else self.live.name if self.live.here else "Your video" if self.n == tv.VIDEO else f"Channel {self.n}"), " · ".join(x for x in (about, when) if x), self.w)
            elif self.brk.on:
                pass
            elif self.offer and "offer" in self.until:
                yes, no = self._labels()[:2]
                m = self.offer
                self._spots = tube.offer(cr, f"{m['title']} is starting", f"On channel {m['n']}" + f"  ·  {m['about']}" * bool(m["about"]), [(yes, "GO THERE"), (no, "NO THANKS")], self.w)
            elif "message" in self.until:
                tube.message(cr, self.words)
            if self.sleep_at and self.sleep_at - now < LAST_MINUTE and "volume" not in self.until and "position" not in self.until:
                tube.sleepy(cr, 1, self.w)
        if "controls" in self.until and not (self.guide or self.menu or self._wound or any(k in self.until for k in ("banner", "position", "volume"))):
            tube.controls(cr, self._controls(), self.w, 1 if ui.calm() else (self.until["controls"] - now) / FADE)
        if self.words == WARN and "message" in self.until and (self.guide or self.menu or self.offer):  # that one goes over everything
            tube.message(cr, self.words, self.w)
        if self._anim:
            tube.power(cr, min(1, (time.monotonic() - self._anim[1]) / OPEN), self.w)
        return self.screen

    def _in_light(self):
        """The set with the light of the picture on it. That changes a few times a second, and not with every picture."""
        if not self._shapes or not self._lamp:
            return self._set
        if self._shone is None or self._shone[0] is not self._seen:
            to = self._shone[1] if self._shone else self._set.create_similar(cairo.CONTENT_COLOR, self._shape.w, self._shape.h)
            cr = cairo.Context(to)
            cr.set_source_surface(self._set, 0, 0)
            cr.paint()
            tube.room(cr, self._shapes, self._seen)
            self._shone = self._seen, to
        return self._shone[1]

    def _sized(self, _w, a):
        if self._shape is None or (self._shape.w, self._shape.h) != (a.width, a.height):
            self._shape = None

    def _form(self):
        a = self.area.get_allocation()
        if self._shape is None:
            self._canvas()
            self._shape, s = tube.Shape(a.width, a.height, bare=self._bare(), lit=self.light), self.area.get_scale_factor()
            self._shone, self._shapes = None, None if self._shape.bare or not self.light else tube.light_shapes(self._shape)
            win = self.area.get_window()

            def made(w, h, draw, what):
                to = win.create_similar_surface(what, max(1, int(w)), max(1, int(h))) if win else cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, int(w * s)), max(1, int(h * s)))
                draw(cairo.Context(to))
                return to
            self._set = made(a.width, a.height, lambda cr: tube.draw_set(cr, self._shape), cairo.CONTENT_COLOR)
            tw, th = self._shape.tube[2:]
            self._glass = made(tw, th, lambda cr: tube.draw_glass(cr, tw, th, self._shape.bare), cairo.CONTENT_COLOR_ALPHA)
        return self._shape

    def _draw(self, _w, cr):
        s = self._form()
        cr.set_source_surface(self._in_light(), 0, 0)
        cr.paint()
        x, y, w, h = s.tube
        clip = cr.clip_extents()
        if not (clip[0] >= x - 1 and clip[1] >= y - 1 and clip[2] <= x + w + 3 and clip[3] <= y + h + 3):  # more than the picture changed
            tube.lights(cr, s, self.on, f"{'--' if self.n == tv.VIDEO else self.n}{' ❚❚' * self.paused}" if self.on else tube.clock(time.time(), weather.fahrenheit()), self._subs())
            if not self.on and not self.night and self.area.has_visible_focus():
                tube.ring(cr, s)
        cr.save()
        tube.round_box(cr, x, y, w, h, h * (0.0 if s.bare else 0.045) + 0.01)
        cr.clip()
        cr.save()
        cr.translate(x, y)
        screen = self.compose()
        cr.scale(w / screen.get_width(), h / screen.get_height())
        cr.set_source_surface(screen, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_BILINEAR)
        cr.paint()
        cr.restore()
        cr.set_source_surface(self._glass, x, y)
        cr.paint()
        cr.restore()
        return True
