"""The Scan Lab page. It runs inside Tech Station and borrows its Wardriving scanner (same radios, same
password prompt), so this only has to decide what's interesting and show it."""
import csv
import os
import subprocess
import time

from gi.repository import GLib, GObject, Gtk, Pango

import broadcast as bc
import devnames as dn
import mapview
import places
import privacy
import sysutil as su
import ui
import wardrive as wd
from pages.townfind import TownFind

from . import groups as gr
from . import hearing as hr
from . import monitor as mon
from . import planes as pl
from . import signatures as sg
from . import sorting as so

PLANE_EVERY = 10        # seconds between plane updates (the feeds allow 1 a second; no need to push it)
BANDS = [("2", "2.4 GHz only (quickest, best for Flock)"), ("25", "2.4 + 5 GHz"), ("256", "2.4 + 5 + 6 GHz")]
PLACE_EVERY = 45        # how often to work out where you are from Wi-Fi when there's no GPS (on this PC)
ASK_EVERY = 10 * 60     # how often it may ask online about a place it doesn't know, if you allowed that
DOCS = os.path.join(su.HOME, "Documents", "Scan Lab")


def rgb(hex_colour):
    return mapview.hex_rgb(hex_colour)


def near(rssi):
    if rssi >= -55:
        return "right next to you"
    if rssi >= -68:
        return "a few metres away"
    return "nearby" if rssi >= -80 else "far off"


def ago(t):
    d = time.time() - t
    return "just now" if d < 20 else (f"{int(d)} s ago" if d < 90 else f"{int(d // 60)} min ago")


