"""Is the drive Linux runs from getting full, and what's filling it? "Timeshift is using 42 GB", not "0 bytes free".
It only ever looks: nothing here deletes anything. No GTK in here, so tests can run it anywhere."""
import os
import time

import sysutil as su

GB = 10**9
WATCHED = ("/", "/home", "/var", "/boot")   # when one of these is full, Linux itself gets into trouble
REAL = {"ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "jfs"}  # not a live USB's pretend drive
DEPTH = "5"            # deep enough for /home/you/.local/share/Steam
LONGEST = 1200         # seconds before it gives up looking
RANK = {"ok": 0, "warn": 1, "bad": 2}

YOURS = "Your own files. Move big ones to another drive, or delete what you don't need."
APPS = "An app's own files and settings. Clear things out from inside the app, not by deleting this folder."

# What we know by name: (key, name, where it lives, what you can do about it). ~ is your home, {m} the top of the drive.
# When one place sits inside another (Alpaca inside "Flatpak apps' own files"), it only counts for the inner one.
KNOWN = [
    ("timeshift", "System snapshots (Timeshift)", ["{m}/timeshift"], ""),  # (snapshot_tip writes this one)
    ("trash", "The Trash", ["~/.local/share/Trash"], "Have a look, then empty it. After that it's gone for good."),
    ("steam", "Steam and its games", ["~/.steam", "~/.local/share/Steam", "~/.var/app/com.valvesoftware.Steam"],
     "In Steam: Settings → Storage. Uninstall what you don't play, or move games to another drive."),
    ("ai", "AI models", ["~/.ollama", "/usr/share/ollama", "~/.var/app/com.jeffser.Alpaca", "~/.cache/huggingface", "~/.lmstudio"],
     "Delete the models you don't use in the app you got them with."),
    ("vm", "Virtual machines", ["~/VirtualBox VMs", "~/.local/share/gnome-boxes", "~/.var/app/org.gnome.Boxes", "/var/lib/libvirt"],
     "Delete old ones in the app you made them with, or move them to another drive."),
    ("wine", "Windows programs", ["~/.wine", "~/.local/share/bottles", "~/.var/app/com.usebottles.bottles"],
     "Uninstall what you don't use in Wine or Bottles."),
    ("docker", "Docker", ["/var/lib/docker", "~/.local/share/docker", "~/.local/share/containers"],
     "In a terminal, “docker system prune” clears what isn't in use. It asks first."),
    ("android", "Android development", ["~/Android", "~/.android", "~/.gradle"],
     "In Android Studio: delete emulators and Android versions you don't use."),
    ("flatpak", "Flatpak apps", ["/var/lib/flatpak", "~/.local/share/flatpak"],
     "Remove apps you don't use in Software Manager. In a terminal, “flatpak uninstall --unused” clears leftovers. It asks first."),
    ("appdata", "Flatpak apps' own files", ["~/.var/app"], APPS),
    ("cache", "Temporary files", ["~/.cache"],
     "Apps make these again when they need them. Close your apps, then delete what's inside the folder."),
    ("packages", "Installers left over from updates", ["/var/cache/apt"], "Not needed any more. In a terminal: sudo apt clean"),
    ("logs", "System logs", ["/var/log"], "To keep only the newest, in a terminal: sudo journalctl --vacuum-size=200M"),
]


# ---------------------------------------------------------------- how full
def level(free, total):
    """'ok', 'warn' or 'bad'. A tenth left is a warning, but nobody needs one with 90 GB to spare."""
    if free < min(total * 0.03, 2 * GB):
        return "bad"
    return "warn" if free < min(total * 0.10, 10 * GB) else "ok"


def _room(mount):
    """(total, used, free for you) in bytes, or None."""
    if su.FAKE:
        v = su.read("/fake/space/" + (mount.strip("/") or "root")).split()
        return tuple(int(x) for x in v) if len(v) == 3 else None
    try:
        s = os.statvfs(mount)
    except OSError:
        return None
    return (s.f_blocks * s.f_frsize, (s.f_blocks - s.f_bfree) * s.f_frsize, s.f_bavail * s.f_frsize) if s.f_blocks else None


def drives():
    """The drives Linux lives on: [{mount, tops, name, total, used, free, level}]. tops: every watched folder that's on it
    (with btrfs, / and /home are two mounts sharing one drive's space)."""
    on = {}
    for line in su.read("/proc/self/mounts").splitlines():
        p = line.split()
        if len(p) >= 4 and p[1] in WATCHED and p[2] in REAL and "ro" not in p[3].split(","):
            on[p[1]] = p[0]  # the last one wins, like it does for Linux
    out = {}
    for m in WATCHED:
        if m not in on:
            continue
        if on[m] in out:
            out[on[m]]["tops"].append(m)
            continue
        r = _room(m)
        if r:
            out[on[m]] = {"mount": m, "tops": [m], "name": NAMES[m], "total": r[0], "used": r[1], "free": r[2], "level": level(r[2], r[0])}
    return list(out.values())


NAMES = {"/": "Your Linux drive", "/home": "The drive with your files (/home)", "/var": "The system data drive (/var)",
         "/boot": "The startup drive (/boot)"}


# ---------------------------------------------------------------- what's filling it
def measure(tops):
    """({folder: bytes}, [folders we weren't allowed into]). Can take minutes, so it goes last in line for the drive."""
    rc, out, err = su.run(["nice", "-n", "19", "ionice", "-c", "3", "du", "-x", "-0", "-B1", "-d", DEPTH, "--", *tops],
                          timeout=LONGEST, errors="replace")
    sizes = {}
    for line in out.split("\0"):
        n, tab, path = line.partition("\t")
        if tab and n.isdigit():
            sizes[path] = int(n)
    if not sizes:
        raise RuntimeError("It took too long." if rc == 124 else (err.strip().splitlines() or ["Couldn't look."])[-1])
    return sizes, [x.split("'")[1] for x in err.splitlines() if "ermission denied" in x and x.count("'") >= 2]


def _inside(path, top):
    return path == top or path.startswith(top.rstrip("/") + "/")


def _own(path, claimed, sizes):
    """A folder's size without the claimed folders inside it."""
    inner = [c for c in claimed if c != path and _inside(c, path)]
    top_most = [c for c in inner if not any(c != d and _inside(c, d) for d in inner)]
    return max(0, sizes[path] - sum(sizes[c] for c in top_most))


def explain(drive, sizes, denied=(), home=None, snapshots=()):
    """Turn folder sizes into things you know: [{key, name, size, tip, open, normal}], biggest first.
    open: a folder or 'timeshift'. normal: it belongs there, so it's never the one to blame."""
    home, tops = home or su.HOME, drive["tops"]
    whose, rows = {}, {}  # folder -> key, key -> row
    for key, name, places, tip in KNOWN:
        for p in places:
            for top in tops if "{m}" in p else tops[:1]:
                p2 = p.replace("{m}", top.rstrip("/")).replace("~", home, 1) if p[0] in "~{" else p
                if p2 in sizes:
                    whose[p2] = key
                    rows.setdefault(key, {"key": key, "name": name, "size": 0, "tip": tip, "open": p2, "normal": False})
    if home in sizes:
        for p in sizes:
            if os.path.dirname(p) == home and p not in whose:
                hidden = os.path.basename(p).startswith(".")
                whose[p] = p
                rows[p] = {"key": p, "name": ("~/" if hidden else "") + os.path.basename(p) + ("" if hidden else " folder"), "size": 0,
                           "tip": APPS if hidden else YOURS, "open": p, "normal": False}
        whose[home] = "loose"
        rows["loose"] = {"key": "loose", "name": "Files loose in your home folder", "size": 0, "tip": YOURS, "open": home, "normal": False}
    others = os.path.dirname(home)
    if others in sizes and others != "/":
        whose[others] = "others"
        rows["others"] = {"key": "others", "name": "Other people's home folders", "size": 0, "open": None, "normal": False,
                          "tip": "Files of the other accounts on this PC."}
    for p, key in whose.items():
        rows[key]["size"] += _own(p, whose, sizes)
    if "timeshift" in rows:
        rows["timeshift"].update(open="timeshift", tip=snapshot_tip(snapshots, _homes_in(sizes, tops)))
    if "trash" in rows:
        rows["trash"]["open"] = "trash:///"
    seen = sum(sizes[t] for t in tops if t in sizes)
    boot = drive["mount"] == "/boot"
    rows["system"] = {"key": "system", "size": max(0, seen - sum(r["size"] for r in rows.values())), "open": None, "normal": not boot,
                      "name": "Old and new Linux kernels" if boot else "Linux itself and your programs",
                      "tip": "In Update Manager: View → Linux Kernels. Remove old ones, and keep the two newest." if boot else
                             "This is normal. Remove programs you don't use in Software Manager."}
    unseen = drive["used"] - seen
    if unseen > max(GB, drive["used"] * 0.03):  # (a little is always the drive's own bookkeeping)
        names = [d for d in denied if not _inside(d, home)][:3]
        closed = any(_inside(d, t.rstrip("/") + "/timeshift") for d in denied for t in tops)
        rows["unseen"] = {"key": "unseen", "name": "Only the administrator can look here", "size": unseen, "open": None, "normal": False,
                          "tip": "For example " + ", ".join(names) + "." if names else "Tech Station looks as you, so some folders stay closed to it."}
        if closed:  # its snapshots are nearly always the biggest thing we can't see
            size = unseen + rows.pop("timeshift", {"size": 0})["size"]
            rows["unseen"].update(key="timeshift", name="Mostly system snapshots (Timeshift)", size=size, open="timeshift",
                                  tip="Only the administrator can look in there, so this is a good guess. " + snapshot_tip(snapshots))
    return sorted((r for r in rows.values() if r["size"] > 0), key=lambda r: -r["size"])


def _homes_in(sizes, tops):
    """Bytes of people's own files inside the snapshots: Timeshift copies those too if you ask it to."""
    return sum(n for p, n in sizes.items() for t in tops
               if _inside(p, t.rstrip("/") + "/timeshift/snapshots") and p.endswith("/localhost/home"))


def snapshot_tip(names, homes=0):
    if homes > 2 * GB:
        what = (f"About {su.human(homes)} of it is a copy of home folders. In Timeshift: Settings → Users → Exclude All, "
                "then delete this snapshot and make a new one. ")
    elif len(names) > 2:
        what = f"There are {len(names)}. Delete the oldest ones in Timeshift, and keep the newest one or two. "
    else:
        what = "Even one is a full copy of the system. In Timeshift, Settings → Location can put them on another drive. "
    return what + "Always delete them in Timeshift, never the folder itself."


def look(drive):
    """Measure one drive and explain it. Run it in the background."""
    sizes, denied = measure(drive["tops"])
    snaps = [n for t in drive["tops"] for n in su.listdir(t.rstrip("/") + "/timeshift/snapshots")]
    return explain(drive, sizes, denied, snapshots=snaps)


def culprits(rows, most=2):
    """The ones worth naming: big, and something you can do something about."""
    big = [r for r in rows if not r["normal"] and r["key"] != "unseen" and r["size"] >= GB]
    return big[:most]


def blame(rows):
    """'System snapshots (Timeshift): 42.0 GB · Steam and its games: 16.0 GB', or ''."""
    return " · ".join(f"{r['name']}: {su.human(r['size'])}" for r in culprits(rows))


# ---------------------------------------------------------------- keeping an eye on it
class Watch:
    """Checked every few seconds (that part costs nothing). Only looks through folders when a drive runs low, or when you ask."""

    def __init__(self):
        self.drives, self.found, self.looking = [], {}, set()  # found: mount -> (when, rows or an error)
        self._told = {}

    def check(self):
        """True if a drive got better or worse since last time."""
        before = [(d["mount"], d["level"]) for d in self.drives]
        self.drives = drives()
        return before != [(d["mount"], d["level"]) for d in self.drives]

    def news(self):
        """Drives that just got worse. Says each thing once, and forgets it when there's clearly room again."""
        out = []
        for d in self.drives:
            m, now = d["mount"], RANK[d["level"]]
            if now > self._told.get(m, 0):
                self._told[m] = now
                out.append(d)
            elif not now and level(d["free"] / 1.2, d["total"]) == "ok":  # not on every wobble around the line
                self._told.pop(m, None)
        return out

    def low(self):
        return sorted((d for d in self.drives if d["level"] != "ok"), key=lambda d: -RANK[d["level"]])

    def start(self, drive):
        """True if it's yours to look at (nobody else is already)."""
        if drive["mount"] in self.looking:
            return False
        self.looking.add(drive["mount"])
        return True

    def finish(self, drive, result):
        self.looking.discard(drive["mount"])
        self.found[drive["mount"]] = (time.time(), result)

    def rows(self, mount):
        r = self.found.get(mount, (0, None))[1]
        return r if isinstance(r, list) else []


def title(d):
    left = su.human(d["free"]) + " left"
    if d["free"] < 50 * 10**6:
        return f"{d['name']} is full"
    return f"{d['name']} is {'almost full' if d['level'] == 'bad' else 'getting full'}: {left}"


def detail(d, rows, looking=False):
    """The line under it: who's to blame, or what happens if you leave it."""
    who = blame(rows)
    if who:
        return "Biggest: " + who + "."
    if looking:
        return "Looking for what's filling it. This can take a few minutes."
    return "Updates and apps can fail when it runs out. See what's using it."


def notices(watch):
    """For Home: [(level, title, detail, page)]."""
    return [(d["level"], title(d), detail(d, watch.rows(d["mount"]), d["mount"] in watch.looking), "drives") for d in watch.low()]
