"""Health over weeks and months. Two small things are kept:

  health.json (yours)     per day, how warm the CPU and GPU ran at each workload, and how fast the fans turned
  drives.json (the PC's)  once a day, what each built-in drive says about its own wear. Written by a tiny read-only
                          background job, only if you switched it on (root/jays-tech-station-drivelog)

Comparing at the same workload is the trick: "it's warmer than last month" means nothing if you gamed more this month.
No GTK in here."""
import collections
import datetime as dt
import json
import os

import sysutil as su

FILE = os.path.join(su.HOME, ".local", "share", "jays-tech-station", "health.json")
DRIVES = "/var/lib/jays-tech-station/drives.json"
KEEP_DAYS = 800
LOADS = [("idle", 0, 15, "Doing nothing"), ("light", 15, 40, "Light use"), ("busy", 40, 75, "Working"), ("full", 75, 101, "Flat out")]
SETTLED = 6         # notes in a row at the same workload before it counts: heat lags behind the work
WINDOW = 14         # days compared at each end
ENOUGH = 60         # notes (10 minutes) needed at each end


def load_of(busy):
    return next((k for k, lo, hi, _n in LOADS if busy is not None and lo <= busy < hi), None)


# ------------------------------------------------------------------ writing it down
class Diary:
    """Feed it every note; it keeps a day's averages and saves now and then."""

    def __init__(self, path=FILE):
        self.path, self.recent = path, collections.deque(maxlen=SETTLED)
        self.data, self.dirty = self._load(), False

    def _load(self):
        try:
            with open(self.path) as f:
                d = json.load(f)
            if isinstance(d.get("days"), dict):
                d.setdefault("cleaned", [])
                return d
        except (OSError, ValueError, AttributeError):
            pass
        return {"days": {}, "cleaned": []}

    def note(self, now, v):
        load = load_of(v.get("cpu"))
        self.recent.append(load)
        if load is None or len(self.recent) < SETTLED or len(set(self.recent)) > 1:
            return
        for key in ("cpu_t", "gpu_t", "fan"):
            if v.get(key) is not None:
                day = self.data["days"].setdefault(dt.date.fromtimestamp(now).isoformat(), {})
                n, total = day.setdefault(key, {}).get(load, (0, 0))
                day[key][load] = [n + 1, round(total + v[key], 1)]
                self.dirty = True

    def save(self):
        if not self.dirty:
            return
        days = self.data["days"]
        for old in sorted(days)[:-KEEP_DAYS]:
            del days[old]
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = f"{self.path}.{os.getpid()}.tmp"
        with open(tmp, "w") as f:
            json.dump(self.data, f, separators=(",", ":"))
        os.replace(tmp, self.path)
        self.dirty = False

    def cleaned(self, today=None):
        """You cleaned it or changed the paste: start comparing from here."""
        day = (today or dt.date.today()).isoformat()
        if day not in self.data["cleaned"]:
            self.data["cleaned"].append(day)
        self.dirty = True
        self.save()


# ------------------------------------------------------------------ reading it back: cooling
def _mean(days, names, key, load):
    n = total = 0
    for d in names:
        a, b = days[d].get(key, {}).get(load, (0, 0))
        n, total = n + a, total + b
    return (total / n, n) if n else (None, 0)


