"""Repair kit → Jobs: every device on your bench, from check-in to pickup. Check-in sheet with photos and
a claim ticket, BitLocker check, diagnosis with before/after diagnostics, quote and invoice with your
house-call rules, payment, and the guarantee countdown."""
import datetime as dt
import json
import os
import shutil
import sqlite3

from gi.repository import GdkPixbuf, GLib, Gtk, Pango

import adb
import diag
import jobs
import sysutil as su
import ui
import wipecert

FILTERS = [("open", "On the bench (open)"), ("ready", "Ready for pickup"), ("quoted", "Waiting on approval"),
           ("unpaid", "Not paid yet"), ("warranty", "Under guarantee"), ("", "All jobs")]


def textview(text="", height=60):
    tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
    tv.get_buffer().set_text(text or "")
    tv.set_left_margin(8)
    tv.set_top_margin(6)
    tv.set_size_request(-1, height)
    fr = Gtk.Frame()
    fr.add(tv)
    return tv, fr


def tv_text(tv):
    b = tv.get_buffer()
    return b.get_text(b.get_start_iter(), b.get_end_iter(), False).strip()


def open_doc(path):
    su.run(["xdg-open", path], timeout=3)


class JobsPage(ui.Page):
    id = "jobs"
    title = "Jobs"
    icon = "x-office-address-book"

    def __init__(self, app):
        super().__init__(app)
        self.j = None
        self._loading = False
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.board = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.editor = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.stack.add_named(self.board, "board")
        self.stack.add_named(self.editor, "editor")
        self.body.pack_start(self.stack, False, False, 0)
        self._build_board()
        n = jobs.import_legacy()
        if n:
            GLib.idle_add(lambda: (self.status(f"Brought in {n} job(s) from your old jobs.csv."), False)[1])

    # ================================================================== board
    def _build_board(self):
        b = self.board
        b.pack_start(ui.label("Jobs", "h1"), False, False, 0)
        b.pack_start(ui.label("Every device you're working on, from drop-off to pickup. Everything stays on this "
                              "PC.", "dim", wrap=True), False, False, 0)
        bar = Gtk.Box(spacing=8)
        bar.pack_start(ui.button("+ Check in a device", lambda: self.open_job(None), "go"), False, False, 0)
        self.filter = ui.combo(FILTERS, su.conf_get("jobs_filter", "open"),
                               lambda v: (su.conf_set("jobs_filter", v), self.fill_board()))
        bar.pack_start(self.filter, False, False, 0)
        self.search = Gtk.SearchEntry(placeholder_text="Find a job: name, device, serial, J-0042…")
        self.search.connect("search-changed", lambda *_: self.fill_board())
        bar.pack_start(self.search, True, True, 0)
        b.pack_start(bar, False, False, 0)
        self.counts = ui.label("", "dim", "small")
        b.pack_start(self.counts, False, False, 0)
        c, self.list_box = ui.card()
        b.pack_start(c, False, False, 0)
        b.pack_start(self._settings_card(), False, False, 0)

    def refresh(self):
        if self.stack.get_visible_child_name() == "board":
            self.fill_board()

    def fill_board(self):
        f = self.filter.get_active_id() or None
        rows = jobs.jobs(f, search=self.search.get_text())
        for ch in self.list_box.get_children():
            self.list_box.remove(ch)
        for j in rows[:200]:
            full = jobs.job(j["id"])
            _l, _s, total, _w = jobs.charges(full)
            bits = [jobs.STATUS.get(j["status"], j["status"])]
            if j["status"] in jobs.OPEN:
                d = jobs.days_in_shop(j)
                bits.append("in today" if d == 0 else f"{d} day{'s' if d != 1 else ''} in")
            if total:
                bits.append(f"${total:,.2f}" + ("" if j["paid"] else " unpaid"))
            left = jobs.warranty_left(j)
            if left is not None and left >= 0:
                bits.append(f"🛡 guarantee: {left} day{'s' if left != 1 else ''} left")
            if j.get("encryption") == "no_key":
                bits.append("🔒 BitLocker, no key")
            if j.get("comeback_of"):
                bits.append(f"↩ comeback of {jobs.number(j['comeback_of'])}")
            title = f"{jobs.number(j['id'])}  ·  {j.get('customer') or 'No customer'}  ·  {j.get('device') or ''}"
            row = ui.hbox(ui.vbox(ui.label(title, "b"), ui.label("  ·  ".join(bits), "dim", "small"), gap=1),
                          expand_first=True)
            row.pack_start(ui.button("Open", lambda i=j["id"]: self.open_job(i)), False, False, 0)
            self.list_box.pack_start(row, False, False, 0)
        if not rows:
            self.list_box.pack_start(ui.label("Nothing here. Press '+ Check in a device' when one comes in.", "dim"),
                                     False, False, 0)
        self.list_box.show_all()
        op = len(jobs.jobs("open"))
        rd = len(jobs.jobs("ready"))
        self.counts.set_text(f"{op} on the bench · {rd} ready for pickup")

    # ------------------------------------------------------------ business, prices & rules
    def _settings_card(self):
        c, b = ui.card()
        exp = Gtk.Expander(label="Business details, prices & house-call rules")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(10)
        g = Gtk.Grid(column_spacing=12, row_spacing=6)
        raw = jobs.biz()
        for i, (k, lab, hint) in enumerate((
                ("name", "Business name", ""), ("logo", "Logo text", "Big text at the top. | starts the colored part, "
                                                                    "e.g. TECH|FIX"),
                ("technician", "Your name", "Signs papers and wipe certificates"), ("phone", "Phone", ""),
                ("email", "Email", ""), ("area", "Area you cover", ""), ("warranty", "Guarantee line", ""))):
            e = Gtk.Entry(text=str(raw.get(k, "")), hexpand=True, placeholder_text=hint)
            e.connect("changed", lambda w, k=k: self._biz(k, w.get_text()))
            g.attach(ui.label(lab, "dim"), 0, i, 1, 1)
            g.attach(e, 1, i, 1, 1)
        box.pack_start(g, False, False, 0)
        tv, fr = textview(jobs.terms(), 80)
        tv.get_buffer().connect("changed", lambda *_: self._biz("terms", tv_text(tv)))
        box.pack_start(ui.label("Drop-off terms (printed on the check-in sheet; a template, not legal advice)", "dim"),
                       False, False, 0)
        box.pack_start(fr, False, False, 0)

        r = jobs.rules()
        box.pack_start(ui.label("House calls & guarantee", "b"), False, False, 0)
        for k, lab, lo, hi, step, hint in (
                ("house_call", "House call fee ($)", 0, 500, 5, ""),
                ("waive_minutes", "Free if closer than (minutes)", 0, 120, 1, "0 = never free for distance"),
                ("waive_over", "Free if the repair is at least ($)", 0, 5000, 5, "0 = never free for the amount"),
                ("warranty_days", "Guarantee (days from pickup)", 0, 365, 1, "")):
            sp = ui.spin(float(r[k] or 0), lo, hi, step, lambda v, k=k: self._biz(k, int(v)))
            box.pack_start(ui.setting_row(lab, sp, hint or None), False, False, 0)
        box.pack_start(ui.setting_row("Still charge the house call if they decline the repair",
                                      ui.switch(r["fee_if_declined"], lambda v: self._biz("fee_if_declined", v))),
                       False, False, 0)
        box.pack_start(ui.label("Price list (what '+ From price list' offers)", "b"), False, False, 0)
        self.price_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.pack_start(self.price_box, False, False, 0)
        box.pack_start(ui.hbox(ui.button("+ Price", lambda: self._price_row("", 0, "labor", save=True))),
                       False, False, 0)
        for name, price, kind in jobs.prices():
            self._price_row(name, price, kind)
        exp.add(box)
        b.pack_start(exp, False, False, 0)
        return c

    def _biz(self, k, v):
        b = su.conf_get("business", {}) or {}
        b[k] = v
        su.conf_set("business", b)

    def _price_row(self, name, price, kind, save=False):
        row = Gtk.Box(spacing=8)
        e = Gtk.Entry(text=name, hexpand=True, placeholder_text="Service or part")
        p = ui.spin(float(price or 0), 0, 99999, 5, digits=2)
        k = ui.combo([("labor", "Labor"), ("part", "Part")], kind)
        rm = ui.button("✕", lambda: (self.price_box.remove(row), self._save_prices()))
        for w in (e, p, k):
            w.connect("changed" if w is not p else "value-changed", lambda *_: self._save_prices())
        row.pack_start(e, True, True, 0)
        row.pack_start(ui.label("$"), False, False, 0)
        row.pack_start(p, False, False, 0)
        row.pack_start(k, False, False, 0)
        row.pack_start(rm, False, False, 0)
        row.price = (e, p, k)
        self.price_box.pack_start(row, False, False, 0)
        row.show_all()
        if save:
            self._save_prices()

    def _save_prices(self):
        out = [[r.price[0].get_text().strip(), round(r.price[1].get_value(), 2), r.price[2].get_active_id()]
               for r in self.price_box.get_children() if r.price[0].get_text().strip()]
        su.conf_set("price_list", out)

    # ================================================================== editor
    def open_job(self, jid, customer_id=None):
        """Show a job (None = check in a new one). What you were typing in another one is saved first."""
        if not self._keep():
            return
        if jid:
            self.j = jobs.job(jid)
        else:
            self.j = {"id": None, "customer_id": customer_id, "status": "checked_in", "items": [], "events": [],
                      "house_call": 0, "minutes_away": 0, "paid": 0, "agreed": 0}
        self._build_editor()
        self.stack.set_visible_child_name("editor")
        self.widget.get_vadjustment().set_value(0)

    def back(self):
        if not self._keep():
            return  # it couldn't be saved, so it stays open
        self.j = None
        self.stack.set_visible_child_name("board")
        self.fill_board()

    def _keep(self):
        """Save what you changed, if anything. False: that didn't work, so don't leave it."""
        return not self.j or not self._changes() or self.save(quiet=True)

    def _catch_up(self):
        """Something else (Repair kit, Move files, Customers) may have added to the open job: show it."""
        fresh = jobs.job(self.j["id"])
        if fresh and any(fresh[k] != self.j.get(k) for k in jobs.JOB_FIELDS + ("customer",)) and self._keep():
            self.j = jobs.job(self.j["id"])
            self._build_editor()

    def _build_editor(self):
        for ch in self.editor.get_children():
            self.editor.remove(ch)
        j = self.j
        self.e = {}
        self.diag = {k: j.get(k) or "" for k in ("diag_before", "diag_after")}
        self._loading = True
        # --- top bar
        top = Gtk.Box(spacing=8)
        top.pack_start(ui.button("← All jobs", self.back), False, False, 0)
        self.title_l = ui.label(self._title(), "h1")
        self.title_l.set_ellipsize(Pango.EllipsizeMode.END)
        top.pack_start(self.title_l, True, True, 0)
        self.e["status"] = ui.combo(jobs.STATUSES, j.get("status") or "checked_in", self._status_changed)
        top.pack_start(self.e["status"], False, False, 0)
        top.pack_start(ui.button("Save", self.save, "go"), False, False, 0)
        self.editor.pack_start(top, False, False, 0)
        self.banner = ui.label("", "bad", wrap=True)
        ui.hideable(self.banner)
        self.editor.pack_start(self.banner, False, False, 0)

        self.editor.pack_start(self._customer_card(), False, False, 0)
        self.editor.pack_start(self._device_card(), False, False, 0)
        self.editor.pack_start(self._diag_card(), False, False, 0)
        self.editor.pack_start(self._bill_card(), False, False, 0)
        self.editor.pack_start(self._history_card(), False, False, 0)
        self.editor.show_all()
        self._loading = False
        self._update_banner()
        self._update_bill()
        self._customer_changed()
        self.before = self._form()

    def _title(self):
        j = self.j
        if not j.get("id"):
            return "Check in a device"
        return f"{jobs.number(j['id'])}  ·  {j.get('customer') or ''}"

    # ------------------------------------------------------------ customer
    def _customer_card(self):
        c, b = ui.card("Customer")
        self.e["customer"] = ui.combo([("new", "➕ New customer")] +
                                      [(cu["id"], cu["name"] + (f" · {cu['phone']}" if cu["phone"] else ""))
                                       for cu in jobs.customers()],
                                      self.j.get("customer_id") or "new", lambda v: self._customer_changed())
        b.pack_start(ui.setting_row("Who", self.e["customer"]), False, False, 0)
        self.new_cu = Gtk.Grid(column_spacing=12, row_spacing=6)
        for i, (k, lab) in enumerate((("cu_name", "Name"), ("cu_phone", "Phone"), ("cu_email", "Email"))):
            self.e[k] = Gtk.Entry(hexpand=True)
            self.new_cu.attach(ui.label(lab, "dim"), 0, i, 1, 1)
            self.new_cu.attach(self.e[k], 1, i, 1, 1)
        b.pack_start(self.new_cu, False, False, 0)
        self.comeback_box = Gtk.Box(spacing=8)
        self.comeback_l = ui.label("", "note", wrap=True)
        self.comeback_chk = Gtk.CheckButton(label="This is a comeback (warranty)")
        self.comeback_box.pack_start(self.comeback_l, True, True, 0)
        self.comeback_box.pack_start(self.comeback_chk, False, False, 0)
        ui.hideable(self.comeback_box)
        b.pack_start(self.comeback_box, False, False, 0)
        return c

    def _customer_changed(self):
        cid = self.e["customer"].get_active_id()
        new = cid == "new"
        self.new_cu.set_visible(new)
        self.comeback_box.set_visible(False)
        if new or not cid:
            return
        prev = jobs.under_warranty(int(cid), exclude=self.j.get("id"), since=self.j.get("created"))
        if prev:
            p = prev[0]
            left = jobs.warranty_left(p)
            self.comeback_l.set_text(f"↩ Their job {jobs.number(p['id'])} ({p.get('device') or 'device'}) is still "
                                     f"under guarantee ({left} day{'s' if left != 1 else ''} left). If this is the "
                                     "same problem coming back, it's on you.")
            self.comeback_chk.set_active(self.j.get("comeback_of") == p["id"])
            self.comeback_chk.prev_id = p["id"]
            self.comeback_box.set_visible(True)
            self.comeback_box.show_all()

    # ------------------------------------------------------------ device & check-in
    def _device_card(self):
        j = self.j
        c, b = ui.card("Device & check-in")
        g = Gtk.Grid(column_spacing=12, row_spacing=6)
        for i, (k, lab, ph) in enumerate((("device", "Device", "e.g. HP Pavilion 15 laptop"),
                                          ("serial", "Serial / service tag", "On the sticker underneath"))):
            self.e[k] = Gtk.Entry(text=j.get(k) or "", hexpand=True, placeholder_text=ph)
            g.attach(ui.label(lab, "dim"), 0, i, 1, 1)
            g.attach(self.e[k], 1, i, 1, 1)
        self.e["device"].connect("changed", lambda *_: self.title_l.set_text(self._title()))
        b.pack_start(g, False, False, 0)
        for k, lab, h in (("problem", "What's wrong (their words)", 60),
                          ("condition", "Condition (scratches, cracks, missing keys…)", 50)):
            tv, fr = textview(j.get(k), h)
            self.e[k] = tv
            b.pack_start(ui.label(lab, "dim"), False, False, 0)
            b.pack_start(fr, False, False, 0)
        acc = set(a.strip() for a in (j.get("accessories") or "").split(",") if a.strip())
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.label("Left with it:", "dim"), False, False, 0)
        self.acc = {}
        for a in jobs.ACCESSORIES:
            self.acc[a] = Gtk.CheckButton(label=a, active=a in acc)
            row.pack_start(self.acc[a], False, False, 0)
        b.pack_start(row, False, False, 0)
        self.e["access"] = ui.combo(jobs.ACCESS, j.get("access") or "")
        b.pack_start(ui.setting_row("Sign-in", self.e["access"],
                                    "Don't write their password here. If you need it, keep it in your password "
                                    "manager or have them sign in."), False, False, 0)
        self.e["encryption"] = ui.combo(jobs.ENCRYPTION, j.get("encryption") or "",
                                        lambda v: self._update_banner())
        b.pack_start(ui.setting_row("Drive encryption (BitLocker)", self.e["encryption"],
                                    "Check before swapping drives, resetting the BIOS/TPM or reinstalling. The "
                                    "diagnostics stick checks it for you."), False, False, 0)
        # photos
        b.pack_start(ui.label("Condition photos", "dim"), False, False, 0)
        self.photos = Gtk.FlowBox(max_children_per_line=8, selection_mode=Gtk.SelectionMode.NONE,
                                  column_spacing=6, row_spacing=6)
        b.pack_start(self.photos, False, False, 0)
        b.pack_start(ui.hbox(ui.button("Grab new photos from my phone", self.grab_photos,
                                       tip="Take photos of the device with your phone (USB debugging on, plugged "
                                           "in), then press this"),
                             ui.button("Add photos…", self.add_photos),
                             ui.button("Open the job folder", self.open_folder)), False, False, 0)
        self._fill_photos()
        self.e["agreed"] = Gtk.CheckButton(label="Customer agreed to the drop-off terms",
                                           active=bool(j.get("agreed")))
        b.pack_start(self.e["agreed"], False, False, 0)
        b.pack_start(ui.hbox(ui.button("Print check-in sheet + claim ticket", self.print_checkin, "go")),
                     False, False, 0)
        return c

    def _job_folder(self):
        return jobs.job_dir(self.j) if self.j.get("id") else None

    def _fill_photos(self):
        for ch in self.photos.get_children():
            self.photos.remove(ch)
        d = self._job_folder()
        if not d:
            self.photos.add(ui.label("Save the job first (photos go into its folder).", "dim", "small"))
            self.photos.show_all()
            return
        folder = os.path.join(d, "photos")
        pics = sorted(f for f in su.listdir(folder) if f.lower().endswith((".jpg", ".jpeg", ".png")))
        for p in pics[:24]:
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(os.path.join(folder, p), 120, 90, True)
                self.photos.add(Gtk.Image.new_from_pixbuf(pb))
            except Exception:  # noqa: BLE001
                self.photos.add(ui.label(p, "dim", "small"))
        if not pics:
            self.photos.add(ui.label("No photos yet.", "dim", "small"))
        self.photos.show_all()

    def _ensure_saved(self):
        if not self.j.get("id"):
            if not self.save(quiet=True):
                return False
        return True

    def grab_photos(self):
        if not self._ensure_saved():
            return
        dev = next((d for d in adb.devices() if d["state"] == "device" and d.get("kind") == "phone"), None)
        if not dev:
            return self.status("Plug in your phone with USB debugging on.")
        since = dt.datetime.fromisoformat(self.j["created"]).timestamp() - 1800
        dest = os.path.join(self._job_folder(), "photos")
        os.makedirs(dest, exist_ok=True)
        serial = dev["serial"]

        def work():
            rc, out, _e = adb.sh(serial, "stat", "-c", "'%Y %n'", "/sdcard/DCIM/Camera/*", timeout=20)
            n = 0
            for line in out.splitlines():
                t, _sp, path = line.strip().partition(" ")
                if not t.isdigit() or int(t) < since or not path.lower().endswith((".jpg", ".jpeg", ".png", ".heic")):
                    continue
                if os.path.exists(os.path.join(dest, os.path.basename(path))):
                    continue
                r, _o, _e = su.run(["adb", "-s", serial, "pull", "-a", path, dest], timeout=120)
                n += r == 0
            return n
        self.status("Copying photos from your phone…")
        su.background(work, lambda n: (self.status(f"Copied {n} photo(s)." if isinstance(n, int) and n else
                                                   "No new photos since this job was checked in."),
                                       self._fill_photos()))

    def add_photos(self):
        if not self._ensure_saved():
            return
        d = Gtk.FileChooserDialog(title="Add photos", transient_for=self.app.win, action=Gtk.FileChooserAction.OPEN)
        d.set_select_multiple(True)
        flt = Gtk.FileFilter()
        flt.add_mime_type("image/*")
        d.add_filter(flt)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Add", Gtk.ResponseType.OK)
        files = d.get_filenames() if d.run() == Gtk.ResponseType.OK else []
        d.destroy()
        dest = os.path.join(self._job_folder(), "photos")
        os.makedirs(dest, exist_ok=True)
        for f in files:
            shutil.copy2(f, dest)
        self._fill_photos()

    def open_folder(self):
        if self._ensure_saved():
            os.makedirs(self._job_folder(), exist_ok=True)
            su.run(["xdg-open", self._job_folder()], timeout=3)

    # ------------------------------------------------------------ diagnosis & work
    def _diag_card(self):
        j = self.j
        c, b = ui.card("Diagnosis & work")
        for k, lab in (("diagnosis", "What I found"), ("work", "What I did")):
            tv, fr = textview(j.get(k), 70)
            self.e[k] = tv
            b.pack_start(ui.label(lab, "dim"), False, False, 0)
            b.pack_start(fr, False, False, 0)
        b.pack_start(ui.label("Diagnostics from the toolkit stick (run it at check-in, and again when you're done "
                              "for a before/after on the report)", "dim", wrap=True), False, False, 0)
        reps = [("", "None")]
        stick = None
        try:
            from pages.repairkit import ventoy_mount
            stick = ventoy_mount()[2]
        except Exception:  # noqa: BLE001
            pass
        for p in (j.get("diag_before"), j.get("diag_after")):
            if p and os.path.exists(p):
                reps.append((p, diag.label(p)))
        for _t, p, where in diag.find_reports(stick, 20):
            if p not in dict(reps):
                reps.append((p, diag.label(p) + ("  (on the stick)" if where == "stick" else "")))
        self.e["diag_before"] = ui.combo(reps, j.get("diag_before") or "",
                                         lambda v: self._diag_changed("diag_before", v))
        self.e["diag_after"] = ui.combo(reps, j.get("diag_after") or "",
                                        lambda v: self._diag_changed("diag_after", v))
        b.pack_start(ui.setting_row("Before", self.e["diag_before"]), False, False, 0)
        b.pack_start(ui.setting_row("After", self.e["diag_after"]), False, False, 0)
        self.diag_l = ui.label("", "dim", "small", wrap=True)
        b.pack_start(self.diag_l, False, False, 0)
        self._diag_summary()
        return c

    def _diag_changed(self, which, path):
        if self._loading:
            return
        self.diag[which] = self._keep_report(path, self.j) if self.j.get("id") else path
        r = diag.load(self.diag["diag_before"]) or {}
        if diag.bitlocker_on(r) and self.e["encryption"].get_active_id() in ("", "none"):
            self.e["encryption"].set_active_id("no_key")
            self.status("The diagnostics say BitLocker is on. Marked as 'no recovery key' until you confirm the "
                        "customer has it.")
        if r.get("findings") and not tv_text(self.e["diagnosis"]):
            self.e["diagnosis"].get_buffer().set_text("\n".join(r["findings"]))
        if not self.e["device"].get_text().strip() and r:
            self.e["device"].set_text(diag.pc_name(r.get("machine", {})))
        self._diag_summary()
        self._update_banner()

    @staticmethod
    def _keep_report(path, j):
        """A copy of the report in the job's folder (or where it is now, if copying didn't work)."""
        folder = jobs.job_dir(j)
        if not path or path.startswith(folder + os.sep):
            return path
        try:
            return diag.keep(path, folder)
        except OSError:
            return path

    def _diag_summary(self):
        before = diag.load(self.diag["diag_before"])
        after = diag.load(self.diag["diag_after"])
        if before and after:
            head = diag.headline(before, after)
            rows = diag.compare(before, after)
            txt = (head + "\n" if head else "") + "\n".join(f"{lab}: {x} → {y}" for lab, x, y, v in rows
                                                              if v != "same")
            self.diag_l.set_text(txt or "Before and after look the same.")
        elif before:
            self.diag_l.set_text(f"{len(before.get('findings') or [])} finding(s) at check-in. Run it again when "
                                 "you're done for a before/after.")
        else:
            self.diag_l.set_text("")

    # ------------------------------------------------------------ quote & bill
    def _bill_card(self):
        j = self.j
        c, b = ui.card("Quote & bill")
        self.items = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.pack_start(self.items, False, False, 0)
        for it in j.get("items") or []:
            self._item_row(it.get("description", ""), it.get("qty", 1), it.get("price", 0), it.get("kind", "labor"))
        row = Gtk.Box(spacing=8)
        plist = jobs.prices()
        self.price_pick = ui.combo([(str(i), f"{n}  (${float(p):g})" if p else n) for i, (n, p, _k) in enumerate(plist)],
                                   "0" if plist else None)
        row.pack_start(ui.button("+ From price list", lambda: self._add_price(plist)), False, False, 0)
        row.pack_start(self.price_pick, False, False, 0)
        row.pack_start(ui.button("+ Custom line", lambda: (self._item_row("", 1, 0, "labor"), self._update_bill())),
                       False, False, 0)
        b.pack_start(row, False, False, 0)
        row = Gtk.Box(spacing=10)
        self.e["house_call"] = Gtk.CheckButton(label="House call", active=bool(j.get("house_call")))
        self.e["house_call"].connect("toggled", lambda *_: self._update_bill())
        row.pack_start(self.e["house_call"], False, False, 0)
        row.pack_start(ui.label("minutes away"), False, False, 0)
        self.e["minutes_away"] = ui.spin(float(j.get("minutes_away") or 0), 0, 240, 1, lambda v: self._update_bill())
        row.pack_start(self.e["minutes_away"], False, False, 0)
        b.pack_start(row, False, False, 0)
        self.bill_l = ui.label("", wrap=True)
        b.pack_start(self.bill_l, False, False, 0)
        self.total_l = ui.label("", "h")
        b.pack_start(self.total_l, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.e["paid"] = Gtk.CheckButton(label="Paid", active=bool(j.get("paid")))
        row.pack_start(self.e["paid"], False, False, 0)
        self.e["method"] = ui.combo([("", "How?")] + [(m, m) for m in jobs.METHODS], j.get("method") or "")
        row.pack_start(self.e["method"], False, False, 0)
        b.pack_start(row, False, False, 0)
        if j.get("transfer"):
            try:
                t = json.loads(j["transfer"])
                b.pack_start(ui.label(f"📁 Data transfer attached: {t.get('files', 0):,} files, "
                                      f"{su.human(t.get('bytes', 0))}, verified.", "ok", "small"), False, False, 0)
            except ValueError:
                pass
        self.e["wipe"] = ui.combo([("", "No wipe certificate")] + [(r["_path"], wipecert.label(r))
                                                                   for r in wipecert.load_all()[:15]],
                                  j.get("wipe") or "")
        b.pack_start(ui.setting_row("Data destruction", self.e["wipe"],
                                    "Wiped one of their drives on the Drives page? Attach its certificate."),
                     False, False, 0)
        b.pack_start(ui.hbox(ui.button("Print quote", self.print_quote),
                             ui.button("Print job report / receipt", self.print_invoice, "go")), False, False, 0)
        return c

    def _item_row(self, desc, qty, price, kind):
        row = Gtk.Box(spacing=8)
        e = Gtk.Entry(text=desc, hexpand=True, placeholder_text="What (labor, SSD, RAM…)")
        q = ui.spin(float(qty or 1), 0.25, 99, 1, digits=2)
        p = ui.spin(float(price or 0), 0, 99999, 5, digits=2)
        k = ui.combo([("labor", "Labor"), ("part", "Part")], kind)
        for w in (q, p):
            w.connect("value-changed", lambda *_: self._update_bill())
        e.connect("changed", lambda *_: self._update_bill())
        row.pack_start(e, True, True, 0)
        row.pack_start(ui.label("×"), False, False, 0)
        row.pack_start(q, False, False, 0)
        row.pack_start(ui.label("$"), False, False, 0)
        row.pack_start(p, False, False, 0)
        row.pack_start(k, False, False, 0)
        row.pack_start(ui.button("✕", lambda: (self.items.remove(row), self._update_bill())), False, False, 0)
        row.item = (e, q, p, k)
        self.items.pack_start(row, False, False, 0)
        row.show_all()

    def _add_price(self, plist):
        i = self.price_pick.get_active_id()
        if i is None:
            return self.status("Pick something from the price list first (or set your prices below the job list).")
        n, p, k = plist[int(i)]
        self._item_row(n, 1, p, k)
        self._update_bill()

    def _items(self):
        return [{"description": r.item[0].get_text().strip(), "qty": r.item[1].get_value(),
                 "price": r.item[2].get_value(), "kind": r.item[3].get_active_id() or "labor"}
                for r in self.items.get_children()]

    def _update_bill(self):
        if self._loading or not hasattr(self, "bill_l"):
            return
        tmp = dict(self.j, items=self._items(), house_call=int(self.e["house_call"].get_active()),
                   minutes_away=int(self.e["minutes_away"].get_value()),
                   status=self.e["status"].get_active_id())
        if tmp["items"]:
            tmp.pop("legacy_total", None)
        lines, _sub, total, why = jobs.charges(tmp)
        hc = [f"House call: {'$' + format(a, ',.2f') if a else 'free'}" + (f" ({n})" if n else "")
              for t, a, n in lines if t == "House call"]
        self.bill_l.set_text(why or (hc[0] if hc else ""))
        self.total_l.set_text(f"Total ${total:,.2f}")

    # ------------------------------------------------------------ history
    def _history_card(self):
        j = self.j
        c, b = ui.card("History")
        if j.get("id"):
            for ev in j.get("events") or []:
                b.pack_start(ui.label(f"{ev['at'][:16].replace('T', ' ')}  {ev['what']}", "dim", "small"),
                             False, False, 0)
            left = jobs.warranty_left(j)
            if left is not None:
                b.pack_start(ui.label(f"🛡 Guarantee until {j['warranty_until']}" +
                                      (f" ({left} days left)" if left >= 0 else " (ended)"), "ok" if left >= 0
                                      else "dim"), False, False, 0)
            b.pack_start(ui.hbox(ui.button("Delete this job…", self.delete)), False, False, 0)
        else:
            b.pack_start(ui.label("New job: it gets its number when you save.", "dim"), False, False, 0)
        return c

    # ------------------------------------------------------------ banner, status, save
    def _unclear(self):
        """What the 'before' report says about BitLocker, if it has no clear answer."""
        r = diag.load(self.diag["diag_before"])
        return diag.bitlocker_warning(r) if r else ""

    def _update_banner(self):
        enc = self.e["encryption"].get_active_id() if "encryption" in self.e else self.j.get("encryption")
        msgs = []
        if enc == "no_key":
            msgs.append("🔒 BitLocker is on and there's no recovery key. Don't swap the drive, reset the BIOS/TPM, "
                        "update the BIOS or reinstall Windows until the customer finds it (aka.ms/myrecoverykey, "
                        "signed in with their Microsoft account).")
        elif enc == "" and self._unclear():
            msgs.append(f"🔒 {self._unclear()} It's in Settings → Privacy & security → Device encryption, or 'Manage "
                        "BitLocker'. Then pick what you found under Drive encryption.")
        elif enc == "" and self.j.get("id"):
            msgs.append("BitLocker not checked yet: run the diagnostics stick (or check Settings → Privacy & "
                        "security → Device encryption) before you touch drives or the BIOS.")
        self.banner.set_text("\n".join(msgs))
        self.banner.set_visible(bool(msgs))

    def _status_changed(self, v):
        if self._loading:
            return
        self._update_bill()
        if self.j.get("id"):
            if self.save(quiet=True) and v in ("done", "declined"):
                self.status("Picked up." + (f" Guarantee runs until {self.j.get('warranty_until')}."
                                            if self.j.get("warranty_until") else ""))

    def _form(self):
        """Everything as it's filled in right now."""
        f = {k: self.e[k].get_text().strip() for k in ("cu_name", "cu_phone", "cu_email", "device", "serial")}
        f.update({k: tv_text(self.e[k]) for k in ("problem", "condition", "diagnosis", "work")})
        f.update({k: self.e[k].get_active_id() or "" for k in ("access", "encryption", "status", "method", "wipe")})
        f.update({k: int(self.e[k].get_active()) for k in ("agreed", "paid", "house_call")})
        f.update(self.diag)
        f["customer"] = self.e["customer"].get_active_id() or "new"
        f["accessories"] = ", ".join(a for a, cb in self.acc.items() if cb.get_active())
        f["minutes_away"] = int(self.e["minutes_away"].get_value())
        f["items"] = [i for i in self._items() if i["description"] or i["price"]]
        f["comeback_of"] = (self.comeback_chk.prev_id if self.comeback_box.get_visible()
                            and self.comeback_chk.get_active() else None)
        return f

    def _changes(self):
        """Only what you changed since it was opened or saved. The rest isn't ours to write: a report or a list of
        moved files may have been added to the job in the meantime."""
        return {k: v for k, v in self._form().items() if v != self.before[k]}

    def _new_customer(self, f):
        """Save the customer typed in and pick them in the list, so the next save doesn't make them again."""
        name = f["cu_name"] or f["cu_phone"] or f["cu_email"]
        if not name:
            return None
        cid = jobs.save_customer({"name": name, "phone": f["cu_phone"], "email": f["cu_email"]})
        self.e["customer"].append(str(cid), name)
        self.e["customer"].set_active_id(str(cid))
        for k in ("cu_name", "cu_phone", "cu_email"):
            self.e[k].set_text("")
        return cid

    def save(self, quiet=False):
        """False: not saved (and the status line says why)."""
        try:
            return self._save(quiet)
        except (sqlite3.Error, OSError) as e:
            self.status(f"Couldn't save this job, so it stays open: {e}")
            return False

    def _save(self, quiet):
        new = not self.j.get("id")
        form, changes = self._form(), self._changes()
        if new and not changes and form["customer"] == "new":
            self.status("Nothing to save yet. Fill in the device or the customer first.")
            return False
        vals = {k: v for k, v in (form if new else changes).items() if k in jobs.JOB_FIELDS or k == "items"}
        if form["customer"] == "new":
            cid = self._new_customer(form)
            if cid:
                vals["customer_id"] = cid
        elif new or "customer" in changes:
            vals["customer_id"] = int(form["customer"])
        if new:
            self.j = jobs.job(jobs.save_job(dict(self.j, **vals)))
            kept = {k: self._keep_report(p, self.j) for k, p in self.diag.items() if p}
            if kept:
                self.j = jobs.change_job(self.j["id"], kept)
            self._build_editor()
        else:
            now = jobs.job(self.j["id"]) or self.j
            if (vals.get("encryption") in ("", "none") and now["encryption"] == "no_key"
                    and self.j.get("encryption") != "no_key"):
                del vals["encryption"]  # a report attached in the meantime found BitLocker: that warning stays
                self.e["encryption"].set_active_id("no_key")
            self.j = jobs.change_job(self.j["id"], vals) or jobs.job(jobs.save_job(dict(self.j, **vals)))
            self.title_l.set_text(self._title())
            self.before = self._form()
        if not quiet or new:
            self.status(f"Saved {jobs.number(self.j['id'])}." + (
                " It has no customer name yet, so add one when you know it." if not self.j.get("customer") else
                " Print the check-in sheet for their claim ticket." if new else ""))
        return True

    def delete(self):
        if not ui.confirm(self.app.win, f"Delete {jobs.number(self.j['id'])}?", "The job and its bill are removed "
                          "from the list. Its folder (photos, papers) stays on disk.", ok="Delete", danger=True):
            return
        jobs.delete_job(self.j["id"])
        self.j = None
        self.stack.set_visible_child_name("board")
        self.fill_board()

    # ------------------------------------------------------------ papers
    def _ready_to_print(self):
        if not self.save(quiet=True):
            return False
        if not self.j.get("customer"):
            self.status("The job is saved, but this paper needs a name: type or pick the customer first.")
            return False
        return True

    def print_checkin(self):
        if self._ready_to_print():
            if not self.j.get("agreed"):
                self.status("Heads up: 'Customer agreed to the drop-off terms' isn't ticked.")
            open_doc(jobs.checkin_sheet(self.j))

    def print_quote(self):
        if not self._ready_to_print():
            return
        if self.j["status"] in ("checked_in", "diagnosing"):
            self.e["status"].set_active_id("quoted")
        open_doc(jobs.quote(self.j))

    def print_invoice(self):
        if not self._ready_to_print():
            return
        j = self.j
        _l, _s, total, _w = jobs.charges(j)
        path = jobs.invoice(j)
        if not any(ev["what"].startswith("Job report printed") for ev in j.get("events") or []):
            jobs.append_csv(j, total)
            jobs.log(j["id"], f"Job report printed (${total:,.2f})")
        open_doc(path)

    def shown(self):
        super().shown()
        if self.stack.get_visible_child_name() == "editor" and self.j and self.j.get("id"):
            self._catch_up()
            self._fill_photos()

    def shutdown(self):
        self._keep()
