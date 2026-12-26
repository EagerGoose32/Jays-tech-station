"""Bluetooth page: your devices with their battery and status, connecting and disconnecting them, adding new ones,
and which radio (built-in / USB) to use."""
import time

from gi.repository import GLib, Gtk, Pango

import btdev as bt
import gadgets
import sysutil as su
import ui
from pages.padfix import LEFTOVER, WHAT, PadFix

SEARCH_FOR = 60   # seconds
SETTLE = 0.4      # changes come in bursts: wait this long, then redraw once


class DeviceRow(Gtk.Box):
    """One of your devices. Kept and updated in place, so buttons and menus don't vanish under your mouse."""

    def __init__(self, page, path):
        super().__init__(spacing=14)
        ui.cls(self, "card")
        self.page, self.path, self.d = page, path, {}
        self.icon = ui.label("", "big")
        self.name = ui.label("", "b")
        self.name.set_ellipsize(Pango.EllipsizeMode.END)
        self.state = ui.label("", "small")
        self.sub = ui.label("", "dim", "small", wrap=True)
        self.note = ui.hideable(ui.label("", "warnc", "small", wrap=True))
        self.pack_start(self.icon, False, False, 0)
        self.pack_start(ui.vbox(self.name, self.state, self.sub, self.note, gap=2), True, True, 0)
        self.bat = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.bat.set_valign(Gtk.Align.CENTER)
        self.pack_start(self.bat, False, False, 0)
        self.btn = ui.button("Connect", lambda: page.toggle(self.path))
        self.btn.set_valign(Gtk.Align.CENTER)
        self.btn.set_size_request(120, -1)
        self.pack_start(self.btn, False, False, 0)
        more = Gtk.MenuButton(label="⋮", tooltip_text="Rename, reconnect by itself, forget")
        more.set_valign(Gtk.Align.CENTER)
        menu = Gtk.Menu()
        self.auto = Gtk.CheckMenuItem(label="Reconnect by itself")
        self.auto_h = self.auto.connect("toggled", lambda w: page.act(
            self.path, lambda: bt.auto_connect(self.path, w.get_active()), ""))
        menu.append(self.auto)
        for text, fn in (("Rename…", lambda: page.rename(self.path)), ("Forget this device…", lambda: page.forget(self.path))):
            it = Gtk.MenuItem(label=text)
            it.connect("activate", lambda _w, f=fn: f())
            menu.append(it)
        menu.show_all()
        more.set_popup(menu)
        self.pack_start(more, False, False, 0)
        self._bat_key = None
        self.half = self.extra = False
        self.said = 0

    def update(self, d, parts, radio, busy, old, half=False, extra=False):
        """old: (battery parts, when) from the last time it was connected. half: a controller that has to be paired again.
        extra: a leftover of a controller that's paired properly on another radio."""
        self.d, on = d, bool(d.get("Connected"))
        self.icon.set_text(bt.icon_of(d))
        self.name.set_text(bt.name_of(d))
        word, style = (busy + "…", "warnc") if busy else ("Only half paired", "warnc") if half else ("Leftover, safe to forget", "warnc") if extra else (
            ("● Connected", "ok") if on else ("○ Not connected", "dim"))
        ctx = self.state.get_style_context()
        for c in ("ok", "dim", "warnc"):
            (ctx.add_class if c == style else ctx.remove_class)(c)
        self.state.set_text(word)
        bits = [d.get("Address", ""), f"{radio} radio"]
        if on and d.get("RSSI") is not None:
            bits.append(gadgets.nearness(d["RSSI"]))
        if d.get("Blocked"):
            bits.append("blocked")
        if bt.icon_of(d) == "⌚":
            bits.append("files & settings: Watch page")
        self.sub.set_text(" · ".join(b for b in bits if b))
        self.half, self.extra = half, extra
        self.btn.set_label("Fix it" if half else "Forget" if extra else "Disconnect" if on else "Connect")
        self.btn.set_tooltip_text(WHAT if half else LEFTOVER if extra else None)
        self.btn.set_sensitive(not busy)
        ctx = self.btn.get_style_context()
        (ctx.remove_class if on and not half else ctx.add_class)("go")
        self.auto.handler_block(self.auto_h)
        self.auto.set_active(bool(d.get("Trusted")))
        self.auto.handler_unblock(self.auto_h)
        key = (on, tuple(parts), old)
        if key != self._bat_key:
            self._bat_key = key
            self._battery(on, parts, old)

    def _battery(self, on, parts, old):
        for c in self.bat.get_children():
            self.bat.remove(c)
        for part, pct, charging in parts:
            lv = ui.level(pct / 100)
            lv.set_size_request(80, 10)
            lv.set_valign(Gtk.Align.CENTER)
            ui.cls(lv, "bat", *(("lowbat",) if pct <= 20 else ()))
            row = Gtk.Box(spacing=6)
            if len(parts) > 1:
                w = ui.label(part, "dim", "small")
                w.set_size_request(36, -1)
                row.pack_start(w, False, False, 0)
            row.pack_start(lv, False, False, 0)
            t = ui.label(f"{pct}%" + (" ⚡" if charging else ""), "bad" if pct <= 20 else "b")
            t.set_size_request(52, -1)
            row.pack_start(t, False, False, 0)
            self.bat.pack_start(row, False, False, 0)
        if not parts:
            if on:
                text, tip = "Battery: not reported", "This device doesn't tell Linux its battery level."
            elif old:
                text, tip = "Was " + ", ".join(f"{p}%" for _n, p, _c in old[0]), "The last level it reported, at " + \
                    time.strftime("%H:%M", time.localtime(old[1]))
            else:
                text, tip = "", "Shows once it's connected"
            w = ui.label(text, "dim", "small")
            w.set_tooltip_text(tip)
            self.bat.pack_start(w, False, False, 0)
        self.bat.show_all()

    def say(self, text):
        self.said = time.time()
        self.note.set_text(text)
        self.note.set_visible(bool(text))


