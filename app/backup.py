"""File backups with rsync.

On drives that support hard links (ext4, NTFS, btrfs, xfs) every backup is a dated folder
that looks like a full copy, but files that didn't change are hard links to the previous
one, so each extra version only costs what changed. FAT32/exFAT sticks can't do that, so
they get one mirror plus a 'changed/<date>' folder holding whatever got replaced or deleted.
"""
import contextlib
import errno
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


def _discard(path, b):
    """Delete a backup folder. It gets a .partial name first, so if this is cut short nobody takes what's left for a whole one."""
    gone = path
    if not os.path.basename(path).startswith(".partial-"):
        gone = os.path.join(b, ".partial-old-" + os.path.basename(path))
        try:
            os.replace(path, gone)
        except OSError:
            return False
    shutil.rmtree(gone, ignore_errors=True)
    if os.path.isdir(gone):  # folders that were read-only at home are read-only here too, and those can't be emptied
        with contextlib.suppress(OSError):
            os.chmod(gone, 0o700)
        for root, dirs, _files in os.walk(gone):
            for d in dirs:
                if not os.path.islink(os.path.join(root, d)):
                    with contextlib.suppress(OSError):
                        os.chmod(os.path.join(root, d), 0o700)
        shutil.rmtree(gone, ignore_errors=True)
    return not os.path.isdir(gone)


def clean_leftovers(dest):
    """Remove what runs that never finished left behind. It takes up space, and nobody can use it."""
    b = base_dir(dest)
    try:
        names = os.listdir(b)
    except OSError:
        return
    for n in names:
        if n.startswith(".partial-"):
            _discard(os.path.join(b, n), b)


def finish(dest, stamp, keep, prune=True):
    """Mark a finished run and drop old versions. Returns how many were removed."""
    b = base_dir(dest)
    removed = 0
    if dest["fstype"] in LINKS_OK:
        part = os.path.join(b, f".partial-{stamp}")
        if not os.path.isdir(part):
            raise OSError("nothing arrived on the drive")
        os.replace(part, os.path.join(b, stamp))
        old = [p for _s, p in versions(dest)][max(1, keep):]
    else:
        ch = os.path.join(b, "changed")
        old = sorted([os.path.join(ch, n) for n in (os.listdir(ch) if os.path.isdir(ch) else []) if STAMP_RE.match(n)],
                     reverse=True)[max(1, keep):]
    for p in old if prune else []:
        removed += _discard(p, b)
    with open(os.path.join(b, "LAST"), "w") as f:
        f.write(stamp)
    clean_leftovers(dest)
    return removed


PROG_RE = re.compile(r"^\s*([\d,]+)\s+(\d+)%\s+(\S+)\s+(\d+:\d{2}:\d{2})")


def parse_progress(line):
    m = PROG_RE.match(line)
    if not m:
        return None
    return int(m.group(1).replace(",", "")), int(m.group(2)), m.group(3), m.group(4)


ERROR_RE = re.compile(r"rsync: .*")  # anywhere: rsync puts it right behind the progress, on the same line
CODE_RE = re.compile(r"\((\d+)\)$")
SAFE = " Earlier backups weren't touched."
FULL = "The drive is full, so this backup didn't finish. Free some space on it, or delete an old version (Open backups)." + SAFE
READ_ONLY = "The drive switched to read-only, so this backup didn't finish. Unplug it safely and plug it back in. If it keeps " \
            "happening, check it for errors." + SAFE
NO_ACCESS = "You're not allowed to write to the backup folder on that drive, so this backup didn't finish." + SAFE
DRIVE_LOST = "The backup drive stopped answering, so this backup didn't finish. Check the cable, and the drive's health." + SAFE
TOO_BIG = "One of your files is too big for this drive (FAT32 stops at 4 GB), so this backup didn't finish. Untick its folder, " \
          "or use a drive with another format." + SAFE


def _code(error):
    m = CODE_RE.search(error)
    return int(m.group(1)) if m else 0


def _reading(error):
    """Was this about reading your own files? Everything else is about the backup drive."""
    return error.startswith("rsync: [sender]")


