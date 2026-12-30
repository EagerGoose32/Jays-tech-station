"""The TV's own menu: what you change while you watch, on its own screen. One list that folds: a heading says what it's on now, ◀ ▶ change that without
opening it, and ✕ unfolds the rest right under it. One is open at a time, so it never gets long. The picture's sliders are a bar at the bottom while you move
them, so you see what you do. What you type or pick files for is in TV setup (tvsetup.py), which has the same lists."""
import time

import livenews
import mpvlib
import sysutil as su
import tube
import tunes
import tv
import tvlook
import ui
import weather
from pages import tvbreak, tvrain

STEP = 0.1     # seconds the subtitles move at a time. (Hold it, and it goes on)
ASKED = 12     # seconds you see the controls if you ask for them
IDLE = 60      # seconds without a button, and it's gone again
TWICE = 0.35   # seconds: the second half of a double click on a heading isn't for what comes up under it
GLOW = 5       # percent of the real light behind the screen, at a time
INTO = {"subs": "Subtitles", "picture": "Picture", "sound": "Sound", "channels": "Channels", "set": "The set"}  # the lists that unfold
DEEP = {"more": "More", "lineup": "Your lineup", "which": "Channels on or off"}  # and those inside one of them
MAIN = {"picture": "look", "sound": "voices"}   # what ◀ ▶ change on a heading. (Subtitles: on or off)
DOES = ("scan", "line", "over", "keys", "setup", "edit", "normal")  # these do something. The others have a value
BAR = {"glow", *(k for k, *_x in tvlook.SLIDERS)}   # these you have to see
FILE = "file"  # the language: whatever the file says
FIRST = {"": "Best fit", "file": "Separate files", "inside": "Those inside"}  # which subtitles, if there are more
SETUP = {"subs": "subtitles", "picture": "picture", "sound": "sound", "channels": "channels", "set": "set"}  # the same list in TV setup
# what it says under the title while you're on it. Something that goes online says so here, before you switch it on
HELP = {"line": "Listens when people talk, and moves them so they fit.", "tv_sub_lang": "The language to read, from now on.",
        "tv_sub_first": "If a video has more than one. Separate files are next to it.", "tv_sub_sounds": "Who's talking, and things like [DOOR CREAKS].",
        "lining": "By itself, for everything you watch.", "get": "Tells a subtitle site (Gestdown) which episode, and puts the file next to the video.",
        "whose": "This channel only? Then it gets a picture of its own.", "normal": "Every slider of this look, back to the middle.",
        "speak": "The language to hear, if a show has it.", "track": "Only for what's on now, if its languages are mixed up.",
        "speaker": "A TV's own speaker had no real bass, and hardly any stereo.",
        "weather": "Your weather like it was on TV around 2005, with music.",
        "live": "From the internet, 1 to 2 GB an hour. The station and its ads see your IP address.",
        "break-weather": "Asks the National Weather Service about your county. Not an alarm.",
        "break-news": "When most newsrooms have the same story. Reads their headlines every 10 minutes.",
        "rain": "Up to 12 hours before, and again shortly before. Not a storm warning.",
        "holidays": "Christmas episodes at Christmas, scary ones for Halloween.",
        "news": "Reads Wikipedia's news every 2 hours. It doesn't hear what you have.",
        "mix": "On: at any time today. Off: right after what's up next.",
        "lineup": "Trade numbers with the channel next to it.", "which": "Off doesn't delete anything.",
        "edit": "What's on each of them, and making your own. Opens TV setup.",
        "stick": "A flick is 10 seconds, holding it winds. With the left one, the D-pad does the volume.",
        "light": "The wall and the set catch the picture's colors.", "beside": "A faint light where it's black now."}


