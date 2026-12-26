"""Repair jobs: customers, devices on the bench, quotes, invoices, the 30-day guarantee, and the papers
you print (check-in sheet with claim ticket, quote, invoice). Everything stays on this PC in
<repair folder>/jobs.db; each job also gets a folder for its photos, diagnostics and documents."""
import csv
import datetime as dt
import html
import json
import os
import re
import sqlite3
import threading

import sysutil as su

STATUSES = [("checked_in", "Checked in"), ("diagnosing", "Diagnosing"), ("quoted", "Waiting on approval"),
            ("parts", "Waiting on parts"), ("repairing", "Repairing"), ("ready", "Ready for pickup"),
            ("done", "Picked up"), ("declined", "Declined (picked up)"), ("cancelled", "Cancelled")]
STATUS = dict(STATUSES)
OPEN = [s for s, _l in STATUSES if s not in ("done", "declined", "cancelled")]
ACCESS = [("", "Not needed"), ("in_person", "Customer gave it in person (not written down)"),
          ("signs_in", "Customer signs in themselves"), ("pm", "Saved in my password manager")]
ENCRYPTION = [("", "Not checked yet"), ("none", "Not encrypted"),
              ("key_ok", "BitLocker on: recovery key confirmed with the customer"),
              ("no_key", "BitLocker on: NO recovery key (don't touch the drive/BIOS/TPM)")]
ACCESSORIES = ["Charger", "Bag/case", "Mouse", "Keyboard", "Cables", "Drive/USB", "Box"]
METHODS = ["Cash", "Zelle", "Venmo", "Cash App", "Card", "Check", "Other"]

RULES_DEFAULT = {"house_call": 0, "waive_minutes": 0, "waive_over": 0, "fee_if_declined": True,
                 "warranty_days": 30, "job_prefix": "J"}
TERMS_DEFAULT = ("Please back up anything important before drop-off; I take care with your data but can't be "
                 "responsible for data that was already damaged or that isn't backed up. Diagnosis is done "
                 "before any paid work, and nothing is charged without your OK on a quote. Parts ordered for "
                 "you may need to be paid up front. Devices not picked up within 60 days of being ready may be "
                 "recycled.")
PRICE_DEFAULT = [["Diagnosis", 0, "labor"], ["Virus & malware removal", 0, "labor"],
                 ["Windows reinstall & setup", 0, "labor"], ["Tune-up", 0, "labor"],
                 ["Data recovery", 0, "labor"], ["Data transfer to new PC", 0, "labor"],
                 ["Hardware install (labor)", 0, "labor"], ["SSD", 0, "part"], ["RAM", 0, "part"]]

_lock = threading.RLock()


# ------------------------------------------------------------------ settings
def rules():
    r = dict(RULES_DEFAULT)
    b = su.conf_get("business", {}) or {}
    r.update({k: b[k] for k in RULES_DEFAULT if k in b})
    return r


def prices():
    return su.conf_get("price_list") or PRICE_DEFAULT


def terms():
    return (su.conf_get("business", {}) or {}).get("terms") or TERMS_DEFAULT


def biz():
    b = {"name": "", "logo": "", "technician": "", "phone": "", "email": "", "area": "",
         "warranty": "All repairs carry a 30-day guarantee.", "house_call": 0}
    b.update(su.conf_get("business", {}) or {})
    b["name"] = b["name"] or "Computer Repair"
    return b


# ------------------------------------------------------------------ database
def db_path():
    return su.repair_dir("jobs.db")