def drive_trouble(errors):
    """What's wrong with the backup drive, in words, or "" if it's fine and only some files didn't want to."""
    codes = {_code(e) for e in errors if not _reading(e)}
    for numbers, words in (((errno.ENOSPC, errno.EDQUOT), FULL), ((errno.EFBIG,), TOO_BIG), ((errno.EROFS,), READ_ONLY),
                           ((errno.EIO, errno.ENXIO, errno.ENODEV, errno.ENOTCONN, errno.ESHUTDOWN, errno.ESTALE,
                             errno.EREMOTEIO), DRIVE_LOST), ((errno.EACCES,), NO_ACCESS)):
        if codes.intersection(numbers):
            return words
    return ""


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
        su.background(self._prepare, self._run)

    def _prepare(self):
        """Off the GTK thread: the drive may be asleep, and clearing up can take a while. Returns (command, what's wrong)."""
        try:
            os.makedirs(base_dir(self.dest), exist_ok=True)
        except OSError as e:
            return None, f"Can't write to {self.dest['mount']}: {e.strerror}"
        if not any(os.path.exists(os.path.join(su.HOME, s)) for s in self.sources):
            return None, "None of the folders you ticked are there any more, so there was nothing to back up."
        clean_leftovers(self.dest)
        snapshot_wardrive_db()
        return rsync_cmd(self.dest, self.sources, self.stamp)[0], ""

    def _run(self, ready):
        cmd, wrong = ready if isinstance(ready, tuple) else (None, f"Couldn't start: {ready}")
        if wrong or self.stopped:
            return self.on_done(False, wrong or self._stopped_words())
        self.started = time.time()

        def done(rc):
            su.background(lambda: self._wrap_up(rc),
                          lambda r: self.on_done(*(r if isinstance(r, tuple) else (False, f"Couldn't finish up: {r}"))))
        self.proc = su.stream(cmd, self._line, done)

    def _line(self, l):
        p = parse_progress(l)
        if p:
            self.on_progress(*p)
        m = ERROR_RE.search(l)
        if m:
            self.errors.append(m.group().strip())

    def _stopped_words(self):
        return "Stopped. Your earlier backups are still there. The next run " + (
            "starts over." if self.dest["fstype"] in LINKS_OK else "picks up where this left off.")

    def _wrap_up(self, rc):
        """rsync is done: did it work? Returns (ok, message)."""
        wrong = self._what_went_wrong(rc)
        if wrong:
            clean_leftovers(self.dest)  # or it keeps the space the next run needs
            return False, wrong
        bad_reads = any(_reading(e) and _code(e) == errno.EIO for e in self.errors)
        try:
            # files your own drive can't read any more may only exist in the old versions
            removed = finish(self.dest, self.stamp, self.keep, prune=not bad_reads)
        except OSError as e:
            clean_leftovers(self.dest)
            return False, f"Copied, but couldn't finish up: {e}"
        skipped = ""
        if bad_reads:
            skipped = " But some files couldn't be read: the drive they're on has errors, so check it on the Drives page. No old " \
                      "versions were removed."
        elif rc == 23:
            count = f"{len(self.errors)} file(s)" if self.errors else "Some files"
            skipped = f" {count} couldn't be copied (names the drive can't store, or unreadable)."
        pruned = f" Removed {removed} old version(s)." if removed else ""
        secs = time.time() - self.started
        took = "under a minute" if secs < 60 else f"{int(secs // 60)} min"
        return True, f"Backed up in {took}.{skipped}{pruned}"

    def _what_went_wrong(self, rc):
        """Why this run doesn't count as a backup, or "". 23 is "some files didn't make it": fine for a file you can't read
        (or that one file would stop every backup from now on), not fine when the drive is the problem. 24: some were deleted meanwhile."""
        if rc == 0:
            return ""
        if self.stopped:
            return self._stopped_words()
        trouble = drive_trouble(self.errors)
        if trouble or rc in (23, 24):
            return trouble
        if rc == 127:
            return "rsync isn't installed, and backups need it (sudo apt install rsync)."
        return (self.errors[0] if self.errors else f"rsync stopped with error {rc}")[:200]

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

