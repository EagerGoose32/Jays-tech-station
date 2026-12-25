"""What does sound over a USB cable, as a card: the Headphones tab shows the headphones, the Sound tab shows everything. Gone
when nothing's plugged in. usbaudio.py knows the rest."""
import time

from gi.repository import GLib, Gtk

import sysutil as su
import ui
import usbaudio as ua
import volume

EVERY = 2          # seconds between looks at what's going over the cable. It's only one small file
TOUCHED = 1.5      # seconds you have the slider to yourself after moving it
MARKS = {"headphones": "headphones", "dongle": "usb", "gamepad": "gamepad-2", "mic": "radio-tower", "sound": "speaker"}
WHAT = {"headphones": "Headphones", "dongle": "Bluetooth dongle", "gamepad": "Controller with a headphone jack", "mic": "Microphone",
        "sound": "Sound device"}


def for_your_head(d):
    return d["kind"] in ("headphones", "dongle") or d["sennheiser"]


class Cable(Gtk.Box):
    """One thing on a cable. Kept while it stays plugged in and does the same job."""

    def __init__(self, box, d, first):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.box, self.d, self.quiet, self.touched = box, d, True, 0
        if not first:
            self.pack_start(Gtk.Separator(margin_top=6, margin_bottom=6), False, False, 0)
        self.now = ui.label("", "dim", "small")
        self.go = ui.button("Send sound here", self._use, "go")
        self.go.set_valign(Gtk.Align.CENTER)
        self.here = ui.label("● Sound goes here", "ok", "small")
        ui.hideable(self.go)
        ui.hideable(self.here)
        about = " · ".join(x for x in (d["maker"], WHAT[d["kind"]], d["best"]) if x)
        names = ui.vbox(ui.label(d["name"], "b"), ui.label(about, "dim", "small", wrap=True), self.now, gap=1)
        top = Gtk.Box(spacing=14)
        top.pack_start(ui.Icon(MARKS[d["kind"]], 24), False, False, 0)
        top.pack_start(names, True, True, 0)
        top.pack_end(self.go, False, False, 0)
        top.pack_end(self.here, False, False, 0)
        self.pack_start(top, False, False, 0)
        self.slider = None
        if box.with_volume and d["sink"]:
            self.slider = ui.slider(d["pct"], 0, 100, 1, self._moved)
            ui.describe(self.slider, f"Volume of {d['name']}")
            self._send = su.Latest(lambda v, s=d["sink"]: volume.set_to(v, s))
            self.pack_start(ui.setting_row("Volume", self.slider), False, False, 0)
        if len(d["jobs"]) > 1:
            hint = "Sound only = its microphone stays out of it. Off = this PC leaves it alone." if d["kind"] != "mic" else None
            self.pack_start(ui.setting_row("Use it for", ui.combo(d["jobs"], d["job"], self._job), hint), False, False, 0)
        if d["kind"] != "mic":
            self.auto = ui.switch(d["id"] in ua.auto(), lambda on: self.quiet or box.set_auto(d, on))
            self.pack_start(ui.setting_row("Send sound here when I plug it in", self.auto,
                                           "Works while Tech Station is open or in the tray."), False, False, 0)
        self.quiet = False
        self.update(d)

    def update(self, d):
        self.d, self.quiet = d, True
        self.go.set_visible(bool(d["sink"]) and not d["here"])
        self.here.set_visible(d["here"])
        if self.slider and time.monotonic() - self.touched > TOUCHED:
            self.slider.set_value(d["pct"])
        if d["kind"] != "mic":  # (it can be on both tabs)
            self.auto.set_active(d["id"] in ua.auto())
        self.quiet = False
        self.look()

    def look(self):
        d = self.d
        rate = ua.playing(d["num"]) if d["sink"] else ""
        text = f"Playing right now at {rate}" if rate else "Quiet right now" if d["sink"] else "Switched off for sound" if d["job"] == "off" else ""
        if self.now.get_text() != text:
            self.now.set_text(text)
        self.now.set_visible(bool(text))

    def _moved(self, v):
        if not self.quiet:
            self.touched = time.monotonic()
            self._send(v)

    def _use(self):
        self.box.send_to(self.d)

    def _job(self, job):
        if not self.quiet and job != self.d["job"]:
            self.box.use_for(self.d, job)


