"""Headphones, a tab of the Audio page: noise control, equalizer, multipoint, wearing and call settings for headphones
that have a driver (see docs/headphone-drivers.md), their firmware version, finding them when they're lost, and the ones on a
USB cable (cablebox.py)."""
import os
import time

from gi.repository import GLib, Gtk

import btdev as bt
import headphones as hp
import sysutil as su
import ui
import usbaudio as ua
import volume
from headphones import finder
from headphones.base import Trouble
from headphones.link import Line
from pages.audio import pj
from pages.cablebox import CableBox, for_your_head

DOCS_URL = "https://github.com/EagerGoose32/Jays-tech-station/blob/main/docs/headphone-drivers.md"
SETTLE = 220      # ms: a slider sends its value once you stop moving it
FIND_FOR = 180    # seconds
# from the ACCENTUM Plus manual (cdn.sennheiser-hearing.com), said in our own words
WAYS = (("bluetooth", "Bluetooth", "Everything on this page works: noise control, equalizer, multipoint. The sound is squeezed to fit."),
        ("usb", "USB-C cable", "Sound that isn't squeezed, the microphone, and charging, all at once. Settings still travel over "
                               "Bluetooth, so pick your noise mode before you plug in. Sennheiser says to disconnect Bluetooth first."),
        ("cable", "Audio cable (the small round plug)", "Switches their Bluetooth off, so nothing can be changed from here and their "
                                                        "buttons do nothing. Noise cancelling works as long as they have charge."))


class Row:
    """One setting on the page. show(value) puts a value in without sending it back to the headphones."""

    def __init__(self, page, c, driver):
        self.page, self.c, self.quiet, self.timer = page, c, False, 0
        if c.kind == "switch":
            self.w = ui.switch(False, self._now)
        elif c.kind == "choice":
            self.w = ui.combo(c.options, None, lambda v: self._now(next((o for o, _t in c.options if str(o) == v), None)))
        elif c.kind == "level":
            self.w = ui.slider(c.lo, c.lo, c.hi, 1, lambda v: self._soon(int(v)))
        elif c.kind == "buttons":
            self.w = Gtk.Box()
            ui.cls(self.w, "linked")
            self.btns = {}
            for o, t in c.options:
                b = self.btns[o] = Gtk.ToggleButton(label=t)
                b.connect("toggled", self._picked, o)
                self.w.pack_start(b, False, False, 0)
        if c.kind == "eq":
            self.eq = Equalizer(self, driver)
            self.widget = self.eq.box
        else:
            self.widget = ui.setting_row(c.label, self.w, c.hint or None)

    def _picked(self, b, o):
        if self.quiet:
            return
        if b.get_active():
            self.show(o)
            self._now(o)
        else:
            self.show(o)  # pressing the one that's on keeps it on

    def _now(self, v):
        if not self.quiet and v is not None:
            self.page.change(self.c.key, v)

    def _soon(self, v):
        if self.quiet:
            return
        if self.timer:
            GLib.source_remove(self.timer)

        def go():
            self.timer = 0
            self._now(v)
            return False
        self.timer = GLib.timeout_add(SETTLE, go)

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def show(self, v, without=()):
        self.quiet = True
        k = self.c.kind
        if k == "switch":
            self.w.set_active(bool(v))
        elif k == "level":
            self.w.set_value(v)
        elif k == "choice":
            if not self.w.set_active_id(str(v)):  # something only the phone app offers
                self.w.append(str(v), "Set by the phone app")
                self.w.set_active_id(str(v))
        elif k == "buttons":
            for o, b in self.btns.items():
                b.set_active(o == v)
                b.set_no_show_all(o in without)
                b.set_visible(o not in without)
        elif k == "eq":
            self.eq.show(v)
        self.quiet = False