def connect():
    os.makedirs(os.path.dirname(db_path()), exist_ok=True)
    c = sqlite3.connect(db_path(), timeout=10)
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT DEFAULT '',
        email TEXT DEFAULT '', address TEXT DEFAULT '', notes TEXT DEFAULT '', created TEXT);
    CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, customer_id INTEGER, device TEXT DEFAULT '',
        serial TEXT DEFAULT '', problem TEXT DEFAULT '', condition TEXT DEFAULT '', accessories TEXT DEFAULT '',
        access TEXT DEFAULT '', encryption TEXT DEFAULT '', status TEXT DEFAULT 'checked_in',
        house_call INTEGER DEFAULT 0, minutes_away INTEGER DEFAULT 0, diagnosis TEXT DEFAULT '',
        work TEXT DEFAULT '', notes TEXT DEFAULT '', agreed INTEGER DEFAULT 0, paid INTEGER DEFAULT 0,
        method TEXT DEFAULT '', created TEXT, quoted_at TEXT, approved_at TEXT, ready_at TEXT,
        picked_up_at TEXT, warranty_until TEXT, comeback_of INTEGER, diag_before TEXT DEFAULT '',
        diag_after TEXT DEFAULT '', transfer TEXT DEFAULT '', wipe TEXT DEFAULT '', legacy_total REAL);
    CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, job_id INTEGER, pos INTEGER, description TEXT,
        qty REAL DEFAULT 1, price REAL DEFAULT 0, kind TEXT DEFAULT 'labor');
    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, job_id INTEGER, at TEXT, what TEXT);
    """)
    return c


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def number(job_id):
    return f"{rules()['job_prefix']}-{int(job_id):04d}"


def job_dir(job):
    jid = job["id"] if not isinstance(job, int) else job
    return su.repair_dir("Jobs", number(jid))


# --- customers
def customers(search=""):
    with _lock, connect() as c:
        q = "%" + search.strip() + "%"
        return [dict(r) for r in c.execute(
            "SELECT c.*, (SELECT COUNT(*) FROM jobs j WHERE j.customer_id=c.id) AS jobs, "
            "(SELECT MAX(created) FROM jobs j WHERE j.customer_id=c.id) AS last_job FROM customers c "
            "WHERE name LIKE ? OR phone LIKE ? OR email LIKE ? ORDER BY last_job DESC, name", (q, q, q))]


def customer(cid):
    with _lock, connect() as c:
        r = c.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone()
        return dict(r) if r else None


def save_customer(cu):
    fields = ("name", "phone", "email", "address", "notes")
    with _lock, connect() as c:
        if cu.get("id"):
            c.execute(f"UPDATE customers SET {', '.join(f + '=?' for f in fields)} WHERE id=?",
                      [cu.get(f, "") for f in fields] + [cu["id"]])
            return cu["id"]
        cur = c.execute(f"INSERT INTO customers({', '.join(fields)}, created) VALUES(?,?,?,?,?,?)",
                        [cu.get(f, "") for f in fields] + [now()])
        return cur.lastrowid


def delete_customer(cid):
    with _lock, connect() as c:
        if c.execute("SELECT COUNT(*) FROM jobs WHERE customer_id=?", (cid,)).fetchone()[0]:
            return False
        c.execute("DELETE FROM customers WHERE id=?", (cid,))
        return True


# --- jobs
JOB_FIELDS = ("customer_id", "device", "serial", "problem", "condition", "accessories", "access", "encryption",
              "status", "house_call", "minutes_away", "diagnosis", "work", "notes", "agreed", "paid", "method",
              "comeback_of", "diag_before", "diag_after", "transfer", "wipe")


def jobs(status=None, customer_id=None, search=""):
    sql = ("SELECT j.*, c.name AS customer, c.phone AS customer_phone FROM jobs j "
           "LEFT JOIN customers c ON c.id=j.customer_id WHERE 1=1")
    args = []
    if status == "open":
        sql += f" AND j.status IN ({','.join('?' * len(OPEN))})"
        args += OPEN
    elif status == "warranty":
        sql += " AND j.warranty_until >= ?"
        args.append(dt.date.today().isoformat())
    elif status == "unpaid":
        sql += " AND j.paid=0 AND j.status IN ('ready','done','declined')"
    elif status:
        sql += " AND j.status=?"
        args.append(status)
    if customer_id:
        sql += " AND j.customer_id=?"
        args.append(customer_id)
    if search.strip():
        q = "%" + search.strip() + "%"
        sql += " AND (c.name LIKE ? OR j.device LIKE ? OR j.serial LIKE ? OR j.problem LIKE ? OR CAST(j.id AS TEXT) LIKE ?)"
        args += [q, q, q, q, search.strip().lstrip(rules()["job_prefix"] + "-").lstrip("0") or "0"]
    sql += " ORDER BY j.id DESC"
    with _lock, connect() as c:
        return [dict(r) for r in c.execute(sql, args)]


def job(jid):
    with _lock, connect() as c:
        r = c.execute("SELECT j.*, c.name AS customer, c.phone AS customer_phone, c.email AS customer_email "
                      "FROM jobs j LEFT JOIN customers c ON c.id=j.customer_id WHERE j.id=?", (jid,)).fetchone()
        if not r:
            return None
        j = dict(r)
        j["items"] = [dict(i) for i in c.execute("SELECT * FROM items WHERE job_id=? ORDER BY pos", (jid,))]
        j["events"] = [dict(e) for e in c.execute("SELECT * FROM events WHERE job_id=? ORDER BY id", (jid,))]
        return j


def save_job(j):
    """Insert or update. Status changes stamp their dates and start the guarantee at pickup."""
    with _lock, connect() as c:
        old = c.execute("SELECT status FROM jobs WHERE id=?", (j["id"],)).fetchone() if j.get("id") else None
        blank = {"customer_id": None, "comeback_of": None, "status": "checked_in", "house_call": 0,
                 "minutes_away": 0, "agreed": 0, "paid": 0}
        vals = [j.get(f) if j.get(f) is not None else blank.get(f, "") for f in JOB_FIELDS]
        if old:
            c.execute(f"UPDATE jobs SET {', '.join(f + '=?' for f in JOB_FIELDS)} WHERE id=?", vals + [j["id"]])
            jid = j["id"]
        else:
            jid = c.execute(f"INSERT INTO jobs({', '.join(JOB_FIELDS)}, created) VALUES({','.join('?' * (len(JOB_FIELDS) + 1))})",
                            vals + [now()]).lastrowid
            c.execute("INSERT INTO events(job_id, at, what) VALUES(?,?,?)", (jid, now(), "Checked in"))
        if "items" in j:
            c.execute("DELETE FROM items WHERE job_id=?", (jid,))
            for i, it in enumerate(j["items"]):
                c.execute("INSERT INTO items(job_id,pos,description,qty,price,kind) VALUES(?,?,?,?,?,?)",
                          (jid, i, it.get("description", ""), it.get("qty", 1), it.get("price", 0),
                           it.get("kind", "labor")))
        new = j.get("status")
        if old and new and old["status"] != new:
            stamp = {"quoted": "quoted_at", "repairing": "approved_at", "parts": "approved_at", "ready": "ready_at"}
            if new in stamp:
                c.execute(f"UPDATE jobs SET {stamp[new]}=COALESCE({stamp[new]}, ?) WHERE id=?", (now(), jid))
            if new in ("done", "declined"):
                days = int(rules()["warranty_days"] or 0)
                until = (dt.date.today() + dt.timedelta(days=days)).isoformat() if new == "done" and days else None
                c.execute("UPDATE jobs SET picked_up_at=?, warranty_until=? WHERE id=?", (now(), until, jid))
            c.execute("INSERT INTO events(job_id, at, what) VALUES(?,?,?)", (jid, now(), STATUS.get(new, new)))
        return jid


def change_job(jid, changes):
    """Write only these fields and leave the rest as it is now (a job read earlier may be out of date).
    Returns the job, or None if it's gone."""
    with _lock:
        j = job(jid)
        if not j:
            return None
        if "items" not in changes:
            del j["items"]  # not touched, so not written again
        save_job(dict(j, **changes))
        return job(jid)


