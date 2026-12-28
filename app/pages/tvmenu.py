"""The TV's own menu: what you change while you watch, on its own screen. A category still has one thing you change without going in (◀ ▶), and the rest is
inside. Its picture sliders are a bar at the bottom while you move them, so you see what you do. What you only set once is in TV setup (tvsetup.py)."""
import time

import livenews
import mpvlib
import sysutil as su
import tube
import tunes
import tvlook
import ui
import weather
from pages import tvbreak, tvrain

STEP = 0.1     # seconds the subtitles move at a time. (Hold it, and it goes on)
ASKED = 12     # seconds you see the controls if you ask for them
IDLE = 60      # seconds without a button, and it's gone again
TWICE = 0.35   # seconds: the second half of a double click on a category isn't for what's inside it
GLOW = 5       # percent of the real light behind the screen, at a time
INTO = {"subs": "Subtitles", "picture": "Picture", "sound": "Sound", "set": "The set"}  # the categories
FIRST = {"picture": "look", "sound": "voices"}  # what ◀ ▶ change on theirs, without going in. (Subtitles: on or off. It has the same name inside)
DOES = ("line", "over", "keys", "setup", "normal")  # these do something. The others have a value
BAR = {"glow", *(k for k, *_x in tvlook.SLIDERS)}   # these you have to see


