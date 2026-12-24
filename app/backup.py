"""File backups with rsync.

On drives that support hard links (ext4, NTFS, btrfs, xfs) every backup is a dated folder
that looks like a full copy, but files that didn't change are hard links to the previous
one, so each extra version only costs what changed. FAT32/exFAT sticks can't do that, so
they get one mirror plus a 'changed/<date>' folder holding whatever got replaced or deleted.
"""
import json
import os
import re
import shutil
import socket
import sqlite3
import time

import sysutil as su

ROOT_NAME = "TechStation-Backups"
LINKS_OK = {"ext4", "ext3", "btrfs", "xfs", "ntfs", "ntfs3", "f2fs"}
SYSTEM_MOUNTS = {"/", "/boot", "/boot/efi", "/home", "/usr", "/var", "[SWAP]"}
DEFAULT_SOURCES = ["Documents", "Desktop", "Pictures", "Music", "Videos", "Downloads", "cursed-controller", "ds4-hub",
                   ".thunderbird", ".config", ".local/share/jays-tech-station", ".local/share/wifi-hub",
                   ".local/share/ds4-hub", ".kodi/userdata", ".var/app/me.timschneeberger.jdsp4linux",
                   ".local/share/easyeffects", ".var/app/com.github.wwmm.easyeffects"]
EXCLUDES = [".cache/", "*.iso", "*.ISO", "node_modules/", ".gradle/", "__pycache__/", "Cache/", "Code Cache/",
            "GPUCache/", "CachedData/", "Crashpad/", "*.tmp", ".local/share/Trash/",
            ".local/share/jays-tech-station/app/", ".local/share/jays-tech-station/wardrive.db*", ".var/app/*/cache/"]
WARD_DB = os.path.join(su.HOME, ".local", "share", "jays-tech-station", "wardrive.db")
WARD_COPY = os.path.join(su.HOME, ".local", "share", "jays-tech-station", "wardrive-backup.db")
STAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{4}$")


def conf():
    c = su.conf_get("backup") or {}
    c.setdefault("sources", [s for s in DEFAULT_SOURCES if os.path.exists(os.path.join(su.HOME, s))])
    c.setdefault("keep", 10)
    c.setdefault("auto", True)
    c.setdefault("every_h", 24)
    return c


def save_conf(c):
    su.conf_set("backup", c)


# ---------------------------------------------------------------- where it can go
def destinations():
    """Mounted partitions you could back up to: [{uuid, label, mount, fstype, free, size, disk, same_disk, tran}]."""
    rc, out, _ = su.run(["lsblk", "-J", "-b", "-o", "NAME,TYPE,FSTYPE,LABEL,UUID,MOUNTPOINTS,FSAVAIL,FSSIZE,TRAN,MODEL"],
                        timeout=8)
    try:
        disks = json.loads(out)["blockdevices"]
    except (ValueError, KeyError):
        return []
    home_disk = None
    res = []
    for d in disks:
        parts = d.get("children") or []
        for p in parts + [d]:
            mounts = [m for m in (p.get("mountpoints") or []) if m]
            if any(m in ("/", "/home") for m in mounts):
                home_disk = d["name"]
    for d in disks:
        for p in (d.get("children") or []) + ([d] if not d.get("children") else []):
            mounts = [m for m in (p.get("mountpoints") or []) if m]
            if not mounts or any(m in SYSTEM_MOUNTS for m in mounts):
                continue
            fs = (p.get("fstype") or "").lower()
            size = int(p.get("fssize") or 0)
            if fs in ("", "swap", "squashfs", "iso9660") or (fs == "vfat" and size < 2 * 1024 ** 3):
                continue
            res.append({"uuid": p.get("uuid") or "", "label": p.get("label") or "", "mount": mounts[0], "fstype": fs,
                        "free": int(p.get("fsavail") or 0), "size": size, "disk": d["name"],
                        "model": (d.get("model") or "").strip(), "tran": (d.get("tran") or "").lower(),
                        "same_disk": d["name"] == home_disk})
    res.sort(key=lambda x: (x["same_disk"], x["tran"] != "usb", -x["free"]))
    return res


