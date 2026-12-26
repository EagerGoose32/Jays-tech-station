"""Repair kit → Data transfer: copy a customer's files from their old drive to the new one (or a backup
drive), then check every single file against the original. Leaves a list of what was moved, and puts a
'Data moved' section on the job's report."""
import csv
import datetime as dt
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading

from gi.repository import GLib, Gtk

import jobs
import sysutil as su
import ui

PROFILE_DIRS = ["Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "Favorites", "Contacts",
                "Saved Games", "OneDrive"]
SKIP = ["desktop.ini", "Thumbs.db", "$RECYCLE.BIN", "System Volume Information", "~$*", "*.tmp", ".~lock*",
        "AppData", "NTUSER.DAT*", "ntuser.*"]
BROWSERS = [("Chrome", "AppData/Local/Google/Chrome/User Data/Default/Bookmarks"),
            ("Edge", "AppData/Local/Microsoft/Edge/User Data/Default/Bookmarks"),
            ("Brave", "AppData/Local/BraveSoftware/Brave-Browser/User Data/Default/Bookmarks")]


def skipped(name):
    return any(fnmatch.fnmatch(name, p) for p in SKIP)


def walk(top):
    """(relative path, size) for every file we'd copy under top."""
    if os.path.isfile(top):
        yield os.path.basename(top), os.path.getsize(top)
        return
    for root, ds, fs in os.walk(top, onerror=lambda e: None):
        ds[:] = [d for d in ds if not skipped(d)]
        for f in fs:
            if skipped(f):
                continue
            p = os.path.join(root, f)
            try:
                if os.path.islink(p):
                    continue
                yield os.path.relpath(p, top), os.path.getsize(p)
            except OSError:
                continue


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                return h.hexdigest()
            h.update(b)


def mount_of(path):
    """(device, options) of the filesystem holding path."""
    rc, out, _ = su.run(["findmnt", "-n", "-o", "SOURCE,OPTIONS", "--target", path], timeout=5)
    parts = out.split()
    return (parts[0], parts[1]) if len(parts) >= 2 else (None, "")