def log(jid, what):
    with _lock, connect() as c:
        c.execute("INSERT INTO events(job_id, at, what) VALUES(?,?,?)", (jid, now(), what))


def delete_job(jid):
    with _lock, connect() as c:
        c.execute("DELETE FROM items WHERE job_id=?", (jid,))
        c.execute("DELETE FROM events WHERE job_id=?", (jid,))
        c.execute("DELETE FROM jobs WHERE id=?", (jid,))


def under_warranty(customer_id, exclude=None, since=None):
    """This customer's earlier jobs still inside the guarantee (a new job from them may be a comeback).
    since: when the new job came in (only jobs picked up before that count)."""
    today = dt.date.today().isoformat()
    since = since or now()
    with _lock, connect() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM jobs WHERE customer_id=? AND warranty_until>=? AND id IS NOT ? AND picked_up_at<=? "
            "ORDER BY id DESC", (customer_id, today, exclude, since))]


def warranty_left(j):
    if not j.get("warranty_until"):
        return None
    try:
        return (dt.date.fromisoformat(j["warranty_until"]) - dt.date.today()).days
    except ValueError:
        return None


def days_in_shop(j):
    try:
        start = dt.datetime.fromisoformat(j["created"])
    except (TypeError, ValueError):
        return 0
    end = dt.datetime.fromisoformat(j["picked_up_at"]) if j.get("picked_up_at") else dt.datetime.now()
    return max(0, (end - start).days)


