"""Android dev corner: install the newest APK you built in one click, watch your app's
logs live (crashes highlighted, one click to copy the stack trace), screenshots and screen
recordings, and the usual force-stop / clear-data / uninstall buttons."""
import os
import subprocess
import threading
import time

from gi.repository import Gdk, GLib, Gtk, Pango

import adb
import apkinfo
import sysutil as su
import ui

SHOTS = os.path.join(su.HOME, "Pictures", "Phone", "Screenshots")
SKIP = {".git", ".gradle", "node_modules", "intermediates", ".cache", ".idea", "__pycache__", ".venv", "tmp"}
LEVELS = [("V", "Everything"), ("D", "Debug and up"), ("I", "Info and up"), ("W", "Warnings and errors"),
          ("E", "Errors only")]


def apk_dirs():
    default = [d for d in ("Downloads", "AndroidStudioProjects", "Projects", "Documents", "dev", "code")
               if os.path.isdir(os.path.join(su.HOME, d))]
    return su.conf_get("dev_apk_dirs") or [os.path.join(su.HOME, d) for d in default]


def find_apks(dirs, limit=10):
    found = []
    for top in dirs:
        top_depth = top.rstrip("/").count("/")
        for root, ds, fs in os.walk(top):
            ds[:] = [d for d in ds if d not in SKIP and not d.startswith(".")]
            if root.count("/") - top_depth >= 7:
                ds[:] = []
            for f in fs:
                if f.lower().endswith(".apk"):
                    p = os.path.join(root, f)
                    try:
                        found.append((os.path.getmtime(p), p, os.path.getsize(p)))
                    except OSError:
                        pass
    found.sort(reverse=True)
    return found[:limit]


def ago(t):
    d = time.time() - t
    return "just now" if d < 90 else f"{int(d // 60)} min ago" if d < 3600 else \
        f"{int(d // 3600)} h ago" if d < 86400 else time.strftime("%b %d", time.localtime(t))