class TransferPage(ui.Page):
    id = "transfer"
    title = "Data transfer"
    icon = "folder-copy"

    def __init__(self, app):
        super().__init__(app)
        self.running = False
        self.stop_flag = False
        self.sizes = {}
        self.header("Data transfer", "Move a customer's files from their old drive to the new one, and check every "
                                     "file arrived intact. Plug the old drive in by USB.")
        # --- from
        c, b = ui.card("From", "The old drive's folder: a Windows user folder (…/Users/Name) or any folder.")
        row = Gtk.Box(spacing=8)
        self.src = Gtk.FileChooserButton(title="Copy from", action=Gtk.FileChooserAction.SELECT_FOLDER)
        self.src.connect("file-set", lambda *_: self.source_changed())
        row.pack_start(self.src, True, True, 0)
        self.user = ui.combo([], None, lambda v: self.profile_changed())
        ui.hideable(self.user)
        row.pack_start(self.user, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.ro_row = Gtk.Box(spacing=8)
        self.ro_l = ui.label("", "note", wrap=True)
        self.ro_row.pack_start(self.ro_l, True, True, 0)
        self.ro_row.pack_start(ui.button("Make it read-only", self.remount_ro,
                                         tip="Remounts the old drive read-only so nothing on it can change"),
                               False, False, 0)
        ui.hideable(self.ro_row)
        b.pack_start(self.ro_row, False, False, 0)
        self.body.pack_start(c, False, False, 0)
        # --- what
        c, self.what_box = ui.card("What to copy")
        self.checks = {}
        self.body.pack_start(c, False, False, 0)
        # --- to
        c, b = ui.card("To", "The new drive (plugged in, or the new PC's disk mounted here), or a backup drive.")
        row = Gtk.Box(spacing=8)
        self.dst = Gtk.FileChooserButton(title="Copy to", action=Gtk.FileChooserAction.SELECT_FOLDER)
        self.dst.connect("file-set", lambda *_: self.update_space())
        row.pack_start(self.dst, True, True, 0)
        self.space_l = ui.label("", "dim", "small")
        row.pack_start(self.space_l, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.job = ui.combo([], None)
        b.pack_start(ui.setting_row("Part of job", self.job, "The report for that job gets a 'Data moved' section."),
                     False, False, 0)
        self.body.pack_start(c, False, False, 0)
        # --- go
        c, b = ui.card()
        row = Gtk.Box(spacing=8)
        self.go_btn = ui.button("Copy and check every file", self.start, "go")
        row.pack_start(self.go_btn, False, False, 0)
        self.stop_btn = ui.button("Stop", self.stop)
        self.stop_btn.set_sensitive(False)
        row.pack_start(self.stop_btn, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.bar = Gtk.ProgressBar(show_text=True)
        b.pack_start(self.bar, False, False, 0)
        self.result = ui.label("", wrap=True, sel=True)
        b.pack_start(self.result, False, False, 0)
        self.body.pack_start(c, False, False, 0)
        self.fill_what()

    def refresh(self):
        cur = self.job.get_active_id()
        self.job.remove_all()
        self.job.append("", "No job")
        for j in jobs.jobs("open"):
            self.job.append(str(j["id"]), f"{jobs.number(j['id'])} · {j.get('customer') or ''} · {j.get('device') or ''}")
        self.job.set_active_id(cur or "")

    # ------------------------------------------------------------ choosing
    def source_changed(self):
        path = self.src.get_filename()
        self.user.remove_all()
        users = []
        if path and os.path.isdir(os.path.join(path, "Users")):
            users = [u for u in sorted(os.listdir(os.path.join(path, "Users")))
                     if os.path.isdir(os.path.join(path, "Users", u))
                     and u not in ("Public", "Default", "Default User", "All Users", "defaultuser0")]
        for u in users:
            self.user.append(os.path.join(path, "Users", u), f"User: {u}")
        self.user.set_visible(bool(users))
        if users:
            self.user.set_active(0)
        else:
            self.profile_changed()
        dev, opts = mount_of(path) if path else (None, "")
        rw = "rw" in opts.split(",")
        if dev and rw and dev.startswith("/dev/") and path.startswith(("/media/", "/run/media/", "/mnt/")):
            self.ro_dev = dev
            self.ro_l.set_text(f"The old drive ({dev}) is mounted read-write. Make it read-only first so nothing on "
                               "it changes by accident.")
            self.ro_row.set_visible(True)
            self.ro_row.show_all()
        else:
            self.ro_row.set_visible(False)

    def remount_ro(self):
        dev = getattr(self, "ro_dev", None)
        if not dev:
            return

        def work():
            su.run(["udisksctl", "unmount", "-b", dev], timeout=30)
            rc, out, err = su.run(["udisksctl", "mount", "-b", dev, "-o", "ro"], timeout=30)
            m = re.search(r" at (.+?)\.?$", out.strip())
            return (rc == 0, m.group(1) if m else None, (err or out).strip())

        def done(r):
            if isinstance(r, Exception) or not r[0]:
                return self.status("Couldn't remount it: " + (r[2] if isinstance(r, tuple) else str(r)))
            if r[1]:
                self.src.set_filename(r[1])
            self.status("The old drive is read-only now. Pick the folder again if it moved.")
            self.ro_row.set_visible(False)
            GLib.timeout_add(600, lambda: (self.source_changed(), False)[1])
        su.background(work, done)

    def _profile(self):
        return self.user.get_active_id() if self.user.get_visible() and self.user.get_active_id() \
            else self.src.get_filename()

    def profile_changed(self):
        self.fill_what()

    def fill_what(self):
        b = self.what_box
        for ch in b.get_children():
            b.remove(ch)
        b.pack_start(ui.label("What to copy", "h"), False, False, 0)
        self.checks = {}
        prof = self._profile()
        if not prof:
            b.pack_start(ui.label("Pick where to copy from first.", "dim"), False, False, 0)
            b.show_all()
            return
        present = [d for d in PROFILE_DIRS if os.path.isdir(os.path.join(prof, d))]
        if present:
            for d in present:
                cb = Gtk.CheckButton(label=d, active=d != "OneDrive")
                cb.connect("toggled", lambda *_: self.update_space())
                self.checks[os.path.join(prof, d)] = (cb, d)
                b.pack_start(cb, False, False, 0)
            if "OneDrive" in present:
                b.pack_start(ui.label("OneDrive: files that only live online can't be copied from the drive; they "
                                      "come back when the customer signs in to OneDrive on the new PC.", "dim",
                                      "small", wrap=True), False, False, 0)
            marks = [(n, os.path.join(prof, p)) for n, p in BROWSERS if os.path.isfile(os.path.join(prof, p))]
            ff = os.path.join(prof, "AppData/Roaming/Mozilla/Firefox/Profiles")
            if os.path.isdir(ff):
                for pdir in os.listdir(ff):
                    pl = os.path.join(ff, pdir, "places.sqlite")
                    if os.path.isfile(pl):
                        marks.append((f"Firefox ({pdir.split('.')[-1]})", pl))
            for n, p in marks:
                cb = Gtk.CheckButton(label=f"{n} bookmarks", active=True)
                cb.connect("toggled", lambda *_: self.update_space())
                self.checks[p] = (cb, os.path.join("Browser bookmarks", n.replace("/", "-")))
                b.pack_start(cb, False, False, 0)
            others = [d for d in sorted(os.listdir(prof)) if os.path.isdir(os.path.join(prof, d))
                      and d not in PROFILE_DIRS and not skipped(d) and not d.startswith(".")
                      and d not in ("Searches", "Links", "3D Objects", "IntelGraphicsProfiles", "MicrosoftEdgeBackups")]
            if others:
                exp = Gtk.Expander(label=f"Other folders in their user folder ({len(others)})")
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                for d in others:
                    cb = Gtk.CheckButton(label=d)
                    cb.connect("toggled", lambda *_: self.update_space())
                    self.checks[os.path.join(prof, d)] = (cb, d)
                    box.pack_start(cb, False, False, 0)
                exp.add(box)
                b.pack_start(exp, False, False, 0)
        else:
            cb = Gtk.CheckButton(label=f"Everything in {os.path.basename(prof) or prof}", active=True)
            cb.connect("toggled", lambda *_: self.update_space())
            self.checks[prof] = (cb, os.path.basename(prof.rstrip("/")) or "Files")
            b.pack_start(cb, False, False, 0)
        self.size_l = ui.label("Adding up sizes…", "dim", "small")
        b.pack_start(self.size_l, False, False, 0)
        b.show_all()
        paths = list(self.checks)

        def work():
            return {p: sum(s for _r, s in walk(p)) for p in paths}
        su.background(work, lambda r: (self.sizes.update(r) if isinstance(r, dict) else None, self.update_space()))

    def _selected(self):
        return [(src, sub) for src, (cb, sub) in self.checks.items() if cb.get_active()]

    def update_space(self):
        total = sum(self.sizes.get(s, 0) for s, _sub in self._selected())
        if hasattr(self, "size_l"):
            for src, (cb, sub) in self.checks.items():
                if src in self.sizes:
                    base = getattr(cb, "base", None) or cb.get_label()
                    cb.base = base
                    cb.set_label(f"{base}  ({su.human(self.sizes[src])})")
            self.size_l.set_text(f"Selected: {su.human(total)}")
        d = self.dst.get_filename()
        if d:
            free = shutil.disk_usage(d).free
            self.space_l.set_text(f"{su.human(free)} free" + ("  ⚠ not enough room" if total > free else ""))

    # ------------------------------------------------------------ copying + checking
    def start(self):
        sel, dst = self._selected(), self.dst.get_filename()
        if not sel:
            return self.status("Tick at least one thing to copy.")
        if not dst:
            return self.status("Pick where to copy to.")
        if any(os.path.abspath(dst).startswith(os.path.abspath(s) + os.sep) or os.path.abspath(dst) == os.path.abspath(s)
               for s, _sub in sel):
            return self.status("The destination can't be inside what you're copying.")
        total = sum(self.sizes.get(s, 0) for s, _sub in sel)
        if total > shutil.disk_usage(dst).free:
            return self.status("Not enough room on the destination.")
        jid = self.job.get_active_id()
        self.running, self.stop_flag = True, False
        self.go_btn.set_sensitive(False)
        self.stop_btn.set_sensitive(True)
        self.result.set_text("")
        threading.Thread(target=self._run, args=(sel, dst, total, int(jid) if jid else None), daemon=True).start()

    def stop(self):
        self.stop_flag = True
        p = getattr(self, "proc", None)
        if p:
            p.terminate()

    def _ui(self, frac, text):
        GLib.idle_add(lambda: (self.bar.set_fraction(max(0.0, min(1.0, frac))), self.bar.set_text(text), False)[2])

    def _run(self, sel, dst, total, jid):
        excludes = sum((["--exclude", p] for p in SKIP), [])
        done_before = 0
        try:
            # 1. copy (rsync: resumable, keeps dates)
            for src, sub in sel:
                if self.stop_flag:
                    break
                target = os.path.join(dst, sub)
                os.makedirs(target, exist_ok=True)
                args = ["rsync", "-rt", "--modify-window=2", "--info=progress2", "--no-inc-recursive",
                        "--partial", *excludes,
                        src.rstrip("/") + "/" if os.path.isdir(src) else src,
                        target + "/" if os.path.isdir(src) else os.path.join(target, os.path.basename(src))]
                self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
                buf = b""
                while True:
                    ch = self.proc.stdout.read(1)
                    if not ch:
                        break
                    if ch in (b"\r", b"\n"):
                        m = re.match(rb"\s*([\d,]+)\s+\d+%", buf)
                        if m:
                            n = int(m.group(1).replace(b",", b""))
                            self._ui((done_before + n) / (total or 1) * 0.6,
                                     f"Copying {sub}: {su.human(done_before + n)} of {su.human(total)}")
                        buf = b""
                    else:
                        buf += ch
                self.proc.wait()
                self.proc = None
                done_before += self.sizes.get(src, 0)
            if self.stop_flag:
                return GLib.idle_add(self._finished, None, "Stopped. Press the button again to carry on where it "
                                                          "left off.")
            # 2. check every file against the original
            files = [(src, sub, rel, size) for src, sub in sel for rel, size in walk(src)]
            checked_bytes, rows, bad, unreadable = 0, [], 0, []
            for i, (src, sub, rel, size) in enumerate(files):
                if self.stop_flag:
                    return GLib.idle_add(self._finished, None, "Stopped while checking.")
                a = os.path.join(src, rel) if os.path.isdir(src) else src
                b = os.path.join(dst, sub, rel)
                status = "ok"
                try:
                    h = sha(a)
                except OSError:
                    unreadable.append(os.path.join(sub, rel))
                    rows.append((os.path.join(sub, rel), size, "", "couldn't read the original"))
                    continue
                try:
                    same = os.path.getsize(b) == size and sha(b) == h
                except OSError:
                    same = False
                if not same:
                    try:  # copy that one again and re-check
                        os.makedirs(os.path.dirname(b), exist_ok=True)
                        shutil.copy2(a, b)
                        same = sha(b) == h
                        status = "copied again" if same else "MISMATCH"
                    except OSError:
                        status = "MISMATCH"
                    bad += 1 if not same else 0
                rows.append((os.path.join(sub, rel), size, h, status))
                checked_bytes += size
                if i % 25 == 0:
                    self._ui(0.6 + 0.4 * checked_bytes / (total or 1), f"Checking {i + 1:,} of {len(files):,} files…")
            # 3. the list
            stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M")
            man = os.path.join(dst, f"_transfer-list_{stamp}.csv")
            with open(man, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["file", "bytes", "sha256", "result"])
                w.writerows(rows)
            summary = {"files": sum(1 for r in rows if r[3] in ("ok", "copied again")),
                       "bytes": sum(r[1] for r in rows if r[3] in ("ok", "copied again")),
                       "bad": bad, "unreadable": len(unreadable), "to": dst, "list": man,
                       "when": dt.datetime.now().isoformat(timespec="seconds"),
                       "folders": [sub for _s, sub in sel]}
            if jid:
                j = jobs.job(jid)
                os.makedirs(jobs.job_dir(j), exist_ok=True)
                shutil.copy2(man, os.path.join(jobs.job_dir(j), os.path.basename(man)))
                jobs.change_job(jid, {"transfer": json.dumps(summary)})  # copying took a while: j may be out of date
                jobs.log(jid, f"Data transfer: {summary['files']:,} files verified")
            GLib.idle_add(self._finished, summary, None)
        except Exception as e:  # noqa: BLE001
            GLib.idle_add(self._finished, None, f"Stopped with an error: {e}")

    def _finished(self, summary, err):
        self.running = False
        self.go_btn.set_sensitive(True)
        self.stop_btn.set_sensitive(False)
        if err:
            self.result.set_text(err)
            self.status(err)
            return False
        s = summary
        self.bar.set_fraction(1)
        self.bar.set_text("Done")
        lines = [f"✔ {s['files']:,} files ({su.human(s['bytes'])}) copied and checked against the originals."]
        if s["bad"]:
            lines.append(f"⚠ {s['bad']} file(s) still don't match after a second copy: the old drive may be "
                         "failing. Try the Drives page's rescue for those.")
        if s["unreadable"]:
            lines.append(f"⚠ {s['unreadable']} file(s) couldn't be read from the old drive (listed in the file list).")
        lines.append(f"The full list is in {s['list']}.")
        self.result.set_text("\n".join(lines))
        self.status("Transfer finished.")
        return False

    def doing(self):
        return ("Moving someone's files", "This stops. Start the same copy again to carry on.") if self.running else None

    def shutdown(self):
        self.stop()
