"""Wipe records and printable 'data destroyed' certificates."""
import datetime as dt
import glob
import hashlib
import html
import json
import os
import re

import sysutil as su



def wipes_dir():
    return su.repair_dir("Wipes")


def logo_html(biz):
    """The big name at the top of reports and certificates. 'TECH|FIX' colors the part after the bar."""
    text = (biz.get("logo") or biz.get("name") or "Repair").strip()
    a, _bar, b = text.partition("|")
    return f"<p class=logo>{html.escape(a)}<span>{html.escape(b)}</span></p>"


def save(record, client=""):
    """Store the helper's WIPE-RECORD (plus who it was for) and return the json path."""
    os.makedirs(wipes_dir(), exist_ok=True)
    record = dict(record, client=client.strip())
    body = json.dumps(record, sort_keys=True)
    record["certificate"] = "WC-" + dt.date.today().strftime("%Y%m%d") + "-" + \
        hashlib.sha256(body.encode()).hexdigest()[:6].upper()
    serial = re.sub(r"[^A-Za-z0-9]", "", record["device"].get("serial") or "noserial")[-12:] or "noserial"
    path = os.path.join(wipes_dir(), f"{dt.date.today().isoformat()}_{serial}_{record['certificate'][-6:]}.json")
    with open(path, "w") as f:
        json.dump(record, f, indent=1)
    return path


def load_all():
    out = []
    for p in sorted(glob.glob(os.path.join(wipes_dir(), "*.json")), reverse=True):
        try:
            with open(p) as f:
                r = json.load(f)
            r["_path"] = p
            out.append(r)
        except (OSError, ValueError):
            pass
    return out


def label(r):
    d = r.get("device", {})
    return (f"{r.get('finished', '')[:10]}  {(d.get('vendor', '') + ' ' + d.get('model', '')).strip() or 'USB drive'}"
            f"  {su.human(d.get('size', 0))}  {r.get('client') or ''}").strip()


def method_text(r):
    passes = r.get("passes", [])
    pats = ", then ".join(f"{p['pattern']} ({p['byte']})" for p in passes)
    return f"Overwrite of every user-addressable sector, {len(passes)} pass{'es' if len(passes) > 1 else ''}: {pats}."


def verify_text(r):
    v = r.get("verify", {})
    mib = v.get("sample_bytes", 1 << 20) // (1 << 20)
    ok = not v.get("mismatched")
    return (f"After the drive's cache was flushed, {v.get('samples', 0)} samples of {mib} MiB each, including the "
            f"first and last MiB, were read straight back from the drive: "
            + ("every one held the final pattern." if ok else f"{v.get('mismatched')} did NOT match."))


def nist_text(r):
    if len(r.get("passes", [])) >= 2 and r.get("result") == "verified":
        return ("The method follows the overwrite technique NIST SP 800-88 describes for the <i>Clear</i> level "
                "on hard drives and USB removable media. ")
    return ""


def span(r):
    try:
        a = dt.datetime.fromisoformat(r["started"])
        b = dt.datetime.fromisoformat(r["finished"])
    except (KeyError, ValueError):
        return f"finished {r.get('finished', '')}"
    mins = max(1, round((b - a).total_seconds() / 60))
    took = f"{mins} min" if mins < 90 else f"{mins // 60} h {mins % 60} min"
    return f"from {a.strftime('%-I:%M %p')} to {b.strftime('%-I:%M %p')} ({took})"


