"""The "By type" view: one card per kind of thing, with a live count. Click one to open it. Widgets are kept and
updated in place, so nothing flickers and a card you're reading doesn't lose its spot."""
from gi.repository import Gtk, Pango

import sysutil as su
import ui

from . import sorting as so


def near(level):
    return ("right next to you" if level >= -55 else "a few metres away" if level >= -68 else
            "nearby" if level >= -80 else "far off")


class _Row(Gtk.Box):
    def __init__(self):
        super().__init__(spacing=12)
        self.title, self.new = ui.label("", "b"), ui.label("new", "ok", "small")
        self.title.set_ellipsize(Pango.EllipsizeMode.END)
        self.sub = ui.label("", "dim", "small")
        self.sub.set_ellipsize(Pango.EllipsizeMode.END)
        top = Gtk.Box(spacing=8)
        top.pack_start(self.title, False, True, 0)
        top.pack_start(self.new, False, False, 0)
        self.pack_start(ui.vbox(top, self.sub, gap=1), True, True, 0)
        self.near = ui.label("", "dim", "small", x=1.0)
        self.bar = ui.level(0)
        self.bar.set_size_request(90, 6)
        self.bar.set_valign(Gtk.Align.CENTER)
        self.dbm = ui.label("", "small", x=1.0)
        self.dbm.set_width_chars(8)
        for w in (self.dbm, self.bar, self.near):
            self.pack_end(w, False, False, 0)
        self.show_all()

    def update(self, r):
        self.title.set_text(r["title"])
        self.sub.set_text(r["sub"])
        self.sub.set_visible(bool(r["sub"]))
        self.new.set_visible(r["new"])
        self.near.set_text(near(r["level"]))
        self.bar.set_value(max(0.02, min(1.0, (r["level"] + 95) / 60)))
        self.dbm.set_text(f"{r['level']:.0f} dBm")
        tip = [f"{d['mac']}   {d.get('rssi')} dBm" + (f"   ch {d['channel']}" if d.get("channel") else "")
               for d in r["devs"][:15]]
        if len(r["devs"]) > 15:
            tip.append(f"and {len(r['devs']) - 15} more")
        self.set_tooltip_text("\n".join(tip))


class _Card(Gtk.Box):
    def __init__(self, gid, name, emoji, is_open, on_toggle):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        ui.cls(self, "card")
        self.gid, self.rows, self.on_toggle = gid, {}, on_toggle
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
                w = self.rows[r["key"]] = _Row()
                self.list.pack_start(w, False, False, 0)
            w.update(r)
            if self.list.child_get_property(w, "position") != i:
                self.list.reorder_child(w, i)


class Groups(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        was = su.conf_get("scanlab_groups_open", ["flag"]) or []
        self.cards = {}
        for gid, name, emoji in so.GROUPS:
            c = self.cards[gid] = _Card(gid, name, emoji, gid in was, self._save)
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
