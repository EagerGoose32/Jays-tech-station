"""ddrescue mapfiles: read them, sum them, and draw them as a sector map."""
import glob
import os

from gi.repository import Gtk

import sysutil as su

def rescues_dir():
    return su.repair_dir("Rescues")
COLORS = {"+": (0.16, 0.78, 0.48), "?": (0.30, 0.30, 0.36), "*": (0.95, 0.66, 0.15), "/": (0.95, 0.50, 0.15),
          "-": (0.90, 0.24, 0.27)}
WORST = "-/*?+"  # a cell shows the worst status found inside it
NAMES = {"+": "copied", "?": "not tried yet", "*": "needs another look", "/": "needs another look",
         "-": "unreadable"}


def read_map(path):
    """[(pos, size, status)] from a ddrescue mapfile (empty if missing)."""
    rows = []
    try:
        with open(path) as f:
            lines = [l.split() for l in f if l.strip() and not l.startswith("#")]
    except OSError:
        return rows
    for r in lines[1:]:
        try:
            rows.append((int(r[0], 0), int(r[1], 0), r[2]))
        except (ValueError, IndexError):
            pass
    return rows


def summary(rows):
    out = dict.fromkeys(COLORS, 0)
    for _p, s, st in rows:
        if st in out:
            out[st] += s
    return out


def cells(rows, total, n):
    """Status for each of n equal slices of the drive."""
    res = ["?"] * n
    if not total:
        return res
    best = [None] * n
    for pos, size, st in rows:
        a = int(pos * n / total)
        b = min(n - 1, int(max(pos, pos + size - 1) * n / total))
        for i in range(a, b + 1):
            if best[i] is None or WORST.index(st) < WORST.index(best[i]):
                best[i] = st
    return [b or "?" for b in best]


def images():
    """Rescue images with their maps, newest first."""
    out = []
    for img in sorted(glob.glob(os.path.join(rescues_dir(), "*.img")), key=os.path.getmtime, reverse=True):
        mp = img[:-4] + ".map"
        rows = read_map(mp)
        total = max((p + s for p, s, _ in rows), default=os.path.getsize(img))
        out.append({"image": img, "map": mp, "rows": rows, "total": total, "sum": summary(rows)})
    return out


class SectorMap(Gtk.DrawingArea):
    """A grid of little squares, one per slice of the drive: green copied, red unreadable…"""

    def __init__(self, height=150):
        super().__init__()
        self.rows, self.total = [], 0
        self.set_size_request(-1, height)
        self.connect("draw", self._draw)

    def set_map(self, rows, total):
        self.rows, self.total = rows, total
        self.queue_draw()

    def _draw(self, _w, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        size = 9
        cols = max(1, (w + 2) // (size + 2))
        nrows = max(1, (h + 2) // (size + 2))
        n = cols * nrows
        st = cells(self.rows, self.total, n) if self.rows else ["?"] * n
        for i, s in enumerate(st):
            x, y = (i % cols) * (size + 2), (i // cols) * (size + 2)
            cr.set_source_rgb(*COLORS[s])
            cr.rectangle(x, y, size, size)
            cr.fill()
        return False


def legend(sums=None):
    box = Gtk.Box(spacing=14)
    for k in ("+", "?", "*", "-"):
        sw = Gtk.DrawingArea()
        sw.set_size_request(10, 10)
        sw.connect("draw", lambda _w, cr, k=k: (cr.set_source_rgb(*COLORS[k]), cr.rectangle(0, 0, 10, 10),
                                                 cr.fill(), False)[3])
        lab = NAMES[k] + (f" {su.human(sums[k] + (sums['/'] if k == '*' else 0))}" if sums else "")
        box.pack_start(sw, False, False, 0)
        box.pack_start(Gtk.Label(label=lab, xalign=0), False, False, 0)
    return box


def mount_readonly(image):
    """Attach the image read-only and mount its partitions. Returns (ok, message)."""
    rc, out, err = su.run(["udisksctl", "loop-setup", "-r", "-f", image], timeout=20)
    if rc != 0:
        return False, (err or out).strip() or "Couldn't open the image."
    loop = out.strip().rstrip(".").split()[-1]  # "Mapped file X as /dev/loop7."
    import time
    time.sleep(1.2)
    rc, out, _ = su.run(["lsblk", "-nrpo", "NAME,FSTYPE", loop], timeout=5)
    mounted = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] not in ("swap",):
            r2, o2, e2 = su.run(["udisksctl", "mount", "-b", parts[0], "-o", "ro"], timeout=20)
            if r2 == 0 and " at " in o2:
                mounted.append(o2.strip().split(" at ", 1)[1].rstrip("."))
    for m in mounted:
        su.run(["xdg-open", m], timeout=3)
    if not mounted:
        return True, f"Opened as {loop}, but no readable partitions mounted (the damage may be in the file system)."
    return True, f"Opened read-only as {loop}: " + ", ".join(mounted)


def human_pct(n, total):
    return f"{n * 100 / total:.{0 if n in (0, total) else 2}f}%" if total else "–"

