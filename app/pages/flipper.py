"""Flipper Zero: how it's doing, getting started, and what it's good for."""
import time

from gi.repository import Gtk

import flipper as fz
import sysutil as su
import ui

STEPS = [("on", "Switch it on", "Hold the BACK button for 3 seconds. Frozen some day? Hold LEFT and BACK together for 5 seconds."),
         ("card", "Put a microSD card in", "It keeps nearly everything on there and doesn't come with one. 16 or 32 GB is plenty."),
         ("update", "Update it", "A new one is almost never up to date, and lots of things need the newest firmware. Do it in qFlipper: plug it in "
                                 "and press Update."),
         ("play", "Copy your TV remote", "Infrared → Learn New Remote, then press a button on the real one. The easiest first win.")]
CAN = [("tv", "Infrared", "Be the remote for your TV, AC or lights. Infrared → Universal Remotes knows lots of brands already."),
       ("nfc", "NFC", "Read key cards, tags and bank cards (only their public part). Cheap NFC stickers are fun to write to."),
       ("id-card", "125 kHz RFID", "The older kind of key card, and the microchip in a cat or dog."),
       ("radio-tower", "Sub-GHz", "Hears simple radio remotes, doorbells and weather stations around you."),
       ("keyboard", "Bad USB", "Pretends to be a keyboard and types a script for you. Handy for setting up a PC the same way every time."),
       ("cable", "GPIO", "The pins on top. As a USB-UART bridge it talks to routers and bare boards, great with an ESP32."),
       ("key-round", "U2F", "A real security key for your accounts, like a YubiKey."),
       ("gamepad-2", "Games and apps", "Hundreds of them, in the Flipper phone app or on lab.flipper.net.")]
TROUBLE = {"access": "It's plugged in, but Linux doesn't let programs talk to it yet. That takes one click, and qFlipper needs it too.",
           "busy": "Another program is talking to it. Close that one, then press Look again.",
           "quiet": "It's plugged in but didn't answer. Unlock its screen, or unplug it and plug it back in."}
AGAIN = 60  # seconds between looks at the battery while the page is open


