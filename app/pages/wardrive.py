"""Wardriving hub: scan with any Wi-Fi card (2.4/5/6 GHz if it can) and Bluetooth, place everything with
GPS from the phone (or a GPS puck), map it, count it, pull in your WiGLE phone runs, and
upload to WiGLE. It only listens to what's broadcast; it never joins or pokes a network."""
import os
import time

from gi.repository import Gdk, GLib, Gtk, Pango

import adb
import devnames as dn
import gadgets as gd
import mapview
import sysutil as su
import ui
import wardrive as wd
from pages.townfind import TownFind

LID_SCHEMA = "org.cinnamon.settings-daemon.plugins.power"
LID_KEYS = ("lid-close-ac-action", "lid-close-battery-action")


def rgb(sec):
    return mapview.hex_rgb(wd.SEC_COLORS.get(sec, "#a79fab"))


def ago(t):
    d = time.time() - t
    if d < 90:
        return "just now"
    if d < 3600:
        return f"{int(d // 60)} min ago"
    if d < 86400:
        return f"{int(d // 3600)} h ago"
    return time.strftime("%b %d", time.localtime(t))


class Bars(Gtk.DrawingArea):
    """Tiny bar chart: [(label, value)] with an optional colour per bar."""

    def __init__(self, height=120):
        super().__init__()
        self.data, self.colors = [], None
        self.set_size_request(-1, height)
        self.connect("draw", self._draw)

    def set(self, data, colors=None):
        self.data, self.colors = data, colors
        self.queue_draw()

    def _draw(self, _w, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        if not self.data:
            return
        top = max(v for _, v in self.data) or 1
        n = len(self.data)
        gap = 3
        bw = (w - gap * (n - 1)) / n
        cr.select_font_face("Sans")
        cr.set_font_size(9.5)
        for i, (lab, v) in enumerate(self.data):
            x = i * (bw + gap)
            bh = (h - 18) * v / top
            cr.set_source_rgb(*(self.colors[i] if self.colors else mapview.hex_rgb("#e5484d")))
            cr.rectangle(x, h - 16 - bh, bw, max(1, bh))
            cr.fill()
            if i % max(1, n // 6) == 0 or n <= 8:
                cr.set_source_rgba(0.65, 0.62, 0.67, 1)
                cr.move_to(x, h - 3)
                cr.show_text(lab)


class Split(Gtk.DrawingArea):
    """One stacked bar: [(name, count, rgb)]."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.set_size_request(-1, 16)
        self.connect("draw", self._draw)

    def set(self, parts):
        self.parts = parts
        self.queue_draw()

    def _draw(self, _w, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        total = sum(c for _, c, _ in self.parts) or 1
        x = 0
        for _, c, col in self.parts:
            ww = w * c / total
            cr.set_source_rgb(*col)
            cr.rectangle(x, 0, ww, h)
            cr.fill()
            x += ww


class WardrivePage(ui.Page):
    id = "wardrive"
    title = "Wardriving"
    icon = "network-wireless-signal-excellent"
    poll_ms = 0

    def __init__(self, app):
        super().__init__(app)
        self.db = wd.connect()
        self.drive = None
        self.scanner = None
        self.last_scanner = None
        self.make_scanner = None  # an add-on can bring its own Wi-Fi scanner: fn(iface, every, after) or None
        self.bt = None
        self._loading = False
        self.gps = None
        self.live = {}
        self.listeners = []      # add-ons that want every scan too: fn(nets, fix)
        self.trk = {}            # tracker key -> [(t, lat, lon)] this drive
        self.g_filter = None
        self.g_brand = None
        self.g_all = {}          # everything seen this session: key -> net
        self._g_last = 0
        self.timers = []
        self.inhibit_cookie = None
        self.wifi_err = self.bt_err = ""
        self._bt_miss = 0
        self._bt_addr = {}       # adapter path -> address
        self._restore_lid()  # in case a drive was cut off by a crash

        self.header("Wardriving", "Log every Wi-Fi network and Bluetooth device you pass, see them on a map, and send "
                                  "them to WiGLE. Tech Station only listens to what's broadcast; it never joins anything.")

        # ---- counters
        grid = Gtk.Grid(column_spacing=14, row_spacing=14, column_homogeneous=True)
        self.tile = {}
        for i, (k, n) in enumerate((("around", "Around you now"), ("drive", "This drive"),
                                    ("gps", "GPS"), ("all", "All time"))):
            box, _ = ui.card()
            v = ui.label("–", "big")
            s = ui.label("", "dim", "small", wrap=True)
            s.set_max_width_chars(34)
            box.pack_start(ui.label(n, "dim", "small"), False, False, 0)
            box.pack_start(v, False, False, 0)
            box.pack_start(s, False, False, 0)
            self.tile[k] = (v, s)
            grid.attach(box, i, 0, 1, 1)
        self.body.pack_start(grid, False, False, 0)

        # ---- controls
        box, b = ui.card()
        row = Gtk.Box(spacing=10)
        self.go = ui.button("Start a drive", self.toggle, "go")
        self.go.set_size_request(170, 40)
        row.pack_start(self.go, False, False, 0)
        self.survey = Gtk.CheckButton(label="Just look (don't save anything)")
        row.pack_start(self.survey, False, False, 0)
        self.err_l = ui.label("", "warnc", "small", wrap=True)
        row.pack_start(self.err_l, True, True, 0)
        b.pack_start(row, False, False, 0)

        radios = wd.wifi_radios()
        self.wifi = ui.no_wheel(Gtk.ComboBoxText())
        self._fill_wifi(radios)
        self.wifi.connect("changed", lambda w: self._picked_radio("wd_wifi", w, self.switch_wifi))
        b.pack_start(ui.setting_row("Wi-Fi card", self.wifi,
                                    "A USB adapter usually hears more. Scanning on the card you're online with is fine: it "
                                    "only blips your connection for a moment each round."), False, False, 0)
        self.bt_combo = Gtk.ComboBoxText()
        ui.no_wheel(self.bt_combo)
        self.bt_combo.connect("changed", lambda w: self._picked_radio("wd_bt", w, self.switch_bt))
        b.pack_start(ui.setting_row("Bluetooth", self.bt_combo,
                                    "Scanning on the adapter your headphones use can make their audio stutter, so "
                                    "it picks the other one if it can."), False, False, 0)
        self.gps_combo = ui.combo([("auto", "Automatic"), ("phone", "Phone over USB/ADB"), ("gpsd", "GPS puck (gpsd)"),
                                   ("wifi", "Wi-Fi position only (at home)")],
                                  su.conf_get("wd_gps", "auto"), lambda v: su.conf_set("wd_gps", v))
        b.pack_start(ui.setting_row("Position from", self.gps_combo,
                                    "Phone: plug your Android phone in with USB debugging and keep Maps or WiGLE open so its "
                                    "GPS stays on. A USB GPS puck (~$15) with gpsd works with no phone at all. With "
                                    "neither, it works out a rough spot from the Wi-Fi around you."),
                     False, False, 0)
        self.online = ui.switch(su.conf_get("wd_online", False), lambda v: su.conf_set("wd_online", v))
        b.pack_start(ui.setting_row("Look up Wi-Fi positions online", self.online,
                                    "Off by default. Places this PC knows and networks you've logged always come first, "
                                    "and nothing is sent for those. For somewhere new, this sends the addresses of nearby "
                                    "routers (never names) to beaconDB, then WiGLE with your token. That tells them where "
                                    "you are, even with a VPN. The answer is remembered, so each place is asked about once."), False, False, 0)
        self.every = ui.spin(su.conf_get("wd_every", 4), 2, 30, 1, lambda v: su.conf_set("wd_every", int(v)))
        b.pack_start(ui.setting_row("Scan every (seconds)", self.every,
                                    "Shorter catches more networks at speed."), False, False, 0)
        self.lid = ui.switch(su.conf_get("wd_lid", True), lambda v: su.conf_set("wd_lid", v))
        b.pack_start(ui.setting_row("Keep running with the lid shut", self.lid,
                                    "During a drive the laptop won't sleep when you close it; normal again when "
                                    "you stop."), False, False, 0)
        self.body.pack_start(box, False, False, 0)

        # ---- tabs
        self.tabs = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=90)
        self.tabs.set_vhomogeneous(False)
        sw = Gtk.StackSwitcher(stack=self.tabs)
        sw.set_halign(Gtk.Align.START)
        self.body.pack_start(sw, False, False, 0)
        self.body.pack_start(self.tabs, False, False, 0)
        self.tabs.add_titled(self._live_tab(), "live", "Live")
        self.tabs.add_titled(self._gadgets_tab(), "gadgets", "Gadgets")
        self.tabs.add_titled(self._map_tab(), "map", "Map")
        self.tabs.add_titled(self._stats_tab(), "stats", "Stats")
        self.tabs.add_titled(self._runs_tab(), "runs", "Runs & WiGLE")
        self.tabs.connect("notify::visible-child-name", lambda *_: self._tab_shown())
        self._fill_bt()
        self._counters()

    # ================================================================ tabs
    def _live_tab(self):
        box, b = ui.card(None)
        row = Gtk.Box(spacing=8)
        self.filter = Gtk.SearchEntry(placeholder_text="Filter by name, MAC or maker")
        self.filter.connect("search-changed", lambda *_: self._fill_live())
        row.pack_start(self.filter, True, True, 0)
        self.f_wifi = Gtk.CheckButton(label="Wi-Fi", active=True)
        self.f_bt = Gtk.CheckButton(label="Bluetooth", active=True)
        self.f_open = Gtk.CheckButton(label="Open only")
        for c in (self.f_wifi, self.f_bt, self.f_open):
            c.connect("toggled", lambda *_: self._fill_live())
            row.pack_start(c, False, False, 0)
        b.pack_start(row, False, False, 0)
        # signal%, dBm text, name, mac, maker, where, security, type, sec colour, weight
        self.store = Gtk.ListStore(int, str, str, str, str, str, str, str, str, int)
        tv = Gtk.TreeView(model=self.store)
        tv.set_headers_clickable(True)

        def col(title, cell, expand=False, **attrs):
            c = Gtk.TreeViewColumn(title, cell, **attrs)
            c.set_resizable(True)
            c.set_expand(expand)
            tv.append_column(c)
            return c
        pr = Gtk.CellRendererProgress()
        c = col("Signal", pr, value=0, text=1)
        c.set_min_width(110)
        c.set_sort_column_id(0)
        name = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END)
        col("Name", name, True, text=2, weight=9).set_sort_column_id(2)
        mono = Gtk.CellRendererText(family="monospace")
        col("Address", mono, text=3)
        mk = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END)
        c = col("Maker", mk, text=4)
        c.set_min_width(150)
        col("Band · channel", Gtk.CellRendererText(), text=5)
        col("Security", Gtk.CellRendererText(weight=700), text=6, foreground=8).set_sort_column_id(6)
        col("Type", Gtk.CellRendererText(), text=7)
        self.store.set_sort_column_id(0, Gtk.SortType.DESCENDING)
        sc = Gtk.ScrolledWindow()
        sc.set_size_request(-1, 460)
        sc.add(tv)
        b.pack_start(sc, False, False, 0)
        self.live_note = ui.label("Press Start a drive (or tick 'Just look') to see what's around.", "dim", "small")
        b.pack_start(self.live_note, False, False, 0)
        return box

    def _gadgets_tab(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box, b = ui.card(None)
        row = Gtk.Box(spacing=10)
        self.g_start = ui.button("Look around now", self._look, "go",
                                 tip="Starts scanning without saving anything (same as 'Just look')")
        row.pack_start(self.g_start, False, False, 0)
        self.g_note = ui.label("", "dim", "small", wrap=True)
        row.pack_start(self.g_note, True, True, 0)
        b.pack_start(row, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.g_search = Gtk.SearchEntry(placeholder_text="Search name, model, maker or address")
        self.g_search.connect("search-changed", lambda *_: self._fill_gadgets())
        row.pack_start(self.g_search, True, True, 0)
        self.g_when = ui.combo([("now", "In range now"), ("session", "Everything this session")], "now",
                               lambda _v: self._fill_gadgets())
        row.pack_start(self.g_when, False, False, 0)
        self.g_dist = ui.combo([("any", "Any distance"), ("-55", "Right here"), ("-68", "Within a few metres"),
                                ("-80", "Nearby")], "any", lambda _v: self._fill_gadgets())
        row.pack_start(self.g_dist, False, False, 0)
        self.g_sort = ui.combo([("signal", "Closest first"), ("battery", "Lowest battery first"),
                                ("new", "Newest first"), ("name", "A–Z")], "signal", lambda _v: self._fill_gadgets())
        row.pack_start(self.g_sort, False, False, 0)
        b.pack_start(row, False, False, 0)
        flt = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=10, column_spacing=4)
        self.g_flags = {}
        for key, text in (("battery", "Shows battery"), ("low", "Low battery (≤20%)"), ("worn", "Being worn"),
                          ("charging", "Charging"), ("pairing", "In pairing mode"), ("away", "Trackers away from owner"),
                          ("named", "Has a name"), ("hide_mine", "Hide my gear")):
            cb = Gtk.CheckButton(label=text, active=key == "hide_mine")
            cb.connect("toggled", lambda *_: self._fill_gadgets())
            self.g_flags[key] = cb
            flt.add(cb)
        b.pack_start(flt, False, False, 0)
        self.g_chips = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=16,
                                   column_spacing=6, row_spacing=6, homogeneous=False)
        b.pack_start(self.g_chips, False, False, 0)
        self.g_brands = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=16,
                                    column_spacing=6, row_spacing=6, homogeneous=False)
        b.pack_start(self.g_brands, False, False, 0)
        outer.pack_start(box, False, False, 0)

        self.g_follow_box, fb = ui.card("⚠ Might be travelling with you")
        self.g_follow_box.get_style_context().add_class("warn")
        self.g_follow = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        fb.pack_start(self.g_follow, False, False, 0)
        ui.hideable(self.g_follow_box)
        outer.pack_start(self.g_follow_box, False, False, 0)

        box, b = ui.card("Your gear", "Your own paired devices and controllers, with battery where they report it.")
        self.g_mine = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.pack_start(self.g_mine, False, False, 0)
        self.g_hp = ui.button("Show my headphones' battery", self._enable_hp_battery,
                              tip="Turns on BlueZ's experimental features, which pass headphone battery levels "
                                  "to Linux. Restarts Bluetooth for a moment.")
        ui.hideable(self.g_hp)
        b.pack_start(ui.hbox(self.g_hp), False, False, 0)
        outer.pack_start(box, False, False, 0)

        self.g_grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                                  min_children_per_line=1, column_spacing=12, row_spacing=12, homogeneous=False)
        self.g_grid.set_valign(Gtk.Align.START)
        outer.pack_start(self.g_grid, False, False, 0)
        outer.pack_start(ui.label(
            "Battery shows for AirPods and Beats all the time, and for Fast Pair earbuds (Pixel Buds, Sony, JBL, "
            "Jabra…) when their case is opened. AirTags and other trackers show a rough battery state. Phones, "
            "watches and Galaxy Buds don't broadcast theirs, so nobody can read those without pairing. Devices that "
            "change their address every few minutes (AirPods, phones) can appear twice for a moment.",
            "dim", "small", wrap=True), False, False, 0)
        return outer

    def _look(self):
        if self.running():
            return self.stop()
        self.survey.set_active(True)
        self.start()

    def _enable_hp_battery(self):
        if not ui.confirm(self.app.win, "Show headphone battery levels?",
                          "This switches on BlueZ's experimental features, which is how Linux receives battery levels "
                          "from most headphones. Bluetooth restarts for a few seconds, so your headphones drop and "
                          "reconnect. You can turn it back off from the same place.", ok="Turn it on"):
            return
        self.status("Turning on headphone battery reporting…")
        su.background(lambda: su.helper("bt-battery", "on"),
                      lambda r: (self.status(r[1] if isinstance(r, tuple) else str(r)),
                                 GLib.timeout_add(6000, lambda: (self._fill_gadgets(), False)[1])))

    def _battery_row(self, part, pct, charging, in_ear=None):
        r = Gtk.Box(spacing=8)
        lab = ui.label(part, "small")
        lab.set_size_request(54, -1)
        r.pack_start(lab, False, False, 0)
        lv = ui.level(pct / 100)
        lv.set_size_request(110, 10)
        lv.set_valign(Gtk.Align.CENTER)
        lv.get_style_context().add_class("bat")
        if pct <= 20:
            lv.get_style_context().add_class("lowbat")
        r.pack_start(lv, False, False, 0)
        txt = f"{pct}%" + (" ⚡" if charging else "")
        r.pack_start(ui.label(txt, "b" if pct > 20 else "bad"), False, False, 0)
        if in_ear:
            r.pack_start(ui.label("in ear", "ok", "small"), False, False, 0)
        return r

    def _gadget_card(self, n, p, copies=1):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.get_style_context().add_class("card")
        top = Gtk.Box(spacing=10)
        em = ui.label(gd.KIND_EMOJI.get(p["kind"], "📡"))
        em.get_style_context().add_class("big")
        top.pack_start(em, False, False, 0)
        title = ui.label(p["model"], "b")
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.set_max_width_chars(28)
        rssi = n.get("rssi")
        bits = [x for x in (p.get("maker"), gd.nearness(rssi), f"{rssi} dBm" if rssi is not None else "") if x]
        if copies > 1:
            bits.append(f"×{copies}")
        sub = ui.label(" · ".join(bits), "dim", "small")
        top.pack_start(ui.vbox(title, sub, gap=1), True, True, 0)
        box.pack_start(top, False, False, 0)
        for part, pct, chg in p.get("battery") or []:
            box.pack_start(self._battery_row(part, pct, chg, (p.get("in_ear") or {}).get(part)), False, False, 0)
        tr = p.get("tracker")
        if tr is not None:
            if tr.get("battery"):
                box.pack_start(ui.label(f"Battery: {tr['battery']}", "small"), False, False, 0)
            if tr.get("away"):
                box.pack_start(ui.label("Away from its owner", "warnc", "small"), False, False, 0)
            elif "away" in tr:
                box.pack_start(ui.label("Its owner is nearby", "dim", "small"), False, False, 0)
        if p.get("fastpair") == "pairing":
            box.pack_start(ui.label("In pairing mode", "warnc", "small"), False, False, 0)
        if p.get("case_open"):
            box.pack_start(ui.label("Case is open", "dim", "small"), False, False, 0)
        if p.get("how"):
            box.pack_start(ui.label(f"Spotted by {p['how']}", "dim", "small"), False, False, 0)
        box.set_size_request(290, -1)
        box.set_valign(Gtk.Align.START)
        return box

    def _fill_gadgets(self):
        self._g_last = time.time()
        running = self.running()
        self.g_start.set_label("Stop" if running else "Look around now")
        t = time.time()
        pool = self.g_all.values() if self.g_when.get_active_id() == "session" else \
            [n for n in self.live.values() if t - n["seen"] <= 45]
        mine_macs = {(d.get("Address") or "").lower() for d in wd.own_devices()}
        devs = [n for n in pool if n.get("gadget") and self._g_keep(n, mine_macs)]
        # merge rotating-address copies of the same thing; keep the strongest signal
        merged = {}
        for n in devs:
            key = gd.fingerprint(n["gadget"], n["raw"])
            cur = merged.get(key)
            if not cur or n.get("rssi", -200) > cur[0].get("rssi", -200):
                merged[key] = (n, (cur[1] + 1) if cur else 1)
            else:
                merged[key] = (cur[0], cur[1] + 1)
        items = list(merged.values())
        counts, brands = {}, {}
        for n, _c in items:
            g = n["gadget"]
            if self.g_brand is None or self._brand(g) == self.g_brand:
                counts[g["kind"]] = counts.get(g["kind"], 0) + 1
            if self.g_filter is None or g["kind"] == self.g_filter:
                b = self._brand(g)
                if b:
                    brands[b] = brands.get(b, 0) + 1
        if not running:
            self.g_note.set_text("Not scanning. 'Look around now' shows what's nearby without saving anything; "
                                 "a drive shows it too.")
        else:
            bat = sum(1 for n, _ in items if n["gadget"].get("battery"))
            self.g_note.set_text(f"{len(items)} gadgets in range · {bat} showing their battery")

        for c in self.g_chips.get_children():
            self.g_chips.remove(c)
        def chip(kid, text):
            b = Gtk.ToggleButton(label=text, active=self.g_filter == kid)
            b.connect("toggled", lambda w, k=kid: self._g_pick(k if w.get_active() else None))
            self.g_chips.add(b)
        chip(None, f"All {sum(counts.values())}")
        for kid, name, emoji in gd.KINDS:
            if counts.get(kid):
                chip(kid, f"{emoji} {name} {counts[kid]}")
        self.g_chips.show_all()
        for c in self.g_brands.get_children():
            self.g_brands.remove(c)
        if brands:
            self.g_brands.add(ui.label("Brand:", "dim", "small"))
            for bname, cnt in sorted(brands.items(), key=lambda kv: -kv[1])[:14]:
                bt = Gtk.ToggleButton(label=f"{bname} {cnt}", active=self.g_brand == bname)
                bt.get_style_context().add_class("small")
                bt.connect("toggled", lambda w, x=bname: self._g_pick_brand(x if w.get_active() else None))
                self.g_brands.add(bt)
        self.g_brands.show_all()

        # your gear
        for c in self.g_mine.get_children():
            self.g_mine.remove(c)
        mine = wd.own_devices()
        supplies = gd.power_supplies(su.listdir, su.read)
        by_mac = {ps["mac"]: ps for ps in supplies if ps["mac"]}
        missing_hp = False
        for d in mine:
            ps = by_mac.pop((d.get("Address") or "").lower(), None)
            if ps and d.get("Battery") is None:  # e.g. the DS4: the kernel knows its battery, BlueZ doesn't
                d = dict(d, Battery=ps["battery"])
            p = gd.identify(d)
            r = Gtk.Box(spacing=10)
            r.pack_start(ui.label(gd.KIND_EMOJI.get(p["kind"], "📡")), False, False, 0)
            name = d.get("Alias") or d.get("Name") or d.get("Address")
            r.pack_start(ui.vbox(ui.label(name, "b"), ui.label("connected" if d.get("Connected") else "not connected",
                                                               "ok" if d.get("Connected") else "dim", "small"), gap=1),
                         False, False, 0)
            if p.get("battery"):
                for part, pct, chg in p["battery"]:
                    r.pack_end(self._battery_row(part, pct, chg), False, False, 0)
            elif d.get("Connected"):
                r.pack_end(ui.label("no battery info", "dim", "small"), False, False, 0)
                if p["kind"] in ("headphones", "earbuds", "speaker"):
                    missing_hp = True
            self.g_mine.pack_start(r, False, False, 0)
        for ps in supplies:
            if ps["mac"] and ps["mac"] not in by_mac:
                continue  # already shown on its Bluetooth row
            r = Gtk.Box(spacing=10)
            r.pack_start(ui.label("🎮" if "shock" in ps["name"].lower() else "🔋"), False, False, 0)
            r.pack_start(ui.vbox(ui.label(ps["name"], "b"), ui.label("connected", "ok", "small"), gap=1),
                         False, False, 0)
            r.pack_end(self._battery_row("Battery", ps["battery"], ps["charging"]), False, False, 0)
            self.g_mine.pack_start(r, False, False, 0)
        if not self.g_mine.get_children():
            self.g_mine.pack_start(ui.label("Nothing paired yet.", "dim"), False, False, 0)
        self.g_mine.show_all()
        self.g_hp.set_visible(missing_hp)

        # trackers that keep showing up as you move
        for c in self.g_follow.get_children():
            self.g_follow.remove(c)
        flagged = []
        for mac, pts in self.trk.items():
            if len(pts) < 3:
                continue
            span = pts[-1][0] - pts[0][0]
            far = max(wd.haversine((pts[0][1], pts[0][2]), (q[1], q[2])) for q in pts)
            if span >= 600 and far >= 800:
                n = next((x for x in self.live.values() if x["mac"] == mac), None)
                flagged.append((mac, n["gadget"]["model"] if n else "Tracker", span, far))
        for mac, model, span, far in flagged:
            self.g_follow.pack_start(ui.label(
                f"{model} ({mac}) has been near you for {int(span // 60)} min over {far / 1609.34:.1f} mi. If it isn't "
                "yours or a passenger's, check your car and bags. An AirTag beeps when it's been away from its owner "
                "for a while.", wrap=True), False, False, 0)
        self.g_follow_box.set_visible(bool(flagged))
        self.g_follow.show_all()

        # the cards
        for c in self.g_grid.get_children():
            self.g_grid.remove(c)
        items = [it for it in items if (self.g_filter is None or it[0]["gadget"]["kind"] == self.g_filter)
                 and (self.g_brand is None or self._brand(it[0]["gadget"]) == self.g_brand)]
        order = self.g_sort.get_active_id()
        if order == "battery":
            items.sort(key=lambda it: min([b[1] for b in it[0]["gadget"].get("battery") or []] or [999]))
        elif order == "new":
            items.sort(key=lambda it: -it[0].get("first", 0))
        elif order == "name":
            items.sort(key=lambda it: it[0]["gadget"]["model"].lower())
        else:
            items.sort(key=lambda it: (not it[0]["gadget"].get("battery"), -(it[0].get("rssi") or -200)))
        for n, copies in items[:80]:
            self.g_grid.add(self._gadget_card(n, n["gadget"], copies))
        if not items and running:
            self.g_grid.add(ui.label("Nothing matches those filters.", "dim"))
        self.g_grid.show_all()

    @staticmethod
    def _brand(g):
        return (g.get("maker") or "").split(" (")[0]

    def _g_keep(self, n, mine):
        """Everything except the category / brand chips (those count what's left)."""
        g, f = n["gadget"], {k: cb.get_active() for k, cb in self.g_flags.items()}
        bat = g.get("battery") or []
        if f["hide_mine"] and n["mac"] in mine:
            return False
        if f["battery"] and not bat:
            return False
        if f["low"] and not any(v <= 20 for _p, v, _c in bat):
            return False
        if f["worn"] and not any((g.get("in_ear") or {}).values()):
            return False
        if f["charging"] and not any(c for _p, _v, c in bat):
            return False
        if f["pairing"] and g.get("fastpair") != "pairing":
            return False
        if f["away"] and not (g.get("tracker") or {}).get("away"):
            return False
        if f["named"] and not (n.get("ssid") or "").strip():
            return False
        lim = self.g_dist.get_active_id()
        if lim and lim != "any" and (n.get("rssi") or -200) < int(lim):
            return False
        q = self.g_search.get_text().strip().lower()
        if q and q not in " ".join([g["model"], g.get("maker", ""), n["mac"], n.get("ssid") or ""]).lower():
            return False
        return True

    def _g_pick_brand(self, b):
        if self.g_brand != b:
            self.g_brand = b
            GLib.idle_add(lambda: (self._fill_gadgets(), False)[1])

    def _g_pick(self, kid):
        if self.g_filter != kid:
            self.g_filter = kid
            GLib.idle_add(lambda: (self._fill_gadgets(), False)[1])

    def _map_tab(self):
        box, b = ui.card(None)
        row = Gtk.Box(spacing=8)
        self.m_show = ui.combo([("all", "Everything"), ("wifi", "Wi-Fi only"), ("bt", "Bluetooth only"),
                                ("open", "Open networks only"), ("wpa3", "WPA3 only"), ("6g", "6 GHz only"),
                                ("drive", "This / last drive")], "all", lambda _v: self._fill_map())
        row.pack_start(ui.label("Show"), False, False, 0)
        row.pack_start(self.m_show, False, False, 0)
        self.m_style = ui.combo([("dark", "Dark map"), ("street", "Street map")], su.conf_get("wd_map", "dark"),
                                lambda v: (su.conf_set("wd_map", v), self.map.set_style(v)))
        row.pack_start(self.m_style, False, False, 0)
        row.pack_start(ui.button("Fit to dots", lambda: self.map.fit()), False, False, 0)
        row.pack_start(ui.button("📍 Find me", self.find_me, tip="Roughly where you are, from GPS if there is one, "
                                 "otherwise from the Wi-Fi around you"), False, False, 0)
        self.follow = Gtk.CheckButton(label="Follow me", active=True)
        row.pack_start(self.follow, False, False, 0)
        self.m_count = ui.label("", "dim", "small")
        row.pack_end(self.m_count, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.map = mapview.MapView(su.conf_get("wd_map", "dark"), self._picked, self._map_menu)
        self.map.set_size_request(-1, 540)
        self.town = TownFind(self.map, self._town_hint)
        row.pack_start(self.town, False, False, 0)
        b.pack_start(self.map, False, False, 0)
        legend = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=12)
        for k in wd.SEC_ORDER + ["BT", "BLE"]:
            dot = Gtk.Label()
            dot.set_markup(f"<span foreground='{wd.SEC_COLORS[k]}'>■</span> {k}")
            legend.add(dot)
        b.pack_start(legend, False, False, 0)
        self.pick_l = ui.label("Click a dot to see what it is. Drag to move, scroll to zoom, right-click to set your "
                               "spot.", "dim", "small",
                               wrap=True, sel=True)
        b.pack_start(self.pick_l, False, False, 0)
        self._map_loaded = False
        return box

    def _stats_tab(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box, b = ui.card("Wi-Fi security", "How everything you've logged is locked down.")
        self.sec_split = Split()
        b.pack_start(self.sec_split, False, False, 0)
        self.sec_rows = Gtk.Grid(column_spacing=18, row_spacing=4)
        b.pack_start(self.sec_rows, False, False, 0)
        outer.pack_start(box, False, False, 0)

        g = Gtk.Grid(column_spacing=14, row_spacing=14, column_homogeneous=True)
        box, self.band_box = ui.card("Bands")
        g.attach(box, 0, 0, 1, 1)
        box, self.ssid_box = ui.card("Most common names")
        g.attach(box, 1, 0, 1, 1)
        box, self.vendor_box = ui.card("Most common makers")
        g.attach(box, 2, 0, 1, 1)
        outer.pack_start(g, False, False, 0)

        box, b = ui.card("New finds per day", "Last 30 days.")
        self.days = Bars(130)
        b.pack_start(self.days, False, False, 0)
        outer.pack_start(box, False, False, 0)

        box, b = ui.card("Your WiGLE standing")
        self.wigle_l = ui.label("Add your WiGLE API name and token under Runs & WiGLE to see your rank.", "dim",
                                wrap=True, sel=True)
        b.pack_start(self.wigle_l, False, False, 0)
        b.pack_start(ui.hbox(ui.button("Check now", self.load_wigle_stats)), False, False, 0)
        outer.pack_start(box, False, False, 0)
        return outer

    def _runs_tab(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box, b = ui.card("Bring in runs", "Your phone's WiGLE app keeps logging too. Export a run in WiGLE "
                                          "(Database → Export to CSV), then pull it in here so everything "
                                          "ends up on one map.")
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Find runs on the phone", self.find_phone_runs), False, False, 0)
        row.pack_start(ui.button("Import a CSV file…", self.import_dialog), False, False, 0)
        row.pack_start(ui.button("Open export folder", lambda: (os.makedirs(wd.EXPORT_DIR, exist_ok=True),
                                                                su.run(["xdg-open", wd.EXPORT_DIR], timeout=3))),
                       False, False, 0)
        row.pack_start(ui.button("Export map as KML", self.export_kml,
                                 tip="Opens in Google Earth, or import it into Google My Maps"), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.phone_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        b.pack_start(self.phone_box, False, False, 0)
        outer.pack_start(box, False, False, 0)

        box, b = ui.card("Runs")
        self.runs_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b.pack_start(self.runs_box, False, False, 0)
        outer.pack_start(box, False, False, 0)

        box, b = ui.card("WiGLE account", "From wigle.net → Account → 'Show my token'. Use the API Name and API "
                                          "Token there (not your password). They're kept in your Tech Station settings, "
                                          "readable only by you.")
        name, token = wd.wigle_creds()
        self.w_name = Gtk.Entry(text=name, placeholder_text="API Name (starts with AID…)", width_chars=36)
        self.w_token = Gtk.Entry(text=token, placeholder_text="API Token", visibility=False, width_chars=36)
        self.w_token.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        b.pack_start(ui.setting_row("API Name", self.w_name), False, False, 0)
        b.pack_start(ui.setting_row("API Token", self.w_token), False, False, 0)
        self.donate = Gtk.CheckButton(label="Let WiGLE share my uploads under their commercial licence (\"donate\")",
                                      active=su.conf_get("wd_donate", False))
        self.donate.connect("toggled", lambda w: su.conf_set("wd_donate", w.get_active()))
        b.pack_start(self.donate, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Save", self.save_creds, "go"), False, False, 0)
        row.pack_start(ui.button("Open wigle.net/account", lambda: su.run(["xdg-open", "https://wigle.net/account"],
                                                                         timeout=3)), False, False, 0)
        b.pack_start(row, False, False, 0)
        outer.pack_start(box, False, False, 0)
        return outer

    # ================================================================ drive
    def _picked_radio(self, key, combo, switch):
        if self._loading or combo.get_active_id() is None:
            return
        picked = combo.get_active_id()
        su.conf_set(key, self._bt_addr.get(picked, picked) if key == "wd_bt" else picked)
        if self.running():
            switch()  # mid-scan: swap over right away, without ending the drive

    def fill_radios(self):
        """Look again for Wi-Fi cards and Bluetooth adapters (after plugging one in or out)."""
        self._loading = True
        try:
            self._fill_wifi(wd.wifi_radios())
            self._fill_bt()
        finally:
            self._loading = False
        if self.running():  # what we were on is gone, or the one you want is back
            if (self.scanner.iface if self.scanner else "") != (self.wifi.get_active_id() or ""):
                self.switch_wifi()
            path = self.bt_combo.get_active_id() or ""
            if ((self.bt.adapter, self.bt.address) if self.bt else ("", "")) != (path, self._bt_addr.get(path, "")):
                self.switch_bt()

    def _fill_wifi(self, radios):
        self.wifi.remove_all()
        for i, n, _ in radios:
            self.wifi.append(i, f"{n} · {i}")
        self.wifi.append("", "Off")
        want = su.conf_get("wd_wifi")
        if want is None or (want and want not in [r[0] for r in radios]):
            want = radios[0][0] if radios else ""
        self.wifi.set_active_id(want)

    def _fill_bt(self):
        self.bt_combo.remove_all()
        ads = wd.bt_adapters()
        for path, addr, name, busy in ads:
            self.bt_combo.append(path, f"{name} · {addr}" + ("  (headphones on this one)" if busy else ""))
        self.bt_combo.append("", "Off")
        self._bt_addr = {a[0]: a[1] for a in ads}
        want = su.conf_get("wd_bt")  # its address (older versions saved the path)
        path = "" if want == "" else next((a[0] for a in ads if want in (a[1], a[0])), ads[0][0] if ads else "")
        self.bt_combo.set_active_id(path)

    def toggle(self):
        if self.scanner or self.bt or self.gps:
            self.stop()
        else:
            self.start()

    def doing(self):
        return ("Wardriving", "The drive ends here. What it found is saved.") if self.running() and self.drive else None

    def shutdown(self):
        if self.running():
            self.stop()

    def running(self):
        return bool(self.scanner or self.bt or self.gps)

    def start(self):
        iface = self.wifi.get_active_id() or ""
        adapter = self.bt_combo.get_active_id() or ""
        if not iface and not adapter:
            return self.status("Pick a Wi-Fi card or Bluetooth adapter first.")
        self.wifi_err = self.bt_err = ""
        self._bt_miss = 0
        self.live.clear()
        self.trk.clear()
        self.g_all.clear()
        logging = not self.survey.get_active()
        self.drive = wd.Drive(self.db, time.strftime("Drive %b %d, %H:%M")) if logging else None
        self.gps = wd.Gps(self.gps_combo.get_active_id() or "auto")
        self.gps.aps_fn = self._wifi_now
        self.gps.online = self.online.get_active()
        self.gps.start()
        every = int(self.every.get_value())
        self.switch_wifi()
        self.switch_bt()
        self.timers.append(GLib.timeout_add(every * 1000, self._bt_tick))
        self.timers.append(GLib.timeout_add(1000, self._gps_tick))
        if logging and self.lid.get_active():
            self._hold_lid()
        try:
            from gi.repository import Gtk as G
            self.inhibit_cookie = self.app.inhibit(self.app.win, G.ApplicationInhibitFlags.SUSPEND |
                                                   G.ApplicationInhibitFlags.IDLE, "Wardriving")
        except Exception:  # noqa: BLE001
            self.inhibit_cookie = None
        self.go.set_label("Stop" if logging else "Stop looking")
        self.go.get_style_context().remove_class("go")
        self.go.get_style_context().add_class("danger")
        self.survey.set_sensitive(False)
        self.status("Wardriving: logging everything around you." if logging else "Looking around (not saving).")
        self.live_note.set_text("Updating every scan. New finds this drive are in bold.")
        self._counters()

    def switch_wifi(self):
        """(Re)start Wi-Fi scanning on the card that's picked now. The new one waits for the old one to let go."""
        if self.scanner:
            self.scanner.stop()
            self.last_scanner = self.scanner
        self.scanner = None
        self.wifi_err = ""  # that was about the card we just left
        iface = self.wifi.get_active_id() or ""
        if not iface:
            return
        every = int(self.every.get_value())
        self.scanner = (self.make_scanner(iface, every, self.last_scanner) if self.make_scanner else None) or \
            wd.WifiScanner(iface, every, self._got, self._scan_err, after=self.last_scanner)
        self.scanner.start()

    def switch_bt(self):
        if self.bt:
            self.bt.stop()
        self.bt = None
        self.bt_err = ""
        adapter = self.bt_combo.get_active_id() or ""
        if not adapter:
            return
        self.bt = wd.BtScanner(adapter)
        if not self.bt.start():
            self._scan_err("Bluetooth discovery wouldn't start. Is that adapter switched on? (Bluetooth page)")
            self.bt = None

    def stop(self):
        if self.scanner:
            self.scanner.stop()
            self.last_scanner = self.scanner
        if self.bt:
            self.bt.stop()
        if self.gps:
            self.gps.stop()
        for t in self.timers:
            GLib.source_remove(t)
        self.timers = []
        self.scanner = self.bt = self.gps = None
        summary = ""
        if self.drive and not self.drive.known:
            wd.delete_session(self.db, self.drive.id)  # nothing seen: don't clutter the runs list
            self.drive = None
            summary = "Stopped. Nothing was in range, so no run was saved."
        if self.drive:
            self.drive.finish()
            d = self.drive
            summary = (f"Drive saved: {len(d.known):,} seen, {d.new['WIFI']:,} new Wi-Fi, {d.new['BT']:,} new "
                       f"Bluetooth, {d.distance / 1609.34:.1f} mi.")
            self.last_drive = d.id
        self.drive = None
        self._restore_lid()
        if self.inhibit_cookie:
            self.app.uninhibit(self.inhibit_cookie)
            self.inhibit_cookie = None
        self.go.set_label("Start a drive")
        self.go.get_style_context().remove_class("danger")
        self.go.get_style_context().add_class("go")
        self.survey.set_sensitive(True)
        self.status(summary or "Stopped.")
        self._counters()
        self._fill_runs()
        self._map_loaded = False

    def _got(self, nets):
        if not self.running():
            return
        fix = self.gps.fresh() if self.gps else None
        if self.drive:
            self.drive.add(nets, fix)
            self.drive.move(fix)
        t = time.time()
        for n in nets:
            n["seen"] = t
            if n.get("raw") is not None:
                n["gadget"] = gd.identify(n["raw"])
                prev = self.g_all.get(n["mac"])
                n["first"] = prev["first"] if prev else t
                self.g_all[n["mac"]] = n
                tr = n["gadget"].get("tracker")
                if tr is not None and fix and (tr.get("away") or n["gadget"]["model"] in ("Tile", "Galaxy SmartTag")):
                    self.trk.setdefault(n["mac"], []).append((t, fix["lat"], fix["lon"]))
            key = (n["mac"], n["type"])
            old = self.live.get(key)
            if old and old.get("new"):
                n["new"] = True
            self.live[key] = n
        for fn in list(self.listeners):
            try:
                fn(nets, fix)
            except Exception as e:  # noqa: BLE001 — an add-on's bug mustn't stop a drive
                print("wardrive listener:", e)
        if nets and nets[0]["type"] == "WIFI" and self.wifi_err.startswith("Wi-Fi"):
            self.wifi_err = ""
        self._fill_live()
        self._counters()
        if self.tabs.get_visible_child_name() == "gadgets" and time.time() - self._g_last > 2.5:
            self._fill_gadgets()
        if self.tabs.get_visible_child_name() == "map" and self.drive and fix:
            self._fill_map(quick=True)

    def _wifi_now(self):
        """Called from the GPS thread: the Wi-Fi heard in the last 30 s."""
        try:
            t = time.time()
            nets = [n for n in list(self.live.values()) if n["type"] == "WIFI" and t - n["seen"] < 30]
        except RuntimeError:
            return []
        return nets or wd.nm_scan()

    def _scan_err(self, text):
        if "(-16)" in text:
            text = "this card is busy with another scan (usually Linux looking for networks). Trying again…"
        if text.startswith("Bluetooth"):
            self.bt_err = text
        else:
            self.wifi_err = text if text.startswith("No password") else "Wi-Fi: " + text
        self.err_l.set_text(self.err)

    @property
    def err(self):
        """What's wrong right now, if anything. Each radio keeps its own, so one can't hide or outlive the other's."""
        return "\n".join(x for x in (self.wifi_err, self.bt_err) if x)

    def _bt_tick(self):
        try:  # GTK drops a timer for good if it raises, and Bluetooth would go quiet for the rest of the scan
            if self.bt:
                objs = wd.bluez_objects()
                self._bt_check(objs)
                if self.bt:
                    self._got(self.bt.poll(objs))
        except Exception as e:  # noqa: BLE001
            print("wardrive bluetooth:", e)
        return True

    def _bt_check(self, objs):
        """Adapters get unplugged and Bluetooth gets restarted, even mid-scan. Notice, and carry on listening."""
        there = {i["org.bluez.Adapter1"].get("Address") for i in objs.values() if "org.bluez.Adapter1" in i}
        if not there:
            return  # Bluetooth is restarting
        want = su.conf_get("wd_bt")
        if not self.bt.present(objs) or (want in there and want != self.bt.address):
            self._bt_miss += 1
            if self._bt_miss >= 2:
                self._bt_miss = 0
                self.fill_radios()
        else:
            self._bt_miss = 0
            self.bt.keep_going(objs)

    def _gps_tick(self):
        if not self.gps:
            return False
        f = self.gps.fresh()
        v, s = self.tile["gps"]
        if f:
            v.set_text(f"±{f['acc']:.0f} m")
            src = {"phone": "phone", "gpsd": "GPS puck", "wifi": "Wi-Fi · " + f.get("via", "")}.get(f["src"], f["src"])
            s.set_text(f"{f['lat']:.5f}, {f['lon']:.5f} · {src}")
            if self.drive:
                self.drive.move(f)
            if self.tabs.get_visible_child_name() == "map":
                follow = self.follow.get_active() and self.drive is not None
                if follow and self.map.z < 15:
                    self.map.center_on(f["lat"], f["lon"], 16)  # first fix of a drive: street level
                self.map.set_me(f["lat"], f["lon"], f["acc"], follow=follow)
                if self.drive:
                    self.map.set_track(wd.track(self.db, self.drive.id))
        else:
            v.set_text("No fix")
            s.set_text(self.gps.state)
        return True

    # ================================================================ lid
    def _hold_lid(self):
        g = su.gsettings(LID_SCHEMA)
        if not g:
            return
        try:
            old = {k: g.get_string(k) for k in LID_KEYS if g.props.settings_schema.has_key(k)}
            if any(v != "nothing" for v in old.values()):
                su.conf_set("wd_lid_restore", old)
            for k in old:
                g.set_string(k, "nothing")
        except Exception as e:  # noqa: BLE001
            print("lid:", e)

    def _restore_lid(self):
        old = su.conf_get("wd_lid_restore")
        if not old:
            return
        g = su.gsettings(LID_SCHEMA)
        try:
            for k, v in old.items():
                if g:
                    g.set_string(k, v)
        except Exception as e:  # noqa: BLE001
            print("lid restore:", e)
        su.conf_set("wd_lid_restore", None)

    # ================================================================ views
    def _counters(self):
        around = [n for n in self.live.values() if time.time() - n["seen"] < 45]
        v, s = self.tile["around"]
        if self.running():
            wifi = sum(1 for n in around if n["type"] == "WIFI")
            v.set_text(f"{wifi} Wi-Fi · {len(around) - wifi} BT")
            op = sum(1 for n in around if n["type"] == "WIFI" and wd.sec_class(n.get("auth")) in ("Open", "OWE"))
            g6 = sum(1 for n in around if wd.band(n.get("freq")) == "6 GHz")
            s.set_text(f"{op} open · {g6} on 6 GHz")
        else:
            v.set_text("–")
            s.set_text("Not scanning")
        v, s = self.tile["drive"]
        if self.drive:
            d = self.drive
            v.set_text(f"{d.new['WIFI'] + d.new['BT']:,} new")
            s.set_text(f"{len(d.known):,} seen · {d.distance / 1609.34:.1f} mi")
        else:
            v.set_text("–")
            s.set_text("Survey mode: nothing saved" if self.running() else "No drive running")
        if not self.gps:
            v2, s2 = self.tile["gps"]
            v2.set_text("Off")
            s2.set_text("Starts with a drive")
        v, s = self.tile["all"]
        wifi = self.db.execute("SELECT COUNT(*) FROM networks WHERE type='WIFI'").fetchone()[0]
        bt = self.db.execute("SELECT COUNT(*) FROM networks WHERE type!='WIFI'").fetchone()[0]
        v.set_text(f"{wifi:,} Wi-Fi")
        s.set_text(f"{bt:,} Bluetooth · {self.db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]} runs")
        self.err_l.set_text(self.err)

    def _fill_live(self):
        q = self.filter.get_text().strip().lower()
        self.store.clear()
        t, called = time.time(), dn.saved()
        for n in self.live.values():
            if t - n["seen"] > 45:
                continue
            kind = n["type"]
            if kind == "WIFI" and not self.f_wifi.get_active():
                continue
            if kind != "WIFI" and not self.f_bt.get_active():
                continue
            sec = wd.sec_class(n.get("auth"), kind)
            if self.f_open.get_active() and sec not in ("Open", "OWE"):
                continue
            maker = wd.maker(n)
            name = dn.title(n, called.get(n["mac"]))
            if q and q not in name.lower() and q not in n["mac"] and q not in maker.lower():
                continue
            pct = max(0, min(100, int((n.get("rssi", -100) + 95) * 100 / 60)))
            where = f"{wd.band(n['freq'])} · ch {n['channel']}" if kind == "WIFI" else ("BLE" if kind == "BLE" else "Classic")
            self.store.append([pct, f"{n.get('rssi', -100)} dBm", name, n["mac"], maker, where, sec,
                               {"WIFI": "Wi-Fi", "BT": "Bluetooth", "BLE": "Bluetooth LE"}[kind],
                               wd.SEC_COLORS.get(sec, "#cccccc"), 800 if n.get("new") else 400])

    def _tab_shown(self):
        name = self.tabs.get_visible_child_name()
        if name == "gadgets":
            self._fill_gadgets()
        if name == "map" and not self._map_loaded:
            self._fill_map()
            home = wd.my_spot()
            if not self.map.points and home:
                self.map.center_on(home["lat"], home["lon"], 16)
                self.map.set_me(home["lat"], home["lon"], None)
            else:
                GLib.timeout_add(120, lambda: (self.map.fit(), False)[1])  # once it knows its size
        elif name == "stats":
            self._fill_stats()
        elif name == "runs":
            self._fill_runs()

    def refresh(self):
        self._counters()
        self._tab_shown()

    def _fill_map(self, quick=False):
        show = self.m_show.get_active_id() or "all"
        kinds = {"wifi": ("WIFI",), "bt": ("BT", "BLE")}.get(show, ("WIFI", "BT", "BLE"))
        secs = {"open": ("Open", "OWE"), "wpa3": ("WPA3", "WPA2/3")}.get(show)
        if show in ("open", "wpa3", "6g"):
            kinds = ("WIFI",)
        rows = wd.points(self.db, kinds, secs)
        if show == "6g":
            rows = [r for r in rows if (r[10] or 0) >= 5925]
        sid = self.drive.id if self.drive else getattr(self, "last_drive", None)
        if show == "drive":
            if sid is None:
                last = self.db.execute("SELECT id FROM sessions WHERE kind='live' ORDER BY started DESC LIMIT 1").fetchone()
                sid = last[0] if last else None
            macs = {r[0] for r in self.db.execute("SELECT DISTINCT mac FROM sightings WHERE session=?", (sid,))}
            rows = [r for r in rows if r[3] in macs]
        pts = [(r[0], r[1], rgb(r[5] if r[5] != "WIFI" else r[2]), r) for r in rows]
        self.map.set_points(pts)
        self.map.set_track(wd.track(self.db, sid) if sid else [])
        self.m_count.set_text(f"{len(pts):,} on the map")
        self._map_loaded = True

    def find_me(self):
        f = self.gps.fresh() if self.gps else None
        if f:
            return self._show_me(f, "GPS" if f["src"] != "wifi" else "Wi-Fi · " + f.get("via", ""))
        self.status("Working out where you are from the Wi-Fi around you…")
        online = self.online.get_active()

        def work():
            return wd.locate(self._wifi_now(), online=online)

        def done(r):
            fix, how = r if isinstance(r, tuple) else (None, str(r))
            if fix:
                return self._show_me(fix, how)
            home = wd.my_spot()
            if home:
                self._show_me({"lat": home["lat"], "lon": home["lon"], "acc": 0}, "your saved spot")
                return self.status(f"Couldn't place you from Wi-Fi ({how}), so this is your saved spot.")
            self.status(f"Couldn't place you from Wi-Fi: {how}. Right-click the map where you are to save your spot.")
        su.background(work, done)

    def _show_me(self, f, how):
        self.map.set_me(f["lat"], f["lon"], f.get("acc") or None)
        self.map.center_on(f["lat"], f["lon"], 17 if (f.get("acc") or 0) < 60 else 16)
        acc = f" (±{f['acc']:.0f} m)" if f.get("acc") else ""
        self.status(f"You're about here{acc}, from {how}.")

    def show_spot(self, lat, lon, acc, text):
        """Opens the map on a place another page knows about (where headphones were last used)."""
        self.tabs.set_visible_child_name("map")
        self.map.set_me(lat, lon, acc)
        self.map.center_on(lat, lon, 17)
        self.status(text)

    def _town_hint(self):
        self.follow.set_active(False)  # or GPS would pull the map straight back
        return "Right-click where you are to save your spot"

    def _map_menu(self, lat, lon, ev):
        m = Gtk.Menu()

        def item(text, fn):
            it = Gtk.MenuItem(label=text)
            it.connect("activate", lambda *_: fn())
            m.append(it)
        item("I'm here (save as my spot)", lambda: (su.background(lambda: wd.save_spot(lat, lon, self._wifi_now())),
                                                     self.map.set_me(lat, lon, None),
                                                     self.status("Saved as your spot. This PC will know it by its Wi-Fi from now on.")))
        if su.conf_get("wd_home"):
            item("Forget my saved spot", lambda: (su.conf_set("wd_home", None), self.status("Saved spot forgotten.")))
        item("Copy coordinates", lambda: (Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(f"{lat:.6f}, {lon:.6f}", -1),
                                          self.status(f"Copied {lat:.6f}, {lon:.6f}")))
        m.show_all()
        m.popup_at_pointer(ev)

    def _picked(self, r):
        if not r:
            self.pick_l.set_text("Click a dot to see what it is. Drag to move, scroll to zoom.")
            return
        lat, lon, sec, mac, ssid, typ, rssi, first, maker, ch, freq = r
        kind = {"WIFI": "Wi-Fi", "BT": "Bluetooth", "BLE": "Bluetooth LE"}[typ]
        where = f" · {wd.band(freq)} ch {ch}" if typ == "WIFI" and freq else ""
        self.pick_l.set_markup(
            f"<b>{GLib.markup_escape_text(ssid or '(hidden)' if typ == 'WIFI' else ssid or '(no name)')}</b>  "
            f"<span foreground='{wd.SEC_COLORS.get(sec if typ == 'WIFI' else typ, '#ccc')}'>{sec}</span>  ·  "
            f"{kind}{where}  ·  <tt>{mac}</tt>  ·  {GLib.markup_escape_text(maker or 'unknown maker')}  ·  best {rssi} dBm  ·  "
            f"first seen {time.strftime('%b %d %Y, %H:%M', time.localtime(first))}  ·  {lat:.5f}, {lon:.5f}")

    def _fill_stats(self):
        s = wd.stats(self.db)
        sec = s["sec"]
        total = sum(sec.values()) or 1
        self.sec_split.set([(k, sec.get(k, 0), rgb(k)) for k in wd.SEC_ORDER if sec.get(k)])
        for c in self.sec_rows.get_children():
            self.sec_rows.remove(c)
        explain = {"Open": "no password at all", "OWE": "\"Enhanced Open\": no password, but encrypted",
                   "WEP": "broken since 2001, cracks in minutes", "WPA": "old, weak (TKIP)",
                   "WPA2": "the normal password kind", "WPA2/3": "WPA3 with WPA2 fallback for old devices",
                   "WPA3": "newest, strongest", "Enterprise": "per-user logins (work, school, hotels)"}
        i = 0
        for k in wd.SEC_ORDER:
            n = sec.get(k, 0)
            if not n:
                continue
            dot = Gtk.Label(xalign=0)
            dot.set_markup(f"<span foreground='{wd.SEC_COLORS[k]}'>■</span> <b>{k}</b>")
            self.sec_rows.attach(dot, 0, i, 1, 1)
            self.sec_rows.attach(ui.label(f"{n:,}", x=1), 1, i, 1, 1)
            self.sec_rows.attach(ui.label(f"{n * 100 / total:.0f}%", "dim", x=1), 2, i, 1, 1)
            self.sec_rows.attach(ui.label(explain[k], "dim", "small"), 3, i, 1, 1)
            i += 1
        if not i:
            self.sec_rows.attach(ui.label("Nothing logged yet.", "dim"), 0, 0, 1, 1)
        self.sec_rows.show_all()

        def fill(box, rows, keep_title=True):
            kids = box.get_children()
            for c in kids[1:] if keep_title else kids:
                box.remove(c)
            for name, n in rows:
                r = Gtk.Box(spacing=8)
                lab = ui.label(name)
                lab.set_ellipsize(Pango.EllipsizeMode.END)
                r.pack_start(lab, True, True, 0)
                r.pack_end(ui.label(f"{n:,}", "dim"), False, False, 0)
                box.pack_start(r, False, False, 0)
            if not rows:
                box.pack_start(ui.label("–", "dim"), False, False, 0)
            box.show_all()
        fill(self.band_box, [(k, v) for k, v in s["band"].items()] + [("Hidden names", s["hidden"])])
        fill(self.ssid_box, s["ssids"])
        fill(self.vendor_box, [(v[:34], n) for v, n in s["vendors"]])
        self.days.set(s["days"])

    def _fill_runs(self):
        for c in self.runs_box.get_children():
            self.runs_box.remove(c)
        rows = wd.stats(self.db)["sessions"]
        if not rows:
            self.runs_box.pack_start(ui.label("No runs yet. Start a drive or import one.", "dim"), False, False, 0)
        for sid, kind, name, started, ended, dist, nw, nb, seen, uploaded in rows:
            r = Gtk.Box(spacing=10)
            icon = "🚗" if kind == "live" else "📱"
            when = time.strftime("%a %b %d, %H:%M", time.localtime(started))
            mins = f" · {int((ended - started) // 60)} min" if ended and kind == "live" else ""
            miles = f" · {dist / 1609.34:.1f} mi" if dist else ""
            title = ui.label(f"{icon}  {when}", "b")
            src = (name or "")[:48] + " · " if kind == "import" else ""
            sub = ui.label(f"{src}{mins.lstrip(' ·')}{miles} · {seen or 0:,} seen · {nw or 0:,} new Wi-Fi · "
                           f"{nb or 0:,} new BT", "dim", "small")
            left = ui.vbox(title, sub, gap=1)
            r.pack_start(left, True, True, 0)
            if self.drive and sid == self.drive.id:
                r.pack_end(ui.label("running now", "warnc", "small"), False, False, 0)
            elif kind == "live":
                if uploaded:
                    r.pack_end(ui.label("✔ on WiGLE", "ok", "small"), False, False, 0)
                else:
                    r.pack_end(ui.button("Upload to WiGLE", lambda s=sid: self.upload(s)), False, False, 0)
                r.pack_end(ui.button("Save CSV", lambda s=sid: self.export(s)), False, False, 0)
            if not (self.drive and sid == self.drive.id):
                x = ui.button("✕", lambda s=sid: self.delete_run(s), tip="Delete this run (networks you'd seen "
                              "elsewhere stay)")
                r.pack_end(x, False, False, 0)
            r.pack_end(ui.button("Map", lambda s=sid: self.show_run(s)), False, False, 0)
            self.runs_box.pack_start(r, False, False, 4)
        self.runs_box.show_all()

    # ================================================================ actions
    def show_run(self, sid):
        self.last_drive = sid
        self.m_show.set_active_id("drive")
        self.tabs.set_visible_child_name("map")
        self._fill_map()
        GLib.timeout_add(120, lambda: (self.map.fit(), False)[1])

    def delete_run(self, sid):
        if not ui.confirm(self.app.win, "Delete this run?", "Its sightings and route are removed. Networks only this "
                          "run found are removed too; ones you've seen on other runs stay.", ok="Delete", danger=True):
            return
        wd.delete_session(self.db, sid)
        self._fill_runs()
        self._counters()
        self._map_loaded = False
        self.status("Run deleted.")

    def export(self, sid):
        path, n = wd.export_session(self.db, sid)
        if not n:
            return self.status("That drive has nothing with a GPS position to export.")
        self.status(f"Saved {n:,} sightings to {path}")
        return path

    def upload(self, sid):
        name, token = wd.wigle_creds()
        if not name or not token:
            self.tabs.set_visible_child_name("runs")
            return self.status("Add your WiGLE API name and token first (below).")
        path, n = wd.export_session(self.db, sid)
        if not n:
            return self.status("That drive has nothing with a GPS position to upload.")
        self.status(f"Uploading {n:,} sightings to WiGLE…")

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            if ok:
                self.db.execute("UPDATE sessions SET uploaded=? WHERE id=?", (time.time(), sid))
                self.db.commit()
                self._fill_runs()
            self.status(msg)
        su.background(lambda: wd.wigle_upload(path, self.donate.get_active()), done)

    def save_creds(self):
        wd.save_wigle_creds(self.w_name.get_text(), self.w_token.get_text())
        self.status("WiGLE details saved.")

    def load_wigle_stats(self):
        if not wd.wigle_creds()[0]:
            return self.status("Add your WiGLE API name and token under Runs & WiGLE first.")
        self.wigle_l.set_text("Asking WiGLE…")

        def done(j):
            if not isinstance(j, dict) or j.get("error") or not j.get("success", True):
                self.wigle_l.set_text("Couldn't get your stats: " + str((j or {}).get("error") or
                                                                       (j or {}).get("message") or j)[:200])
                return
            st = j.get("statistics") or j
            bits = []
            for key, label in (("rank", "Rank"), ("monthRank", "Rank this month"),
                               ("discoveredWiFiGPS", "Wi-Fi you discovered (with GPS)"),
                               ("discoveredBtGPS", "Bluetooth you discovered (with GPS)"),
                               ("totalWiFiLocations", "Wi-Fi sightings")):
                if key in st and st[key] not in (None, ""):
                    v = st[key]
                    bits.append(f"{label}: {v:,}" if isinstance(v, int) else f"{label}: {v}")
            user = j.get("user") or st.get("userName") or ""
            self.wigle_l.set_text((f"{user}\n" if user else "") + ("\n".join(bits) or str(st)[:300]))
        su.background(wd.wigle_stats, done)

    def import_dialog(self):
        d = Gtk.FileChooserDialog(title="Import a WiGLE CSV", transient_for=self.app.win,
                                  action=Gtk.FileChooserAction.OPEN)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Import", Gtk.ResponseType.OK)
        d.set_select_multiple(True)
        f = Gtk.FileFilter()
        f.set_name("WiGLE / CSV files")
        for pat in ("*.csv", "*.csv.gz", "*.CSV"):
            f.add_pattern(pat)
        d.add_filter(f)
        paths = d.get_filenames() if d.run() == Gtk.ResponseType.OK else []
        d.destroy()
        if paths:
            self._import(paths)

    def _import(self, paths):
        self.status("Importing…")

        def work():
            msgs = []
            db = wd.connect()
            for p in paths:
                msgs.append(wd.import_file(p, db)[1])
            db.close()
            return msgs

        def done(msgs):
            self.status(" · ".join(msgs) if isinstance(msgs, list) else str(msgs))
            self._map_loaded = False
            self._counters()
            self._tab_shown()
        su.background(work, done)

    def find_phone_runs(self):
        for c in self.phone_box.get_children():
            self.phone_box.remove(c)
        dev = adb.find("phone")
        serial = dev["serial"] if dev else None
        if not serial:
            self.phone_box.pack_start(ui.label("Phone not connected (USB debugging on, and allow this PC).", "warnc"),
                                      False, False, 0)
            self.phone_box.show_all()
            return
        self.phone_box.pack_start(ui.label("Looking…", "dim"), False, False, 0)
        self.phone_box.show_all()

        def done(found):
            for c in self.phone_box.get_children():
                self.phone_box.remove(c)
            if isinstance(found, Exception) or not found:
                self.phone_box.pack_start(ui.label(
                    "No WiGLE exports on the phone. In WiGLE: ☰ → Database → Export to CSV (or share a run "
                    "and save it to Downloads), then look again.", "dim", wrap=True), False, False, 0)
            else:
                imported = {r[0] for r in self.db.execute("SELECT name FROM sessions WHERE kind='import'")}
                for path, size in found:
                    base = os.path.basename(path)
                    r = Gtk.Box(spacing=8)
                    r.pack_start(ui.label(base, "mono"), True, True, 0)
                    r.pack_start(ui.label(su.human(size), "dim"), False, False, 0)
                    if base in imported:
                        r.pack_end(ui.label("imported", "ok", "small"), False, False, 0)
                    else:
                        r.pack_end(ui.button("Import", lambda p=path: self.pull(serial, p)), False, False, 0)
                    self.phone_box.pack_start(r, False, False, 0)
                if len([1 for p, _ in found if os.path.basename(p) not in imported]) > 1:
                    self.phone_box.pack_start(ui.hbox(ui.button("Import all new", lambda: [
                        self.pull(serial, p) for p, _ in found if os.path.basename(p) not in imported])),
                        False, False, 0)
            self.phone_box.show_all()
        su.background(lambda: wd.phone_csvs(serial), done)

    def pull(self, serial, remote):
        dest_dir = os.path.join(wd.EXPORT_DIR, "from phone")
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, os.path.basename(remote))
        self.status(f"Copying {os.path.basename(remote)} from the phone…")

        def work():
            rc, out, err = su.run(["adb", "-s", serial, "pull", remote, dest], timeout=300)
            if rc != 0 and not su.FAKE:
                return [f"Couldn't copy it: {(err or out).strip()[:160]}"]
            return [wd.import_file(dest)[1]]

        def done(msgs):
            self.status(" · ".join(msgs) if isinstance(msgs, list) else str(msgs))
            self._map_loaded = False
            self._counters()
            self.find_phone_runs()
        su.background(work, done)

    def export_kml(self):
        p = wd.export_kml(self.db)
        self.status(f"Saved {p}")


