"""The Space card on the Drives page: how full the drives Linux lives on are, and what's using them."""
import time

from gi.repository import Gtk

import space
import sysutil as su
import ui
from backup import ago
from pages.healthtabs import MARKS, clear

MOST = 8           # rows before "Everything else"
SMALL = 100 * 10**6  # and anything under this goes there too


class SpaceBox:
    def __init__(self, app):
        self.app, self.watch = app, app.space
        self.widget, b = ui.card("Space", "Linux gets into trouble when its drive is full. This shows what's using it. It only "
                                          "looks, and never deletes anything.")
        self.box = ui.vbox(gap=16)
        b.pack_start(self.box, False, False, 0)
        self._parts, self._sig = {}, None

    def refresh(self):
        w = self.watch
        if not w.drives:
            w.check()
        sig = [(d["mount"], d["level"], d["mount"] in w.looking, w.found.get(d["mount"], (0,))[0]) for d in w.drives]
        if sig != self._sig:  # a drive came or went, or a look started or finished
            self._sig = sig
            clear(self.box)
            self._parts = {d["mount"]: self._drive(d) for d in w.drives}
            self.widget.set_no_show_all(not w.drives)
            self.widget.set_visible(bool(w.drives))
            self.box.show_all()
        for d in w.drives:
            bar, text, when = self._parts[d["mount"]]
            bar.set_value(min(1, d["used"] / max(1, d["used"] + d["free"])))
            mark, style = MARKS[d["level"]]
            text.set_text(f"{mark}  {su.human(d['free'])} free of {su.human(d['total'])}")
            for s in ("ok", "warnc", "bad"):
                text.get_style_context().remove_class(s)
            ui.cls(text, style)
            look = bar.get_style_context()
            (look.add_class if d["level"] == "ok" else look.remove_class)("cool")
            at = w.found.get(d["mount"], (0,))[0]
            when.set_text(("Looked just now" if time.time() - at < 60 else f"Looked {ago(at)}") if at else "")

    def _drive(self, d):
        bar, text, when = ui.level(0), ui.label("", "b"), ui.label("", "dim", "small")
        looking, seen = d["mount"] in self.watch.looking, d["mount"] in self.watch.found
        btn = ui.button("Looking…" if looking else "Look again" if seen else "What's using it?", lambda: self.app.look_at_space(d["mount"]),
                        *(["go"] if d["level"] != "ok" and not seen and not looking else []))
        btn.set_sensitive(not looking)
        btn.set_valign(Gtk.Align.CENTER)
        head = ui.hbox(ui.vbox(ui.label(d["name"], "b"), text, gap=1), when, btn, gap=12, expand_first=True)
        out = ui.vbox(head, bar, gap=8)
        if looking:
            out.pack_start(ui.label("Going through every folder. This can take a few minutes, and you can keep using your PC.", "dim", "small",
                                    wrap=True), False, False, 0)
        elif seen:
            result = self.watch.found[d["mount"]][1]
            if isinstance(result, list):
                out.pack_start(self._rows(result), False, False, 4)
            else:
                out.pack_start(ui.label(f"Couldn't look: {result}", "warnc", "small", wrap=True), False, False, 0)
        self.box.pack_start(out, False, False, 0)
        return bar, text, when

    def _rows(self, rows):
        box, top = ui.vbox(gap=10), rows[0]["size"] if rows else 1
        shown = [r for r in rows if r["size"] >= SMALL][:MOST]
        blamed = [r["key"] for r in space.culprits(rows)]
        for r in shown:
            bar = ui.level(r["size"] / top, cool=r["key"] not in blamed)
            bar.set_size_request(110, -1)
            bar.set_valign(Gtk.Align.CENTER)
            size = ui.label(su.human(r["size"]), "b", x=1.0)
            size.set_width_chars(9)
            row = Gtk.Box(spacing=12)
            row.pack_start(size, False, False, 0)
            row.pack_start(bar, False, False, 0)
            row.pack_start(ui.vbox(ui.label(r["name"]), ui.label(r["tip"], "dim", "small", wrap=True, sel=True), gap=0), True, True, 0)
            if r["open"]:
                b = ui.button("Open Timeshift" if r["open"] == "timeshift" else "Open", lambda r=r: self._open(r["open"]))
                b.set_valign(Gtk.Align.CENTER)
                row.pack_end(b, False, False, 0)
            box.pack_start(row, False, False, 0)
        rest = sum(r["size"] for r in rows if r not in shown)
        if rest >= 10**6:
            box.pack_start(ui.label(f"Everything else: {su.human(rest)}", "dim", "small"), False, False, 0)
        return box

    def _open(self, what):
        su.run(["timeshift-launcher"] if what == "timeshift" else ["xdg-open", what], timeout=3)