# ------------------------------------------------------------------ money
def charges(j, r=None):
    """The bill, with your house-call rules applied:
    (lines [(text, amount, note)], subtotal, total, explanation of the house call)."""
    r = r or rules()
    declined = j.get("status") == "declined"
    lines, sub = [], 0.0
    if j.get("legacy_total") is not None and not j.get("items"):
        return [("Job total (from the old jobs list)", j["legacy_total"], "")], j["legacy_total"], j["legacy_total"], ""
    for it in j.get("items") or []:
        amt = round(float(it.get("qty") or 1) * float(it.get("price") or 0), 2)
        q = float(it.get("qty") or 1)
        text = it.get("description") or "Item"
        if q != 1:
            text += f" × {q:g}"
        if declined:
            lines.append((text, 0.0, "declined"))
        else:
            lines.append((text, amt, ""))
            sub += amt
    why = ""
    fee = float(r.get("house_call") or 0)
    if j.get("house_call") and fee:
        if declined:
            if r.get("fee_if_declined", True):
                lines.append(("House call", fee, "repair declined"))
                why = "Repair declined, so the house call is charged."
            else:
                lines.append(("House call", 0.0, "waived"))
        elif r.get("waive_minutes") and 0 < int(j.get("minutes_away") or 0) < int(r["waive_minutes"]):
            lines.append(("House call", 0.0, f"waived: under {r['waive_minutes']} min away"))
            why = f"Free: under {r['waive_minutes']} minutes away."
        elif r.get("waive_over") and sub >= float(r["waive_over"]):
            lines.append(("House call", 0.0, f"waived: repair over ${float(r['waive_over']):g}"))
            why = f"Free: the repair is over ${float(r['waive_over']):g}."
        else:
            lines.append(("House call", fee, ""))
            if r.get("waive_over"):
                need = float(r["waive_over"]) - sub
                why = f"${fee:g} house call (free if the repair reaches ${float(r['waive_over']):g}: ${need:,.2f} more)."
    total = round(sum(a for _t, a, _n in lines), 2)
    return lines, round(sub, 2), total, why


# ------------------------------------------------------------------ importing the old jobs.csv
def import_legacy():
    """Bring jobs from the old one-line-per-report jobs.csv in (once)."""
    path = su.repair_dir("jobs.csv")
    if su.conf_get("jobs_csv_imported") or not os.path.exists(path):
        return 0
    n = 0
    try:
        with open(path, newline="") as f, _lock, connect() as c:
            for row in csv.DictReader(f):
                name = (row.get("client") or "").strip()
                if not name:
                    continue
                cu = c.execute("SELECT id FROM customers WHERE name=?", (name,)).fetchone()
                cid = cu[0] if cu else c.execute("INSERT INTO customers(name, created) VALUES(?,?)",
                                                 (name, now())).lastrowid
                when = (row.get("date") or dt.date.today().isoformat()) + "T12:00:00"
                try:
                    total = float(row.get("total") or 0)
                except ValueError:
                    total = 0.0
                c.execute("INSERT INTO jobs(customer_id, device, status, paid, method, created, picked_up_at, notes, "
                          "legacy_total) VALUES(?,?,?,?,?,?,?,?,?)",
                          (cid, row.get("device", ""), "done", 1 if row.get("paid") == "yes" else 0,
                           row.get("method", ""), when, when, f"Imported from jobs.csv (report {row.get('report', '')})",
                           total))
                n += 1
    except (OSError, csv.Error):
        return 0
    su.conf_set("jobs_csv_imported", True)
    return n


