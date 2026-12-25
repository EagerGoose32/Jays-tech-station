"""The Health page's deeper tabs: Over time (cooling and drive wear over weeks and months) and Checkup (the 3-minute
diagnostic)."""
import datetime as dt
import json
import os
import re
import sys
import time

from gi.repository import GLib, Gtk

import graph
import longterm
import sysutil as su
import ui

KIT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kit")
RESULTS = os.path.join(su.HOME, ".local", "share", "jays-tech-station", "checkups")
MARKS = {"bad": ("✖", "bad"), "warn": ("⚠", "warnc"), "info": ("ℹ", "dim"), "ok": ("✔", "ok")}
COLOURS = {"ok": "#7ee0a1", "info": "#b8a7a5", "warn": "#ffcf6e", "bad": "#ff7b7f"}
DAY = 86400
TIMER = "jays-tech-station-drivelog.timer"


def clear(box):
    for ch in box.get_children():
        box.remove(ch)


def point(level, title, text="", button=None):
    """One finding: a mark, a bold line, an explanation."""
    mark, style = MARKS[level]
    icon = ui.label(mark, style)
    icon.set_valign(Gtk.Align.START)
    icon.set_size_request(18, -1)
    row = Gtk.Box(spacing=12)
    row.pack_start(icon, False, False, 0)
    lines = [ui.label(title, "b", wrap=True)] + ([ui.label(text, "dim", "small", wrap=True)] if text else [])
    row.pack_start(ui.vbox(*lines, gap=2), True, True, 0)
    if button:
        button.set_valign(Gtk.Align.CENTER)
        row.pack_end(button, False, False, 0)
    return row


def coloured(label, level, text):
    label.set_markup(f"<span foreground='{COLOURS[level]}'>{MARKS[level][0]}</span>  {GLib.markup_escape_text(text)}")


