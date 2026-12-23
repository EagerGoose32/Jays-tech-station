"""The "By type" view: one card per kind of thing, with a live count. Click one to open it. Widgets are kept and
updated in place, so nothing flickers and a card you're reading doesn't lose its spot."""
from gi.repository import Gdk, Gtk, Pango

import broadcast as bc
import devnames as dn
import sysutil as su
import ui

from . import sorting as so


def near(level):
    return ("right next to you" if level >= -55 else "a few metres away" if level >= -68 else
            "nearby" if level >= -80 else "far off")


def ask_name(parent, n, done):
    """The little "what is it?" box. done() runs if you save."""
    ok, note = dn.can_name(n)
    if not ok:
        return
    d = Gtk.Dialog(title="Name this device", transient_for=parent, modal=True)
    d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
    d.set_default_response(Gtk.ResponseType.OK)
    was = dn.saved().get(n["mac"], "")
    e = Gtk.Entry(text=was, activates_default=True, max_length=40, placeholder_text="Like: my toothbrush")
    box = d.get_content_area()
    box.set_border_width(12)
    note = ui.label(note + (" Leave it empty to take the name off." if was else ""), "dim", "small", wrap=True)
    note.set_max_width_chars(48)
    box.pack_start(ui.vbox(ui.label(dn.title(n), "b"), ui.label(n["mac"], "dim", "small"), e, note, gap=6), False, False, 0)
    d.show_all()
    save, name = d.run() == Gtk.ResponseType.OK, e.get_text()
    d.destroy()
    if save:
        dn.set_name(n["mac"], name)
        done()


def name_button(b, n):
    """Fits a "Name it" button to the device in question."""
    ok, note = dn.can_name(n)
    b.set_label("Rename" if n.get("called") else "Name it")
    b.set_sensitive(ok)
    b.set_tooltip_text(note)


MOST = 20  # devices spelled out in one open row


class _Row(Gtk.Box):
    """One line. Click it to read everything it's broadcasting."""

    def __init__(self, on_named):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.on_named = on_named
        head = Gtk.Box(spacing=12)
        self.title, self.new = ui.label("", "b"), ui.label("new", "ok", "small")
        self.title.set_ellipsize(Pango.EllipsizeMode.END)
        self.sub = ui.label("", "dim", "small")
        self.sub.set_ellipsize(Pango.EllipsizeMode.END)
        top = Gtk.Box(spacing=8)
        top.pack_start(self.title, False, True, 0)
        top.pack_start(self.new, False, False, 0)
        head.pack_start(ui.vbox(top, self.sub, gap=1), True, True, 0)
        self.near = ui.label("", "dim", "small", x=1.0)
        self.bar = ui.level(0)
        self.bar.set_size_request(90, 6)
        self.bar.set_valign(Gtk.Align.CENTER)
        self.dbm = ui.label("", "small", x=1.0)
        self.dbm.set_width_chars(8)
        for w in (self.dbm, self.bar, self.near):
            head.pack_end(w, False, False, 0)
        b = Gtk.Button()
        b.add(head)
        ui.cls(b, "group-head")
        b.set_tooltip_text("Click to see what it's sending")
        b.connect("clicked", lambda _b: self.set_open(not self.open))
        self.pack_start(b, False, False, 0)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=4, margin_bottom=6)
        copy = ui.button("Copy", self._copy, tip="Copies all of this as text")
        copy.set_halign(Gtk.Align.START)
        self.more = ui.vbox(self.list, copy, gap=6)
        ui.cls(self.more, "note")
        self.pack_start(ui.hideable(self.more), False, False, 0)
        self.open, self.r, self.labels = False, None, {}  # labels = {address: (its row, text, name button)}
        self.show_all()

    def set_open(self, on):
        self.open = on
        self.more.set_visible(on)
        if on and self.r:
            self._details()

    def _details(self):
        devs = sorted(self.r["devs"][:MOST], key=lambda d: d["mac"])  # by address, so they hold still while you read
        for mac in [m for m in self.labels if m not in {d["mac"] for d in devs}]:
            self.list.remove(self.labels.pop(mac)[0])
        for i, d in enumerate(devs):
            text = "\n".join(f"{k}: {v}" for k, v in bc.explain(d)) or "Nothing more to read."
            if d["mac"] not in self.labels:
                w = ui.label("", "small", wrap=True, sel=True)
                w.set_max_width_chars(110)
                b = ui.button("Name it", lambda mac=d["mac"]: self._name(mac))
                b.set_valign(Gtk.Align.START)
                box = Gtk.Box(spacing=12)
                box.pack_start(w, True, True, 0)
                box.pack_end(b, False, False, 0)
                self.labels[d["mac"]] = (box, w, b)
                self.list.pack_start(box, False, False, 0)
                box.show_all()
            box, w, b = self.labels[d["mac"]]
            name_button(b, d)
            if w.get_text() != text and not any(w.get_selection_bounds() or ()):  # don't wipe what you're selecting
                w.set_text(text)
            if self.list.child_get_property(box, "position") != i:
                self.list.reorder_child(box, i)

    def _name(self, mac):
        n = next((d for d in self.r["devs"] if d["mac"] == mac), None)
        if n:
            ask_name(self.get_toplevel(), n, self.on_named)

    def _copy(self):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(
            self.title.get_text() + "\n" + "\n\n".join(self.labels[m][1].get_text() for m in sorted(self.labels)), -1)

    def update(self, r):
        self.r = r
        self.title.set_text(r["title"])
        self.sub.set_text(r["sub"])
        self.sub.set_visible(bool(r["sub"]))
        self.new.set_visible(r["new"])
        self.near.set_text(near(r["level"]))
        self.bar.set_value(max(0.02, min(1.0, (r["level"] + 95) / 60)))
        self.dbm.set_text(f"{r['level']:.0f} dBm")
        if self.open:
            self._details()


