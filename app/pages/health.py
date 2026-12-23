"""Health page. Overview: what went wrong lately, live temperatures and their last hour, crash protection.
Details: CPU and memory over the last hour, every sensor, and the apps using the most memory."""
import glob
import os
import re
import time

from gi.repository import GLib, Gtk

import graph
import hwinfo
import sysutil as su
import trouble
import ui
import vitals

try:
    import psutil
except ImportError:  # installer pulls python3-psutil, but don't die without it
    psutil = None


CHIP_NAMES = {"coretemp": "CPU", "pch_cometlake": "Chipset", "nvme": "NVMe SSD", "acpitz": "Motherboard",
              "k10temp": "CPU", "amdgpu": "GPU", "iwlwifi_1": "Wi-Fi", "thinkpad": "Fans", "hp": "Fans",
              "dell_smm": "Fans", "asus": "Fans"}


def chip_name(chip):
    if chip in CHIP_NAMES:
        return CHIP_NAMES[chip]
    if chip.startswith(("mt7", "iwlwifi", "ath", "rtw", "brcm")):
        return "Wi-Fi"
    return "Motherboard" if re.match(r"(nct|it8|w83|f71|asus)", chip) else chip


def psi_memory():
    t = su.read("/proc/pressure/memory")
    for line in t.splitlines():
        if line.startswith("some"):
            for part in line.split():
                if part.startswith("avg10="):
                    return float(part[6:])
    return None


def zram_active():
    if su.FAKE:
        return su.read("/fake/zram") == "1"
    return any(os.path.basename(p).startswith("zram") for p in glob.glob("/sys/block/zram*")) and \
        any("zram" in line for line in su.read("/proc/swaps").splitlines())


def service_active(name):
    rc, out, _ = su.run(["systemctl", "is-active", name], timeout=4)
    return out.strip() == "active"


MARKS = {"bad": ("✖", "bad"), "warn": ("⚠", "warnc"), "info": ("ℹ", "dim"), "ok": ("✔", "ok")}
LOOK_EVERY = 300  # seconds between looks at the logs while the page is open
SHOW = 3          # findings shown before "Show all"