class ScanLabPage(ui.Page):
    id = "scanlab"
    title = "Scan Lab"
    icon = "find-location-symbolic"
    poll_ms = 2000

    def __init__(self, app):
        super().__init__(app)
        self.watch = sg.Watcher()
        self.sorter = so.Sorter()
        self.loiter = pl.Loiter()
        self.planes = []
        self.p_time = 0          # when the plane list was last updated
        self.p_feed = ""
        self.p_err = ""
        self.p_busy = False
        self.p_next = 0          # not before this time (backs off when the feeds complain)
        self.p_fails = 0
        self.told = {}           # plane hex -> when you were last told about it
        self.place = None        # (lat, lon, how, time)
        self.place_next = 0
        self.place_busy = False
        self.no_place = False    # looked, and the Wi-Fi around here couldn't say
        self.elsewhere = False   # the Wi-Fi here has nothing in common with your saved spot
        self.asked = 0           # when it last asked online
        self.others = 0          # how many Wi-Fi channels Linux hears with your other card
        self.told_replug = False
        self.p_blocked = ""      # planes aren't being asked for, because you said not to go online
        self.visible = False
        self.sel = None          # selected plane's hex
        self._only_quiet = self._only_busy = False
        self._drawn = None
        self._wd = None
        self._mine = (0, set())
        self._fitted = False
        self._mon_note = ""
        self._mon_quiet = False
        self._ifaces = None
        self._since = 0          # when this scan started

        self.header("Scan Lab", "Spots police, surveillance, drone and tracker signals around you, and the planes "
                                "overhead. The Wi-Fi and Bluetooth side only listens; it never connects to anything.")
        self._tiles()
        self._controls()
        self.tabs = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=90)
        self.tabs.set_vhomogeneous(False)
        sw = Gtk.StackSwitcher(stack=self.tabs)
        sw.set_halign(Gtk.Align.START)
        self.body.pack_start(sw, False, False, 0)
        self.body.pack_start(self.tabs, False, False, 0)
        self.tabs.add_titled(self._around_tab(), "around", "Around you")
        self.tabs.add_titled(self._flag_tab(), "flags", "Flagged")
        self.tabs.add_titled(self._plane_tab(), "planes", "Planes")
        self.tabs.add_titled(self._map_tab(), "map", "Map")
        self.tabs.add_titled(self._about_tab(), "about", "What it can't see")
        self.tabs.connect("notify::visible-child-name", lambda *_: self._redraw(force=True))
        GLib.idle_add(self._hook)                              # once every page exists
        GLib.timeout_add_seconds(2, self._plane_tick)

    # ================================================================ layout
    def _tiles(self):
        grid = Gtk.Grid(column_spacing=14, row_spacing=14, column_homogeneous=True)
        self.tile = {}
        for i, (k, n) in enumerate((("flag", "Flagged around you"), ("plane", "Planes nearby"),
                                    ("cop", "Police / government planes"), ("me", "Your position"))):
            box, _ = ui.card()
            v, s = ui.label("–", "big"), ui.label("", "dim", "small", wrap=True)
            v.set_ellipsize(Pango.EllipsizeMode.END)
            s.set_max_width_chars(32)
            for w in (ui.label(n, "dim", "small"), v, s):
                box.pack_start(w, False, False, 0)
            self.tile[k] = (v, s)
            grid.attach(box, i, 0, 1, 1)
        self.body.pack_start(grid, False, False, 0)

    def _controls(self):
        box, b = ui.card()
        row = Gtk.Box(spacing=10)
        self.go = ui.button("Start scanning", self.toggle, "go")
        self.go.set_size_request(170, 40)
        row.pack_start(self.go, False, False, 0)
        self.note = ui.label("", "dim", "small", wrap=True)
        row.pack_start(self.note, True, True, 0)
        b.pack_start(row, False, False, 0)
        warn = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)  # these show even when the settings are folded
        b.pack_start(warn, False, False, 0)
        fold = Gtk.Expander(label="Settings: which card, monitor mode, planes and alerts",
                            expanded=su.conf_get("scanlab_settings_open", False))
        fold.connect("notify::expanded", lambda w, _p: su.conf_set("scanlab_settings_open", w.get_expanded()))
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8)
        fold.add(inner)
        b.pack_start(fold, False, False, 0)
        self.radios = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)  # filled in _hook
        inner.pack_start(self.radios, False, False, 0)
        self.sw_mon = ui.switch(su.conf_get("scanlab_monitor", False), self._monitor_on)
        self.mon_bands = ui.combo(BANDS, su.conf_get("scanlab_bands", "25"), self._bands)
        right = Gtk.Box(spacing=10)
        self.mon_bands.set_valign(Gtk.Align.CENTER)
        self.sw_mon.set_valign(Gtk.Align.CENTER)
        right.pack_start(self.mon_bands, False, False, 0)
        right.pack_start(self.sw_mon, False, False, 0)
        inner.pack_start(ui.setting_row("Monitor mode", right,
                                    "Hears what a normal scan can't: quiet Flock cameras, drones on Wi-Fi, and someone "
                                    "kicking devices off a network. That card can't be online meanwhile. If it's the one "
                                    "you're online with, Scan Lab offers to move you to the other card first."),
                     False, False, 0)
        self.mon_l = ui.hideable(ui.label("", "small", wrap=True))
        warn.pack_start(self.mon_l, False, False, 0)
        self.fix_box = ui.hbox(ui.label("A Wi-Fi card is stuck in monitor mode, so it can't go online.", "warnc", "small"),
                               ui.button("Put it back to normal", self._unstick))
        ui.hideable(self.fix_box)
        warn.pack_start(self.fix_box, False, False, 0)
        self.sw_planes = ui.switch(su.conf_get("scanlab_planes", False), self._planes_on)
        inner.pack_start(ui.setting_row("Show planes", self.sw_planes,
                                    "Asks adsb.fi (or adsb.lol if it's down) which planes are around, every 10 seconds "
                                    "while this page is open or a scan is running. They see your internet address and a "
                                    "box about 15 miles wide that you're somewhere inside, never your spot. Off = nothing "
                                    "is sent."), False, False, 0)
        self.stuck_l = ui.label("", "warnc", wrap=True)
        self.stuck_b = ui.hideable(ui.button("Keep it for listening", lambda: self._listen_only(True), "go"))
        self.stuck_box = ui.hideable(ui.hbox(self.stuck_l, self.stuck_b, expand_first=True))
        warn.pack_start(self.stuck_box, False, False, 0)
        self.where_l = ui.label("", "warnc", "small", wrap=True)
        self.where_yes = ui.hideable(ui.button("Yes, I'm there", self._at_spot, tip="Remembers the Wi-Fi here, on this PC only"))
        self.where_ask = ui.hideable(ui.button("Look it up once", self._look_up, tip="Sends the addresses of routers near you "
                                               "to beaconDB, this one time, and remembers the answer"))
        self.where_box = ui.hbox(self.where_l, self.where_yes, ui.button("Set my spot", self._ask_spot), self.where_ask,
                                 expand_first=True)
        ui.hideable(self.where_box)
        warn.pack_start(self.where_box, False, False, 0)
        self.sw_alert = ui.switch(su.conf_get("scanlab_alert", True), lambda v: su.conf_set("scanlab_alert", v))
        inner.pack_start(ui.setting_row("Tell me when something shows up", self.sw_alert,
                                    "A desktop notification for probable and strong flags, and for police or government "
                                    "planes within 5 miles. Never for weak guesses."), False, False, 0)
        self.body.pack_start(box, False, False, 0)

    def _around_tab(self):
        """Everything it hears, flagged or not, so a working scan never looks like a dead one."""
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        again = lambda *_: self._redraw(force=True)  # noqa: E731
        row = Gtk.Box(spacing=8)
        self.a_find = Gtk.SearchEntry(placeholder_text="Filter by name, address, maker or flag")
        self.a_find.connect("search-changed", again)
        row.pack_start(self.a_find, True, True, 0)
        self.a_kind = ui.combo([("all", "Wi-Fi and Bluetooth"), ("wifi", "Wi-Fi only"), ("bt", "Bluetooth only")], "all", again)
        self.a_order = ui.combo([("signal", "Closest first"), ("new", "Newest first"), ("name", "A–Z")],
                                su.conf_get("scanlab_around_sort", "signal"),
                                lambda v: (su.conf_set("scanlab_around_sort", v), again()))
        self.a_as = ui.combo([("groups", "By type"), ("list", "Full list")], su.conf_get("scanlab_around_as", "groups"),
                             lambda v: (su.conf_set("scanlab_around_as", v), again()))
        for w in (self.a_kind, self.a_order, self.a_as):
            row.pack_start(w, False, False, 0)
        outer.pack_start(row, False, False, 0)
        row = Gtk.Box(spacing=10)
        self.a_note = ui.label("", "dim", "small", wrap=True)
        row.pack_start(self.a_note, True, True, 0)
        self.a_all = ui.button("Open all", self._groups_all)
        self.a_empty = Gtk.CheckButton(label="Show empty types", active=su.conf_get("scanlab_empty_groups", False))
        self.a_empty.connect("toggled", lambda w: (su.conf_set("scanlab_empty_groups", w.get_active()), again()))
        for w in (self.a_all, self.a_empty):
            row.pack_end(ui.hideable(w), False, False, 0)
        outer.pack_start(row, False, False, 0)
        self.groups = ui.hideable(gr.Groups(on_named=again))
        outer.pack_start(self.groups, False, False, 0)
        box, b = ui.card(None)
        self.a_box = box
        outer.pack_start(box, False, False, 0)
        # rank (flagged first, then signal), flag, flag colour, signal, dBm text, name, address, maker, where, security,
        # security colour, type, the type's short code
        self.a_store = Gtk.ListStore(float, str, str, int, str, str, str, str, str, str, str, str, str)
        tv = self.a_view = Gtk.TreeView(model=self.a_store)

        def col(title, cell, sort=None, expand=False, width=0, **attrs):
            c = Gtk.TreeViewColumn(title, cell, **attrs)
            c.set_resizable(True)
            c.set_expand(expand)
            if width:
                c.set_min_width(width)
            if sort is not None:
                c.set_sort_column_id(sort)
            tv.append_column(c)
        cut = Pango.EllipsizeMode.END
        col("Flag", Gtk.CellRendererText(weight=700, ellipsize=cut), 0, width=150, text=1, foreground=2)
        col("Signal", Gtk.CellRendererText(), 3, width=80, text=4)
        col("Name", Gtk.CellRendererText(ellipsize=cut), 5, True, width=130, text=5)
        col("Address", Gtk.CellRendererText(family="monospace"), text=6)
        col("Maker", Gtk.CellRendererText(ellipsize=cut), 7, width=110, text=7)
        col("Band · channel", Gtk.CellRendererText(), text=8)
        col("Security", Gtk.CellRendererText(weight=700), 9, text=9, foreground=10)
        col("Type", Gtk.CellRendererText(), 11, text=11)
        self.a_store.set_sort_column_id(0, Gtk.SortType.DESCENDING)
        self.a_scroll = Gtk.ScrolledWindow()
        self.a_scroll.set_size_request(-1, 460)
        self.a_scroll.add(tv)
        b.pack_start(self.a_scroll, False, False, 0)
        # what the row you clicked is sending
        self.a_pick, self.a_rows, self.a_filling = None, {}, False
        self.a_text = ui.label("Click a row to read what it's sending. Double-click to name it.", "dim", "small", wrap=True, sel=True)
        self.a_name = ui.hideable(ui.button("Name it", self._name_picked))
        self.a_name.set_valign(Gtk.Align.START)
        row = Gtk.Box(spacing=12)
        row.pack_start(self.a_text, True, True, 0)
        row.pack_end(self.a_name, False, False, 0)
        b.pack_start(row, False, False, 0)
        tv.get_selection().connect("changed", self._around_picked)
        tv.connect("row-activated", lambda *_: self._name_picked())
        ui.hideable(box)
        return outer

    def _around_picked(self, sel):
        if self.a_filling:
            return
        model, it = sel.get_selected()
        self.a_pick = (model[it][6], model[it][12]) if it else None
        self._around_info()

    def _around_info(self):
        n = self.a_rows.get(self.a_pick)
        self.a_name.set_visible(bool(n))
        if not n:
            return self.a_text.set_text("It's gone quiet. Click another row to read what it's sending." if self.a_pick else
                                        "Click a row to read what it's sending. Double-click to name it.")
        gr.name_button(self.a_name, n)
        text = "\n".join(f"{k}: {v}" for k, v in bc.explain(n)) or "Nothing more to read."
        if self.a_text.get_text() != text and not any(self.a_text.get_selection_bounds() or ()):
            self.a_text.set_text(text)

    def _name_picked(self):
        n = self.a_rows.get(self.a_pick)
        if n:
            gr.ask_name(self.app.win, n, lambda: self._redraw(force=True))

    def _groups_all(self):
        self.groups.open_all(not self.groups.any_open())
        self._redraw(force=True)

    def _flag_tab(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box, b = ui.card(None)
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=6, column_spacing=6)
        on = set(self._cats())
        self.cat_cb = {}
        for cid, name, emoji, _c, _d, _a in sg.CATS:
            cb = Gtk.CheckButton(label=f"{emoji} {name}", active=cid in on)
            cb.connect("toggled", self._save_cats)
            self.cat_cb[cid] = cb
            flow.add(cb)
        b.pack_start(flow, False, False, 0)
        row = Gtk.Box(spacing=10)
        row.pack_start(ui.label("Sort by"), False, False, 0)
        self.order = ui.combo([("risk", "Surest first"), ("signal", "Strongest signal"), ("type", "Type"),
                               ("new", "Newest first"), ("name", "Name")], su.conf_get("scanlab_sort", "risk"),
                              lambda v: (su.conf_set("scanlab_sort", v), self._redraw(force=True)))
        row.pack_start(self.order, False, False, 0)
        self.weak = Gtk.CheckButton(label="Show weak guesses too", active=su.conf_get("scanlab_weak", False))
        self.weak.connect("toggled", lambda w: (su.conf_set("scanlab_weak", w.get_active()), self._redraw(force=True)))
        row.pack_start(self.weak, False, False, 0)
        self.whole = Gtk.CheckButton(label="Everything this session")
        self.whole.connect("toggled", lambda _w: self._redraw(force=True))
        row.pack_start(self.whole, False, False, 0)
        self.save_b = ui.button("Save as a spreadsheet", self.export, tip="A .csv file in Documents/Scan Lab")
        row.pack_end(self.save_b, False, False, 0)
        self.unignore = ui.button("Stop ignoring", self._clear_ignored)
        ui.hideable(self.unignore)
        row.pack_end(self.unignore, False, False, 0)
        b.pack_start(row, False, False, 0)
        outer.pack_start(box, False, False, 0)
        self.flags = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.pack_start(self.flags, False, False, 0)
        return outer

    def _plane_tab(self):
        box, b = ui.card(None)
        row = Gtk.Box(spacing=8)
        self.p_find = Gtk.SearchEntry(placeholder_text="Flight, tail number, type or owner")
        self.p_find.connect("search-changed", lambda *_: self._redraw(force=True))
        row.pack_start(self.p_find, True, True, 0)
        self.p_show = ui.combo([("all", "Everything"), ("air", "In the air"), ("low", "Low and close"),
                                ("heli", "Helicopters"), ("jet", "Private jets"),
                                ("cop", "Police, government, military"), ("loop", "Going in circles")], "all",
                               lambda _v: self._redraw(force=True))
        row.pack_start(self.p_show, False, False, 0)
        miles = str(su.conf_get("scanlab_miles", 25))
        self.p_miles = ui.combo([(m, f"Within {m} miles") for m in ("5", "10", "25", "50", "100")], miles, self._miles)
        row.pack_start(self.p_miles, False, False, 0)
        b.pack_start(row, False, False, 0)
        # hex, kind, call, distance (sort), distance text, altitude (sort), altitude text, speed, type, owner, colour, weight
        self.p_store = Gtk.ListStore(str, str, str, float, str, float, str, str, str, str, str, int)
        tv = self.p_view = Gtk.TreeView(model=self.p_store)

        def col(title, cell, sort=None, expand=False, width=0, **attrs):
            c = Gtk.TreeViewColumn(title, cell, **attrs)
            c.set_resizable(True)
            c.set_expand(expand)
            if width:
                c.set_min_width(width)
            if sort is not None:
                c.set_sort_column_id(sort)
            tv.append_column(c)
        col("What", Gtk.CellRendererText(weight=700), 1, text=1, foreground=10, width=130)
        col("Flight", Gtk.CellRendererText(), 2, text=2, weight=11, width=80)
        col("Where", Gtk.CellRendererText(), 3, text=4, width=90)
        col("Height", Gtk.CellRendererText(), 5, text=6, width=100)
        col("Speed", Gtk.CellRendererText(), None, text=7, width=80)
        col("Plane", Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END), 8, True, text=8)
        col("Owner / airline", Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END), 9, True, text=9)
        self.p_store.set_sort_column_id(3, Gtk.SortType.ASCENDING)
        tv.get_selection().connect("changed", self._plane_picked)
        sc = Gtk.ScrolledWindow()
        sc.set_size_request(-1, 440)
        sc.add(tv)
        b.pack_start(sc, False, False, 0)
        self.p_info = ui.label("Click a plane to see more about it.", "small", wrap=True, sel=True)
        b.pack_start(self.p_info, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.p_onmap = ui.button("Show on the map", self._plane_to_map)
        self.p_web = ui.button("Watch it live on adsb.fi", self._plane_to_web)
        for w in (self.p_onmap, self.p_web):
            w.set_sensitive(False)
            row.pack_start(w, False, False, 0)
        self.p_note = ui.label("", "dim", "small", wrap=True)
        row.pack_start(self.p_note, True, True, 0)
        b.pack_start(row, False, False, 0)
        credit = Gtk.Label(xalign=0)
        credit.set_markup("<small>Plane data: <a href='https://adsb.fi/'>adsb.fi</a> and "
                          "<a href='https://adsb.lol/'>adsb.lol</a>, volunteers' receivers. For personal use.</small>")
        b.pack_start(credit, False, False, 0)
        return box

    def _map_tab(self):
        box, b = ui.card(None)
        row = Gtk.Box(spacing=8)
        self.map = mapview.MapView(su.conf_get("wd_map", "dark"), self._map_picked)
        self.map.set_size_request(-1, 540)
        row.pack_start(ui.button("Fit everything", lambda: self.map.fit()), False, False, 0)
        row.pack_start(ui.button("Back to me", self._map_me), False, False, 0)
        self.spot_b = ui.button("Set my spot", self._ask_spot, tip="Used when there's no GPS and Wi-Fi can't place you")
        row.pack_start(self.spot_b, False, False, 0)
        self.town = TownFind(self.map, self._town_hint)
        row.pack_start(self.town, False, False, 0)
        b.pack_start(row, False, False, 0)
        b.pack_start(self.map, False, False, 0)
        legend = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=10)
        for name, _e, c in pl.KINDS.values():
            dot = Gtk.Label()
            dot.set_markup(f"<span foreground='{c}'>■</span> {name}")
            legend.add(dot)
        b.pack_start(legend, False, False, 0)
        self.m_info = ui.label("Click a dot to see what it is. Flagged gadgets need GPS (your phone or a puck) to "
                               "show here, and sit where YOU were when their signal was strongest.", "dim", "small", wrap=True, sel=True)
        b.pack_start(self.m_info, False, False, 0)
        return box

    def _town_hint(self):
        self._fitted = True  # stay there
        return "Press Set my spot, then click where you are"

    def _about_tab(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        for title, text in (
                ("Nothing flagged doesn't mean nothing's there",
                 "This only hears gear that's broadcasting over Bluetooth or its own Wi-Fi, right now, in range (roughly "
                 "30 to 300 feet). Plenty of police gear is silent, or only talks over the cell network."),
                ("Flock cameras are mostly quiet now",
                 "They stopped showing their Wi-Fi network in late 2025. What still gives most of them away is a brief "
                 "\"any networks here?\" call, and only monitor mode hears that. Give it a minute near a camera: the "
                 "card is on each channel for a quarter of a second at a time."),
                ("What monitor mode does and doesn't read",
                 "Only the messages Wi-Fi gear uses to announce itself. People's actual traffic is thrown away before the "
                 "app sees it, and so are the network names their phones ask for. It never sends anything on purpose, but "
                 "MediaTek MT7921 cards (like the ALFA AXM) have a driver quirk: a faint blip when they change channel."),
                ("A flag is a guess",
                 "Each one shows a score and the reason. Strong (80+) means it names itself in a way ordinary gadgets "
                 "don't. Weak means a hospital, a shop or a delivery van gives off the same clue."),
                ("Planes come over the internet",
                 "Volunteers with receivers feed the list, so very low planes and helicopters can drop out, and military "
                 "and some police flights switch their signal off. Height is pressure altitude: near the ground it can be "
                 "off by a few hundred feet."),
                ("\"Going in circles\" is usually a student",
                 "Police and news helicopters circle, and so does everyone practising landings. Near a flight school, "
                 "expect it all day.")):
            box, b = ui.card(title)
            b.pack_start(ui.label(text, "dim", wrap=True), False, False, 0)
            outer.pack_start(box, False, False, 0)
        c = Gtk.Label(xalign=0)
        c.set_markup("<small>Detection rules and the police aircraft list come from "
                     "<a href='https://github.com/CIS-C0/RFSentinel'>RF Sentinel</a> (GPL-3.0). Thank you!</small>")
        outer.pack_start(c, False, False, 0)
        return outer

    # ================================================================ scanning
    def _hook(self):
        """Listen in on the Wardriving page: a drive or a 'Just look' started there shows up here too."""
        self._wd = next((p for p in self.app.pages if getattr(p, "id", "") == "wardrive"), None)
        if hasattr(self._wd, "listeners") and self._got not in self._wd.listeners:
            self._wd.listeners.append(self._got)
            self._wd.make_scanner = self._make_scanner
            self._add_radios()
        self.refresh()
        return False

    def _add_radios(self):
        """The same two pickers as the Wardriving page (they share their lists, so they always agree)."""
        def twin(src):
            c = ui.no_wheel(Gtk.ComboBoxText(model=src.get_model()))
            src.bind_property("active", c, "active", GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE)
            return c
        self.wifi, self.bt = twin(self._wd.wifi), twin(self._wd.bt_combo)
        self.wifi.connect("changed", lambda _w: self._monitor_ui())
        again = ui.button("Look again", self._look_again, tip="After plugging an adapter in or out")
        self.radios.pack_start(ui.setting_row("Listen with this Wi-Fi card", self.wifi,
                                              "Switches right away, even mid-scan. This is only for listening: which card "
                                              "your internet uses is on the Wi-Fi page."), False, False, 0)
        self.sw_only = ui.switch(False, lambda on: None if self._only_quiet else self._listen_only(on))
        self.only_row = ui.setting_row("Keep this card for listening", self.sw_only,
                                       "Your internet stays on your other card, and nothing connects with this one, even after "
                                       "you unplug it or restart. Best for USB adapters like the ALFA AXM, which can get stuck on "
                                       "the last network they joined.")
        self.radios.pack_start(self.only_row, False, False, 0)
        self.radios.pack_start(ui.setting_row("Listen with this Bluetooth adapter", self.bt,
                                              "Pick the one your headphones aren't on, or their sound can stutter."),
                               False, False, 0)
        self.radios.pack_start(ui.hbox(again), False, False, 0)
        self.radios.show_all()
        self._monitor_ui()

    def _look_again(self):
        self._wd.fill_radios()
        self._monitor_ui()
        self.status("Looked for Wi-Fi cards and Bluetooth adapters again.")

    # ================================================================ monitor mode
    def _monitoring(self):
        return getattr(getattr(self._wd, "scanner", None), "mode", "") == "monitor"

    def _monitor_ui(self):
        """Grey the switch out for cards that can't, and show what monitor mode is up to."""
        iface = self.wifi.get_active_id() if hasattr(self, "wifi") else ""
        self._only_ui()
        able = bool(iface) and mon.can_monitor(iface)
        self.sw_mon.set_sensitive(able or self._monitoring())
        self.mon_bands.set_sensitive(able)
        note = self._mon_note if self.scanning() or self._mon_note else ""
        if iface and not able:
            note = "The Wi-Fi card picked in Settings can't do monitor mode."
        self.mon_l.set_text(note)
        self.mon_l.set_visible(bool(note))
        last = getattr(self._wd, "last_scanner", None)
        busy = self._monitoring() or (isinstance(last, mon.MonitorScanner) and last.thread and last.thread.is_alive())
        self.fix_box.set_visible(not busy and mon.stuck() is not None)

    def _listen_only(self, on):
        """Set the card aside for scanning (or give it back). If your internet is on it, that moves over first."""
        iface = self.wifi.get_active_id() or ""
        to = mon.Internet.needs(iface) if on and iface else None
        names = {i: n for i, n, _x in wd.wifi_radios()}
        if not iface or self._only_busy:
            return self._only_ui()
        if to and not ui.confirm(self.app.win, "Move your internet to the other card?",
                                 f"You're online with the {names.get(iface, iface)}. Tech Station will move you to the "
                                 f"{names.get(to, to)} for good, and keep this one for listening. Your connection drops for a few "
                                 "seconds: a VPN has to reconnect, and hotel or guest Wi-Fi may ask you to sign in again.",
                                 ok="Move me over"):
            return self._only_ui()
        if to == "" and not ui.confirm(self.app.win, "Go offline?", "This card is your only internet connection, so you'd be offline "
                                       "until you switch this off again.", ok="Go offline"):
            return self._only_ui()
        self._only_busy = True
        self.status("Moving your internet to the other card…" if to else "One moment…")

        def work():
            if to:
                ok, msg = mon.Internet(self.app.embeds.get("wifi_core")).move(iface, to, for_good=True)
                if not ok:
                    return False, f"Your internet couldn't move to the other card ({msg}), so nothing was changed."
            return su.helper("wifi-listen-only", iface, "on" if on else "off")

        def done(r):
            self._only_busy = False
            ok, msg = r if isinstance(r, tuple) else (False, str(r))
            self.told_replug = on and ok
            self.status(msg)
            self._only_ui()
            self._counters()
        su.background(work, done)

    def _only_ui(self):
        """Show the switch the way things really are."""
        if hasattr(self, "sw_only") and not self._only_busy:
            iface = self.wifi.get_active_id() or ""
            self._only_quiet = True
            self.sw_only.set_active(wd.listen_only(iface))
            self._only_quiet = False
            self.sw_only.set_sensitive(bool(iface))

    def _mon_say(self, text):
        self._mon_note = text
        self._monitor_ui()

    def _monitor_on(self, on):
        su.conf_set("scanlab_monitor", on)
        self._mon_note = ""
        if self.scanning() and not self._mon_quiet:
            self._wd.switch_wifi()
        self._monitor_ui()

    def _monitor_off_quietly(self):
        """Flip the switch back without restarting the scan (the caller deals with that)."""
        self._mon_quiet = True
        self.sw_mon.set_active(False)
        self._mon_quiet = False

    def _bands(self, v):
        su.conf_set("scanlab_bands", v)
        if self._monitoring():
            self._wd.switch_wifi()

    def _make_scanner(self, iface, every, after):
        """The Wardriving page asks this for its Wi-Fi scanner. None = use the ordinary one."""
        self._mon_note = ""
        if not self.sw_mon.get_active() or not mon.can_monitor(iface):
            return None
        busy = isinstance(after, mon.MonitorScanner) and after.internet and after.internet.undo and after.iface == iface
        to = None if busy else mon.Internet.needs(iface)
        if to:
            names = {i: n for i, n, _x in wd.wifi_radios()}
            if not ui.confirm(self.app.win, "Move your internet to the other card?",
                              f"You're online with the {names.get(iface, iface)}, and it can't be online in monitor mode. "
                              f"Scan Lab can move you to the {names.get(to, to)} while it listens, and back when you stop. "
                              "Your connection drops for a few seconds each way: a VPN has to reconnect, and hotel or "
                              "guest Wi-Fi may ask you to sign in again.", ok="Move me and listen"):
                self._monitor_off_quietly()
                return None
        elif to == "" and not ui.confirm(
                self.app.win, "Go offline while listening?",
                "This card is your only internet connection, and it can't be online in monitor mode. You'd be offline "
                "until you stop (so no planes and no map).", ok="Go offline and listen"):
            self._monitor_off_quietly()
            return None
        internet = after.internet if busy else mon.Internet(self.app.embeds.get("wifi_core"))
        if busy:  # already moved: hand it over rather than hopping there and back
            after.internet = None
        s = mon.MonitorScanner(iface, every, self.mon_bands.get_active_id() or "25", self._wd._got, self._extras,
                               self._mon_say, self._mon_dead, internet=internet, move_to=to or None,
                               offline_ok=to == "", after=after)
        return s

    def _extras(self, found):
        if self.scanning():
            gps = getattr(self._wd, "gps", None)
            self._got(found, gps.fresh() if gps else None)

    def _mon_dead(self, why):
        """It couldn't start, or the card went away: carry on with an ordinary scan and say why."""
        self._monitor_off_quietly()
        self._wd.fill_radios()  # it may be gone
        if self.scanning():
            self._wd.switch_wifi()
        self._mon_say(why + " Scanning the normal way instead.")

    def _unstick(self):
        iface = mon.stuck()
        if iface:
            self.status("Putting the card back to normal…")
            su.background(lambda: su.helper("wifi-monitor-off", iface),
                          lambda r: (self.status(r[1] if isinstance(r, tuple) else str(r)), self._monitor_ui()))

    def shutdown(self):
        """Closing the app: the engine puts the card back by itself, but your internet still has to move back."""
        s = getattr(self._wd, "scanner", None) or getattr(self._wd, "last_scanner", None)
        if isinstance(s, mon.MonitorScanner) and s.internet and s.internet.undo_cmd and s.thread and s.thread.is_alive():
            s.quitting = True
            subprocess.Popen(["sh", "-c", 'sleep 5; exec "$@"', "sh", *s.internet.undo_cmd], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def scanning(self):
        return self._wd is not None and hasattr(self._wd, "running") and self._wd.running()

    def toggle(self):
        if not hasattr(self._wd, "running"):
            return self.status("The Wardriving page didn't load, and Scan Lab borrows its scanner.")
        if self.scanning():
            self._wd.stop()
        else:
            self._wd.survey.set_active(True)  # look only: nothing goes in the wardriving database
            self._wd.start()
        self.refresh()

    def _hearing(self):
        """(Wi-Fi networks, Bluetooth devices, is Wi-Fi on, is Bluetooth on, seconds scanning) right now."""
        t = time.time()
        now = [n["type"] for n in list(getattr(self._wd, "live", {}).values()) if t - n["seen"] < 45]
        wifi = now.count("WIFI")
        return (wifi, len(now) - wifi, bool(self._wd.wifi.get_active_id()), bool(self._wd.bt_combo.get_active_id()),
                t - self._since if self._since else 0)

    def _one_channel(self):
        """The Wi-Fi channel, if everything heard right now is on the same one (a sign the card isn't really scanning)."""
        t = time.time()
        chans = {n.get("channel") for n in list(self._wd.live.values()) if n["type"] == "WIFI" and t - n["seen"] < 45}
        return chans.pop() if len(chans) == 1 else None

    def _empty_text(self):
        if not self.scanning():
            return "Press Start scanning and anything interesting nearby shows up here."
        ignored = set(su.conf_get("scanlab_ignore", []) or [])
        hidden = 0 if self.weak.get_active() else sum(
            1 for d in self.watch.here() if d["hits"][0].cat in self._cats() and d["hits"][0].score < sg.PROBABLE
            and d["mac"] not in ignored)
        return hr.empty(*self._hearing(), hidden=hidden, monitor=self._monitoring(),
                        no_password=getattr(self._wd, "err", "").startswith("No password"),
                        busy="busy with another scan" in getattr(self._wd, "err", ""), channel=self._one_channel())

    def _got(self, nets, fix):
        ignored = set(su.conf_get("scanlab_ignore", []) or [])
        found = self.watch.feed(nets, fix, skip=self._my_gear() | ignored)
        if found and self.sw_alert.get_active():
            new = self.watch.alerts(found, set(self._cats()), sg.PROBABLE)
            if new:
                lines = [f"{sg.CAT[d['hits'][0].cat][2]} {d['hits'][0].label} · {sg.strength(d['hits'][0].score)} · "
                         f"{near(d['rssi'])}" for d in new[:4]]
                if len(new) > 4:
                    lines.append(f"and {len(new) - 4} more")
                self.app.notify("jays-tech-station-scanlab", "Scan Lab spotted something", "\n".join(lines))

    def _my_gear(self):
        """Your own paired Bluetooth devices and this PC's cards never get flagged (asked at most every 30 s)."""
        if time.time() - self._mine[0] > 30:
            cards = {su.read(f"/sys/class/net/{i}/address").lower() for i in su.listdir("/sys/class/net")}
            self._mine = (time.time(), {(d.get("Address") or "").lower() for d in wd.own_devices()} | cards - {""})
        return self._mine[1]

    def _cats(self):
        saved = su.conf_get("scanlab_cats")
        return sg.DEFAULT_ON if saved is None else [c for c in saved if c in sg.CAT]

    def _save_cats(self, _w):
        su.conf_set("scanlab_cats", [c for c, cb in self.cat_cb.items() if cb.get_active()])
        self._redraw(force=True)

    def _listed(self):
        """What the Flagged tab shows, in the order you picked."""
        cats, weak = set(self._cats()), self.weak.get_active()
        ignored = set(su.conf_get("scanlab_ignore", []) or [])
        pool = self.watch.seen.values() if self.whole.get_active() else (self.watch.here() if self.scanning() else [])
        rows = [d for d in pool if d["mac"] not in ignored and d["hits"][0].cat in cats
                and (weak or d["hits"][0].score >= sg.PROBABLE)]
        kinds = [c[0] for c in sg.CATS]
        first = {"signal": lambda d: -d["rssi"], "type": lambda d: kinds.index(d["hits"][0].cat), "new": lambda d: -d["first"],
                 "name": lambda d: (d["name"] or d["hits"][0].label).lower()}.get(self.order.get_active_id(), lambda d: 0)
        return sorted(rows, key=lambda d: (first(d), -d["hits"][0].score, -d["rssi"]))

    def _ignore(self, d):
        ig = su.conf_get("scanlab_ignore", []) or []
        su.conf_set("scanlab_ignore", ig + [d["mac"]])
        self.status(f"Ignoring {d['hits'][0].label} ({d['addr']}) from now on.")
        self._counters()
        self._redraw(force=True)

    def _clear_ignored(self):
        su.conf_set("scanlab_ignore", [])
        self._counters()
        self._redraw(force=True)

    def export(self):
        rows = sorted(self.watch.seen.values(), key=lambda d: d["first"])
        if not rows:
            return self.status("Nothing flagged yet, so there's nothing to save.")
        os.makedirs(DOCS, exist_ok=True)
        path = os.path.join(DOCS, time.strftime("flagged_%Y-%m-%d_%H%M%S.csv"))

        def cell(v):  # a device can call itself "=something": don't let a spreadsheet run it
            return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["First seen", "Last seen", "What", "Category", "Score", "Why", "Name", "Address", "Best signal (dBm)",
                        "Latitude", "Longitude"])
            for d in rows:
                h = d["hits"][0]
                w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(d[k])) for k in ("first", "last")] +
                           [cell(x) for x in (h.label, sg.CAT[h.cat][1], h.score, h.why, d["name"], d["addr"])] +
                           [d["best"], d["lat"], d["lon"]])
        self.status(f"Saved {len(rows)} to {path.replace(su.HOME, '~')}")

    # ================================================================ planes
    def _planes_on(self, on):
        su.conf_set("scanlab_planes", on)
        self.p_next = self.place_next = 0
        if not on:
            self.planes, self.p_err, self.p_time = [], "", 0
        self._plane_tick()
        self._redraw(force=True)

    def _miles(self, v):
        su.conf_set("scanlab_miles", int(v))
        self.p_next = min(self.p_next, time.time() + 1)
        self._redraw(force=True)

    def _where(self):
        """(lat, lon, how): GPS if the scanner has it, else a place this PC knows by its Wi-Fi, else your saved spot
        (unless the Wi-Fi says you're clearly not there)."""
        gps = getattr(self._wd, "gps", None)
        f = gps.fresh() if gps else None
        if f and f["src"] != "wifi":
            return f["lat"], f["lon"], "GPS"
        if self.place and time.time() - self.place[3] < 240:
            return self.place[:3]
        home = None if self.elsewhere else wd.my_spot()
        return (home["lat"], home["lon"], "your saved spot") if home else None

    def _nets(self):
        """The Wi-Fi around right now: what this scan hears plus what Linux heard by itself."""
        t = time.time()
        live = [n for n in list(getattr(self._wd, "live", {}).values()) if n["type"] == "WIFI" and t - n["seen"] < 45]
        have = {n["mac"] for n in live}
        return live + [n for n in wd.nm_scan() if n["mac"] not in have]

    def _find_place(self, ask=False):
        """No GPS: go by the Wi-Fi around you. That's worked out on this PC. It only asks online if you switched that on
        (or pressed the button), it's been a while, and this PC doesn't know the place."""
        if self.place_busy or (not ask and time.time() < self.place_next):
            return
        self.place_busy, self.place_next = True, time.time() + PLACE_EVERY
        online = ask or (su.conf_get("wd_online", False) and time.time() - self.asked > ASK_EVERY)

        def work():
            mine = {n["mac"] for n in list(getattr(self._wd, "live", {}).values()) if time.time() - n["seen"] < 45}
            nets = self._nets()
            self.others = len({n.get("channel") for n in nets if n["mac"] not in mine} - {None})
            fix, how = wd.locate(nets)
            if not fix and online:
                self.asked = time.time()
                fix, how = wd.locate(nets, online=True)
            return fix, how, not fix and wd.somewhere_new(nets)

        def done(r):
            self.place_busy = False
            fix, how, new = r if isinstance(r, tuple) else (None, str(r), False)
            self.no_place, self.elsewhere = not fix, new
            if fix:
                self.place = (fix["lat"], fix["lon"], how, time.time())
            elif new:
                self.place = None
            if ask:
                self.status(f"Found you: {how}. It's remembered on this PC now." if fix else f"Couldn't tell: {how}.")
                self.p_next = 0
            self._counters()
        su.background(work, done)

    def _look_up(self):
        self.status("Asking beaconDB about the Wi-Fi around you…")
        self._find_place(ask=True)

    def _learn(self, lat, lon):
        def done(n):
            n = n if isinstance(n, int) else 0
            self.elsewhere = False
            self.place = (lat, lon, "your spot", time.time())
            self.p_next = self.place_next = 0
            self.status(f"Saved, on this PC only. It'll know this place by its Wi-Fi from now on ({hr.plural(n, 'router', 'routers')})."
                        if n else "Saved, on this PC only. No steady Wi-Fi around to know it by, though.")
            self._plane_tick()
            self._counters()
        su.background(lambda: wd.save_spot(lat, lon, self._nets()), done)

    def _at_spot(self):
        home = wd.my_spot()
        if home:
            self._learn(home["lat"], home["lon"])

    def _where_text(self):
        """What to ask you about your location, if anything: (text, which button)."""
        home, now = wd.my_spot(), time.time()
        if self.elsewhere:
            return "You're somewhere this PC doesn't know, so it isn't using your saved spot.", "ask"
        if not self._where():
            return ("This PC doesn't know this place yet. Mark your spot once, and it'll recognise the Wi-Fi here next time.", "ask") \
                if self.no_place else ("", "")
        if home and not (self.place and now - self.place[3] < 240) and self.no_place and not places.known_at(home["lat"], home["lon"]):
            return "Are you at your saved spot right now? If so, it can learn the Wi-Fi here and find you by itself from now on.", "yes"
        return "", ""

    def _lost(self):
        """It has looked, and still can't tell where you are."""
        return self.no_place and not self._where()

    def _ask_spot(self):
        if self.map.ask:  # pressed again: never mind
            self.map.ask_place(None)
            self.spot_b.set_label("Set my spot")
            self.map.say("Left your spot as it was", secs=3)
            return
        self.tabs.set_visible_child_name("map")
        self.spot_b.set_label("Cancel")
        here = self._where()
        if here:  # close enough to pick out a building
            self._fitted = True
            self.map.center_on(here[0], here[1], max(self.map.z, 14))
        self.map.ask_place(self._set_spot)
        self.status("Click where you are on the map. If it's far off, type your town above the map first.")
        if not here:
            self.town.grab_focus()
        GLib.timeout_add(120, self._show_map)  # once the tab has its size

    def _show_map(self):
        """Scrolls the page so the whole map is in view: its button can be pressed from the top of the page."""
        at = self.map.translate_coordinates(self.body, 0, 0)
        adj = self.widget.get_vadjustment()
        if at:
            adj.set_value(min(at[1] - 60, adj.get_upper() - adj.get_page_size()))
        return False

    def _set_spot(self, lat, lon):
        self.spot_b.set_label("Set my spot")
        self.map.set_me(lat, lon, None)
        self._fitted = True
        self.map.say("Saved: this is your spot", "Kept on this PC only", 5)
        self._learn(lat, lon)

    def _plane_tick(self):
        """Every 2 s; only actually asks when it's time, wanted, and someone's looking."""
        if not (self.visible or self.scanning()):
            return True
        self._find_place()
        if not self.sw_planes.get_active():
            return True
        here = self._where()
        if not here or self.p_busy or time.time() < self.p_next:
            return True
        self.p_blocked = privacy.why_not("planes")
        if self.p_blocked:
            self.planes, self.p_time, self.p_err, self.p_next = [], 0, "", time.time() + 5
            self._counters()
            return self._redraw(force=True) or True
        self.p_busy = True
        self.p_next = time.time() + PLANE_EVERY
        miles = su.conf_get("scanlab_miles", 25)
        su.background(lambda: pl.fetch(here[0], here[1], miles, lambda q, t: privacy.urlopen(q, "planes", t)), lambda r: self._got_planes(r, here, miles))
        return True

    def _got_planes(self, r, here, miles):
        self.p_busy = False
        if not self.sw_planes.get_active():
            return
        if isinstance(r, Exception):
            self.p_fails += 1
            self.p_err = str(r)
            self.p_next = time.time() + min(300, PLANE_EVERY * 2 ** self.p_fails)  # give the feeds room
            self._counters()
            return self._redraw(force=True)
        self.p_fails, self.p_err = 0, ""
        rows, self.p_feed = r
        self.planes = [p for p in pl.parse(rows, here[0], here[1]) if p["miles"] <= miles]
        self.p_time = time.time()
        for p in self.planes:
            p["circling"] = self.loiter.update(p)
        self.loiter.prune()
        self._counters()
        if self.sw_alert.get_active():
            new = [p for p in self.planes if p["kind"] in ("police", "gov") and p["miles"] <= 5 and not p["ground"]
                   and time.time() - self.told.get(p["hex"], 0) > 30 * 60]
            for p in new:
                self.told[p["hex"]] = time.time()
            if new:
                self.app.notify("jays-tech-station-scanlab", "Police or government aircraft nearby",
                                "\n".join(pl.describe(p) for p in new[:3]))
        self._redraw(force=True)

    def _plane_rows(self):
        show, q = self.p_show.get_active_id() or "all", self.p_find.get_text().strip().lower()
        keep = {"air": lambda p: not p["ground"], "heli": lambda p: p["kind"] == "heli", "jet": lambda p: p["kind"] == "jet",
                "low": lambda p: not p["ground"] and p["miles"] <= 5 and (p["alt"] or 0) <= 3000,
                "cop": lambda p: p["kind"] in ("police", "gov", "military"), "loop": lambda p: p["circling"]}.get(show)
        return [p for p in self.planes if (not keep or keep(p)) and
                (not q or q in " ".join((p["call"], p["reg"], p["type"], p["code"], p["owner"])).lower())]

    def _plane(self):
        return next((p for p in self.planes if p["hex"] == self.sel), None)

    def _plane_picked(self, sel):
        if getattr(self, "_filling", False):
            return
        model, it = sel.get_selected()
        self.sel = model[it][0] if it else None
        self._plane_info()

    def _plane_info(self):
        p = self._plane()
        for w in (self.p_onmap, self.p_web):
            w.set_sensitive(p is not None)
        self.p_info.set_text(pl.describe(p) if p else "Click a plane to see more about it.")

    def _plane_to_map(self):
        p = self._plane()
        if p:
            self._fitted = True
            self.tabs.set_visible_child_name("map")
            self.map.center_on(p["lat"], p["lon"], 12)
            self.m_info.set_text(pl.describe(p))

    def _plane_to_web(self):
        p = self._plane()
        if p:
            su.run(["xdg-open", f"https://globe.adsb.fi/?icao={p['hex']}"], timeout=3)

    # ================================================================ drawing
    def shown(self):
        self.visible = True
        super().shown()
        self._plane_tick()

    def hidden(self):
        self.visible = False
        super().hidden()

    def refresh(self):
        ifaces = [i for i in su.listdir("/sys/class/net") if su.exists(f"/sys/class/net/{i}/phy80211")]
        if ifaces != self._ifaces and hasattr(self._wd, "fill_radios"):
            if self._ifaces is not None:
                self._wd.fill_radios()  # something was plugged in or out
            self._ifaces = ifaces
        self._monitor_ui()
        self._counters()
        self._redraw()

    def _counters(self):
        on, driving = self.scanning(), getattr(self._wd, "drive", None) is not None
        self._since = (self._since or time.time()) if on else 0
        hear = self._hearing() if on else None
        self.go.set_label("Stop the drive" if driving else ("Stop scanning" if on else "Start scanning"))
        ctx = self.go.get_style_context()
        (ctx.remove_class if on else ctx.add_class)("go")
        (ctx.add_class if on else ctx.remove_class)("danger")
        err = getattr(self._wd, "err", "") if on else ""
        note = hr.listening(*hear) if on else "Nothing gets saved. It asks for your password once."
        if driving:
            note = "A wardrive is running, and Scan Lab is checking everything it hears. " + note
        self.note.set_text(f"{err}\n{note}" if err else note)
        rows = [d for d in self.watch.here() if d["hits"][0].cat in self._cats()] if on else []
        sure = sum(1 for d in rows if d["hits"][0].score >= sg.PROBABLE)
        v, s = self.tile["flag"]
        self.tabs.child_set_property(self.tabs.get_child_by_name("flags"), "title", f"Flagged ({sure})" if sure else "Flagged")
        silent = on and not rows and not hear[0] and not hear[1]  # a 0 here would look like an all-clear
        v.set_text(str(sure) if on and not silent else "–")
        s.set_text("Not scanning" if not on else (hr.listening(*hear) if silent else
                                                  hr.plural(len(rows) - sure, "more weak guess", "more weak guesses")))

        pl_on = self.sw_planes.get_active()
        up = [p for p in self.planes if not p["ground"]]
        v, s = self.tile["plane"]
        v.set_text(str(len(self.planes)) if pl_on and self.p_time else "–")
        s.set_text(hr.planes_line(pl_on, bool(self.p_time), len(up), self._lost(), self.p_err,
                                  int(self.p_next - time.time()), ago(self.p_time), self.p_blocked))
        s.set_tooltip_text(self.p_err if pl_on and self.p_err else None)  # the exact reason
        chan = self._one_channel() if on and hear[4] >= hr.WARMUP and not self._monitoring() else None
        text, button = hr.stuck_text(chan, self.others, wd.listen_only(self.wifi.get_active_id() or "") if chan else False,
                                     self.told_replug)
        self.stuck_l.set_text(text)
        self.stuck_b.set_visible(button)
        self.stuck_box.set_visible(bool(text))
        text, button = self._where_text()
        self.where_l.set_text(text)
        self.where_yes.set_visible(button == "yes")
        self.where_ask.set_visible(button == "ask" and not privacy.why_not("place"))
        self.where_box.set_visible(bool(text))
        cops = [p for p in self.planes if p["kind"] in ("police", "gov")]
        v, s = self.tile["cop"]
        v.set_text(str(len(cops)) if pl_on and self.p_time else "–")
        s.set_text(f"Closest: {cops[0]['owner']}, {cops[0]['miles']:.1f} mi {cops[0]['dir']}" if cops else
                   ("None right now" if pl_on and self.p_time else ""))
        here = self._where()
        v, s = self.tile["me"]
        v.set_text("Known" if here else "Unknown")
        s.set_text(f"From {here[2]}" if here else "Somewhere new" if self.elsewhere else "Use 'Set my spot' once, and it's "
                   "recognised from then on")
        self.unignore.set_visible(bool(su.conf_get("scanlab_ignore")))

    def _redraw(self, force=False):
        """Only rebuild the tab you're on, and only if something changed (so lists don't jump around)."""
        if not hasattr(self, "map"):
            return  # still building
        tab = self.tabs.get_visible_child_name()
        if tab == "around":
            rows, grouped = self._around(), self.a_as.get_active_id() != "list"
            self.groups.set_visible(grouped)
            self.a_box.set_visible(not grouped)
            for w in (self.a_order, self.a_all, self.a_empty):  # the full list sorts by clicking a column
                w.set_visible(grouped)
            if not self.scanning():
                self.sorter.reset()
            if grouped:
                self._drawn = None
                got = self.sorter.sort(rows, self._my_gear() if rows else (), self.a_order.get_active_id(), time.time())
                self.groups.update(got, self.a_empty.get_active())
                self.a_all.set_label("Close all" if self.groups.any_open() else "Open all")
                return self._around_note(rows)
            key = ("around", tuple((n["mac"], n["type"], n.get("ssid"), n.get("called"), n.get("rssi"), n.get("channel"),
                                    f["hits"][0] if f else None) for n, f in rows))
            if force or key != self._drawn:
                self._drawn = key
                self._draw_around(rows)
            self._around_note(rows)
        elif tab == "flags":
            rows = self._listed()
            key = (self.scanning(), tuple((d["mac"], d["hits"][0], d["rssi"] // 6, int(d["last"] // 20)) for d in rows),
                   "" if rows else self._empty_text())
            if force or key != self._drawn:
                self._drawn = key
                self._draw_flags(rows)
        elif tab == "planes":
            if force:
                self._draw_planes()
            self._plane_note()
        elif tab == "map":
            self._draw_map()

    def _around(self):
        """What the Around you tab lists."""
        if not self.scanning():
            return []
        ignored, cats = set(su.conf_get("scanlab_ignore", []) or []), set(self._cats())
        weak = self.weak.get_active()
        flagged = {d["mac"]: d for d in self.watch.here() if d["mac"] not in ignored and d["hits"][0].cat in cats
                   and (weak or d["hits"][0].score >= sg.PROBABLE)}
        live, called = list(self._wd.live.values()), dn.saved()
        for n in live:
            n.setdefault("maker", wd.maker(n))
            n["called"] = called.get(n["mac"], "")
        rows, kind = hr.around(live, flagged, self.a_find.get_text(), time.time()), self.a_kind.get_active_id()
        return rows if kind == "all" else [r for r in rows if (r[0]["type"] in ("BT", "BLE")) == (kind == "bt")]

    def _draw_around(self, rows):
        adj = self.a_scroll.get_vadjustment()
        pos = adj.get_value()
        self.a_filling = True  # refilling the list isn't you clicking it
        self.a_store.clear()
        self.a_rows, named = {(n["mac"], n["type"]): n for n, _f in rows}, so.named_boxes(rows)
        for n, f in rows:
            wifi, rssi = n["type"] == "WIFI", n.get("rssi") if n.get("rssi") is not None else -100
            h = f["hits"][0] if f else None
            sec = wd.sec_class(n.get("auth"), n["type"]) if wifi else ""
            box = so.sibling(n, named) if wifi and not n.get("ssid") else ""
            made_up = (n.get("maker") or "").startswith("(")
            it = self.a_store.append([
                (h.score if h else 0) * 1000 + rssi, f"{sg.CAT[h.cat][2]} {h.label}" if h else "",
                sg.CAT[h.cat][3] if h else "#cccccc", rssi, f"{rssi} dBm",
                dn.title(n, n.get("called"), box), n["mac"],
                (n.get("maker") if not made_up else "") or (n.get("gadget") or {}).get("maker") or
                ("(made up)" if made_up else "(not on the lists)"),
                f"{wd.band(n['freq'])} · ch {n['channel']}" if wifi else "", sec, wd.SEC_COLORS.get(sec, "#cccccc"),
                {"BT": "Bluetooth", "BLE": "Bluetooth LE"}.get(n["type"], "Wi-Fi"), n["type"]])
            if (n["mac"], n["type"]) == self.a_pick:
                self.a_view.get_selection().select_iter(it)
        self.a_filling = False
        self._around_info()
        GLib.idle_add(lambda: (adj.set_value(pos), False)[1])

    def _around_note(self, rows):
        if not self.scanning():
            t = "Press Start scanning to see every Wi-Fi network and Bluetooth gadget it hears."
        elif rows:
            n, bt = sum(1 for _n, f in rows if f), sum(1 for d, _f in rows if d["type"] in ("BT", "BLE"))
            t = f"{len(rows) - bt} Wi-Fi · {bt} Bluetooth · " + (f"{n} on the watch list" if n else "none on the watch list")
        elif self.a_find.get_text().strip():
            t = "Nothing it hears matches that."
        else:
            t = self._empty_text()
        silent = self.scanning() and hr.deaf(*self._hearing())
        if rows and silent:
            t += f" It isn't hearing any {silent[0]}: see the Flagged tab for what to try."
        self.a_note.set_text(t)

    def _draw_flags(self, rows):
        for c in self.flags.get_children():
            self.flags.remove(c)
        if not rows:
            deaf = self.scanning() and (hr.deaf(*self._hearing()) or "on one channel" in self._empty_text())
            self.flags.pack_start(ui.label(self._empty_text(), "warnc" if deaf else "dim", wrap=True), False, False, 0)
        for d in rows[:60]:
            self.flags.pack_start(self._flag_row(d), False, False, 0)
        if len(rows) > 60:
            self.flags.pack_start(ui.label(f"…and {len(rows) - 60} more", "dim"), False, False, 0)
        self.flags.show_all()

    def _flag_row(self, d):
        h = d["hits"][0]
        _id, cat, emoji, _c, _d, _a = sg.CAT[h.cat]
        s = sg.strength(h.score)
        row = Gtk.Box(spacing=12)
        ui.cls(row, "card")
        row.pack_start(ui.label(emoji, "big"), False, False, 0)
        head = ui.hbox(ui.label(h.label, "b"), ui.label(f"{s} · {h.score}/100", {"strong": "bad", "probable": "warnc"}.get(s, "dim"),
                                                        "small"))
        kind = {"WIFI": "Wi-Fi", "PROBE": "Wi-Fi", "ATTACK": "Wi-Fi", "BT": "Bluetooth", "BLE": "Bluetooth"}.get(d["type"], "")
        name = f"\"{d['name']}\"" if d["name"] else "no name"
        lines = [head, ui.label(h.why, "small", wrap=True)]
        dr = d.get("drone")
        if dr:
            bits = [dr.get("type"), f"serial {dr['id']}" if dr.get("id") else None,
                    f"{dr['height_ft']:,} ft up" if dr.get("height_ft") is not None else None,
                    f"{dr['mph']} mph" if dr.get("mph") is not None else None]
            here = self._where()
            if here and dr.get("lat") is not None:
                m = pl.metres(here[0], here[1], dr["lat"], dr["lon"]) / pl.MILE
                bits.append(f"{m:.1f} mi {pl.compass(pl.bearing(here[0], here[1], dr['lat'], dr['lon']))} of you")
            lines.append(ui.label(" · ".join(x for x in bits if x), "ok", "small", wrap=True))
        lines.append(ui.label(f"{cat} · {kind} · {name} · {near(d['rssi'])} ({d['rssi']} dBm) · {ago(d['last'])} · {d['addr']}",
                              "dim", "small", wrap=True, sel=True))
        row.pack_start(ui.vbox(*lines, gap=2), True, True, 0)
        b = ui.button("Ignore", lambda: self._ignore(d), tip="Never flag this exact device again (your own gear, a neighbour's…)")
        b.set_valign(Gtk.Align.CENTER)
        row.pack_end(b, False, False, 0)
        return row

    def _draw_planes(self):
        self._filling = True
        pos = self.p_view.get_vadjustment().get_value() if self.p_view.get_vadjustment() else 0
        self.p_store.clear()
        for p in self._plane_rows():
            name, emoji, colour = pl.KINDS[p["kind"]]
            alt = -1.0 if p["ground"] else (p["alt"] if p["alt"] is not None else -2.0)
            it = self.p_store.append([p["hex"], f"{emoji} {name}" + (" ⟳" if p["circling"] else ""), p["call"], p["miles"],
                                      f"{p['miles']:.1f} mi {p['dir']}", alt, pl.altitude(p), pl.speed(p),
                                      p["type"] or "unknown", p["owner"], colour,
                                      800 if p["kind"] in ("police", "gov") else 400])
            if p["hex"] == self.sel:
                self.p_view.get_selection().select_iter(it)
        self._filling = False
        self._plane_info()
        GLib.idle_add(lambda: (self.p_view.get_vadjustment().set_value(pos), False)[1])

    def _plane_note(self):
        if not self.sw_planes.get_active():
            t = "Planes are off. Flip 'Show planes' in Settings above to see what's up there."
        elif self.p_blocked:
            t = self.p_blocked + "."
        elif self.p_err:
            t = f"No answer from the plane feeds ({self.p_err}). Trying again in {max(0, int(self.p_next - time.time()))} s."
        elif not self._where():
            t = "Working out where you are…" if self.place_busy else \
                "Can't tell where you are yet. Press 'Set my spot' above."
        elif self.p_time:
            t = f"{self.p_store.iter_n_children(None)} shown · updated {ago(self.p_time)} from {self.p_feed}"
        else:
            t = "Asking…"
        self.p_note.set_text(t)

    def _draw_map(self):
        pts = [(p["lat"], p["lon"], rgb(pl.KINDS[p["kind"]][2]), ("plane", p["hex"])) for p in self.planes]
        for d in self.watch.seen.values():
            h, dr = d["hits"][0], d.get("drone") or {}
            la, lo = (dr["lat"], dr["lon"]) if dr.get("lat") is not None else (d["lat"], d["lon"])
            if la is not None and h.cat in self._cats() and (self.weak.get_active() or h.score >= sg.PROBABLE):
                pts.append((la, lo, rgb(sg.CAT[h.cat][3]), ("flag", d["mac"])))
        p = self._plane()
        self.map.picked = (p["lat"], p["lon"]) if p else self.map.picked  # the ring follows the plane you picked
        self.map.set_points(pts)
        here = self._where()
        if here:
            self.map.set_me(here[0], here[1], None)
            if not self._fitted:
                self._fitted = True
                self.map.center_on(here[0], here[1], 10)

    def _map_me(self):
        here = self._where()
        if here:
            self.map.center_on(here[0], here[1], 13)
        else:
            self.status("Don't know where you are yet.")

    def _map_picked(self, r):
        if not r:
            return
        kind, key = r
        if kind == "plane":
            p = next((p for p in self.planes if p["hex"] == key), None)
            if p:
                self.sel = key
                self.m_info.set_text(pl.describe(p))
        elif key in self.watch.seen:
            self.sel = None
            d = self.watch.seen[key]
            h = d["hits"][0]
            self.m_info.set_text(f"{sg.CAT[h.cat][2]} {h.label} · {sg.strength(h.score)} ({h.score}/100) · {h.why} · last heard "
                                 f"{ago(d['last'])}")