def dest_title(d):
    name = d["label"] or d["model"] or os.path.basename(d["mount"])
    where = "USB" if d["tran"] == "usb" else "internal"
    return f"{name} · {where} · {d['fstype'].upper()} · {su.human(d['free'])} free"


def find_dest(uuid):
    return next((d for d in destinations() if d["uuid"] == uuid), None) if uuid else None


def base_dir(dest):
    root = su.conf_get("backup_folder_name") or ROOT_NAME
    return os.path.join(dest["mount"], root, socket.gethostname())


def versions(dest):
    """Finished backups on that drive, newest first: [(stamp, path)]."""
    b = base_dir(dest)
    out = []
    if dest["fstype"] in LINKS_OK:
        for n in (os.listdir(b) if os.path.isdir(b) else []):
            if STAMP_RE.match(n):
                out.append((n, os.path.join(b, n)))
    else:
        if os.path.isdir(os.path.join(b, "current")):
            out.append((_read(os.path.join(b, "LAST")) or "current", os.path.join(b, "current")))
        ch = os.path.join(b, "changed")
        for n in (os.listdir(ch) if os.path.isdir(ch) else []):
            if STAMP_RE.match(n):
                out.append((n + " (replaced files)", os.path.join(ch, n)))
    return sorted(out, reverse=True)


def _read(p):
    try:
        with open(p) as f:
            return f.read().strip()
    except OSError:
        return ""


def sizes(sources):
    """{source: bytes} roughly what each folder holds (excluding the skipped stuff)."""
    out = {}
    for s in sources:
        p = os.path.join(su.HOME, s)
        args = ["du", "-sb"] + [f"--exclude={e.rstrip('/')}" for e in EXCLUDES] + [p]
        rc, o, _ = su.run(args, timeout=120)
        try:
            out[s] = int(o.split()[0])
        except (IndexError, ValueError):
            out[s] = 0
    return out


# ---------------------------------------------------------------- running one
def snapshot_wardrive_db():
    """A consistent copy of the wardriving database (the live one may be mid-write)."""
    if not os.path.exists(WARD_DB):
        return
    try:
        os.close(os.open(WARD_COPY, os.O_WRONLY | os.O_CREAT, 0o600))
        os.chmod(WARD_COPY, 0o600)  # it says where you've been, same as the real one
        src = sqlite3.connect(WARD_DB, timeout=10)
        dst = sqlite3.connect(WARD_COPY)
        src.backup(dst)
        dst.close()
        src.close()
    except (OSError, sqlite3.Error) as e:
        print("wardrive db copy:", e)


def rsync_cmd(dest, sources, stamp):
    b = base_dir(dest)
    links = dest["fstype"] in LINKS_OK
    cmd = ["rsync", "--relative", "--info=progress2", "--no-inc-recursive", "--partial"]
    if dest["fstype"] in ("ext4", "ext3", "btrfs", "xfs", "f2fs"):
        cmd += ["-a"]
    elif links:  # NTFS: no Linux owners/permissions
        cmd += ["-rlt", "--modify-window=2"]
    else:        # FAT32 / exFAT: no links, coarse timestamps
        cmd += ["-rt", "--modify-window=2", "--no-links"]
    for e in EXCLUDES:
        cmd.append(f"--exclude={e}")
    if links:
        prev = versions(dest)
        if prev:
            cmd.append(f"--link-dest={prev[0][1]}")
        target = os.path.join(b, f".partial-{stamp}")
    else:
        cmd += ["--delete", "--backup", f"--backup-dir={os.path.join(b, 'changed', stamp)}"]
        target = os.path.join(b, "current")
    cmd += [os.path.join(su.HOME, ".", s) for s in sources if os.path.exists(os.path.join(su.HOME, s))]
    cmd.append(target + "/")
    return cmd, target


