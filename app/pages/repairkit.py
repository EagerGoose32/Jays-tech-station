"""Repair kit → Toolkit stick: your ISO library (kept up to date, checksums verified), a Ventoy stick
kept in sync with it, and the read-only client diagnostics that live on the stick."""
import datetime as dt
import os
import shutil

from gi.repository import GLib, Gtk

import diag
import drives as dv
import isosync
import isoupdate
import jobs
import sysutil as su
import ui

KIT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kit")
KIT_FILES = ("station-diag.py", "checkup.py", "station-diag.sh", "station-diag.ps1", "Diagnose.cmd", "README.txt")


def kit_folder():
    return diag.kit_folder()


def ventoy_mount():
    """(disk, mountpoint of its Ventoy data partition) for the first Ventoy stick plugged in."""
    for d in dv.list_disks():
        if d["ventoy"]:
            for p in d["parts"]:
                if (p.get("label") or "").lower() == "ventoy":
                    mp = [m for m in (p.get("mountpoints") or []) if m]
                    return d, p, (mp[0] if mp else None)
    return None, None, None


class RepairKitPage(ui.Page):
    id = "repairkit"
    title = "Toolkit stick"
    icon = "media-removable"

    def __init__(self, app):
        super().__init__(app)
        self.header("Toolkit stick", "Boot tools on one stick, kept up to date, plus the diagnostics you run on "
                                     "clients' PCs.")
        self.copying = False
        self.updates = []
        self.dl_cancel = False

        # --- kit stick
        c, self.stick_box = ui.card("Toolkit stick", "A Ventoy stick boots any ISO you copy onto it. Keep it in "
                                    "sync with your ISO library below.")
        self.body.pack_start(c, False, False, 0)

        # --- library
        c, b = ui.card("ISO library")
        row = Gtk.Box(spacing=8)
        self.dir_btn = Gtk.FileChooserButton(title="ISO folder", action=Gtk.FileChooserAction.SELECT_FOLDER)
        if not su.conf_get("iso_dir"):  # a folder you picked yourself may be on a drive that's unplugged: leave that alone
            try:
                os.makedirs(dv.iso_dir(), exist_ok=True)
            except OSError:
                pass  # the page says there's no such folder
        self.dir_btn.set_filename(dv.iso_dir())
        self.dir_btn.connect("file-set", lambda w: (su.conf_set("iso_dir", w.get_filename()), self.refresh()))
        row.pack_start(ui.label("Folder"), False, False, 0)
        row.pack_start(self.dir_btn, False, False, 0)
        row.pack_start(ui.button("Open folder", lambda: su.run(["xdg-open", dv.iso_dir()], timeout=3)), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.lib = Gtk.Grid(column_spacing=18, row_spacing=4)
        b.pack_start(self.lib, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Check for newer versions", self.check_updates), False, False, 0)
        self.old_rm = Gtk.CheckButton(label="Delete the old version after updating", active=True)
        row.pack_start(self.old_rm, False, False, 0)
        b.pack_start(row, False, False, 0)
        self.upd_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.pack_start(self.upd_box, False, False, 0)
        self.dl_bar = Gtk.ProgressBar(show_text=True, no_show_all=True)
        b.pack_start(self.dl_bar, False, False, 0)
        exp = Gtk.Expander(label="Where to download tools")
        g = Gtk.Grid(column_spacing=14, row_spacing=6)
        g.set_margin_top(8)
        for i, (name, what, url) in enumerate(dv.ISO_SOURCES):
            g.attach(ui.label(name, "b"), 0, i, 1, 1)
            g.attach(ui.label(what, "dim", "small"), 1, i, 1, 1)
            g.attach(ui.button("Download page", lambda url=url: su.run(["xdg-open", url], timeout=3)), 2, i, 1, 1)
        exp.add(ui.vbox(g, ui.label("Save the ISOs into your ISO folder, then press 'Sync to stick'. Only "
                                    "download from these official pages.", "dim", "small", wrap=True)))
        b.pack_start(exp, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        # --- client diagnostics
        c, self.diag_box = ui.card("Client diagnostics", "Read-only scripts on your stick that check a client's PC "
                                   "(drives, RAM, battery, BitLocker, start-up speed, malware, drivers) and save a report you bring home.")
        self.body.pack_start(c, False, False, 0)
        self.diag = None


    # ------------------------------------------------------------ stick + library
    def refresh(self):
        folder = dv.iso_dir()
        lib = dv.list_isos(folder)
        disk, part, mp = ventoy_mount()
        stick = dv.list_isos(mp) if mp else []
        on_stick = {f.lower() for f, _s, _t in stick}  # (the stick doesn't tell Mint.iso from mint.iso)

        b = self.stick_box
        for ch in b.get_children()[2:]:
            b.remove(ch)
        if not disk:
            b.pack_start(ui.label("No Ventoy stick plugged in.", "b"), False, False, 0)
            b.pack_start(ui.hbox(ui.button("Make one on the Drives page", lambda: self.app.open_page("drives"), "go")),
                         False, False, 0)
        else:
            b.pack_start(ui.label(f"{dv.title(disk)} · {su.human(disk['size'])} · "
                                  f"{su.human(int(part.get('fsavail') or 0))} free", "b"), False, False, 0)
            if not mp:
                b.pack_start(ui.hbox(ui.button("Mount it", lambda: (su.run(["udisksctl", "mount", "-b", part["path"]]),
                                                                     self.refresh()))), False, False, 0)
            else:
                missing = [f for f, _s, _t in lib if f.lower() not in on_stick]
                extra = on_stick - {f.lower() for f, _s, _t in lib}
                b.pack_start(ui.label(f"{len(on_stick)} tools on the stick · {len(missing)} to copy"
                                      + (f" · {len(extra)} only on the stick" if extra else ""), "dim"), False, False, 0)
                self.prune = Gtk.CheckButton(label="Also delete ISOs from the stick that aren't in the library")
                sync = ui.button("Sync to stick", lambda: self.sync(mp, folder), "go")
                sync.set_sensitive(not self.copying and bool(lib) and (bool(missing) or bool(extra)))
                b.pack_start(ui.hbox(sync, self.prune), False, False, 0)
                self.bar = Gtk.ProgressBar(show_text=True, no_show_all=not self.copying)
                b.pack_start(self.bar, False, False, 0)
        b.show_all()

        for ch in self.lib.get_children():
            self.lib.remove(ch)
        if not lib:
            self.lib.attach(ui.label(f"No ISOs in {folder} yet." if os.path.isdir(folder) else
                                     f"Can't find {folder}. If it's on another drive, plug that in.", "dim"), 0, 0, 3, 1)
        for i, (f, size, mtime) in enumerate(lib):
            self.lib.attach(ui.label(f, "b"), 0, i, 1, 1)
            self.lib.attach(ui.label(su.human(size), "dim"), 1, i, 1, 1)
            self.lib.attach(ui.label(dt.date.fromtimestamp(mtime).isoformat(), "dim", "small"), 2, i, 1, 1)
            self.lib.attach(ui.label("✔ on stick" if f.lower() in on_stick else ("not on stick" if mp else ""),
                                     "ok" if f.lower() in on_stick else "dim", "small"), 3, i, 1, 1)
        self.lib.show_all()
        self._fill_diag(mp)

    # ------------------------------------------------------------ diagnostics kit
    def _fill_diag(self, mp):
        b = self.diag_box
        for ch in b.get_children()[2:]:
            b.remove(ch)
        kit_dir = os.path.join(mp, kit_folder()) if mp else None
        if mp:
            have = os.path.isfile(os.path.join(kit_dir, "station-diag.py"))
            b.pack_start(ui.hbox(ui.button("Update the kit on the stick" if have else "Put the kit on the stick",
                                           lambda: self.put_kit(kit_dir), "go"),
                                 ui.label("✔ on the stick" if have else "not on the stick yet",
                                          "ok" if have else "dim", "small")), False, False, 0)
        else:
            b.pack_start(ui.label("Plug in your Ventoy stick to put the kit on it.", "dim"), False, False, 0)
        seen = []
        for _t, path, where in diag.find_reports(mp, 8):
            r = diag.load(path)
            if not r:
                continue
            seen.append(path)
            m = r.get("machine", {})
            n = len(r.get("findings") or [])
            on, paused, unsure = diag.bitlocker(r)
            bl = [ui.label("🔒 BitLocker on: get the recovery key first", "bad", "small")] if on else []
            if paused or unsure:
                bl.append(ui.label("🔒 BitLocker " + ("is paused" if paused else "unclear: couldn't tell")
                                   + ", so check by hand", "warn", "small"))
            sub = f"{r.get('when', '')[:16].replace('T', ' ')} · {where} · {n} finding{'s' if n != 1 else ''}"
            row = ui.hbox(ui.vbox(ui.label(diag.pc_name(m) or "PC", "b"), ui.label(sub, "dim", "small"),
                                  *bl, gap=0), expand_first=True)
            row.pack_start(ui.button("Attach to a job…", lambda p=path: self.attach(p)), False, False, 0)
            b.pack_start(row, False, False, 0)
        if not seen:
            b.pack_start(ui.label("No client reports yet.", "dim", "small"), False, False, 0)
        b.show_all()

    def put_kit(self, kit_dir):
        try:
            os.makedirs(os.path.join(kit_dir, "reports"), exist_ok=True)
            for f in KIT_FILES:
                shutil.copyfile(os.path.join(KIT, f), os.path.join(kit_dir, f))
        except OSError as e:
            return self.status(f"Couldn't copy the kit: {e}")
        self.status(f"Kit is on the stick, in the {kit_folder()} folder. On a client's PC: double-click Diagnose.cmd.")
        self.refresh()

    def sync(self, mp, folder):
        if self.copying:
            return
        self.copying = True
        prune = self.prune.get_active()
        su.background(lambda: isosync.plan(folder, mp, prune), self._sync_planned)

    def _sync_planned(self, plan):
        if isinstance(plan, Exception):
            return self._synced(plan)
        if plan.delete and not self._ok_to_delete(plan):
            self.copying = False
            return self.status("Nothing was changed on the stick.")
        self.bar.show()
        su.background(lambda: isosync.run(plan, lambda *a: GLib.idle_add(self._progress, *a)), self._synced)

    def _ok_to_delete(self, plan):
        n = len(plan.delete)
        names = [f"• {f} ({su.human(s)})" for f, s, _t in plan.delete[:10]] + ([f"…and {n - 10} more"] if n > 10 else [])
        return ui.confirm(self.app.win, f"Delete {n} file{'s' if n != 1 else ''} from the stick?",
                          f"Not in your library ({plan.folder}):\n\n" + "\n".join(names)
                          + "\n\nThis can't be undone. New ISOs are copied first.",
                          ok="Sync and delete", danger=True)

    def _synced(self, res):
        self.copying = False
        if isinstance(res, isosync.CantSync):
            self.status(str(res))
        elif isinstance(res, Exception):
            self.status(f"Sync stopped: {res}")
        else:
            self.status(f"Stick synced: {res[0]} copied" + (f", {res[1]} deleted." if res[1] else "."))
        self.refresh()

    def _progress(self, name, done, total):
        self.bar.set_fraction(done / total)
        self.bar.set_text(f"{name} · {su.human(done)} of {su.human(total)}")
        return False

    # ------------------------------------------------------------ attach a diagnostics report to a job
    def attach(self, path):
        open_jobs = jobs.jobs("open")
        if not open_jobs:
            return self.status("No open jobs. Check the device in on the Jobs page first.")
        d = Gtk.Dialog(title="Attach to a job", transient_for=self.app.win, modal=True)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Attach", Gtk.ResponseType.OK)
        area = d.get_content_area()
        area.set_border_width(14)
        area.set_spacing(8)
        pick = ui.combo([(j["id"], f"{jobs.number(j['id'])} · {j.get('customer') or '?'} · {j.get('device') or ''}")
                         for j in open_jobs], open_jobs[0]["id"])
        when = ui.combo([("before", "Before (at check-in)"), ("after", "After (finished)")], "before")
        area.pack_start(ui.setting_row("Job", pick), False, False, 0)
        area.pack_start(ui.setting_row("This run is from", when), False, False, 0)
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK
        jid, which = pick.get_active_id(), when.get_active_id()
        d.destroy()
        if not ok or not jid:
            return
        j = jobs.job(int(jid))
        kept = diag.keep(path, jobs.job_dir(j))
        j["diag_" + which] = kept
        r = diag.load(kept) or {}
        if diag.bitlocker_on(r) and j.get("encryption") in ("", "none"):
            j["encryption"] = "no_key"  # until you confirm the customer has the key
        if which == "before" and r.get("findings") and not j.get("diagnosis"):
            j["diagnosis"] = "\n".join(r["findings"])
        if not j.get("device"):
            j["device"] = diag.pc_name(r.get("machine", {}))
        jobs.save_job(j)
        jobs.log(j["id"], f"Diagnostics attached ({which})")
        note = " " + diag.bitlocker_warning(r) if not j.get("encryption") else ""
        self.status(f"Attached to {jobs.number(j['id'])} as the '{which}' run.{note}".strip())

    # ------------------------------------------------------------ ISO updates
    def check_updates(self):
        folder = dv.iso_dir()
        self.status("Checking the official sites for newer versions…")
        su.background(lambda: isoupdate.check(folder), self._got_updates)

    def _got_updates(self, rows):
        for ch in self.upd_box.get_children():
            self.upd_box.remove(ch)
        if isinstance(rows, Exception):
            return self.status(f"Couldn't check: {rows}")
        self.updates = rows
        if not rows:
            self.upd_box.pack_start(ui.label("None of your ISOs are ones I can update by myself (Linux Mint, Ubuntu, "
                                             "SystemRescue). Use 'Where to download tools' for the rest.", "dim",
                                             wrap=True), False, False, 0)
        for r in rows:
            if r.get("error"):
                txt, btn = f"{r['family']} {r['have']}: couldn't check ({r['error'][:80]})", None
            elif r["newer"]:
                txt = f"{r['family']} {r['have']} → {r['latest']} is out"
                btn = ui.button(f"Download {r['latest']}", lambda r=r: self.update(r), "go")
            else:
                txt, btn = f"{r['family']} {r['have']}: up to date ✔", None
            row = ui.hbox(ui.label(txt, wrap=True), expand_first=True)
            if btn:
                row.pack_start(btn, False, False, 0)
            self.upd_box.pack_start(row, False, False, 0)
        self.upd_box.show_all()
        self.status("Checked.")

    def update(self, r):
        folder = dv.iso_dir()
        self.dl_cancel = False
        self.dl_bar.show()
        self.status(f"Downloading {r['name']} (checking its SHA-256 as it comes in)…")

        def prog(done, total):
            GLib.idle_add(lambda: (self.dl_bar.set_fraction(done / total if total else 0),
                                   self.dl_bar.set_text(f"{r['name']} · {su.human(done)}"
                                                        + (f" of {su.human(total)}" if total else "")), False)[2])

        def work():
            path = isoupdate.download(r, folder, prog, lambda: self.dl_cancel)
            if self.old_rm.get_active() and r["have_file"] != r["name"]:
                try:
                    os.remove(os.path.join(folder, r["have_file"]))
                except OSError:
                    pass
            return path

        def done(res):
            self.dl_bar.hide()
            if isinstance(res, Exception):
                self.status(str(res))
            else:
                self.status(f"✔ {os.path.basename(res)} downloaded and verified. Press 'Sync to stick' to put it on "
                            "your stick.")
            self.refresh()
            self.check_updates()
        su.background(work, done)

    def shutdown(self):
        self.dl_cancel = True
