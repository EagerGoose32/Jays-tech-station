"""Is the processor or the graphics card being held back, and by what? 'heat', 'power' (its power limit) or 'you' (a limit
set on the Power page). Reads what the hardware itself reports where it does; where it doesn't, it goes by the clock speed
and says so. No GTK in here."""
import re

import sysutil as su

CPU = "/sys/devices/system/cpu"
BUSY = 70           # percent: below this, slow clocks are just saving power
GPU_HEAT, GPU_POWER = 0x20 | 0x40, 0x04 | 0x80
WORDS = {"heat": "heat", "power": "its power limit", "you": "a limit set on the Power page"}


def _num(path):
    v = su.read(path).strip()
    return int(v) if v.isdigit() else None


def cores():
    return [d for d in su.listdir(CPU) if re.fullmatch(r"cpu\d+", d)]


def heat_events():
    """How many times the CPU has reported slowing itself down for heat since it started, or None (AMD doesn't say)."""
    v = [_num(f"{CPU}/{c}/thermal_throttle/{k}_throttle_count") for c in cores() for k in ("core", "package")]
    v = [x for x in v if x is not None]
    return sum(v) if v else None


def clocks():
    """(average MHz now, the MHz it should always manage under load, has someone set a limit?)"""
    now = [x for x in (_num(f"{CPU}/{c}/cpufreq/scaling_cur_freq") for c in cores()) if x]
    d = f"{CPU}/cpu0/cpufreq"
    top, cap, base = _num(f"{d}/cpuinfo_max_freq"), _num(f"{d}/scaling_max_freq"), _num(f"{d}/base_frequency")
    if not now or not top:
        return None, None, False
    limited = su.read(f"{CPU}/intel_pstate/no_turbo").strip() == "1" or su.read(f"{CPU}/cpufreq/boost").strip() == "0" or \
        (cap is not None and cap < top * 0.95)
    return sum(now) / len(now) / 1000, (base or top * 0.55) / 1000, limited


def cpu(busy, heat_before, heat_now):
    """What's holding the CPU back right now: 'heat', 'power', 'you' or None."""
    if heat_before is not None and heat_now is not None and heat_now > heat_before:
        return "heat"
    if busy is None or busy < BUSY:
        return None
    now, floor, limited = clocks()
    if limited:
        return "you"
    return "power" if now and now < floor * 0.95 else None


def gpu(g):
    """The same for an NVIDIA card, from the reasons the driver gives."""
    if not g or g.get("why") is None or (g.get("util") or 0) < 50:
        return None
    return "heat" if g["why"] & GPU_HEAT else "power" if g["why"] & GPU_POWER else None


def minutes(notes, key, every):
    """{reason: minutes} over the notes [(when, {key: reason})]."""
    out = {}
    for _t, v in notes:
        if v.get(key):
            out[v[key]] = out.get(v[key], 0) + every / 60
    return out


def tell(what, now, mins):
    """(level, headline, advice) for the card. what: 'cpu' or 'gpu'."""
    name = "The processor" if what == "cpu" else "The graphics card"
    why = now or (max(mins, key=mins.get) if mins else None)
    if not why:
        return "ok", f"{name} hasn't been held back in the last hour", ""
    n = sum(mins.values())
    long = f"{n:.0f} min" if n >= 1 else "under a minute"
    head = f"{name} is being held back by {WORDS[why]} right now" if now else f"{name} was held back by {WORDS[why]}"
    head += f" · {long} in the last hour"
    text = {"heat": "It's protecting itself. Clean the vents and fans, lift the back of a laptop for air. If that doesn't do it, new thermal "
                    "paste usually does.",
            "power": "It would go faster if it were allowed more power. " + (
                "On a laptop that's normal while gaming." if what == "gpu" else
                "Normal on a laptop with everything flat out. Plugged in and on Performance (Power & restart) is as good as it gets.")
            + ("" if what == "gpu" else " (Worked out from its clock speed: the processor doesn't say this itself.)"),
            "you": "Turbo is off or the top speed is capped. That's cooler and quieter, and slower. Change it in Power & restart."}[why]
    return {"heat": "warn", "power": "info", "you": "info"}[why], head, text