class Equalizer:
    """Sliders, ready-made presets, and your own."""

    def __init__(self, row, driver):
        self.row, self.driver, self.sliders, self.range = row, driver, [], None
        self.grid = Gtk.Box(spacing=18, halign=Gtk.Align.START)
        self.pick = ui.combo([], None, self._load)
        self.drop = ui.button("Delete", self._delete, tip="Delete this preset of yours")
        self.box = ui.vbox(ui.setting_row(row.c.label, ui.hbox(self.pick, ui.button("Save as…", self._save), ui.hideable(self.drop)),
                                          row.c.hint), self.grid)

    def presets(self):
        mine = {n: tuple(g) for n, g in (su.conf_get("headphones_eq", {}) or {}).items()}
        return {**self.driver.eq_presets, **mine}, mine

    def gains(self):
        return [round(s.get_value(), 1) for s in self.sliders]

    def show(self, eq):
        g, rng = eq["gains"], (eq["min"], eq["max"], len(eq["gains"]))
        if rng != self.range:
            self.range = rng
            for c in self.grid.get_children():
                self.grid.remove(c)
            names = self.driver.eq_bands if len(self.driver.eq_bands) == len(g) else [f"Band {i + 1}" for i in range(len(g))]
            self.sliders = []
            for n in names:
                s = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, rng[0], rng[1], 0.5)
                s.set_inverted(True)  # up is louder
                s.set_digits(1)
                s.set_size_request(64, 150)
                s.add_mark(0, Gtk.PositionType.RIGHT, None)
                s.connect("format-value", lambda _s, v: f"{v:+.1f}" if v else "0")
                s.set_tooltip_text(f"{n}, in dB")
                ui.no_wheel(s)
                s.connect("value-changed", lambda _s: self._moved())
                self.sliders.append(s)
                self.grid.pack_start(ui.vbox(s, ui.label(n, "dim", "small", x=0.5), gap=4), False, False, 0)
            self.grid.show_all()
        for s, v in zip(self.sliders, g):
            s.set_value(v)
        self._name(g)

    def _name(self, g):
        """Show which preset this is, if it's one."""
        every, mine = self.presets()
        now = next((n for n, p in every.items() if len(p) == len(g) and all(abs(a - b) < 0.06 for a, b in zip(p, g))), "")
        was, self.row.quiet = self.row.quiet, True
        self.pick.remove_all()
        for n, p in every.items():
            if len(p) == len(g):
                self.pick.append(n, n)
        if not now:
            self.pick.append("", "Custom")
        self.pick.set_active_id(now)
        self.drop.set_visible(now in mine)
        self.row.quiet = was

    def _moved(self):
        if not self.row.quiet:
            self._name(self.gains())
            self.row._soon(self.gains())

    def _load(self, name):
        p = self.presets()[0].get(name)
        if self.row.quiet or not p:
            return
        self.row.quiet = True
        for s, v in zip(self.sliders, p):
            s.set_value(v)
        self.drop.set_visible(name in self.presets()[1])
        self.row.quiet = False
        self.row._now(self.gains())

    def _save(self):
        name = ask_name(self.row.page.app.win)
        if not name:
            return
        if name in self.driver.eq_presets:
            return self.row.page.status(f"'{name}' is a built-in preset. Pick another name.")
        su.conf_set("headphones_eq", {**(su.conf_get("headphones_eq", {}) or {}), name: self.gains()})
        self._name(self.gains())
        self.row.page.status(f"Saved '{name}'.")

    def _delete(self):
        name = self.pick.get_active_id()
        su.conf_set("headphones_eq", {n: g for n, g in (su.conf_get("headphones_eq", {}) or {}).items() if n != name})
        self._name(self.gains())
        self.row.page.status(f"Deleted '{name}'. The sound stays as it is.")


def ask_name(win):
    d = Gtk.Dialog(title="Save equalizer preset", transient_for=win, modal=True)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ui.cls(d.add_button("Save", Gtk.ResponseType.OK), "go")
    e = Gtk.Entry(placeholder_text="e.g. Metal, Podcasts, Bus")
    e.set_max_length(40)
    e.set_activates_default(True)
    d.set_default_response(Gtk.ResponseType.OK)
    d.get_content_area().set_border_width(12)
    d.get_content_area().add(e)
    d.show_all()
    r, name = d.run(), e.get_text().strip()
    d.destroy()
    return name if r == Gtk.ResponseType.OK else ""


