"""The Health page's "What went wrong": reads this PC's own logs for the last week and says what they mean in plain
English. Apps closed because memory ran out, drives with errors, overheating, graphics hiccups, apps that keep
crashing, services that failed to start, and times the PC went off without shutting down.

It only reads (no password, nothing leaves the PC). The parsing takes text and gives back findings, so it all tests
without a real log. No GTK in here."""
import datetime as dt
import grp
import os
import re
import time

import sysutil as su

DAYS = 7
MAX_BOOTS = 8       # how many earlier starts to look at for a bad ending
ORDER = {"bad": 0, "warn": 1, "info": 2}

# What to pull out of the kernel's log. Kept narrow, because a normal log is full of harmless "errors".
WANTED = (r"out of memory: killed process|i/o error, dev|critical medium error|(ext4-fs|btrfs) (error|critical)|xfs .*corruption|"
          r"nvme\d+: (i/o .*timeout|controller is down)|ata[\d.]+: failed command|temperature (is )?above threshold|"
          r"critical temperature reached|nvrm: xid|gpu hang|amdgpu.*(ring .* timeout|gpu reset)|\]:? segfault at|"
          r"traps: .*general protection|over-current")

UNITS = [  # (pattern, what it is, how much it matters)
    (r"casper-md5check", "The install disc's self-check. Harmless leftover from installing Linux.", "info"),
    (r"wait-online", "Something at start-up that waits for the internet gave up waiting. Only makes starting slower.", "info"),
    (r"fwupd", "The firmware updater couldn't check for updates. It tries again by itself.", "info"),
    (r"^(apt-|unattended|packagekit|update-notifier|motd-news|ubuntu-advantage|ua-|apport|whoopsie|logrotate|man-db)",
     "A background chore (updates, log clean-up). It usually works on the next try.", "info"),
    (r"^(cups|ipp-usb)", "Printing. If you print from this PC, it may not work until this runs.", "warn"),
    (r"^bluetooth", "Bluetooth. Your wireless headphones, mouse or controller won't connect without it.", "warn"),
    (r"^(NetworkManager|wpa_supplicant|systemd-resolved)", "Part of your internet connection.", "bad"),
    (r"^(nvidia|gpu-manager|prime)", "Part of the graphics driver.", "warn"),
    (r"^(ufw|firewalld)", "The firewall. Other devices on the network may be able to reach this PC.", "bad"),
    (r"^(pipewire|wireplumber|pulseaudio)", "Sound.", "warn"),
    (r"^(systemd-fsck|.*\.mount$)", "A drive or folder that should open at start-up didn't.", "warn"),
    (r"^(smartd|smartmontools)", "The service that watches your drives' health.", "warn"),
    (r"^(jays-tech-station|ds4-hub|phone-keys|phonekeys|wifi-hub)", "Part of Tech Station. Running install.sh again usually fixes it.", "warn")]


# ------------------------------------------------------------------ findings
class Pile:
    """Collects findings, folding repeats of the same thing into one with a count."""

    def __init__(self):
        self.items = {}

    def add(self, key, when, level, title, detail, page=None, raw=""):
        f = self.items.get(key)
        if f is None:
            self.items[key] = {"key": key, "first": when, "last": when, "count": 1, "level": level, "title": title,
                               "detail": detail, "page": page, "raw": raw, "times": [when] if when else []}
        else:
            f["count"] += 1
            if when is not None:
                f["times"] = (f["times"] + [when])[-50:]
            if when is not None and (f["last"] is None or when >= f["last"]):
                f.update(last=when, raw=raw)

    def sorted(self):
        return sorted(self.items.values(), key=lambda f: (ORDER[f["level"]], -(f["last"] or time.time())))


def _stamped(text):
    """(when, message) for each line of `journalctl -o short-unix --no-hostname`."""
    for line in text.splitlines():
        m = re.match(r"(\d+\.\d+)\s+(?:kernel|[\w@.\-]+(?:\[\d+\])?):\s+(.*)$", line)
        if m:
            yield float(m.group(1)), m.group(2)


def _disk(name):
    """'nvme0n1p2', 'nvme0' or 'sda1' → the whole drive: 'nvme0n1', 'sda'."""
    m = re.match(r"(nvme\d+n\d+|mmcblk\d+)(?:p\d+)?$|(nvme\d+)$|([a-z]+)\d*$", name)
    disk = next((g for g in m.groups() if g), name) if m else name
    return disk + "n1" if re.fullmatch(r"nvme\d+", disk) else disk  # the controller speaks for its only drive


def _disk_name(disk):
    """(what to call it, is it built in?)"""
    model = su.read(f"/sys/block/{disk}/device/model").strip()
    # removable, or gone since: most likely a stick that was pulled out
    inside = disk.startswith("nvme") or (bool(model) and su.bus_of(f"/sys/block/{disk}/device") != "usb" and not _on_usb(disk))
    return (f"{model} ({disk})" if model else disk), inside


def _on_usb(dev):
    return not su.FAKE and "/usb" in os.path.realpath(f"/sys/block/{dev}")