class CableBox:
    def __init__(self, app, title, about, only=lambda _d: True, with_volume=False, changed=lambda _devs: None):
        """changed(devices) is called with what's there whenever that's different, also with nothing."""
        self.app, self.only, self.with_volume, self.changed = app, only, with_volume, changed
        self.devs, self.rows, self.key, self.on = [], {}, None, False
        self._loading = self._again = False
        self._poll = 0
        self.watch = volume.Watcher(self.refresh)
        self.widget, b = ui.card(title, about)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        b.pack_start(self.list, False, False, 0)
        self.extra = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)  # for what the page wants to add
        b.pack_start(self.extra, False, False, 0)
        self.quiet = False
        self.match = ui.switch(ua.following(), self._follow)
        self.match_row = ui.hideable(ui.setting_row(
            "Match the music's sample rate", self.match,
            "CDs and most FLACs are 44.1 kHz, but Linux turns everything into 48. With this on, each song plays the way it was "
            "made if your gear can do it. It changes when nothing else is playing, and counts for every output. If Bluetooth "
            "sound starts acting up, switch it off."))
        b.pack_start(self.match_row, False, False, 0)
        ui.hideable(self.widget)  # last: it shows what's inside by now

    def shown(self):
        self.on = True
        self.watch.start()
        if not self._poll:
            self._poll = GLib.timeout_add_seconds(EVERY, self._tick)
        self.refresh()

    def hidden(self):
        self.on = False
        self.watch.stop()
        if self._poll:
            GLib.source_remove(self._poll)
            self._poll = 0

    def _tick(self):
        for r in self.rows.values():
            r.look()
        self.watch.start()  # (does nothing if it's still going)
        return True

    # ------------------------------------------------------------ what's there
    def refresh(self):
        if self._loading:
            self._again = True
            return
        self._loading = True
        su.background(ua.devices, self._got)

    def _got(self, devs):
        self._loading = False
        if isinstance(devs, Exception):
            print("usb audio:", devs)
            devs = []
        self._show([d for d in devs if self.only(d)])
        if self._again:
            self._again = False
            self.refresh()

    def _show(self, devs):
        was, self.devs = self.devs, devs
        key = [(d["card"], d["sink"], d["job"], d["jobs"], d["best"]) for d in devs]
        if key != self.key:
            self.key = key
            for r in self.rows.values():
                r.destroy()
            self.rows = {d["card"]: Cable(self, d, i == 0) for i, d in enumerate(devs)}
            for r in self.rows.values():
                self.list.pack_start(r, False, False, 0)
                r.show_all()
        for d in devs:
            self.rows[d["card"]].update(d)
        rates = {r for d in devs for r in d["rates"]}
        self.quiet = True
        self.match.set_active(ua.following())
        self.quiet = False
        self.match_row.set_visible(ua.following() or len(rates) > 1)
        self.widget.set_visible(bool(devs) or (ua.following() and not self.with_volume))  # one place to switch it off again
        if devs != was:
            self.changed(devs)

    # ------------------------------------------------------------ changing things
    def _do(self, work, said):
        def done(r):
            wrong = str(r) if isinstance(r, Exception) else r
            self.app.say(wrong or said)
            self.key = None if wrong else self.key  # puts the list back to how it really is
            self.refresh()
        su.background(work, done)

    def send_to(self, d):
        self._do(lambda: volume.send_to(d["sink"]), f"Sound goes to {d['name']} now.")

    def use_for(self, d, job):
        self._do(lambda: ua.use_for(d, job), f"{d['name']}: {dict(d['jobs'])[job].lower()}.")

    def set_auto(self, d, on):
        ua.set_auto(d["id"], on)
        arrivals = getattr(self.app, "arrivals", None)
        if arrivals:
            arrivals.settle()
        self.app.say(f"Sound goes to {d['name']} by itself when you plug it in." if on else f"{d['name']} waits until you pick it.")

    def _follow(self, on):
        if self.quiet or on == ua.following():
            return
        rates = {r for d in self.devs for r in d["rates"]}
        self._do(lambda: ua.follow(on, rates), "Songs play at their own sample rate now." if on else f"Everything plays at {ua.khz(ua.USUAL)} again.")
