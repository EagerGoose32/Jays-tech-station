"""Android dev → Device tools: the developer-options switches you flip all day (taps, layout bounds,
overdraw, animation speed), dark mode / text size / screen size for testing layouts, a clean status
bar for store screenshots, fake battery levels and Doze, port forwarding to your PC, and screen capture."""
import os
import re
import subprocess
import time

from gi.repository import Gtk

import adb
import devkit
import sysutil as su
import ui

SHOTS = os.path.join(su.HOME, "Pictures", "Phone", "Screenshots")
ANIM_KEYS = ("window_animation_scale", "transition_animation_scale", "animator_duration_scale")
ANIMS = [("0", "Off (fastest, good for tests)"), ("0.5", "Half"), ("1", "Normal"), ("2", "Slow ×2"),
         ("5", "Very slow ×5 (check animations)")]
SIZES = [("", "Phone's own"), ("720x1280", "Small phone (720×1280)"), ("1080x1920", "Regular (1080×1920)"),
         ("1080x2400", "Tall (1080×2400)"), ("1600x2560", "Tablet (1600×2560)")]


class DevToolsPage(ui.Page):
    id = "devtools"
    title = "Device tools"
    icon = "preferences-system"

    def __init__(self, app):
        super().__init__(app)
        self._loading = False
        self.rec = None
        self.header("Device tools", "Developer options without digging through the phone's settings. Everything "
                                    "here can be switched back; 'Put everything back' undoes it all.")
        self.bar = devkit.DeviceBar(self, lambda s: self.read_state())
        self.body.pack_start(self.bar.widget, False, False, 0)
        self.w = {}

        c, b = ui.card("Screen")
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Screenshot", self.screenshot, "go"), False, False, 0)
        self.rec_btn = ui.button("● Record (up to 3 min)", self.record)
        row.pack_start(self.rec_btn, False, False, 0)
        row.pack_start(ui.button("Mirror on this PC", lambda: self.bar.need() and self.status(
            adb.mirror(self.bar.serial, "Android dev")[1])), False, False, 0)
        row.pack_start(ui.button("Open folder", lambda: (os.makedirs(SHOTS, exist_ok=True),
                                                         su.run(["xdg-open", SHOTS], timeout=3))), False, False, 0)
        b.pack_start(row, False, False, 0)
        b.pack_start(ui.label(f"Saved to {SHOTS.replace(su.HOME, '~')}.", "dim", "small"), False, False, 0)
        self.body.pack_start(c, False, False, 0)

        c, b = ui.card("See what's going on", "Overlays drawn on top of every app.")
        for key, title, hint in (
                ("taps", "Show taps", "A dot wherever you touch; great for screen recordings."),
                ("pointer", "Pointer location", "Crosshair with exact coordinates."),
                ("bounds", "Layout bounds", "Outlines and margins of every view."),
                ("overdraw", "GPU overdraw", "Tints areas drawn more than once (red = drawn 4+ times)."),
                ("bars", "Rendering speed bars", "Bars per frame; above the green line means jank."),
                ("awake", "Stay awake while charging", "Screen never sleeps while plugged in.")):
            self.w[key] = ui.switch(False, lambda v, k=key: self.flip(k, v))
            b.pack_start(ui.setting_row(title, self.w[key], hint), False, False, 0)
        self.w["anim"] = ui.combo(ANIMS, "1", lambda v: self.flip("anim", v))
        b.pack_start(ui.setting_row("Animation speed", self.w["anim"]), False, False, 0)
        self.body.pack_start(c, False, False, 0)

        c, b = ui.card("Test your layout", "How does your app look in dark mode, with big text, on a small or "
                                           "huge screen?")
        self.w["dark"] = ui.switch(False, lambda v: self.flip("dark", v))
        b.pack_start(ui.setting_row("Dark mode", self.w["dark"]), False, False, 0)
        self.w["font"] = ui.slider(1.0, 0.85, 2.0, 0.05, lambda v: self.flip("font", round(v, 2)), digits=2,
                                   on_release=True)
        b.pack_start(ui.setting_row("Text size", self.w["font"], "1.00 is normal; 1.30+ is what many people use."),
                     False, False, 0)
        self.w["size"] = ui.combo(SIZES, "", lambda v: self.flip("size", v))
        b.pack_start(ui.setting_row("Pretend screen size", self.w["size"]), False, False, 0)
        self.w["density"] = ui.slider(420, 200, 640, 10, None)
        self.dens_row = ui.setting_row("Display size (dpi)", self.w["density"], "Smaller number = more fits on screen.")
        self.w["density"].connect("button-release-event", lambda w, _e: (self.flip("density", int(w.get_value())),
                                                                          False)[1])
        b.pack_start(self.dens_row, False, False, 0)
        self.w["demo"] = ui.switch(False, lambda v: self.flip("demo", v))
        b.pack_start(ui.setting_row("Clean status bar (demo mode)", self.w["demo"],
                                    "12:00, full battery and signal, no notification icons: for Play Store "
                                    "screenshots."), False, False, 0)
        self.body.pack_start(c, False, False, 0)

        c, b = ui.card("Battery & sleep", "Fake it to test low-battery warnings and Doze (deep sleep) behaviour.")
        self.batt = ui.slider(15, 1, 100, 1, None, on_release=True)
        row = Gtk.Box(spacing=8)
        row.pack_start(self.batt, False, False, 0)
        row.pack_start(ui.button("Pretend this level, unplugged", self.fake_battery), False, False, 0)
        row.pack_start(ui.button("Real battery again", lambda: self._sh(["dumpsys", "battery", "reset"],
                                                                        "Battery is real again.")), False, False, 0)
        b.pack_start(ui.setting_row("Battery level", row), False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Go into Doze now", lambda: self._sh(
            ["dumpsys", "deviceidle", "force-idle"], "Phone is in Doze: background work and network are paused."
            " (Screen must be off and unplugged; this forces it anyway.)")), False, False, 0)
        row.pack_start(ui.button("Wake up", lambda: self._sh(["dumpsys", "deviceidle", "unforce"],
                                                             "Out of Doze.")), False, False, 0)
        b.pack_start(ui.setting_row("Doze", row), False, False, 0)
        self.body.pack_start(c, False, False, 0)

        c, b = ui.card("Port forwarding", "Phone → PC: the app can reach a server running on this PC as "
                                          "localhost:PORT (great for local APIs, Metro, Vite). PC → phone: the "
                                          "other way round.")
        row = Gtk.Box(spacing=8)
        self.port = ui.spin(8080, 1024, 65535, 1)
        row.pack_start(self.port, False, False, 0)
        row.pack_start(ui.button("Phone → PC", lambda: self.forward("reverse")), False, False, 0)
        row.pack_start(ui.button("PC → phone", lambda: self.forward("forward")), False, False, 0)
        row.pack_start(ui.button("Remove all", self.unforward), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.fw_l = ui.label("", "dim", "small", wrap=True)
        b.pack_start(self.fw_l, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        self.body.pack_start(ui.hbox(ui.button("Put everything back", self.reset_all,
                                               tip="Overlays off, animations normal, light/dark and text size "
                                                   "back, real screen size, demo mode off, real battery")),
                             False, False, 0)

    @property
    def serial(self):
        return self.bar.serial

    def refresh(self):
        self.bar.refresh()

    # ------------------------------------------------------------ reading the phone
    def read_state(self):
        if not self.serial:
            return
        s = self.serial

        def work():
            st = {"taps": devkit.setting(s, "system", "show_touches") == "1",
                  "pointer": devkit.setting(s, "system", "pointer_location") == "1",
                  "bounds": adb.prop(s, "debug.layout") == "true",
                  "overdraw": adb.prop(s, "debug.hwui.overdraw") == "show",
                  "bars": adb.prop(s, "debug.hwui.profile") == "visual_bars",
                  "awake": (devkit.setting(s, "global", "stay_on_while_plugged_in") or "0") != "0",
                  "anim": devkit.setting(s, "global", "animator_duration_scale") or "1",
                  "dark": "yes" in adb.sh(s, "cmd", "uimode", "night")[1],
                  "font": float(devkit.setting(s, "system", "font_scale") or 1.0),
                  "demo": devkit.setting(s, "global", "sysui_demo_allowed") == "1"}
            out = adb.sh(s, "wm", "size")[1]
            ov = re.search(r"Override size: (\d+x\d+)", out)
            st["size"] = ov.group(1) if ov else ""
            out = adb.sh(s, "wm", "density")[1]
            phys = re.search(r"Physical density: (\d+)", out)
            ovd = re.search(r"Override density: (\d+)", out)
            st["phys"] = int(phys.group(1)) if phys else 0
            st["density"] = int(ovd.group(1)) if ovd else st["phys"]
            st["fw"] = su.run(["adb", "-s", s, "reverse", "--list"], timeout=6)[1].strip()
            return st

        def done(st):
            if isinstance(st, Exception):
                return
            self._loading = True
            try:
                for k in ("taps", "pointer", "bounds", "overdraw", "bars", "awake", "dark", "demo"):
                    self.w[k].set_active(st[k])
                a = st["anim"].rstrip("0").rstrip(".") if "." in st["anim"] else st["anim"]
                self.w["anim"].set_active_id(a if a in dict(ANIMS) else "1")
                self.w["font"].set_value(st["font"])
                self.w["size"].set_active_id(st["size"] if st["size"] in dict(SIZES) else "")
                if st["phys"]:
                    self.w["density"].set_range(int(st["phys"] * 0.6), int(st["phys"] * 1.4))
                    self.w["density"].set_value(st["density"])
                self.dens_row.set_sensitive(bool(st["phys"]))
                self.fw_l.set_text("Phone → PC now: " + st["fw"].replace("\n", "; ") if st["fw"] else "")
            finally:
                self._loading = False
        su.background(work, done)

    # ------------------------------------------------------------ changing things
    def _sh(self, args, msg, after=None):
        if not self.bar.need():
            return
        s = self.serial

        def work():
            r = adb.sh(s, *args, timeout=15) if isinstance(args[0], str) else [adb.sh(s, *a, timeout=15) for a in args][-1]
            if after:
                after(s)
            return r
        su.background(work, lambda r: self.status(msg if isinstance(r, tuple) and r[0] == 0 else
                                                  f"Didn't work: {(r[2] or r[1]).strip()[:140] if isinstance(r, tuple) else r}"))

    def flip(self, key, v):
        if self._loading or not self.serial:
            return
        on = "1" if v else "0"
        if key == "taps":
            self._sh(["settings", "put", "system", "show_touches", on], "Taps " + ("shown." if v else "hidden."))
        elif key == "pointer":
            self._sh(["settings", "put", "system", "pointer_location", on], "Pointer location " + ("on." if v else "off."))
        elif key in ("bounds", "overdraw", "bars"):
            prop, val = {"bounds": ("debug.layout", "true"), "overdraw": ("debug.hwui.overdraw", "show"),
                         "bars": ("debug.hwui.profile", "visual_bars")}[key]
            self._sh(["setprop", prop, val if v else "false"], "Done. Apps already open update right away.",
                     after=devkit.poke_props)
        elif key == "awake":
            self._sh(["settings", "put", "global", "stay_on_while_plugged_in", "7" if v else "0"],
                     "Stays awake while charging." if v else "Sleeps normally again.")
        elif key == "anim":
            self._sh([["settings", "put", "global", k, v] for k in ANIM_KEYS], f"Animations set to {dict(ANIMS)[v]}.")
        elif key == "dark":
            self._sh(["cmd", "uimode", "night", "yes" if v else "no"], "Dark mode " + ("on." if v else "off."))
        elif key == "font":
            self._sh(["settings", "put", "system", "font_scale", str(v)], f"Text size {v:.2f}×.")
        elif key == "size":
            self._sh(["wm", "size", v or "reset"], "Screen size " + (f"pretending {v}." if v else "back to normal."))
        elif key == "density":
            self._sh(["wm", "density", str(v)], f"Display size {v} dpi.")
        elif key == "demo":
            s = self.serial
            su.background(lambda: devkit.demo_mode(s, v),
                          lambda r: self.status("Clean status bar on." if v else "Status bar back to normal."))

    def fake_battery(self):
        lvl = int(self.batt.get_value())
        self._sh([["dumpsys", "battery", "unplug"], ["dumpsys", "battery", "set", "level", str(lvl)]],
                 f"Phone now thinks it's at {lvl}% and unplugged. Press 'Real battery again' when done.")

    def forward(self, how):
        if not self.bar.need():
            return
        port = int(self.port.get_value())
        s = self.serial
        su.background(lambda: su.run(["adb", "-s", s, how, f"tcp:{port}", f"tcp:{port}"], timeout=8),
                      lambda r: (self.status((f"Your app can now reach this PC's port {port} as localhost:{port}."
                                              if how == "reverse" else
                                              f"localhost:{port} on this PC now reaches the phone's port {port}.")
                                             if isinstance(r, tuple) and r[0] == 0 else "Didn't work."),
                                 self.read_state()))

    def unforward(self):
        if not self.bar.need():
            return
        s = self.serial
        su.background(lambda: (su.run(["adb", "-s", s, "reverse", "--remove-all"], timeout=6),
                               su.run(["adb", "-s", s, "forward", "--remove-all"], timeout=6)),
                      lambda r: (self.status("Port forwarding removed."), self.read_state()))

    def reset_all(self):
        if not self.bar.need():
            return
        s = self.serial

        def work():
            for ns, k, v in (("system", "show_touches", "0"), ("system", "pointer_location", "0"),
                             ("global", "stay_on_while_plugged_in", "0"), ("system", "font_scale", "1.0")):
                adb.sh(s, "settings", "put", ns, k, v)
            for k in ANIM_KEYS:
                adb.sh(s, "settings", "put", "global", k, "1")
            for prop in ("debug.layout", "debug.hwui.overdraw", "debug.hwui.profile"):
                adb.sh(s, "setprop", prop, "false")
            devkit.poke_props(s)
            adb.sh(s, "wm", "size", "reset")
            adb.sh(s, "wm", "density", "reset")
            adb.sh(s, "dumpsys", "battery", "reset")
            adb.sh(s, "dumpsys", "deviceidle", "unforce")
            devkit.demo_mode(s, False)
            return True
        su.background(work, lambda r: (self.status("Everything's back to normal (dark mode left as it was)."),
                                       self.read_state()))

    # ------------------------------------------------------------ screen capture
    def screenshot(self):
        if not self.bar.need():
            return
        os.makedirs(SHOTS, exist_ok=True)
        path = os.path.join(SHOTS, time.strftime("Screenshot_%Y-%m-%d_%H-%M-%S.png"))
        s = self.serial

        def work():
            with open(path, "wb") as f:
                p = subprocess.run(["adb", "-s", s, "exec-out", "screencap", "-p"], stdout=f,
                                   stderr=subprocess.PIPE, timeout=20)
            return p.returncode == 0 and os.path.getsize(path) > 1000
        su.background(work, lambda ok: self.status(f"Saved {os.path.basename(path)}" if ok is True else
                                                   "Screenshot failed (is the screen on?)"))

    def record(self):
        if self.rec:
            su.run(["adb", "-s", self.rec, "shell", "pkill", "-INT", "screenrecord"], timeout=5)
            return
        if not self.bar.need():
            return
        os.makedirs(SHOTS, exist_ok=True)
        path = os.path.join(SHOTS, time.strftime("Recording_%Y-%m-%d_%H-%M-%S.mp4"))
        self.rec_btn.set_label("■ Stop recording")
        self.status("Recording the screen… press Stop when you're done.")
        serial = self.rec = self.serial

        def work():
            su.run(["adb", "-s", serial, "shell", "screenrecord", "--time-limit", "180",
                    "/sdcard/techstation_rec.mp4"], timeout=200)
            time.sleep(1)
            rc, _o, _e = su.run(["adb", "-s", serial, "pull", "/sdcard/techstation_rec.mp4", path], timeout=120)
            su.run(["adb", "-s", serial, "shell", "rm", "-f", "/sdcard/techstation_rec.mp4"], timeout=10)
            return rc == 0

        def done(ok):
            self.rec = None
            self.rec_btn.set_label("● Record (up to 3 min)")
            self.status(f"Saved {os.path.basename(path)}" if ok is True else "Recording failed.")
        su.background(work, done)
