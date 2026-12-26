"""Lab: the Wi-Fi around you, your gear, plugged in or not, your tools, what your drives found, and what this PC is made of."""
import time

from gi.repository import Gdk, Gtk, Pango

import bench
import btdev as bt
import gear as gr
import homeinfo as hi
import sysutil as su
import ui
from pages.airbox import AirBox
from pages.room import Room

EVERY = 60          # seconds between looks at the log
SIDE = 34           # letters: the card with the specs
LAMPS = (70, 215, 185), (95, 130, 255)  # a cooler light in here
TOOLS = [("Listen", "radio-tower", ["wardrive", "scanlab", "bluetooth", "channels"]),
         ("Look closer", "scan-search", ["netwatch", "sniffer", "pentest", "toolbox"]),
         ("Tinker", "wrench", ["flipper", "quest", "controller", "androiddev"])]
ABOUT = {"channels": ("waypoints", "Which Wi-Fi channels are crowded around here")}


class LabPage(Room):
    id = "lab"
    title = "Lab"
    icon = "applications-science"
    poll_ms = 3000

    def __init__(self, app):
        super().__init__(app)
        self.lit(ui.lamps(*LAMPS))
        self.body.pack_start(ui.vbox(ui.label("The Lab", "hello"), ui.label("What's in the air, your gear, and everything you can do with it.", "dim"), gap=3), False, False, 0)
        # on the bench
        self.cards, self.empty = ui.Tiles(gap=12, row_gap=12), ui.hideable(ui.cls(ui.hbox(ui.Icon("usb", 22), ui.label(
            "Nothing here yet. Click what you have below. Things you plug in or pair show up by themselves.", "dim", wrap=True), gap=14), "card"))
        ui.hideable(self.cards)
        self.menu = Gtk.Menu()
        plus = Gtk.MenuButton(popup=self.menu, valign=Gtk.Align.CENTER, tooltip_text="Something you own, plugged in or not")
        plus.add(ui.hbox(ui.Icon("plus", 14), ui.label("Add gear", "small"), gap=6))
        self.chips = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=12, column_spacing=6, row_spacing=6, homogeneous=False)
        self.ask = ui.hideable(ui.vbox(ui.label("What else do you have?", "dim", "small"), self.chips, gap=7))
        self.gear_box = ui.vbox(ui.hbox(ui.label("Your gear", "h"), ui.cls(plus, "quiet"), expand_first=True), self.cards, self.empty, self.ask, gap=12)
        # lately
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.lately = ui.hideable(ui.vbox(ui.label("Lately", "h"), ui.cls(self.rows, "card"), gap=12))
        self.air = AirBox(app)
        left = ui.vbox(self.air, self.gear_box, self.lately, gap=22)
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
        self.found = self._chips = None
        self.gear, self.specs, self.said, self._sig, self._busy, self._at = None, [], None, None, False, 0

    # ------------------------------------------------------------ when it shows
    def shown(self):
        self._sig = None  # everything afresh: you may have installed something
        self._at = 0
        self._fill_tools()
        super().shown()

    def refresh(self):
        self.air.refresh()
        if self._busy:
            return
        self._busy, sig, late = True, self._sig, time.time() - self._at > EVERY

        def work():
            try:
                paired = gr.over_bluetooth(bt.objects())
            except Exception as e:  # noqa: BLE001  (no Bluetooth here: the rest still counts)
                paired = []
                print("lab bluetooth:", e)
            now = ([(d["at"], d["vid"], d["pid"]) for d in bench.plugged()], su.listdir("/sys/class/net"), su.listdir("/sys/class/video4linux"),
                   paired)
            return now, (bench.gear(), paired) if now != sig else None, (bench.specs(), bench.log(self.app.vitals)) if late else None

        def done(r):
            self._busy = False
            if isinstance(r, Exception):
                return print("lab:", r)
            self._sig, found, more = r
            if found is not None:
                self.found = found
                self._place(found)
            if more:
                self._at = time.time()
                self._tell(*more)
        su.background(work, done)

    # ------------------------------------------------------------ your gear
    def _place(self, found):
        """found: what bench.gear() and Bluetooth say is here."""
        cards, paired = found
        old = None if self.gear is None else {g["id"] for g in self.gear if g["here"]}
        gear = gr.shelf(cards, paired, lambda p: self.app.page(p) is not None)
        self._fill_chips()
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
        new = [g["name"] for g in gear if g["here"] and not g["kind"].startswith(gr.OWN) and old is not None and g["id"] not in old]
        if new:
            self.status(f"{' and '.join(new)} {'is' if len(new) == 1 else 'are'} here.")

    def again(self):
        """You added or removed something."""
        if self.found:
            self._place(self.found)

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
        if not g["here"]:
            for w in row.get_children():
                w.set_opacity(0.6)
        if g["kind"] in gr.mine():
            m = Gtk.Menu()
            it = Gtk.MenuItem(label="I don't have this any more" if g["kind"] in gr.KINDS else "Take it off")
            it.connect("activate", lambda *_: (gr.remove(g["kind"]), self.again()))
            m.append(it)
            m.show_all()
            dots = Gtk.MenuButton(label="⋮", popup=m, valign=Gtk.Align.CENTER)
            row.pack_end(ui.describe(ui.cls(dots, "quiet"), f"More for {g['name']}"), False, False, 0)
        kind, _c, what = g["do"].partition(":")
        if what and not (kind == "page" and self.app.page(what) is None):
            b = ui.button(g["say"], lambda: self._do(kind, what), "small-pin")
            b.set_valign(Gtk.Align.CENTER)
            row.pack_end(ui.describe(b, f"{g['say']}: {g['name']}"), False, False, 0)
        return ui.cls(row, "card")

    def _fill_chips(self):
        """What you don't have here yet: buttons until you say that's all, and from then on behind Add gear."""
        rest = gr.rest()
        key = (tuple(rest), bool(su.conf_get("lab_gear_done")))
        if key == self._chips:
            return
        self._chips = key
        for box in (self.chips, self.menu):
            for ch in box.get_children():
                ch.destroy()

        def item(text, fn):
            it = Gtk.MenuItem(label=text)
            it.connect("activate", lambda *_: fn())
            self.menu.append(it)
        for k in rest:
            item(gr.KINDS[k][0], lambda k=k: self._add(k))
            b = Gtk.Button()
            b.add(ui.hbox(ui.Icon(gr.KINDS[k][1], 15), ui.label(gr.KINDS[k][0], "small"), gap=7))
            b.connect("clicked", lambda _b, k=k: self._add(k))
            self.chips.add(ui.describe(ui.cls(b, "small-pin"), f"I have: {gr.KINDS[k][0]}"))
        if rest:
            self.menu.append(Gtk.SeparatorMenuItem())
        item("Something else…", self._add_own)
        self.menu.show_all()
        for text, fn, tip in (("Something else…", self._add_own, "Anything, with a place for notes"),
                              ("That's all", self._done, "Puts these buttons away. Add gear still has them")):
            self.chips.add(ui.button(text, fn, "quiet", tip=tip))
        for ch in self.chips.get_children():
            ch.set_can_focus(False)  # the button inside is what you tab to
        for w in self.ask.get_children():  # (the box itself only shows when we say so)
            w.show_all()
        self.ask.set_visible(not key[1])

    def _add(self, kind):
        gr.add(kind)
        self.status(f"{gr.KINDS[kind][0]} is in your gear now.")
        self.again()

    def _add_own(self):
        got = self._write("Add something of your own", "What is it?", "An old radio scanner, for example", "")
        if got is not None:
            name = gr.add_own(got[0])
            if name:
                gr.set_note(gr.OWN + name, got[1])
                self.again()

    def _notes(self, kind):
        got = self._write(kind[len(gr.OWN):], None, "", gr.note(kind))
        if got is not None:
            gr.set_note(kind, got[1])
            self.again()

    def _write(self, title, ask, hint, note):
        """(name, notes), or None if you closed it."""
        d = Gtk.Dialog(title=title, transient_for=self.app.win, modal=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ui.cls(d.add_button("Save", Gtk.ResponseType.OK), "go")
        d.set_default_response(Gtk.ResponseType.OK)
        d.set_default_size(440, -1)
        area = d.get_content_area()
        area.set_border_width(14)
        area.set_spacing(8)
        name = Gtk.Entry(placeholder_text=hint, activates_default=True, max_length=gr.MOST_NAME)
        if ask:
            area.add(ui.label(ask, "b"))
            area.add(name)
        area.add(ui.label("Notes (settings, frequencies, where the charger is…)", "dim", "small"))
        text = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=10, right_margin=10, top_margin=8, bottom_margin=8, accepts_tab=False)
        text.get_buffer().set_text(note)
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, min_content_height=130, vexpand=True)
        sc.add(text)
        area.add(sc)
        d.show_all()
        (name if ask else text).grab_focus()
        r, buf = d.run(), text.get_buffer()
        out = name.get_text(), buf.get_text(*buf.get_bounds(), False)
        d.destroy()
        return out if r == Gtk.ResponseType.OK else None

    def _done(self):
        su.conf_set("lab_gear_done", True)
        self._fill_chips()

    def _do(self, kind, what):
        if kind == "page":
            self.app.open_page(what)
        elif kind == "copy":
            self._copy(what, f"{what} is copied.")
        elif kind == "note":
            self._notes(what)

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
