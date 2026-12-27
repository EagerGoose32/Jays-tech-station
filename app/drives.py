"""Drives: what's plugged in, how fast, how healthy, and the jobs Tech Station runs on them.

Protection rules (the root helper enforces the same ones):
  * only USB disks can be written, formatted or wiped; internal NVMe/SATA never
  * anything holding /, /boot, /home or swap is refused
  * USB drives over BIG_BYTES (your media HDD) stay locked unless you unlock them
  * every destructive job names the disk by path + serial + exact size, so a
    replugged stick that got a new /dev/sdX can't be hit by mistake
"""
import json
import os
import re

import sysutil as su

BIG_BYTES = 512 * 10**9
SYSTEM_MOUNTS = {"/", "/boot", "/boot/efi", "/home", "/usr", "/var", "[SWAP]"}
COLS = "NAME,PATH,TYPE,SIZE,MODEL,VENDOR,SERIAL,TRAN,RM,HOTPLUG,ROTA,FSTYPE,FSVER,LABEL,UUID,MOUNTPOINTS,FSAVAIL,FSUSE%,PTTYPE"


def _mounts(d):
    return [m for m in (d.get("mountpoints") or []) if m]


def list_disks():
    rc, out, _ = su.run(["lsblk", "-J", "-b", "-o", COLS], timeout=10)
    try:
        devs = json.loads(out)["blockdevices"]
    except (ValueError, KeyError):
        return []
    disks = []
    for d in devs:
        if d.get("type") != "disk" or re.match(r"^(loop|zram|sr|ram)", d.get("name", "")):
            continue
        parts = d.get("children") or []
        all_mounts = _mounts(d) + [m for p in parts for m in _mounts(p)]
        tran = (d.get("tran") or "").lower()
        size = int(d.get("size") or 0)
        system = any(m in SYSTEM_MOUNTS for m in all_mounts)
        if tran == "usb":
            kind = "usb-big" if size > BIG_BYTES else "usb"
        elif tran == "nvme" or d["name"].startswith("nvme"):
            kind = "nvme"
        else:
            kind = "internal"
        d.update(kind=kind, size=size, parts=parts, system=system, all_mounts=all_mounts,
                 speed=usb_speed(d["name"]) if tran == "usb" else None,
                 ventoy=any((p.get("label") or "").lower() == "ventoy" for p in parts))
        disks.append(d)
    order = {"nvme": 0, "internal": 1, "usb-big": 2, "usb": 3}
    return sorted(disks, key=lambda x: (order[x["kind"]], x["name"]))


def usb_speed(name):
    """Mbit/s the stick negotiated: 480 = USB 2, 5000 = USB 3, 10000 = USB 3.1 Gen 2."""
    if su.FAKE:
        v = su.read(f"/fake/usbspeed/{name}")
        return int(v) if v.isdigit() else None
    p = os.path.realpath(f"/sys/block/{name}/device")
    while p and p != "/":
        f = os.path.join(p, "speed")
        if os.path.exists(f) and os.path.exists(os.path.join(p, "idVendor")):
            try:
                return int(float(su.read(f)))
            except ValueError:
                return None
        p = os.path.dirname(p)
    return None


def speed_text(mbit):
    if not mbit:
        return ""
    return {480: "USB 2.0", 5000: "USB 3.0", 10000: "USB 3.1", 20000: "USB 3.2"}.get(mbit, f"{mbit} Mbit/s")


def title(d):
    name = " ".join(x for x in ((d.get("vendor") or "").strip(), (d.get("model") or "").strip()) if x)
    return name or d["name"]


def eject(d):
    """Unmount everything on it and cut its power. Returns (did it, what to say). Takes a few seconds if it still has to
    finish writing, so not on the GTK thread."""
    for p in d["parts"] or [d]:
        for m in _mounts(p):
            rc, _o, err = su.run(["udisksctl", "unmount", "-b", p["path"]], timeout=60)
            if rc != 0:
                return False, f"Couldn't unmount {m}: {err.strip()} (close any files open on it)"
    rc, _o, err = su.run(["udisksctl", "power-off", "-b", d["path"]], timeout=30)
    return True, f"{title(d)} is safe to unplug." if rc == 0 else f"Unmounted, but: {err.strip()}"


def eject_part(dev):
    """The same for the drive that has this partition on it (/dev/sdb1)."""
    d = next((d for d in list_disks() if dev in (d.get("path"), *(p.get("path") for p in d["parts"]))), None)
    if d is None:
        return False, "It's already gone."
    if d["system"] or not d["kind"].startswith("usb"):  # Home only offers it for USB drives. Better safe
        return False, "Linux needs that drive, so it can't be ejected."
    return eject(d)


def locked_reason(d, unlock_big=False):
    """Why this disk can't be erased/written, or None if it can."""
    if d["kind"] in ("nvme", "internal"):
        return "Internal drive: Tech Station never erases these."
    if d["system"]:
        return "Linux is running from this drive."
    if d["kind"] == "usb-big" and not unlock_big:
        return "Big drive (probably your media HDD). Unlock it in the menu if you really mean it."
    return None