def finish(dest, stamp, keep):
    """Mark a finished run and drop old versions. Returns how many were removed."""
    b = base_dir(dest)
    removed = 0
    if dest["fstype"] in LINKS_OK:
        part = os.path.join(b, f".partial-{stamp}")
        if os.path.isdir(part):
            os.replace(part, os.path.join(b, stamp))
        old = [p for _s, p in versions(dest)][max(1, keep):]
    else:
        ch = os.path.join(b, "changed")
        old = sorted([os.path.join(ch, n) for n in (os.listdir(ch) if os.path.isdir(ch) else []) if STAMP_RE.match(n)],
                     reverse=True)[max(1, keep):]
    for p in old:
        shutil.rmtree(p, ignore_errors=True)
        removed += 1
    with open(os.path.join(b, "LAST"), "w") as f:
        f.write(stamp)
    for n in os.listdir(b):  # leftovers from runs that were stopped
        if n.startswith(".partial-") and n != f".partial-{stamp}":
            shutil.rmtree(os.path.join(b, n), ignore_errors=True)
    return removed


PROG_RE = re.compile(r"^\s*([\d,]+)\s+(\d+)%\s+(\S+)\s+(\d+:\d{2}:\d{2})")


def parse_progress(line):
    m = PROG_RE.match(line)
    if not m:
        return None
    return int(m.group(1).replace(",", "")), int(m.group(2)), m.group(3), m.group(4)


class Job:
    """One backup run in the background: Job(dest, sources, keep, on_progress, on_done).start()."""

    def __init__(self, dest, sources, keep, on_progress, on_done):
        self.dest, self.sources, self.keep = dest, sources, keep
        self.on_progress, self.on_done = on_progress, on_done
        self.proc = None
        self.stopped = False
        self.stamp = time.strftime("%Y-%m-%d_%H%M")
        self.errors = []

    def start(self):
        b = base_dir(self.dest)
        try:
            os.makedirs(b, exist_ok=True)
        except OSError as e:
            self.on_done(False, f"Can't write to {self.dest['mount']}: {e.strerror}")
            return
        snapshot_wardrive_db()
        cmd, self.target = rsync_cmd(self.dest, self.sources, self.stamp)
        self.started = time.time()

        def line(l):
            p = parse_progress(l)
            if p:
                self.on_progress(*p)
            elif l.startswith("rsync:") or "failed:" in l:
                self.errors.append(l.strip())

        def done(rc):
            if self.stopped:
                return self.on_done(False, "Stopped. Your earlier backups are still there. The next run " + (
                    "starts over." if self.dest["fstype"] in LINKS_OK else "picks up where this left off."))
            if rc in (0, 23, 24):
                try:
                    removed = finish(self.dest, self.stamp, self.keep)
                except OSError as e:
                    return self.on_done(False, f"Copied, but couldn't finish up: {e}")
                skipped = f" {len(self.errors)} file(s) couldn't be copied (names the drive can't store, or " \
                          f"unreadable)." if rc == 23 and self.errors else ""
                pruned = f" Removed {removed} old version(s)." if removed else ""
                secs = time.time() - self.started
                took = "under a minute" if secs < 60 else f"{int(secs // 60)} min"
                self.on_done(True, f"Backed up in {took}.{skipped}{pruned}")
            elif rc == 11 or any("No space left" in e for e in self.errors):
                self.on_done(False, "The drive is full. Free some space or keep fewer versions.")
            else:
                self.on_done(False, (self.errors[-1] if self.errors else f"rsync stopped with error {rc}")[:200])
        self.proc = su.stream(cmd, line, done)

    def stop(self):
        self.stopped = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()


# ---------------------------------------------------------------- timeshift
def timeshift_config():
    try:
        with open("/etc/timeshift/timeshift.json") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def timeshift_schedule(cfg):
    if not cfg:
        return "Not set up yet"
    bits = []
    for k, name in (("hourly", "hourly"), ("daily", "daily"), ("weekly", "weekly"), ("monthly", "monthly"),
                    ("boot", "at boot")):
        if str(cfg.get(f"schedule_{k}", "false")).lower() == "true":
            bits.append(f"{name} (keeps {cfg.get('count_' + k, '?')})")
    return ", ".join(bits) if bits else "Set up, but no automatic snapshots"


def ago(t):
    if not t:
        return "never"
    d = time.time() - t
    if d < 3600:
        return f"{max(1, int(d // 60))} min ago"
    if d < 86400:
        return f"{int(d // 3600)} h ago"
    return f"{int(d // 86400)} days ago"