class _Card(Gtk.Box):
    def __init__(self, gid, name, emoji, is_open, on_toggle, on_named):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        ui.cls(self, "card")
        self.gid, self.rows, self.on_toggle, self.on_named = gid, {}, on_toggle, on_named
        head = Gtk.Box(spacing=12)
        icon = ui.label(emoji, "big")
        icon.set_size_request(44, -1)
        icon.set_xalign(0.5)
        head.pack_start(icon, False, False, 0)
        self.sub = ui.label("", "dim", "small")
        self.sub.set_ellipsize(Pango.EllipsizeMode.END)
        head.pack_start(ui.vbox(ui.label(name, "h"), self.sub, gap=1), True, True, 0)
        self.count = ui.label("0", "h", *(["bad"] if gid == "flag" else []))
        self.arrow = ui.label("▸", "dim")
        head.pack_end(self.count, False, False, 0)
        head.pack_end(self.arrow, False, False, 0)
        b = Gtk.Button()
        b.add(head)
        ui.cls(b, "group-head")
        b.connect("clicked", lambda _b: (self.set_open(not self.open), self.on_toggle()))
        self.pack_start(b, False, False, 0)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_start=58, margin_top=4,
                            margin_bottom=4)
        self.pack_start(ui.hideable(self.list), False, False, 0)
        self.open = False
        self.set_open(is_open)
        ui.hideable(self)

    def set_open(self, on):
        self.open = on
        self.arrow.set_text("▾" if on else "▸")
        self.list.set_visible(on)

    def update(self, rows):
        n = sum(len(r["devs"]) for r in rows)
        self.count.set_text(str(n))
        self.sub.set_text(so.summary(rows) if rows else "None right now")
        keys = [r["key"] for r in rows]
        for k in [k for k in self.rows if k not in keys]:
            self.list.remove(self.rows.pop(k))
        for i, r in enumerate(rows):
            w = self.rows.get(r["key"])
            if w is None:
                w = self.rows[r["key"]] = _Row(self.on_named)
                self.list.pack_start(w, False, False, 0)
            w.update(r)
            if self.list.child_get_property(w, "position") != i:
                self.list.reorder_child(w, i)


class Groups(Gtk.Box):
    def __init__(self, on_named):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        was = su.conf_get("scanlab_groups_open", ["flag"]) or []
        self.cards = {}
        for gid, name, emoji in so.GROUPS:
            c = self.cards[gid] = _Card(gid, name, emoji, gid in was, self._save, on_named)
            self.pack_start(c, False, False, 0)

    def _save(self):
        su.conf_set("scanlab_groups_open", [g for g, c in self.cards.items() if c.open])

    def any_open(self):
        return any(c.open for c in self.cards.values() if c.get_visible())

    def open_all(self, on):
        for c in self.cards.values():
            c.set_open(on)
        self._save()

    def update(self, by_group, empties):
        """→ (groups with something in them, empty ones hidden)"""
        for gid, c in self.cards.items():
            c.update(by_group.get(gid, []))
            c.set_visible(gid in by_group or empties)
        full = len(by_group)
        return full, 0 if empties else len(self.cards) - full
