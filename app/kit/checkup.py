#!/usr/bin/env python3
"""The 3-minute checkup: works this PC hard for a moment and sees how it copes. Runs from Tech Station's Health page, or
from the toolkit stick on somebody else's PC (python3 checkup.py). Needs nothing but Python.

  a quiet moment     how warm it is doing nothing
  drive              reads (and as a normal user, writes and deletes one 256 MB file) to see how fast it is
  memory             fills part of the free memory with patterns and checks they come back right
  processor          all cores flat out, checking every answer: a wrong one means unstable hardware
  cooling down       how fast the heat goes away

It installs nothing and changes no settings. It stops by itself if the PC gets too hot, and when whoever started it goes.
  --json    one JSON line a second, for Tech Station      --quick   a 30-second version, for testing
  --out F   also save the result to F                     --battery run even when it isn't plugged in"""
import datetime
import glob
import hashlib
import json
import mmap
import multiprocessing as mp
import os
import re
import sys
import time

FULL = {"idle": 15, "memory": 20, "cpu": 110, "cool": 30}
QUICK = {"idle": 3, "memory": 4, "cpu": 15, "cool": 5}
TOO_HOT = 100       # °C, for this many seconds in a row, ends the test
HOT_FOR = 10
FILE_MB = 256
MEM_MAX = 2 * 2**30


