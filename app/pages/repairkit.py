"""Repair kit: ISO library, a Ventoy toolkit stick kept in sync, and client job reports."""
import csv
import datetime as dt
import html
import json
import os
import re
import shutil

from gi.repository import GLib, Gtk

import drives as dv
import sysutil as su
import ui
import wipecert

KIT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kit")
KIT_FILES = ("station-diag.py", "station-diag.sh", "station-diag.ps1", "Diagnose.cmd", "README.txt")
BIZ_DEFAULT = {"name": "", "logo": "", "technician": "", "phone": "", "email": "", "area": "",
               "warranty": "All repairs carry a 30-day guarantee.", "house_call": 0}


def reports_dir():
    return su.repair_dir("Reports")


def jobs_csv():
    return su.repair_dir("jobs.csv")


def diags_dir():
    return su.repair_dir("Diagnostics")


def kit_folder():
    """Folder name on the toolkit stick."""
    return su.conf_get("kit_folder") or "RepairKit"


def biz():
    b = dict(BIZ_DEFAULT)
    b.update(su.conf_get("business", {}) or {})
    b["name"] = b["name"] or "Computer Repair"
    return b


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
    title = "Repair kit"
    icon = "applications-engineering"

    def __init__(self, app):
        super().__init__(app)
        self.header("Repair kit", "For fixing other people's computers: boot tools on one stick, and a report for every job.")
        self.copying = False

        # --- kit stick
        c, self.stick_box = ui.card("Toolkit stick", "A Ventoy stick boots any ISO you copy onto it. Keep it in "
                                    "sync with your ISO library below.")
        self.body.pack_start(c, False, False, 0)

        # --- library
        c, b = ui.card("ISO library")
        row = Gtk.Box(spacing=8)
        self.dir_btn = Gtk.FileChooserButton(title="ISO folder", action=Gtk.FileChooserAction.SELECT_FOLDER)
        os.makedirs(dv.iso_dir(), exist_ok=True)
        self.dir_btn.set_filename(dv.iso_dir())
        self.dir_btn.connect("file-set", lambda w: (su.conf_set("iso_dir", w.get_filename()), self.refresh()))
        row.pack_start(ui.label("Folder"), False, False, 0)
        row.pack_start(self.dir_btn, False, False, 0)
        row.pack_start(ui.button("Open folder", lambda: su.run(["xdg-open", dv.iso_dir()], timeout=3)), False, False, 0)
        b.pack_start(row, False, False, 0)
        self.lib = Gtk.Grid(column_spacing=18, row_spacing=4)
        b.pack_start(self.lib, False, False, 0)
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
                                   "(drives, RAM, battery wear, temps, crashes) and save a report you bring home.")
        self.body.pack_start(c, False, False, 0)
        self.diag = None

        # --- report
        self.body.pack_start(self._report_card(), False, False, 0)

    # ------------------------------------------------------------ stick + library
    def refresh(self):
        folder = dv.iso_dir()
        lib = dv.list_isos(folder)
        disk, part, mp = ventoy_mount()
        on_stick = {f for f, _s, _t in dv.list_isos(mp)} if mp else set()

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
                missing = [f for f, _s, _t in lib if f not in on_stick]
                extra = sorted(on_stick - {f for f, _s, _t in lib})
                b.pack_start(ui.label(f"{len(on_stick)} tools on the stick · {len(missing)} to copy"
                                      + (f" · {len(extra)} only on the stick" if extra else ""), "dim"), False, False, 0)
                self.prune = Gtk.CheckButton(label="Also delete ISOs from the stick that aren't in the library")
                sync = ui.button("Sync to stick", lambda: self.sync(mp, folder), "go")
                sync.set_sensitive(not self.copying and (bool(missing) or bool(extra)))
                b.pack_start(ui.hbox(sync, self.prune), False, False, 0)
                self.bar = Gtk.ProgressBar(show_text=True, no_show_all=not self.copying)
                b.pack_start(self.bar, False, False, 0)
        b.show_all()

        for ch in self.lib.get_children():
            self.lib.remove(ch)
        if not lib:
            self.lib.attach(ui.label(f"No ISOs in {folder} yet.", "dim"), 0, 0, 3, 1)
        for i, (f, size, mtime) in enumerate(lib):
            self.lib.attach(ui.label(f, "b"), 0, i, 1, 1)
            self.lib.attach(ui.label(su.human(size), "dim"), 1, i, 1, 1)
            self.lib.attach(ui.label(dt.date.fromtimestamp(mtime).isoformat(), "dim", "small"), 2, i, 1, 1)
            self.lib.attach(ui.label("✔ on stick" if f in on_stick else ("not on stick" if mp else ""),
                                     "ok" if f in on_stick else "dim", "small"), 3, i, 1, 1)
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
        reps = []
        for folder, where in ((os.path.join(kit_dir, "reports") if kit_dir else None, "stick"), (diags_dir(), "saved")):
            if folder and os.path.isdir(folder):
                for f in os.listdir(folder):
                    if f.endswith(".json"):
                        reps.append((os.path.getmtime(os.path.join(folder, f)), os.path.join(folder, f), where))
        seen = set()
        for _t, path, where in sorted(reps, reverse=True)[:8]:
            if os.path.basename(path) in seen:
                continue
            seen.add(os.path.basename(path))
            r = load_diag(path)
            if not r:
                continue
            m = r.get("machine", {})
            n = len(r.get("findings") or [])
            b.pack_start(ui.hbox(ui.vbox(ui.label(pc_name(m) or "PC", "b"),
                                         ui.label(f"{r.get('when', '')[:16].replace('T', ' ')} · {where} · "
                                                  f"{n} finding{'s' if n != 1 else ''}", "dim", "small"), gap=0),
                                 ui.button("Use in job report", lambda p=path: self.use_diag(p)), expand_first=True),
                         False, False, 0)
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

    def use_diag(self, path):
        r = load_diag(path)
        if not r:
            return self.status("That report couldn't be read.")
        os.makedirs(diags_dir(), exist_ok=True)
        if not path.startswith(diags_dir()):
            try:
                shutil.copyfile(path, os.path.join(diags_dir(), os.path.basename(path)))
            except OSError:
                pass
        self.diag = r
        m = r.get("machine", {})
        if not self._text("device"):
            self.f["device"].set_text(pc_name(m))
        buf = self.f["diagnosis"].get_buffer()
        cur = self._text("diagnosis")
        add = "\n".join(r.get("findings") or ["Hardware checks came back clean."])
        if add not in cur:
            buf.set_text((cur + "\n" if cur else "") + add)
        self.diag_lbl.set_text(f"✔ Diagnostics from {m.get('model') or 'the PC'} will be in the report.")
        self.status("Diagnostics added to the job report.")

    def sync(self, mp, folder):
        lib = dv.list_isos(folder)
        on_stick = {f for f, _s, _t in dv.list_isos(mp)}
        todo = [(f, s) for f, s, _t in lib if f not in on_stick]
        prune = sorted(on_stick - {f for f, _s, _t in lib}) if self.prune.get_active() else []
        total = sum(s for _f, s in todo) or 1
        free = shutil.disk_usage(mp).free
        if total > free:
            return self.status(f"Not enough room on the stick: need {su.human(total)}, have {su.human(free)}.")
        self.copying = True
        self.bar.show()

        def work():
            for f in prune:
                os.remove(os.path.join(mp, f))
            done = 0
            for f, size in todo:
                src, dst = os.path.join(folder, f), os.path.join(mp, f + ".part")
                with open(src, "rb") as a, open(dst, "wb") as b:
                    while True:
                        chunk = a.read(8 * 1024 * 1024)
                        if not chunk:
                            break
                        b.write(chunk)
                        done += len(chunk)
                        GLib.idle_add(self._progress, f, done, total)
                    b.flush()
                    os.fsync(b.fileno())
                os.replace(dst, os.path.join(mp, f))
            return len(todo), len(prune)

        def finished(res):
            self.copying = False
            if isinstance(res, Exception):
                self.status(f"Copy stopped: {res}")
            else:
                self.status(f"Stick synced: {res[0]} copied" + (f", {res[1]} removed." if res[1] else "."))
            self.refresh()
        su.background(work, finished)

    def _progress(self, name, done, total):
        self.bar.set_fraction(done / total)
        self.bar.set_text(f"{name} · {su.human(done)} of {su.human(total)}")
        return False

    # ------------------------------------------------------------ reports
    def _report_card(self):
        c, b = ui.card("Job report", "Fill it in at the end of a job. It saves a printable report (print it or save "
                                     "as PDF from the browser) and adds the job to jobs.csv.")
        g = Gtk.Grid(column_spacing=12, row_spacing=8)
        self.f = {}
        fields = [("client", "Client name"), ("contact", "Phone / email"), ("device", "Device (make, model)"),
                  ("problem", "What they said was wrong")]
        for i, (k, lab) in enumerate(fields):
            e = Gtk.Entry(hexpand=True)
            self.f[k] = e
            g.attach(ui.label(lab, "dim"), 0, i, 1, 1)
            g.attach(e, 1, i, 1, 1)
        r = len(fields)
        for k, lab in (("diagnosis", "What you found"), ("work", "What you did")):
            tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
            tv.set_size_request(-1, 60)
            tv.set_left_margin(8)
            tv.set_top_margin(6)
            frame = Gtk.Frame()
            frame.add(tv)
            self.f[k] = tv
            g.attach(ui.label(lab, "dim"), 0, r, 1, 1)
            g.attach(frame, 1, r, 1, 1)
            r += 1
        b.pack_start(g, False, False, 0)

        b.pack_start(ui.label("Charges", "b"), False, False, 0)
        self.items = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.pack_start(self.items, False, False, 0)
        self._add_item("Labor", 0)
        row = Gtk.Box(spacing=10)
        row.pack_start(ui.button("+ Line", lambda: self._add_item("", 0)), False, False, 0)
        bz = biz()
        self.house = Gtk.CheckButton(label=f"House call (${bz['house_call']})")
        self.house.connect("toggled", lambda *_: self._total())
        row.pack_start(self.house, False, False, 0)
        self.paid = ui.combo([("paid", "Paid"), ("unpaid", "Not paid yet")], "paid")
        self.method = Gtk.Entry(placeholder_text="Cash, Venmo, Zelle…", width_chars=14)
        row.pack_start(self.paid, False, False, 0)
        row.pack_start(self.method, False, False, 0)
        self.total_lbl = ui.label("Total $0.00", "h")
        row.pack_end(self.total_lbl, False, False, 0)
        b.pack_start(row, False, False, 0)

        self.health_combo = ui.combo([("", "Don't include drive health")], "")
        b.pack_start(ui.setting_row("Include drive health from", self.health_combo,
                                    "Plug the client's drive in by USB; the report gets its SMART summary."), False, False, 0)
        self.wipe_combo = ui.combo([("", "No wipe certificate")], "")
        b.pack_start(ui.setting_row("Data destruction", self.wipe_combo,
                                    "Wiped a drive for this client on the Drives page? Attach its certificate."),
                     False, False, 0)
        self.diag_lbl = ui.label("", "ok", "small")
        b.pack_start(self.diag_lbl, False, False, 0)
        b.pack_start(ui.hbox(ui.button("Save report", self.make_report, "go"),
                             ui.button("Open reports folder", lambda: (os.makedirs(reports_dir(), exist_ok=True),
                                                                       su.run(["xdg-open", reports_dir()], timeout=3))),
                             ui.button("Clear form", self.clear)), False, False, 0)

        exp = Gtk.Expander(label="Business details on the report")
        bg = Gtk.Grid(column_spacing=12, row_spacing=6)
        bg.set_margin_top(8)
        self.bz = {}
        raw = dict(BIZ_DEFAULT, **(su.conf_get("business", {}) or {}))
        fields = (("name", "Business name"), ("logo", "Logo text"), ("technician", "Your name"), ("phone", "Phone"),
                  ("email", "Email"), ("area", "Area you cover"), ("warranty", "Guarantee line"))
        for i, (k, lab) in enumerate(fields):
            e = Gtk.Entry(text=str(raw[k]), hexpand=True)
            if k == "logo":
                e.set_placeholder_text("Big text at the top. Put | where the colored part starts, e.g. TECH|FIX")
            elif k == "technician":
                e.set_placeholder_text("Signs wipe certificates")
            e.connect("changed", lambda w, k=k: self._save_biz(k, w.get_text()))
            bg.attach(ui.label(lab, "dim"), 0, i, 1, 1)
            bg.attach(e, 1, i, 1, 1)
        hc = ui.spin(bz["house_call"], 0, 500, 5, lambda v: self._save_biz("house_call", int(v)))
        bg.attach(ui.label("House call fee", "dim"), 0, len(fields), 1, 1)
        bg.attach(hc, 1, len(fields), 1, 1)
        exp.add(bg)
        b.pack_start(exp, False, False, 0)
        return c

    def shown(self):
        super().shown()
        cur = self.health_combo.get_active_id()
        self.health_combo.remove_all()
        self.health_combo.append("", "Don't include drive health")
        for d in dv.list_disks():
            if d["kind"] in ("usb", "usb-big"):
                self.health_combo.append(d["path"], f"{dv.title(d)} ({su.human(d['size'])})")
        self.health_combo.set_active_id(cur or "")
        cur = self.wipe_combo.get_active_id()
        self.wipe_combo.remove_all()
        self.wipe_combo.append("", "No wipe certificate")
        for r in wipecert.load_all()[:15]:
            self.wipe_combo.append(r["_path"], wipecert.label(r))
        self.wipe_combo.set_active_id(cur or "")

    def _save_biz(self, k, v):
        b = su.conf_get("business", {}) or {}
        b[k] = v
        su.conf_set("business", b)
        if k == "house_call":
            self.house.set_label(f"House call (${v})")
            self._total()

    def _add_item(self, desc, price):
        row = Gtk.Box(spacing=8)
        e = Gtk.Entry(text=desc, placeholder_text="What (labor, SSD, RAM…)", hexpand=True)
        p = ui.spin(price, 0, 99999, 5, lambda _v: self._total(), digits=2)
        rm = ui.button("✕", lambda: (self.items.remove(row), self._total()))
        row.pack_start(e, True, True, 0)
        row.pack_start(ui.label("$"), False, False, 0)
        row.pack_start(p, False, False, 0)
        row.pack_start(rm, False, False, 0)
        row.item = (e, p)
        self.items.pack_start(row, False, False, 0)
        row.show_all()

    def _lines(self):
        out = [(r.item[0].get_text().strip() or "Item", r.item[1].get_value()) for r in self.items.get_children()]
        if self.house.get_active():
            out.append(("House call", float(biz()["house_call"])))
        return out

    def _total(self):
        t = sum(p for _d, p in self._lines())
        self.total_lbl.set_text(f"Total ${t:,.2f}")
        return t

    def _text(self, k):
        w = self.f[k]
        if isinstance(w, Gtk.TextView):
            buf = w.get_buffer()
            return buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
        return w.get_text().strip()

    def clear(self):
        for k, w in self.f.items():
            if isinstance(w, Gtk.TextView):
                w.get_buffer().set_text("")
            else:
                w.set_text("")
        for r in self.items.get_children():
            self.items.remove(r)
        self._add_item("Labor", 0)
        self.house.set_active(False)
        self.method.set_text("")
        self.diag = None
        self.diag_lbl.set_text("")
        self.wipe_combo.set_active_id("")

    def make_report(self):
        client = self._text("client")
        if not client:
            return self.status("Put the client's name in first.")
        hpath = self.health_combo.get_active_id()

        def work():
            if not hpath:
                return None
            j, err = dv.smart(hpath)
            return (dv.parse_smart(j) if j else None, err)

        su.background(work, lambda res: self._write_report(client, res))

    def _write_report(self, client, health):
        e = html.escape
        b = biz()
        today = dt.date.today()
        lines = self._lines()
        total = sum(p for _d, p in lines)
        num = today.strftime("%Y%m%d") + "-" + re.sub(r"[^A-Za-z]", "", client)[:3].upper()
        rows = "".join(f"<tr><td>{e(d)}</td><td class=r>${p:,.2f}</td></tr>" for d, p in lines)
        hblock = ""
        if health and health[0]:
            hrows, verdict = health[0]
            word = {"good": "Healthy", "warn": "Worn – plan a replacement", "bad": "Failing – back up now",
                    "unknown": "No verdict"}[verdict]
            hblock = ("<h2>Drive health</h2><p><b>" + e(word) + "</b></p><table>" +
                      "".join(f"<tr><td>{e(k)}</td><td class=r>{e(v)}</td></tr>" for k, v, _ in hrows) + "</table>")
        elif health and health[1]:
            hblock = f"<h2>Drive health</h2><p>{e(health[1])}</p>"

        def para(t):
            return "<br>".join(e(x) for x in t.splitlines()) or "–"
        dblock = diag_html(self.diag) if self.diag else ""
        wblock = ""
        wpath = self.wipe_combo.get_active_id()
        if wpath:
            try:
                with open(wpath) as f:
                    w = json.load(f)
                wd = w.get("device", {})
                wblock = ("<h2>Data destruction</h2><p><b>" + e(f"{wd.get('vendor', '')} {wd.get('model', '')}".strip())
                          + f"</b>, serial {e(wd.get('serial') or '–')}, {e(su.human(wd.get('size', 0)))}: "
                          + e(wipecert.method_text(w)) + " " + e(wipecert.verify_text(w))
                          + f" Certificate <b>{e(w.get('certificate', ''))}</b>.</p>")
                wipecert.write_certificate(wpath, b)
            except (OSError, ValueError):
                pass
        paid = self.paid.get_active_id() == "paid"
        method = self.method.get_text().strip()
        doc = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{e(b['name'])} – {e(client)} – {today}</title>