class BluetoothPage(ui.Page):
    id = "bluetooth"
    title = "Bluetooth"
    icon = "bluetooth"
    poll_ms = 10000  # changes arrive by themselves; this is for batteries only the kernel knows about

    def __init__(self, app):
        super().__init__(app)
        self.rows, self.busy, self.last_bat, self.objs, self.radios, self.found = {}, {}, {}, {}, {}, []
        self.finding = None      # the radio we're searching on
        self._find_end = self._due = self._round = 0
        self._loading = self._again = self._add_now = False
        self._others_key = self._radio_key = None
        self._code = None        # the "type this code on the device" window
        self.watch = bt.Watcher(self._changed)
        self.agent = bt.Agent(self._ask)
        self.wifi_core = app.embeds.get("wifi_core")
        self.header("Bluetooth", "Connect and disconnect your devices, see their battery, and add new ones.")

        c, b = ui.card("Your devices")
        self.mine = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        b.pack_start(self.mine, False, False, 0)
        self.none = ui.label("Looking…", "dim", wrap=True)
        b.pack_start(self.none, False, False, 0)
        self.exp = ui.hbox(ui.button("Show headphone battery", self._enable_battery),
                           ui.label("Linux hides most headphones' battery until this is switched on.", "dim", "small", wrap=True))
        ui.hideable(self.exp)
        b.pack_start(self.exp, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        c, b = ui.card("Add a device", "Put it in pairing mode first. Headphones: usually hold the power button until the light "
                                       "blinks. PS4 controller: hold Share + PS.")
        row = Gtk.Box(spacing=10)
        self.find_btn = ui.button("Search", self.search, "go")
        self.find_btn.set_sensitive(False)  # until we know there's a radio
        row.pack_start(self.find_btn, False, False, 0)
        self.spin = Gtk.Spinner()
        row.pack_start(self.spin, False, False, 0)
        self.where = Gtk.ComboBoxText()
        ui.no_wheel(self.where)
        row.pack_start(self.where, False, False, 0)
        self.unnamed = Gtk.CheckButton(label="Show ones without a name")
        self.unnamed.connect("toggled", lambda *_: self._show_others(force=True))
        row.pack_start(self.unnamed, False, False, 0)
        self.find_l = ui.label("", "dim", "small")
        row.pack_end(self.find_l, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.others = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.pack_start(self.others, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        c, b = ui.card("Radios", "The Bluetooth inside this PC. Devices are paired to one radio, so if you switch, pair them again.")
        if self.wifi_core and hasattr(self.wifi_core, "bt_apply"):
            cur = self.wifi_core.load_config().get("bt_mode", "both")
            self.mode = ui.combo([("onboard", "Built-in only (most reliable)"), ("usb", "USB adapter only"),
                                  ("both", "Both on")], cur, self.set_mode)
            b.pack_start(ui.setting_row("Use", self.mode, "Same setting as Wi-Fi Hub's Bluetooth switch."),
                         False, False, 0)
        self.adapters = Gtk.Grid(column_spacing=20, row_spacing=6)
        b.pack_start(self.adapters, False, False, 0)
        self.body.pack_start(c, False, False, 0)

    # ================================================================ staying up to date
    def shown(self):
        try:
            self.watch.start()
        except GLib.Error as e:
            print("bluetooth watch:", e)
        super().shown()

    def hidden(self):
        super().hidden()
        self.watch.stop()
        self.stop_search()

    def _changed(self):
        if not self._due:
            self._due = GLib.timeout_add(int(1000 * (1.2 if self.finding else SETTLE)), self._settled)

    def _settled(self):
        self._due = 0
        self.refresh()
        return False

    def refresh(self):
        if self._loading:
            self._again = True
            return
        self._loading = True
        su.background(bt.objects, self._got)

    def _got(self, objs):
        self._loading = False
        if isinstance(objs, Exception):
            self.none.set_text(bt.explain(objs))
            self.none.set_visible(True)
            return
        self.objs = objs
        self._draw()
        if self._again:
            self._again = False
            self._changed()

    # ================================================================ drawing
    def _draw(self):
        self.radios = bt.radios(self.objs)
        mine, self.found = bt.devices(self.objs)
        self._show_mine(mine)
        self._show_others()
        self._show_radios()
        if self._add_now and self.radios:
            self._start_adding()

    def _show_mine(self, mine):
        paths = [p for p, _d, _b in mine]
        for p in [p for p in self.rows if p not in paths]:
            self.mine.remove(self.rows.pop(p))
        quiet, half, extra = False, bt.half_paired(self.objs), bt.leftovers(self.objs)
        for i, (path, d, parts) in enumerate(mine):
            row = self.rows.get(path)
            if row is None:
                row = self.rows[path] = DeviceRow(self, path)
                self.mine.pack_start(row, False, False, 0)
                row.show_all()
            on = bool(d.get("Connected"))
            if on:
                if parts:
                    self.last_bat[path] = (tuple(parts), int(time.time()))
                elif bt.plays_sound(d):
                    quiet = True
                if path not in self.busy and time.time() - row.said > 8:  # a failed try can look connected for a moment
                    row.say("")
            old = self.last_bat.get(path) if not on else None
            row.update(d, parts, self.radios.get(bt.adapter_of(path), {}).get("name", "?"), self.busy.get(path), old,
                       path == half, path in extra)
            self.mine.reorder_child(row, i)
        self.none.set_text("Nothing paired yet. Add something below." if self.radios else "No Bluetooth radio found in this PC.")
        self.none.set_visible(not mine)
        self.exp.set_visible(quiet and "Experimental = true" not in su.read("/etc/bluetooth/main.conf"))

    def _show_others(self, force=False):
        rows = [r for r in getattr(self, "found", []) if self.unnamed.get_active() or bt.has_name(r[1])]
        rows = rows if self.finding or any(p in self.busy for p, _d, _b in rows) else []
        key = [(p, bt.name_of(d), gadgets.nearness(d["RSSI"]), self.busy.get(p)) for p, d, _b in rows]
        if key == self._others_key and not force:
            return
        self._others_key = key
        for c in self.others.get_children():
            self.others.remove(c)
        for path, d, _parts in rows[:40]:
            row = Gtk.Box(spacing=12)
            row.pack_start(ui.label(bt.icon_of(d), "h"), False, False, 0)
            sub = f"{d.get('Address')} · {gadgets.nearness(d['RSSI'])}"
            row.pack_start(ui.vbox(ui.label(bt.name_of(d) if bt.has_name(d) else "No name", "b"), ui.label(sub, "dim", "small"), gap=0),
                           True, True, 0)
            b = ui.button((self.busy[path] + "…") if path in self.busy else "Pair & connect", lambda p=path: self.pair(p))
            b.set_sensitive(not self.busy)
            row.pack_start(b, False, False, 0)
            self.others.pack_start(row, False, False, 0)
        if self.finding and not rows:
            self.others.pack_start(ui.label("Nothing new yet. Is it in pairing mode?", "dim", "small"), False, False, 0)
        self.others.show_all()

    def _show_radios(self):
        key = tuple((p, tuple(r.items())) for p, r in self.radios.items())
        if key == self._radio_key:
            return
        self._radio_key = key
        for ch in self.adapters.get_children():
            self.adapters.remove(ch)
        for i, (path, r) in enumerate(self.radios.items()):
            self.adapters.attach(ui.label(r["name"], "b"), 0, i, 1, 1)
            self.adapters.attach(ui.label(r["address"], "dim", "small", "mono"), 1, i, 1, 1)
            self.adapters.attach(ui.switch(r["on"], lambda v, p=path: self._power(p, v)), 2, i, 1, 1)
        self.adapters.show_all()
        cur = self.where.get_active_id()
        self.where.remove_all()
        for path, r in self.radios.items():
            self.where.append(path, ("with the USB adapter" if r["name"] == "USB adapter" else "with the built-in radio") + ("" if r["on"] else " (off)"))
        if not (cur and self.where.set_active_id(cur)):
            self.where.set_active_id(next((p for p, r in self.radios.items() if r["on"]), next(iter(self.radios), None)))
        self.where.set_visible(len(self.radios) > 1)
        self.find_btn.set_sensitive(bool(self.radios))

    def add_one(self):
        """'Add a device' on Home: start searching as soon as we know which radios there are."""
        self._add_now = True
        if self.radios:
            self._start_adding()

    def _start_adding(self):
        self._add_now = False
        self.find_btn.grab_focus()  # and scroll down to it
        if not self.finding:
            self.search()

    # ================================================================ your devices
    def act(self, path, work, word, after=""):
        """Do something to a device in the background, showing `word`… meanwhile and the reason if it fails."""
        if word:
            self.busy[path] = word
            if path in self.rows:
                self.rows[path].say("")
            self._draw()

        def done(r):
            self.busy.pop(path, None)
            row = self.rows.get(path)
            if isinstance(r, Exception):
                why = bt.explain(r)
                self.status(why)
                if row:
                    row.say(why)
            elif after:
                self.status(after)
            self.refresh()
        su.background(work, done)

    def toggle(self, path):
        row = self.rows.get(path)
        if not row or path in self.busy:
            return
        name = bt.name_of(row.d)
        if row.half:
            return PadFix.ask(self.app, row.d.get("Address"), self.refresh)
        if row.extra:
            return self.forget(path)
        if row.d.get("Connected"):
            self.act(path, lambda: bt.disconnect(path), "Disconnecting", f"{name} disconnected.")
        else:
            self.act(path, lambda: bt.connect(path), "Connecting", f"{name} connected.")

    def forget(self, path):
        name = bt.name_of(self.rows[path].d)
        if self.rows[path].extra:  # nothing to lose, so no question
            return self.act(path, lambda: bt.forget_leftover(path), "Forgetting", f"Leftover removed. {name} is still paired properly.")
        if ui.confirm(self.app.win, f"Forget {name}?", "This PC won't connect to it any more. To use it again, put it in pairing "
                                                       "mode and add it like new.", ok="Forget", danger=True):
            self.act(path, lambda: bt.forget(path), "Forgetting", f"{name} forgotten.")

    def rename(self, path):
        d = Gtk.Dialog(title="Rename device", transient_for=self.app.win, modal=True)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
        d.set_default_response(Gtk.ResponseType.OK)
        e = Gtk.Entry(text=bt.name_of(self.rows[path].d), activates_default=True, width_chars=30)
        area = d.get_content_area()
        area.set_border_width(12)
        area.set_spacing(8)
        area.pack_start(e, False, False, 0)
        area.pack_start(ui.label("Only changes what this PC calls it. Leave it empty for its own name.", "dim", "small"), False, False, 0)
        d.show_all()
        ok, name = d.run() == Gtk.ResponseType.OK, e.get_text()
        d.destroy()
        if ok:
            self.act(path, lambda: bt.rename(path, name), "")

    def _enable_battery(self):
        if not ui.confirm(self.app.win, "Show headphone battery levels?",
                          "This switches on BlueZ's experimental features, which is how Linux receives battery levels from most "
                          "headphones. Bluetooth restarts for a few seconds, so everything drops and reconnects.", ok="Turn it on"):
            return
        self.status("Turning on headphone battery reporting…")
        su.background(lambda: su.helper("bt-battery", "on"),
                      lambda r: (self.status(r[1] if isinstance(r, tuple) else str(r)),
                                 GLib.timeout_add(6000, lambda: (self.refresh(), False)[1])))

    # ================================================================ adding one
    def search(self):
        if self.finding:
            return self.stop_search()
        radio = self.where.get_active_id()
        if not radio:
            return
        self.finding, self._find_end = radio, time.time() + SEARCH_FOR
        self.find_btn.set_label("Stop")
        self.spin.start()
        self._show_others(force=True)
        self._round += 1
        self._searching(self._round)
        GLib.timeout_add(1000, self._searching, self._round)

        def done(r):
            if self.finding != radio:  # you stopped before it had even started, so that "stop" may have come too early
                su.background(lambda: bt.search(radio, False))
            elif isinstance(r, Exception):
                self.stop_search()
                self.find_l.set_text(bt.explain(r))
        su.background(lambda: bt.search(radio, True), done)

    def _searching(self, which):
        left = int(self._find_end - time.time())
        if not self.finding or which != self._round:
            return False
        if left <= 0 and not self.busy:
            self.stop_search()
            return False
        self.find_l.set_text(f"Searching · {max(0, left)} s")
        return True

    def stop_search(self):
        radio, self.finding = self.finding, None
        if not radio:
            return
        self.find_btn.set_label("Search")
        self.spin.stop()
        self.find_l.set_text("")
        self._show_others(force=True)
        su.background(lambda: bt.search(radio, False))

    def pair(self, path):
        d = next((d for p, d, _b in self.found if p == path), {})
        name = bt.name_of(d)
        self.agent.expecting = path
        self.agent.start()
        self.busy[path] = "Pairing"
        self.find_l.set_text("")
        self._show_others(force=True)
        self.status(f"Pairing with {name}…")

        def done(r):
            self.busy.pop(path, None)
            self._close_code()
            self.agent.stop()
            self.agent.expecting = None
            if isinstance(r, Exception):
                self.status(f"{name}: {bt.explain(r)}")
                self.find_l.set_text("Didn't pair. The reason is at the bottom of the window.")
            elif r is not None:
                self.status(f"{name} is paired, but didn't connect. {bt.explain(r)}")
                self.stop_search()
            else:
                self.status(f"{name} is paired and connected.")
                self.stop_search()
            self._show_others(force=True)
            self.refresh()
        su.background(lambda: bt.pair(path), done)

    def _ask(self, kind, path, code):
        """A question from the device being paired. Runs on the GTK thread."""
        self._close_code()
        if kind == "cancel":
            return True
        name = bt.name_of(next((d for p, d, _b in getattr(self, "found", []) if p == path), {}))
        if kind == "confirm":
            return ui.confirm(self.app.win, f"Does {name} show {code[:3]} {code[3:]}?",
                              "If the numbers match on both, it's really your device. If it has no screen, just say yes.", ok="Yes, pair")
        if kind == "allow":
            return ui.confirm(self.app.win, f"Pair with {name}?", "It doesn't use a code.", ok="Pair")
        if kind == "show":
            self._code = Gtk.MessageDialog(transient_for=self.app.win, modal=False, message_type=Gtk.MessageType.INFO,
                                           buttons=Gtk.ButtonsType.CLOSE, text=f"Type {code} on {name}, then press Enter on it.")
            self._code.connect("response", lambda *_: self._close_code())
            self._code.show_all()
            return True
        d = Gtk.Dialog(title=f"PIN for {name}", transient_for=self.app.win, modal=True)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Pair", Gtk.ResponseType.OK)
        d.set_default_response(Gtk.ResponseType.OK)
        e = Gtk.Entry(text="0000", activates_default=True)
        area = d.get_content_area()
        area.set_border_width(12)
        area.set_spacing(8)
        area.pack_start(ui.label("It's on the device's screen or in its manual. Most gadgets use 0000 or 1234.", wrap=True), False, False, 0)
        area.pack_start(e, False, False, 0)
        d.show_all()
        ok, pin = d.run() == Gtk.ResponseType.OK, e.get_text().strip()
        d.destroy()
        return pin if ok else ""

    def _close_code(self):
        w, self._code = self._code, None
        if w:
            w.destroy()

    # ================================================================ radios
    def set_mode(self, mode):
        core = self.wifi_core

        def work():
            cfg = core.load_config()
            cfg["bt_mode"] = mode
            core.save_config(cfg)
            return core.bt_apply(mode)

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self.status(msg)
            GLib.timeout_add(1500, lambda: (self.refresh(), False)[1])
        su.background(work, done)

    def _power(self, path, on):
        core, address = self.wifi_core, self.radios.get(path, {}).get("address")

        def work():
            if address and hasattr(core, "bt_note_off"):
                core.bt_note_off(address, not on)  # first, or its watcher thinks the radio broke and switches it on again
            bt.set_prop(path, bt.ADAPTER, "Powered", GLib.Variant("b", on))

        def done(r):
            if isinstance(r, Exception):
                self.status(bt.explain(r))
                self._radio_key = None  # put the switch back to what's true
            self.refresh()
        su.background(work, done)

    def shutdown(self):
        self.stop_search()
        self.agent.stop()