# ================================================================== over time
class OverTime(Gtk.Box):
    def __init__(self, page):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.page, self._busy = page, False

        c, b = ui.card("Is cooling getting worse?", "Compares how warm this PC runs at the same kind of work, then and now, so a week of "
                                                    "gaming doesn't look like a problem. Only each day's averages are kept, on this PC.")
        self.cool = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        b.pack_start(self.cool, False, False, 0)
        keys, self.notes = Gtk.Box(spacing=22), []
        for name, colour in (("Working hard", graph.ORANGE), ("Doing nothing", graph.BLUE)):
            box, note = graph.key(name, colour)
            keys.pack_start(box, False, False, 0)
            self.notes.append(note)
        b.pack_start(keys, False, False, 0)
        self.graph = graph.LineGraph([("Working hard", graph.ORANGE), ("Doing nothing", graph.BLUE)], lo=20, hi=100, unit="°", step=20,
                                     mark=(90, "hot"), clock="%a %b %-d", dots=True)
        self.graph.empty = "One dot per day. The first shows up after a few minutes of use."
        b.pack_start(self.graph, False, False, 0)
        b.pack_start(ui.hbox(ui.button("I cleaned it / new thermal paste", self._cleaned, tip="Start comparing from today")), False, False, 0)
        self.pack_start(c, False, False, 0)

        c, b = ui.card("Are the drives wearing out?")
        self.sw = Gtk.Switch()
        self._hand = self.sw.connect("state-set", self._switch)
        b.pack_start(ui.setting_row("Take a note once a day", self.sw, "A tiny background job asks the built-in drives how worn they are. Drives "
                                    "only tell administrators, so it runs as one. It can only read, has no network, and writes one small file. "
                                    "Asks for your password to switch on or off."), False, False, 0)
        self.drives = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        b.pack_start(self.drives, False, False, 0)
        self.pack_start(c, False, False, 0)

    def fill(self):
        diary = self.page.app.vitals.diary
        data = diary.data if diary else {"days": {}, "cleaned": []}
        r = longterm.cooling(data)
        clear(self.cool)
        self.cool.pack_start(point(r["level"], r["title"], r["text"]), False, False, 0)
        if r["rows"]:
            g = Gtk.Grid(column_spacing=28, row_spacing=4)
            for col, head in enumerate(("", "At the start", "Last 2 weeks", "")):
                g.attach(ui.label(head, "dim", "small"), col, 0, 1, 1)
            what = {"cpu_t": "CPU", "gpu_t": "Graphics card", "fan": "Fans"}
            for i, (load, key, a, now) in enumerate(r["rows"], 1):
                unit, diff = (" RPM", now - a) if key == "fan" else ("°C", now - a)
                sign = "same" if abs(diff) < (100 if key == "fan" else 1) else f"{diff:+.0f}{unit}"
                bad = diff >= (0.15 * a if key == "fan" else 4)
                for col, (t, style) in enumerate(((f"{load} · {what[key]}", "dim"), (f"{a:.0f}{unit}", "b"), (f"{now:.0f}{unit}", "b"),
                                                  (sign, "warnc" if bad else "dim"))):
                    g.attach(ui.label(t, style, "small"), col, i, 1, 1)
            self.cool.pack_start(g, False, False, 0)
        self.cool.show_all()
        lines = [longterm.daily(data, "cpu_t", "busy"), longterm.daily(data, "cpu_t", "idle")]
        first = min((ln[0][0] for ln in lines if ln), default=time.time())
        span = max(14 * DAY, time.time() - first + DAY)
        self.graph.span = span
        self.graph.ticks = [(span, f"{dt.datetime.fromtimestamp(time.time() - span):%b %-d}"),
                            (span / 2, f"{dt.datetime.fromtimestamp(time.time() - span / 2):%b %-d}"), (0, "today")]
        self.graph.show_lines([runs(ln) for ln in lines])
        for note, ln in zip(self.notes, lines):
            note.set_text(f"{ln[-1][1]:.0f}° lately" if ln else "no days yet")
        self._fill_drives()

    def _fill_drives(self):
        on = su.run(["systemctl", "is-enabled", TIMER], timeout=4)[1].strip() == "enabled"
        self.sw.handler_block(self._hand)
        self.sw.set_active(on)
        self.sw.set_state(on)
        self.sw.handler_unblock(self._hand)
        clear(self.drives)
        found = longterm.drives()
        for d in found:
            level, head, text = longterm.outlook(d["log"])
            self.drives.pack_start(point(level, f"{d.get('model') or d.get('name')}: {head[0].lower() + head[1:]}",
                                         f"{d.get('kind', 'Drive')} · {text}"), False, False, 0)
        if not found:
            self.drives.pack_start(ui.label("The first note is taken right after you switch it on." if not on else
                                            "No notes yet. Built-in drives that don't report their health won't show up here.", "dim", "small",
                                            wrap=True), False, False, 0)
        self.drives.show_all()

    def _switch(self, sw, on):
        if self._busy:
            return True
        self._busy = True
        sw.set_sensitive(False)

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self._busy = False
            sw.set_sensitive(True)
            self.page.status(msg)
            GLib.timeout_add(1500 if ok else 1, lambda: (self._fill_drives(), False)[1])
        su.background(lambda: su.helper("drive-log", "on" if on else "off"), done)
        return True  # the real state is set when it's done

    def _cleaned(self):
        if ui.confirm(self.page.app.win, "Start comparing from today?", "Use this right after cleaning the fans or changing the thermal paste. "
                      "The older days stay on the graph, but the comparison starts fresh.", ok="Start from today"):
            self.page.app.vitals.diary.cleaned()
            self.fill()


def runs(points):
    """Days in a row are joined; a week without use is a hole."""
    out = []
    for p in points:
        if not out or p[0] - out[-1][-1][0] > 7 * DAY:
            out.append([])
        out[-1].append(p)
    return out


# ================================================================== checkup
def saved():
    """[(path, result)], newest first."""
    out = []
    for f in sorted(os.listdir(RESULTS), reverse=True) if os.path.isdir(RESULTS) else []:
        try:
            with open(os.path.join(RESULTS, f)) as fh:
                r = json.load(fh)
            if f.endswith(".json") and r.get("cpu"):
                out.append((os.path.join(RESULTS, f), r))
        except (OSError, ValueError, AttributeError):
            continue
    return out