class Menu:
    def __init__(self, page):
        self.page, self.at, self.rows = page, 0, []  # rows: [(which, what it says, its value)], all you could scroll to
        self.where = ""                              # the list that's unfolded, or ""
        self.deep = ""                               # and the one inside it
        self.level = {}                              # {which: how far in}: 0 for a heading, 2 in a list in a list. Not there is 1
        self.top = 0                                 # the first row you see
        self.bar = False                             # you're moving a slider, so there's only that
        self.lost = False                            # the row you were on went away: ◀ ▶ would change something else now
        self.was = None                              # you changed the channels: tv.rules() from before that
        self._some = {}                              # {kind: its channels}. Finding out takes a moment, so only when it changed
        self._full = -99                             # when there was no number left for a channel you wanted on
        self._opened = 0                             # when the mouse unfolded something
        self._going = None                           # (file, the subtitles we asked for): opening them takes a moment
        self.fill()

    # ------------------------------------------------------------ what's in it
    def fill(self):
        """As it is now. The next show can start behind it, and then you stay on the same row if it's still there."""
        page, p = self.page, self.page.player
        here = self.rows[self.at][0] if self.rows else ""
        self.video, self.weather = bool(p and page.mode == "video"), page.mode == "weather"
        self.live = page.live.here
        self.words = self.live and (page.live.reading or livenews.show() == "read")  # headlines: no picture to change, and nothing to read along
        self.some, self.tracks = [], mpvlib.heard_as(p.tracks) if self.video else []
        rows = self._heads()
        if self.where not in [r[0] for r in rows]:  # (the picture is gone, and its list with it)
            self.where = self.deep = ""
        self.rows, self.level = [], {}
        for r in rows:
            self.rows.append(r)
            self.level[r[0]] = 0
            if r[0] == self.where:
                self.rows += {"subs": self._subs, "picture": self._picture, "sound": self._sound, "channels": self._channels, "set": self._set}[self.where]()
        which = [r[0] for r in self.rows]
        self.lost = self.lost or bool(here) and here not in which
        self.at = which.index(here) if here in which else min(self.at, len(self.rows) - 1)
        self.bar = self.bar and which[self.at] in BAR
        self._scroll()

    def _heads(self):
        page = self.page
        rows = [("sound", "Sound", tunes.WHICH[tunes.which()])] if self.weather else [("sound", "Sound", tvlook.VOICES[tvlook.voices()][0])] if self.words else [
            ("subs", "Subtitles", "On" if page._subs() else "Off"), ("picture", "Picture", tvlook.called(page.n)), ("sound", "Sound", tvlook.VOICES[tvlook.voices()][0])]
        return [*[("watch", "Watch", livenews.SHOWS["read" if self.words else "video"])] * self.live,
                *([("radio", "Radio", page.live.radio)] if self.words else [("station", "Station", page.live.name)]) * self.live, *rows,
                ("sleep", "Sleep timer", f"{page.sleep} minutes" if page.sleep else "Off"),
                *[("over", "Start it from the beginning", None)] * self.video, ("channels", "Channels", None), ("set", "The set", None), ("setup", "All TV settings…", None)]

    def _inside(self, which, rows):
        """A list in a list."""
        some = rows() if self.deep == which else []
        self.level.update({r[0]: 2 for r in some})
        return [(which, DEEP[which], None), *some]

    def _subs(self):
        page, p, on, rows = self.page, self.page.player, self.page._subs(), []
        if self.video:
            now, some = p.reads()
            self.some = [(None, "Automatic")] + some
            if on and now is not None:
                rows += [("timing", "Timing", page.timing()), ("line", "Line them up with the voices", None)]
            if on and len(some) > 1:
                pick = self._pick()
                rows.append(("pick", "Which ones", next((name for k, name in self.some if k == pick), "Automatic")))
        for which, what, all_ in (("tv_sub_size", "Size", page.sub_sizes), ("tv_sub_look", "Look", page.sub_looks)):
            rows.append((which, what, all_.get(su.conf_get(which, ""), next(iter(all_.values())))[0]))
        return rows + self._inside("more", lambda: [
            ("tv_sub_lang", "Language", mpvlib.LANGUAGES[tv.reading()["want"]][0]), ("tv_sub_first", "Which first", FIRST.get(su.conf_get("tv_sub_first", ""), FIRST[""])),
            ("tv_sub_sounds", "Describe sounds too", self._on(tv.reading()["sounds"])), ("lining", "Always line them up", self._on(page.lining)),
            ("get", "Get missing ones online", self._on(page.getting))])

    @staticmethod
    def _on(is_):
        return "On" if is_ else "Off"

    def _picture(self):
        page = self.page
        moved, glow = tvlook.moved(page.n), page.glow_now()
        return [*[("glow", "Backlight", f"{glow}%")] * (glow is not None), *((k, what, tvlook.signed(moved[k])) for k, what, _help in tvlook.SLIDERS),
                *[("shape", "Shape", page.fits[su.conf_get("tv_fit", "")][0].split(",")[0])] * page._full(),
                ("whose", "Use this for", ("This channel" if page.n != tv.VIDEO else "Your own pick") if tvlook.own(page.n) else "Everything"), ("normal", "Put the sliders back", None)]

    def _sound(self):
        page = self.page
        return [*((k, what, tvlook.signed(tvlook.tone(k))) for k, what in tvlook.TONES), ("speaker", "Speaker", "Like a TV's own" if su.conf_get("tv_speaker", False) else "All there is"),
                *[("late", "Lip sync", tvlook.said_late(tvlook.late(page.sink)))] * (not self.weather and not self.words),
                *[("speak", "Language", mpvlib.LANGUAGES[self._speaks()][0] if self._speaks() != FILE else "Whatever it has")] * (not self.weather and not self.live),
                *[("track", "What's on now", next((name for k, name in self.tracks if k == page.player.track), ""))] * (len(self.tracks) > 1)]

    @staticmethod
    def _speaks():
        now = su.conf_get("tv_audio", tv.SPEAK)
        return now if now in mpvlib.LANGUAGES else FILE

    def _channels(self):
        page, on = self.page, self._on
        rows = [("live", "Live news", on(livenews.on())),
                *[(f"break-{k}", what, tvbreak.SHORT[tvbreak.how(k)]) for k, what in (("weather", "Weather warnings"), ("news", "Big stories"))] * livenews.on(), *[("weather", "Weather channel", on(su.conf_get("tv_weather", True))),
                                                        ("rain", "Rain and snow alerts", tvrain.HOW[tvrain.how()])] * weather.on(),
                ("holidays", "Holidays", on(su.conf_get("tv_holidays", True))), ("news", "What's in the news", on(su.conf_get("tv_news", False)))]
        rows += [("scan", "Look for changes", None), ("mix", "Mix in new titles", on(tv.mixing()))]
        if page.lib:
            rows += self._inside("lineup", lambda: [(f"at:{n}", name, f"Channel {seen}") for seen, n, name in self._know("lineup")])
            rows += self._inside("which", lambda: [(f"{kind}:{k}", name, on(n is not None)) for kind in ("own", "net", "show") for k, name, _what, n in self._know("which")[kind]])
        return rows + [("edit", "Change what's on them…", None)]

    def _know(self, what):
        if what not in self._some:
            lib = self.page.lib
            self._some[what] = tv.choices(lib) if what == "which" else sorted((tv.place(n), n, name) for n, name, _some in tv.channels(lib))
        return self._some[what]

    def _set(self):
        page, on = self.page, self._on
        return [("light", "Picture lights the room", on(page.light)), *[("beside", "Next to old shows too", on(su.conf_get("tv_light_full", False)))] * page._full(),
                ("logos", "Channel logo", on(page.logos)), ("clicks", "Sounds of the set", on(su.conf_get("tv_clicks", True))), ("stick", "Fast forward with", page.sticks[page.stick()]),
                ("keys", "Show the controls", None)]

    def _pick(self):
        p = self.page.player
        return self._going[1] if self._going and self._going[0] == p.path else p.own.get(p.path, {}).get("pick")

    # ------------------------------------------------------------ from one to the other
    def _index(self, which):
        return next((i for i, r in enumerate(self.rows) if r[0] == which), 0)

    def into(self, where):
        """Unfold that one, and fold the others. You land on the first row in it. (With the subtitles off: on the heading, because that's what you want)"""
        self.where, self.deep, self.rows, self.at, self.bar, self.lost, self._some = where, "", [], 0, False, False, {}
        self.fill()
        if not self.where:
            return
        self.at = self._index(where) + (where != "subs" or self.page._subs())
        self._scroll(where)
        if where == "sound":
            self.page.look_where()

    def _into_deep(self, which):
        self.deep, self._some = which, {}
        self.rows, self.lost = [], False
        self.fill()
        self.at = min(self._index(which) + 1, len(self.rows) - 1)
        self._scroll(which)

    def out(self):
        """Fold it again. You're on its heading then."""
        was, self.bar, self.lost = self.deep or self.where, False, False
        self.deep, self.where = "", self.where if self.deep else ""
        self.rows = []
        self.fill()
        self.at = self._index(was)
        self._scroll()

    def _scroll(self, head=None):
        """What you're on stays in view, with one more row around it. head: this was just unfolded, so as much of it as there's room for."""
        many, see = len(self.rows), tube.SEEN
        if head:
            first = self._index(head)
            all_ = [self.level.get(r[0], 1) for r in self.rows]
            last = next((i for i in range(first + 1, many) if all_[i] <= all_[first]), many)
            self.top = min(first, max(self.top, last - see))
        self.top = max(self.at - see + 1 + (self.at < many - 1), min(self.top, self.at - (self.at > 0)))
        self.top = max(0, min(self.top, many - see))

    # ------------------------------------------------------------ what you press
    def press(self, key):
        """A button. False: the menu closes."""
        if key in ("west", "menu"):
            return False
        if key == "back" and not self.bar and not self.where:
            return False
        if self.bar and key in ("back", "open"):  # the menu again
            self.bar = False
        elif key == "back":
            self.out()
        elif key in ("l1", "r1"):
            all_ = [r[0] for r in self._heads() if r[0] in INTO]
            self.into(all_[(all_.index(self.where) + (1 if key == "r1" else -1)) % len(all_)] if self.where else all_[0 if key == "r1" else -1])
        elif key in ("up", "down"):
            self._go(1 if key == "down" else -1)
        elif key in ("left", "right", "open") and not self.lost:
            which, _what, value = self.rows[self.at]
            if key == "open" and which in (self.where, self.deep):
                if which == self.where:
                    self.deep = ""
                self.out()
            elif key == "open" and which in INTO:
                self.into(which)
            elif key == "open" and which in DEEP:
                self._into_deep(which)
            elif which in DOES:
                if key == "open" and not self.do(which):
                    return False
            elif value is not None:
                self.change(which, -1 if key == "left" else 1)
                self.bar = which in BAR
        self.fill()
        self.say()
        return True

    def _go(self, by):
        self.lost, many = False, len(self.rows)
        self.at = (self.at + by) % many
        while self.bar and self.rows[self.at][0] not in BAR:  # from slider to slider
            self.at = (self.at + by) % many

    def click(self, row, way):
        """way: -1 and 1 are its arrows, 0 is the row itself."""
        if time.monotonic() - self._opened < TWICE:
            return True
        self.at, self.lost = min(row, len(self.rows) - 1), False
        if not way and self.rows[self.at][0] in (*INTO, *DEEP):
            self._opened = time.monotonic()
        return self.press("left" if way < 0 else "right" if way else "open")

    def beside(self):
        """A click next to it. False: it closes."""
        was, self.bar = self.bar, False
        return was

    def gone(self):
        """It closed. You changed which channels there are? Now is when that counts, so nothing jumps while you're still choosing."""
        if self.was is not None:
            was, self.was = self.was, None
            self.page.rechannel(was)

    def _touch(self):
        self._some = {}
        if self.was is None:
            self.was = tv.rules()

    def do(self, which):
        """False: it closes for this. (The page that comes, comes later: this one is still being asked)"""
        if which == "normal":
            tvlook.back_to_normal(self.page.n)
            self.page.glow.forget()
            self.page.repaint()
            return True
        if which == "scan":
            self.page.scan()
            return True
        if which == "over":
            self.page.start_over()
        elif which == "keys":
            self.page.show_controls(ASKED)
        elif which == "line":
            self.page.say("LISTENING…")
            self.page.line_up(lambda _said, short: self.page.say(short))
        else:
            self.page.setup(SETUP.get(self.where, ""))
        return False

    def change(self, which, way):
        page, p = self.page, self.page.player
        which = "music" if self.weather and which == "sound" else MAIN.get(which, which)
        turn = lambda all_, now: all_[((all_.index(now) if now in all_ else 0) + way) % len(all_)]  # noqa: E731
        if which == "subs":
            page.captions(quiet=True)
        elif which == "pick":
            file, to = p.path, turn([k for k, _name in self.some], self._pick())
            self._going = file, to

            def then(_ok):
                if self._going == (file, to):  # (not if you're two further already)
                    self._going = None
                if page.menu is self:
                    self.fill()
                    page._redraw()
            page.show_subs(to, then)
        elif which == "timing":
            page.shift_subs(round(p.delay() + way * STEP, 1))
        elif which in ("tv_sub_size", "tv_sub_look"):
            all_ = list(page.sub_sizes if which == "tv_sub_size" else page.sub_looks)
            page.restyle(which, turn(all_, su.conf_get(which, all_[0])))
        elif which == "track":
            page.hear(turn([k for k, _name in self.tracks], p.track))
        elif which == "shape":
            page.fit(turn(list(page.fits), su.conf_get("tv_fit", "")))
        elif which == "sleep":
            page.sleepy(way)
        elif which == "look":
            tvlook.want_look(page.n, turn(list(tvlook.LOOKS), tvlook.look(page.n)))
            page.repaint()
        elif which == "glow":
            page.glow.pick(page.glow_now() + way * GLOW)
        elif which in BAR:
            tvlook.move(page.n, which, tvlook.moved(page.n)[which] + way)
            page.repaint()
        elif which == "whose":
            tvlook.only_here(page.n, not tvlook.own(page.n))
            page.repaint()
        elif which == "music":
            page.weather.want_music(turn([k for k in tunes.WHICH if k not in ("mine", "both") or tunes.folder()], tunes.which()))
        elif which == "watch":
            page.live.swap()
        elif which == "radio":
            page.live.want_radio(turn(list(livenews.RADIO), page.live.waves[page.live.wave][0] if page.live.waves else livenews.radio()[0][0]))
        elif which == "station":
            page.live.turn(way)
        elif which == "voices":
            page.want_sound("tv_voices", turn(list(tvlook.VOICES), tvlook.voices()))
        elif which in ("bass", "treble"):
            page.want_sound(f"tv_{which}", max(-tvlook.TONE, min(tvlook.TONE, tvlook.tone(which) + way)), soon=True)
        elif which == "speaker":
            page.want_speaker(not su.conf_get("tv_speaker", False))
        elif which == "late":
            page.want_late(tvlook.late(page.sink) + way * tvlook.LATE)
        elif which == "light":
            page.want_light(not page.light)
        elif which == "beside":
            page.want_beside(not su.conf_get("tv_light_full", False))
        elif which == "logos":
            page.want_logos(not page.logos)
        elif which == "rain":
            su.conf_set("tv_rain", turn(list(tvrain.HOW), tvrain.how()))
        elif which.startswith("break-"):
            kind = which.partition("-")[2]
            tvbreak.want(kind, turn(list(tvbreak.HOW), tvbreak.how(kind)))
        elif which == "clicks":
            su.conf_set("tv_clicks", not su.conf_get("tv_clicks", True))
        elif which == "stick":
            su.conf_set("tv_stick", turn(list(page.sticks), page.stick()))
        elif which == "tv_sub_lang":
            page.read(which, turn(list(mpvlib.LANGUAGES), tv.reading()["want"]))
        elif which == "tv_sub_first":
            page.read(which, turn(list(FIRST), su.conf_get(which, "")))
        elif which == "tv_sub_sounds":
            page.read(which, not tv.reading()["sounds"])
        elif which == "lining":
            page.want_lining(not page.lining)
        elif which == "get":
            page.want_getting(not page.getting)
        elif which == "speak":
            to = turn([*mpvlib.LANGUAGES, FILE], self._speaks())
            page.speak("" if to == FILE else to)
        elif which in ("holidays", "news"):
            page.want_today(f"tv_{which}", not su.conf_get(f"tv_{which}", which == "holidays"))
        elif which == "mix":
            su.conf_set("tv_mix_new", not tv.mixing())
        elif which in ("live", "weather"):
            self._touch()
            su.conf_set(f"tv_{which}", not (livenews.on() if which == "live" else su.conf_get("tv_weather", True)))
        elif which.startswith("at:"):
            now = tv.move(page.lib, tv.place(int(which[3:])), way)
            if now:
                self._some = {}
                page.renumbered(now)
        elif ":" in which:
            self._pick_channel(*which.split(":", 1))

    def _pick_channel(self, kind, k):
        """One of yours on or off."""
        page = self.page
        k, _name, _what, n = next(c for c in self._know("which")[kind] if str(c[0]) == k)
        self._touch()
        if tv.choose(page.lib, kind, k, n is None) is None and n is None:
            self._full = time.monotonic()  # (all the numbers are taken)

    def say(self):
        which, what, value = self.rows[self.at]
        folds = f", {'open' if which in (self.where, self.deep) else 'folded'}" if which in (*INTO, *DEEP) else ""
        ui.announce(self.page.area, (f"{what}: {value}" if value else what) + folds)

    # ------------------------------------------------------------ what it looks like
    def _keys(self):
        """[(button, what it does here, or None if it does nothing on this row)]. Always in the same place."""
        yes, no, west, _north = self.page._labels()
        pad = west != "I"
        which, _what, value = self.rows[self.at]
        if which in (self.where, self.deep):
            ok = "FOLD"
        elif which in (*INTO, *DEEP):
            ok = "OPEN"
        else:
            ok = "DO IT" if which in DOES else "NEXT"
        return [("▲ ▼", "CHOOSE"), ("◀ ▶", "CHANGE" if value is not None and not self.lost else None), (yes, None if self.lost else ok),
                (no, "FOLD" if self.where else "CLOSE"), ("L1 R1" if pad else "PgDn", "NEXT LIST"), (west if pad else "O", "CLOSE")]

    def draw(self, cr, title, about, w):
        which, what, value = self.rows[self.at]
        if self.bar:
            glow, keys = which == "glow", self._keys()
            far = (self.page.glow_now() or 0) / 100 if glow else (tvlook.moved(self.page.n)[which] + tvlook.MOST) / 2 / tvlook.MOST
            return [(spot, (self.at, way)) for spot, way in tube.slider(cr, what, value, far, 0 if glow else 0.5, [keys[1], ("▲ ▼", "OTHERS"), (keys[3][0], "MENU"), keys[5]], w)]
        rows = [(what, value, self.level.get(which, 1), None if which not in (*INTO, *DEEP) else which in (self.where, self.deep)) for which, what, value in self.rows]
        return tube.menu(cr, title, self._under(about), rows, self.at, self.top, self._keys(), w)

    def _under(self, about):
        """The small line under the title: what the row you're on does, if that isn't clear."""
        page, which = self.page, self.rows[self.at][0]
        if time.monotonic() - self._full < 4:
            return "All the numbers are taken. Switch another one off first."
        if which == "scan":
            return self.page.scanning()[1]
        if which == "late":
            return f"Kept for {page.sink_name}." if page.sink_name else "Do the lips move too early, or too late?"
        if which == "whose" and tvlook.own(page.n):
            return f"This look is only on channel {page.n}." if page.n != tv.VIDEO else "This look is only for what you pick yourself."
        return HELP.get("lineup" if which.startswith("at:") else which, about)

    def hint(self, labels):
        """What the controller does here."""
        _yes, no, west, _north = labels
        if self.bar:
            return f"◀ ▶ Change     ▲ ▼ The next slider     {no} Menu     {west} Close"
        return "     ".join(f"{b} {does.capitalize()}" for b, does in self._keys() if does)