def append_csv(j, total):
    """Keep jobs.csv going too (handy in a spreadsheet)."""
    path = su.repair_dir("jobs.csv")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "report", "client", "device", "total", "paid", "method"])
        w.writerow([dt.date.today().isoformat(), number(j["id"]), j.get("customer") or "", j.get("device") or "",
                    f"{total:.2f}", "yes" if j.get("paid") else "no", j.get("method") or ""])


# ------------------------------------------------------------------ printed papers
CSS = """
 body{font-family:Poppins,"Segoe UI",Roboto,sans-serif;color:#15131a;max-width:760px;margin:32px auto;padding:0 24px}
 .logo{font-size:42px;font-weight:800;letter-spacing:1px;margin:0} .logo span{color:#7b5cff}
 .tag{color:#08a7c2;font-weight:600;margin:0 0 18px}
 .bar{height:4px;background:linear-gradient(90deg,#7b5cff,#00d8f0);border-radius:2px;margin:10px 0 22px}
 .meta{display:flex;justify-content:space-between;font-size:14px;color:#555}
 h2{font-size:15px;text-transform:uppercase;letter-spacing:1.5px;color:#7b5cff;margin:26px 0 8px}
 table{width:100%;border-collapse:collapse;font-size:15px} td{padding:7px 4px;border-bottom:1px solid #e6e3ee}
 .r{text-align:right} .tot td{font-weight:800;font-size:18px;border-bottom:none;border-top:2px solid #15131a}
 .hd td{font-size:12px;color:#777;text-transform:uppercase;letter-spacing:1px}
 .note{color:#777;font-size:13px} .better{color:#13a36b;font-weight:700} .worse{color:#d63c43;font-weight:700}
 .headline{font-size:18px;font-weight:700;color:#13a36b;margin:6px 0 0}
 .stamp{display:inline-block;padding:4px 12px;border:2px solid;border-radius:6px;font-weight:800;letter-spacing:1px;
   transform:rotate(-4deg)}
 .warn{border:2px solid #d63c43;color:#d63c43;padding:8px 12px;border-radius:6px;font-weight:700}
 .sign{display:flex;gap:30px;margin-top:40px} .sign div{flex:1;border-top:1px solid #15131a;padding-top:4px;font-size:12px;color:#555}
 .ticket{margin-top:36px;border-top:2px dashed #999;padding-top:18px;display:flex;gap:20px;align-items:center}
 .ticket .num{font-size:34px;font-weight:800;letter-spacing:2px} .photos img{width:31%;margin:1%;border-radius:6px}
 .foot{margin-top:34px;font-size:13px;color:#666;border-top:1px solid #e6e3ee;padding-top:12px}
 @media print{body{margin:0 auto} .noprint{display:none}}
"""


def _head(title, b, kind, j):
    from wipecert import logo_html
    e = html.escape
    day = dt.datetime.fromisoformat(j["created"]).strftime("%B %-d, %Y") if kind == "Check-in" and j.get("created") \
        else dt.date.today().strftime("%B %-d, %Y")
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{e(title)}</title><style>{CSS}</style></head>"
            f"<body><p class=noprint style='background:#f2efff;padding:8px 12px;border-radius:6px'>Print it, or "
            f"Print → Save as PDF to email it.</p>{logo_html(b)}<p class=tag>{e(b['name'])}</p><div class=bar></div>"
            f"<div class=meta><div><b>{e(kind)}</b> · Job {e(number(j['id']))}<br>{day}</div>"
            f"<div style='text-align:right'>{e(b['phone'])}<br>{e(b['email'])}<br>{e(b['area'])}</div></div>")


