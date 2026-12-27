"""Client diagnostics reports (made by the scripts on the toolkit stick): finding them, reading them,
turning them into report sections, and comparing a 'before' and 'after' run."""
import html
import json
import os

import sysutil as su


def diags_dir():
    return su.repair_dir("Diagnostics")


def kit_folder():
    """Folder name on the toolkit stick."""
    return su.conf_get("kit_folder") or "RepairKit"


def load(path):
    try:
        with open(path, encoding="utf-8-sig") as f:  # Windows PowerShell writes a BOM
            r = json.load(f)
        return r if str(r.get("tool", "")).endswith("-diag") else None
    except (OSError, ValueError, AttributeError):
        return None


def pc_name(m):
    maker, model = (m.get("maker") or "").strip(), (m.get("model") or "").strip()
    if maker.lower().split(" ")[0] and model.lower().startswith(maker.lower().split(" ")[0]):
        return model
    return f"{maker} {model}".strip()


def find_reports(stick_mount=None, limit=30):
    """[(mtime, path, where)] newest first, from the stick's reports folder and the saved copies."""
    reps, seen = [], set()
    folders = [(diags_dir(), "saved")]
    if stick_mount:
        folders.insert(0, (os.path.join(stick_mount, kit_folder(), "reports"), "stick"))
    for folder, where in folders:
        if os.path.isdir(folder):
            for f in os.listdir(folder):
                if f.endswith(".json") and f not in seen:
                    seen.add(f)
                    p = os.path.join(folder, f)
                    reps.append((os.path.getmtime(p), p, where))
    return sorted(reps, reverse=True)[:limit]


def label(path):
    r = load(path)
    if not r:
        return os.path.basename(path)
    when = (r.get("when") or "")[:16].replace("T", " ")
    n = len(r.get("findings") or [])
    return f"{pc_name(r.get('machine', {})) or 'PC'} · {when} · {n} finding{'s' if n != 1 else ''}"


def keep(path, job_dir):
    """Copy a report off the stick into the job's folder (and Diagnostics); returns the kept path."""
    import shutil
    os.makedirs(job_dir, exist_ok=True)
    dst = os.path.join(job_dir, os.path.basename(path))
    if os.path.abspath(path) != os.path.abspath(dst):
        try:
            shutil.copyfile(path, dst)
            os.makedirs(diags_dir(), exist_ok=True)
            shutil.copyfile(path, os.path.join(diags_dir(), os.path.basename(path)))
        except OSError:
            return path
    return dst


# ------------------------------------------------------------------ BitLocker
def bitlocker(r):
    """(on, paused, unsure): lists of drives from a report. 'paused' is encrypted with the lock not active, 'unsure'
    is everything the check got no clear answer for. Three empty lists: it looked, and nothing is encrypted."""
    r = r or {}
    on, paused, unsure = [], [], []
    vols = r.get("bitlocker") or []
    for v in vols:
        prot, status = str(v.get("protection", "")).lower(), str(v.get("status") or "").lower()
        drive = v.get("drive") or "?"
        if prot in ("on", "1", "true", "protectionon") or v.get("locked"):
            on.append(drive)
        elif prot not in ("off", "0", "false", "protectionoff") or not status:
            unsure.append(drive)  # older kits wrote "Off" without a status when they couldn't read the answer
        elif status not in ("fullydecrypted", "0"):
            paused.append(drive)
    if not vols:  # Windows always lists its drives, so nothing at all means the check failed
        looked = r.get("source") == "linux-live" and r.get("bitlocker") is not None
        if not (looked and any(d.get("bus") != "usb" for d in r.get("disks") or [])):
            unsure.append("this PC")
    return on, paused, unsure


def bitlocker_on(r):
    """Drives with BitLocker switched on, from a report: ['C:', …]."""
    return bitlocker(r)[0]


def bitlocker_text(r):
    """'on for C:', 'off', or that it couldn't tell."""
    on, paused, unsure = bitlocker(r)
    bits = ["on for " + ", ".join(on)] if on else []
    if paused:
        bits.append(f"encrypted but paused on {', '.join(paused)} (check by hand)")
    if unsure:
        bits.append(f"couldn't tell for {', '.join(unsure)} (check by hand)")
    return "; ".join(bits) or "off"