class Menu:
    def __init__(self, page):
        self.page, self.at, self.rows = page, 0, []  # rows: [(which, what it says, its value)]
        self.where = ""                              # the category you're in, or "" for the menu itself
        self.bar = False                             # you're moving a slider, so there's only that
        self.lost = False                            # the row you were on went away: ◀ ▶ would change something else now
        self._opened = 0                             # when the mouse opened a category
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
        self.rows = {"": self._top, "subs": self._subs, "picture": self._picture, "sound": self._sound, "set": self._set}[self.where]()
        which = [r[0] for r in self.rows]
        self.lost = self.lost or bool(here) and here not in which
        self.at = which.index(here) if here in which else min(self.at, len(self.rows) - 1)
        self.bar = self.bar and which[self.at] in BAR

    def _top(self):
        page = self.page
        rows = [("sound", "Sound", tunes.WHICH[tunes.which()])] if self.weather else [("sound", "Sound", tvlook.VOICES[tvlook.voices()][0])] if self.words else [
            ("subs", "Subtitles", "On" if page._subs() else "Off"), ("picture", "Picture", tvlook.called(page.n)), ("sound", "Sound", tvlook.VOICES[tvlook.voices()][0])]
        return [*[("watch", "Watch", livenews.SHOWS["read" if self.words else "video"])] * self.live,
                *([("radio", "Radio", page.live.radio)] if self.words else [("station", "Station", page.live.name)]) * self.live, *rows,
                ("sleep", "Sleep timer", f"{page.sleep} minutes" if page.sleep else "Off"), ("set", "The set", None),
                *[("over", "Start it from the beginning", None)] * self.video, ("keys", "Show the controls", None), ("setup", "All TV settings…", None)]

    def _subs(self):
        page, p, on = self.page, self.page.player, self.page._subs()
        rows = [("subs", "Subtitles", "On" if on else "Off")]
        if self.video:
            now, some = p.reads()
            self.some = [(None, "Automatic")] + some
            if on and now is not None:
                rows += [("timing", "Timing", page.timing()), ("line", "Line them up with the voices", None)]
            if on and len(some) > 1:
                pick = self._pick()
                rows.append(("which", "Which ones", next((name for k, name in self.some if k == pick), "Automatic")))
        for which, what, all_ in (("tv_sub_size", "Size", page.sub_sizes), ("tv_sub_look", "Look", page.sub_looks)):
            rows.append((which, what, all_.get(su.conf_get(which, ""), next(iter(all_.values())))[0]))
        return rows

    def _picture(self):
        page = self.page
        moved, glow = tvlook.moved(page.n), page.glow_now()
        return [("look", "Look", tvlook.LOOKS[tvlook.look(page.n)][0]), *[("glow", "Backlight", f"{glow}%")] * (glow is not None),
                *((k, what, tvlook.signed(moved[k])) for k, what, _help in tvlook.SLIDERS),
                *[("shape", "Shape", page.fits[su.conf_get("tv_fit", "")][0].split(",")[0])] * page._full(),
                ("whose", "Use this for", "This channel" if tvlook.own(page.n) else "Every channel"), ("normal", "Put the sliders back", None)]

    def _sound(self):
        page = self.page
        return [("music", "Music", tunes.WHICH[tunes.which()]) if self.weather else ("voices", "Voices", tvlook.VOICES[tvlook.voices()][0]),
                *[("track", "Language", next((name for k, name in self.tracks if k == page.player.track), ""))] * (len(self.tracks) > 1),
                *((k, what, tvlook.signed(tvlook.tone(k))) for k, what in tvlook.TONES),
                ("speaker", "Speaker", "Like a TV's own" if su.conf_get("tv_speaker", False) else "All there is"),
                *[("late", "Lip sync", tvlook.said_late(tvlook.late(page.sink)))] * (not self.weather and not self.words)]

    def _set(self):
        page, on = self.page, ("Off", "On")
        return [("light", "The picture lights the room", on[bool(page.light)]), *[("beside", "Next to old shows too", on[bool(su.conf_get("tv_light_full", False))])] * page._full(),
                ("logos", "Channel logo", on[bool(page.logos)]), ("clicks", "Sounds of the set", on[bool(su.conf_get("tv_clicks", True))]),
                *[("rain", "Rain and snow alerts", tvrain.HOW[tvrain.how()])] * weather.on(),
                *[(f"break-{k}", what, tvbreak.HOW[tvbreak.how(k)]) for k, what in (("weather", "Weather warnings"), ("news", "Big stories"))] * page.live.there()]

    def _pick(self):
        p = self.page.player
        return self._going[1] if self._going and self._going[0] == p.path else p.own.get(p.path, {}).get("pick")

    # ------------------------------------------------------------ from one to the other
    def into(self, where):
        """A category. You start on its second row: the first is what you could change from outside. (With the subtitles off, that's the one you want)"""
        self.where, self.rows, self.at, self.bar, self.lost = where, [], 0, False, False
        self.fill()
        self.at = min(1, len(self.rows) - 1) if where != "subs" or self.page._subs() else 0
        if where == "sound":
            self.page.look_where()

    def out(self):
        was, self.where, self.rows, self.bar, self.lost = self.where, "", [], False, False
        self.fill()
        self.at = next(i for i, r in enumerate(self.rows) if r[0] == was)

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
            all_ = [k for k in INTO if not (self.weather or self.words) or k in ("sound", "set")]
            self.into(all_[(all_.index(self.where) + (1 if key == "r1" else -1)) % len(all_)] if self.where else all_[0 if key == "r1" else -1])
        elif key in ("up", "down"):
            self._go(1 if key == "down" else -1)
        elif key in ("left", "right", "open") and not self.lost:
            which = self.rows[self.at][0]
            if key == "open" and not self.where and which in INTO:
                self.into(which)
            elif which in DOES:
                if key == "open" and not self.do(which):
                    return False
            elif which != "set":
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
        if not way and not self.where and self.rows[self.at][0] in INTO:
            self._opened = time.monotonic()
        return self.press("left" if way < 0 else "right" if way else "open")

    def beside(self):
        """A click next to it. False: it closes."""
        was, self.bar = self.bar, False
        return was

    def do(self, which):
        """False: it closes for this. (The page that comes, comes later: this one is still being asked)"""
        if which == "normal":
            tvlook.back_to_normal(self.page.n)
            self.page.glow.forget()
            self.page.repaint()
            return True
        if which == "over":
            self.page.start_over()
        elif which == "keys":
            self.page.show_controls(ASKED)
        elif which == "line":
            self.page.say("LISTENING…")
            self.page.line_up(lambda _said, short: self.page.say(short))
        else:
            self.page.setup()
        return False

    def change(self, which, way):
        page, p = self.page, self.page.player
        which = "music" if self.weather and which == "sound" else FIRST.get(which, which)
        turn = lambda all_, now: all_[((all_.index(now) if now in all_ else 0) + way) % len(all_)]  # noqa: E731
        if which == "subs":
            page.captions(quiet=True)
        elif which == "which":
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

    def say(self):
        _which, what, value = self.rows[self.at]
        ui.announce(self.page.area, f"{what}: {value}" if value else what)

    # ------------------------------------------------------------ what it looks like
    def draw(self, cr, title, about, w):
        yes, no = self.page._labels()[:2]
        which, what, value = self.rows[self.at]
        if self.bar:
            glow = which == "glow"
            far = (self.page.glow_now() or 0) / 100 if glow else (tvlook.moved(self.page.n)[which] + tvlook.MOST) / 2 / tvlook.MOST
            return [(spot, (self.at, way)) for spot, way in tube.slider(cr, what, value, far, 0 if glow else 0.5, [("▲ ▼", "OTHERS"), (no, "MENU")], w)]
        more = not self.where and which in INTO
        keys = [("◀ ▶", "CHANGE")] * (value is not None) + ([(yes, "MORE")] if more else [(yes, "DO IT")] if which in DOES else []) + [(no, "BACK" if self.where else "CLOSE")]
        if self.where:
            title, about = INTO[self.where], self._under(title)
        return tube.menu(cr, title, about, [(what, value, not self.where and which in INTO) for which, what, value in self.rows], self.at, keys, w)

    def _under(self, title):
        """The small line under a category's name."""
        page = self.page
        if self.where == "picture":
            return tvlook.called(page.n) + (f", only on channel {page.n}" if tvlook.own(page.n) else "")
        if self.where == "sound" and self.rows[self.at][0] == "late":
            return f"Kept for {page.sink_name}" if page.sink_name else "Do the lips move too early, or too late?"
        return title

    def hint(self, labels):
        """What the controller does here."""
        yes, no, west, _north = labels
        if self.bar:
            return f"◀ ▶ Change     ▲ ▼ The next slider     {no} Menu     {west} Close"
        ok = "More" if not self.where and self.rows[self.at][0] in INTO else "OK"
        return f"▲ ▼ Choose     ◀ ▶ Change     {yes} {ok}     L1 R1 Next category     {no} {'Back' if self.where else 'Close'}" + f"     {west} Close" * bool(self.where)
