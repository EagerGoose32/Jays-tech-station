"""Health page: temps, fans, CPU/RAM, memory pressure, crash protection."""
import glob
import os

from gi.repository import Gtk

import hwinfo
import sysutil as su
import ui

try:
    import psutil
except ImportError:  # installer pulls python3-psutil, but don't die without it
    psutil = None


def hwmon():
    """[(chip, label, kind, value)] from /sys/class/hwmon."""
    out = []
    base = "/sys/class/hwmon"
    for h in su.listdir(base):
        d = f"{base}/{h}"
        chip = su.read(f"{d}/name")
        for f in su.listdir(d):
            if f.endswith("_input") and (f.startswith("temp") or f.startswith("fan")):
                raw = su.read(f"{d}/{f}")
                try:
                    v = int(raw)
                except ValueError:
                    continue
                lab = su.read(f"{d}/{f.replace('_input', '_label')}") or f.split("_")[0]
                kind = "temp" if f.startswith("temp") else "fan"
                out.append((chip, lab, kind, v / 1000 if kind == "temp" else v))
    return out


CHIP_NAMES = {"coretemp": "CPU", "pch_cometlake": "Chipset", "nvme": "NVMe SSD", "acpitz": "Motherboard",
              "k10temp": "CPU", "amdgpu": "GPU", "iwlwifi_1": "Wi-Fi", "thinkpad": "Fans", "hp": "Fans",
              "dell_smm": "Fans", "asus": "Fans"}


def gpu_quick():
    rc, out, _ = su.run(["nvidia-smi", "--query-gpu=temperature.gpu,utilization.gpu,power.draw",
                         "--format=csv,noheader,nounits"], timeout=4)
    if rc != 0 or not out.strip():
        return None
    p = [x.strip() for x in out.strip().splitlines()[0].split(",")]
    return {"temp": p[0], "util": p[1], "power": p[2]}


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


class HealthPage(ui.Page):
    id = "health"
    title = "Health"
    icon = "utilities-system-monitor"
    poll_ms = 2000

    def __init__(self, app):
        super().__init__(app)
        self.header("System health", f"Live temps, fans and memory on {hwinfo.machine() or 'this PC'}.")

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
        self.body.pack_start(top, False, False, 0)

        c, self.sensor_box = ui.card("Sensors")
        self.sensor_grid = Gtk.Grid(column_spacing=24, row_spacing=6)
        self.sensor_box.pack_start(self.sensor_grid, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        c, b = ui.card("Memory hogs", "Biggest RAM users right now.")
        self.hogs = Gtk.Grid(column_spacing=24, row_spacing=4)
        b.pack_start(self.hogs, False, False, 0)
        self.body.pack_start(c, False, False, 0)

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
        self.body.pack_start(c, False, False, 0)
        self._toggling = False
        self._slow = 0
        self.refresh_protection()

    # ------------------------------------------------------------ live
    def refresh(self):
        sens = hwmon()
        cpu_temps = [v for chip, lab, k, v in sens if (chip == "coretemp" and "Package" in lab)
                     or (chip == "k10temp" and lab in ("Tctl", "Tdie"))]
        cpu_t = cpu_temps[0] if cpu_temps else None
        load = psutil.cpu_percent() if psutil else 0
        v, s, lv = self.tiles["cpu"]
        v.set_text(f"{cpu_t:.0f}°C" if cpu_t is not None else "–")
        s.set_text(f"{load:.0f}% busy · {hwinfo.cpu_name()}")
        lv.set_value(min(1, (cpu_t or 0) / 100))

        g = gpu_quick()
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
            name = CHIP_NAMES.get(chip) or ("Wi-Fi" if chip.startswith(("mt7", "iwlwifi", "ath", "rtw", "brcm")) else chip)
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
