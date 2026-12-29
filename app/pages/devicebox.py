"""What's connected right now, at the top of Home: battery, noise control for headphones that have a driver and which devices
they're on (multibox.py), connecting the rest, and headphones on a USB cable. Only lists what's paired or plugged in: it never searches for anything by itself."""
import math
import time

from gi.repository import GLib, Gtk, Pango

import btdev as bt
import headphones as hp
import sysutil as su
import ui
import usbaudio as ua
import volume
from headphones.quick import Quick
from pages.headphones import Row
from pages.multibox import MultiBox
from pages.padfix import WHAT, PadFix

OFFERS = 3        # "Connect …" buttons, at most
SETTLE = 500      # ms: changes come in bursts
FRESH = 60        # seconds the headphones' settings count as up to date
DEVICE, HEADPHONES = 19, 100  # how wide the cards want to be, in letters
LOOK_EVERY = 60   # seconds. Changes arrive by themselves; this is for batteries only the kernel knows about
CABLE_EVERY = 3   # seconds between looks at whether one went on or off a cable. Only a few tiny files, and only while you're on Home
NOISE = "noise"   # the driver setting that gets buttons here
CABLE = "usb:"    # the cards for things on a cable go by this and their sound card's name
ON_CABLE = {"headphones": "headphones", "dongle": "usb", "sound": "speaker"}  # what gets a card, and its drawing


class Card(Gtk.Box):
    """One connected device. Kept and updated in place, so nothing vanishes under your mouse."""

    def __init__(self, box, path):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        ui.cls(self, "card")
        self.path, self.drawn, self.ready, self._filling = path, None, {}, False
        self.name = ui.label("", "b")
        self.name.set_ellipsize(Pango.EllipsizeMode.END)
        self.sub = ui.label("", "dim", "small")
        self.sub.set_ellipsize(Pango.EllipsizeMode.END)
        self.spot = Gtk.Box()
        self.menu = Gtk.Menu()
        self._fill_menu(box, path)
        self.menu.show_all()
        self.more.set_visible(False)
        self.dots = Gtk.MenuButton(label="⋮", popup=self.menu, valign=Gtk.Align.CENTER)
        ui.cls(self.dots, "quiet")
        text = ui.vbox(self.name, self.sub, gap=1)
        text.set_valign(Gtk.Align.CENTER)
        self.top = Gtk.Box(spacing=12)
        self.top.pack_start(self.spot, False, False, 0)
        self.top.pack_start(text, True, True, 0)
        self.top.pack_end(self.dots, False, False, 0)
        self.pack_start(self.top, True, True, 0)

    def _fill_menu(self, box, path):
        self.off = self._item("Disconnect", lambda: box.disconnect(path))
        self.more = self._item("Equalizer and more settings", lambda: box.app.open_page("headphones"))
        self._item("Rename or forget…", lambda: box.app.open_page("bluetooth"))

    def charging(self, box):
        """For a DualShock 4 with DS4 Hub: what it does while it charges."""
        hub = box.hub()
        if hub is None or self.ready:
            return
        core = box.app.embeds["ds4_core"]
        self.menu.append(Gtk.SeparatorMenuItem())
        head = Gtk.MenuItem(label="While it charges", sensitive=False)
        head.heading = True  # (the controller's own list shows those too)
        self.menu.append(head)
        for rid, (name, *_rest) in core.READY.items():
            it = self.ready[rid] = Gtk.CheckMenuItem(label=name)
            it.connect("toggled", lambda w, rid=rid: self._filling or hub.set_ready(rid, w.get_active()))
            self.menu.append(it)
        self._item("Something else…", box.charge_event)
        self.menu.show_all()
        self.more.set_visible(False)

    def sync(self, box):
        """You may have changed them on the Controller page."""
        self._filling = True
        for rid, it in self.ready.items():
            it.set_active(box.app.embeds["ds4_core"].is_ready(box.hub().cfg, rid))
        self._filling = False

    def _item(self, text, fn):
        it = Gtk.MenuItem(label=text)
        it.connect("activate", lambda *_: fn())
        self.menu.append(it)
        return it

    def update(self, d, parts, busy, extra=""):
        name = bt.name_of(d)
        self._draw_as(name, bt.drawing_of(d))
        cable = bt.power_line(d, parts)
        level = cable or (f"Battery {bt.battery_text(parts)}" if parts else "Connected")
        put(self.sub, " · ".join(x for x in (busy + "…" if busy else level, extra) if x))
        ctx = self.sub.get_style_context()
        low = bool(parts) and not busy and not cable and min(p for _n, p, _c in parts) <= 20
        for c, on in (("bad", low), ("ok", bool(cable) and not busy), ("dim", not low and not (cable and not busy))):
            (ctx.add_class if on else ctx.remove_class)(c)
        self.off.set_sensitive(not busy)

    def _draw_as(self, name, icon):
        if icon != self.drawn:
            self.drawn = icon
            for c in self.spot.get_children():
                c.destroy()
            self.spot.pack_start(ui.Icon(icon, 24), False, False, 0)
            self.spot.show_all()
        put(self.name, name)
        if self.dots.get_tooltip_text() != name:
            self.dots.set_tooltip_text(name)
            ui.describe(self.dots, f"Options for {name}")


