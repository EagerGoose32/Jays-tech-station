"""Android dev → Logs & crashes: your app's logs live (crashes highlighted, one click to copy the
stack trace), the crashes and freezes the phone remembers even when you weren't watching, and full
bug reports."""
import os
import subprocess
import threading
import time

from gi.repository import Gdk, GLib, Gtk, Pango

import devkit
import sysutil as su
import ui

LEVELS = [("V", "Everything"), ("D", "Debug and up"), ("I", "Info and up"), ("W", "Warnings and errors"),
          ("E", "Errors only")]


def copy(text):
    Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)


class DevLogsPage(ui.Page):
    id = "devlogs"
    title = "Logs & crashes"
    icon = "utilities-terminal"
    poll_ms = 5000

    def __init__(self, app):
        super().__init__(app)
        self.proc = None
        self.pending = []
        self.crash = []
        self.report = None
        self.header("Logs & crashes", "Watch your app's logs live, find crashes that already happened, and save "
                                      "full bug reports.")
        self.bar = devkit.DeviceBar(self, lambda s: self.pkg.fill(s))
        self.body.pack_start(self.bar.widget, False, False, 0)

        box, b = ui.card("Live logs")
        row = Gtk.Box(spacing=8)
        self.pkg = devkit.PackagePicker()
        row.pack_start(ui.label("App"), False, False, 0)
        row.pack_start(self.pkg.combo, False, False, 0)
        self.whole = Gtk.CheckButton(label="Whole phone instead")
        row.pack_start(self.whole, False, False, 0)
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

        box, b = ui.card("Crashes the phone remembers", "Android keeps a record of recent crashes and freezes "
                                                        "(\"isn't responding\"), even when nothing was watching.")
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Look for crashes", lambda: self.history(False), "go"), False, False, 0)
        row.pack_start(ui.button("…from any app", lambda: self.history(True)), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.hist_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.pack_start(self.hist_box, False, False, 0)
        self.body.pack_start(box, False, False, 0)

        box, b = ui.card("Full bug report", "Everything Android knows about its current state, zipped: what Google "
                                            "and app developers ask for. Takes 1–3 minutes.")
        row = Gtk.Box(spacing=8)
        self.rep_btn = ui.button("Save a bug report", self.bugreport)
        row.pack_start(self.rep_btn, False, False, 0)
        row.pack_start(ui.button("Open the folder", lambda: su.run(["xdg-open", devkit.save_dir("Logs")], timeout=3)),
                       False, False, 0)
        self.rep_l = ui.label("", "dim", "small", wrap=True)
        row.pack_start(self.rep_l, True, True, 0)
        b.pack_start(row, False, False, 0)
        self.body.pack_start(box, False, False, 0)

    @property
    def serial(self):
        return self.bar.serial

    def refresh(self):
        self.bar.refresh()
        self.pkg.sync()

    # ------------------------------------------------------------ crash history
    def history(self, any_app):
        if not self.bar.need():
            return
        pkg = None if any_app else self.pkg.get(self)
        if not any_app and not pkg:
            return
        self.status("Reading the phone's crash records…")

        def done(items):
            for ch in self.hist_box.get_children():
                self.hist_box.remove(ch)
            if isinstance(items, Exception):
                items = []
                self.status("Couldn't read the crash records.")
            for when, kind, proc, text in items:
                first = next((ln for ln in text.splitlines() if "Exception" in ln or "Error" in ln
                              or ln.startswith("Subject:")), text.splitlines()[0] if text else "")
                row = ui.hbox(ui.vbox(ui.label(f"{when} · {proc} {kind}", "b"),
                                      ui.label(first.strip()[:160], "dim", "small", wrap=True), gap=0),
                              expand_first=True)
                row.pack_start(ui.button("Copy", lambda t=text: (copy(t), self.status("Copied."))), False, False, 0)
                self.hist_box.pack_start(row, False, False, 0)
            if not items:
                self.hist_box.pack_start(ui.label("No crashes on record. 🎉" if not any_app else
                                                  "No crashes on record from any app.", "dim"), False, False, 0)
            self.hist_box.show_all()
            if items:
                self.status(f"Found {len(items)}.")
        su.background(lambda: devkit.crash_history(self.serial, pkg), done)

    # ------------------------------------------------------------ bug report
    def bugreport(self):
        if self.report or not self.bar.need():
            return
        path = os.path.join(devkit.save_dir("Logs"), f"bugreport_{devkit.stamp()}.zip")
        self.rep_btn.set_sensitive(False)
        self.rep_l.set_text("Collecting… (keep the phone connected)")

        def line(t):
            t = t.strip()
            if t:
                self.rep_l.set_text(t[-110:])

        def done(rc):
            self.report = None
            self.rep_btn.set_sensitive(True)
            ok = rc == 0 and os.path.exists(path)
            self.rep_l.set_text(f"Saved {os.path.basename(path)}." if ok else "The bug report didn't finish.")
            self.status("Bug report saved." if ok else "Bug report failed.")
        self.report = su.stream(["adb", "-s", self.serial, "bugreport", path], line, done) or True

    # ------------------------------------------------------------ logs
    def toggle_logs(self):
        if self.proc:
            return self.stop_logs()
        if not self.bar.need():
            return
        lvl = self.level.get_active_id() or "D"
        cmd = ["adb", "-s", self.serial, "logcat", "-v", "threadtime"]
        if self.whole.get_active():
            pkg = "the whole phone"
        else:
            pkg = self.pkg.get(self)
            if not pkg:
                return
            rc, out, _ = su.run(["adb", "-s", self.serial, "shell", "pm", "list", "packages", "-U", pkg], timeout=10)
            uid = None
            for line in out.splitlines():
                if line.startswith(f"package:{pkg} ") and "uid:" in line:
                    uid = line.split("uid:")[1].split(",")[0].strip()
            if not uid:
                return self.status(f"{pkg} isn't installed on the phone.")
            cmd.append(f"--uid={uid}")
        cmd.append(f"*:{lvl}")
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                         errors="replace", bufsize=1)
        except OSError as e:
            return self.status(str(e))
        self.log_btn.set_label("■ Stop")
        self.status(f"Watching {pkg}'s logs" + ("." if pkg == "the whole phone" else
                                                " (it keeps following the app across restarts)."))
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
            copy("\n".join(self.crash))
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
        folder = devkit.save_dir("Logs")
        name = "phone" if self.whole.get_active() else (self.pkg.get() or "logcat")
        path = os.path.join(folder, f"{name}_{devkit.stamp()}.txt")
        with open(path, "w") as f:
            f.write(text)
        self.status(f"Saved {path.replace(su.HOME, '~')}")

    def shutdown(self):
        self.stop_logs()
