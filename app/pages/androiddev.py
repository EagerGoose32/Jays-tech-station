"""Android dev → Build & install: build your Gradle projects with one button (build, install and
open on the phone), the newest APKs you built, and connecting phones over Wi-Fi (wireless debugging)."""
import glob
import os
import shutil
import time

from gi.repository import Gdk, GLib, Gtk, Pango

import adb
import apkinfo
import devkit
import sysutil as su
import ui
import watch

SKIP = {".git", ".gradle", "node_modules", "intermediates", ".cache", ".idea", "__pycache__", ".venv", "tmp"}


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


def find_projects(dirs):
    """Gradle projects (folders with gradlew + settings.gradle) under your folders, newest first."""
    found = {}
    for top in dirs + (su.conf_get("dev_projects") or []):
        top_depth = top.rstrip("/").count("/")
        for root, ds, fs in os.walk(top):
            ds[:] = [d for d in ds if d not in SKIP and not d.startswith(".") and d not in ("build", "app")]
            if root.count("/") - top_depth >= 4:
                ds[:] = []
            if "gradlew" in fs and ("settings.gradle" in fs or "settings.gradle.kts" in fs):
                found[root] = os.path.getmtime(root)
                ds[:] = []
    return [p for p, _t in sorted(found.items(), key=lambda x: -x[1])]


def java_home():
    """Gradle needs Java. Use the system's, else Android Studio's own (jbr)."""
    if shutil.which("java") and not os.environ.get("JAVA_HOME_FORCE"):
        return None
    for c in ("~/android-studio/jbr", "/opt/android-studio/jbr", "/snap/android-studio/current/jbr",
              "/usr/local/android-studio/jbr", "~/.local/share/JetBrains/Toolbox/apps/android-studio/jbr"):
        c = os.path.expanduser(c)
        if os.path.isfile(os.path.join(c, "bin", "java")):
            return c
    return None


def built_apks(project, variant, since):
    pats = [os.path.join(project, "*", "build", "outputs", "apk", "**", "*.apk")]
    apks = [p for pat in pats for p in glob.glob(pat, recursive=True)
            if os.path.getmtime(p) >= since - 2 and f"/{variant}" in p.replace(project, "")]
    return sorted(apks, key=os.path.getmtime, reverse=True)