def ident(d):
    """What we hand the helper so it can re-check it's the same physical disk."""
    return [d["path"], d.get("serial") or "-", str(d["size"])]


# ---------------------------------------------------------------- health (SMART)
def parse_smart(j):
    """smartctl -j output -> list of (label, value, verdict) + overall."""
    out, verdict = [], "unknown"
    if not isinstance(j, dict):
        return out, verdict
    ok = (j.get("smart_status") or {}).get("passed")
    verdict = "good" if ok else ("bad" if ok is False else "unknown")
    t = (j.get("temperature") or {}).get("current")
    if t is not None:
        out.append(("Temperature", f"{t}°C", "bad" if t >= 70 else "ok"))
    poh = (j.get("power_on_time") or {}).get("hours")
    if poh is not None:
        out.append(("Powered on", f"{poh:,} hours (~{poh / 24 / 365:.1f} years)", "ok"))
    nv = j.get("nvme_smart_health_information_log")
    if nv:
        used = nv.get("percentage_used")
        if used is not None:
            left = max(0, 100 - used)
            out.append(("Life left", f"{left}%", "bad" if left <= 10 else ("warn" if left <= 40 else "ok")))
            if left <= 40 and verdict == "good":
                verdict = "warn"
        spare = nv.get("available_spare")
        if spare is not None:
            out.append(("Spare blocks", f"{spare}%", "bad" if spare < (nv.get("available_spare_threshold") or 10) else "ok"))
        if nv.get("data_units_written") is not None:
            tb = nv["data_units_written"] * 512000 / 1e12
            out.append(("Written so far", f"{tb:.1f} TB", "ok"))
        me = nv.get("media_errors", 0)
        out.append(("Media errors", str(me), "bad" if me else "ok"))
        if nv.get("unsafe_shutdowns") is not None:
            out.append(("Unsafe shutdowns", str(nv["unsafe_shutdowns"]), "ok"))
    for a in (j.get("ata_smart_attributes") or {}).get("table", []):
        name, raw = a.get("name", ""), (a.get("raw") or {}).get("value", 0)
        if name in ("Reallocated_Sector_Ct", "Current_Pending_Sector", "Offline_Uncorrectable", "Reported_Uncorrect"):
            out.append((name.replace("_", " "), str(raw), "bad" if raw else "ok"))
            if raw and verdict == "good":
                verdict = "warn"
        if name in ("Wear_Leveling_Count", "Percent_Lifetime_Remain", "SSD_Life_Left", "Media_Wearout_Indicator"):
            out.append(("Life left", f"{a.get('value')}%", "warn" if a.get("value", 100) <= 40 else "ok"))
    return out, verdict


def smart(path):
    ok, msg = su.helper("smart", path)
    if not ok:
        return None, msg
    try:  # the helper prints smartctl's JSON on one line
        return json.loads(msg), None
    except ValueError:
        return None, "This drive doesn't report health (most USB flash drives don't)."


# ---------------------------------------------------------------- ISO library
ISO_SOURCES = [
    ("Linux Mint", "The OS you install for clients and yourself", "https://linuxmint.com/download.php"),
    ("Ubuntu", "Most-supported Linux, good live USB", "https://ubuntu.com/download/desktop"),
    ("Windows 11", "Official Microsoft ISO (use Ventoy for it)", "https://www.microsoft.com/software-download/windows11"),
    ("Windows 10", "For older PCs (use Ventoy for it)", "https://www.microsoft.com/software-download/windows10ISO"),
    ("Rescuezilla", "Image/clone/restore drives with a simple GUI", "https://rescuezilla.com/download"),
    ("Clonezilla", "Heavy-duty disk cloning", "https://clonezilla.org/downloads.php"),
    ("GParted Live", "Resize and fix partitions", "https://gparted.org/download.php"),
    ("SystemRescue", "Recovery toolkit: fsck, chroot, data rescue", "https://www.system-rescue.org/Download/"),
    ("MemTest86+", "Test RAM for faulty sticks", "https://www.memtest.org/"),
    ("Hiren's BootCD PE", "Windows-based rescue: passwords, malware, drivers", "https://www.hirensbootcd.org/download/"),
    ("ShredOS", "Securely wipe client drives before disposal (nwipe)", "https://github.com/PartialVolume/shredos.x86_64/releases"),
    ("ESET SysRescue Live", "Offline malware scan of a client's PC", "https://www.eset.com/int/support/sysrescue/"),
]


def iso_dir():
    d = su.conf_get("iso_dir") or os.path.join(su.HOME, "ISOs")
    return d


def list_isos(folder):
    """[(name, size, mtime)]. Empty if the folder can't be read. A file that can't be is left out, the rest still counts."""
    out = []
    try:
        names = sorted(os.listdir(folder), key=str.lower)
    except OSError:
        return out
    for f in names:
        p = os.path.join(folder, f)
        try:
            if f.lower().endswith((".iso", ".img", ".wim", ".vhd", ".efi")) and os.path.isfile(p):
                out.append((f, os.path.getsize(p), os.path.getmtime(p)))
        except OSError:
            pass
    return out


def looks_windows(path):
    n = os.path.basename(path).lower()
    return any(k in n for k in ("win", "windows", "hiren", "hbcd"))
