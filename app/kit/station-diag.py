#!/usr/bin/env python3
"""Repair kit diagnostics (Linux live USB). Read-only: it looks, it never changes anything.
Writes reports/<date>_<machine>.json (+ .txt) next to this file, for Tech Station's job report.

  --checkup         also run the 3-minute checkup (checkup.py, next to this file): works the PC hard to see how it copes
  --checkup-file F  add a checkup that was already run        --out DIR  write the report there instead"""
import datetime
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "reports")


def sh(*cmd, timeout=40):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def rd(p):
    try:
        with open(p) as f:
            return f.read().strip()
    except OSError:
        return ""


def gb(n):
    return round(n / 1e9, 1)


def bitlocker(devices):
    """Drives with BitLocker, and the ones that can't be read ("Unknown"). An empty list means: looked, none there."""
    out, inside = [], False
    for d in devices:
        if d.get("type") != "disk" or re.match(r"(loop|zram|sr|ram)", d["name"]) or not int(d.get("size") or 0):
            continue
        inside = inside or d.get("tran") != "usb"
        for p in d.get("children") or [d]:
            size, fs = int(p.get("size") or 0), (p.get("fstype") or "").lower()
            if fs == "bitlocker":
                out.append({"drive": "/dev/" + p["name"], "protection": "On", "locked": True, "size_gb": gb(size)})
            elif not fs and not p.get("children") and size > 1e9:  # Windows' own small ones never say what they are
                out.append({"drive": "/dev/" + p["name"], "protection": "Unknown", "size_gb": gb(size)})
    if not inside:  # only the stick: the PC's own drive is hidden (Intel RST/RAID mode) or dead
        out.append({"drive": "the PC's own drive, which Linux can't see", "protection": "Unknown"})
    return out