def certificate_html(r, biz):
    e = html.escape
    d = r.get("device", {})
    ok = r.get("result") == "verified"
    when = r.get("finished", "")
    try:
        nice = dt.datetime.fromisoformat(when).strftime("%B %-d, %Y at %-I:%M %p")
    except ValueError:
        nice = when
    rows = [("Make / model", f"{d.get('vendor', '')} {d.get('model', '')}".strip() or "–"),
            ("Serial number", d.get("serial") or "–"),
            ("Capacity", f"{su.human(d.get('size', 0))} ({d.get('size', 0):,} bytes)"),
            ("Connection", d.get("bus") or "–"), ("Firmware", d.get("firmware") or "–")]
    drows = "".join(f"<tr><td>{e(k)}</td><td>{e(str(v))}</td></tr>" for k, v in rows)
    color = "#13a36b" if ok else "#d63c43"
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Data destruction certificate {e(r.get('certificate', ''))}</title><style>
 body{{font-family:Poppins,"Segoe UI",Roboto,sans-serif;color:#15131a;max-width:760px;margin:32px auto;padding:0 24px}}
 .logo{{font-size:42px;font-weight:800;letter-spacing:1px;margin:0}} .logo span{{color:#7b5cff}}
 .tag{{color:#08a7c2;font-weight:600;margin:0 0 18px}}
 .bar{{height:4px;background:linear-gradient(90deg,#7b5cff,#00d8f0);border-radius:2px;margin:10px 0 22px}}
 h1{{font-size:26px;margin:6px 0 2px}} .no{{color:#666;font-size:14px}}
 h2{{font-size:15px;text-transform:uppercase;letter-spacing:1.5px;color:#7b5cff;margin:24px 0 8px}}
 table{{width:100%;border-collapse:collapse;font-size:15px}} td{{padding:7px 4px;border-bottom:1px solid #e6e3ee}}
 td:first-child{{color:#555;width:38%}}
 .stamp{{display:inline-block;margin-top:8px;padding:6px 14px;border:3px solid {color};color:{color};border-radius:8px;
   font-weight:800;letter-spacing:2px;transform:rotate(-3deg)}}
 .sig{{display:flex;gap:40px;margin-top:40px}} .sig div{{flex:1;border-top:1px solid #15131a;padding-top:6px;font-size:13px;color:#555}}
 .fine{{margin-top:28px;font-size:12px;color:#666;border-top:1px solid #e6e3ee;padding-top:10px}}
 @media print{{.noprint{{display:none}} body{{margin:0 auto}}}}
</style></head><body>
<p class=noprint style="background:#f2efff;padding:8px 12px;border-radius:6px">Print it, or Print → Save as PDF to email it.</p>
{logo_html(biz)}<p class=tag>{e(biz['name'])} · {e(biz['phone'])} · {e(biz['email'])}</p>
<div class=bar></div>
<h1>Certificate of Data Destruction</h1>
<p class=no>Certificate {e(r.get('certificate', ''))} · {e(nice)}{(' · for ' + e(r['client'])) if r.get('client') else ''}</p>
<span class=stamp>{"DATA DESTROYED · VERIFIED" if ok else "VERIFICATION FAILED"}</span>
<h2>Drive</h2><table>{drows}</table>
<h2>Method</h2><p>{e(method_text(r))} Done with GNU dd writing directly to the drive, on {e(r.get('host', ''))},
{e(span(r))}.</p>
<h2>Verification</h2><p>{e(verify_text(r))}</p>
{('<p>Afterwards the drive was ' + e(r['after']) + ', so it is empty and ready to reuse.</p>') if r.get('after') else ''}
<div class=sig><div>Technician: {e(biz.get('technician') or '')}{', ' if biz.get('technician') else ''}{e(biz['name'])}</div><div>Date</div></div>
<div class=fine>{nist_text(r)}Overwriting reaches every sector the drive lets a computer address. Flash drives keep a
few spare blocks the controller hides; data that only ever sat in those can't be reached this way. For SSDs, NVMe
drives, or anything needing a higher level of assurance, use the drive's built-in secure erase or physical
destruction. This certificate records what was done to the drive identified above; it isn't legal advice or a
statement of compliance with any regulation.</div>
</body></html>"""


def write_certificate(record_path, biz):
    with open(record_path) as f:
        r = json.load(f)
    out = record_path[:-5] + ".html"
    with open(out, "w") as f:
        f.write(certificate_html(r, biz))
    return out
