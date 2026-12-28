"""Drives page: every disk, USB speed/eject/speed test/fake check, health, and the
destructive jobs (write ISO, Ventoy, format, wipe) behind strict confirmations."""
import json
import os
import shutil
import time

from gi.repository import GLib, Gtk

import automount as am
import drives as dv
import rescue as rs
import sysutil as su
import ui
import wipecert
from pages.spacebox import SpaceBox

KIND = {"nvme": "Internal NVMe", "internal": "Internal drive", "usb": "USB stick", "usb-big": "USB drive"}
ICON = {"nvme": "drive-harddisk-solidstate", "internal": "drive-harddisk", "usb": "drive-removable-media",
        "usb-big": "drive-harddisk-usb"}


class DrivesPage(ui.Page):
    id = "drives"
    title = "Drives"
    icon = "drive-removable-media"
    poll_ms = 4000

    def __init__(self, app):
        super().__init__(app)
        self.header("Drives", "Everything plugged in, how fast and healthy it is, and tools for your USB sticks.")
        self.unlock_big = False
        self.job = None
        self.job_name, self.job_alone = "", False  # what it's called, and whether it finishes without us
        self._sig = None
        self.space = SpaceBox(app)
        self.body.pack_start(self.space.widget, False, False, 0)

        top = Gtk.Box(spacing=8)
        top.pack_start(ui.button("Refresh", lambda: self.refresh(force=True)), False, False, 0)
        self.unlock = Gtk.CheckButton(label="Unlock big USB drives for erasing")
        self.unlock.set_tooltip_text("Drives over 512 GB (like a media HDD) are locked so they can't be wiped by accident.")
        self.unlock.connect("toggled", lambda w: (setattr(self, "unlock_big", w.get_active()), self.refresh(force=True)))
        top.pack_end(self.unlock, False, False, 0)
        self.body.pack_start(top, False, False, 0)

        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.body.pack_start(self.list, False, False, 0)

        c, b = ui.card("Job")
        self.job_title = ui.label("Nothing running.", "b")
        self.job_bar = Gtk.ProgressBar(show_text=True)
        self.job_log = ui.label("", "dim", "small", "mono", wrap=True, sel=True)
        self.cancel_btn = ui.button("Stop", self.cancel)
        self.cancel_btn.set_sensitive(False)
        b.pack_start(ui.hbox(self.job_title, self.cancel_btn, expand_first=True), False, False, 0)
        b.pack_start(self.job_bar, False, False, 0)
        b.pack_start(self.job_log, False, False, 0)
        self.job_map = rs.SectorMap(110)
        self.job_legend = Gtk.Box()
        self.job_after = Gtk.Box(spacing=8)
        self.job_map_box = ui.hideable(ui.vbox(self.job_map, self.job_legend, gap=6))
        b.pack_start(self.job_map_box, False, False, 0)
        b.pack_start(self.job_after, False, False, 0)
        self.body.pack_start(c, False, False, 0)
        self.job_card = c
        self.rescuing = None

        c, b = ui.card("Rescued drives", "Images saved by “Rescue a dying drive”, in your Repair kit folder (Documents). "
                                         "Open one read-only to copy the client's files off it.")
        self.rescue_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        b.pack_start(self.rescue_list, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        c, b = ui.card("Wipe certificates", "Every wipe is recorded in your Repair kit folder. Print a "
                                            "certificate for the client, or attach it to the job report.")
        self.cert_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.pack_start(self.cert_list, False, False, 0)
        self.body.pack_start(c, False, False, 0)

    # ------------------------------------------------------------ list
    def refresh(self, force=False):
        self.space.refresh()
        disks = dv.list_disks()
        sig = json.dumps([(d["path"], d.get("serial"), [p.get("mountpoints") for p in d["parts"]]) for d in disks])
        if sig == self._sig and not force:
            return
        self._sig = sig
        for ch in self.list.get_children():
            self.list.remove(ch)
        if not disks:
            self.list.pack_start(ui.label("No drives found.", "dim"), False, False, 0)
        for d in disks:
            self.list.pack_start(self._card(d), False, False, 0)
        self.list.show_all()
        self._fill_rescues()
        self._fill_certs()

    def _fill_rescues(self):
        for ch in self.rescue_list.get_children():
            self.rescue_list.remove(ch)
        imgs = rs.images()
        if not imgs:
            self.rescue_list.pack_start(ui.label("None yet.", "dim"), False, False, 0)
        for im in imgs[:6]:
            sm = im["sum"]
            lost = sm["-"] + sm["?"] + sm["*"] + sm["/"]
            head = ui.vbox(ui.label(os.path.basename(im["image"]), "b"),
                           ui.label(f"{su.human(im['total'])} · copied {rs.human_pct(sm['+'], im['total'])}"
                                    + (f" · {su.human(lost)} missing" if lost else " · complete"), "dim", "small"), gap=0)
            m = rs.SectorMap(40)
            m.set_map(im["rows"], im["total"])
            row = ui.hbox(head, ui.button("Open read-only", lambda p=im["image"]: self.open_image(p)),
                          ui.button("Show file", lambda p=im["image"]: su.run(["xdg-open", os.path.dirname(p)], timeout=3)),
                          expand_first=True)
            self.rescue_list.pack_start(ui.vbox(row, m, gap=4), False, False, 0)
        self.rescue_list.show_all()

    def _fill_certs(self):
        for ch in self.cert_list.get_children():
            self.cert_list.remove(ch)
        recs = wipecert.load_all()
        if not recs:
            self.cert_list.pack_start(ui.label("No wipes recorded yet.", "dim"), False, False, 0)
        for r in recs[:8]:
            ok = r.get("result") == "verified"
            row = ui.hbox(ui.label(("✔ " if ok else "✖ ") + wipecert.label(r), "small"),
                          ui.button("Certificate", lambda p=r["_path"]: self.open_cert(p)), expand_first=True)
            self.cert_list.pack_start(row, False, False, 0)
        self.cert_list.show_all()

    def open_cert(self, path):
        import pages.repairkit as rk
        out = wipecert.write_certificate(path, rk.biz())
        su.run(["xdg-open", out], timeout=3)
        self.status("Certificate opened: print it or save it as a PDF.")

    def open_image(self, path):
        self.status("Opening the image read-only…")
        su.background(lambda: rs.mount_readonly(path), lambda res: self.status(res[1]))

    def _card(self, d):
        box, b = ui.card()
        head = Gtk.Box(spacing=12)
        head.pack_start(Gtk.Image.new_from_icon_name(ICON[d["kind"]], Gtk.IconSize.DND), False, False, 0)
        sub = [KIND[d["kind"]], su.human(d["size"]), d["path"]]
        if d.get("speed"):
            sub.append(dv.speed_text(d["speed"]))
        head.pack_start(ui.vbox(ui.label(dv.title(d), "h"), ui.label(" · ".join(sub), "dim", "small"), gap=0),
                        True, True, 0)
        if d["ventoy"]:
            head.pack_start(ui.label("VENTOY", "b", "warnc"), False, False, 0)
        if d["kind"] in ("usb", "usb-big"):
            if d.get("speed") == 480:
                head.pack_start(ui.label("plugged into a USB 2 port", "warnc", "small"), False, False, 0)
            head.pack_end(ui.button("Eject", lambda d=d: self.eject(d)), False, False, 0)
        head.pack_end(ui.button("Health", lambda d=d: self.health(d)), False, False, 0)
        b.pack_start(head, False, False, 0)

        for p in d["parts"] or [d]:
            if p is d and not d.get("fstype"):
                continue
            row = Gtk.Box(spacing=10)
            mp = [m for m in (p.get("mountpoints") or []) if m]
            name = p.get("label") or (os.path.basename(mp[0]) if mp else p.get("name"))
            fs = (p.get("fstype") or ("Windows reserved (normal)" if int(p.get("size") or 0) < 130 * 2**20
                                      else "unformatted")).replace("vfat", "FAT32")
            row.pack_start(ui.label(f"{name}", "b"), False, False, 0)
            row.pack_start(ui.label(f"{fs} · {su.human(int(p.get('size') or 0))}", "dim", "small"), False, False, 0)
            if mp:
                try:
                    used = int((p.get("fsuse%") or "0").rstrip("%"))
                except ValueError:
                    used = 0
                lv = ui.level(used / 100)
                lv.set_size_request(120, -1)
                row.pack_start(lv, False, False, 0)
                row.pack_start(ui.label(f"{su.human(int(p.get('fsavail') or 0))} free", "dim", "small"), False, False, 0)
                if mp[0] not in dv.SYSTEM_MOUNTS:
                    row.pack_end(ui.button("Open", lambda m=mp[0]: su.run(["xdg-open", m], timeout=3)), False, False, 0)
                if d["kind"] in ("usb", "usb-big"):
                    row.pack_end(ui.button("Speed test", lambda m=mp[0], d=d: self.speed_test(d, m)), False, False, 0)
                    row.pack_end(ui.button("Check if fake", lambda m=mp[0], d=d: self.fake_full(d, m)), False, False, 0)
            elif p.get("fstype") and p.get("fstype") not in ("swap",) and (d["kind"] in ("usb", "usb-big") or am.fits(d, p)) \
                    and (p.get("label") or "") != "VTOYEFI":
                row.pack_end(ui.button("Mount", lambda p=p: self.mount(p)), False, False, 0)
            if am.fits(d, p):
                at = Gtk.CheckButton(label="Open at login", active=am.is_on(p["uuid"]), tooltip_text="This drive is inside your PC, so Linux "
                                     "waits until you click it. With this on, it's there as soon as you log in.")
                at.connect("toggled", self._at_login, p)
                row.pack_end(at, False, False, 0)
            b.pack_start(row, False, False, 0)

        if d["kind"] in ("usb", "usb-big"):
            why = dv.locked_reason(d, self.unlock_big)
            tools = Gtk.Box(spacing=8)
            for text, fn in (("Write ISO…", self.write_iso), ("Make Ventoy stick…", self.make_ventoy),
                             ("Format…", self.format), ("Wipe…", self.wipe), ("Quick fake test (erases)…", self.fake_quick)):
                btn = ui.button(text, lambda fn=fn, d=d: fn(d))
                btn.set_sensitive(why is None)
                tools.pack_start(btn, False, False, 0)
            if d["ventoy"]:
                upd = ui.button("Update Ventoy", lambda d=d: self.ventoy_update(d))
                upd.set_sensitive(why is None)
                tools.pack_start(upd, False, False, 0)
            resc = ui.button("Rescue a dying drive…", lambda d=d: self.rescue(d),
                             tip="Copy everything it can still read to an image file. Only reads this drive.")
            tools.pack_end(resc, False, False, 0)
            b.pack_start(tools, False, False, 4)
            if why:
                b.pack_start(ui.label("🔒 " + why, "dim", "small"), False, False, 0)
        return box

    # ------------------------------------------------------------ simple actions
    def mount(self, p):
        rc, out, err = su.run(["udisksctl", "mount", "-b", p["path"]])
        self.status((out or err).strip())
        self.refresh(force=True)

    def _at_login(self, w, p):
        on = w.get_active()
        w.set_sensitive(False)

        def done(r):
            name = am.name(p)
            self.status(str(r) or (f"{name} opens by itself when you log in." if on else f"{name} waits until you click it again."))
            self.refresh(force=True)
        su.background(lambda: am.set_on(p, on), done)

    def eject(self, d):
        self.status(f"Ejecting {dv.title(d)}…")

        def done(r):
            self.status(r[1] if isinstance(r, tuple) else f"Couldn't eject it: {r}")
            GLib.timeout_add(800, lambda: (self.refresh(force=True), False)[1])
        su.background(lambda: dv.eject(d), done)

    def health(self, d):
        self.status("Reading drive health… (asks for your password once)")

        def done(res):
            j, err = res if isinstance(res, tuple) else (None, str(res))
            dlg = Gtk.Dialog(title=f"Health: {dv.title(d)}", transient_for=self.app.win, modal=True)
            dlg.add_button("Close", Gtk.ResponseType.CLOSE)
            area = dlg.get_content_area()
            area.set_border_width(16)
            area.set_spacing(8)
            if not j:
                area.add(ui.label(err or "No health data.", wrap=True))
            else:
                rows, verdict = dv.parse_smart(j)
                word = {"good": ("Healthy", "ok"), "warn": ("Worn: plan a replacement", "warnc"),
                        "bad": ("Failing: back it up now", "bad"), "unknown": ("No verdict", "dim")}[verdict]
                area.add(ui.label(word[0], "h1", word[1]))
                g = Gtk.Grid(column_spacing=24, row_spacing=4)
                for i, (k, v, ok) in enumerate(rows):
                    g.attach(ui.label(k, "dim"), 0, i, 1, 1)
                    g.attach(ui.label(v, "b", {"bad": "bad", "warn": "warnc"}.get(ok, "b")), 1, i, 1, 1)
                area.add(g)
                if not rows:
                    area.add(ui.label("This drive gives a pass/fail only (common for USB sticks).", "dim", wrap=True))
            dlg.show_all()
            dlg.run()
            dlg.destroy()
            self.status("")
        su.background(lambda: dv.smart(d["path"]), done)

    def speed_test(self, d, mount):
        if self.job:
            return self.status("Another job is running.")
        test = os.path.join(mount, ".techstation-speedtest")
        self._job_start(f"Speed test: {dv.title(d)}", cancellable=False)

        def work():
            mb = 256
            t0 = time.time()
            rc, _o, err = su.run(["dd", "if=/dev/zero", f"of={test}", "bs=4M", f"count={mb // 4}", "oflag=direct",
                                  "conv=fsync", "status=none"], timeout=600)
            wt = time.time() - t0
            if rc != 0:
                try:
                    os.remove(test)
                except OSError:
                    pass
                return f"Couldn't write a test file: {err.strip()}"
            t0 = time.time()
            su.run(["dd", f"if={test}", "of=/dev/null", "bs=4M", "iflag=direct", "status=none"], timeout=600)
            rt = time.time() - t0
            try:
                os.remove(test)
            except OSError:
                pass
            return (mb / wt, mb / rt)

        def done(res):
            if isinstance(res, tuple):
                w, r = res
                usb = dv.speed_text(d.get("speed"))
                tip = ""
                if d.get("speed") == 480:
                    tip = " It's in a USB 2 port, which caps it near 40 MB/s; try a blue USB 3 port."
                elif w < 10:
                    tip = " Slow writes: fine for documents, painful for ISOs. Good for a boot stick, not for backups."
                self._job_end(f"Write {w:.0f} MB/s · Read {r:.0f} MB/s ({usb}).{tip}", True)
            else:
                self._job_end(str(res), False)
        su.background(work, done)

    def fake_full(self, d, mount):
        if not shutil.which("f3write") and not su.FAKE:
            return self.status("The fake-drive checker (F3) isn't installed yet. Get it in Settings → Tools.")
        if not ui.confirm(self.app.win, "Check if this stick is fake?",
                          "Fills the free space with test files, reads them all back, then deletes them. Your "
                          "existing files are kept. On a big slow stick this can take an hour.", "Start check"):
            return
        self._job_start(f"Fake check: {dv.title(d)} (write pass)")
        lines = []

        def write_done(rc):
            if rc != 0:
                return self._job_end("The write pass stopped early.", False)
            self.job_title.set_text(f"Fake check: {dv.title(d)} (read pass)")
            self.job = su.stream(["f3read", mount], lambda line: (lines.append(line), self._job_line(line)), read_done)

        def read_done(rc):
            for f in os.listdir(mount) if os.path.isdir(mount) else []:
                if f.endswith(".h2w"):
                    try:
                        os.remove(os.path.join(mount, f))
                    except OSError:
                        pass
            lost = next((line.split(":", 1)[1].strip() for line in lines if "Data LOST" in line), None)
            if lost is None:
                self._job_end("The check didn't finish, so no verdict.", False)
            elif lost.startswith("0.00 Byte"):
                self._job_end("✔ Genuine: every byte came back intact.", True)
            else:
                self._job_end(f"⚠ FAKE or failing: {lost} of the test data was lost. Don't trust this stick "
                              "with anything you care about.", False)

        self.job = su.stream(["f3write", mount], self._job_line, write_done)

    # ------------------------------------------------------------ destructive
    def _erase_ok(self, d, title, what, word="ERASE", extra=None):
        parts = ", ".join(f"{p.get('label') or p.get('name')} ({su.human(int(p.get('size') or 0))})"
                          for p in d["parts"]) or "no partitions"
        dlg = Gtk.Dialog(title=title, transient_for=self.app.win, modal=True)
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        go = dlg.add_button(title, Gtk.ResponseType.OK)
        ui.cls(go, "danger")
        go.set_sensitive(False)
        area = dlg.get_content_area()
        area.set_border_width(16)
        area.set_spacing(10)
        area.add(ui.label(f"{dv.title(d)}  ·  {su.human(d['size'])}  ·  {d['path']}", "h"))
        area.add(ui.label(f"On it now: {parts}", "dim", wrap=True))
        area.add(ui.label(what, "warn", wrap=True))
        if extra is not None:
            area.add(extra)
        area.add(ui.label(f"Type {word} to confirm:"))
        e = Gtk.Entry()
        e.connect("changed", lambda w: go.set_sensitive(w.get_text().strip().upper() == word))
        area.add(e)
        dlg.show_all()
        r = dlg.run()
        dlg.destroy()
        return r == Gtk.ResponseType.OK

    def _args(self, d):
        a = dv.ident(d)
        return a, (["big"] if d["kind"] == "usb-big" else [])

    def write_iso(self, d):
        fc = Gtk.FileChooserDialog(title="Pick an ISO", transient_for=self.app.win, action=Gtk.FileChooserAction.OPEN)
        fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Use this", Gtk.ResponseType.OK)
        f = Gtk.FileFilter()
        f.set_name("Disk images")
        f.add_pattern("*.iso")
        f.add_pattern("*.img")
        fc.add_filter(f)
        if os.path.isdir(dv.iso_dir()):
            fc.set_current_folder(dv.iso_dir())
        r = fc.run()
        iso = fc.get_filename()
        fc.destroy()
        if r != Gtk.ResponseType.OK or not iso:
            return
        if os.path.getsize(iso) > d["size"]:
            return self.status("That image is bigger than the stick.")
        if dv.looks_windows(iso) and not ui.confirm(
                self.app.win, "That looks like a Windows image",
                "Windows ISOs don't boot when written raw like this. Make the stick a Ventoy stick instead and "
                "just copy the ISO onto it.", "Write it anyway"):
            return
        if not self._erase_ok(d, "Write ISO", f"Everything on the stick is replaced by {os.path.basename(iso)}."):
            return
        a, big = self._args(d)
        self._helper_job(f"Writing {os.path.basename(iso)}", ["write-iso", *a, iso, *big])

    def make_ventoy(self, d):
        if not os.path.exists("/opt/ventoy/Ventoy2Disk.sh") and not su.FAKE:
            return self.status("Ventoy isn't installed yet. Get it in Settings → Tools.")
        if not self._erase_ok(d, "Make Ventoy stick",
                              "Ventoy wipes the stick once, then you just copy ISO files onto it and pick one at "
                              "boot. Great for a repair kit."):
            return
        a, big = self._args(d)
        self._helper_job("Installing Ventoy", ["ventoy", *a, "install", *big])

    def ventoy_update(self, d):
        a, big = self._args(d)
        self._helper_job("Updating Ventoy (your ISOs stay)", ["ventoy", *a, "update", *big])

    def format(self, d):
        dlg = Gtk.Dialog(title="Format", transient_for=self.app.win, modal=True)
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ui.cls(dlg.add_button("Next", Gtk.ResponseType.OK), "go")
        area = dlg.get_content_area()
        area.set_border_width(16)
        area.set_spacing(10)
        fs = ui.combo([("exfat", "exFAT: works everywhere, big files OK (best default)"),
                       ("fat32", "FAT32: old devices, car stereos, consoles (4 GB file limit)"),
                       ("ntfs", "NTFS: Windows PCs"), ("ext4", "ext4: Linux only")], "exfat")
        scheme = ui.combo([("msdos", "MBR (most compatible)"), ("gpt", "GPT")], "msdos")
        label = Gtk.Entry(text=(d["parts"][0].get("label") if d["parts"] and d["parts"][0].get("label") else "USB"),
                          max_length=11)
        area.add(ui.setting_row("Format", fs))
        area.add(ui.setting_row("Name", label, "Up to 11 letters, numbers, spaces, - or _"))
        area.add(ui.setting_row("Partition table", scheme))
        dlg.show_all()
        r = dlg.run()
        opts = (fs.get_active_id(), label.get_text().strip() or "USB", scheme.get_active_id())
        dlg.destroy()
        if r != Gtk.ResponseType.OK:
            return
        if not self._erase_ok(d, "Format", f"Everything on the stick is deleted and it becomes one {opts[0]} drive "
                                           f"named '{opts[1]}'."):
            return
        a, big = self._args(d)
        self._helper_job("Formatting", ["format", *a, *opts, *big])

    def wipe(self, d):
        method = Gtk.ComboBoxText()
        method.append("cert", "Certificate grade: zeros, then ones, then verify (2× the time)")
        method.append("quick", "Quick: one pass of zeros, then verify")
        method.set_active_id("cert")
        client = Gtk.Entry(placeholder_text="Client name for the certificate (optional)")
        extra = ui.vbox(ui.label("Method", "dim"), method, client, gap=6)
        if not self._erase_ok(d, "Wipe", "Overwrites every byte, reads random spots back to prove it took, then "
                                         "formats it as exFAT. You get a printable certificate. (Flash chips keep a "
                                         "few spare blocks the PC can't reach, so for top-secret data, destroy the "
                                         "stick instead.)", extra=extra):
            return
        a, big = self._args(d)
        mode = ["cert"] if method.get_active_id() == "cert" else []
        who = client.get_text()
        lines = []

        def after(ok):
            rec = next((l[len("WIPE-RECORD "):] for l in reversed(lines) if l.startswith("WIPE-RECORD ")), None)
            if not rec:
                return
            try:
                path = wipecert.save(json.loads(rec), who)
            except (ValueError, OSError) as e:
                return self.status(f"Wiped, but the record couldn't be saved: {e}")
            self._fill_certs()
            for ch in self.job_after.get_children():
                self.job_after.remove(ch)
            self.job_after.pack_start(ui.button("Print certificate", lambda: self.open_cert(path), "go"), False, False, 0)
            self.job_after.show_all()
        self._helper_job("Wiping", ["wipe", *a, *mode, *big], collect=lines, after=after)

    # ------------------------------------------------------------ rescue
    def rescue(self, d):
        if self.job:
            return self.status("Another job is running.")
        os.makedirs(rs.rescues_dir(), exist_ok=True)
        fc = Gtk.FileChooserDialog(title="Save the rescue image as… (pick an existing one to carry on)",
                                   transient_for=self.app.win, action=Gtk.FileChooserAction.SAVE)
        fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Start", Gtk.ResponseType.OK)
        fc.set_current_folder(rs.rescues_dir())
        base = "".join(ch if ch.isalnum() or ch in " -_" else "-" for ch in dv.title(d)).strip() or "drive"
        fc.set_current_name(f"{base} {time.strftime('%Y-%m-%d')}.img")
        f = Gtk.FileFilter()
        f.set_name("Rescue images")
        f.add_pattern("*.img")
        fc.add_filter(f)
        r = fc.run()
        img = fc.get_filename()
        fc.destroy()
        if r != Gtk.ResponseType.OK or not img:
            return
        if not img.endswith(".img"):
            img += ".img"
        folder = os.path.dirname(img)
        free = shutil.disk_usage(folder).free + (os.path.getsize(img) if os.path.exists(img) else 0)
        if free < d["size"]:
            return self.status(f"Not enough room there: the image needs {su.human(d['size'])}, "
                               f"only {su.human(free)} free. Pick another drive.")
        mapf = img[:-4] + ".map"
        self.rescuing = {"map": mapf, "total": d["size"], "image": img}
        self.job_map.set_map(rs.read_map(mapf), d["size"])
        self.job_map_box.show()
        for ch in self.job_after.get_children():
            self.job_after.remove(ch)
        a = dv.ident(d)

        def after(ok):
            info = self.rescuing
            self.rescuing = None
            self._fill_rescues()
            if info and os.path.exists(info["image"]):
                self.job_after.pack_start(ui.button("Open the image read-only",
                                                    lambda: self.open_image(info["image"]), "go"), False, False, 0)
                self.job_after.show_all()
        self._helper_job("Rescuing " + dv.title(d), ["rescue", *a, img], after=after)
        if self.job:
            self.cancel_btn.set_sensitive(True)

    def fake_quick(self, d):
        if not self._erase_ok(d, "Quick fake test",
                              "f3probe checks the real capacity in a minute or two, but it ERASES the stick. Use "
                              "'Check if fake' on a mounted stick to keep your files instead."):
            return
        a, big = self._args(d)
        lines = []
        self._helper_job("Quick fake test", ["f3probe", *a, *big], collect=lines, after=lambda ok: self._f3probe_verdict(lines))

    def _f3probe_verdict(self, lines):
        txt = "\n".join(lines)
        if "Good news" in txt:
            self.job_title.set_text("✔ Genuine: the stick really holds what it says.")
        elif "Bad news" in txt or "fake" in txt.lower():
            self.job_title.set_text("⚠ FAKE: it holds less than it claims. Format it with f3fix or bin it.")

    # ------------------------------------------------------------ job plumbing
    def _job_start(self, title, cancellable=True):
        self.job = True
        self.job_name, self.job_alone = title.rstrip("…"), False
        self.job_title.set_text(title)
        self.job_bar.set_fraction(0)
        self.job_bar.set_text("")
        self.job_bar.pulse()
        self.job_log.set_text("")
        if not self.rescuing:
            self.job_map_box.hide()
        for ch in self.job_after.get_children():
            self.job_after.remove(ch)
        self.cancel_btn.set_sensitive(cancellable)
        self._has_pct = False
        self._pulse = GLib.timeout_add(300, lambda: (None if self._has_pct else self.job_bar.pulse(),
                                                     self.job is not None)[1])
        GLib.idle_add(lambda: (self.widget.get_vadjustment().set_value(self.widget.get_vadjustment().get_upper()), False)[1])

    def _job_line(self, line):
        if line.startswith(("RESCUE ", "WIPE-RECORD ", "RESCUE-DONE ")):
            if line.startswith("RESCUE ") and self.rescuing:
                rows = rs.read_map(self.rescuing["map"])
                self.job_map.set_map(rows, self.rescuing["total"])
                for ch in self.job_legend.get_children():
                    self.job_legend.remove(ch)
                self.job_legend.pack_start(rs.legend(rs.summary(rows)), False, False, 0)
                self.job_legend.show_all()
            return
        if line.startswith("VERIFY "):
            n, bad = line.split()[1:3]
            line = (f"✔ Read {n} random spots back: all clean." if bad == "0"
                    else f"✖ {bad} of {n} spots read back wrong.")
        if line.startswith("PROGRESS "):
            try:
                done, total = (int(x) for x in line.split()[1:3])
                self._has_pct = True
                self.job_bar.set_fraction(min(1, done / total))
                self.job_bar.set_text(f"{su.human(done)} of {su.human(total)}  ({done / total * 100:.0f}%)")
                return
            except (ValueError, ZeroDivisionError):
                pass
        lines = (self.job_log.get_text() + "\n" + line).strip().splitlines()[-8:]
        self.job_log.set_text("\n".join(lines))

    def _job_end(self, text, ok):
        self.job = None
        self.cancel_btn.set_sensitive(False)
        self.job_bar.set_fraction(1 if ok else self.job_bar.get_fraction())
        self.job_title.set_text(text)
        self.status(text.splitlines()[0])
        self.refresh(force=True)

    def _helper_job(self, title, args, collect=None, after=None):
        if self.job:
            return self.status("Another job is running.")
        self._job_start(title + "…", cancellable=False)
        self.job_alone = not self.rescuing  # (the helper's FINISH list)

        def line(l):
            if collect is not None:
                collect.append(l)
            self._job_line(l)

        def done(rc):
            last = self.job_log.get_text().strip().splitlines()
            self._job_end((last[-1] if last else "Done.") if rc == 0 else
                          ("Cancelled." if rc in (126, 127) else (last[-1] if last else "Failed.")), rc == 0)
            if after:
                after(rc == 0)
        p = su.helper_stream(args, line, done)
        if p is not None and self.job:  # still running (a failed start ends the job right away)
            self.job = p

    def doing(self):
        if not self.job:
            return None
        name = self.job_name + (f", {self.job_bar.get_fraction() * 100:.0f}% done" if getattr(self, "_has_pct", False) else "")
        if self.job_alone:
            return name, ("This carries on by itself, but you won't see when it's done. Leave the stick plugged in." +
                                   (" You won't get its certificate." if self.job_name.startswith("Wiping") else ""))
        return name, ("This stops. Pick the same image file later to carry on." if self.rescuing else "This stops.")

    def shutdown(self):
        if self.job and not self.job_alone:
            self.cancel()

    def cancel(self):
        if self.rescuing:
            stop = f"/run/user/{os.getuid()}/jays-tech-station-rescue.stop"
            try:
                open(stop, "w").close()
            except OSError:
                pass
            self.cancel_btn.set_sensitive(False)
            self.job_title.set_text("Stopping… (saving the map so you can carry on later)")
            return
        p = self.job
        if p and hasattr(p, "terminate"):
            p.terminate()
            self._job_end("Stopped.", False)