def _app(name):
    return name.strip().strip('"') or "an app"


def _memory(pile, when, app, raw):
    pile.add(("oom", app), when, "warn", f"Memory ran out, so {app} was closed",
             "Linux closes the biggest app when there's no memory left. Fewer tabs or apps at once helps, and so does "
             "Compressed RAM swap under Crash protection, lower on this page.", raw=raw)


def read_kernel(text, pile):
    for when, msg in _stamped(text):
        low = msg.lower()
        m = re.search(r"out of memory: killed process \d+ \((.+?)\)", msg, re.I)
        if m:
            _memory(pile, when, _app(m.group(1)), msg)
            continue
        m = re.search(r"(?:i/o error, dev|critical medium error, dev) (\w+)|(?:ext4-fs|btrfs) (?:error|critical) \(device (\w+)|"
                      r"xfs \((\w+)\).*corruption|(nvme\d+): (?:i/o .*timeout|controller is down)", msg, re.I)
        if m:
            disk = _disk(next(g for g in m.groups() if g))
            if re.match(r"(loop|sr|fd|zram|ram)\d", disk) or re.fullmatch(r"loop|sr|fd|zram|ram", disk):
                continue  # not real drives
            name, inside = _disk_name(disk)
            if inside:
                pile.add(("disk", disk), when, "bad", f"Drive errors on {name}",
                         "The drive couldn't read or save something. Back up what's on it first, then open Drives and "
                         "press Health next to it. If the errors keep coming, plan to replace it.", "drives", msg)
            else:
                pile.add(("disk", disk), when, "info", f"A USB drive had errors ({name})",
                         "Usually it was unplugged without ejecting it. If it happens while it's plugged in, copy your "
                         "files off it and try Check if fake or Health on the Drives page.", "drives", msg)
            continue
        if re.search(r"ata[\d.]+: failed command", low):
            pile.add(("ata",), when, "warn", "A drive had trouble answering",
                     "One of the SATA drives missed a request. A loose or worn cable causes this as often as the drive "
                     "itself. Check its Health on the Drives page.", "drives", msg)
        elif "critical temperature reached" in low:
            pile.add(("hot!",), when, "bad", "It got so hot it shut itself down",
                     "That's the last line of defence. Clean the fans and vents, make sure nothing blocks them, and on an "
                     "older PC the paste under the CPU cooler may need replacing.", raw=msg)
        elif re.search(r"temperature (is )?above threshold", low):
            pile.add(("hot",), when, "info", "The CPU got hot and slowed itself down",
                     "It does that to protect itself, so a game or app may have stuttered. Now and then under heavy load is "
                     "normal, on a laptop above all. If it's all the time, clean the vents and fans.", raw=msg)
        elif re.search(r"nvrm: xid|gpu hang|amdgpu.*(ring .* timeout|gpu reset)", low):
            pile.add(("gpu",), when, "warn", "The graphics card had a hiccup",
                     "The driver had to recover it, which can freeze or close a game. If it keeps happening, update the "
                     "graphics driver, and take off any overclock.", "graphics", msg)
        elif "over-current" in low:
            pile.add(("usb",), when, "warn", "A USB port cut the power",
                     "Something plugged in asked for more power than the port can give. Try it on another port or a powered "
                     "hub. If nothing's plugged in there, the port may have dirt in it or be damaged.", raw=msg)
        else:
            m = re.search(r"^(?:traps: )?(.+?)\[\d+\]:? (?:segfault at|general protection)", msg)
            if m:
                app = _app(m.group(1))
                pile.add(("crash", app), when, "info", f"{app} crashed",
                         "It closed because of a bug in it, not because of your hardware. Updating it is the usual fix. If "
                         "lots of different apps crash, test the memory (MemTest86+ is in the Repair kit's download list).",
                         raw=msg)


def read_earlyoom(text, pile):
    """earlyoom steps in before Linux has to: 'sending SIGTERM to process 123 uid 1000 "firefox": …'"""
    for when, msg in _stamped(text):
        m = re.search(r'sending SIG\w+ to process \d+ uid \d+ "(.+?)"', msg)
        if m:
            _memory(pile, when, _app(m.group(1)), msg)


def read_units(text, pile, mine=False):
    """`systemctl --failed --plain --no-legend`: things that should be running and aren't."""
    for line in text.splitlines():
        p = line.replace("●", " ").split(None, 4)
        if len(p) < 4 or "." not in p[0]:
            continue
        unit, name = p[0], (p[4] if len(p) > 4 else p[0]).strip()
        what, level = next(((w, lv) for rx, w, lv in UNITS if re.search(rx, unit)),
                           ("Something that runs in the background and stopped working.", "warn"))
        pile.add(("unit", unit), None, level, f"Didn't start: {name}",
                 f"{what} Restarting the PC often clears it. If it's back after that, search the web for \"{unit} failed\".",
                 raw=f"systemctl {'--user ' if mine else ''}status {unit}")