def cooling(data, today=None):
    """Same workload, then and now. {"since", "ready" (date it can compare, or None), "rows": [(load name, key, then,
    now)], "level", "title", "text"}"""
    today = today or dt.date.today()
    since = max(data.get("cleaned") or [""])
    days = {d: v for d, v in data["days"].items() if d >= since}  # the day itself counts as after
    out = {"since": min(days) if days else None, "ready": None, "rows": [], "level": "info", "title": "Nothing to compare yet",
           "text": "It needs a few weeks of ordinary use first."}
    if not days:
        return out
    first = dt.date.fromisoformat(out["since"])
    ready = first + dt.timedelta(days=2 * WINDOW)
    if today < ready:
        out.update(ready=ready.isoformat(), title="Still learning what's normal for this PC",
                   text=f"Started {first:%b %-d}. The first comparison is ready around {ready:%b %-d}, if it's used now and then.")
        return out
    iso = dt.timedelta(days=WINDOW)
    then = [d for d in days if d < (first + iso).isoformat()]
    now = [d for d in days if d > (today - iso).isoformat()]
    for load, _lo, _hi, name in LOADS:
        for key in ("cpu_t", "gpu_t", "fan"):
            (a, na), (b, nb) = _mean(days, then, key, load), _mean(days, now, key, load)
            if na >= ENOUGH and nb >= ENOUGH:
                out["rows"].append((name, key, a, b))
    heat = [(b - a, n) for n, k, a, b in out["rows"] if k == "cpu_t"]
    fans = [((b - a) / a, n) for n, k, a, b in out["rows"] if k == "fan" and a > 500]
    if not heat:
        out["text"] = "It hasn't been used in the same way at both ends yet, so there's nothing fair to compare."
        return out
    worst, where = max(heat)
    fan = max(fans)[0] if fans else 0
    if worst >= 8:
        out.update(level="warn", title=f"Cooling has got worse: {worst:.0f}° hotter at the same work", text=f"Biggest difference: {where.lower()}. "
                   "Usually it's dust. Clean the vents and fans, and if that doesn't bring it back, the thermal paste is next. (A much warmer room "
                   "does this too.)")
    elif fan >= 0.15 and worst >= 4:
        out.update(level="warn", title=f"{worst:.0f}° hotter, with the fans working {fan * 100:.0f}% harder", text="That's dust or tired thermal paste, "
                   "not just a warm room. Clean the vents and fans first.")
    elif fan >= 0.15:
        out.update(level="info", title=f"The fans work {fan * 100:.0f}% harder for the same temperature", text="That's often the first sign of dust, "
                   "before anything gets hotter. A good moment to clean it.")
    elif worst >= 4:
        out.update(level="info", title=f"A little warmer than it was ({worst:.0f}°)", text="Could be the room, could be the first dust. Nothing to do yet.")
    elif min(heat)[0] <= -5:
        out.update(level="ok", title=f"Cooler than it was: {-min(heat)[0]:.0f}° at the same work", text="Whatever you did, it worked.")
    else:
        out.update(level="ok", title="Cooling is as good as it was", text="Same work, same temperature.")
    return out


def daily(data, key, load, today=None):
    """[(when, value)]: one point per day it was used that way, for the graph."""
    out = []
    for d in sorted(data["days"]):
        n, total = data["days"][d].get(key, {}).get(load, (0, 0))
        if n >= SETTLED:
            out.append((dt.datetime.fromisoformat(d + "T12:00").timestamp(), total / n))
    return out


# ------------------------------------------------------------------ reading it back: drives
def drives():
    """[{model, kind, name, log: [[day, life left %, TB written, hours, bad spots]]}] or []."""
    try:
        d = json.loads(su.read(DRIVES) or "{}")
        return [x for x in d.get("drives", {}).values() if x.get("log")]
    except (ValueError, AttributeError):
        return []


def outlook(log, today=None):
    """(level, headline, text) for one drive's history. Life left counts down in whole percents, so it takes a while before a
    prediction means anything."""
    today = today or dt.date.today()
    day, life, tb, _hours, bad = log[-1]
    first = log[0]
    if bad and bad > (first[4] or 0):
        return "bad", f"New bad spots: {first[4] or 0} → {bad}", "It's starting to fail. Back up what's on it now and plan to replace it."
    if bad:
        return "warn", f"{bad} bad spot{'s' if bad != 1 else ''}, no new ones", "Keep a backup, and look here now and then: a growing number means " \
                                                                             "it's on its way out."
    if life is None:
        return "ok", "No bad spots", "This drive doesn't say how much life it has left."
    head = f"{life}% life left"
    used = [r for r in log if r[1] is not None]
    a = used[0]
    days = (dt.date.fromisoformat(day) - dt.date.fromisoformat(a[0])).days
    wore = a[1] - life
    text = []
    if days < 30 or wore < 1:
        text.append(f"No wear seen in {days} days." if days >= 30 else f"Watching since {dt.date.fromisoformat(a[0]):%b %-d}. A forecast "
                                                                        "needs about a month.")
        level = "warn" if life <= 20 else "ok"
    else:
        left = max(0, life - 10) / (wore / days)
        when = today + dt.timedelta(days=min(left, 20 * 365))
        level = "warn" if life <= 20 or left < 180 else "info" if left < 730 else "ok"
        text.append(f"It lost {wore}% in {days} days. " + (
            "It's down to its last 10%: replace it soon." if life <= 10 else
            "At this rate it lasts more than ten years." if left > 3650 else f"At this rate it's down to 10% around {when:%B %Y}: plan to replace it "
                                                                             "by then."))
    if tb and used[0][2] is not None and days >= 7 and tb > used[0][2]:
        text.append(f"About {(tb - used[0][2]) * 1000 / days:.0f} GB written a day.")
    if wore >= 1 and days >= 30:
        text.append("Drives often outlive this number, but don't bet your files on it.")
    return level, head, " ".join(text)
