"""Lab: the gear you plugged in, your tools, what your drives found, and what this PC is made of."""
import time

from gi.repository import Gdk, Gtk, Pango

import bench
import homeinfo as hi
import shelf
import sysutil as su
import ui
from pages.room import Room

EVERY = 60          # seconds between looks at the log
SIDE = 34           # letters: the card with the specs
LAMPS = (70, 215, 185), (95, 130, 255)  # a cooler light in here
TOOLS = [("Listen", "radio-tower", ["wardrive", "scanlab", "bluetooth", "channels"]),
         ("Look closer", "scan-search", ["netwatch", "sniffer", "pentest", "toolbox"]),
         ("Tinker", "wrench", ["quest", "controller", "androiddev", "keyboard"])]
ABOUT = {"channels": ("waypoints", "Which Wi-Fi channels are crowded around here")}


class LabPage(Room):
    id = "lab"
    title = "Lab"
    icon = "applications-science"
    poll_ms = 3000

    def __init__(self, app):
        super().__init__(app)
        self.lit(ui.lamps(*LAMPS))
        self.body.pack_start(ui.vbox(ui.label("The Lab", "hello"), ui.label("Plug something in and see what it does.", "dim"), gap=3), False, False, 0)
        # on the bench
        self.cards, self.empty = ui.Tiles(gap=12, row_gap=12), ui.hideable(ui.cls(ui.hbox(ui.Icon("usb", 22), ui.label(
            "Nothing plugged in. A Flipper, a USB Wi-Fi adapter, a headset, a phone, a controller or a board shows up here by itself.", "dim",
            wrap=True), gap=14), "card"))
        ui.hideable(self.cards)
        self.gear_box = ui.vbox(ui.label("On the bench", "h"), self.cards, self.empty, gap=12)
        # lately
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.lately = ui.hideable(ui.vbox(ui.label("Lately", "h"), ui.cls(self.rows, "card"), gap=12))
        left = ui.vbox(self.gear_box, self.lately, gap=22)
        # this machine
        card, inside = ui.card()
        copy = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text="Copy this, to paste where you ask for help. Your name isn't in it")
        copy.add(ui.hbox(ui.Icon("copy", 14), ui.label("Copy", "small"), gap=6))
        copy.connect("clicked", lambda *_: self._copy(bench.as_text(self.specs), "Your PC's specs are copied. Paste them anywhere.") if self.specs else None)
        inside.pack_start(ui.hbox(ui.label("This machine", "h"), ui.cls(copy, "quiet"), expand_first=True), False, False, 0)
        self.grid = Gtk.Grid(column_spacing=16, row_spacing=7)
        inside.pack_start(self.grid, False, False, 0)
        card.set_valign(Gtk.Align.START)
        self.machine = card
        self.top = Gtk.Box(spacing=16)
        self.top.pack_start(left, True, True, 0)
        self.top.pack_start(card, False, True, 0)
        self.body.pack_start(self.top, False, False, 0)
        # tools
        self.tools = ui.Tiles(gap=16, row_gap=16)
        self.body.pack_start(self.tools, False, False, 0)
        self.gear, self.specs, self.said, self._sig, self._busy, self._at = None, [], None, None, False, 0

    # ------------------------------------------------------------ when it shows
    def shown(self):
        self._sig = None  # everything afresh: you may have installed something
        self._at = 0
        self._fill_tools()
        super().shown()

    def refresh(self):
        if self._busy:
            return
        self._busy, sig, late = True, self._sig, time.time() - self._at > EVERY

        def work():
            now = [(d["at"], d["vid"], d["pid"]) for d in bench.plugged()], su.listdir("/sys/class/net"), su.listdir("/sys/class/video4linux")
            return now, bench.gear() if now != sig else None, (bench.specs(), bench.log(self.app.vitals)) if late else None

        def done(r):
            self._busy = False
            if isinstance(r, Exception):
                return print("lab:", r)
            self._sig, gear, more = r
            if gear is not None:
                self._place(gear)
            if more:
                self._at = time.time()
                self._tell(*more)
        su.background(work, done)

    # ------------------------------------------------------------ the bench
    def _place(self, gear):
        old = None if self.gear is None else {g["id"] for g in self.gear}
        if gear != self.gear:
            self.gear = gear
            self.cards.clear()
            for g in gear:
                self.cards.put(self._gear(g))
            for w in self.cards.tiles:
                w.show_all()
            self.cards.set_visible(bool(gear))
            self.empty.set_visible(not gear)
            self.rearrange()
        new = [g["name"] for g in gear if old is not None and g["id"] not in old]
        if new:
            self.status(f"{' and '.join(new)} {'is' if len(new) == 1 else 'are'} on the bench.")

    def _gear(self, g):
        name, line = ui.label(g["name"], "b"), ui.label(g["line"], "dim", "small")
        for w in (name, line):
            w.set_ellipsize(Pango.EllipsizeMode.END)
            w.set_tooltip_text(w.get_text())
        text = ui.vbox(name, line, gap=1)
        text.set_valign(Gtk.Align.CENTER)
        row = Gtk.Box(spacing=14)
        row.pack_start(ui.Icon(g["icon"], 26), False, False, 0)
        row.pack_start(text, True, True, 0)
        kind, _c, what = g["do"].partition(":")
        if what and not (kind == "page" and self.app.page(what) is None):
            b = ui.button(g["say"], lambda: self._do(kind, what), "small-pin")
            b.set_valign(Gtk.Align.CENTER)
            row.pack_end(ui.describe(b, f"{g['say']}: {g['name']}"), False, False, 0)
        return ui.cls(row, "card")

    def _do(self, kind, what):
        if kind == "page":
            self.app.open_page(what)
        elif kind == "copy":
            self._copy(what, f"{what} is copied.")
        elif kind == "app":
            info = shelf.app(what)
            if info:
                self.app.page("home").shelf.start(info)
        elif kind == "web":
            self.status("Opening its website in your browser…")
            su.background(lambda: su.run(["xdg-open", what], timeout=5))

    def _copy(self, text, say):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        self.status(say)

    # ------------------------------------------------------------ specs and log
    def _tell(self, specs, log):
        if [k for k, _v in specs] != [k for k, _v in self.specs]:
            for ch in self.grid.get_children():
                ch.destroy()
            for i, (k, _v) in enumerate(specs):
                val = ui.label("", "small")
                val.set_ellipsize(Pango.EllipsizeMode.END)
                val.set_hexpand(True)
                key = ui.label(k, "dim", "small")
                key.set_valign(Gtk.Align.START)
                self.grid.attach(key, 0, i, 1, 1)
                self.grid.attach(val, 1, i, 1, 1)
            self.grid.show_all()
        self.specs = specs
        for i, (_k, v) in enumerate(specs):
            w = self.grid.get_child_at(1, i)
            if w.get_tooltip_text() != v:
                w.set_text(v.replace(" + ", "\n"))  # two graphics chips: one under the other
                w.set_tooltip_text(v)
        if log != self.said:
            self.said = log
            for ch in self.rows.get_children():
                ch.destroy()
            for icon, head, small, page in log:
                self.rows.pack_start(self._row(icon, head, small, page), False, False, 0)
            self.rows.show_all()
            self.lately.set_visible(bool(log))
        self.rearrange()

    def _row(self, icon, name, about, page):
        head, small = ui.label(name, "b"), ui.label(about, "dim", "small", wrap=True)
        text = ui.vbox(head, small, gap=1)
        text.set_valign(Gtk.Align.CENTER)
        b = Gtk.Button()
        b.set_relief(Gtk.ReliefStyle.NONE)
        b.add(ui.hbox(ui.Icon(icon, 22), text, gap=12))
        b.connect("clicked", lambda *_: self.app.open_page(page))
        return ui.describe(ui.cls(b, "tile"), name, about)

    # ------------------------------------------------------------ tools
    def _fill_tools(self):
        """Only pages you have, and none you hid."""
        hide = self.app.win.hidden_pages if self.app.win else ()
        self.tools.clear()
        for name, icon, pages in TOOLS:
            card, inside = ui.card()
            mine = self.app.win.pages if self.app.win else {}  # (by the name in the list, not the name of its first tab)
            some = [(pid, mine.get(pid) or self.app.page(pid)) for pid in pages if self.app.page(pid) is not None and pid not in hide]
            if not some:
                continue
            inside.set_spacing(2)
            top = ui.hbox(ui.Icon(icon, 18), ui.label(name, "h"), gap=9)
            top.set_margin_bottom(6)
            inside.pack_start(top, False, False, 0)
            for pid, p in some:
                pic, about = ABOUT.get(pid) or (hi.ICONS.get(pid, hi.ANY_ICON), hi.ABOUT.get(pid, ""))
                inside.pack_start(self._row(pic, p.title, about, pid), False, False, 0)
            self.tools.put(card)
        self.tools.show_all()

    # ------------------------------------------------------------ fitting in
    def arrange(self, room, _high):
        side = int(ui.chars_wide(self.widget, SIDE)) + 40
        beside = room - side > ui.chars_wide(self.widget, 62)
        self.top.set_orientation(Gtk.Orientation.HORIZONTAL if beside else Gtk.Orientation.VERTICAL)
        self.machine.set_size_request(side if beside else -1, -1)
        left = room - side - 16 if beside else room
        self.cards.set_columns(max(1, min(len(self.cards.tiles) or 1, int(left // (ui.chars_wide(self.widget, 34) + 70)))))
        self.tools.set_columns(max(1, min(len(self.tools.tiles) or 1, int(room // (ui.chars_wide(self.widget, 34) + 50)))))
