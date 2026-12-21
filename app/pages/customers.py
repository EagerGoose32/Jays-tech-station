"""Repair kit → Customers: who you've worked for, how to reach them, their devices and past jobs
(with what's still under guarantee). Stored only on this PC."""
from gi.repository import Gtk

import jobs
import ui


class CustomersPage(ui.Page):
    id = "customers"
    title = "Customers"
    icon = "system-users"

    def __init__(self, app):
        super().__init__(app)
        self.cur = None
        self.header("Customers", "Everyone you've fixed something for, their jobs, and what's still under "
                                 "guarantee. Stored only on this PC.")
        bar = Gtk.Box(spacing=8)
        self.search = Gtk.SearchEntry(placeholder_text="Find by name, phone or email")
        self.search.connect("search-changed", lambda *_: self.refresh())
        bar.pack_start(self.search, True, True, 0)
        bar.pack_start(ui.button("+ New customer", lambda: self.edit(None)), False, False, 0)
        self.body.pack_start(bar, False, False, 0)
        c, self.list_box = ui.card()
        self.body.pack_start(c, False, False, 0)
        self.detail, self.detail_box = ui.card()
        ui.hideable(self.detail)
        self.body.pack_start(self.detail, False, False, 0)

    def refresh(self):
        rows = jobs.customers(self.search.get_text())
        for ch in self.list_box.get_children():
            self.list_box.remove(ch)
        for cu in rows[:300]:
            sub = " · ".join(x for x in (cu["phone"], cu["email"],
                                         f"{cu['jobs']} job{'s' if cu['jobs'] != 1 else ''}",
                                         f"last {cu['last_job'][:10]}" if cu.get("last_job") else "") if x)
            row = ui.hbox(ui.vbox(ui.label(cu["name"], "b"), ui.label(sub, "dim", "small"), gap=1), expand_first=True)
            row.pack_start(ui.button("Open", lambda i=cu["id"]: self.edit(i)), False, False, 0)
            self.list_box.pack_start(row, False, False, 0)
        if not rows:
            self.list_box.pack_start(ui.label("No customers yet. They're added when you check a device in on "
                                              "the Jobs page.", "dim", wrap=True), False, False, 0)
        self.list_box.show_all()

    def edit(self, cid):
        cu = jobs.customer(cid) if cid else {"id": None, "name": "", "phone": "", "email": "", "address": "",
                                              "notes": ""}
        self.cur = cu
        b = self.detail_box
        for ch in b.get_children():
            b.remove(ch)
        b.pack_start(ui.label(cu["name"] or "New customer", "h"), False, False, 0)
        g = Gtk.Grid(column_spacing=12, row_spacing=6)
        self.f = {}
        for i, (k, lab) in enumerate((("name", "Name"), ("phone", "Phone"), ("email", "Email"),
                                      ("address", "Address (for house calls)"), ("notes", "Notes"))):
            self.f[k] = Gtk.Entry(text=cu.get(k) or "", hexpand=True)
            g.attach(ui.label(lab, "dim"), 0, i, 1, 1)
            g.attach(self.f[k], 1, i, 1, 1)
        b.pack_start(g, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(ui.button("Save", self.save, "go"), False, False, 0)
        if cid:
            row.pack_start(ui.button("+ New job for them", lambda: self.new_job(cid)), False, False, 0)
            row.pack_start(ui.button("Delete…", self.delete), False, False, 0)
        row.pack_start(ui.button("Close", lambda: self.detail.set_visible(False)), False, False, 0)
        b.pack_start(row, False, False, 0)
        if cid:
            js = jobs.jobs(customer_id=cid)
            b.pack_start(ui.label("Jobs", "b"), False, False, 0)
            for j in js:
                _l, _s, total, _w = jobs.charges(jobs.job(j["id"]))
                left = jobs.warranty_left(j)
                bits = [jobs.STATUS.get(j["status"], j["status"]), (j.get("created") or "")[:10]]
                if total:
                    bits.append(f"${total:,.2f}" + ("" if j["paid"] else " unpaid"))
                if left is not None and left >= 0:
                    bits.append(f"🛡 {left} days of guarantee left")
                r = ui.hbox(ui.vbox(ui.label(f"{jobs.number(j['id'])} · {j.get('device') or ''}"),
                                    ui.label(" · ".join(bits), "dim", "small"), gap=0), expand_first=True)
                r.pack_start(ui.button("Open", lambda i=j["id"]: self.open_job(i)), False, False, 0)
                b.pack_start(r, False, False, 0)
            if not js:
                b.pack_start(ui.label("No jobs yet.", "dim"), False, False, 0)
        self.detail.set_visible(True)
        self.detail.show_all()
        self.f["name"].grab_focus()

    def save(self):
        if not self.f["name"].get_text().strip():
            return self.status("A customer needs a name.")
        cu = dict(self.cur, **{k: w.get_text().strip() for k, w in self.f.items()})
        cid = jobs.save_customer(cu)
        self.status(f"Saved {cu['name']}.")
        self.refresh()
        self.edit(cid)

    def delete(self):
        if not ui.confirm(self.app.win, f"Delete {self.cur['name']}?", "Only customers with no jobs can be deleted.",
                          ok="Delete", danger=True):
            return
        if jobs.delete_customer(self.cur["id"]):
            self.detail.set_visible(False)
            self.status("Deleted.")
            self.refresh()
        else:
            self.status("They have jobs on record, so they stay (delete the jobs first if you really mean it).")

    def _jobs_page(self):
        return next((p for p in self.app.pages if getattr(p, "id", "") == "jobs"), None)

    def open_job(self, jid):
        page = self._jobs_page()
        if page:
            self.app.open_page("jobs")
            page.open_job(jid)

    def new_job(self, cid):
        page = self._jobs_page()
        if page:
            self.app.open_page("jobs")
            page.open_job(None, customer_id=cid)
