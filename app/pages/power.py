"""Power page: profile, CPU (turbo, perf range, EPP), screen/sleep/lid, battery."""
from gi.repository import GLib, Gtk

import hwinfo
import sysutil as su
import ui

CPU = "/sys/devices/system/cpu"
PSTATE = f"{CPU}/intel_pstate"
PSU = "/sys/class/power_supply"
PWR = "org.cinnamon.settings-daemon.plugins.power"

TIMES = [(0, "Never"), (60, "1 min"), (120, "2 min"), (300, "5 min"), (600, "10 min"), (900, "15 min"),
         (1200, "20 min"), (1800, "30 min"), (2700, "45 min"), (3600, "1 hour"), (7200, "2 hours")]
LID = [("suspend", "Sleep"), ("hibernate", "Hibernate"), ("shutdown", "Shut down"), ("blank", "Turn screen off"),
       ("nothing", "Do nothing")]
BUTTON = [("interactive", "Ask what to do"), ("suspend", "Sleep"), ("hibernate", "Hibernate"),
          ("shutdown", "Shut down"), ("nothing", "Do nothing")]
EPP = [("performance", "Performance"), ("balance_performance", "Balanced, leaning fast"),
       ("default", "Default"), ("balance_power", "Balanced, leaning quiet"), ("power", "Power saving")]
PROFILES = [("performance", "Performance", "Full speed. Fans spin up more."),
            ("balanced", "Balanced", "Normal everyday mode."),
            ("power-saver", "Power saver", "Cooler and quieter, slower.")]


def ppd_get():
    rc, out, _ = su.run(["powerprofilesctl", "get"], timeout=5)
    return out.strip() if rc == 0 else None


def battery():
    for d in su.listdir(PSU):
        if su.read(f"{PSU}/{d}/type") == "Battery" or d.startswith("BAT"):
            p = f"{PSU}/{d}"
            g = lambda k: su.read(f"{p}/{k}")  # noqa: E731
            try:
                full = int(g("energy_full") or g("charge_full") or 0)
                design = int(g("energy_full_design") or g("charge_full_design") or 0)
            except ValueError:
                full = design = 0
            return {"pct": g("capacity"), "status": g("status"), "cycles": g("cycle_count"),
                    "health": round(full / design * 100) if design else None}
    return None


def on_ac():
    for d in su.listdir(PSU):
        if su.read(f"{PSU}/{d}/type") == "Mains":
            return su.read(f"{PSU}/{d}/online") == "1"
    return None


