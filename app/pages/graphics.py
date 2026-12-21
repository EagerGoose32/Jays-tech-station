"""Graphics page: GPU mode (prime-select), live stats, run-on-NVIDIA, tearing, power, vibrance."""
import configparser
import os
import re

from gi.repository import Gio, Gtk

import hwinfo
import sysutil as su
import ui

NV_ENV = {"__NV_PRIME_RENDER_OFFLOAD": "1", "__GLX_VENDOR_LIBRARY_NAME": "nvidia",
          "__VK_LAYER_NV_optimus": "NVIDIA_only", "DRI_PRIME": "1"}
LOCAL_APPS = os.path.join(su.HOME, ".local", "share", "applications")
MODES = [("nvidia", "NVIDIA (performance)", "The NVIDIA card draws everything. Fastest, hottest, most battery. "
          "Needed for NVIDIA color/vibrance and Force Composition Pipeline."),
         ("on-demand", "On-demand (hybrid)", "Intel draws the desktop; apps you choose run on the NVIDIA card. "
          "Best balance."),
         ("intel", "Intel only (power saving)", "The NVIDIA card is switched off. Coolest and quietest. "
          "On many laptops the HDMI port is wired to the NVIDIA card, so a screen plugged in there goes dark.")]


def prime_mode():
    rc, out, _ = su.run(["prime-select", "query"], timeout=5)
    return out.strip() if rc == 0 else None


def gpu_stats():
    q = ("name,driver_version,pstate,temperature.gpu,utilization.gpu,utilization.memory,power.draw,"
         "power.limit,power.min_limit,power.max_limit,clocks.gr,clocks.max.gr,clocks.mem,"
         "memory.used,memory.total")
    rc, out, _ = su.run(["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader,nounits"], timeout=5)
    if rc != 0 or not out.strip():
        return None
    vals = [v.strip() for v in out.strip().splitlines()[0].split(",")]
    return dict(zip(q.split(","), vals))


def gpu_procs():
    rc, out, _ = su.run(["nvidia-smi"], timeout=5)
    procs = []
    if rc != 0:
        return procs
    for line in out.splitlines():
        m = re.match(r"\|\s+\d+\s+\S+\s+\S+\s+(\d+)\s+([CGM+]+)\s+(.+?)\s+(\d+MiB|N/A)\s*\|", line)
        if m:
            procs.append((m.group(1), m.group(2), os.path.basename(m.group(3).split()[0]), m.group(4)))
    return procs


def xrandr_prime_sync():
    """{output: current 0/1} for outputs that have PRIME Synchronization."""
    rc, out, _ = su.run(["xrandr", "--prop"], timeout=6)
    res, cur, connected = {}, None, False
    for line in out.splitlines():
        m = re.match(r"^(\S+) (connected|disconnected)", line)
        if m:
            cur, connected = m.group(1), m.group(2) == "connected"
            continue
        m = re.match(r"^\s+PRIME Synchronization:\s+(\d)", line)
        if m and cur and connected:
            res[cur] = m.group(1) == "1"
    return res


def nv_settings_ok():
    rc, out, err = su.run(["nvidia-settings", "-t", "-q", "GpuPowerMizerMode"], timeout=6)
    return rc == 0 and out.strip().isdigit()


