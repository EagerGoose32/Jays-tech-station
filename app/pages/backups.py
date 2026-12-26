"""Backups: Timeshift for the system itself, plus versioned rsync backups of your own files
that run on their own when the backup drive is plugged in."""
import os
import time

from gi.repository import GLib, Gtk

import backup as bk
import sysutil as su
import ui


class BackupsPage(ui.Page):
    id = "backups"
    title = "Backups"
    icon = "drive-harddisk"
    poll_ms = 5000

    def __init__(self, app):
        super().__init__(app)
        self.job = None
        self.dests = []
        self.sizes = {}
        self.header("Backups", "Two kinds. Timeshift keeps the system itself fixable after a bad update; file backups keep "
                               "your own stuff (projects, photos, settings, mail) safe if a drive dies.")
        self.warn = ui.label("", "warn", wrap=True)
        self.warn.set_no_show_all(True)
        self.body.pack_start(self.warn, False, False, 0)

        # ---- your files
        box, b = ui.card("Your files")
        self.last_l = ui.label("", "big")
        self.last_s = ui.label("", "dim", wrap=True)
        b.pack_start(self.last_l, False, False, 0)
        b.pack_start(self.last_s, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.dest_combo = Gtk.ComboBoxText()
        ui.no_wheel(self.dest_combo)
        self.dest_combo.connect("changed", lambda *_: self._dest_changed())
        row.pack_start(self.dest_combo, True, True, 0)
        row.pack_start(ui.button("Refresh", self._load_dests), False, False, 0)
        b.pack_start(ui.setting_row("Back up to", row), False, False, 0)
        self.dest_hint = ui.label("", "dim", "small", wrap=True)
        b.pack_start(self.dest_hint, False, False, 0)

        c = bk.conf()
        self.keep = ui.spin(c["keep"], 1, 60, 1, lambda v: self._set("keep", int(v)))
        b.pack_start(ui.setting_row("Versions to keep", self.keep, "Each version looks like a full copy, but only "
                                    "files that changed take new space."), False, False, 0)
        self.auto = ui.switch(c["auto"], lambda v: self._set("auto", v))
        b.pack_start(ui.setting_row("Back up by itself", self.auto, "When that drive is plugged in and the last "
                                    "backup is over a day old, Tech Station (in the tray) starts one and tells you when "
                                    "it's done."), False, False, 0)
        row = Gtk.Box(spacing=8)
        self.go = ui.button("Back up now", self.start, "go")
        self.go.set_size_request(150, 38)
        row.pack_start(self.go, False, False, 0)
        self.stop_btn = ui.button("Stop", self.stop)
        self.stop_btn.set_sensitive(False)
        row.pack_start(self.stop_btn, False, False, 0)
        row.pack_start(ui.button("Open backups", self.open_backups), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.bar = Gtk.ProgressBar(show_text=True)
        self.bar.set_no_show_all(True)
        b.pack_start(self.bar, False, False, 0)
        self.vers_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b.pack_start(self.vers_box, False, False, 0)
        self.body.pack_start(box, False, False, 0)

        # ---- what's in it
        box, b = ui.card("What gets backed up", "Your home folders that matter. ISOs, caches, Steam and the trash "
                                                "are skipped (they're big and easy to get back).")
        self.src_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b.pack_start(self.src_box, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Add a folder…", self.add_folder), False, False, 0)
        self.total_l = ui.label("", "dim")
        row.pack_end(self.total_l, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.body.pack_start(box, False, False, 0)

        # ---- timeshift
        box, b = ui.card("System snapshots (Timeshift)", "Saves the system's own files (not your home folder) so a bad "
                                                         "update or driver can be rolled back, even from the boot menu.")
        self.ts_l = ui.label("", wrap=True)
        b.pack_start(self.ts_l, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Take a snapshot now", self.ts_create, "go"), False, False, 0)
        row.pack_start(ui.button("Show snapshots", self.ts_list), False, False, 0)
        row.pack_start(ui.button("Open Timeshift", lambda: su.run(["timeshift-launcher"], timeout=3)), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.ts_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b.pack_start(self.ts_box, False, False, 0)
        self.body.pack_start(box, False, False, 0)

        self._load_dests()
        self._fill_sources()
        self._timeshift_info()

    # ------------------------------------------------------------ settings
    def _set(self, k, v):
        c = bk.conf()
        c[k] = v
        bk.save_conf(c)

    def _load_dests(self):
        self.dests = bk.destinations()
        want = bk.conf().get("dest_uuid")
        self.dest_combo.remove_all()
        for d in self.dests:
            self.dest_combo.append(d["uuid"], bk.dest_title(d) + ("  (same drive as your system)" if d["same_disk"] else ""))
        if want and not any(d["uuid"] == want for d in self.dests):
            label = bk.conf().get("dest_label") or "your backup drive"
            self.dest_combo.append(want, f"{label} (not plugged in)")
        if want:
            self.dest_combo.set_active_id(want)
        elif self.dests:
            self.dest_combo.set_active(0)
        self._summary()

    def _dest(self):
        uid = self.dest_combo.get_active_id()
        return next((d for d in self.dests if d["uuid"] == uid), None)

    def _dest_changed(self):
        d = self._dest()
        if d:
            c = bk.conf()
            c["dest_uuid"], c["dest_label"] = d["uuid"], d["label"] or d["model"] or "backup drive"
            bk.save_conf(c)
        self._summary()

    def _summary(self):
        c = bk.conf()
        d = self._dest()
        last = c.get("last_ok")
        self.last_l.set_text("Last backup: " + bk.ago(last))
        tail = c.get("last_msg", "")
        self.last_s.set_text((f"To {c.get('dest_label', '?')}. " if last else "") + tail)
        hint = ""
        if not self.dests:
            hint = "Plug in a USB drive (the bigger the better) to back up to."
        elif d is None:
            hint = "Your backup drive isn't plugged in."
        else:
            if d["same_disk"]:
                hint = "⚠ This is on the same drive as your system, so it won't help if that drive dies. A USB drive is " \
                       "much better. "
            if d["fstype"] not in bk.LINKS_OK:
                hint += (f"{d['fstype'].upper()} can't keep space-saving versions, so it keeps one up-to-date copy "
                         "plus a 'changed' folder with every file that got replaced or deleted. exFAT also can't "
                         "store file names with : ? * \" < > | in them.")
            elif d["fstype"] == "ntfs":
                hint += "NTFS works, but Linux file permissions aren't kept (your files are fine)."
        self.dest_hint.set_text(hint)
        self.go.set_sensitive(d is not None and self.job is None)
        self._fill_versions()
        self.warn.hide()
        if last and time.time() - last > 14 * 86400:
            self.warn.set_text(f"Your files haven't been backed up in {bk.ago(last).replace(' ago', '')}.")
            self.warn.show()

    def _fill_versions(self):
        for c in self.vers_box.get_children():
            self.vers_box.remove(c)
        d = self._dest()
        if not d:
            return
        vs = bk.versions(d)
        if vs:
            self.vers_box.pack_start(ui.label(f"{len(vs)} version(s) on this drive:", "dim", "small"), False, False, 4)
        for stamp, path in vs[:8]:
            r = Gtk.Box(spacing=8)
            try:
                when = time.strftime("%a %b %d %Y, %H:%M", time.strptime(stamp[:15], "%Y-%m-%d_%H%M")) + stamp[15:]
            except ValueError:
                when = stamp
            r.pack_start(ui.label("🗂  " + when), True, True, 0)
            r.pack_end(ui.button("Open", lambda p=path: su.run(["xdg-open", p], timeout=3)), False, False, 0)
            self.vers_box.pack_start(r, False, False, 0)
        self.vers_box.show_all()

    def _fill_sources(self):
        for c in self.src_box.get_children():
            self.src_box.remove(c)
        c = bk.conf()
        chosen = set(c["sources"])
        allsrc = list(dict.fromkeys(c["sources"] + [s for s in bk.DEFAULT_SOURCES
                                                    if os.path.exists(os.path.join(su.HOME, s))]))
        for s in allsrc:
            r = Gtk.Box(spacing=8)
            cb = Gtk.CheckButton(label="~/" + s, active=s in chosen)
            cb.connect("toggled", lambda w, s=s: self._toggle_src(s, w.get_active()))
            r.pack_start(cb, True, True, 0)
            size = self.sizes.get(s)
            r.pack_end(ui.label(su.human(size) if size is not None else "…", "dim"), False, False, 0)
            if not os.path.exists(os.path.join(su.HOME, s)):
                r.pack_end(ui.label("missing", "warnc", "small"), False, False, 0)
            self.src_box.pack_start(r, False, False, 0)
        self.src_box.show_all()
        if self.sizes:
            tot = sum(v for k, v in self.sizes.items() if k in chosen)
            self.total_l.set_text(f"About {su.human(tot)} to copy the first time")
        else:
            self.total_l.set_text("Measuring…")
            su.background(lambda: bk.sizes(allsrc), self._got_sizes)

    def _got_sizes(self, res):
        if isinstance(res, dict):
            self.sizes = res
            self._fill_sources()

    def _toggle_src(self, s, on):
        c = bk.conf()
        src = [x for x in c["sources"] if x != s] + ([s] if on else [])
        c["sources"] = src
        bk.save_conf(c)
        if self.sizes:
            tot = sum(v for k, v in self.sizes.items() if k in src)
            self.total_l.set_text(f"About {su.human(tot)} to copy the first time")

    def add_folder(self):
        d = Gtk.FileChooserDialog(title="Add a folder to the backup", transient_for=self.app.win,
                                  action=Gtk.FileChooserAction.SELECT_FOLDER)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Add", Gtk.ResponseType.OK)
        d.set_current_folder(su.HOME)
        path = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
        d.destroy()
        if not path:
            return
        rel = os.path.relpath(path, su.HOME)
        if rel.startswith("..") or rel == ".":
            return self.status("Pick a folder inside your home folder.")
        c = bk.conf()
        if rel not in c["sources"]:
            c["sources"].append(rel)
            bk.save_conf(c)
        self.sizes = {}
        self._fill_sources()

    # ------------------------------------------------------------ running
    def start(self, auto=False):
        if self.job:
            return
        d = self._dest() if not auto else bk.find_dest(bk.conf().get("dest_uuid"))
        if not d:
            return self.status("Plug in your backup drive first.")
        srcs = bk.conf()["sources"]
        if not srcs:
            return self.status("Tick at least one folder to back up.")
        self.bar.show()
        self.bar.set_fraction(0)
        self.bar.set_text("Starting…")
        self.go.set_sensitive(False)
        self.stop_btn.set_sensitive(True)
        self.auto_run = auto
        self.job = bk.Job(d, srcs, int(self.keep.get_value()), self._progress, self._done)
        self.status(f"Backing up to {d['label'] or d['mount']}…")
        if auto:
            self._notify("Backing up your files", f"To {d['label'] or d['mount']}. Leave the drive plugged in.")
        self.job.start()

    def _progress(self, done, pct, speed, eta):
        self.bar.set_fraction(pct / 100)
        self.bar.set_text(f"{pct}% · {su.human(done)} · {speed} · {eta} left")

    def _done(self, ok, msg):
        self.job = None
        self.stop_btn.set_sensitive(False)
        self.bar.set_fraction(1 if ok else self.bar.get_fraction())
        self.bar.set_text("Backed up" if ok else "Didn't finish")  # the whole story is under "Last backup", where it can wrap
        c = bk.conf()
        if ok:
            c["last_ok"] = time.time()
        c["last_msg"] = msg
        bk.save_conf(c)
        self.status(msg.split(". ")[0].rstrip(".") + ".")  # one line, or the bar at the bottom makes the window wider
        if getattr(self, "auto_run", False):
            self._notify("Backup done" if ok else "Backup didn't finish", msg)
        self._summary()

    def stop(self):
        if self.job:
            self.job.stop()

    def doing(self):
        if not self.job:
            return None
        return (f"Backup, {self.bar.get_fraction() * 100:.0f}% done",
                "This stops before it's finished. Your earlier backups are still there.")

    def shutdown(self):
        self.stop()

    def open_backups(self):
        d = self._dest()
        if not d:
            return self.status("Your backup drive isn't plugged in.")
        p = bk.base_dir(d)
        os.makedirs(p, exist_ok=True)
        su.run(["xdg-open", p], timeout=3)

    def refresh(self):
        if self.job:
            return
        uuids = [d["uuid"] for d in bk.destinations()]
        if uuids != [d["uuid"] for d in self.dests]:
            self._load_dests()

    def auto_tick(self):
        """Called every minute by the app (tray too): back up if the drive is in and it's due."""
        c = bk.conf()
        if self.job or not c.get("auto") or not c.get("dest_uuid"):
            return True
        if time.time() - (c.get("last_ok") or 0) < c.get("every_h", 24) * 3600:
            return True
        if time.time() - (c.get("last_try") or 0) < 3600:
            return True  # don't retry a failing drive every minute
        if bk.find_dest(c["dest_uuid"]):
            c["last_try"] = time.time()
            bk.save_conf(c)
            self._load_dests()
            self.start(auto=True)
        return True

    def _notify(self, title, body):
        self.app.notify("jays-tech-station-backup", title, body)

    # ------------------------------------------------------------ timeshift
    def _timeshift_info(self):
        cfg = bk.timeshift_config()
        if not su.have("timeshift"):
            self.ts_l.set_text("Timeshift isn't installed (sudo apt install timeshift).")
        elif not cfg:
            self.ts_l.set_text("Timeshift isn't set up yet. Open Timeshift once, pick RSYNC, pick a drive (the system "
                               "drive is fine for this), and turn on daily snapshots.")
        else:
            self.ts_l.set_markup(f"<b>Schedule:</b> {GLib.markup_escape_text(bk.timeshift_schedule(cfg))}")

    def ts_list(self):
        for c in self.ts_box.get_children():
            self.ts_box.remove(c)
        self.ts_box.pack_start(ui.label("Asking Timeshift…", "dim"), False, False, 0)
        self.ts_box.show_all()

        def done(r):
            for c in self.ts_box.get_children():
                self.ts_box.remove(c)
            ok, msg = r if isinstance(r, tuple) else (False, str(r))
            import json
            try:
                data = json.loads(msg) if ok else None
            except ValueError:
                data = None
            if not data:
                self.ts_box.pack_start(ui.label(msg, "warnc", wrap=True), False, False, 0)
            else:
                info, snaps = data.get("info", {}), data.get("snapshots", [])
                if info.get("error"):
                    self.ts_box.pack_start(ui.label(info["error"], "warnc", wrap=True), False, False, 0)
                head = f"{len(snaps)} snapshot(s)" + (f" on {info['device']}" if info.get("device") else "") + \
                       (f" · {info['free']} free" if info.get("free") else "")
                self.ts_box.pack_start(ui.label(head, "dim", "small"), False, False, 2)
                tags = {"O": "on demand", "B": "boot", "H": "hourly", "D": "daily", "W": "weekly", "M": "monthly"}
                for s in reversed(snaps[-10:]):
                    kind = ", ".join(tags.get(t, t) for t in s.get("tags", ""))
                    self.ts_box.pack_start(ui.label(f"📸  {s['name']}  ·  {kind}  {s.get('desc', '')}"), False,
                                           False, 0)
            self.ts_box.show_all()
        su.background(lambda: su.helper("timeshift-list"), done)

    def ts_create(self):
        if not su.have("timeshift"):
            return self.status("Timeshift isn't installed.")
        self.status("Taking a system snapshot (this can take a few minutes the first time)…")
        lines = []

        def done(rc):
            self.status(lines[-1] if lines else ("Snapshot done." if rc == 0 else "Snapshot failed."))
            if rc == 0:
                self.ts_list()
        su.helper_stream(["timeshift-create", "Tech Station"], lambda l: (lines.append(l), self.status(l[:140])), done)
