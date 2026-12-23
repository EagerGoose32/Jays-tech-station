"""The Health page's memory: CPU and GPU temperature, how busy the CPU is and how full the memory is, noted every
few seconds while Tech Station runs (in the tray too), for the last hour, plus which apps were behind it. All of that lives
in memory only and is gone when you quit; the only thing kept is each day's average temperature per workload (longterm.py).
No GTK in here, so it's easy to test."""
import collections
import re
import time

import apps
import slowdown
import sysutil as su

EVERY = 10          # seconds between notes
KEEP = 3600         # how far back it remembers
GAP = 45            # a longer silence than this (the PC slept) is a hole in the graph, not a line across it
APPS_EVERY = 30     # seconds between looks at the apps
TRACK_EVERY = 300   # seconds between notes for "which app keeps growing", kept for…
TRACK_KEEP = 6 * 3600
GPU_NAP = 30        # laptops: ask a graphics card that likes to sleep less often, so asking doesn't keep it up
HWMON = "/sys/class/hwmon"
CPU_CHIPS = {"coretemp": ("Package",), "k10temp": ("Tctl", "Tdie"), "zenpower": ("Tctl", "Tdie"), "cpu_thermal": ("",)}
SMI = ["temperature.gpu", "utilization.gpu", "power.draw"]
SMI_MORE = ["clocks_throttle_reasons.active", "memory.used", "memory.total"]


# ------------------------------------------------------------------ reading the sensors
def hwmon():
    """[(chip, label, kind, value)] from /sys/class/hwmon. kind: 'temp' (°C) or 'fan' (RPM)."""
    out = []
    for h in su.listdir(HWMON):
        d = f"{HWMON}/{h}"
        chip = su.read(f"{d}/name")
        for f in su.listdir(d):
            if f.endswith("_input") and f.startswith(("temp", "fan")):
                try:
                    v = int(su.read(f"{d}/{f}"))
                except ValueError:
                    continue
                lab = su.read(f"{d}/{f.replace('_input', '_label')}") or f.split("_")[0]
                out.append((chip, lab, "temp", v / 1000) if f.startswith("temp") else (chip, lab, "fan", v))
    return out


def _sensor(chips):
    """The file of the first matching temperature sensor. chips: {chip name: label starts}, best label first."""
    for h in su.listdir(HWMON):
        d = f"{HWMON}/{h}"
        starts = chips.get(su.read(f"{d}/name").strip())
        if starts is None:
            continue
        temps = [f for f in su.listdir(d) if re.fullmatch(r"temp\d+_input", f)]
        for want in starts:
            for f in temps:
                if su.read(f"{d}/{f.replace('_input', '_label')}").startswith(want):
                    return f"{d}/{f}"
    return None


_paths = {}


def _temp(what, chips):
    """Read one sensor, remembering where it is (hwmon numbers can change, so look again if it stops answering)."""
    for _try in (1, 2):
        path = _paths.get(what) or _sensor(chips)
        if not path:
            return None
        try:
            v = int(su.read(path)) / 1000
            _paths[what] = path
            return v
        except ValueError:
            _paths.pop(what, None)
    return None


def cpu_temp():
    return _temp("cpu", CPU_CHIPS)


def nvidia():
    """(there's an NVIDIA card, it's asleep, it's allowed to fall asleep). Reading this never wakes it."""
    base, states, naps = "/sys/bus/pci/devices", [], False
    for d in su.listdir(base):
        if su.read(f"{base}/{d}/vendor").strip() == "0x10de" and su.read(f"{base}/{d}/class").startswith("0x03"):
            states.append(su.read(f"{base}/{d}/power/runtime_status").strip())
            naps = naps or su.read(f"{base}/{d}/power/control").strip() == "auto"
    return bool(states), bool(states) and all(s == "suspended" for s in states), naps


def fan_speed():
    """The fastest fan's RPM, or None when no fan reports."""
    if "fans" not in _paths:
        _paths["fans"] = [f"{HWMON}/{h}/{f}" for h in su.listdir(HWMON) for f in su.listdir(f"{HWMON}/{h}")
                          if re.fullmatch(r"fan\d+_input", f)]
    v = [_number(su.read(p)) for p in _paths["fans"]]
    return max((x for x in v if x is not None), default=None)


def gpu_quick():
    """{temp, util, power, why, used, total} of the NVIDIA card, or None (no card, no driver, or asleep: asking would wake
    it). why: the driver's reasons for holding it back, as bits. used/total: its own memory in MB."""
    there, asleep, _naps = nvidia()
    if asleep or not (there or su.FAKE):
        return None
    for more in ([], SMI_MORE)[:1 if _paths.get("old smi") else 2][::-1]:  # a driver that doesn't know a word refuses the lot
        rc, out, _ = su.run(["nvidia-smi", "--query-gpu=" + ",".join(SMI + more), "--format=csv,noheader,nounits"], timeout=4)
        p = [x.strip() for x in out.strip().splitlines()[0].split(",")] if rc == 0 and out.strip() else []
        if len(p) == len(SMI + more):
            g = {"temp": p[0], "util": p[1], "power": p[2], "why": None, "used": None, "total": None}
            if more:
                g.update(why=int(p[3], 16) if re.fullmatch(r"0x[0-9a-fA-F]+", p[3]) else None, used=_number(p[4]), total=_number(p[5]))
            else:
                _paths["old smi"] = True
            return g
    return None