def main(argv=()):
    argv = list(argv)
    r = {"tool": "station-diag", "version": 2, "source": "linux-live",
         "when": datetime.datetime.now().isoformat(timespec="seconds"), "findings": []}
    dmi = "/sys/class/dmi/id/"
    r["machine"] = {"maker": rd(dmi + "sys_vendor"), "model": rd(dmi + "product_name") or rd(dmi + "board_name"),
                    "serial": rd(dmi + "product_serial"), "bios": f"{rd(dmi + 'bios_version')} ({rd(dmi + 'bios_date')})"}
    cpu = re.search(r"Model name:\s*(.+)", sh("lscpu"))
    r["cpu"] = {"name": cpu.group(1).strip() if cpu else "", "threads": os.cpu_count()}
    mem = re.search(r"MemTotal:\s*(\d+)", rd("/proc/meminfo"))
    r["ram"] = {"total_gb": round(int(mem.group(1)) / 1048576, 1) if mem else None, "modules": []}
    for block in sh("dmidecode", "-t", "memory").split("\n\n"):
        size = re.search(r"^\s*Size:\s*(\d+)\s*(GB|MB)", block, re.M)
        if "Memory Device" in block and size:
            spd = re.search(r"^\s*Speed:\s*(\d+)", block, re.M)
            typ = re.search(r"^\s*Type:\s*(\S+)", block, re.M)
            r["ram"]["modules"].append({"gb": int(size.group(1)) / (1024 if size.group(2) == "MB" else 1),
                                        "speed": int(spd.group(1)) if spd else None,
                                        "type": typ.group(1) if typ else ""})
    r["gpu"] = [l.split(": ", 1)[-1] for l in sh("lspci").splitlines() if re.search(r"VGA|3D controller", l)]
    # drives
    r["disks"] = []
    try:
        blk = json.loads(sh("lsblk", "-J", "-b", "-o", "NAME,TYPE,MODEL,SIZE,TRAN,ROTA,SERIAL,FSTYPE,LABEL"))
    except ValueError:
        blk = {"blockdevices": []}
    for d in blk.get("blockdevices", []):
        if d.get("type") != "disk" or re.match(r"(loop|zram|sr|ram)", d["name"]):
            continue
        disk = {"name": d["name"], "model": (d.get("model") or "").strip(), "size_gb": gb(int(d.get("size") or 0)),
                "bus": d.get("tran") or "", "kind": "HDD" if d.get("rota") else "SSD",
                "serial": d.get("serial") or "",
                "partitions": [f"{p.get('fstype') or '?'} {p.get('label') or ''} {gb(int(p.get('size') or 0))} GB".strip()
                               for p in d.get("children") or []]}
        if d["name"].startswith("nvme"):
            disk["kind"] = "NVMe SSD"
        if shutil.which("smartctl"):
            try:
                j = json.loads(sh("smartctl", "-j", "-a", f"/dev/{d['name']}"))
            except ValueError:
                j = {}
            st = j.get("smart_status", {})
            sm = {"passed": st.get("passed"), "hours": (j.get("power_on_time") or {}).get("hours"),
                  "temp_c": (j.get("temperature") or {}).get("current")}
            nv = j.get("nvme_smart_health_information_log") or {}
            if nv:
                sm.update(life_left=max(0, 100 - nv.get("percentage_used", 0)), media_errors=nv.get("media_errors"))
            for a in (j.get("ata_smart_attributes") or {}).get("table", []):
                if a.get("id") in (5, 197, 198):
                    sm[{5: "reallocated", 197: "pending", 198: "uncorrectable"}[a["id"]]] = a["raw"]["value"]
                if a.get("id") in (231, 169, 233) and "life_left" not in sm:
                    sm["life_left"] = a.get("value")
            disk["smart"] = sm
            bad = (sm.get("reallocated") or 0) + (sm.get("pending") or 0) + (sm.get("uncorrectable") or 0)
            if sm.get("passed") is False or bad > 50 or (sm.get("media_errors") or 0) > 0:
                r["findings"].append(f"Drive {disk['model'] or disk['name']} is FAILING (SMART: {bad} bad sectors). "
                                     "Back up now and replace it.")
            elif bad > 0:
                r["findings"].append(f"Drive {disk['model'] or disk['name']} has {bad} bad/pending sectors: worn, "
                                     "plan a replacement.")
            if sm.get("life_left") is not None and sm["life_left"] < 20:
                r["findings"].append(f"SSD {disk['model'] or disk['name']} has {sm['life_left']}% life left.")
            if disk["kind"] == "HDD" and disk["bus"] in ("sata", "ata"):
                r["findings"].append(f"{disk['model'] or disk['name']} is a spinning hard drive: an SSD upgrade "
                                     "would make this PC feel several times faster.")
        r["disks"].append(disk)
    # BitLocker: a live Linux can't read these, and neither can a new Windows without the recovery key
    r["bitlocker"] = bitlocker(blk.get("blockdevices", []))
    on = [v["drive"] for v in r["bitlocker"] if v["protection"] == "On"]
    unsure = [v["drive"] for v in r["bitlocker"] if v["protection"] != "On"]
    if unsure:
        r["findings"].insert(0, f"Couldn't tell if BitLocker is on ({', '.join(unsure)}). Check by hand, in Windows "
                                "or with the customer, BEFORE replacing drives, resetting the BIOS/TPM or "
                                "reinstalling.")
    if on:
        r["findings"].insert(0, f"BitLocker is ON ({', '.join(on)}). Get the "
                                "recovery key (aka.ms/myrecoverykey, or the customer's printout) BEFORE replacing "
                                "drives, resetting the BIOS/TPM or reinstalling.")
    # battery
    for b in glob.glob("/sys/class/power_supply/BAT*"):
        full = rd(b + "/energy_full") or rd(b + "/charge_full")
        design = rd(b + "/energy_full_design") or rd(b + "/charge_full_design")
        if full.isdigit() and design.isdigit() and int(design):
            health = round(int(full) * 100 / int(design))
            r["battery"] = {"health_pct": health, "cycles": rd(b + "/cycle_count"), "model": rd(b + "/model_name"),
                            "maker": rd(b + "/manufacturer")}
            if health < 60:
                r["findings"].append(f"Battery holds only {health}% of its original charge: replace it.")
            elif health < 80:
                r["findings"].append(f"Battery is worn ({health}% of original capacity).")
    # temps
    temps = []
    for z in glob.glob("/sys/class/thermal/thermal_zone*"):
        t = rd(z + "/temp")
        if t.lstrip("-").isdigit():
            temps.append({"zone": rd(z + "/type"), "c": round(int(t) / 1000)})
    r["temps"] = temps
    hot = [t for t in temps if t["c"] >= 85 and "acpitz" not in t["zone"]]
    if hot:
        r["findings"].append(f"Running hot at idle ({max(t['c'] for t in hot)}°C): clean the fans, redo thermal paste.")
    if r["ram"]["total_gb"] and r["ram"]["total_gb"] < 7.5:
        r["findings"].append(f"Only {r['ram']['total_gb']} GB of RAM: Windows 10/11 will be sluggish; 16 GB recommended.")
    if "--checkup-file" in argv:
        with open(argv[argv.index("--checkup-file") + 1]) as f:
            r["checkup"] = json.load(f)
    elif "--checkup" in argv:
        sys.path.insert(0, HERE)
        import checkup
        if checkup.plugged_in():
            print("Running the 3-minute checkup. The fans will get loud, that's the point.")
            r["checkup"] = checkup.run(tell=lambda phase, left, now: print(
                f"\r  {checkup.NAMES[phase]:22} {max(0, left):4.0f} s left  {now['c']:.0f}°C  " if now.get("c") else
                f"\r  {checkup.NAMES[phase]:22} {max(0, left):4.0f} s left        ", end="", flush=True))
            print()
        else:
            print("Skipping the checkup: it's on battery. Plug it in and run this again.")
    for level, title, text in (r.get("checkup") or {}).get("findings") or []:
        if level in ("bad", "warn"):
            r["findings"].append(f"{title}. {text}")
    out = argv[argv.index("--out") + 1] if "--out" in argv else OUT
    try:
        os.makedirs(out, exist_ok=True)
        open(os.path.join(out, ".w"), "w").close()
        os.remove(os.path.join(out, ".w"))
    except OSError:  # stick mounted read-only in this live session: save beside the live user's home
        out = os.path.join(os.path.expanduser("~" + os.environ.get("SUDO_USER", "")), "repair-kit-reports")
        os.makedirs(out, exist_ok=True)
        print(f"(The stick is read-only here, so the report goes to {out}: copy it to the stick's "
              "reports folder before you leave.)")
    name = re.sub(r"[^A-Za-z0-9-]+", "-", f"{r['machine']['maker']}-{r['machine']['model']}").strip("-") or socket.gethostname()
    base = os.path.join(out, f"{datetime.datetime.now().strftime('%Y-%m-%d_%H%M')}_{name}")
    with open(base + ".json", "w") as f:
        json.dump(r, f, indent=1)
    with open(base + ".txt", "w") as f:
        f.write(f"Repair kit diagnostics, {r['when']}\n{r['machine']['maker']} {r['machine']['model']}\n"
                f"CPU: {r['cpu']['name']}\nRAM: {r['ram']['total_gb']} GB\n")
        for d in r["disks"]:
            f.write(f"Drive: {d['model']} {d['size_gb']} GB {d['kind']} {json.dumps(d.get('smart', {}))}\n")
        if r.get("battery"):
            f.write(f"Battery health: {r['battery']['health_pct']}%\n")
        bl = (["ON for " + ", ".join(on)] if on else []) + (
            [f"couldn't tell for {', '.join(unsure)} (check by hand)"] if unsure else [])
        f.write("BitLocker: " + ("; ".join(bl) or "none found") + "\n")
        f.write("\nFindings:\n" + "\n".join(" - " + x for x in r["findings"] or ["Nothing alarming."]) + "\n")
    print("\n".join(open(base + ".txt").read().splitlines()))
    print(f"\nSaved {base}.json — take the stick back to Tech Station.")


if __name__ == "__main__":
    main(sys.argv[1:])