class AndroidDevPage(ui.Page):
    id = "androiddev"
    title = "Build & install"
    icon = "applications-development"
    poll_ms = 4000

    def __init__(self, app):
        super().__init__(app)
        self.build_proc = None
        self.build_err = []
        self.header("Build & install", "Build your Android Studio projects, install them and open them on the "
                                       "phone in one click, or install any APK you've built.")
        self.bar = devkit.DeviceBar(self)
        self.body.pack_start(self.bar.widget, False, False, 0)

        # --- gradle projects
        box, b = ui.card("Your projects", "Gradle projects found in your folders (the ones with a gradlew).")
        row = Gtk.Box(spacing=8)
        self.proj = ui.combo([], su.conf_get("dev_project"), lambda v: su.conf_set("dev_project", v))
        row.pack_start(self.proj, True, True, 0)
        self.variant = ui.combo([("debug", "Debug"), ("release", "Release")], su.conf_get("dev_variant", "debug"),
                                lambda v: su.conf_set("dev_variant", v))
        row.pack_start(self.variant, False, False, 0)
        row.pack_start(ui.button("Add a project…", self.add_project), False, False, 0)
        b.pack_start(row, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.run_btn = ui.button("▶ Build, install & open", lambda: self.build(run=True), "go")
        row.pack_start(self.run_btn, False, False, 0)
        row.pack_start(ui.button("Build only", lambda: self.build(run=False)), False, False, 0)
        row.pack_start(ui.button("Clean", lambda: self.build(task="clean")), False, False, 0)
        self.stop_btn = ui.button("Stop", self.stop_build)
        self.stop_btn.set_sensitive(False)
        row.pack_start(self.stop_btn, False, False, 0)
        row.pack_start(ui.button("Open folder", lambda: self.proj.get_active_id() and su.run(
            ["xdg-open", self.proj.get_active_id()], timeout=3)), False, False, 0)
        self.err_btn = ui.button("Copy the errors", self.copy_errors)
        self.err_btn.set_sensitive(False)
        row.pack_end(self.err_btn, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.build_l = ui.label("", "dim", "small", wrap=True)
        b.pack_start(self.build_l, False, False, 0)
        self.out = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                                wrap_mode=Gtk.WrapMode.CHAR)
        self.out.set_left_margin(8)
        buf = self.out.get_buffer()
        buf.create_tag("err", foreground="#ff7b7f")
        buf.create_tag("warn", foreground="#ffcf6e")
        buf.create_tag("ok", foreground="#7fe0a0", weight=Pango.Weight.BOLD)
        buf.create_tag("dim", foreground="#8d8590")
        sc = Gtk.ScrolledWindow()
        sc.set_size_request(-1, 220)
        sc.add(self.out)
        self.out_sc = sc
        buf.insert_with_tags_by_name(buf.get_end_iter(), "Gradle's output shows up here.\n", "dim")
        b.pack_start(sc, False, False, 0)
        self.body.pack_start(box, False, False, 0)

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

        # --- wireless debugging
        box, b = ui.card("Wireless debugging", "Work without the cable. Both need to be on the same Wi-Fi (public "
                                               "Wi-Fi often blocks this; your own hotspot works).")
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Switch this phone to Wi-Fi", self.to_wifi,
                                 tip="Plugged in by USB now? This moves it to Wi-Fi; then unplug."), False, False, 0)
        row.pack_start(ui.button("Pair with a code…", self.pair,
                                 tip="Android 11+: Developer options → Wireless debugging → Pair device with "
                                     "pairing code"), False, False, 0)
        row.pack_start(ui.button("Disconnect Wi-Fi devices", lambda: su.background(
            lambda: su.run(["adb", "disconnect"], timeout=8), lambda r: (self.status("Disconnected."),
                                                                         self.bar.refresh()))), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.body.pack_start(box, False, False, 0)
        self.fill_apks()
        self.fill_projects()

    # ------------------------------------------------------------ device
    def refresh(self):
        self.bar.refresh()

    def _need(self):
        return bool(self.bar.need())

    @property
    def serial(self):
        return self.bar.serial

    # ------------------------------------------------------------ gradle
    def fill_projects(self):
        def done(projects):
            if isinstance(projects, Exception):
                projects = []
            cur = self.proj.get_active_id() or su.conf_get("dev_project")
            self.proj.remove_all()
            for p in projects:
                self.proj.append(p, f"{os.path.basename(p)}   ({os.path.dirname(p).replace(su.HOME, '~')})")
            if cur in projects:
                self.proj.set_active_id(cur)
            elif projects:
                self.proj.set_active(0)
            self.build_l.set_text("" if projects else "No Gradle projects found. Press 'Add a project…' and pick "
                                                      "the folder that has gradlew in it.")
        su.background(lambda: find_projects(apk_dirs()), done)

    def add_project(self):
        d = Gtk.FileChooserDialog(title="Pick a project folder (the one with gradlew)", transient_for=self.app.win,
                                  action=Gtk.FileChooserAction.SELECT_FOLDER)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Add", Gtk.ResponseType.OK)
        path = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
        d.destroy()
        if not path:
            return
        if not os.path.isfile(os.path.join(path, "gradlew")):
            return self.status("That folder has no gradlew in it. Pick the project's top folder.")
        projs = su.conf_get("dev_projects") or []
        if path not in projs:
            su.conf_set("dev_projects", projs + [path])
        su.conf_set("dev_project", path)
        self.fill_projects()

    def _say(self, line, tag=None):
        buf = self.out.get_buffer()
        if tag is None:
            low = line.lower()
            tag = "err" if (line.startswith(("e: ", "FAILURE", "* What went wrong")) or "error:" in low
                            or "BUILD FAILED" in line) else \
                "warn" if line.startswith("w: ") or "warning:" in low else \
                "ok" if "BUILD SUCCESSFUL" in line else "dim" if line.startswith(">") else None
        if tag == "err":
            self.build_err.append(line)
            self.err_btn.set_sensitive(True)
        if tag:
            buf.insert_with_tags_by_name(buf.get_end_iter(), line + "\n", tag)
        else:
            buf.insert(buf.get_end_iter(), line + "\n")
        if buf.get_line_count() > 3000:
            buf.delete(buf.get_start_iter(), buf.get_iter_at_line(buf.get_line_count() - 2500))
        adj = self.out_sc.get_vadjustment()
        GLib.idle_add(lambda: (adj.set_value(adj.get_upper()), False)[1])

    def build(self, run=False, task=None):
        proj = self.proj.get_active_id()
        if not proj:
            return self.status("Pick a project first (or add one).")
        if self.build_proc:
            return self.status("A build is already running.")
        if run and not self._need():
            return
        variant = self.variant.get_active_id() or "debug"
        task = task or f"assemble{variant.title()}"
        self.out.get_buffer().set_text("")
        self.build_err = []
        self.err_btn.set_sensitive(False)
        env = dict(os.environ)
        jh = java_home()
        if jh:
            env["JAVA_HOME"] = jh
        started = time.time()
        self.build_l.set_text(f"Running gradlew {task} in {proj.replace(su.HOME, '~')} (the first build can take "
                              "a few minutes while Gradle downloads things)…")
        self._say(f"$ ./gradlew {task}", "dim")

        def done(rc):
            self.build_proc = None
            self.stop_btn.set_sensitive(False)
            took = int(time.time() - started)
            if rc != 0:
                self.build_l.set_text(f"Build failed after {took} s. The red lines say why; 'Copy the errors' "
                                      "grabs them for a bug report or for Claude.")
                return self.status("Build failed.")
            self.build_l.set_text(f"Done in {took} s.")
            if task == "clean":
                return self.status("Cleaned.")
            apks = built_apks(proj, variant, started)
            if not apks:
                return self.status("Built, but I couldn't find the new APK.")
            self.fill_apks()
            if run:
                path = apks[0]
                pkg = None
                try:
                    pkg = apkinfo.package_of(path)
                except Exception:  # noqa: BLE001
                    pass
                self.install(path, pkg, True)
            else:
                self.status(f"Built {os.path.basename(apks[0])}.")
        self.build_proc = su.stream(["sh", os.path.join(proj, "gradlew"), "-p", proj, "--console=plain", task],
                                    self._say, done, env=env)
        self.stop_btn.set_sensitive(self.build_proc is not None)

    def stop_build(self):
        if self.build_proc:
            self.build_proc.terminate()
            self._say("— stopped —", "warn")

    def copy_errors(self):
        if self.build_err:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text("\n".join(self.build_err), -1)
            self.status(f"Copied {len(self.build_err)} error lines.")

    # ------------------------------------------------------------ wireless
    def to_wifi(self):
        if not self._need():
            return
        self.status("Moving it to Wi-Fi…")
        su.background(lambda: adb.wireless(self.serial),
                      lambda r: (self.status(r[1] if isinstance(r, tuple) else str(r)), self.bar.refresh()))

    def pair(self):
        d = Gtk.Dialog(title="Pair with a code", transient_for=self.app.win, modal=True)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Pair", Gtk.ResponseType.OK)
        area = d.get_content_area()
        area.set_border_width(14)
        area.set_spacing(8)
        area.pack_start(ui.label("On the phone: Developer options → Wireless debugging → Pair device with pairing "
                                 "code. Type what it shows:", wrap=True), False, False, 0)
        hp = Gtk.Entry(placeholder_text="IP address & port, e.g. 192.168.1.20:37123")
        code = Gtk.Entry(placeholder_text="6-digit code")
        area.pack_start(hp, False, False, 0)
        area.pack_start(code, False, False, 0)
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK
        hostport, c = hp.get_text().strip(), code.get_text().strip()
        d.destroy()
        if not ok:
            return
        self.status("Pairing…")

        def work():
            good, msg = watch.pair(hostport, c)
            if not good:
                return msg
            ip = hostport.split(":")[0]
            for _name, kind, h in watch.mdns_services():
                if kind == "connect" and h.startswith(ip + ":"):
                    rc, out, _e = su.run(["adb", "connect", h], timeout=12)
                    if "connected to" in out:
                        return f"Paired and connected ({h})."
            return ("Paired. Now connect: on the phone's Wireless debugging screen, note the IP address & port "
                    "at the top and press Pair again with that, or wait a few seconds and press Look again.")
        su.background(work, lambda m: (self.status(str(m)), self.bar.refresh()))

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
            self.status(msg + (" Its logs are on Logs & crashes." if ok and open_after else ""))
        su.background(work, done)