class HeadphonesPage(ui.Page):
    id = "headphones"
    title = "Headphones"
    icon = "audio-headphones"

    def __init__(self, app):
        super().__init__(app)
        self.objs, self.found, self.path, self.d = {}, [], None, {}
        self.line = self.link = self.drv = None
        self.opening = self.on = self._loading = False
        self.failed = None                 # the headphones that wouldn't open: not tried again until you say so
        self.round = 0                     # goes up whenever a line opens or closes, so late answers are ignored
        self.state, self.rows, self.want, self.busy, self.built = {}, {}, {}, None, None
        self.finding, self.heard, self._due, self.dev_busy = 0, [], 0, ""
        self.dev_box, self.fw_was, self._which_key, self._filling = None, "", None, False
        self.parts, self.cls, self.searching, self.find_end = [], None, None, 0
        self.watch = bt.Watcher(self._changed)
        self.header("Headphones", "Noise control, equalizer, multipoint and the rest of what the phone app does, from here.")

        c, b = ui.card()
        self.which = ui.combo([], None, self._choose)
        self.name = ui.label("Looking…", "h")
        self.sub = ui.label("", "dim", "small", wrap=True)
        self.bat_l = ui.label("", "b")
        self.bat = ui.cls(ui.level(0), "bat")
        self.bat.set_size_request(80, 10)
        self.bat.set_valign(Gtk.Align.CENTER)
        self.bat_box = ui.hideable(ui.hbox(self.bat, self.bat_l))
        self.go = ui.hideable(ui.button("Connect", self._connect, "go"))
        self.go.set_valign(Gtk.Align.CENTER)
        top = Gtk.Box(spacing=14)
        top.pack_start(ui.label("🎧", "big"), False, False, 0)
        names = ui.vbox(self.name, self.sub, gap=2)
        names.set_valign(Gtk.Align.CENTER)
        top.pack_start(names, True, True, 0)
        top.pack_start(self.bat_box, False, False, 0)
        top.pack_start(self.go, False, False, 0)
        b.pack_start(top, False, False, 0)
        self.which_row = ui.hideable(ui.setting_row("Show", self.which))
        b.pack_start(self.which_row, False, False, 0)
        self.note = ui.hideable(ui.label("", "warnc", "small", wrap=True))
        b.pack_start(self.note, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        self.wired, self.wired_with = [], None  # what's on a USB cable, and which of those is also the one above
        self.cable = CableBox(app, "On a USB cable", "Plug in headphones, a dongle or a DAC and it shows up here.", for_your_head,
                              True, self._cable_changed)
        self.both = ui.label("", "note", wrap=True)
        self.drop = ui.button("Disconnect Bluetooth", self._drop_bluetooth, tip="The sound stays on the cable")
        self.both_row = ui.hideable(ui.vbox(self.both, ui.hbox(self.drop)))
        self.cable.extra.pack_start(self.both_row, False, False, 0)
        self.body.pack_start(self.cable.widget, False, False, 0)

        self.area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)  # what the driver offers
        self.body.pack_start(self.area, False, False, 0)
        self.find_card = ui.hideable(self._find_card())
        self.body.pack_start(self.find_card, False, False, 0)
        self.ways = ui.hideable(self._ways_card())
        self.body.pack_start(self.ways, False, False, 0)

        c, b = ui.card("Headphone drivers", "Each maker has its own language, so extras need a driver. Without one, volume, "
                                            "codec and Find them still work.")
        self.has = ui.label("", "small", wrap=True)
        b.pack_start(self.has, False, False, 0)
        b.pack_start(ui.hbox(ui.button("Look again", self._again), ui.button("Open my drivers folder", self._folder),
                             ui.button("How to add headphones", lambda: su.run(["xdg-open", DOCS_URL], timeout=3))),
                     False, False, 0)
        self.body.pack_start(c, False, False, 0)
        GLib.timeout_add_seconds(60, self._minute)

    # ================================================================ which headphones
    def shown(self):
        self.on = True
        self.failed = None
        try:
            self.watch.start()
        except GLib.Error as e:
            print("headphones watch:", e)
        self.cable.shown()
        super().shown()

    def hidden(self):
        super().hidden()
        self.on = False
        self.watch.stop()
        self.cable.hidden()
        self._stop_finding()
        self._close()  # lets the phone app in

    def shutdown(self):
        self.hidden()

    def _changed(self):
        if not self._due:
            self._due = GLib.timeout_add(500, self._settled)

    def _settled(self):
        self._due = 0
        if self.on:
            self.refresh()
        return False

    def refresh(self):
        if self._loading:
            return
        self._loading = True
        su.background(bt.objects, self._got)

    def _again(self):
        hp.reload()
        self._close()
        self.failed = None
        self.refresh()

    def _got(self, objs):
        self._loading = False
        if isinstance(objs, Exception):
            self.path, self.d, self.found = None, {}, []
            self._cable_shows()
            self.name.set_text("Bluetooth isn't available")
            return self.sub.set_text(bt.explain(objs))
        self.objs, self.found = objs, hp.paired(objs)
        want = su.conf_get("headphones_pick")
        row = next((r for r in self.found if r[1].get("Address") == want), None)
        if not row or (not row[1].get("Connected") and self.found[0][1].get("Connected")):
            row = self.found[0] if self.found else None
        self._drivers_text()
        if not row:
            self._close()
            self.path, self.d = None, {}
            self._cable_shows()
            for w in (self.go, self.bat_box, self.which_row, self.find_card):
                w.set_visible(False)
            return
        if row[0] != self.path:
            self._close()
            self._stop_finding()
            self.failed = None
        self.path, self.d = row[0], row[1]
        self.parts, self.cls = row[2], row[3]
        self._fill_which()
        if not self.d.get("Connected"):
            self._close()
            self.failed = None
        elif self.cls and self.on and not self.drv and not self.opening and self.failed != self.path:
            self._open()
        self._show_top()
        self.find_card.set_visible(True)
        self._show_seen()

    def _fill_which(self):
        key = [(r[1].get("Address"), bt.name_of(r[1])) for r in self.found]
        self._filling = True
        if key != self._which_key:
            self._which_key = key
            self.which.remove_all()
            for mac, n in key:
                self.which.append(mac, n)
        self.which.set_active_id(self.d.get("Address"))
        self._filling = False
        self.which_row.set_visible(len(key) > 1)

    def _choose(self, mac):
        if not self._filling:
            su.conf_set("headphones_pick", mac)
            self._got(self.objs)

    def _drivers_text(self):
        lines = [f"• {cls.name} ({src}). {cls.notes}" for cls, src in hp.drivers()]
        lines += [f"• {bt.name_of(r[1])}: no driver yet" for r in self.found if not r[3]]
        self.has.set_text("\n".join(lines))

    def _folder(self):
        os.makedirs(hp.USER_DIR, exist_ok=True)
        su.run(["xdg-open", hp.USER_DIR], timeout=3)

    def _say(self, text):
        self.note.set_text(text)
        self.note.set_visible(bool(text))

    # ================================================================ the ones on a cable
    def _cable_changed(self, devs):
        self.wired = devs
        self._cable_shows()
        if self.d:
            self._show_top()

    def _cable_shows(self):
        """Everything that depends on both the cable and Bluetooth."""
        self.wired_with = next((w for w in self.wired if self.d and ua.same(w, self.d)), None)
        both = bool(self.wired_with and self.d.get("Connected"))
        self.both.set_text("These are on the cable and on Bluetooth at the same time. If the sound cuts out or comes from the wrong "
                           "side, disconnect Bluetooth. Changing noise control or the equalizer needs it back.")
        self.both_row.set_visible(both)
        self.ways.set_visible(any(w["sennheiser"] and w["kind"] == "headphones" for w in self.wired) or
                              any(r[3] and "sennheiser" in r[3].name.lower() for r in self.found))
        if not self.d:
            on = next((w for w in self.wired if w["kind"] == "headphones"), None)
            self.name.set_text(on["name"] if on else "No headphones paired yet")
            self.sub.set_text("On a USB cable. For noise control and the equalizer, also pair them on the Bluetooth page (under Wireless)."
                              if on else "Pair them on the Bluetooth page (under Wireless), or plug them in with a USB cable.")

    def _drop_bluetooth(self):
        path, name = self.path, bt.name_of(self.d)
        sink = self.wired_with["sink"] if self.wired_with else ""
        self.drop.set_sensitive(False)
        self._close()  # so they aren't told to stay

        def work():
            if sink:
                volume.send_to(sink)  # first, so the music doesn't stop or jump to the speakers
            bt.disconnect(path)

        def done(r):
            self.drop.set_sensitive(True)
            self.status(f"{name}: {bt.explain(r)}" if isinstance(r, Exception) else f"{name}: only on the cable now.")
            self.refresh()
            self.cable.refresh()
        su.background(work, done)

    @staticmethod
    def _ways_card():
        c, b = ui.card("Sennheiser: which connection for what", "From the ACCENTUM Plus manual. Other models are much the same.")
        for icon, name, text in WAYS:
            row = Gtk.Box(spacing=14)
            mark = ui.Icon(icon, 20)
            mark.set_valign(Gtk.Align.START)
            row.pack_start(mark, False, False, 0)
            row.pack_start(ui.vbox(ui.label(name, "b"), ui.label(text, "dim", "small", wrap=True), gap=1), True, True, 0)
            b.pack_start(row, False, False, 0)
        return c

    def _show_top(self):
        d, s = self.d, self.state
        self._cable_shows()
        on = bool(d.get("Connected"))
        self.name.set_text(bt.name_of(d))
        bits = ["Connected" if on else "Not connected"]
        if self.wired_with:
            bits = ["On Bluetooth and the USB cable" if on else "On the USB cable, not on Bluetooth"]
        if self.opening:
            bits.append("reading their settings…")
        if "worn" in s:
            bits.append("on your head" if s["worn"] else "not being worn")
        if s.get("codec"):
            bits.append(s["codec"])
        if on and not self.cls:
            bits.append("no driver for these yet, so only Find them works here")
        self.sub.set_text(" · ".join(bits))
        pct = s.get("battery", self.parts[0][1] if self.parts else None)
        if pct is not None:
            self.bat.set_value(pct / 100)
            ctx = self.bat.get_style_context()
            (ctx.add_class if pct <= 20 else ctx.remove_class)("lowbat")
            self.bat_l.set_text(f"{pct}%" + (" ⚡" if s.get("charging") else ""))
        self.bat_box.set_visible(on and pct is not None)
        self.go.set_label("Connect" if not on else "Try again")
        self.go.set_visible(not on or self.failed == self.path)

    def _connect(self):
        if self.d.get("Connected"):
            self.failed = None
            self._say("")
            return self.refresh()
        path, name = self.path, bt.name_of(self.d)
        self.go.set_sensitive(False)
        self.status(f"Connecting to {name}…")

        def done(r):
            self.go.set_sensitive(True)
            why = bt.explain(r) if isinstance(r, Exception) else ""
            self._say(why)
            self.status(why or f"{name} connected.")
            self.refresh()
        su.background(lambda: bt.connect(path), done)

    # ================================================================ the line to their settings
    def _open(self):
        self.opening = True
        self.round += 1
        me, cls, path = self.round, self.cls, self.path
        self.line = line = Line(cls.uuid)
        adapter = self.objs.get(bt.adapter_of(path), {}).get(bt.ADAPTER, {})
        try:
            line.register()
        except GLib.Error as e:
            self.opening, self.failed = False, path
            return self._say(bt.explain(e))
        self._say("")

        def work():
            link = line.open(path)
            try:
                drv = cls(link)
                drv.pc_name = adapter.get("Alias") or adapter.get("Name") or ""
                drv.changed = lambda s: GLib.idle_add(self._news, me, s)
                link.on_close = lambda: GLib.idle_add(self._lost, me)
                link.start()
                return link, drv, drv.read()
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
                self._close()
                self.failed = path
                self._say(str(r) if isinstance(r, Trouble) else f"Couldn't read their settings: {r}")
            else:
                self.link, self.drv, self.state = r
                self._note_firmware()
                self._show_state()
            self._show_top()
        su.background(work, done)

    def _close(self):
        self.round += 1
        self.opening = False
        if self.link:
            self.link.close()
        if self.line:
            self.line.close()
        for r in self.rows.values():
            r.stop()
        self.line = self.link = self.drv = self.busy = self.built = None
        self.state, self.rows, self.want, self.dev_busy, self.dev_box = {}, {}, {}, "", None
        for c in self.area.get_children():
            self.area.remove(c)

    def _lost(self, me):
        if me == self.round:
            self._close()
            self._changed()
        return False

    def _news(self, me, s):
        if me == self.round and self.drv:
            self.state = s
            self._show_state()
            self._show_top()
        return False

    # ================================================================ their settings
    def _show_state(self):
        s = self.state
        here = [c for c in self.drv.controls if c.key in s]
        key = ([c.key for c in here], "devices" in s)
        if key != self.built:
            self.built = key
            self._build(here)
        for k, row in self.rows.items():
            if k in s and k not in self.want and k != self.busy and not row.timer:
                row.show(s[k], s.get(k + "_without", ()))
            if row.c.only:
                row.widget.set_visible(s.get(row.c.only[0]) == row.c.only[1])
        self._show_devices()

    def _build(self, controls):
        for c in self.area.get_children():
            self.area.remove(c)
        self.rows, cards = {}, {}
        self.dev_box = None
        for i, c in enumerate(controls):
            if c.section not in cards:
                if len(cards) == 1:
                    self._devices_card()  # second: it's the one people look for
                card, cards[c.section] = ui.card(c.section)
                self.area.pack_start(card, False, False, 0)
            row = self.rows[c.key] = Row(self, c, self.drv)
            if c.only:
                ui.hideable(row.widget)
            cards[c.section].pack_start(row.widget, False, False, 0)
        if len(cards) < 2:
            self._devices_card()
        self.area.pack_start(self._firmware_card(), False, False, 0)
        self.area.show_all()

    def change(self, key, value):
        self.want[key] = value
        self._pump()

    def _pump(self):
        """One change at a time. If you move a slider again meanwhile, only its last value is sent."""
        if self.busy or self.dev_busy or not self.want or not self.drv:
            return
        key = next(iter(self.want))
        value, drv, me = self.want.pop(key), self.drv, self.round
        self.busy = key

        def done(r):
            if me != self.round:
                return
            self.busy = None
            if isinstance(r, Exception):
                why = str(r) if isinstance(r, Trouble) else f"That didn't work: {r}"
                self._say(why)
                self.status(why)
                self.state = getattr(drv, "state", lambda: self.state)()
            else:
                self._say("")
                self.state = r
            self._show_state()
            self._show_top()
            self._pump()
        su.background(lambda: drv.set(key, value), done)

    # ================================================================ multipoint
    def _devices_card(self):
        if "devices" not in self.state or self.dev_box:
            return
        c, b = ui.card("Connected devices (multipoint)")
        self.dev_sub = ui.label("", "dim", "small", wrap=True)
        self.dev_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        b.pack_start(self.dev_sub, False, False, 0)
        b.pack_start(self.dev_box, False, False, 0)
        b.pack_start(ui.label("To add a new one, put the headphones in pairing mode and pick them in its Bluetooth settings.",
                              "dim", "small", wrap=True), False, False, 0)
        self._dev_key = None
        self.area.pack_start(c, False, False, 0)

    def _show_devices(self):
        if not self.dev_box or "devices" not in self.state:
            return
        devs, most = self.state["devices"], self.state["devices_max"]
        key = (repr(devs), most, self.dev_busy)
        if key == self._dev_key:
            return
        self._dev_key = key
        n = sum(d["on"] for d in devs)
        self.dev_sub.set_text(f"{n} of {most} connections in use. They remember {len(devs)} device{'s' * (len(devs) != 1)} and can "
                              f"be connected to {most} at once, so you can hear your phone ring while you're on the PC.")
        for ch in self.dev_box.get_children():
            self.dev_box.remove(ch)
        for d in sorted(devs, key=lambda d: (not d["here"], not d["on"], d["place"])):
            row = Gtk.Box(spacing=12)
            state = ui.label("● Connected" if d["on"] else "○ Not connected", "ok" if d["on"] else "dim", "small")
            row.pack_start(ui.vbox(ui.label(d["name"] + (" (this PC)" if d["here"] else ""), "b"), state, gap=0), True, True, 0)
            if not d["here"]:
                word = self.dev_busy if self.dev_busy.startswith(d["name"]) else ""
                b = ui.button(word.rsplit("|", 1)[-1] if word else "Disconnect" if d["on"] else "Connect",
                              lambda d=d: self._drop_device(d) if d["on"] else self._add_device(d), *([] if d["on"] else ["go"]))
                b.set_size_request(120, -1)
                b.set_valign(Gtk.Align.CENTER)
                b.set_sensitive(not self.dev_busy)
                row.pack_start(b, False, False, 0)
            self.dev_box.pack_start(row, False, False, 0)
        self.dev_box.show_all()

    def _version(self):
        return f"{self.state.get('model', '')}|{self.state.get('firmware', '')}"

    def _sure(self, d):
        """On some firmware 'disconnect' also forgets the device. We find out the first time, and remember."""
        forgets = (su.conf_get("headphones_forget", {}) or {}).get(self._version())
        if forgets is False:
            return True
        text = ("With this firmware the headphones also forget it, so you'd have to pair it again to use it."
                if forgets else "On some Sennheiser firmware this also makes the headphones forget the device, and you'd have to "
                                "pair it again. Nobody has written down which kind yours is. Tech Station checks afterwards and "
                                "remembers, so it only asks once if it's fine. To be safe, switch off Bluetooth on the other "
                                "device instead.")
        return ui.confirm(self.app.win, f"Disconnect {d['name']}?", text, ok="Disconnect", danger=True)

    def _drop_device(self, d):
        if self._sure(d):
            self._device_job(d, "Disconnecting…", lambda drv: self._drop_work(drv, d))

    @staticmethod
    def _drop_work(drv, d):
        s, kept = drv.disconnect_device(d)
        return s, kept, f"{d['name']} disconnected." if kept is not False else \
            f"{d['name']} disconnected, and this firmware made the headphones forget it. Pair it again to use it."

    def _add_device(self, d):
        on = [x for x in self.state["devices"] if x["on"]]
        if len(on) < self.state["devices_max"]:
            return self._device_job(d, "Connecting…", lambda drv: (drv.connect_device(d), None, f"{d['name']} connected."))
        others = [x for x in on if not x["here"]]
        if not others:
            return self._say("Every connection is in use. Disconnect one first.")
        old = others[0]
        if not ui.confirm(self.app.win, f"Swap {old['name']} for {d['name']}?",
                          f"They're already connected to {len(on)} devices, which is the most they can do.", ok="Swap"):
            return
        if not self._sure(old):
            return

        def work(drv):
            _s, kept, _t = self._drop_work(drv, old)
            try:
                return drv.connect_device(d), kept, f"{d['name']} connected instead of {old['name']}."
            except Trouble as e:
                return drv.state(), kept, f"{old['name']} disconnected, but: {e}"
        self._device_job(d, "Swapping…", work)

    def _device_job(self, d, word, work):
        if self.busy or self.dev_busy or not self.drv:
            return self.status("One moment, still busy with the last change.")
        drv, me, version = self.drv, self.round, self._version()
        self.dev_busy = f"{d['name']}|{word}"
        self._say("")
        self._show_devices()

        def done(r):
            if me != self.round:
                return
            self.dev_busy = ""
            if isinstance(r, Exception):
                self._say(str(r) if isinstance(r, Trouble) else f"That didn't work: {r}")
                self.state = getattr(drv, "state", lambda: self.state)()
            else:
                self.state, kept, text = r
                if kept is not None:
                    su.conf_set("headphones_forget", {**(su.conf_get("headphones_forget", {}) or {}), version: not kept})
                self.status(text)
                self._say(text if kept is False or " but: " in text else "")
            self._show_state()
            self._pump()
        su.background(lambda: work(drv), done)

    # ================================================================ firmware
    def _note_firmware(self):
        """Remember the version, so the page can say when an update went through."""
        v, mac = self.state.get("firmware"), self.d.get("Address")
        self.fw_was = ""
        if not v or not mac:
            return
        every = dict(su.conf_get("headphones_firmware", {}) or {})
        old = every.get(mac) or {}
        if old.get("now") != v:
            every[mac] = old = {"now": v, "was": old.get("now", ""), "t": int(time.time())}
            su.conf_set("headphones_firmware", every)
        if old.get("was"):
            self.fw_was = f"Was {old['was']} until {time.strftime('%-d %B %Y', time.localtime(old['t']))}."

    def _firmware_card(self):
        c, b = ui.card("Firmware")
        v = self.state.get("firmware")
        b.pack_start(ui.label(f"Version {v}" if v else "They don't say which version they have.", "b", sel=True), False, False, 0)
        if self.fw_was:
            b.pack_start(ui.label(self.fw_was, "small", "ok"), False, False, 0)
        b.pack_start(ui.label(self.drv.firmware_help or "Update them with the maker's own app.", "dim", "small", wrap=True),
                     False, False, 0)
        links = [ui.button(t, lambda u=u: su.run(["xdg-open", u], timeout=3)) for t, u in self.drv.firmware_links]
        if links:
            b.pack_start(ui.hbox(*links), False, False, 0)
        return c

    # ================================================================ finding them
    def _find_card(self):
        c, b = ui.card("Find them", "They don't have GPS, so this goes by Bluetooth signal: walk around with the laptop and "
                                    "follow it. They have to be on.")
        self.find_btn = ui.button("Start looking", self._find, "go")
        self.beep_btn = ui.button("Play a sound", self._beep, tip="Three loud chirps through the headphones")
        self.near = ui.label("", "h")
        self.near_bar = ui.level(0)
        self.near_bar.set_valign(Gtk.Align.CENTER)
        self.near_box = ui.hideable(ui.hbox(self.near_bar, self.near, gap=12))
        b.pack_start(ui.hbox(self.find_btn, self.beep_btn), False, False, 0)
        b.pack_start(self.near_box, False, False, 0)
        self.seen_sw = ui.switch(finder.remembering(), self._remember)
        b.pack_start(ui.setting_row("Remember where I last used them", self.seen_sw,
                                    "Notes the time and Wi-Fi name while they're connected to this PC, and the spot if you've "
                                    "logged that Wi-Fi in Wardriving. Stays on this PC. Switching it off deletes it."),
                     False, False, 0)
        self.seen_l = ui.label("", wrap=True)
        self.seen_map = ui.hideable(ui.button("Show on the map", self._map))
        b.pack_start(ui.hbox(self.seen_l, self.seen_map, gap=12), False, False, 0)
        return c

    def _find(self):
        if self.finding:
            return self._stop_finding()
        self.heard, self.find_end = [], time.time() + FIND_FOR
        self.find_btn.set_label("Stop")
        self.near.set_text("Listening…")
        self.near_box.set_visible(True)
        self.searching = None
        if not self.d.get("Connected"):
            self.searching = adapter = bt.adapter_of(self.path)
            su.background(lambda: bt.search(adapter, True), lambda r: isinstance(r, Exception) and self._say(bt.explain(r)))
        self.finding = GLib.timeout_add(1000, self._listen)

    def _stop_finding(self):
        if not self.finding:
            return
        GLib.source_remove(self.finding)
        self.finding = 0
        self.find_btn.set_label("Start looking")
        self.near_box.set_visible(False)
        if self.searching:
            adapter = self.searching
            su.background(lambda: bt.search(adapter, False))

    def _listen(self):
        if time.time() > self.find_end:
            self._stop_finding()
            return False
        path, d = self.path, dict(self.d)

        def work():
            if not d.get("Connected"):
                d.update(bt.objects().get(path, {}).get(bt.DEV, {}))
            return finder.signal(path, d)

        def done(v):
            if not self.finding:
                return
            if isinstance(v, Exception) or v is None:
                self.near_bar.set_value(0)
                return self.near.set_text("Can't hear them. They may be off, in their case, or out of range.")
            self.heard = (self.heard + [v])[-6:]
            f, words = finder.closeness(sum(self.heard[-3:]) / len(self.heard[-3:]))
            t = finder.trend(self.heard)
            self.near_bar.set_value(f)
            self.near.set_text(words + (f", getting {t} {'🔥' if t == 'warmer' else '🧊'}" if t else ""))
        su.background(work, done)
        return True

    def _beep(self):
        if not self.d.get("Connected"):
            return self._say("They have to be connected to this PC to play a sound.")
        if self.state.get("worn"):
            return self._say("Something's on your head 😄 The headphones say you're wearing them, and this is loud.")
        if "worn" not in self.state and not ui.confirm(self.app.win, "Play a loud sound?", "Make sure nobody is wearing them: it "
                                                                                          "plays at full volume.", ok="Play"):
            return
        mac = self.d.get("Address", "")

        def work():
            sink = finder.sink_of(mac, pj("sinks"))
            return finder.play(sink) if sink else "this PC has no sound output for them right now"

        def done(r):
            self.beep_btn.set_sensitive(True)
            self._say(f"Couldn't play it: {r}." if r else "")
        self.beep_btn.set_sensitive(False)
        su.background(work, done)

    # ---------------------------------------------------------------- last seen
    def _remember(self, on):
        if on == finder.remembering():
            return
        finder.remember(on)
        if on:
            self._minute()
        self._show_seen()

    def _minute(self):
        """Once a minute, whichever page you're on, but only while remembering is switched on."""
        if finder.remembering():
            def work():
                finder.note([(r[1]["Address"], bt.name_of(r[1])) for r in hp.paired(bt.objects()) if r[1].get("Connected")])
            su.background(work, lambda _r: self.on and self.path and self._show_seen())
        return True

    def _show_seen(self):
        s = finder.last_seen(self.d.get("Address"))
        self.seen_map.set_visible(bool(s and "lat" in s))
        if not s:
            return self.seen_l.set_text("")
        when = time.strftime("%A %-d %B, %H:%M", time.localtime(s["t"]))
        self.seen_l.set_text(f"Last used here: {when}" + (f", on the Wi-Fi “{s['wifi']}”" if s.get("wifi") else "") + ".")

    def _map(self):
        s = finder.last_seen(self.d.get("Address")) or {}
        wd_page = next((p for p in self.app.pages if p.id == "wardrive"), None)
        if "lat" in s and hasattr(wd_page, "show_spot"):
            self.app.open_page("wardrive")
            wd_page.show_spot(s["lat"], s["lon"], s.get("acc"), f"{s['name']} were last used about here (±{s.get('acc', 0):.0f} m).")