class GraphicsPage(ui.Page):
    id = "graphics"
    title = "Graphics"
    icon = "video-display"
    poll_ms = 2000

    def __init__(self, app):
        super().__init__(app)
        self.header("Graphics", " + ".join(hwinfo.gpus()) or "Your graphics chips")
        self.mode = prime_mode()
        self.nv_x = None

        # --- mode
        c, b = ui.card("GPU mode", "Switching takes effect after you log out and back in.")
        self.mode_btns = {}
        group = None
        for mid, name, desc in MODES:
            rb = Gtk.RadioButton.new_with_label_from_widget(group, name + ("  · current" if mid == self.mode else ""))
            group = group or rb
            rb.set_active(mid == self.mode)
            self.mode_btns[mid] = rb
            box = ui.vbox(rb, ui.label(desc, "dim", "small", wrap=True), gap=2)
            box.set_margin_start(4)
            b.pack_start(box, False, False, 0)
        self.mode_apply = ui.button("Switch mode", self.switch_mode, "go")
        self.mode_note = ui.label("", "dim", "small")
        b.pack_start(ui.hbox(self.mode_apply, self.mode_note), False, False, 4)
        self.body.pack_start(c, False, False, 0)

        # --- live
        c, b = ui.card("Live")
        self.live = Gtk.Grid(column_spacing=28, row_spacing=6)
        b.pack_start(self.live, False, False, 0)
        self.procs_lbl = ui.label("", "dim", "small", wrap=True)
        b.pack_start(self.procs_lbl, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        # --- run on NVIDIA
        c, b = ui.card("Run on the NVIDIA card", "In On-demand mode, apps use Intel unless you say otherwise. "
                                         "Launch one here, or tick 'Always' so the app menu starts it on "
                                         "the NVIDIA card every time. Steam games: set the launch option to "
                                         "__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia %command%")
        self.search = Gtk.SearchEntry(placeholder_text="Find an app…")
        self.search.connect("search-changed", lambda *_: self.apps.invalidate_filter())
        b.pack_start(self.search, False, False, 0)
        self.apps = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.apps.set_filter_func(self._app_filter)
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.set_size_request(-1, 260)
        sc.add(self.apps)
        b.pack_start(sc, False, False, 0)
        self.body.pack_start(c, False, False, 0)
        self._fill_apps()

        # --- tearing
        c, self.tear_box = ui.card("Screen tearing")
        self.body.pack_start(c, False, False, 0)

        # --- power / color
        c, b = ui.card("NVIDIA power and color")
        st = gpu_stats() or {}
        try:
            lo, hi, cur = float(st.get("power.min_limit", 10)), float(st.get("power.max_limit", 50)), \
                float(st.get("power.limit", st.get("power.max_limit", 50)))
        except ValueError:
            lo, hi, cur = 10, 50, 50
        lo = max(lo, 10)
        self.pl = ui.slider(cur, lo, hi, 1, self.set_power_limit, width=260, on_release=True)
        b.pack_start(ui.setting_row("Power limit (watts)", self.pl,
                                    f"Lower = cooler and quieter, a bit slower. Default {hi:.0f} W. "
                                    "Some laptop GPUs refuse this; you'll see a message if yours does. "
                                    "Resets at reboot."), False, False, 0)
        self.pm = ui.combo([(0, "Adaptive"), (1, "Prefer maximum performance"), (2, "Auto")], None,
                           self.set_powermizer)
        b.pack_start(ui.setting_row("PowerMizer", self.pm, "NVIDIA mode only."), False, False, 0)
        self.vib = ui.slider(0, -1024, 1023, 16, self.set_vibrance, width=260, on_release=True)
        b.pack_start(ui.setting_row("Digital vibrance", self.vib,
                                    "Color saturation. NVIDIA mode only. 0 is normal."), False, False, 0)
        self.nv_note = ui.label("", "note", "small", wrap=True)
        b.pack_start(self.nv_note, False, False, 0)
        self.body.pack_start(c, False, False, 0)
        self._fill_tearing()
        self._nv_controls()

    # ------------------------------------------------------------ mode
    def switch_mode(self):
        want = next(m for m, rb in self.mode_btns.items() if rb.get_active())
        if want == self.mode:
            self.mode_note.set_text("Already in that mode.")
            return
        if want == "intel" and not ui.confirm(self.app.win, "Turn the NVIDIA card off?",
                                              "On many laptops the HDMI port is wired to the NVIDIA card, so whatever's plugged into "
                                              "it goes dark until you switch back.", "Switch to Intel only"):
            return
        self.mode_apply.set_sensitive(False)
        self.mode_note.set_text("Switching… (this can take a minute)")

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self.mode_apply.set_sensitive(True)
            if ok:
                self.mode = want
                self.mode_note.set_text("Done. Log out and back in to use it.")
            else:
                self.mode_note.set_text(msg)
        su.background(lambda: su.helper("prime", want), done)

    # ------------------------------------------------------------ live
    def refresh(self):
        st = gpu_stats()
        for ch in self.live.get_children():
            self.live.remove(ch)
        if not st:
            self.live.attach(ui.label("The NVIDIA card is asleep or the driver isn't answering.", "dim"), 0, 0, 1, 1)
            self.live.show_all()
            return
        items = [
            ("Temperature", f"{st['temperature.gpu']}°C"),
            ("Load", f"{st['utilization.gpu']}%"),
            ("Power", f"{st['power.draw']} / {st['power.limit']} W"),
            ("Clock", f"{st['clocks.gr']} / {st['clocks.max.gr']} MHz"),
            ("Memory clock", f"{st['clocks.mem']} MHz"),
            ("VRAM", f"{st['memory.used']} / {st['memory.total']} MiB"),
            ("Power state", st["pstate"] + ("  (idle)" if st["pstate"] in ("P5", "P8") else "")),
            ("Driver", st["driver_version"]),
        ]
        for i, (k, v) in enumerate(items):
            r, cidx = divmod(i, 4)
            self.live.attach(ui.vbox(ui.label(k, "dim", "small"), ui.label(v, "b"), gap=0), cidx, r, 1, 1)
        self.live.show_all()
        procs = gpu_procs()
        self.procs_lbl.set_text("Using the NVIDIA card: " + (", ".join(f"{n} ({mem})" for _pid, _t, n, mem in procs)
                                                    if procs else "nothing right now"))

    # ------------------------------------------------------------ apps
    def _fill_apps(self):
        for ch in self.apps.get_children():
            self.apps.remove(ch)
        infos = [a for a in Gio.AppInfo.get_all() if a.should_show()] if not su.FAKE else []
        for a in sorted(infos, key=lambda a: a.get_display_name().lower()):
            row = Gtk.ListBoxRow()
            row.app_name = a.get_display_name().lower()
            box = Gtk.Box(spacing=10)
            box.set_margin_top(3)
            box.set_margin_bottom(3)
            icon = a.get_icon()
            img = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.LARGE_TOOLBAR) if icon else Gtk.Image()
            box.pack_start(img, False, False, 0)
            box.pack_start(ui.label(a.get_display_name()), True, True, 0)
            always = Gtk.CheckButton(label="Always")
            always.set_active(self._is_always(a))
            always.connect("toggled", lambda w, a=a: self._set_always(a, w.get_active()))
            box.pack_end(always, False, False, 0)
            box.pack_end(ui.button("Launch on NVIDIA", lambda a=a: self.launch(a)), False, False, 0)
            row.add(box)
            self.apps.add(row)
        self.apps.show_all()

    def _app_filter(self, row):
        q = self.search.get_text().strip().lower()
        return not q or q in getattr(row, "app_name", "")

    def launch(self, app):
        ctx = Gio.AppLaunchContext()
        for k, v in NV_ENV.items():
            ctx.setenv(k, v)
        try:
            app.launch([], ctx)
            self.status(f"Started {app.get_display_name()} on the NVIDIA card.")
        except Exception as e:  # noqa: BLE001
            self.status(f"Couldn't start it: {e}")

    def _local_path(self, app):
        return os.path.join(LOCAL_APPS, app.get_id() or "")

    def _is_always(self, app):
        p = self._local_path(app)
        if not os.path.isfile(p):
            return False
        try:
            with open(p) as f:
                return "X-TechStation-GPU=true" in f.read()
        except OSError:
            return False

    def _set_always(self, app, on):
        """Write (or remove) a user copy of the launcher with PrefersNonDefaultGPU=true.
        Cinnamon + switcheroo-control honor it, so the menu starts it on the NVIDIA card."""
        p = self._local_path(app)
        src = app.get_filename()
        if not src:
            return
        try:
            if on:
                cp = configparser.RawConfigParser(strict=False, interpolation=None)
                cp.optionxform = str
                cp.read(src)
                if "Desktop Entry" not in cp:
                    return
                cp["Desktop Entry"]["PrefersNonDefaultGPU"] = "true"
                cp["Desktop Entry"]["X-KDE-RunOnDiscreteGpu"] = "true"
                cp["Desktop Entry"]["X-TechStation-GPU"] = "true"
                os.makedirs(LOCAL_APPS, exist_ok=True)
                with open(p, "w") as f:
                    cp.write(f, space_around_delimiters=False)
                self.status(f"{app.get_display_name()} will start on the NVIDIA card from the menu.")
            elif self._is_always(app):
                os.remove(p)
                self.status(f"{app.get_display_name()} back to normal.")
        except Exception as e:  # noqa: BLE001
            self.status(f"Couldn't change that launcher: {e}")

    # ------------------------------------------------------------ tearing
    def _fill_tearing(self):
        b = self.tear_box
        for ch in b.get_children()[1:]:
            b.remove(ch)
        sync = xrandr_prime_sync()
        if self.mode == "nvidia":
            sw = ui.switch(su.conf_get("ffcp", False), self.set_ffcp)
            b.pack_start(ui.setting_row("Force Composition Pipeline", sw,
                                        "NVIDIA's own tear fix. Tiny bit of input lag. Tech Station reapplies it "
                                        "at login."), False, False, 0)
        if sync:
            for out, on in sync.items():
                sw = ui.switch(on, lambda v, out=out: self.set_prime_sync(out, v))
                b.pack_start(ui.setting_row(f"PRIME Sync on {out}", sw,
                                            "Stops tearing on screens the NVIDIA card drives while Intel draws the "
                                            "desktop (your HDMI port in On-demand mode)."), False, False, 0)
        if not sync and self.mode != "nvidia":
            b.pack_start(ui.label("Nothing to fix here in this mode. The Intel panel doesn't tear under "
                                  "Cinnamon's compositor.", "dim", "small", wrap=True), False, False, 0)
        b.pack_start(ui.label("The Intel 'TearFree' option isn't offered: this X server setup doesn't "
                              "support it on modesetting yet, and forcing it can break hybrid graphics.",
                              "dim", "small", wrap=True), False, False, 0)
        b.show_all()

    def set_prime_sync(self, out, on):
        rc, _o, err = su.run(["xrandr", "--output", out, "--set", "PRIME Synchronization", "1" if on else "0"])
        sync = su.conf_get("prime_sync", {})
        sync[out] = on
        su.conf_set("prime_sync", sync)
        self.status(f"PRIME Sync {'on' if on else 'off'} for {out}." if rc == 0 else f"xrandr said: {err.strip()}")

    def set_ffcp(self, on):
        su.conf_set("ffcp", on)
        ok, msg = apply_ffcp(on)
        self.status(msg)

    # ------------------------------------------------------------ power / color
    def _nv_controls(self):
        self.nv_x = nv_settings_ok()
        for w in (self.pm, self.vib):
            w.set_sensitive(self.nv_x)
        if self.nv_x:
            rc, out, _ = su.run(["nvidia-settings", "-t", "-q", "GpuPowerMizerMode"])
            self.pm.set_active_id(out.strip())
            rc, out, _ = su.run(["nvidia-settings", "-t", "-q", "DigitalVibrance"])
            try:
                self.vib.set_value(int(out.split()[0]))
            except (ValueError, IndexError):
                pass
            self.nv_note.set_text("Vibrance and PowerMizer reset when you log out; Tech Station reapplies "
                                  "them at login.")
        else:
            self.nv_note.set_text("PowerMizer and vibrance need NVIDIA mode. In On-demand mode the Intel chip "
                                  "draws your screens, so NVIDIA's settings tool has nothing to talk to.")

    def set_power_limit(self, w):
        w = int(w)

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self.status(f"GPU power limit {w} W." if ok else f"The NVIDIA card refused: {msg}")
        su.background(lambda: su.helper("gpu-pl", str(w)), done)

    def set_powermizer(self, v):
        if self.nv_x:
            su.run(["nvidia-settings", "-a", f"GpuPowerMizerMode={v}"])
            su.conf_set("powermizer", int(v))

    def set_vibrance(self, v):
        if self.nv_x:
            su.run(["nvidia-settings", "-a", f"DigitalVibrance={int(v)}"])
            su.conf_set("vibrance", int(v))


