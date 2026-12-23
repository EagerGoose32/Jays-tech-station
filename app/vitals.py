"""The Health page's memory: CPU and GPU temperature, how busy the CPU is and how full the memory is, noted every
few seconds while Tech Station runs (in the tray too), for the last hour. It lives in memory only: nothing is
written to disk, and it's gone when you quit. No GTK in here, so it's easy to test."""
import collections
import re
import time

import sysutil as su

EVERY = 10          # seconds between notes
KEEP = 3600         # how far back it remembers
GAP = 45            # a longer silence than this (the PC slept) is a hole in the graph, not a line across it
GPU_NAP = 30        # laptops: ask a graphics card that likes to sleep less often, so asking doesn't keep it up
HWMON = "/sys/class/hwmon"
CPU_CHIPS = {"coretemp": ("Package",), "k10temp": ("Tctl", "Tdie"), "zenpower": ("Tctl", "Tdie"), "cpu_thermal": ("",)}
KEYS = ("cpu_t", "gpu_t", "cpu", "ram")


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


def gpu_quick():
    """{temp, util, power} of the NVIDIA card, or None (no card, no driver, or asleep: asking would wake it)."""
    there, asleep, _naps = nvidia()
    if asleep or not (there or su.FAKE):
        return None
    rc, out, _ = su.run(["nvidia-smi", "--query-gpu=temperature.gpu,utilization.gpu,power.draw",
                         "--format=csv,noheader,nounits"], timeout=4)
    p = [x.strip() for x in out.strip().splitlines()[0].split(",")] if rc == 0 and out.strip() else []
    return {"temp": p[0], "util": p[1], "power": p[2]} if len(p) >= 3 else None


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


# ------------------------------------------------------------------ remembering
class History:
    def __init__(self):
        self.notes = collections.deque()  # (when, {key: value or None})
        self._ticks, self._gpu_at = None, 0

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
        self.add(now, {"cpu_t": cpu_temp(), "gpu_t": self._gpu(now), "cpu": busy, "ram": ram_used(su.read("/proc/meminfo"))})

    def _gpu(self, now):
        there, asleep, naps = nvidia()
        if not there and not su.FAKE:
            return _temp("gpu", {"amdgpu": ("edge", "")})
        if asleep:
            return None
        if naps and now - self._gpu_at < GPU_NAP:
            return self.notes[-1][1].get("gpu_t") if self.notes else None
        self._gpu_at = now
        g = gpu_quick()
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