def _client(j):
    e = html.escape
    acc = ", ".join(a for a in (j.get("accessories") or "").split(",") if a.strip()) or "nothing else"
    return (f"<h2>Customer &amp; device</h2><p><b>{e(j.get('customer') or '')}</b>"
            f"{'<br>' + e(j['customer_phone']) if j.get('customer_phone') else ''}"
            f"<br>Device: {e(j.get('device') or '–')}{(' · serial ' + e(j['serial'])) if j.get('serial') else ''}"
            f"<br>Left with it: {e(acc)}</p>")


def _para(t):
    return "<br>".join(html.escape(x) for x in (t or "").splitlines()) or "–"


def _qr(text):
    rc, out, _e = su.run(["qrencode", "-t", "SVG", "-m", "1", "-o", "-", text], timeout=5)
    if rc != 0 or "<svg" not in out:
        return ""
    return re.sub(r"<\?xml.*?\?>", "", out).replace("<svg ", "<svg width='96' height='96' ", 1)


def _photos(j):
    d = job_dir(j)
    pics = sorted(f for f in su.listdir(os.path.join(d, "photos")) if f.lower().endswith((".jpg", ".jpeg", ".png")))
    if not pics:
        return ""
    imgs = "".join(f"<img src='photos/{html.escape(p)}'>" for p in pics[:9])
    return f"<h2>Condition photos</h2><div class=photos>{imgs}</div>"


def _write(j, name, doc):
    d = job_dir(j)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, name)
    with open(path, "w") as f:
        f.write(doc)
    return path


def checkin_sheet(j):
    """Check-in sheet (what came in, its condition, the terms, signatures) + a claim ticket to tear off."""
    e, b = html.escape, biz()
    enc = dict(ENCRYPTION).get(j.get("encryption") or "", "")
    warn = ""
    if j.get("encryption") == "no_key":
        warn = ("<p class=warn>This computer's drive is encrypted (BitLocker) and there is no recovery key. If "
                "Windows asks for the key after a repair, the data can't be recovered without it.</p>")
    acc = dict(ACCESS).get(j.get("access") or "", "")
    doc = _head(f"Check-in {number(j['id'])}", b, "Check-in", j) + _client(j) + f"""
<h2>What's wrong</h2><p>{_para(j.get('problem'))}</p>
<h2>Condition when dropped off</h2><p>{_para(j.get('condition'))}</p>{_photos(j)}
<h2>Access &amp; encryption</h2><p>Sign-in: {e(acc or 'not needed')}<br>Drive encryption: {e(enc or 'not checked yet')}</p>{warn}
<h2>Drop-off terms</h2><p class=note>{e(terms())}</p>
<div class=sign><div>Customer signature</div><div>Date</div><div>{e(b.get('technician') or 'Technician')}</div></div>
<div class=ticket>{_qr(f"{b['name']} job {number(j['id'])} {b.get('phone', '')}")}<div>
<div class=note>CLAIM TICKET · keep this to pick up your device</div><div class=num>{e(number(j['id']))}</div>
<div>{e(j.get('customer') or '')} · {e(j.get('device') or '')}</div>
<div class=note>{e(b['name'])} · {e(b['phone'])}</div></div></div></body></html>"""
    return _write(j, "check-in.html", doc)


def _bill_table(j):
    lines, sub, total, why = charges(j)
    rows = "".join(f"<tr><td>{html.escape(t)}{(' <span class=note>(' + html.escape(n) + ')</span>') if n else ''}"
                   f"</td><td class=r>{'$' + format(a, ',.2f') if a or not n else 'free'}</td></tr>" for t, a, n in lines)
    return rows, total, why