def bitlocker_warning(r):
    """What to check by hand, as a sentence. Empty when the report is clear."""
    _on, paused, unsure = bitlocker(r)
    bits = [f"BitLocker is paused or not finished on {', '.join(paused)}, and can lock again by itself."] if paused else []
    if unsure:
        bits.append(f"The diagnostics couldn't tell if BitLocker is on for {', '.join(unsure)}.")
    return " ".join(bits + ["Check by hand before you touch drives or the BIOS."]) if bits else ""


# ------------------------------------------------------------------ report sections
def section_html(r):
    """The 'Hardware check' section of a job report."""
    e = html.escape
    m, rows = r.get("machine", {}), []
    rows.append(("Computer", pc_name(m)))
    if r.get("windows"):
        w = r["windows"]
        rows.append(("Windows", f"{w.get('name', '')} (build {w.get('build', '')}), "
                                f"{w.get('free_c_gb', '?')} GB free on C:"))
        if w.get("activated") is not None:
            rows.append(("Windows activation", "activated" if w["activated"] else "NOT activated"))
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
    rows.append(("Drive encryption (BitLocker)", bitlocker_text(r)))
    sec = r.get("security") or {}
    if sec:
        av = ", ".join(sec.get("antivirus") or []) or "none found"
        rows.append(("Antivirus", av + ("" if sec.get("defender_on") in (None, True) else " (Defender off)")))
        if sec.get("threats") is not None:
            rows.append(("Threats Defender has seen", str(sec["threats"])))
    ck = r.get("checkup") or {}
    if ck.get("cpu"):
        n, bad = checkup_numbers(r), [f[1] for f in ck.get("findings") or [] if f[0] in ("bad", "warn")]
        rows.append(("3-minute checkup", "; ".join(bad) if bad else "passed"))
        if n["work_c"]:
            rows.append(("Hottest under full load", f"{n['work_c']:.0f}°C"))
    tr = "".join(f"<tr><td>{e(k)}</td><td class=r>{e(str(v))}</td></tr>" for k, v in rows if v)
    when = (r.get("when") or "")[:16].replace("T", " ")
    return f"<h2>Hardware check</h2><p class=meta>Checked {e(when)}</p><table>{tr}</table>"


# ------------------------------------------------------------------ before / after
def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def metrics(r):
    """The numbers worth comparing, from one report: {key: value}."""
    w = (r or {}).get("windows") or {}
    sec = (r or {}).get("security") or {}
    return {"boot_s": _num(w.get("boot_ms")) / 1000 if _num(w.get("boot_ms")) else None,
            "free_c_gb": _num(w.get("free_c_gb")),
            "startup": _num(w.get("startup_count")),
            "temp_gb": _num(w.get("temp_gb")),
            "programs": _num(w.get("programs")),
            "driver_errors": _num(len(w["driver_errors"])) if isinstance(w.get("driver_errors"), list) else None,
            "crashes": _num(w.get("crashes_30d")),
            "threats_active": _num(sec.get("active_threats")),
            "hottest": max([t["c"] for t in (r or {}).get("temps") or [] if isinstance(t.get("c"), (int, float))
                            and 0 < t["c"] < 130] or [0]) or None,
            "activated": w.get("activated"), **checkup_numbers(r)}


def checkup_numbers(r):
    """The 3-minute checkup's results, when the report has one."""
    c = ((r or {}).get("checkup") or {}).get("cpu") or {}
    reads = [d["read"] for d in ((r or {}).get("checkup") or {}).get("drives") or [] if d.get("read")]
    return {"work_mbs": _num(c.get("mbs")), "work_c": _num(c.get("peak_c")), "work_drop": _num(c.get("drop_pct")),
            "drive_mbs": max(reads) if reads else None}