def _number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def cpu_ticks(text):
    """(busy, total) from /proc/stat, or None."""
    m = re.match(r"cpu\s+([\d ]+)", text)
    if not m:
        return None
    t = [int(x) for x in m.group(1).split()][:8]  # the last two (guests) are already counted in the first two
    return sum(t) - sum(t[3:5]), sum(t)


def ram_used(text):
    """Percent of memory in use, from /proc/meminfo, or None."""
    kb = {k: int(v) for k, v in re.findall(r"^(MemTotal|MemAvailable):\s+(\d+)", text, re.M)}
    return 100 * (1 - kb["MemAvailable"] / kb["MemTotal"]) if len(kb) == 2 and kb["MemTotal"] else None


def swap_left(text):
    """Percent of swap still free, 0 when there's none."""
    kb = {k: int(v) for k, v in re.findall(r"^(SwapTotal|SwapFree):\s+(\d+)", text, re.M)}
    return 100 * kb.get("SwapFree", 0) / kb["SwapTotal"] if kb.get("SwapTotal") else 0


# ------------------------------------------------------------------ remembering
class History:
    def __init__(self, diary=None):
        self.notes = collections.deque()  # (when, {key: value or None})
        self.apps = collections.deque()   # (when, {app: [percent of the CPU, bytes of memory]}): the biggest ones
        self.track = collections.deque()  # (when, {app: bytes}): every few minutes, for hours
        self.diary, self.full = diary, False  # full: memory is about to run out
        self._ticks, self._gpu_at, self._gpu_why, self._heat, self._meter = None, 0, None, None, apps.Meter()

    def add(self, now, values):
        self.notes.append((now, values))
        while self.notes and self.notes[0][0] < now - KEEP:
            self.notes.popleft()

    def take(self, now=None):
        """Read everything once and note it down. Not on the GTK thread: nvidia-smi can take a second."""
        now = now or time.time()
        ticks, busy = cpu_ticks(su.read("/proc/stat")), None
        if ticks and self._ticks and ticks[1] > self._ticks[1]:
            busy = 100 * (ticks[0] - self._ticks[0]) / (ticks[1] - self._ticks[1])
        self._ticks = ticks
        mem, heat = su.read("/proc/meminfo"), slowdown.heat_events()
        note = {"cpu_t": cpu_temp(), "gpu_t": self._gpu(now), "cpu": busy, "ram": ram_used(mem), "fan": fan_speed(),
                "cpu_slow": slowdown.cpu(busy, self._heat, heat), "gpu_slow": self._gpu_why}
        self._heat = heat
        self.add(now, note)
        self._look_at_apps(now, ticks)
        self.full = apps.nearly_full([(t, v["ram"]) for t, v in list(self.notes)[-12:] if v.get("ram") is not None and now - t < 130],
                                     swap_left(mem))
        if self.diary is not None:
            self.diary.note(now, note)

    def _look_at_apps(self, now, ticks):
        if self.apps and now - self.apps[-1][0] < APPS_EVERY - 1:
            return
        found = self._meter.take(ticks[1] if ticks else None)
        if not found:
            return
        big = {n for by in (0, 1) for n, _v in apps.top(found, by, 6)}
        self.apps.append((now, {n: found[n] for n in big}))
        while self.apps[0][0] < now - KEEP:
            self.apps.popleft()
        if not self.track or now - self.track[-1][0] >= TRACK_EVERY - 1:
            self.track.append((now, {n: v for n, v in apps.top(found, 1, 15)}))
            while self.track[0][0] < now - TRACK_KEEP:
                self.track.popleft()

    def at(self, when):
        """What was going on at a moment: (when, note, apps or None), from the closest notes."""
        if not self.notes:
            return None
        t, note = min(list(self.notes), key=lambda n: abs(n[0] - when))
        near = min(list(self.apps), key=lambda n: abs(n[0] - t), default=None)
        return t, note, near[1] if near and abs(near[0] - t) <= APPS_EVERY else None

    def _gpu(self, now):
        there, asleep, naps = nvidia()
        if not there and not su.FAKE:
            return _temp("gpu", {"amdgpu": ("edge", "")})
        if asleep:
            self._gpu_why = None
            return None
        if naps and now - self._gpu_at < GPU_NAP:
            return self.notes[-1][1].get("gpu_t") if self.notes else None
        self._gpu_at = now
        g = gpu_quick()
        self._gpu_why = slowdown.gpu({**g, "util": _number(g["util"])}) if g else None
        return _number(g["temp"]) if g else None

    def lines(self, key):
        """[[(when, value), …], …]: one run per unbroken stretch."""
        runs, last = [], None
        for when, v in list(self.notes):
            x = v.get(key)
            if x is None:
                last = None
                continue
            if last is None or when - last > GAP:
                runs.append([])
            runs[-1].append((when, x))
            last = when
        return runs

    def peak(self, key):
        """(value, when) of the highest, or None."""
        pts = [p for run in self.lines(key) for p in run]
        return max(((v, t) for t, v in pts), default=None)