def apply_ffcp(on):
    """Add/remove ForceFullCompositionPipeline on the current NVIDIA metamode."""
    rc, out, err = su.run(["nvidia-settings", "-t", "-q", "CurrentMetaMode"])
    if rc != 0 or "::" not in out:
        return False, "Only works in NVIDIA mode."
    mm = out.split("::", 1)[1].strip()
    parts = []
    for disp in mm.split(","):
        disp = disp.strip()
        if not disp:
            continue
        m = re.match(r"^(.*?)\{(.*)\}\s*$", disp)
        head, opts = (m.group(1).strip(), m.group(2)) if m else (disp, "")
        opts = [o.strip() for o in opts.split(",") if o.strip()
                and not o.strip().startswith(("ForceCompositionPipeline", "ForceFullCompositionPipeline"))]
        if on:
            opts += ["ForceCompositionPipeline=On", "ForceFullCompositionPipeline=On"]
        parts.append(f"{head} {{{', '.join(opts)}}}" if opts else head)
    rc, _o, err = su.run(["nvidia-settings", "--assign", f"CurrentMetaMode={', '.join(parts)}"])
    return rc == 0, ("Composition pipeline " + ("on." if on else "off.")) if rc == 0 else err.strip()


def reapply_at_login():
    """Called by the tray at login: put back NVIDIA/xrandr bits that don't survive a logout."""
    for out, on in (su.conf_get("prime_sync", {}) or {}).items():
        su.run(["xrandr", "--output", out, "--set", "PRIME Synchronization", "1" if on else "0"])
    if nv_settings_ok():
        if su.conf_get("ffcp"):
            apply_ffcp(True)
        if su.conf_get("vibrance") is not None:
            su.run(["nvidia-settings", "-a", f"DigitalVibrance={su.conf_get('vibrance')}"])
        if su.conf_get("powermizer") is not None:
            su.run(["nvidia-settings", "-a", f"GpuPowerMizerMode={su.conf_get('powermizer')}"])