class HealthPage(ui.Page):
    id = "health"
    title = "Health"
    icon = "utilities-system-monitor"
    poll_ms = 2000

    def __init__(self, app):
        super().__init__(app)
        self.header("System health", f"How {hwinfo.machine() or 'this PC'} is doing now, and what it's been through lately.")
        self.tabs = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=90)
        self.tabs.set_vhomogeneous(False)
        sw = Gtk.StackSwitcher(stack=self.tabs)
        sw.set_halign(Gtk.Align.START)
        self.body.pack_start(sw, False, False, 0)
        self.body.pack_start(self.tabs, False, False, 0)
        self.over = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.more = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.tabs.add_titled(self.over, "overview", "Overview")
        self.tabs.add_titled(self.more, "details", "Details")
        self.found, self.readable = [], True
        self.looking, self.looked, self.every, self.cleared = False, 0, False, False
        self._toggling, self._slow = False, 0

        self._tiles()
        self._trouble_card()
        self._temps_card()
        self._protection_card()
        self._busy_card()
        c, self.sensor_box = ui.card("Sensors")
        self.sensor_grid = Gtk.Grid(column_spacing=24, row_spacing=6)
        self.sensor_box.pack_start(self.sensor_grid, False, False, 0)
        self.more.pack_start(c, False, False, 0)
        c, b = ui.card("Memory hogs", "Biggest RAM users right now.")
        self.hogs = Gtk.Grid(column_spacing=24, row_spacing=4)
        b.pack_start(self.hogs, False, False, 0)
        self.more.pack_start(c, False, False, 0)
        self.refresh_protection()

    # ------------------------------------------------------------ layout
    def _tiles(self):
        top = Gtk.Grid(column_spacing=14, row_spacing=14, column_homogeneous=True)
        self.tiles = {}
        for i, (k, name) in enumerate((("cpu", "CPU"), ("gpu", hwinfo.gpu_name()), ("ram", "Memory"),
                                       ("ssd", "System drive"))):
            box, _ = ui.card()
            t = ui.label(name, "dim", "small")
            t.set_ellipsize(3)
            t.set_max_width_chars(28)
            v = ui.label("–", "big")
            s = ui.label("", "dim", "small", wrap=True)
            lv = ui.level(0)
            for w in (t, v, lv, s):
                box.pack_start(w, False, False, 0)
            self.tiles[k] = (v, s, lv)
            top.attach(box, i, 0, 1, 1)
        self.over.pack_start(top, False, False, 0)

    def _trouble_card(self):
        c, b = ui.card("What went wrong", "From this PC's own logs, the last 7 days. It only reads them, and nothing leaves "
                                          "this PC.")
        self.verdict = ui.label("Looking…", "h")
        b.pack_start(self.verdict, False, False, 0)
        self.items = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        b.pack_start(self.items, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.look_b = ui.button("Look again", self.look)
        self.all_b = ui.button("", self._show_all)
        self.clear_b = ui.button("Got it, clear these", self._clear_found, tip="Hides these until something new happens")
        self.back_b = ui.button("Show cleared ones", self._show_cleared)
        for w in (self.look_b, ui.hideable(self.all_b), ui.hideable(self.clear_b), ui.hideable(self.back_b)):
            row.pack_start(w, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.over.pack_start(c, False, False, 0)

    def _graph_card(self, where, title, hint, series, **k):
        """A titled graph with its key above it. series: [(history key, name, colour)]."""
        c, b = ui.card(title, hint)
        keys, notes = Gtk.Box(spacing=22), {}
        for hk, name, colour in series:
            box, notes[hk] = graph.key(name, colour)
            keys.pack_start(box, False, False, 0)
        b.pack_start(keys, False, False, 0)
        g = graph.LineGraph([(name, colour) for _h, name, colour in series], **k)
        b.pack_start(g, False, False, 0)
        where.pack_start(c, False, False, 0)
        return g, [s[0] for s in series], notes, k["unit"]

    def _temps_card(self):
        self.graphs = [self._graph_card(
            self.over, "Temperature, last hour", "Kept while Tech Station runs, in the tray too. Point at the line to see any "
            "moment. Up to about 85°C is normal when it's working hard.",
            [("cpu_t", "CPU", graph.BLUE), ("gpu_t", "Graphics card", graph.ORANGE)],
            lo=20, hi=100, unit="°", step=20, mark=(90, "hot"))]

    def _busy_card(self):
        self.graphs.append(self._graph_card(
            self.more, "CPU and memory, last hour", "How much of each was in use.",
            [("cpu", "CPU", graph.BLUE), ("ram", "Memory", graph.ORANGE)], lo=0, hi=100, unit="%", step=25))

    def _protection_card(self):
        c, b = ui.card("Crash protection")
        self.why = ui.label("", "dim", "small", wrap=True)
        b.pack_start(self.why, False, False, 0)
        self.pressure = ui.label("", "dim", "small", wrap=True)
        b.pack_start(self.pressure, False, False, 0)
        self.zram_sw = Gtk.Switch()
        self.zram_sw.connect("state-set", self._zram)
        b.pack_start(ui.setting_row(
            "Compressed RAM swap (zram)", self.zram_sw,
            "Squeezes rarely used memory instead of crashing. About 8 GB of headroom, costs a "
            "little CPU, and never writes to your SSD."), False, False, 0)
        self.oom_sw = Gtk.Switch()
        self.oom_sw.connect("state-set", self._earlyoom)
        b.pack_start(ui.setting_row(
            "Close the worst app before a freeze (earlyoom)", self.oom_sw,
            "If memory still runs out, it closes the single biggest app (usually a browser tab "
            "or a game) instead of letting the whole PC hang. Never touches the desktop itself."),
            False, False, 0)
        self.over.pack_start(c, False, False, 0)

    # ------------------------------------------------------------ what went wrong
    def shown(self):
        super().shown()
        if time.time() - self.looked > LOOK_EVERY:
            self.look()

    def look(self):
        if self.looking:
            return
        self.looking = True
        self.look_b.set_sensitive(False)
        su.background(trouble.look, self._got)

    def _got(self, res):
        self.looking, self.looked = False, time.time()
        self.look_b.set_sensitive(True)
        if isinstance(res, Exception):
            return self.verdict.set_text(f"Couldn't read the logs: {res}")
        self.found, self.readable = res
        self._fill_found()

    def _fill_found(self):
        for ch in self.items.get_children():
            self.items.remove(ch)
        new = self.found if self.cleared else trouble.fresh(self.found)
        level, text = trouble.verdict(new, self.readable, bool(self.found))
        mark, _style = MARKS[level]
        colour = {"ok": "#7ee0a1", "info": "#a79fab", "warn": "#ffcf6e", "bad": "#ff7b7f"}[level]
        self.verdict.set_markup(f"<span foreground='{colour}'>{mark}</span>  {GLib.markup_escape_text(text)}")
        for f in new if self.every else new[:SHOW]:
            self.items.pack_start(self._finding(f), False, False, 0)
        if not self.readable:
            how = ("" if trouble.can_read() else " Your account isn't allowed to see it. To change that: sudo usermod -aG adm $USER "
                   "in a terminal, then log out and back in.")
            self.items.pack_start(ui.label("Without the system's log this only covers services that failed." + how, "dim", "small",
                                           wrap=True, sel=True), False, False, 0)
        self.items.show_all()
        self.all_b.set_label("Show fewer" if self.every else f"Show all {len(new)}")
        self.all_b.set_visible(len(new) > SHOW)
        self.clear_b.set_visible(bool(new) and not self.cleared)
        self.back_b.set_label("Hide cleared ones" if self.cleared else "Show cleared ones")
        self.back_b.set_visible(self.cleared or len(new) < len(self.found))

    def _finding(self, f):
        mark, style = MARKS[f["level"]]
        icon = ui.label(mark, style)
        icon.set_valign(Gtk.Align.START)
        icon.set_size_request(18, -1)
        bits = [f"{f['count']} times" if f["count"] > 1 else None,
                ("last " if f["count"] > 1 else "") + trouble.when_text(f["last"]) if f["last"] else "right now"]
        head = ui.label("", wrap=True)
        head.set_markup(f"<b>{GLib.markup_escape_text(f['title'])}</b>  <small>{' · '.join(x for x in bits if x)}</small>")
        text = [head, ui.label(f["detail"], "dim", "small", wrap=True)]
        if f["raw"]:
            exp = Gtk.Expander(label="What the log says")
            ui.cls(exp, "dim", "small")
            exp.add(ui.label(f["raw"][:400], "mono", "small", wrap=True, sel=True))
            text.append(exp)
        row = Gtk.Box(spacing=12)
        row.pack_start(icon, False, False, 0)
        row.pack_start(ui.vbox(*text, gap=2), True, True, 0)
        page = f["page"]
        if page and any(p.id == page for p in self.app.pages):
            name = next(p.title for p in self.app.pages if p.id == page)
            btn = ui.button(f"Open {name}", lambda: self.app.open_page(page))
            btn.set_valign(Gtk.Align.CENTER)
            row.pack_end(btn, False, False, 0)
        return row

    def _show_all(self):
        self.every = not self.every
        self._fill_found()

    def _clear_found(self):
        trouble.clear(self.found)
        self.every = self.cleared = False
        self._fill_found()
        self.status("Cleared. Anything new still shows up here.")

    def _show_cleared(self):
        self.cleared = not self.cleared
        self._fill_found()

    # ------------------------------------------------------------ the last hour
    def _fill_graphs(self):
        h = getattr(self.app, "vitals", None)
        if h is None:
            return
        for g, keys, notes, unit in self.graphs:
            g.show_lines([h.lines(k) for k in keys])
            for k in keys:
                top = h.peak(k)
                notes[k].set_text(f"highest {top[0]:.0f}{unit} at {time.strftime('%H:%M', time.localtime(top[1]))}" if top else
                                  "asleep or not reporting" if k == "gpu_t" else "no reading yet")

    # ------------------------------------------------------------ live
    def refresh(self):
        sens = vitals.hwmon()
        cpu_t = vitals.cpu_temp()
        load = psutil.cpu_percent() if psutil else 0
        v, s, lv = self.tiles["cpu"]
        v.set_text(f"{cpu_t:.0f}°C" if cpu_t is not None else "–")
        s.set_text(f"{load:.0f}% busy · {hwinfo.cpu_name()}")
        lv.set_value(min(1, (cpu_t or 0) / 100))

        g = vitals.gpu_quick()
        v, s, lv = self.tiles["gpu"]
        if g:
            v.set_text(f"{g['temp']}°C")
            s.set_text(f"{g['util']}% busy · {g['power']} W")
            try:
                lv.set_value(min(1, float(g["temp"]) / 95))
            except ValueError:
                pass
        else:
            v.set_text("asleep")
            s.set_text("Not in use, or the NVIDIA driver isn't loaded")
            lv.set_value(0)

        v, s, lv = self.tiles["ram"]
        if psutil:
            vm = psutil.virtual_memory()
            sw = psutil.swap_memory()
            v.set_text(f"{vm.percent:.0f}%")
            s.set_text(f"{(vm.total - vm.available) / 2**30:.1f} of {vm.total / 2**30:.1f} GB · "
                       + (f"swap {sw.used / 2**30:.1f}/{sw.total / 2**30:.1f} GB" if sw.total else "no swap"))
            lv.set_value(vm.percent / 100)

        ssd = [x for chip, lab, k, x in sens if chip == "nvme" and k == "temp"]
        v, s, lv = self.tiles["ssd"]
        v.set_text(f"{ssd[0]:.0f}°C" if ssd else "–")
        s.set_text(hwinfo.system_drive())
        lv.set_value(min(1, (ssd[0] if ssd else 0) / 85))
        lv.get_style_context().add_class("cool")

        for ch in self.sensor_grid.get_children():
            self.sensor_grid.remove(ch)
        row = 0
        for chip, lab, kind, val in sens:
            if chip == "coretemp" and "Package" not in lab and "Core" not in lab:
                continue
            name = chip_name(chip)
            txt = f"{val:.0f}°C" if kind == "temp" else (f"{val:.0f} RPM" if val else "0 RPM (resting)")
            col = row % 3
            r = row // 3
            self.sensor_grid.attach(ui.label(f"{name} · {lab}", "dim", "small"), col * 2, r, 1, 1)
            hot = kind == "temp" and val >= 85
            self.sensor_grid.attach(ui.label(txt, "b", "bad" if hot else "b"), col * 2 + 1, r, 1, 1)
            row += 1
        self.sensor_grid.show_all()

        p = psi_memory()
        if p is not None:
            word = "fine" if p < 5 else ("under pressure" if p < 30 else "struggling")
            self.pressure.set_text(f"Memory pressure right now: {p:.1f}% ({word}).")

        self._fill_graphs()
        if self.looked and time.time() - self.looked > LOOK_EVERY:
            self.look()

        self._slow += 1
        if self._slow % 3 == 1:
            self._fill_hogs()
            self.refresh_protection()

    def _fill_hogs(self):
        for ch in self.hogs.get_children():
            self.hogs.remove(ch)
        if not psutil:
            self.hogs.attach(ui.label("python3-psutil isn't installed", "dim"), 0, 0, 1, 1)
            return
        procs = {}
        for p in psutil.process_iter(["name", "memory_info"]):
            try:
                n = p.info["name"] or "?"
                procs[n] = procs.get(n, 0) + p.info["memory_info"].rss
            except (psutil.Error, AttributeError, TypeError):
                continue
        total = psutil.virtual_memory().total
        for i, (n, rss) in enumerate(sorted(procs.items(), key=lambda kv: -kv[1])[:6]):
            self.hogs.attach(ui.label(n, "b"), 0, i, 1, 1)
            self.hogs.attach(ui.label(f"{rss / 2**30:.2f} GB", "dim"), 1, i, 1, 1)
            self.hogs.attach(ui.level(rss / total * 4), 2, i, 1, 1)
        self.hogs.show_all()

    # ------------------------------------------------------------ protection
    def refresh_protection(self):
        if psutil:
            ram, swap = psutil.virtual_memory().total / 2**30, psutil.swap_memory().total / 2**30
            self.why.set_text(
                (f"{ram:.0f} GB of RAM and no swap at all. When memory runs out, Linux has nowhere to put "
                 "anything and the whole desktop locks up. These two fix that.") if swap < 0.1 else
                (f"{ram:.0f} GB of RAM and {swap:.1f} GB of swap. These keep a memory spike from freezing "
                 "the desktop."))
        self._toggling = True
        self.zram_sw.set_state(zram_active())
        self.zram_sw.set_active(zram_active())
        oom = service_active("earlyoom")
        self.oom_sw.set_state(oom)
        self.oom_sw.set_active(oom)
        self._toggling = False

    def _helper_toggle(self, sw, verb, on, what):
        if self._toggling:
            return False
        sw.set_sensitive(False)
        self.status(f"{'Turning on' if on else 'Turning off'} {what}… (may install a package)")

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            sw.set_sensitive(True)
            self.status(msg if msg else ("Done." if ok else "Failed."))
            self.refresh_protection()
        su.background(lambda: su.helper(verb, "on" if on else "off"), done)
        return True  # we set the real state ourselves when it finishes

    def _zram(self, sw, on):
        return self._helper_toggle(sw, "zram", on, "compressed RAM swap")

    def _earlyoom(self, sw, on):
        return self._helper_toggle(sw, "earlyoom", on, "earlyoom")