class AndroidDevPage(ui.Page):
    id = "androiddev"
    title = "Android dev"
    icon = "applications-development"
    poll_ms = 4000

    def __init__(self, app):
        super().__init__(app)
        self.serial = None
        self.proc = None
        self.pending = []
        self.crash = []
        self.in_crash = False
        self.header("Android dev", "For the Android apps you build: install the newest build, watch its "
                                   "logs live, and grab screenshots or recordings.")
        self.dev_l = ui.label("", "note", wrap=True)
        self.body.pack_start(self.dev_l, False, False, 0)

        # --- newest builds
        box, b = ui.card("Newest APKs", "The latest .apk files in your build folders, newest first.")
        self.apks = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        b.pack_start(self.apks, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Look again", self.fill_apks), False, False, 0)
        row.pack_start(ui.button("Add a build folder…", self.add_dir), False, False, 0)
        self.dirs_l = ui.label("", "dim", "small", wrap=True)
        row.pack_start(self.dirs_l, True, True, 0)
        b.pack_start(row, False, False, 0)
        self.body.pack_start(box, False, False, 0)

        # --- app controls + logs
        box, b = ui.card("Your app")
        row = Gtk.Box(spacing=8)
        self.pkg = Gtk.ComboBoxText.new_with_entry()
        self.pkg.get_child().set_placeholder_text("com.example.app")
        self.pkg.get_child().set_width_chars(34)
        last = su.conf_get("dev_pkg", "")
        if last:
            self.pkg.get_child().set_text(last)
        row.pack_start(ui.label("Package"), False, False, 0)
        row.pack_start(self.pkg, False, False, 0)
        for text, fn in (("Open", self.launch), ("Force stop", self.force_stop), ("Clear data…", self.clear_data),
                         ("Uninstall…", self.uninstall)):
            row.pack_start(ui.button(text, fn), False, False, 0)
        b.pack_start(row, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.log_btn = ui.button("▶ Watch logs", self.toggle_logs, "go")
        row.pack_start(self.log_btn, False, False, 0)
        self.level = ui.combo(LEVELS, su.conf_get("dev_level", "D"), lambda v: su.conf_set("dev_level", v))
        row.pack_start(self.level, False, False, 0)
        self.find = Gtk.SearchEntry(placeholder_text="Only lines containing…")
        row.pack_start(self.find, True, True, 0)
        self.crashes_only = Gtk.CheckButton(label="Crashes only")
        row.pack_start(self.crashes_only, False, False, 0)
        row.pack_start(ui.button("Clear", self.clear_view), False, False, 0)
        row.pack_start(ui.button("Save…", self.save_log), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.crash_bar = Gtk.Box(spacing=8)
        self.crash_l = ui.label("", "bad", wrap=True)
        self.crash_bar.pack_start(self.crash_l, True, True, 0)
        self.crash_bar.pack_end(ui.button("Copy the crash", self.copy_crash, "go"), False, False, 0)
        ui.hideable(self.crash_bar)
        b.pack_start(self.crash_bar, False, False, 0)
        self.view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True, wrap_mode=Gtk.WrapMode.CHAR)
        self.view.set_left_margin(8)
        buf = self.view.get_buffer()
        for tag, fg, extra in (("E", "#ff7b7f", {}), ("W", "#ffcf6e", {}), ("I", "#e9e4ea", {}), ("D", "#a79fab", {}),
                               ("V", "#7d7580", {}), ("fatal", "#ffffff", {"background": "#7a1f24",
                                                                         "weight": Pango.Weight.BOLD})):
            buf.create_tag(tag, foreground=fg, **extra)
        sc = Gtk.ScrolledWindow()
        sc.set_size_request(-1, 380)
        sc.add(self.view)
        self.view_sc = sc
        b.pack_start(sc, False, False, 0)
        self.body.pack_start(box, False, False, 0)

        # --- capture
        box, b = ui.card("Screen", f"Saved to {SHOTS.replace(su.HOME, '~')}.")
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Screenshot", self.screenshot, "go"), False, False, 0)
        self.rec_btn = ui.button("● Record (up to 3 min)", self.record)
        row.pack_start(self.rec_btn, False, False, 0)
        row.pack_start(ui.button("Open folder", lambda: (os.makedirs(SHOTS, exist_ok=True),
                                                         su.run(["xdg-open", SHOTS], timeout=3))), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.body.pack_start(box, False, False, 0)
        self.rec = None
        self.fill_apks()

    # ------------------------------------------------------------ device
    def refresh(self):
        def work():
            devs = [d for d in adb.devices() if d["state"] == "device"]
            return devs
        su.background(work, self._got_devs)

    def _got_devs(self, devs):
        if isinstance(devs, Exception) or not devs:
            self.serial = None
            self.dev_l.set_text("No phone or headset connected over ADB. Plug in with USB debugging on.")
            return
        d = next((x for x in devs if x.get("kind") == "phone"), devs[0])
        if d["serial"] != self.serial:
            self.serial = d["serial"]
            su.background(lambda: adb.packages(self.serial, "-3"), self._got_pkgs)
        self.dev_l.set_text(f"Using {d.get('maker', '')} {d.get('model', '')} ({'Wi-Fi' if d.get('wifi') else 'USB'})."
                            + (f" Also connected: {len(devs) - 1} more." if len(devs) > 1 else ""))

    def _got_pkgs(self, pkgs):
        if isinstance(pkgs, Exception):
            return
        cur = self.pkg.get_child().get_text()
        self.pkg.remove_all()
        for p in sorted(pkgs or []):
            self.pkg.append_text(p)
        self.pkg.get_child().set_text(cur)

    def _need(self):
        if not self.serial:
            self.status("Connect the phone first.")
            return False
        return True

    def _package(self):
        p = self.pkg.get_child().get_text().strip()
        if not p:
            self.status("Type or pick the app's package first.")
        return p

    # ------------------------------------------------------------ APKs
    def fill_apks(self):
        dirs = apk_dirs()
        self.dirs_l.set_text("Looking in: " + ", ".join(d.replace(su.HOME, "~") for d in dirs))

        def done(apks):
            for c in self.apks.get_children():
                self.apks.remove(c)
            if isinstance(apks, Exception) or not apks:
                self.apks.pack_start(ui.label("No APKs found in those folders.", "dim"), False, False, 0)
            for mtime, path, size in apks if isinstance(apks, list) else []:
                info = {}
                try:
                    info = apkinfo.manifest_attrs(path)
                except Exception:  # noqa: BLE001
                    pass
                r = Gtk.Box(spacing=10)
                title = ui.label(os.path.basename(path), "b")
                sub = ui.label(f"{info.get('package', '?')} · v{info.get('versionName', '?')} · {su.human(size)} · "
                               f"{ago(mtime)} · {os.path.dirname(path).replace(su.HOME, '~')}", "dim", "small")
                sub.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
                r.pack_start(ui.vbox(title, sub, gap=1), True, True, 0)
                pkg = info.get("package")
                if pkg:
                    r.pack_end(ui.button("Install & open", lambda p=path, k=pkg: self.install(p, k, True), "go"),
                               False, False, 0)
                r.pack_end(ui.button("Install", lambda p=path, k=pkg: self.install(p, k, False)), False, False, 0)
                self.apks.pack_start(r, False, False, 0)
            self.apks.show_all()
        su.background(lambda: find_apks(dirs), done)

    def add_dir(self):
        d = Gtk.FileChooserDialog(title="Add a build folder", transient_for=self.app.win,
                                  action=Gtk.FileChooserAction.SELECT_FOLDER)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Add", Gtk.ResponseType.OK)
        path = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
        d.destroy()
        if path:
            dirs = apk_dirs()
            if path not in dirs:
                su.conf_set("dev_apk_dirs", dirs + [path])
            self.fill_apks()

    def install(self, path, pkg, open_after):
        if not self._need():
            return
        if pkg:
            self.pkg.get_child().set_text(pkg)
            su.conf_set("dev_pkg", pkg)
        self.status(f"Installing {os.path.basename(path)}…")

        def work():
            rc, out, err = su.run(["adb", "-s", self.serial, "install", "-r", "-d", path], timeout=240)
            txt = (out + err).strip()
            if rc != 0 or "Success" not in txt:
                if "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in txt:
                    return False, ("The installed copy is signed with a different key. Uninstall it first (that "
                                   "wipes its data), then install again.")
                return False, "Install failed: " + (txt.splitlines()[-1] if txt else f"error {rc}")
            if open_after and pkg:
                su.run(["adb", "-s", self.serial, "shell", "monkey", "-p", pkg, "-c",
                        "android.intent.category.LAUNCHER", "1"], timeout=15)
            return True, f"Installed {os.path.basename(path)}" + (" and opened it." if open_after else ".")

        def done(r):
            ok, msg = r if isinstance(r, tuple) else (False, str(r))
            self.status(msg)
            if ok and open_after and not self.proc:
                self.toggle_logs()
        su.background(work, done)

    def _app_cmd(self, args, done_msg, confirm=None):
        if not self._need():
            return
        pkg = self._package()
        if not pkg:
            return
        if confirm and not ui.confirm(self.app.win, confirm[0], confirm[1].format(pkg=pkg), ok=confirm[2], danger=True):
            return
        su.conf_set("dev_pkg", pkg)
        su.background(lambda: su.run(["adb", "-s", self.serial, "shell", *[a.format(pkg=pkg) for a in args]],
                                     timeout=30),
                      lambda r: self.status(done_msg.format(pkg=pkg) if isinstance(r, tuple) and r[0] == 0 else
                                            f"Didn't work: {(r[2] or r[1]).strip()[:140] if isinstance(r, tuple) else r}"))

    def launch(self):
        self._app_cmd(["monkey", "-p", "{pkg}", "-c", "android.intent.category.LAUNCHER", "1"], "Opened {pkg}.")

    def force_stop(self):
        self._app_cmd(["am", "force-stop", "{pkg}"], "Stopped {pkg}.")

    def clear_data(self):
        self._app_cmd(["pm", "clear", "{pkg}"], "Wiped {pkg}'s data (like a fresh install).",
                      ("Clear this app's data?", "Everything {pkg} has saved on the phone is deleted: logins, "
                       "settings, local databases.", "Clear data"))

    def uninstall(self):
        self._app_cmd(["pm", "uninstall", "{pkg}"], "Uninstalled {pkg}.",
                      ("Uninstall this app?", "{pkg} and all its data are removed from the phone.", "Uninstall"))

    # ------------------------------------------------------------ logs
    def toggle_logs(self):
        if self.proc:
            return self.stop_logs()
        if not self._need():
            return
        pkg = self._package()
        if not pkg:
            return
        su.conf_set("dev_pkg", pkg)
        rc, out, _ = su.run(["adb", "-s", self.serial, "shell", "pm", "list", "packages", "-U", pkg], timeout=10)
        uid = None
        for line in out.splitlines():
            if line.startswith(f"package:{pkg} ") and "uid:" in line:
                uid = line.split("uid:")[1].split(",")[0].strip()
        if not uid:
            return self.status(f"{pkg} isn't installed on the phone.")
        lvl = self.level.get_active_id() or "D"
        cmd = ["adb", "-s", self.serial, "logcat", "-v", "threadtime", f"--uid={uid}", f"*:{lvl}"]
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                         errors="replace", bufsize=1)
        except OSError as e:
            return self.status(str(e))
        self.log_btn.set_label("■ Stop")
        self.status(f"Watching {pkg}'s logs (it keeps following the app across restarts).")
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()
        GLib.timeout_add(200, self._flush)

    def _pump(self, proc):
        for line in proc.stdout:
            self.pending.append(line.rstrip("\n"))
        self.pending.append("— logs stopped —")

    def _flush(self):
        if self.pending:
            lines, self.pending = self.pending, []
            buf = self.view.get_buffer()
            want = self.find.get_text().strip().lower()
            for line in lines:
                parts = line.split(None, 6)
                lvl = parts[4] if len(parts) > 5 and len(parts[4]) == 1 else "I"
                fatal = "FATAL EXCEPTION" in line or (lvl == "E" and " AndroidRuntime" in line)
                if fatal:
                    if "FATAL EXCEPTION" in line:
                        self.crash = []
                    self.crash.append(line)
                    self._crashed()
                if self.crashes_only.get_active() and not fatal:
                    continue
                if want and want not in line.lower():
                    continue
                buf.insert_with_tags_by_name(buf.get_end_iter(), line + "\n", "fatal" if fatal else lvl
                                             if lvl in "EWIDV" else "I")
            if buf.get_line_count() > 6000:
                buf.delete(buf.get_start_iter(), buf.get_iter_at_line(buf.get_line_count() - 5000))
            adj = self.view_sc.get_vadjustment()
            if adj.get_value() >= adj.get_upper() - adj.get_page_size() - 60:
                GLib.idle_add(lambda: (adj.set_value(adj.get_upper()), False)[1])
        if self.proc and self.proc.poll() is not None:
            self.proc = None
            self.log_btn.set_label("▶ Watch logs")
            return False
        return self.proc is not None

    def _crashed(self):
        self.crash_l.set_text(f"💥 The app crashed ({time.strftime('%H:%M:%S')}). The stack trace is highlighted.")
        self.crash_bar.set_visible(True)

    def copy_crash(self):
        if self.crash:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text("\n".join(self.crash), -1)
            self.status(f"Copied {len(self.crash)} lines: paste them to Claude or into a bug report.")

    def stop_logs(self):
        if self.proc:
            self.proc.terminate()
            self.proc = None
        self.log_btn.set_label("▶ Watch logs")

    def clear_view(self):
        self.view.get_buffer().set_text("")
        self.crash = []
        self.crash_bar.set_visible(False)

    def save_log(self):
        buf = self.view.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        folder = os.path.join(su.HOME, "Documents", "Logs")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{self._package() or 'logcat'}_{time.strftime('%Y-%m-%d_%H-%M-%S')}.txt")
        with open(path, "w") as f:
            f.write(text)
        self.status(f"Saved {path.replace(su.HOME, '~')}")

    def shutdown(self):
        self.stop_logs()

    # ------------------------------------------------------------ screen
    def screenshot(self):
        if not self._need():
            return
        os.makedirs(SHOTS, exist_ok=True)
        path = os.path.join(SHOTS, time.strftime("Screenshot_%Y-%m-%d_%H-%M-%S.png"))

        def work():
            with open(path, "wb") as f:
                p = subprocess.run(["adb", "-s", self.serial, "exec-out", "screencap", "-p"], stdout=f,
                                   stderr=subprocess.PIPE, timeout=20)
            return p.returncode == 0 and os.path.getsize(path) > 1000
        su.background(work, lambda ok: self.status(f"Saved {os.path.basename(path)}" if ok is True else
                                                   "Screenshot failed (is the screen on?)"))

    def record(self):
        if self.rec:
            su.run(["adb", "-s", self.serial, "shell", "pkill", "-INT", "screenrecord"], timeout=5)
            return
        if not self._need():
            return
        os.makedirs(SHOTS, exist_ok=True)
        path = os.path.join(SHOTS, time.strftime("Recording_%Y-%m-%d_%H-%M-%S.mp4"))
        self.rec_btn.set_label("■ Stop recording")
        self.status("Recording the phone's screen… press Stop when you're done.")
        serial = self.serial

        def work():
            self.rec = True
            su.run(["adb", "-s", serial, "shell", "screenrecord", "--time-limit", "180", "/sdcard/techstation_rec.mp4"],
                   timeout=200)
            time.sleep(1)
            rc, _o, _e = su.run(["adb", "-s", serial, "pull", "/sdcard/techstation_rec.mp4", path], timeout=120)
            su.run(["adb", "-s", serial, "shell", "rm", "-f", "/sdcard/techstation_rec.mp4"], timeout=10)
            return rc == 0

        def done(ok):
            self.rec = None
            self.rec_btn.set_label("● Record (up to 3 min)")
            self.status(f"Saved {os.path.basename(path)}" if ok is True else "Recording failed.")
        su.background(work, done)