def quote(j):
    e, b = html.escape, biz()
    rows, total, why = _bill_table(j)
    doc = _head(f"Quote {number(j['id'])}", b, "Quote", j) + _client(j) + f"""
<h2>What I found</h2><p>{_para(j.get('diagnosis'))}</p>
<h2>What I recommend</h2><table>{rows}<tr class=tot><td>Estimate</td><td class=r>${total:,.2f}</td></tr></table>
<p class=note>{e(why)}{' ' if why else ''}Nothing is charged until you approve. Parts prices can change before they're ordered.</p>
<div class=sign><div>Approved by (customer)</div><div>Date</div></div></body></html>"""
    return _write(j, "quote.html", doc)


def invoice(j):
    """The job report / receipt: what was found and done, diagnostics, before & after, data moved,
    drive wipes, the bill, and the guarantee."""
    import diag
    import wipecert
    e, b = html.escape, biz()
    rows, total, why = _bill_table(j)
    before = diag.load(j["diag_before"]) if j.get("diag_before") else None
    after = diag.load(j["diag_after"]) if j.get("diag_after") else None
    head = diag.headline(before, after) if before and after else ""
    dblock = diag.section_html(after or before) if (after or before) else ""
    cblock = diag.compare_html(before, after) if before and after else ""
    tblock = ""
    if j.get("transfer"):
        try:
            t = json.loads(j["transfer"])
            tblock = (f"<h2>Data moved</h2><p>{t.get('files', 0):,} files ({e(su.human(t.get('bytes', 0)))}) copied "
                      f"to {e(t.get('to', 'the new drive'))}, every file checked against the original"
                      + (f"; {t['bad']} didn't match and were copied again" if t.get("bad") else "")
                      + ". The full list is saved with the job.</p>")
        except ValueError:
            pass
    wblock = ""
    if j.get("wipe"):
        try:
            with open(j["wipe"]) as f:
                w = json.load(f)
            wd = w.get("device", {})
            wblock = ("<h2>Data destruction</h2><p><b>" + e(f"{wd.get('vendor', '')} {wd.get('model', '')}".strip())
                      + f"</b>, serial {e(wd.get('serial') or '–')}, {e(su.human(wd.get('size', 0)))}: "
                      + e(wipecert.method_text(w)) + " " + e(wipecert.verify_text(w))
                      + f" Certificate <b>{e(w.get('certificate', ''))}</b>.</p>")
            wipecert.write_certificate(j["wipe"], b)
        except (OSError, ValueError):
            pass
    paid = bool(j.get("paid"))
    color = "#13a36b" if paid else "#d63c43"
    guarantee = e(b["warranty"])
    if j.get("warranty_until"):
        guarantee += f" This job is covered until {e(dt.date.fromisoformat(j['warranty_until']).strftime('%B %-d, %Y'))}."
    elif j.get("status") not in ("declined", "cancelled") and rules()["warranty_days"]:
        guarantee += f" Covered for {rules()['warranty_days']} days from pickup."
    doc = _head(f"{b['name']} – {j.get('customer') or ''} – {number(j['id'])}", b, "Job report", j) + \
        (f"<p class=headline>{e(head)}</p>" if head else "") + _client(j) + f"""
<h2>Reported problem</h2><p>{_para(j.get('problem'))}</p>
<h2>What I found</h2><p>{_para(j.get('diagnosis'))}</p>
<h2>What I did</h2><p>{_para(j.get('work'))}</p>
{cblock}{dblock}{tblock}{wblock}
<h2>Charges</h2><table>{rows}<tr class=tot><td>Total</td><td class=r>${total:,.2f}</td></tr></table>
{('<p class=note>' + e(why) + '</p>') if why else ''}
<p style="margin-top:14px"><span class=stamp style="border-color:{color};color:{color}">{"PAID" if paid else "BALANCE DUE"}</span>
{(' &nbsp;via ' + e(j['method'])) if paid and j.get('method') else ''}</p>
<div class=foot>{guarantee}<br>Thanks for choosing {e(b['name'])}!</div></body></html>"""
    return _write(j, "invoice.html", doc)
