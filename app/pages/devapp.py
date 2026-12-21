"""Android dev → App inspector: everything about one app on the phone (version, SDKs, install dates,
RAM), its permissions with on/off switches, deep links and broadcasts to poke it with, pulling its
private files (debug builds), and the usual open / stop / clear / uninstall."""
import os
import re
import shlex
import subprocess

from gi.repository import Gtk

import adb
import devkit
import sysutil as su
import ui


class DevAppPage(ui.Page):
    id = "devapp"
    title = "App inspector"
    icon = "system-search"

    def __init__(self, app):
        super().__init__(app)
        self.info = None
        self.header("App inspector", "Everything about one of your apps on the phone, and ways to poke it.")
        self.bar = devkit.DeviceBar(self, self._device_changed)
        self.body.pack_start(self.bar.widget, False, False, 0)

        box, b = ui.card("App")
        row = Gtk.Box(spacing=8)
        self.pkg = devkit.PackagePicker(lambda p: self.inspect())
        row.pack_start(self.pkg.combo, False, False, 0)
        row.pack_start(ui.button("Look", self.inspect, "go"), False, False, 0)
        b.pack_start(row, False, False, 0)
        row = Gtk.Box(spacing=8)
        for text, fn in (("Open", self.launch), ("Force stop", self.force_stop), ("App info on phone", self.info_on_phone),
                         ("Clear data…", self.clear_data), ("Uninstall…", self.uninstall)):
            row.pack_start(ui.button(text, fn), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.grid = Gtk.Grid(column_spacing=18, row_spacing=4)
        b.pack_start(self.grid, False, False, 0)
        self.body.pack_start(box, False, False, 0)

        box, b = ui.card("Permissions", "Switch the ones Android asks about (runtime permissions) on or off to test "
                                        "how your app copes. The rest are granted at install and can't be changed.")
        self.perm_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        b.pack_start(self.perm_box, False, False, 0)
        b.pack_start(ui.hbox(ui.button("Turn all off (first-run test)", self.revoke_all)), False, False, 0)
        self.body.pack_start(box, False, False, 0)

        box, b = ui.card("Poke it", "Open a deep link like myapp://settings or https://example.com/item/42, or send a "
                                    "broadcast your app listens for.")
        self.link = Gtk.Entry(placeholder_text="myapp://path  or  https://…", text=su.conf_get("dev_link", ""))
        self.link.set_width_chars(40)
        b.pack_start(ui.setting_row("Deep link", ui.hbox(self.link, ui.button("Open it", self.deep_link))),
                     False, False, 0)
        self.action = Gtk.Entry(placeholder_text="com.example.ACTION_SOMETHING", text=su.conf_get("dev_action", ""))
        self.action.set_width_chars(40)
        b.pack_start(ui.setting_row("Broadcast", ui.hbox(self.action, ui.button("Send", self.broadcast))),
                     False, False, 0)
        self.body.pack_start(box, False, False, 0)

        box, b = ui.card("App's private files", "Copies its databases, settings (shared_prefs) and files to this PC. "
                                                "Works for debug builds (Android only lets debuggable apps do this).")
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Copy them to this PC", self.pull_data), False, False, 0)
        row.pack_start(ui.button("Open the folder", lambda: su.run(["xdg-open", devkit.save_dir("App data")],
                                                                   timeout=3)), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.body.pack_start(box, False, False, 0)

    @property
    def serial(self):
        return self.bar.serial

    def refresh(self):
        self.bar.refresh()
        before = self.pkg.entry.get_text()
        self.pkg.sync()
        if self.serial and (self.info is None or self.pkg.entry.get_text() != before):
            self.inspect(quiet=True)

    def _device_changed(self, serial):
        self.pkg.fill(serial)
        if serial and self.pkg.entry.get_text().strip():
            self.inspect(quiet=True)

    # ------------------------------------------------------------ inspect
    def inspect(self, quiet=False):
        if not (self.serial if quiet else self.bar.need()):
            return
        pkg = self.pkg.get(None if quiet else self)
        if not pkg:
            return
        su.background(lambda: devkit.app_info(self.serial, pkg), lambda r: self._show(pkg, r))

    def _show(self, pkg, info):
        for ch in self.grid.get_children():
            self.grid.remove(ch)
        for ch in self.perm_box.get_children():
            self.perm_box.remove(ch)
        if isinstance(info, Exception) or not info:
            self.grid.attach(ui.label(f"{pkg} isn't installed on this device." if not isinstance(info, Exception)
                                      else f"Couldn't read it: {info}", "dim"), 0, 0, 2, 1)
            self.grid.show_all()
            self.info = None
            return
        self.info = info
        rows = [("Version", f"{info['versionName'] or '?'} (code {info['versionCode'] or '?'})"),
                ("Android versions", f"works from API {info['minSdk'] or '?'}, built for API {info['targetSdk'] or '?'}"),
                ("Installed", info["firstInstall"] or "?"), ("Updated", info["lastUpdate"] or "?"),
                ("Installed by", {"": "adb / sideloaded", "com.android.vending": "Play Store"}.get(
                    info["installer"], info["installer"]) if info["installer"] != "null" else "adb / sideloaded"),
                ("Debug build", "yes" if info["debuggable"] else "no"),
                ("Running", f"yes (process {info['running']}" + (f", using {su.human(info['ram'])} RAM)"
                                                                 if info.get("ram") else ")") if info["running"]
                 else "no")]
        for i, (k, v) in enumerate(rows):
            self.grid.attach(ui.label(k, "dim"), 0, i, 1, 1)
            self.grid.attach(ui.label(v, sel=True), 1, i, 1, 1)
        self.grid.show_all()
        perms = info["permissions"]
        runtime = sorted(p for p, v in perms.items() if v["runtime"])
        other = sorted(p for p, v in perms.items() if not v["runtime"])
        for p in runtime:
            sw = ui.switch(perms[p]["granted"], lambda v, p=p: self.set_perm(p, v))
            self.perm_box.pack_start(ui.setting_row(devkit.short_perm(p), sw, p), False, False, 0)
        if not runtime:
            self.perm_box.pack_start(ui.label("No permissions to switch.", "dim"), False, False, 0)
        if other:
            exp = Gtk.Expander(label=f"{len(other)} more granted at install")
            exp.add(ui.label("\n".join(devkit.short_perm(p) for p in other), "dim", "small", wrap=True))
            self.perm_box.pack_start(exp, False, False, 0)
        self.perm_box.show_all()

    def set_perm(self, perm, on):
        pkg = self.pkg.get(self)
        if not pkg or not self.bar.need():
            return
        su.background(lambda: adb.sh(self.serial, "pm", "grant" if on else "revoke", pkg, perm),
                      lambda r: self.status((f"Allowed: {devkit.short_perm(perm)}" if on else
                                             f"Taken away: {devkit.short_perm(perm)} (Android may restart the app)")
                                            if isinstance(r, tuple) and r[0] == 0 else
                                            f"Didn't work: {(r[2] or r[1]).strip()[:120] if isinstance(r, tuple) else r}"))

    def revoke_all(self):
        if not self.info:
            return self.status("Press Look first.")
        pkg = self.pkg.get(self)
        perms = [p for p, v in self.info["permissions"].items() if v["runtime"]]

        def work():
            for p in perms:
                adb.sh(self.serial, "pm", "revoke", pkg, p)
            return devkit.app_info(self.serial, pkg)
        su.background(work, lambda r: (self._show(pkg, r), self.status("All switchable permissions are off; the app "
                                                                      "will ask again like it's new.")))

    # ------------------------------------------------------------ app actions
    def _cmd(self, args, msg, confirm=None):
        if not self.bar.need():
            return
        pkg = self.pkg.get(self)
        if not pkg:
            return
        if confirm and not ui.confirm(self.app.win, confirm[0], confirm[1].format(pkg=pkg), ok=confirm[2], danger=True):
            return
        su.background(lambda: adb.sh(self.serial, *[a.format(pkg=pkg) for a in args], timeout=30),
                      lambda r: self.status(msg.format(pkg=pkg) if isinstance(r, tuple) and r[0] == 0 else
                                            f"Didn't work: {(r[2] or r[1]).strip()[:140] if isinstance(r, tuple) else r}"))

    def launch(self):
        self._cmd(["monkey", "-p", "{pkg}", "-c", "android.intent.category.LAUNCHER", "1"], "Opened {pkg}.")

    def force_stop(self):
        self._cmd(["am", "force-stop", "{pkg}"], "Stopped {pkg}.")

    def info_on_phone(self):
        self._cmd(["am", "start", "-a", "android.settings.APPLICATION_DETAILS_SETTINGS", "-d", "package:{pkg}"],
                  "Opened {pkg}'s settings on the phone.")

    def clear_data(self):
        self._cmd(["pm", "clear", "{pkg}"], "Wiped {pkg}'s data (like a fresh install).",
                  ("Clear this app's data?", "Everything {pkg} has saved on the phone is deleted: logins, "
                   "settings, local databases.", "Clear data"))

    def uninstall(self):
        self._cmd(["pm", "uninstall", "{pkg}"], "Uninstalled {pkg}.",
                  ("Uninstall this app?", "{pkg} and all its data are removed from the phone.", "Uninstall"))

    def deep_link(self):
        uri = self.link.get_text().strip()
        if not uri or not re.fullmatch(r"[A-Za-z][\w+.-]*:[^\s]*", uri):
            return self.status("Type a link like myapp://path or https://…")
        su.conf_set("dev_link", uri)
        if not self.bar.need():
            return
        pkg = self.pkg.get()
        args = ["am", "start", "-W", "-a", "android.intent.action.VIEW", "-d", shlex.quote(uri)] + ([pkg] if pkg else [])
        su.background(lambda: adb.sh(self.serial, *args, timeout=20),
                      lambda r: self.status("Opened the link." if isinstance(r, tuple) and r[0] == 0
                                            and "Error" not in r[1] else
                                            "Nothing handled that link: check the intent filter in your manifest."))

    def broadcast(self):
        act = self.action.get_text().strip()
        if not re.fullmatch(r"[\w.]+", act or ""):
            return self.status("Type the broadcast action, like com.example.ACTION_REFRESH.")
        su.conf_set("dev_action", act)
        if not self.bar.need():
            return
        pkg = self.pkg.get()
        args = ["am", "broadcast", "-a", act] + (["-p", pkg] if pkg else [])
        su.background(lambda: adb.sh(self.serial, *args),
                      lambda r: self.status("Sent: " + (r[1].strip().splitlines()[-1] if isinstance(r, tuple) and
                                                        r[1].strip() else act)))

    # ------------------------------------------------------------ private files
    def pull_data(self):
        if not self.bar.need():
            return
        pkg = self.pkg.get(self)
        if not pkg:
            return
        dest = devkit.save_dir("App data", f"{pkg}_{devkit.stamp()}")
        self.status(f"Copying {pkg}'s files…")

        def work():
            if su.FAKE:
                return True, "fake"
            tar = os.path.join(dest, "data.tar")
            with open(tar, "wb") as f:
                p = subprocess.run(["adb", "-s", self.serial, "exec-out", "run-as", pkg, "tar", "cf", "-",
                                    "databases", "shared_prefs", "files", "no_backup"],
                                   stdout=f, stderr=subprocess.PIPE, timeout=300)
            err = p.stderr.decode("utf-8", "replace")
            if os.path.getsize(tar) < 512:
                os.remove(tar)
                os.rmdir(dest)
                if "not debuggable" in err:
                    return False, "Android only allows this for debug builds of your own apps."
                return False, "Couldn't copy them: " + (err.strip().splitlines()[-1] if err.strip() else "no data")
            subprocess.run(["tar", "xf", tar, "-C", dest], capture_output=True)
            os.remove(tar)
            return True, dest
        su.background(work, lambda r: (self.status(f"Copied to {r[1].replace(su.HOME, '~')}." if r[0] else r[1]),
                                       r[0] and not su.FAKE and su.run(["xdg-open", r[1]], timeout=3))
                      if isinstance(r, tuple) else self.status(str(r)))
