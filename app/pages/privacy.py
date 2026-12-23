"""Privacy → Dashboard: how private this PC is, a score, and the system settings to change it, right here."""
from gi.repository import GLib, Gtk

import audit
import sysutil as su
import ui

MARK = {"ok": ("✔", "ok"), "info": ("ℹ", "dim"), "unknown": ("?", "dim"), "warn": ("⚠", "warnc"), "bad": ("✖", "bad")}
COLORS = [(90, "#7ee0a1"), (70, "#7ee0a1"), (45, "#ffcf6e"), (0, "#ff7b7f")]


class PrivacyPage(ui.Page):
    id = "privacy"
    title = "Privacy"
    icon = "security-high"
    poll_ms = 30000

    def __init__(self, app):
        super().__init__(app)
        self._busy, self._again, self._setting, self._drawn, self.sw, self.gain = False, False, False, None, {}, {}
        self.header("Privacy", "What this PC gives away, and the settings to change that.")
        box, b = ui.card()
        self.big, self.word, self.sub = ui.label("…", "big"), ui.label("Checking…", "h"), ui.label("", "dim", "small", wrap=True)
        self.bar = ui.level(0)
        self.again = ui.button("Check again", self.refresh, "go")
        self.again.set_valign(Gtk.Align.CENTER)
        self.big.set_valign(Gtk.Align.CENTER)
        row = Gtk.Box(spacing=18)
        row.pack_start(self.big, False, False, 0)
        row.pack_start(ui.vbox(self.word, self.bar, self.sub, gap=6), True, True, 0)
        row.pack_end(self.again, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.body.pack_start(box, False, False, 0)

        self.fix_box, b = ui.card("Worth a look", "Sorted by how much it's worth to your score.")
        self.fixes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        b.pack_start(self.fixes, False, False, 0)
        self.body.pack_start(ui.hideable(self.fix_box), False, False, 0)

        box, b = ui.card("System settings", "These change Linux itself, not only Tech Station. On is the private way, and "
                                            "switching off puts it back.")
        self.none = ui.hideable(ui.label("", "dim", "small", wrap=True))
        for who, name in audit.WHO:
            mine = [s for s in audit.SWITCHES if s.who == who]
            if mine:
                b.pack_start(ui.label(name, "b"), False, False, 4)
            for s in mine:
                w = ui.switch(False, lambda on, s=s: self._flip(s, on))
                gain = ui.label("", "dim", "small")
                line = ui.hideable(ui.setting_row(s.title, ui.hbox(gain, w), s.hint))
                self.sw[s.id], self.gain[s.id] = (w, line), gain
                b.pack_start(line, False, False, 0)
        b.pack_start(self.none, False, False, 0)
        self.body.pack_start(box, False, False, 0)

        box, b = ui.card("Everything else it checked")
        self.rest = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        b.pack_start(self.rest, False, False, 0)
        self.body.pack_start(box, False, False, 0)
        self.body.pack_start(ui.label(
            "It only looks, and nothing it finds leaves this PC. The score is about the settings on this page: it can't see what "
            "you tell websites, so 100 doesn't mean nobody knows you.", "dim", "small", wrap=True), False, False, 0)

    # ------------------------------------------------------------ checking
    def refresh(self):
        if self._busy:
            self._again = True  # something changed while it was looking, so that answer is already old
            return
        self._busy = True
        self.again.set_sensitive(False)
        su.background(audit.run_all, self._done)

    def _done(self, res):
        self._busy = False
        self.again.set_sensitive(True)
        if self._again:
            self._again = False
            return self.refresh()
        if isinstance(res, Exception):
            self.word.set_text("The check failed")
            return self.sub.set_text(str(res))
        score, points = res["score"], res["points"]
        color = next((c for least, c in COLORS if (score or 0) >= least), "") if score is not None else "#9aa0a6"
        self.big.set_markup(f"<span foreground='{color}'>{'–' if score is None else score}</span>"
                            "<span size='small' alpha='55%'> / 100</span>")
        self.word.set_text(audit.verdict(score))
        self.bar.set_value((score or 0) / 100)
        todo = [r for r in res["rows"] if r["level"] in ("warn", "bad")]
        off = sum(1 for s in audit.SWITCHES if s.weight and res["switches"].get(s.id) is False)
        said = [f"{len(todo)} thing{'' if len(todo) == 1 else 's'} worth a look" if todo else "",
                f"{off} setting{'' if off == 1 else 's'} you could switch on" if off else "",
                f"{res['skipped']} it couldn't check, so not in the score" if res["skipped"] else ""]
        self.sub.set_text(" · ".join(x for x in said if x) or "Nothing left to fix here.")
        self._setting = True
        for s in audit.SWITCHES:
            w, line = self.sw[s.id]
            state = res["switches"].get(s.id)
            line.set_visible(state is not None)
            w.set_sensitive(True)
            if state is not None:
                w.set_active(state)
            self.gain[s.id].set_text(f"+{points[s.id]}" if points.get(s.id) else "")
        self._setting = False
        self.none.set_visible(not res["switches"])
        self.none.set_text("" if res["switches"] else "None of these exist on this PC.")
        if (res["rows"], points) != self._drawn:
            self._drawn = (res["rows"], points)
            self._fill(res["rows"], points)

    def _fill(self, rows, points):
        for box in (self.fixes, self.rest):
            for c in box.get_children():
                box.remove(c)
        todo = sorted((r for r in rows if r["level"] in ("warn", "bad")), key=lambda r: (r["level"] != "bad", -points.get(r["id"], 0)))
        for r in todo:
            self.fixes.pack_start(self._row(r, points.get(r["id"])), False, False, 0)
        self.fix_box.set_visible(bool(todo))
        for who, name in audit.WHO:
            mine = [r for r in rows if r["who"] == who and r not in todo]
            if mine:
                self.rest.pack_start(ui.label(name, "b"), False, False, 0)
            for r in sorted(mine, key=lambda r: ("unknown", "info", "ok").index(r["level"])):
                self.rest.pack_start(self._row(r), False, False, 0)
        self.fixes.show_all()
        self.rest.show_all()

    def _row(self, r, gain=None):
        sign, cls = MARK[r["level"]]
        mark = ui.label(sign, cls, "h")
        mark.set_valign(Gtk.Align.START)
        line = Gtk.Box(spacing=12)
        line.pack_start(mark, False, False, 0)
        line.pack_start(ui.vbox(ui.label(r["title"], wrap=True), ui.label(r["detail"], "dim", "small", wrap=True), gap=2),
                        True, True, 0)
        if r["fix"]:
            btn = ui.button(r["fix"][0], lambda: self._fix(r["fix"][1]))
            btn.set_valign(Gtk.Align.CENTER)
            line.pack_end(btn, False, False, 0)
        if gain:
            line.pack_end(ui.label(f"+{gain}", "dim", "small"), False, False, 0)
        return line

    # ------------------------------------------------------------ changing
    def _flip(self, s, on):
        if self._setting:
            return
        if s.id == "firewall" and not on and not ui.confirm(
                self.app.win, "Turn the firewall off?", "Other devices on this network could then reach anything your PC has open.",
                ok="Turn it off", danger=True):
            return self._put_back(s, True)
        self.sw[s.id][0].set_sensitive(False)
        self.status(f"{s.title}: switching {'on' if on else 'off'}…")
        su.background(lambda: s.set(on), lambda r: self._flipped(s, on, r))

    def _flipped(self, s, on, r):
        ok, msg = r if isinstance(r, tuple) else (False, str(r))
        self.sw[s.id][0].set_sensitive(True)
        if not ok:
            self._put_back(s, not on)
        self.status(f"{s.title}: {msg if ok else 'not changed. ' + msg}")
        self.refresh()

    def _put_back(self, s, state):
        def go():
            self._setting = True
            self.sw[s.id][0].set_active(state)
            self._setting = False
            return False
        GLib.idle_add(go)  # not from inside the switch's own signal

    def _fix(self, action):
        if action == "traces":
            if ui.confirm(self.app.win, "Clear recent files and previews?", "Empties the Recent list and deletes saved picture "
                          "previews. The files themselves stay. This can't be undone.", ok="Clear them", danger=True):
                su.background(audit.clear_traces, lambda _r: (self.status("Cleared."), self.refresh()))
            return
        self.app.open_page("safety")
        page = next((p for p in self.app.pages if getattr(p, "id", "") == "safety"), None)
        if page is not None:
            page.fix(action)