<style>
 body{{font-family:Poppins,"Segoe UI",Roboto,sans-serif;color:#15131a;max-width:760px;margin:32px auto;padding:0 24px}}
 .logo{{font-size:42px;font-weight:800;letter-spacing:1px;margin:0}} .logo span{{color:#7b5cff}}
 .tag{{color:#08a7c2;font-weight:600;margin:0 0 18px}}
 .bar{{height:4px;background:linear-gradient(90deg,#7b5cff,#00d8f0);border-radius:2px;margin:10px 0 22px}}
 .meta{{display:flex;justify-content:space-between;font-size:14px;color:#555}}
 h2{{font-size:15px;text-transform:uppercase;letter-spacing:1.5px;color:#7b5cff;margin:26px 0 8px}}
 table{{width:100%;border-collapse:collapse;font-size:15px}} td{{padding:7px 4px;border-bottom:1px solid #e6e3ee}}
 .r{{text-align:right}} .tot td{{font-weight:800;font-size:18px;border-bottom:none;border-top:2px solid #15131a}}
 .stamp{{display:inline-block;padding:4px 12px;border:2px solid {"#13a36b" if paid else "#d63c43"};color:{"#13a36b" if paid else "#d63c43"};
   border-radius:6px;font-weight:800;letter-spacing:1px;transform:rotate(-4deg)}}
 .foot{{margin-top:34px;font-size:13px;color:#666;border-top:1px solid #e6e3ee;padding-top:12px}}
 @media print{{body{{margin:0 auto}} .noprint{{display:none}}}}
</style></head><body>
<p class=noprint style="background:#f2efff;padding:8px 12px;border-radius:6px">Print it, or Print → Save as PDF to email it.</p>
{wipecert.logo_html(b)}<p class=tag>{e(b['name'])}</p><div class=bar></div>
<div class=meta><div><b>Job report</b> #{e(num)}<br>{today.strftime('%B %-d, %Y')}</div>
<div style="text-align:right">{e(b['phone'])}<br>{e(b['email'])}<br>{e(b['area'])}</div></div>
<h2>Client</h2><p><b>{e(client)}</b>{('<br>' + e(self._text('contact'))) if self._text('contact') else ''}
{('<br>Device: ' + e(self._text('device'))) if self._text('device') else ''}</p>
<h2>Reported problem</h2><p>{para(self._text('problem'))}</p>
<h2>What I found</h2><p>{para(self._text('diagnosis'))}</p>
<h2>What I did</h2><p>{para(self._text('work'))}</p>
{dblock}{hblock}{wblock}
<h2>Charges</h2><table>{rows}<tr class=tot><td>Total</td><td class=r>${total:,.2f}</td></tr></table>
<p style="margin-top:14px"><span class=stamp>{"PAID" if paid else "BALANCE DUE"}</span>{(' &nbsp;via ' + e(method)) if method and paid else ''}</p>
<div class=foot>{e(b['warranty'])}<br>Thanks for choosing {e(b['name'])}!</div>
</body></html>"""
        os.makedirs(reports_dir(), exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9 _-]", "", client).strip().replace(" ", "-") or "client"
        path = os.path.join(reports_dir(), f"{today.isoformat()}_{safe}.html")
        n = 2
        while os.path.exists(path):
            path = os.path.join(reports_dir(), f"{today.isoformat()}_{safe}-{n}.html")
            n += 1
        with open(path, "w") as f:
            f.write(doc)
        new = not os.path.exists(jobs_csv())
        with open(jobs_csv(), "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["date", "report", "client", "device", "total", "paid", "method"])
            w.writerow([today.isoformat(), num, client, self._text("device"), f"{total:.2f}",
                        "yes" if paid else "no", method])
        su.run(["xdg-open", path], timeout=3)
        self.status(f"Report saved: {os.path.basename(path)} (and logged in jobs.csv)")


def pc_name(m):
    maker, model = (m.get("maker") or "").strip(), (m.get("model") or "").strip()
    if maker.lower().split(" ")[0] and model.lower().startswith(maker.lower().split(" ")[0]):
        return model
    return f"{maker} {model}".strip()


def load_diag(path):
    try:
        with open(path, encoding="utf-8-sig") as f:  # Windows PowerShell writes a BOM
            r = json.load(f)
        return r if str(r.get("tool", "")).endswith("-diag") else None
    except (OSError, ValueError, AttributeError):
        return None


def diag_html(r):
    """The 'Hardware check' section of a job report, from a station-diag report."""
    e = html.escape
    m, rows = r.get("machine", {}), []
    rows.append(("Computer", pc_name(m)))
    if r.get("windows"):
        w = r["windows"]
        rows.append(("Windows", f"{w.get('name', '')} (build {w.get('build', '')}), "
                                f"{w.get('free_c_gb', '?')} GB free on C:"))
    rows.append(("Processor", (r.get("cpu") or {}).get("name", "")))
    ram = r.get("ram") or {}
    mods = ram.get("modules") or []
    rows.append(("Memory", f"{ram.get('total_gb', '?')} GB" + (f" ({len(mods)} stick{'s' if len(mods) != 1 else ''})"
                                                                if mods else "")))
    for d in r.get("disks") or []:
        sm = d.get("smart") or {}
        bits = [f"{d.get('size_gb', '?')} GB {d.get('kind', '')}"]
        if sm.get("passed") is not None:
            bits.append("health OK" if sm["passed"] else "FAILING")
        if sm.get("life_left") is not None:
            bits.append(f"{sm['life_left']}% life left")
        if sm.get("hours"):
            bits.append(f"{sm['hours']:,} hours on")
        rows.append(("Drive " + (d.get("model") or d.get("name", "")), ", ".join(bits)))
    if r.get("battery"):
        bt = r["battery"]
        rows.append(("Battery", f"{bt.get('health_pct')}% of original capacity"
                                + (f", {bt['cycles']} cycles" if bt.get("cycles") not in (None, "", "0") else "")))
    temps = [t["c"] for t in r.get("temps") or [] if isinstance(t.get("c"), (int, float)) and 0 < t["c"] < 130]
    if temps:
        rows.append(("Hottest sensor", f"{max(temps)}°C"))
    tr = "".join(f"<tr><td>{e(k)}</td><td class=r>{e(str(v))}</td></tr>" for k, v in rows if v)
    when = (r.get("when") or "")[:16].replace("T", " ")
    return f"<h2>Hardware check</h2><p class=meta>Checked {e(when)}</p><table>{tr}</table>"