def verdict(r):
    lv = {f[0] for f in r.get("findings") or []}
    if "bad" in lv:
        return "bad", "This PC has a problem"
    if "warn" in lv:
        return "warn", "It works, but it could do better"
    return "ok", "It passed"


def in_short(r):
    c = r.get("cpu") or {}
    bits = [f"{c['peak_c']:.0f}°C at most" if c.get("peak_c") else None, f"speed {c['mbs']:.0f}" if c.get("mbs") else None,
            f"{c['drop_pct']:.0f}% slower at the end" if c.get("drop_pct") and c["drop_pct"] >= 1 else None]
    return " · ".join(b for b in bits if b)


class Checkup(Gtk.Box):
    PHASES = {"idle": "A quiet moment first…", "drive": "How fast is the drive?", "memory": "Filling memory and reading it back…",
              "cpu": "Processor flat out. The fans will get loud, that's the point.", "cool": "Letting it cool down…"}
    BEFORE = {"idle": 0, "drive": 15, "memory": 20, "cpu": 40, "cool": 150}  # roughly how far along each part starts
    TOTAL = 180

    def __init__(self, page):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.page, self.proc, self.path, self.rows = page, None, None, []
        c, b = ui.card("3-minute checkup", "Is this PC stable, does it stay cool, and is it as fast as it should be? It works the processor, memory "
                                           "and drive hard for a moment and checks every answer. Nothing is installed or changed.")
        b.pack_start(ui.label("Save your work first and plug the charger in. Don't run it on a drive that's failing: get the files off first. It "
                              "stops by itself if it gets too hot, and you can stop it any time.", "note", "small", wrap=True), False, False, 0)
        row = Gtk.Box(spacing=8)
        self.go = ui.button("▶ Start the checkup", self.toggle, "go")
        row.pack_start(self.go, False, False, 0)
        self.live = ui.label("", "dim")
        row.pack_start(self.live, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.bar = ui.hideable(Gtk.ProgressBar())
        b.pack_start(self.bar, False, False, 0)
        self.pack_start(c, False, False, 0)

        self.card, b = ui.card("Result")
        self.head = ui.label("", "h")
        self.sub = ui.label("", "dim", "small", wrap=True)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for w in (self.head, self.sub, self.list):
            b.pack_start(w, False, False, 0)
        b.pack_start(ui.hbox(ui.button("Use it in a repair job", self.to_job, tip="Saves it as a diagnostics report, to pick as Before or "
                                                                                 "After on a job")), False, False, 0)
        self.pack_start(ui.hideable(self.card), False, False, 0)

        c, b = ui.card("Earlier checkups", "Run it before and after you clean or change something.")
        self.old = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.pack_start(self.old, False, False, 0)
        self.pack_start(c, False, False, 0)

    # ------------------------------------------------------------ running it
    def toggle(self):
        if self.proc:
            su.stop(self.proc)
            return self._over("Stopped. Nothing was saved.")
        self.rows, self.bar_at = [], 0
        self.go.set_label("■ Stop")
        self.bar.set_visible(True)
        self.bar.set_fraction(0)
        self.live.set_text(self.PHASES["idle"])
        proc = su.stream([sys.executable, os.path.join(KIT, "checkup.py"), "--json"], lambda ln: self.proc is proc and self.line(ln),
                         lambda rc: self.proc is proc and self._over("It ended early. Try again."))
        self.proc = proc

    def _over(self, text):
        self.proc = None
        self.go.set_label("▶ Start the checkup")
        self.bar.set_visible(False)
        self.live.set_text(text)

    def line(self, text):
        try:
            m = json.loads(text)
        except ValueError:
            return
        if m.get("error"):
            return self._over(m["error"])
        if m.get("result"):
            self._over("Done.")
            return self._save(m["result"])
        ph = m.get("phase")
        if ph not in self.PHASES:
            return
        span = {"idle": 15, "drive": 5, "memory": 20, "cpu": 110, "cool": 30}[ph]
        self.bar.set_fraction(min(1, (self.BEFORE[ph] + max(0, span - m.get("left", 0))) / self.TOTAL))
        c = f"  {m['c']:.0f}°C" if m.get("c") else ""
        ghz = f" · {m['mhz'] / 1000:.1f} GHz" if m.get("mhz") and ph == "cpu" else ""
        self.live.set_text(self.PHASES[ph] + c + ghz)

    def _save(self, r):
        os.makedirs(RESULTS, exist_ok=True)
        path = os.path.join(RESULTS, re.sub(r"[^0-9T-]", "", r["when"].replace(":", "-")) + ".json")
        try:
            with open(path, "w") as f:
                json.dump(r, f)
        except OSError as e:
            self.page.status(f"Couldn't save the result: {e}")
        self.show_result(path, r)
        self.fill()
        level, text = verdict(r)
        if not self.page.app.win.is_active():
            self.page.app.notify("jays-tech-station-checkup", "Checkup done", text + ". " + in_short(r), page="health")

    # ------------------------------------------------------------ showing it
    def show_result(self, path, r):
        self.path = path
        level, text = verdict(r)
        coloured(self.head, level, text)
        when = f"{dt.datetime.fromisoformat(r['when']):%b %-d, %H:%M}"
        older = next((o for p, o in saved() if o["when"] < r["when"]), None)
        self.sub.set_text(f"{when} · {in_short(r)}" + (f"\nCompared with {dt.datetime.fromisoformat(older['when']):%b %-d}: " +
                                                       (difference(older, r) or "about the same") + "." if older else ""))
        clear(self.list)
        for lv, title, detail in r.get("findings") or []:
            self.list.pack_start(point(lv, title, detail), False, False, 0)
        self.list.show_all()
        self.card.set_visible(True)

    def fill(self):
        clear(self.old)
        all_ = saved()
        for path, r in all_[:12]:
            level, _t = verdict(r)
            lab = ui.label("", "small")
            coloured(lab, level, f"{dt.datetime.fromisoformat(r['when']):%b %-d, %H:%M} · {in_short(r)}")
            self.old.pack_start(ui.hbox(lab, ui.button("Show", lambda p=path, r=r: self.show_result(p, r)),
                                        ui.button("✕", lambda p=path: self._remove(p), tip="Delete this result"), expand_first=True), False, False, 0)
        if not all_:
            self.old.pack_start(ui.label("None yet.", "dim", "small"), False, False, 0)
        self.old.show_all()
        if self.path is None and all_ and not self.proc:
            self.show_result(*all_[0])

    def _remove(self, path):
        try:
            os.remove(path)
        except OSError as e:
            return self.page.status(str(e))
        if path == self.path:
            self.path = None
            self.card.set_visible(False)
        self.fill()

    def to_job(self):
        """Hand it to the Repair kit as a diagnostics report of this PC."""
        import diag
        if not self.path:
            return
        out = diag.diags_dir()
        os.makedirs(out, exist_ok=True)
        cmd = [sys.executable, os.path.join(KIT, "station-diag.py"), "--out", out, "--checkup-file", self.path]
        su.background(lambda: su.run(cmd, timeout=90), lambda r: self.page.status(
            "Saved. On a job (Repair kit → Jobs), pick it under Diagnosis & work as Before or After." if isinstance(r, tuple) and r[0] == 0
            else "Couldn't make the report: " + ((r[2] or r[1]).strip().splitlines() or ["no reason given"])[-1] if isinstance(r, tuple) else str(r)))

    def stop(self):
        if self.proc:
            su.stop(self.proc)
            self.proc = None


def difference(old, new):
    """'6°C cooler, 12% faster', or '' when nothing much changed."""
    a, b, bits = old.get("cpu") or {}, new.get("cpu") or {}, []
    if a.get("peak_c") and b.get("peak_c") and abs(a["peak_c"] - b["peak_c"]) >= 2:
        d = b["peak_c"] - a["peak_c"]
        bits.append(f"{abs(d):.0f}°C {'hotter' if d > 0 else 'cooler'}")
    if a.get("mbs") and b.get("mbs"):
        p = 100 * (b["mbs"] / a["mbs"] - 1)
        if abs(p) >= 3:
            bits.append(f"{abs(p):.0f}% {'faster' if p > 0 else 'slower'}")
    return ", ".join(bits)
