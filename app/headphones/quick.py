"""Headphone settings for Home: reads them, changes one at a time, and lets go of the headphones when you're done.
(Most headphones let one app at a time into their settings, so holding on would lock out the one on your phone. And it
shares the radio with your music, so it asks for as little as it can.)
No windows in here. Everything except the drivers' own work runs on the GTK thread."""
from gi.repository import GLib

import sysutil as su
from headphones.base import Trouble
from headphones.link import Line

LET_GO = 20  # seconds after the last thing you did


class Quick:
    def __init__(self, show, let_go=LET_GO):
        self.show, self.let_go = show, let_go  # show() is called whenever there's something new to draw
        self.path, self.cls, self.pc_name = None, None, ""
        self.line = self.link = self.drv = self.busy = None
        self.opening, self.round, self._timer = False, 0, 0
        self.state, self.want, self.trouble = {}, {}, ""
        self._missed = {}    # what you wanted when it didn't work
        self._asked = False  # did you click something, or are we only having a look?

    def use(self, path, cls, pc_name=""):
        """Which headphones. path=None: none of them."""
        if path != self.path:
            self.close()
            self.state, self.trouble, self._missed = {}, "", {}
        self.path, self.cls, self.pc_name = path, cls, pc_name

    def look(self):
        """Is what we show still right? Nobody asked, so if it doesn't work there's no need to say so."""
        self.open(asked=False)

    def open(self, asked=True):
        """Get in and read their settings. Nothing happens if we're already in."""
        self._asked = asked or (self._asked and self.opening)
        self._stay()
        if self.drv or self.opening or not self.path or not self.cls:
            return
        self.opening, self.trouble = True, ""
        self.round += 1
        me, cls, path, pc_name = self.round, self.cls, self.path, self.pc_name
        self.line = line = Line(cls.uuid)
        try:
            line.register()
        except GLib.Error as e:
            return self._failed(e)

        def work():
            link = line.open(path)
            try:
                drv = cls(link)
                drv.pc_name = pc_name
                drv.changed = lambda s: GLib.idle_add(self._news, me, s)
                link.on_close = lambda: GLib.idle_add(self._lost, me)
                link.start()
                return link, drv, drv.glance()
            except Exception:
                link.close()
                raise

        def done(r):
            if me != self.round:  # you left meanwhile
                if not isinstance(r, Exception):
                    r[0].close()
                return
            self.opening = False
            if isinstance(r, Exception):
                return self._failed(r)
            self.link, self.drv, self.state = r
            self._missed = {}
            self.show()
            self._pump()
        su.background(work, done)
        self.show()

    def again(self):
        """Try again, also with what you clicked."""
        self.want = {**self._missed, **self.want}
        self.open()

    def _failed(self, e):
        self._missed = dict(self.want)
        self.close()
        if not self._asked and self.state:  # we still know how they were
            print("headphones:", e)
            return self.show()
        self.trouble = str(e) if isinstance(e, Trouble) else f"Couldn't read their settings: {e}"
        self.show()

    def close(self):
        """Let go. What we last read stays, so Home can go on showing it."""
        self.round += 1
        if self._timer:
            GLib.source_remove(self._timer)
        if self.link:
            self.link.close()
        if self.line:
            self.line.close()
        self.line = self.link = self.drv = self.busy = None
        self.opening, self._timer, self.want = False, 0, {}

    def _stay(self):
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(int(self.let_go * 1000), self._enough)

    def _enough(self):
        self._timer = 0
        if self.busy or self.opening:
            self._stay()
        else:
            self.close()
        return False

    def _lost(self, me):
        if me == self.round:
            self.close()
            self.show()
        return False

    def _news(self, me, s):
        if me == self.round and self.drv:
            self.state = s
            self.show()
        return False

    def change(self, key, value):
        self.want[key] = value
        if self.drv:
            self._stay()
            self._pump()
        else:
            self.open()  # it carries on from there

    def _pump(self):
        """One change at a time. If you move a slider again meanwhile, only its last value is sent."""
        if self.busy or not self.want or not self.drv:
            return
        key = next(iter(self.want))
        value, drv, me = self.want.pop(key), self.drv, self.round
        self.busy = key

        def done(r):
            if me != self.round:
                return
            self.busy = None
            if isinstance(r, Exception):
                self.trouble = str(r) if isinstance(r, Trouble) else f"That didn't work: {r}"
                self.state = getattr(drv, "state", lambda: self.state)()
            else:
                self.trouble, self.state = "", r
            self.show()
            self._pump()
        su.background(lambda: drv.set(key, value), done)
