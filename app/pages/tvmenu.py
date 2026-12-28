"""The TV's own menu: what you change while you watch, on its own screen. What you only set once is in TV setup (tvsetup.py)."""
import mpvlib
import sysutil as su
import tube
import ui

STEP = 0.1     # seconds the subtitles move at a time. (Hold it, and it goes on)
ASKED = 12     # seconds you see the controls if you ask for them
IDLE = 60      # seconds without a button, and it's gone again
CHANGES = ("subs", "which", "timing", "track", "shape", "sleep")  # these have a value. The others do something



class Menu:
    def __init__(self, page):
        self.page, self.at, self.rows = page, 0, []  # rows: [(which, what it says, its value)]
        self._going = None                           # (file, the subtitles we asked for): opening them takes a moment
        self.fill()

    # ------------------------------------------------------------ what's in it
    def fill(self):
        """As it is now. The next show can start behind it, and then you stay on the same row if it's still there."""
        page, p = self.page, self.page.player
        here = self.rows[self.at][0] if self.rows else ""
        video, on = bool(p and page.mode == "video"), page._subs()
        self.rows = [("subs", "Subtitles", "On" if on else "Off")]
        self.some, self.tracks = [], []
        if video:
            now, some = p.reads()
            self.some = [(None, "Automatic")] + some
            if on and len(some) > 1:
                pick = self._pick()
                self.rows.append(("which", "Which subtitles", next((name for k, name in self.some if k == pick), "Automatic")))
            if on and now is not None:
                self.rows.append(("timing", "Subtitle timing", page.timing()))
                self.rows.append(("line", "Line them up with the voices", None))
            self.tracks = mpvlib.heard_as(p.tracks)
            if len(self.tracks) > 1:
                self.rows.append(("track", "Sound", next((name for k, name in self.tracks if k == p.track), "")))
        if page._full():
            self.rows.append(("shape", "Picture", page.fits[su.conf_get("tv_fit", "")][0].split(",")[0]))
        self.rows.append(("sleep", "Sleep timer", f"{page.sleep} minutes" if page.sleep else "Off"))
        if video:
            self.rows.append(("over", "Start it from the beginning", None))
        self.rows += [("keys", "Show the controls", None), ("setup", "All TV settings…", None)]
        self.at = next((i for i, r in enumerate(self.rows) if r[0] == here), min(self.at, len(self.rows) - 1))

    def _pick(self):
        p = self.page.player
        return self._going[1] if self._going and self._going[0] == p.path else p.own.get(p.path, {}).get("pick")

    # ------------------------------------------------------------ what you press
    def press(self, key):
        """A button. False: the menu closes."""
        if key in ("back", "west", "menu"):
            return False
        if key in ("up", "down"):
            self.at = (self.at + (1 if key == "down" else -1)) % len(self.rows)
        elif key in ("left", "right", "open"):
            which = self.rows[self.at][0]
            if which in CHANGES:
                self.change(which, -1 if key == "left" else 1)
            elif key == "open":
                return self.do(which)
        self.fill()
        self.say()
        return True

    def click(self, row, way):
        self.at = min(row, len(self.rows) - 1)
        return self.press("left" if way < 0 else "right" if self.rows[self.at][0] in CHANGES else "open")

    def do(self, which):
        """It closes for these. (Their page comes later: this one is still being asked)"""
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
        if which == "subs":
            page.captions(quiet=True)
        elif which == "which":
            keys = [k for k, _name in self.some]
            pick, file = self._pick(), p.path
            to = keys[((keys.index(pick) if pick in keys else 0) + way) % len(keys)]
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
        elif which == "track":
            ids = [k for k, _name in self.tracks]
            page.hear(ids[((ids.index(p.track) if p.track in ids else 0) + way) % len(ids)])
        elif which == "shape":
            all_ = list(page.fits)
            page.fit(all_[(all_.index(su.conf_get("tv_fit", "")) + way) % len(all_)])
        elif which == "sleep":
            page.sleepy(way)

    def say(self):
        _which, what, value = self.rows[self.at]
        ui.announce(self.page.area, f"{what}: {value}" if value else what)

    # ------------------------------------------------------------ what it looks like
    def draw(self, cr, title, about, w):
        yes, no = self.page._labels()[:2]
        change = self.rows[self.at][2] is not None
        return tube.menu(cr, title, about, [(what, value) for _which, what, value in self.rows], self.at,
                         [("◀ ▶", "CHANGE") if change else (yes, "DO IT"), (no, "CLOSE")], w)
