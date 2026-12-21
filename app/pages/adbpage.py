"""Shared bits for the Quest and Phone pages: connection status, info tiles, common actions."""
import os

from gi.repository import Gtk

import adb
import sysutil as su
import ui


class AdbPage(ui.Page):
    kind = "phone"
    poll_ms = 4000
    nice = "device"
    how_to = ""

    def __init__(self, app):
        super().__init__(app)
        self.dev = None
        self._last = None
        self.state = ui.label("", "note", wrap=True)
        self.tiles = Gtk.Grid(column_spacing=14, row_spacing=14, column_homogeneous=True)
        self.tile = {}

    def build_top(self, title, subtitle):
        self.header(title, subtitle)
        self.body.pack_start(self.state, False, False, 0)
        for i, (k, n) in enumerate((("battery", "Battery"), ("storage", "Storage"), ("os", "System"), ("link", "Connected"))):
            box, _ = ui.card()
            v = ui.label("–", "big")
            s = ui.label("", "dim", "small", wrap=True)
            box.pack_start(ui.label(n, "dim", "small"), False, False, 0)
            box.pack_start(v, False, False, 0)
            box.pack_start(s, False, False, 0)
            self.tile[k] = (v, s)
            self.tiles.attach(box, i, 0, 1, 1)
        self.body.pack_start(self.tiles, False, False, 0)
        self.controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.body.pack_start(self.controls, False, False, 0)

    def refresh(self):
        su.background(lambda: (adb.find(self.kind), adb.pending()), self._got)

    def _got(self, res):
        if isinstance(res, Exception):
            return
        d, pend = res
        self.dev = d
        self.controls.set_sensitive(bool(d))
        if not d:
            msg = f"No {self.nice} connected. {self.how_to}"
            if pend:
                msg = (f"Something's plugged in but waiting: put on / unlock the {self.nice} and tap "
                       "'Allow USB debugging' (tick 'Always allow').")
            self.state.set_text(msg)
            self.state.show()
            for v, s in self.tile.values():
                v.set_text("–")
                s.set_text("")
            return
        self.state.hide()
        su.background(lambda: self.read_info(d), self._show_info)

    def read_info(self, d):
        s = d["serial"]
        return {"bat": adb.battery(s), "sto": adb.storage(s),
                "ver": adb.prop(s, "ro.build.version.release"), "ip": adb.ip(s)}

    def _show_info(self, info):
        if isinstance(info, Exception) or not self.dev:
            return
        b = info["bat"]
        v, s = self.tile["battery"]
        v.set_text(f"{b['level']}%" if b.get("level") else "–")
        s.set_text(("charging" if b["charging"] else "on battery") + (f" · {b['temp']:.0f}°C" if b.get("temp") else ""))
        v, s = self.tile["storage"]
        if info["sto"]:
            total, used, free = info["sto"]
            v.set_text(f"{su.human(free)} free")
            s.set_text(f"of {su.human(total)}")
        v, s = self.tile["os"]
        v.set_text(self.dev["model"] or "?")
        s.set_text(self.os_text(info))
        v, s = self.tile["link"]
        v.set_text("Wi-Fi" if self.dev["wifi"] else "USB")
        s.set_text(info["ip"] or "not on Wi-Fi")
        self.extra_info(info)

    def os_text(self, info):
        return f"Android {info['ver']}"

    def extra_info(self, info):
        pass

    # ------------------------------------------------------------ common actions
    def act(self, work, done_text=None):
        if not self.dev:
            return
        serial = self.dev["serial"]

        def done(res):
            if isinstance(res, Exception):
                self.status(f"Didn't work: {res}")
            elif isinstance(res, tuple) and len(res) == 2 and isinstance(res[0], bool):
                self.status(res[1])
            elif done_text:
                self.status(done_text(res) if callable(done_text) else done_text)
        su.background(lambda: work(serial), done)

    def pick_files(self, title, patterns=None, multiple=True):
        fc = Gtk.FileChooserDialog(title=title, transient_for=self.app.win, action=Gtk.FileChooserAction.OPEN)
        fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Send", Gtk.ResponseType.OK)
        fc.set_select_multiple(multiple)
        if patterns:
            f = Gtk.FileFilter()
            f.set_name(", ".join(patterns))
            for p in patterns:
                f.add_pattern(p)
            fc.add_filter(f)
        r = fc.run()
        files = fc.get_filenames()
        fc.destroy()
        return files if r == Gtk.ResponseType.OK else []

    def install_apk(self):
        files = self.pick_files("Install APK", ["*.apk"])
        if not files:
            return
        self.status(f"Installing {len(files)} app(s)…")

        def work(serial):
            res = []
            for f in files:
                rc, out, err = adb.install_apk(serial, f)
                res.append(f"{os.path.basename(f)}: " + ("installed" if "Success" in out
                                                         else (err or out).strip().splitlines()[-1]))
            return "; ".join(res)
        self.act(work, lambda r: r)

    def send_files(self):
        files = self.pick_files(f"Send files to the {self.nice}")
        if files:
            self.status(f"Sending {len(files)} file(s)…")
            self.act(lambda s: adb.push(s, files), lambda n: f"Sent {n} file(s) to the Download folder.")

    def wireless(self):
        self.status("Switching to Wi-Fi ADB…")
        self.act(adb.wireless)

    def common_row(self):
        row = Gtk.Box(spacing=8)
        for text, fn in (("Install APK…", self.install_apk), ("Send files…", self.send_files),
                         ("ADB over Wi-Fi", self.wireless)):
            row.pack_start(ui.button(text, fn), False, False, 0)
        return row