def rd(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


# ------------------------------------------------------------------ looking at the PC
def cpu_sensor(base="/sys/class/hwmon"):
    want = {"coretemp": "Package", "k10temp": "T", "zenpower": "T", "cpu_thermal": ""}
    for h in sorted(glob.glob(base + "/hwmon*")):
        name = rd(h + "/name")
        if name in want:
            for f in sorted(glob.glob(h + "/temp*_input")):
                if rd(f.replace("_input", "_label")).startswith(want[name]):
                    return f
    return None


def temp(sensor):
    v = rd(sensor) if sensor else ""
    return int(v) / 1000 if v.lstrip("-").isdigit() else None


def mhz():
    v = [int(x) for x in (rd(p) for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")) if x.isdigit()]
    if v:
        return sum(v) / len(v) / 1000
    v = [float(x) for x in re.findall(r"^cpu MHz\s*:\s*([\d.]+)", rd("/proc/cpuinfo"), re.M)]
    return sum(v) / len(v) if v else None


def heat_count():
    """How often the CPU has slowed itself down because of heat (Intel only), or None."""
    v = [int(x) for x in (rd(p) for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/thermal_throttle/*_throttle_count")) if x.isdigit()]
    return sum(v) if v else None


def is_laptop():
    return bool(glob.glob("/sys/class/power_supply/BAT*"))


def plugged_in():
    online = [rd(p) for p in glob.glob("/sys/class/power_supply/*/online")]
    if "1" in online or not is_laptop():
        return True
    return all(rd(b + "/status") != "Discharging" for b in glob.glob("/sys/class/power_supply/BAT*"))


def free_memory():
    m = re.search(r"^MemAvailable:\s+(\d+)", rd("/proc/meminfo"), re.M)
    return int(m.group(1)) * 1024 if m else 0


# ------------------------------------------------------------------ the tests
def _work(i, done, wrong, go, boss):
    """One core's job: the same sum over and over, which must give the same answer every time."""
    os.nice(5)
    block = bytes(range(256)) * 4096  # 1 MiB
    right = hashlib.sha256(block).digest()
    while go.value and os.getppid() == boss:
        if hashlib.sha256(block).digest() != right:
            wrong[i] += 1
        done[i] += 1


def cpu_test(secs, sensor, tell):
    n = os.cpu_count() or 1
    ctx = mp.get_context("fork")
    done, wrong, go = ctx.Array("L", n, lock=False), ctx.Array("L", n, lock=False), ctx.Value("b", 1, lock=False)
    team = [ctx.Process(target=_work, args=(i, done, wrong, go, os.getpid()), daemon=True) for i in range(n)]
    heat0, rows, hot, why = heat_count(), [], 0, None
    for p in team:
        p.start()
    try:
        start = last = time.monotonic()
        before = 0
        while time.monotonic() - start < secs:
            time.sleep(1)
            now, total = time.monotonic(), sum(done)
            rows.append({"t": now - start, "mbs": (total - before) / (now - last), "c": temp(sensor), "mhz": mhz()})
            before, last = total, now
            tell("cpu", secs - (now - start), rows[-1])
            hot = hot + 1 if (rows[-1]["c"] or 0) >= TOO_HOT else 0
            if hot >= HOT_FOR:
                why = "hot"
                break
    finally:
        go.value = 0
        for p in team:
            p.join(2)
            if p.is_alive():
                p.terminate()
    heat1 = heat_count()
    return summary(rows, sum(wrong), None if heat0 is None else heat1 - heat0, why)


def summary(rows, wrong, throttled, stopped):
    """What the seconds add up to. Speed at the start (seconds 3-12) against the last quarter: the drop is what heat and
    power limits cost."""
    def mean(rs, k):
        v = [r[k] for r in rs if r.get(k) is not None]
        return sum(v) / len(v) if v else None
    first = [r for r in rows if 2 < r["t"] <= 12] or rows
    tail = rows[-max(3, len(rows) // 4):]
    a, b = mean(first, "mbs"), mean(tail, "mbs")
    temps = [r["c"] for r in rows if r["c"] is not None]
    return {"seconds": round(rows[-1]["t"]) if rows else 0, "start_mbs": a, "mbs": b,
            "drop_pct": max(0.0, 100 * (1 - b / a)) if a and b else None,
            "peak_c": max(temps) if temps else None, "steady_c": mean(tail, "c"), "mhz_start": mean(first, "mhz"),
            "mhz": mean(tail, "mhz"), "heat_events": throttled, "wrong": wrong, "stopped": stopped}


def memory_test(secs, tell):
    size, piece = min(MEM_MAX, int(free_memory() * 0.3)), 64 * 2**20
    end, bad, checked, rounds = time.monotonic() + secs, 0, 0, 0
    parts = [bytearray(piece) for _ in range(max(1, size // piece))]
    patterns = [b"\x55" * piece, b"\xaa" * piece, os.urandom(2**20) * (piece // 2**20)]
    while time.monotonic() < end or not rounds:
        for pat in patterns:
            for p in parts:
                p[:] = pat
            for p in parts:
                bad += p != pat
                checked += piece
            tell("memory", max(0, end - time.monotonic()), {"gb": checked / 1e9})
            if time.monotonic() >= end and checked >= len(parts) * piece:
                break
        rounds += 1
    return {"gb": len(parts) * piece / 1e9, "checked_gb": checked / 1e9, "bad": bad}


def _direct_read(path, size):
    """MB/s, going round Linux's own cache so it's the drive that gets measured."""
    step = 4 * 2**20
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECT", 0))
    try:
        with mmap.mmap(-1, step) as buf:
            got, t = 0, time.monotonic()
            while got < size:
                n = os.preadv(fd, [buf], got)
                if n <= 0:
                    break
                got += n
            return got / 1e6 / max(1e-6, time.monotonic() - t)
    finally:
        os.close(fd)


def drive_test(tell):
    tell("drive", 10, {})
    size = FILE_MB * 2**20
    if os.geteuid() == 0:  # from the stick: only read, straight from the PC's own drives
        out = []
        for b in sorted(glob.glob("/sys/block/*")):
            name = os.path.basename(b)
            if re.match(r"(sd[a-z]+|nvme\d+n\d+|mmcblk\d+)$", name) and "/usb" not in os.path.realpath(b) and rd(b + "/removable") != "1":
                try:
                    out.append({"name": rd(b + "/device/model") or name, "read": _direct_read("/dev/" + name, size)})
                except OSError as e:
                    out.append({"name": rd(b + "/device/model") or name, "error": str(e)})
        return out
    folder = os.path.expanduser("~")
    st = os.statvfs(folder)
    if st.f_bavail * st.f_frsize < 8 * size:
        return [{"name": "Home folder's drive", "skipped": "too full to test"}]
    path, block = os.path.join(folder, f".tech-station-checkup-{os.getpid()}"), os.urandom(2**20)
    try:
        t = time.monotonic()
        with open(path, "wb") as f:
            for _ in range(FILE_MB):
                f.write(block)
            f.flush()
            os.fsync(f.fileno())
        wrote = size / 1e6 / (time.monotonic() - t)
        try:
            read = _direct_read(path, size)
        except OSError:  # some file systems can't
            read = None
        return [{"name": "Home folder's drive", "write": wrote, "read": read}]
    except OSError as e:
        return [{"name": "Home folder's drive", "error": str(e)}]
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def watch(phase, secs, sensor, tell):
    """Just look at the temperature for a while. Returns [(second, °C)]."""
    out, start = [], time.monotonic()
    while time.monotonic() - start < secs:
        time.sleep(1)
        t = time.monotonic() - start
        out.append((t, temp(sensor)))
        tell(phase, secs - t, {"c": out[-1][1], "mhz": mhz()})
    return [(t, c) for t, c in out if c is not None]


def run(times=None, tell=lambda *_a: None):
    times, sensor = times or FULL, cpu_sensor()
    r = {"when": datetime.datetime.now().isoformat(timespec="seconds"), "laptop": is_laptop(), "threads": os.cpu_count(),
         "full": times is FULL}
    quiet = watch("idle", times["idle"], sensor, tell)
    r["idle_c"] = min((c for _t, c in quiet), default=None)
    r["drives"] = drive_test(tell)
    r["memory"] = memory_test(times["memory"], tell)
    r["cpu"] = cpu_test(times["cpu"], sensor, tell)
    after = watch("cool", times["cool"], sensor, tell)
    r["cooled_c"] = after[-1][1] if after else None
    r["findings"] = [list(f) for f in judge(r)]
    return r


# ------------------------------------------------------------------ what it means
def judge(r):
    """[(ok|info|warn|bad, title, detail)], worst first."""
    out, cpu, mem = [], r.get("cpu") or {}, r.get("memory") or {}
    if cpu.get("wrong"):
        out.append(("bad", "The processor gave wrong answers", f"{cpu['wrong']} sums came out wrong under load. That's unstable hardware: "
                    "an overclock or undervolt that's too much, bad memory, a failing processor or weak power. Undo any overclock, then run "
                    "MemTest86+."))
    if mem.get("bad"):
        out.append(("bad", "Memory didn't give back what was put in", "That causes crashes and damaged files. Run MemTest86+ overnight to be "
                    "sure, then test the sticks one at a time to find the bad one."))
    if cpu.get("stopped") == "hot":
        out.append(("bad", "Stopped early: too hot", f"It sat at {TOO_HOT}°C or more. Check that the fans spin, clean the vents and renew the "
                    "thermal paste before using it for anything heavy."))
    drop, peak, laptop = cpu.get("drop_pct"), cpu.get("peak_c"), r.get("laptop")
    heat = bool(cpu.get("heat_events"))
    if drop is not None and cpu.get("stopped") is None:
        limit = 35 if laptop else 15
        because = "It slowed itself down because of heat, so cleaning the fans or new thermal paste should win some of it back." if heat else \
            "Heat wasn't the reason the processor gave, so it's most likely its power limit."
        if drop >= limit:
            out.append(("warn", f"It loses {drop:.0f}% of its speed when it works hard", because))
        elif drop >= 10:
            out.append(("info", f"It settles {drop:.0f}% below its first burst", "Normal" + (" for a laptop" if laptop else "") + ": the first "
                        "seconds always run faster than it can keep up. " + (because if heat else "")))
        else:
            out.append(("ok", "It keeps its speed", "Just as fast at the end as at the start."))
    if peak is not None and cpu.get("stopped") is None:
        if peak >= 95:
            out.append(("info" if laptop else "warn", f"It gets very hot under load ({peak:.0f}°C)", "Many gaming laptops run like this by design, but "
                        "cooler is better: clean it, and lift the back for air." if laptop else "A desktop shouldn't. Check the cooler sits "
                        "right, the fans spin and the paste isn't dried out."))
        else:
            out.append(("ok", f"Cooling is fine ({peak:.0f}°C at most)", "Under 95°C with every core flat out."))
    elif cpu and peak is None:
        out.append(("info", "Couldn't read the processor's temperature", "No sensor Linux knows, so this says nothing about the cooling."))
    if r.get("idle_c") is not None and r["idle_c"] >= 65:
        out.append(("warn", f"It's hot doing nothing ({r['idle_c']:.0f}°C)", "Something may be busy in the background, or air isn't getting through."))
    if mem and not mem.get("bad"):
        out.append(("ok", "Memory came back right", f"{mem.get('gb', 0):.1f} GB checked. It's a quick look, not a full test: MemTest86+ is."))
    if cpu and not cpu.get("wrong"):
        out.append(("ok", "Every answer was right", "The processor made no mistakes under load."))
    for d in r.get("drives") or []:
        if d.get("error"):
            out.append(("bad", f"Couldn't read from {d['name']}", d["error"] + ". Back up what's on it and check its health."))
        elif d.get("read"):
            word = "a hard drive's pace: an SSD would make this PC feel several times faster" if d["read"] < 200 else \
                "normal for a SATA SSD" if d["read"] < 700 else "fast"
            out.append(("info" if d["read"] < 200 else "ok", f"{d['name']} reads {d['read']:.0f} MB/s", word[0].upper() + word[1:] + "."))
    order = {"bad": 0, "warn": 1, "info": 2, "ok": 3}
    return sorted(out, key=lambda f: order[f[0]])


def words(r):
    mark = {"bad": "[!!]", "warn": "[! ]", "info": "[i ]", "ok": "[ok]"}
    return "\n".join(f"{mark[lv]} {title}\n     {text}" for lv, title, text in judge(r))


NAMES = {"idle": "A quiet moment", "drive": "Drive speed", "memory": "Memory", "cpu": "Processor, flat out", "cool": "Cooling down"}


def main(argv):
    as_json = "--json" in argv
    boss, last = os.getppid(), [None]

    def say(obj):
        try:
            print(json.dumps(obj), flush=True)
        except BrokenPipeError:  # Tech Station closed: nobody's watching, so stop heating the place up
            os._exit(1)

    def tell(phase, left, now):
        if os.getppid() != boss:
            os._exit(1)
        if as_json:
            say({"phase": phase, "left": max(0, round(left)), **{k: v for k, v in now.items() if v is not None}})
        else:
            if phase != last[0]:
                print(f"\n{NAMES[phase]}", flush=True)
                last[0] = phase
            c = f"  {now['c']:.0f}°C" if now.get("c") else ""
            print(f"\r  {max(0, left):4.0f} s left{c}   ", end="", flush=True)
    if not plugged_in() and "--battery" not in argv:
        text = "It's running on battery. Plug it in first: on battery it slows itself down, so the result would mean nothing."
        say({"error": text}) if as_json else print(text)
        return 2
    r = run(QUICK if "--quick" in argv else FULL, tell)
    if "--out" in argv:
        with open(argv[argv.index("--out") + 1], "w") as f:
            json.dump(r, f, indent=1)
    say({"result": r}) if as_json else print("\n\n" + words(r))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(1)