class PowerPage(ui.Page):
    id = "power"
    title = "Power"
    icon = "battery-full-charged"
    poll_ms = 5000

    def __init__(self, app):
        super().__init__(app)
        self.header("Power", "Performance profile, CPU limits, sleep timers and battery.")
        self._quiet = False

        # --- profile
        c, b = ui.card("Power profile", "Same switch as your desktop's battery menu.")
        self.prof_btns = {}
        row = Gtk.Box(spacing=8, homogeneous=True)
        cur = ppd_get()
        for pid, name, desc in PROFILES:
            tb = Gtk.ToggleButton()
            tb.add(ui.vbox(ui.label(name, "b", x=0.5), ui.label(desc, "dim", "small", wrap=True, x=0.5), gap=2))
            tb.set_active(pid == cur)
            tb.connect("toggled", lambda w, pid=pid: w.get_active() and self.set_profile(pid))
            self.prof_btns[pid] = tb
            row.pack_start(tb, True, True, 0)
        b.pack_start(row, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        # --- CPU
        c, b = ui.card(f"CPU ({hwinfo.cpu_name()})", "Asks for your password the first time. Changing the power "
                                          "profile above resets the energy preference.")
        self.turbo = Gtk.Switch()
        self.turbo.connect("state-set", self._turbo)
        b.pack_start(ui.setting_row("Turbo boost", self.turbo,
                                    "Lets cores go up to 5.0 GHz. Off = much cooler and quieter, "
                                    "about 2.6 GHz max."), False, False, 0)
        self.maxp = ui.slider(100, 20, 100, 5, lambda _v: self._perf(), on_release=True)
        b.pack_start(ui.setting_row("Maximum speed (%)", self.maxp,
                                    "Cap the CPU to keep temps down during long sessions."), False, False, 0)
        self.minp = ui.slider(16, 5, 100, 1, lambda _v: self._perf(), on_release=True)
        b.pack_start(ui.setting_row("Minimum speed (%)", self.minp, "Leave this low unless you know why."),
                     False, False, 0)
        self.epp = ui.combo(EPP, None, self._epp)
        b.pack_start(ui.setting_row("Energy preference", self.epp,
                                    "How eagerly the CPU speeds up."), False, False, 0)
        self.persist = Gtk.Switch()
        self.persist.connect("state-set", self._persist)
        b.pack_start(ui.setting_row("Keep these after a reboot", self.persist,
                                    "Off: CPU settings go back to normal when you restart."), False, False, 0)
        self.cpu_live = ui.label("", "dim", "small")
        b.pack_start(self.cpu_live, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        # --- screen / sleep
        s = su.gsettings(PWR)
        c, b = ui.card("Screen and sleep", "Plugged in / on battery.")
        if s:
            b.pack_start(self._timer_row("Turn the screen off after", "sleep-display-ac", "sleep-display-battery"),
                         False, False, 0)
            b.pack_start(self._timer_row("Sleep after", "sleep-inactive-ac-timeout",
                                         "sleep-inactive-battery-timeout"), False, False, 0)
            b.pack_start(self._choice_row("When the lid closes", "lid-close-ac-action",
                                          "lid-close-battery-action", LID), False, False, 0)
            b.pack_start(ui.setting_row("Power button", ui.combo(BUTTON, s.get_string("button-power"),
                                        lambda v: s.set_string("button-power", v))), False, False, 0)
            b.pack_start(ui.setting_row("Lock when waking up", ui.switch(
                s.get_boolean("lock-on-suspend"), lambda v: s.set_boolean("lock-on-suspend", v))), False, False, 0)
            b.pack_start(ui.setting_row("Dim the screen when idle (on battery)", ui.switch(
                s.get_boolean("idle-dim-battery"), lambda v: s.set_boolean("idle-dim-battery", v))), False, False, 0)
            b.pack_start(ui.setting_row("Dim the screen when idle (plugged in)", ui.switch(
                s.get_boolean("idle-dim-ac"), lambda v: s.set_boolean("idle-dim-ac", v))), False, False, 0)
        sess = su.gsettings("org.cinnamon.desktop.session")
        if sess:
            cur = sess.get_uint("idle-delay")
            opts = TIMES if any(t == cur for t, _ in TIMES) else TIMES + [(cur, ui.fmt_secs(cur))]
            b.pack_start(ui.setting_row("Screensaver starts after", ui.combo(
                opts, cur, lambda v: sess.set_uint("idle-delay", int(v)))), False, False, 0)
        self.body.pack_start(c, False, False, 0)

        # --- battery
        c, b = ui.card("Battery")
        self.bat = ui.label("", "b")
        self.bat2 = ui.label("", "dim", "small", wrap=True)
        b.pack_start(self.bat, False, False, 0)
        b.pack_start(self.bat2, False, False, 0)
        if s:
            b.pack_start(ui.setting_row("When the battery is almost empty", ui.combo(
                [("hibernate", "Hibernate"), ("shutdown", "Shut down"), ("suspend", "Sleep"),
                 ("nothing", "Do nothing")], s.get_string("critical-battery-action"),
                lambda v: s.set_string("critical-battery-action", v))), False, False, 0)
            b.pack_start(ui.setting_row("Low battery warning at (%)", ui.spin(
                s.get_int("percentage-low"), 5, 50, 1, lambda v: s.set_int("percentage-low", int(v)))),
                False, False, 0)
        self.body.pack_start(c, False, False, 0)
        self.read_cpu()

    def _timer_row(self, title, ac_key, bat_key):
        s = su.gsettings(PWR)
        row = Gtk.Box(spacing=8)
        for key, tag in ((ac_key, "🔌"), (bat_key, "🔋")):
            cur = s.get_int(key)
            opts = TIMES if any(t == cur for t, _ in TIMES) else TIMES + [(cur, ui.fmt_secs(cur))]
            row.pack_start(ui.label(tag), False, False, 0)
            row.pack_start(ui.combo(opts, cur, lambda v, key=key: s.set_int(key, int(v))), False, False, 0)
        return ui.setting_row(title, row)

    def _choice_row(self, title, ac_key, bat_key, opts):
        s = su.gsettings(PWR)
        row = Gtk.Box(spacing=8)
        for key, tag in ((ac_key, "🔌"), (bat_key, "🔋")):
            row.pack_start(ui.label(tag), False, False, 0)
            row.pack_start(ui.combo(opts, s.get_string(key), lambda v, key=key: s.set_string(key, v)),
                           False, False, 0)
        return ui.setting_row(title, row)

    # ------------------------------------------------------------ live
    def read_cpu(self):
        self._quiet = True
        nt = su.read(f"{PSTATE}/no_turbo")
        self.turbo.set_sensitive(nt != "")
        self.turbo.set_state(nt == "0")
        self.turbo.set_active(nt == "0")
        for w, f in ((self.maxp, "max_perf_pct"), (self.minp, "min_perf_pct")):
            v = su.read(f"{PSTATE}/{f}")
            if v.isdigit():
                w.set_value(int(v))
        self.epp.set_active_id(su.read(f"{CPU}/cpu0/cpufreq/energy_performance_preference"))
        persisted = su.exists("/etc/jays-tech-station/power.json")
        self.persist.set_state(persisted)
        self.persist.set_active(persisted)
        self._quiet = False

    def refresh(self):
        cur = ppd_get()
        self._quiet = True
        for pid, tb in self.prof_btns.items():
            tb.set_active(pid == cur)
        self._quiet = False
        try:
            freqs = [int(su.read(f"{CPU}/cpu{i}/cpufreq/scaling_cur_freq") or 0) for i in range(12)]
            mhz = max(freqs) / 1000
            self.cpu_live.set_text(f"Fastest core right now: {mhz:.0f} MHz")
        except ValueError:
            pass
        b = battery()
        ac = on_ac()
        if b:
            self.bat.set_text(f"{b['pct']}% · {b['status']}" + (" · plugged in" if ac else ""))
            bits = []
            if b["health"]:
                bits.append(f"Health {b['health']}% of its original capacity")
            if b["cycles"]:
                bits.append(f"{b['cycles']} charge cycles")
            self.bat2.set_text(" · ".join(bits) + ".")
        else:
            self.bat.set_text("No battery found")

    # ------------------------------------------------------------ actions
    def set_profile(self, pid):
        if self._quiet:
            return
        for p, tb in self.prof_btns.items():
            if p != pid:
                self._quiet = True
                tb.set_active(False)
                self._quiet = False
        rc, _o, err = su.run(["powerprofilesctl", "set", pid])
        self.status(f"Power profile: {pid}" if rc == 0 else f"Couldn't switch: {err.strip()}")
        GLib.timeout_add(600, lambda: (self.read_cpu(), False)[1])

    def _do(self, *args, after=None):
        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self.status(msg)
            self.read_cpu()
            if after:
                after(ok)
        su.background(lambda: su.helper(*args), done)

    def _turbo(self, _sw, on):
        if self._quiet:
            return False
        self._do("cpu-turbo", "on" if on else "off")
        return True

    def _perf(self):
        if self._quiet:
            return
        lo, hi = int(self.minp.get_value()), int(self.maxp.get_value())
        if lo > hi:
            lo = hi
        self._do("cpu-perf", str(lo), str(hi))

    def _epp(self, v):
        if not self._quiet:
            self._do("cpu-epp", v)

    def _persist(self, _sw, on):
        if self._quiet:
            return False
        self._do("persist", "on" if on else "off")
        return True
