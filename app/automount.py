"""Open a drive inside this PC when you log in. Linux opens USB drives by itself, but leaves the ones inside alone until you click
them. This adds one line to your startup programs, the same as clicking it. It doesn't touch the system's own list of drives, where
a mistake can keep the PC from starting. No windows in here."""
import os
import re

import drives as dv
import sysutil as su

AUTO = os.path.join(su.HOME, ".config", "autostart")
NAME = "jays-tech-station-drive-"
KINDS = {"ntfs", "ntfs3", "exfat", "vfat", "ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs"}
SMALL = 2 * 2**30  # under this it's a part that Windows or the PC itself needs, not somewhere you keep things
OPENED = ("/media/", "/run/media/")  # where a drive goes when you click it. Anywhere else, the system already sees to it


def fits(d, p):
    """Can this part of a drive be opened at login?"""
    mounts = [m for m in (p.get("mountpoints") or []) if m]
    return d["kind"] in ("nvme", "internal") and (p.get("fstype") or "") in KINDS and int(p.get("size") or 0) >= SMALL \
        and bool(re.fullmatch(r"[0-9A-Za-z-]{4,40}", p.get("uuid") or "")) \
        and all(m.startswith(OPENED) and m not in dv.SYSTEM_MOUNTS for m in mounts)


def _file(uuid):
    return os.path.join(AUTO, f"{NAME}{uuid}.desktop")


def is_on(uuid):
    try:
        with open(_file(uuid)) as f:
            return "X-GNOME-Autostart-enabled=false" not in f.read()  # (Mint's own Startup Applications can switch it off too)
    except OSError:
        return False


def name(p):
    return " ".join((p.get("label") or p.get("name") or "a drive").split())


def mount(p):
    """Open it now. "" or what went wrong. The same way it's done at login, so if this works, that does too."""
    rc, out, err = su.run(["udisksctl", "mount", "--no-user-interaction", "-b", p["path"]], timeout=40)
    text = (err or out).strip()
    if rc == 0 or "AlreadyMounted" in text:
        return ""
    if "NotAuthorized" in text:
        return "Linux wants an administrator's password for this drive, so it can't open by itself."
    if (p.get("fstype") or "").startswith("ntfs") and re.search(r"wrong fs type|hibernat|unclean|dirty|bad superblock", text, re.I):
        return "Windows hasn't let go of it. Start Windows, choose Restart (not Shut down), and come back here."
    return f"Couldn't open {name(p)}: {text[:160]}"


def set_on(p, on):
    """"" or what went wrong. Not on the GTK thread."""
    path = _file(p["uuid"])
    try:
        if not on:
            if os.path.exists(path):
                os.remove(path)
            return ""
        if not any(p.get("mountpoints") or []):
            why = mount(p)
            if why:
                return why
        os.makedirs(AUTO, exist_ok=True)
        with open(path, "w") as f:
            f.write(f"""[Desktop Entry]
Type=Application
Name=Open {name(p)}
Comment=Opens this drive when you log in (Jay's Tech Station → Drives)
TryExec=udisksctl
Exec=udisksctl mount --no-user-interaction -b /dev/disk/by-uuid/{p['uuid']}
Icon=drive-harddisk
Terminal=false
X-GNOME-Autostart-enabled=true
""")
    except OSError as e:
        return f"Couldn't save that: {e}"
    return ""