COMPARE = [  # key, label, unit, lower is better?
    ("boot_s", "Start-up time", "s", True), ("startup", "Apps that start with Windows", "", True),
    ("free_c_gb", "Free space (C: drive)", " GB", False), ("temp_gb", "Junk/temp files", " GB", True),
    ("programs", "Installed programs", "", True), ("driver_errors", "Devices with driver problems", "", True),
    ("threats_active", "Active malware threats", "", True), ("hottest", "Hottest temperature", "°C", True),
    ("work_mbs", "Processor speed score, flat out", "", False), ("work_c", "Hottest under full load", "°C", True),
    ("work_drop", "Speed lost to heat and power limits", "%", True), ("drive_mbs", "Drive read speed", " MB/s", False),
]
NOISE = {"work_mbs": 0.03, "drive_mbs": 0.10}  # two runs are never exactly equal: smaller changes than this are "same"
CLOSE = {"work_c": 2, "work_drop": 3}
WHOLE = ("boot_s", "startup", "programs", "driver_errors", "threats_active", "hottest", "work_mbs", "work_c", "work_drop", "drive_mbs")


def compare(before, after):
    """[(label, before text, after text, 'better'/'worse'/'same')] for what changed."""
    a, b = metrics(before), metrics(after)
    rows = []
    for key, lab, unit, lower in COMPARE:
        x, y = a.get(key), b.get(key)
        if x is None or y is None:
            continue
        fmt = (lambda v: f"{v:.0f}{unit}") if key in WHOLE else (lambda v: f"{v:.1f}{unit}")
        verdict = "same" if abs(x - y) < max(0.05, NOISE.get(key, 0) * x, CLOSE.get(key, 0)) else ("better" if (y < x) == lower else "worse")
        rows.append((lab, fmt(x), fmt(y), verdict))
    if a.get("activated") is False and b.get("activated"):
        rows.append(("Windows activation", "not activated", "activated", "better"))
    return rows


def compare_html(before, after):
    e = html.escape
    rows = [r for r in compare(before, after) if r[3] != "same"]
    if not rows:
        return ""
    sym = {"better": "▲ better", "worse": "▼ worse", "same": "–"}
    tr = "".join(f"<tr><td>{e(lab)}</td><td class=r>{e(x)}</td><td class=r><b>{e(y)}</b></td>"
                 f"<td class='r {v}'>{sym[v]}</td></tr>" for lab, x, y, v in rows)
    return ("<h2>Before &amp; after</h2><table><tr class=hd><td></td><td class=r>Before</td><td class=r>After</td>"
            f"<td></td></tr>{tr}</table>")


def headline(before, after):
    """One line for the top of the report: 'Starts 63 s faster, 9 fewer startup apps, 48.2 GB freed'."""
    a, b = metrics(before), metrics(after)
    bits = []
    if a["boot_s"] and b["boot_s"] and a["boot_s"] - b["boot_s"] >= 3:
        bits.append(f"starts {a['boot_s'] - b['boot_s']:.0f} s faster")
    if a["startup"] is not None and b["startup"] is not None and a["startup"] > b["startup"]:
        bits.append(f"{a['startup'] - b['startup']:.0f} fewer apps at startup")
    if a["free_c_gb"] is not None and b["free_c_gb"] is not None and b["free_c_gb"] - a["free_c_gb"] >= 1:
        bits.append(f"{b['free_c_gb'] - a['free_c_gb']:.1f} GB freed")
    if a["threats_active"] and not b["threats_active"]:
        bits.append("malware removed")
    if a["work_c"] and b["work_c"] and a["work_c"] - b["work_c"] >= 4:
        bits.append(f"{a['work_c'] - b['work_c']:.0f}°C cooler under load")
    if a["work_mbs"] and b["work_mbs"] and b["work_mbs"] >= a["work_mbs"] * 1.05:
        bits.append(f"{100 * (b['work_mbs'] / a['work_mbs'] - 1):.0f}% faster under load")
    return (bits[0][:1].upper() + bits[0][1:] + (", " + ", ".join(bits[1:]) if bits[1:] else "") + ".") if bits else ""