class FlipperPage(ui.Page):
    id = "flipper"
    title = "Flipper Zero"
    icon = "network-wireless"
    poll_ms = 3000

    def __init__(self, app):
        super().__init__(app)
        self.header("Flipper Zero", "A pocket tool for remotes, key cards, tags and radio.")
        self.port, self.info, self.why, self._at, self._busy, self._asked = None, None, "", 0, False, None
        # how it's doing
        box, b = ui.card()
        self.name, self.line = ui.label("", "h1"), ui.label("", "dim", wrap=True)
        top = Gtk.Box(spacing=16)
        top.pack_start(ui.Icon("nfc", 40), False, False, 0)
        text = ui.vbox(self.name, self.line, gap=2)
        text.set_valign(Gtk.Align.CENTER)
        top.pack_start(text, True, True, 0)
        b.pack_start(top, False, False, 0)
        self.facts = ui.hideable(Gtk.Box(spacing=36))
        self.battery, self.firmware, self.card = (ui.label("", "b") for _ in range(3))
        for w, what in ((self.battery, "Battery"), (self.firmware, "Firmware"), (self.card, "microSD card")):
            self.facts.pack_start(ui.vbox(ui.label(what, "dim", "small"), w, gap=1), False, False, 0)
        self.facts.set_margin_top(6)
        for w in self.facts.get_children():
            w.show_all()
        b.pack_start(self.facts, False, False, 0)
        self.allow = ui.hideable(ui.button("Let this PC talk to it", self._allow, "go", tip="Adds the same rule qFlipper's makers use. Asks for your "
                                           "password once"))
        self.again = ui.hideable(ui.button("Look again", lambda: self._look(True)))
        self.open = ui.button("", self._open)
        self.get_tip = ui.label("", "dim", "small", wrap=True)
        row = Gtk.Box(spacing=8)
        for w in (self.allow, self.open, self.again):
            row.pack_start(w, False, False, 0)
        row.set_margin_top(6)
        b.pack_start(row, False, False, 0)
        b.pack_start(self.get_tip, False, False, 0)
        self.body.pack_start(box, False, False, 0)
        # first time
        self.steps, b = ui.card("First time?", "Tick them off as you go.")
        for key, what, how in STEPS:
            c = Gtk.CheckButton(active=key in self._done(), valign=Gtk.Align.START)
            c.connect("toggled", self._tick, key)
            ui.describe(c, what, how)
            b.pack_start(ui.hbox(c, ui.vbox(ui.label(what, "b"), ui.label(how, "dim", "small", wrap=True), gap=1), gap=12), False, False, 3)
        self.body.pack_start(self.steps, False, False, 0)
        # what it can do
        box, b = ui.card("What it can do", "Stick to things that are yours, or ask first.")
        self.tiles = ui.Tiles(gap=24, row_gap=14)
        for icon, what, how in CAN:
            text = ui.vbox(ui.label(what, "b"), ui.label(how, "dim", "small", wrap=True), gap=1)
            pic = ui.Icon(icon, 24)
            pic.set_valign(Gtk.Align.START)
            self.tiles.put(ui.hbox(pic, text, gap=14))
        self.tiles.set_columns(2)
        b.pack_start(self.tiles, False, False, 4)
        b.pack_start(ui.label("Leave car keys and garage remotes alone. Most change their code every time, and playing with a copy can knock the real "
                              "one out of step.", "warnc", "small", wrap=True), False, False, 4)
        self.body.pack_start(box, False, False, 0)
        # further reading
        box, b = ui.card("More")
        row = Gtk.Box(spacing=8)
        for say, url in (("The manual", fz.DOCS), ("Apps and games", "https://lab.flipper.net/apps")):
            row.pack_start(ui.button(say, lambda url=url: self._web(url), tip=url), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.body.pack_start(box, False, False, 0)
        self._show()

    # ------------------------------------------------------------ looking
    def shown(self):
        self._at = 0
        super().shown()

    def refresh(self):
        self._look()

    def _look(self, now=False):
        if self._busy:
            return
        self._busy = True
        old, due = self.port, now or time.time() - self._at > AGAIN

        def work():
            port, mine = fz.find(), fz.app()
            if port is None:
                return port, mine, None, ""
            if port == old and not due:
                return port, mine, self.info, self.why
            if not port:
                return port, mine, None, "quiet"
            if fz.app_open():
                return port, mine, None, "busy"
            if port != old and not su.FAKE:
                time.sleep(1.2)  # just plugged in: it's still waking up
            try:
                return port, mine, fz.look(port), ""
            except fz.Trouble as e:
                return port, mine, None, e.why

        def done(r):
            self._busy = False
            if isinstance(r, Exception):
                return print("flipper:", r)
            port, mine, info, why = r
            if port != old or due:
                self._at = time.time()
            self.port, self.info, self.why, self.qflipper = port, info, why, mine
            self._show()
        su.background(work, done)

    qflipper = None

    def _show(self):
        i, here = self.info, self.port is not None
        self.name.set_text((i and i.get("name") and f"{i['name']} the Flipper") or "Flipper Zero")
        self.line.set_text("Plugged in and happy" if i else TROUBLE.get(self.why, "Plugged in") if here else "Not plugged in. Use a USB cable that also "
                           "carries data: some only charge.")
        self.facts.set_visible(bool(i))
        if i:
            level = i.get("battery")
            self.battery.set_text("?" if level is None else f"{level}%" + (" ⚡" if i.get("charging") else ""))
            self.firmware.set_text(i.get("firmware") or "?")
            self.card.set_text(f"{su.human(i['sd'][1])} free of {su.human(i['sd'][0])}" if i.get("sd") else "None in it")
        self.allow.set_visible(self.why == "access")
        self.again.set_visible(here)
        self.open.set_label("Open qFlipper" if self.qflipper else "Get qFlipper")
        self.get_tip.set_text("" if self.qflipper else "qFlipper is the maker's own program: updates, files, and its screen on yours. On their site, take "
                              "the Linux one. Then right-click the file → Properties → Permissions → allow it to run, and double-click it.")
        self.get_tip.set_visible(not self.qflipper)

    # ------------------------------------------------------------ buttons
    def _allow(self):
        self.status("Letting this PC talk to your Flipper…")

        def done(r):
            ok, msg = r if isinstance(r, tuple) else (False, str(r))
            self.status(msg)
            if ok:
                self._look(True)
        su.background(lambda: (lambda r: (time.sleep(1), r)[1])(su.helper("flipper-access")), done)

    def _open(self):
        if self.qflipper:
            return self.app.page("home").shelf.start(self.qflipper)
        self._web(fz.GET)

    def _web(self, url):
        self.status(f"Opening {url.split('//')[1]} in your browser…")
        su.background(lambda: su.run(["xdg-open", url], timeout=5))

    # ------------------------------------------------------------ first steps
    @staticmethod
    def _done():
        return su.conf_get("flipper_steps") or []

    def _tick(self, c, key):
        su.conf_set("flipper_steps", [k for k in self._done() if k != key] + [key] * c.get_active())
        if len(self._done()) == len(STEPS):
            self.status("All set. Go annoy your TV.")