class CableCard(Card):
    """Headphones, a dongle or a DAC on a USB cable."""

    def _fill_menu(self, box, path):
        self.off = self._item("Send sound here", lambda: box.send_to(path))
        self.more = self._item("Sound settings", lambda: box.app.open_page("audio" if self.drawn == "speaker" else "headphones"))
        self.twin = None  # the same headphones, paired but not connected over Bluetooth
        self.air = self._item("Connect Bluetooth too, for noise control", lambda: self.twin and box.connect(self.twin))

    def update(self, d, twin=None, busy=None):
        self._draw_as(d["name"], ON_CABLE[d["kind"]])
        put(self.sub, (busy + "…") if busy else "USB cable · " + ("in use" if d["here"] else "not in use" if d["sink"] else "switched off"))
        self.off.set_sensitive(bool(d["sink"]) and not d["here"])
        self.more.set_visible(True)
        self.twin = twin
        self.air.set_visible(bool(twin))
        self.air.set_sensitive(not busy)


class DeviceBox:
    def __init__(self, app, moved=lambda: None):
        """moved() is called when something comes, goes or changes size, so Home can share out the space again."""
        self.app, self.on, self.objs, self.moved = app, False, {}, moved
        self.wired = {}                       # what's on a cable: {CABLE + sound card: usbaudio's device}
        self._outs = None                     # where the sound can go, the last time we heard
        self.cards, self.busy, self.one_line, self.room = {}, {}, True, 1100
        self.failed = {}                      # what went wrong, until it works or you leave: {path: (why, did you want it on)}
        self._read = 0                        # when we last asked the headphones
        self.wide = None                      # the headphones that get noise control: (path, …)
        self.rows, self.built = {}, None      # their settings, and which ones those are
        self._loading = self._again = self._look = False
        self._due = self._poll = self._watch = 0
        self._power = ()                      # what the kernel says about their batteries and cables
        self._offer_key = None
        self.quick = Quick(self._show_noise)
        self.watch = bt.Watcher(self._changed)
        self.title = ui.label("Connected", "h")
        self.offers = Gtk.Box(spacing=6)
        self.head = head = Gtk.Box(spacing=12)
        head.pack_start(self.title, True, True, 0)
        head.pack_end(self.offers, False, False, 0)
        self.note = ui.hideable(ui.label("", "warnc", "small", wrap=True))
        self.half = None                      # a controller that's only half paired: its address
        self.fix = ui.button("Fix it", lambda: PadFix.ask(app, self.half, self.refresh), "go")
        self.fix.set_valign(Gtk.Align.CENTER)
        self.broken = ui.hideable(ui.hbox(ui.label(WHAT, "warnc", wrap=True), self.fix, gap=12))
        self.tiles = ui.hideable(ui.Tiles())
        self.noise = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.multi = MultiBox(app, self.quick, lambda: self.moved())
        self.widget = ui.hideable(ui.vbox(head, self.broken, self.note, self.tiles, gap=8))

    # ------------------------------------------------------------ staying up to date
    def shown(self):
        self.on = True
        if not su.conf_get("home_devices", True):
            self.widget.set_visible(False)
            return self.moved()
        try:
            self.watch.start()
        except GLib.Error as e:
            print("home bluetooth watch:", e)
        if not self._poll:
            self._poll = GLib.timeout_add_seconds(LOOK_EVERY, lambda: (self.refresh(), True)[1])
        if not self._watch:
            self._watch = GLib.timeout_add_seconds(CABLE_EVERY, self._look_at_cables)
        self.quick.trouble, self.failed = "", {}
        self._look = time.time() - self._read > FRESH  # you may have changed something from the phone meanwhile
        self.refresh()

    def hidden(self):
        self.on = False
        self.watch.stop()
        for src in (self._poll, self._due, self._watch):
            if src:
                GLib.source_remove(src)
        self._poll = self._due = self._watch = 0
        for r in self.rows.values():
            r.stop()
        self.quick.close()  # lets the phone app (or the Headphones page) in

    # ------------------------------------------------------------ on and off the cable
    def _powers(self):
        macs = [d[bt.DEV].get("Address") or "" for p, d in self.objs.items() if p in self.cards and bt.DEV in d]
        now = tuple(bt.pad_power(m) for m in macs)
        return now, any(p and p[1] in ("Charging", "Full") for p in now) and bt.ds4_on_usb()

    def _look_at_cables(self):
        """Bluetooth doesn't tell when a controller goes on a charger. The kernel knows, but you have to ask it."""
        if self._powers() != self._power:
            self.refresh()
        return True

    def hub(self):
        """DS4 Hub's window, if you have it."""
        win = getattr(self.app, "embeds", {}).get("ds4_win")
        return win if hasattr(win, "set_ready") else None  # (an older DS4 Hub hasn't)

    def charge_event(self):
        self.app.open_page("controller")
        self.hub().new_charge_event()

    def _changed(self):
        if self.on and not self._due:
            self._due = GLib.timeout_add(SETTLE, self._settled)

    def _settled(self):
        self._due = 0
        self.refresh()
        return False

    def refresh(self):
        if self._loading:
            self._again = True
            return
        self._loading = True
        su.background(self._ask, self._got)

    @staticmethod
    def _ask():
        out = []
        for ask, nothing in ((bt.objects, {}), (ua.devices, [])):
            try:
                out.append(ask())
            except Exception as e:  # noqa: BLE001  no Bluetooth: nothing to say, the Bluetooth page explains
                print("home devices:", e)
                out.append(nothing)
        return out

    def sound_changed(self, state):
        """Home hears about the sound anyway. Something came, went, or got the sound: look again."""
        outs = state and (state["name"], state["outputs"])
        if outs != self._outs:
            self._outs = outs
            self._changed()

    def _got(self, r):
        self._loading = False
        self.objs, devs = ({}, []) if isinstance(r, Exception) else r
        self.wired = {CABLE + d["card"]: d for d in devs if d["kind"] in ON_CABLE}
        if self.on:
            self._draw()
        if self._again:
            self._again = False
            self._changed()

    # ------------------------------------------------------------ drawing
    def _draw(self):
        radios = bt.radios(self.objs)
        show = bool(radios or self.wired) and su.conf_get("home_devices", True)
        if show != self.widget.get_visible():
            self.widget.set_visible(show)
            self.moved()
        mine = bt.devices(self.objs)[0]
        on = [r for r in mine if r[1].get("Connected")]
        self.wide = next((r for r in hp.paired(self.objs) if r[1].get("Connected") and r[3]
                          and any(c.key == NOISE for c in r[3].controls)), None)
        wide = self.wide[0] if self.wide else None
        self._place([p for p, _d, _b in on] + list(self.wired), wide)
        self.failed = {p: f for p, f in self.failed.items() if (p in self.cards) != f[1]}  # did it work after all?
        self._say(next((why for why, _on in self.failed.values()), "") or self._scanning(on, radios))
        for path, d, parts in on:
            self.cards[path].update(d, parts, self.busy.get(path))
            if bt.is_ds4(d):
                self.cards[path].charging(self)
                self.cards[path].sync(self)
        self._power = self._powers()
        self._half_paired()
        extra = bt.leftovers(self.objs)  # (connecting those, or the half paired one, can't work)
        away = [r for r in mine if not r[1].get("Connected") and r[1].get("Address") != self.half and r[0] not in extra]
        # headphones that are already here on their cable don't need a big "Connect" button. It's in their ⋮ menu
        twins = {key: p for key, w in self.wired.items() if w["sink"] for p, d, _b in away if ua.same(w, d)}
        for key, d in self.wired.items():
            self.cards[key].update(d, twins.get(key), self.busy.get(twins.get(key)))
        put(self.title, "Connected" if on or self.wired else "Nothing connected")
        self._draw_offers([(p, bt.name_of(d)) for p, d, _b in sorted(
            (r for r in away if r[0] not in twins.values()), key=lambda r: not bt.plays_sound(r[1]))])
        self.offers.set_visible(bool(radios))  # without Bluetooth there's nothing to connect
        if self.wide:
            pc = self.objs.get(bt.adapter_of(wide), {}).get(bt.ADAPTER, {})
            self.quick.use(wide, self.wide[3], pc.get("Alias") or pc.get("Name") or "")
            if self._look or not (self.quick.state or self.quick.trouble):
                self._look, self._read = False, time.time()
                self.quick.look()
        else:
            self.quick.use(None, None)
        self._show_noise()

    def _half_paired(self):
        path = bt.half_paired(self.objs)
        self.half = self.objs[path][bt.DEV].get("Address") if path else None
        if bool(self.half) != self.broken.get_visible():
            self.broken.set_visible(bool(self.half))
            self.moved()

    def _place(self, paths, wide):
        """Cards for what's connected. The ones that stay are left alone."""
        want = [(p, p == wide) for p in paths]
        if sorted(want) == sorted((p, c.wide) for p, c in self.cards.items()):
            return
        for w in (self.noise, self.multi.widget):
            if w.get_parent():
                w.get_parent().remove(w)
        self.tiles.clear()
        self.cards = {}
        for p, big in sorted(want, key=lambda w: not w[1]):  # the headphones first
            c = self.cards[p] = (CableCard if p in self.wired else Card)(self, p)
            c.wide = big
            self.tiles.put(c)
        self.arrange(self.room)
        self._put_noise()
        for c in self.cards.values():
            c.show_all()
        self.tiles.set_visible(bool(self.tiles.tiles))
        self.moved()

    @staticmethod
    def _scanning(on, radios):
        """Searching and playing music take turns on the same radio, and the music loses."""
        if any(bt.plays_sound(d) and radios.get(bt.adapter_of(p), {}).get("searching") for p, d, _b in on):
            return ("Something is searching for Bluetooth devices, which can make your sound stutter. Scan Lab and Wardriving "
                    "do that until you press Stop.")
        return ""

    def _draw_offers(self, off):
        key = (tuple(off[:OFFERS]), len(off), tuple(self.busy.items()))
        if key == self._offer_key:
            return
        self._offer_key = key
        for c in self.offers.get_children():
            c.destroy()
        for path, name in off[:OFFERS]:
            b = ui.button((self.busy[path] + "…") if path in self.busy else f"Connect {name}", lambda path=path: self.connect(path), "small-pin")
            b.get_child().set_ellipsize(Pango.EllipsizeMode.END)
            b.get_child().set_max_width_chars(28)
            b.set_sensitive(path not in self.busy)
            self.offers.pack_start(b, False, False, 0)
        if len(off) > OFFERS:
            self.offers.pack_start(ui.button(f"{len(off) - OFFERS} more", lambda: self.app.open_page("bluetooth"), "small-pin"), False, False, 0)
        self.offers.pack_start(ui.button("+ Add a device", self._add, "small-pin", tip="Pair something new"), False, False, 0)
        self.offers.show_all()

    def _add(self):
        self.app.open_page("bluetooth")
        page = self.app.page("bluetooth")
        if hasattr(page, "add_one"):
            page.add_one()

    def least(self):
        """The narrowest this can be and still look right: the headphones' buttons on one line, or two devices beside each other."""
        two = 2 * (ui.chars_wide(self.widget, DEVICE) + 60) + 10
        noise = self.noise.get_preferred_width()[0] + 40 if self.wide else 0
        return math.ceil(max(two, noise, self.head.get_preferred_width()[0]))

    def arrange(self, room):
        """Everything on one row if it fits: headphones with their buttons, then the rest."""
        self.room = room
        gap = 10
        least = ui.chars_wide(self.widget, DEVICE) + 60
        n = max(1, int((room + gap) // (least + gap)))
        big = any(c.wide for c in self.cards.values())
        others = len(self.cards) - big
        if not big:
            share = (room + gap) / max(1, others) - gap
            n = min(n, max(others, 1 if others > 1 and share < 1.7 * least else 4))  # two or three may stretch a little to fill the row
            return self.tiles.set_columns(n, fill=n <= 2)
        want = ui.chars_wide(self.widget, HEADPHONES)
        each = (room + gap) / n
        span = min(n, math.ceil((want + gap) / each))
        if others <= n - span:
            span = n - others  # nothing else needs the space
        self.tiles.set_columns(n, first=span, fill=True)
        one_line = span * each - gap >= want
        if one_line != self.one_line:
            self.one_line = one_line
            self._put_noise()

    def _put_noise(self):
        """The noise buttons go beside the headphones' name if there's room, or else below it."""
        card = self.cards.get(self.wide[0]) if self.wide else None
        for w in (self.noise, self.multi.widget):
            if w.get_parent():
                w.get_parent().remove(w)
        if card is None:
            return
        self.noise.set_valign(Gtk.Align.CENTER)
        if self.one_line:
            card.top.pack_start(self.noise, False, False, 0)
        else:
            card.pack_start(self.noise, False, False, 0)
        card.pack_start(self.multi.widget, False, False, 0)  # always a line of its own

    # ------------------------------------------------------------ connecting
    def _say(self, text):
        put(self.note, text)
        self.note.set_visible(bool(text))

    def _act(self, path, work, word, after, on):
        if path in self.busy:
            return
        name = bt.name_of(self.objs.get(path, {}).get(bt.DEV, {}))
        self.busy[path] = word
        self.failed = {}
        self._draw()

        def done(r):
            self.busy.pop(path, None)
            if isinstance(r, Exception):
                self.failed[path] = f"{name}: {bt.explain(r)}", on
            else:
                self.app.say(f"{name} {after}.")
            self.refresh()
        su.background(work, done)

    def connect(self, path):
        self._act(path, lambda: bt.connect(path), "Connecting", "connected", True)

    def disconnect(self, path):
        self._act(path, lambda: bt.disconnect(path), "Disconnecting", "disconnected", False)

    def send_to(self, key):
        d = self.wired.get(key)
        if d:
            su.background(lambda: volume.send_to(d["sink"]), lambda r: (
                self.app.say(f"Couldn't change it: {r}" if isinstance(r, Exception) else f"Sound goes to {d['name']} now."), self._changed()))

    # ------------------------------------------------------------ noise control
    def change(self, key, value):  # (the settings rows call this)
        self.quick.change(key, value)

    def _show_noise(self):
        """The mode buttons, and the one slider that goes with the mode you're in."""
        if not self.wide or self.wide[0] not in self.cards:
            return
        path, d, parts, cls, _src = self.wide
        card, q = self.cards[path], self.quick
        s = q.state
        if s.get("battery") is not None:
            parts = [("Battery", s["battery"], bool(s.get("charging")))]
        bits = [q.opening and "reading their settings…"]
        if "worn" in s:
            bits.append("on your head" if s["worn"] else "not being worn")
        card.update(d, parts, self.busy.get(path), " · ".join(b for b in bits if b))
        card.more.set_visible(True)
        here = [c for c in cls.controls if c.key in s and (c.key == NOISE or (c.only and c.only[0] == NOISE and c.kind == "level"))]
        key = (path, tuple(c.key for c in here))
        if key != self.built:
            self.built = key
            for c in self.noise.get_children():
                c.destroy()
            for r in self.rows.values():
                r.stop()
            self.rows = {}
            line = Gtk.Box(spacing=18)
            for c in here:
                row = self.rows[c.key] = Row(self, c, cls)
                w = row.w
                row.widget.remove(w)
                if c.key != NOISE:
                    w.set_size_request(130, -1)
                    w = row.widget = ui.hideable(ui.hbox(ui.label(c.label, "dim", "small"), w, gap=10))
                    w.set_tooltip_text(c.hint)
                line.pack_start(w, False, False, 0)
            self.trouble = ui.label("", "warnc", "small", wrap=True)
            self.trouble.set_max_width_chars(70)
            self.again = ui.button("Try again", q.again)
            self.again.set_halign(Gtk.Align.START)
            ui.hideable(self.trouble)
            ui.hideable(self.again)
            self.moved()
            if here:
                self.noise.pack_start(line, False, False, 0)
            self.noise.pack_start(self.trouble, False, False, 0)
            self.noise.pack_start(self.again, False, False, 0)
            self.noise.show_all()
        for k, row in self.rows.items():
            if k not in q.want and k != q.busy and not row.timer:
                row.show(s[k], s.get(k + "_without", ()))
            if row.c.only:
                row.widget.set_visible(s.get(row.c.only[0]) == row.c.only[1])
        self.trouble.set_text(q.trouble)
        self.trouble.set_visible(bool(q.trouble))
        self.again.set_visible(bool(q.trouble) and not q.opening)
        self.multi.show()


def put(label, text):
    """Only when it's different: GTK redraws a label even if you hand it the same words."""
    if label.get_text() != text:
        label.set_text(text)