def read_boots(text):
    """`journalctl --list-boots` → [(boot id, ended)], newest first, without the one you're in."""
    out = []
    for line in text.splitlines():
        m = re.match(r"\s*(-\d+)\s+([0-9a-f]{32})\s", line)
        ends = re.findall(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", line)
        if m and ends:
            out.append((int(m.group(1)), m.group(2), dt.datetime.strptime(ends[-1], "%Y-%m-%d %H:%M:%S").timestamp()))
    return [(b, e) for _i, b, e in sorted(out, reverse=True)]


CLEAN = re.compile(r"journal stopped|reached target.*(power ?-?off|reboot|halt|shutdown|kexec)|systemd-shutdown|"
                   r"system is (rebooting|powering (off|down))|the system will (reboot|power off|halt) now", re.I)


def how_it_ended(tail):
    """'clean', 'asleep' (the power went while it slept) or 'cut', from the last lines of a session."""
    if CLEAN.search(tail):
        return "clean"
    slept = tail.rfind("PM: suspend entry")
    return "asleep" if slept >= 0 and slept > tail.rfind("PM: suspend exit") else "cut"


def bad_ending(pile, when, how):
    if how == "asleep":
        pile.add(("asleep",), when, "info", "It lost power while asleep",
                 "Most likely the battery ran out, or it was unplugged. Anything you hadn't saved is gone, but it does no "
                 "harm otherwise.", "power")
    elif how == "cut":
        pile.add(("cut",), when, "warn", "It went off without shutting down",
                 "A power cut, an empty battery, a freeze, or the power button held down. Once is nothing. If you didn't do "
                 "it and it keeps happening, look at heat first, then the power supply or battery.")


# ------------------------------------------------------------------ asking the PC
def can_read():
    """Linux shows the system's log to admins only (the adm or systemd-journal group)."""
    if su.FAKE or os.getuid() == 0:
        return True
    ok = {"adm", "systemd-journal", "wheel"}
    names = set()
    for g in os.getgroups():
        try:
            names.add(grp.getgrgid(g).gr_name)
        except KeyError:
            pass
    return bool(names & ok)


def _log(*args, timeout=25):
    return su.run(["journalctl", "--no-pager", "-q", *args], timeout=timeout)[1]


def look(now=None):
    """(everything worth telling you from the last week, could it read the system's log?). Takes a second or two: not
    on the GTK thread."""
    now, pile = now or time.time(), Pile()
    readable = can_read() and bool(_log("-n", "1", "-o", "cat").strip())
    since = ["--since", f"{DAYS} days ago", "-o", "short-unix", "--no-hostname"]
    if readable:
        read_kernel(_log("_TRANSPORT=kernel", *since, "--case-sensitive=no", "-g", WANTED), pile)
        read_earlyoom(_log("-u", "earlyoom", *since, "-g", "sending SIG"), pile)
        for boot, ended in read_boots(_log("--list-boots"))[:MAX_BOOTS]:
            if ended >= now - DAYS * 86400:
                tail = _log("-b", boot, "-n", "80", "-o", "cat")
                if tail.strip():
                    bad_ending(pile, ended, how_it_ended(tail))
    for mine in (False, True):
        cmd = ["systemctl", *(["--user"] if mine else []), "--failed", "--plain", "--no-legend", "--no-pager"]
        read_units(su.run(cmd, timeout=8)[1], pile, mine)
    return pile.sorted(), readable


# ------------------------------------------------------------------ "got it, clear these"
def is_new(f, seen):
    """Something you cleared stays cleared until it happens again (a failed service: until it works, then fails again)."""
    if f["last"] is None:
        return f["key"][1] not in seen.get("units", [])
    return f["last"] > seen.get("t", 0)


def fresh(found):
    seen = su.conf_get("health_seen", {}) or {}
    still = [u for u in seen.get("units", []) if any(f["key"] == ("unit", u) for f in found)]
    if still != seen.get("units", []):
        seen["units"] = still  # it works again, so tell you if it breaks again
        su.conf_set("health_seen", seen)
    return [f for f in found if is_new(f, seen)]


def clear(found):
    su.conf_set("health_seen", {"t": max([f["last"] for f in found if f["last"]] + [0]),
                                "units": [f["key"][1] for f in found if f["last"] is None]})


def verdict(found, readable=True, cleared=False):
    """found: what's on show. cleared: there's more, but you've cleared it."""
    lv = {f["level"] for f in found}
    if "bad" in lv:
        return "bad", "Something needs your attention"
    if "warn" in lv:
        return "warn", "Mostly fine, worth a look"
    if not readable:
        return "info", "Can't tell: this PC's log isn't readable"
    if lv:
        return "ok", "All good. Only small stuff this week"
    return "ok", "All good. Nothing new since you cleared the list" if cleared else "All good. Nothing went wrong this week"


def when_text(ts, now=None):
    """'today 21:14', 'yesterday 08:02', 'Friday 19:30'"""
    d, today = dt.datetime.fromtimestamp(ts), dt.datetime.fromtimestamp(now or time.time()).date()
    days = (today - d.date()).days
    day = "today" if days <= 0 else ("yesterday" if days == 1 else d.strftime("%A"))
    return f"{day} {d:%H:%M}"
