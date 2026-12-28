"""What the TV's weather channel shows: now, the next parts of the day, a week, the towns around you, and the sun and the moon. From MET Norway too
(see weather.py: the same switch, the same rounded spot), but the long version of their answer. The sun and the moon are worked out here. No windows, no GTK."""
import datetime as dt
import gzip
import math
import os
import time

import weather

URL = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
TOWNS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "towns.tsv.gz")  # GeoNames (CC BY 4.0): name, lat, lon, thousands of people
MANY, APART, FAR = 6, 24, 130   # so many towns around you, at least so many km from each other and from you, and no further than this
CLOSE = 25                      # km: no town picked, so it's called after the nearest one, if that's this close
OLD = 6 * 3600                  # what they said this long ago isn't a forecast any more
GAP = 2 * 3600                  # dry for no longer than this in between, and it's the same rain
PARTS = ((0, "Overnight"), (6, "Morning"), (12, "Afternoon"), (18, "Evening"))
LEFT = 75 * 60                  # less of a part of the day left than this, and it starts with the next one
LATE = 16                       # from this hour on, the week starts tomorrow
POINTS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
MOON = 29.530588853 * 86400     # from one new moon to the next, on average
NAMES = ("New moon", "Waxing crescent", "First quarter", "Waxing gibbous", "Full moon", "Waning gibbous", "Last quarter", "Waning crescent")
_had = {}                       # {spot: the last answer for it, see weather.fetch()}
_towns = []


def forget():
    _had.clear()


# ------------------------------------------------------------------ where
def towns():
    if not _towns:
        with gzip.open(TOWNS, "rt", encoding="utf-8") as f:
            _towns.extend((n, float(a), float(b), int(k)) for n, a, b, k in (line.rstrip("\n").split("\t") for line in f))
    return _towns


def km(a, b, c, d):
    """How far it is from (a, b) to (c, d)."""
    a, b, c, d = map(math.radians, (a, b, c, d))
    return 12742 * math.asin(min(1, math.sqrt(math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2)))


def around(lat, lon):
    """(the nearest town or "", [(name, lat, lon)] of the big ones around it, not all in one corner)"""
    wide = FAR / 111 / max(0.1, math.cos(math.radians(lat)))
    some = [(km(lat, lon, a, b), n, a, b, k) for n, a, b, k in towns() if abs(a - lat) < FAR / 111 and min(abs(b - lon), 360 - abs(b - lon)) < wide]
    near, out = min(some, default=(1e9, "")), []
    for far, n, a, b, _k in sorted(some, key=lambda x: (-x[4], x[0])):
        if len(out) < MANY and APART <= far <= FAR and all(km(a, b, c, d) >= APART for _n, c, d in out):
            out.append((n, a, b))
    return near[1] if near[0] <= CLOSE else "", out


# ------------------------------------------------------------------ asking
def _here():
    """(its name or "", the spot)"""
    at = weather.town() or weather.here()
    if at is None:
        raise weather.NoPlace()
    return at["name"], (round(at["lat"], 1), round(at["lon"], 1))


def coming(now=None):
    """(the rain and snow of the next two days, see spells(), when to ask again). Only for where you are, so it's one question. Raises what get() does."""
    now = now or time.time()
    _name, spot = _here()
    had = _had.setdefault(spot, {})
    weather.fetch(URL, spot, had, now)
    return spells(had["json"], now), max(had["until"], now + 60)


def get(now=None):
    """All of it, see read(). Raises what weather.get() raises. Not on the GTK thread: it can take a few seconds."""
    now = now or time.time()
    name_, spot = _here()
    near, some = around(*spot)
    had = _had.setdefault(spot, {})
    try:
        weather.fetch(URL, spot, had, now)
    except weather.privacy.Blocked:
        raise
    except OSError:
        if now - had.get("at", 0) > OLD:
            raise
        some = [x for x in some if (round(x[1], 1), round(x[2], 1)) in _had]  # (no internet for a moment: with what it knows)
    out = read(had["json"], now)
    out.update(name=name_ or near, made=had["at"], due=max(had["until"], now + 60), sky=sky(*spot, now), towns=[])
    for name, a, b in some:
        to = round(a, 1), round(b, 1)
        its = _had.setdefault(to, {})
        try:
            if now - had["at"] < 60 or not its:
                weather.fetch(URL, to, its, now)
            if now - its["at"] < OLD:
                out["towns"].append({"name": name, **_now(_hours(its["json"]), now)})
        except (OSError, ValueError, KeyError) as e:
            print("weather,", name + ":", repr(e))
    return out


# ------------------------------------------------------------------ reading the answer
def _hours(j):
    return [(dt.datetime.fromisoformat(e["time"].replace("Z", "+00:00")).timestamp(), e["data"]) for e in j["properties"]["timeseries"]]


def _code(d, *spans):
    return next((c for s in spans if (c := (d.get(f"next_{s}_hours") or {}).get("summary", {}).get("symbol_code"))), "")


def _sky(code):
    words, icon, _falls = weather.sky(code)
    night = code.endswith("_night") and not icon.endswith("-night")
    return {"words": words, "icon": icon + "-night" * night}


def _now(hours, now):
    d = next((d for t, d in reversed(hours) if now - 3600 < t <= now), None) or next((d for t, d in hours if now < t < now + 3600), None)
    if d is None:
        raise ValueError("no forecast for now")  # an old answer, or this PC's clock is off
    x = d["instant"]["details"]
    return {"temp": x["air_temperature"], "feels": x.get("apparent_air_temperature"), "humid": x.get("relative_humidity"), "dew": x.get("dew_point_temperature"),
            "press": x.get("air_pressure_at_sea_level"), "cloud": x.get("cloud_area_fraction"), "wind": x.get("wind_speed"), "from": x.get("wind_from_direction"),
            **_sky(_code(d, 1, 6))}


def _at(day, hour):
    return dt.datetime.combine(day, dt.time()).replace(hour=hour).timestamp()  # (this PC's own time, also on the day the clock changes)


def read(j, now):
    """{"now", "next": what changes and when, "parts": the next four parts of the day, "days": the next seven days}"""
    hours, today = _hours(j), dt.date.fromtimestamp(now)
    return {"now": _now(hours, now), "next": weather.read(j, now)["next"], "parts": _parts(hours, now, today), "days": _days(hours, now, today)}


def spells(j, now):
    """When it rains or snows: [{"what": "rain", "snow" or "sleet", "from", "to" (None: longer than they say by the hour), "heavy", "thunder", "words", "icon"}]"""
    hours = [(t, _code(d, 1), d["next_1_hours"]["details"].get("precipitation_amount") or 0) for t, d in _hours(j) if t > now - 3600 and "next_1_hours" in d]
    falls = [weather.sky(code)[2] if mm >= weather.WET else None for _t, code, mm in hours]
    i = 0
    while i < len(falls):  # (an hour or two of something else on the way from rain to snow isn't worth saying)
        k = next((k for k in range(i, len(falls)) if falls[k] != falls[i]), len(falls))
        before, after = falls[i - 1] if i else None, falls[k] if k < len(falls) else None
        if falls[i] and k - i <= 2 and (before and before == after or falls[i] == "sleet" and (before or after)):
            falls[i:k] = [before or after] * (k - i)
        i = k
    out = []
    for (t, code, mm), what in zip(hours, falls):
        if not what:
            continue
        last = out[-1] if out else None
        if last and last["what"] == what and t - last["to"] <= GAP:
            last["to"] = t + 3600
        else:
            last = {"what": what, "from": t, "to": t + 3600, "heavy": False, "thunder": False, "most": -1}
            out.append(last)
        last["heavy"] |= code.startswith("heavy")
        last["thunder"] |= "thunder" in code
        if mm > last["most"]:
            last.update(most=mm, **_sky(code))
    if out and out[-1]["to"] > hours[-1][0]:
        out[-1]["to"] = None
    return out


def _parts(hours, now, today):
    out = []
    for k in range(2):
        day = today + dt.timedelta(k)
        for i, (h, name) in enumerate(PARTS):
            a = _at(day, h)
            b = _at(day, PARTS[i + 1][0]) if i < 3 else _at(day + dt.timedelta(1), 0)
            its = [(t, d) for t, d in hours if max(a, now - 3600) <= t < b]
            if b - now < LEFT or not its or len(out) == 4:
                continue
            temps = [d["instant"]["details"]["air_temperature"] for _t, d in its]
            winds = [d["instant"]["details"] for _t, d in its]
            most = max(winds, key=lambda x: x.get("wind_speed") or 0)
            # (at night how cold it gets, and in the day how warm)
            low = h in (0, 18)
            # what it's like: an hour of rain counts, so the wettest one says it. Or else the one in the middle
            wet = [(d["next_1_hours"]["details"].get("precipitation_amount") or 0, _code(d, 1)) for _t, d in its if "next_1_hours" in d]
            code = max(wet)[1] if wet and max(wet)[0] >= weather.WET else wet[len(wet) // 2][1] if wet else _code(its[0][1], 6, 12)
            when = "Overnight" if h == 0 else f"Tomorrow {name.lower()}" if k else "Tonight" if low else f"This {name.lower()}"
            out.append({"name": when, "temp": min(temps) if low else max(temps), "low": low, "wind": most.get("wind_speed"), "from": most.get("wind_from_direction"), **_sky(code)})
    return out


def _days(hours, now, today):
    out, first = [], today + dt.timedelta(dt.datetime.fromtimestamp(now).hour >= LATE)
    for k in range(7):
        day = first + dt.timedelta(k)
        a, b = _at(day, 0), _at(day + dt.timedelta(1), 0)
        temps = [d["instant"]["details"]["air_temperature"] for t, d in hours if a <= t < b]
        for t, d in hours:
            six = (d.get("next_6_hours") or {}).get("details", {})
            if a <= t + 3 * 3600 < b and "air_temperature_max" in six:
                temps += [six["air_temperature_max"], six["air_temperature_min"]]
        its = [(abs(t - _at(day, 7)), _code(d, 12)) for t, d in hours if a <= t < b and _code(d, 12)] or [(abs(t - _at(day, 12)), _code(d, 6, 1)) for t, d in hours if a <= t < b and _code(d, 6, 1)]
        if temps and its:
            code = min(its)[1].replace("_night", "_day")
            out.append({"day": day, "high": max(temps), "low": min(temps), **_sky(code)})
    return out


# ------------------------------------------------------------------ the sun and the moon
def sun(lat, lon, day):
    """(when it comes up, when it goes down) that day, or (None, None) where it doesn't. Within a minute or two."""
    n = day.toordinal() - dt.date(2000, 1, 1).toordinal() - lon / 360
    m = math.radians((357.5291 + 0.98560028 * n) % 360)
    c = 1.9148 * math.sin(m) + 0.02 * math.sin(2 * m) + 0.0003 * math.sin(3 * m)
    way = math.radians((math.degrees(m) + c + 180 + 102.9372) % 360)
    noon = 2451545.0 + n + 0.0053 * math.sin(m) - 0.0069 * math.sin(2 * way)
    tilt = math.asin(math.sin(way) * math.sin(math.radians(23.4397)))
    x = (math.sin(math.radians(-0.833)) - math.sin(math.radians(lat)) * math.sin(tilt)) / (math.cos(math.radians(lat)) * math.cos(tilt))
    if not -1 <= x <= 1:
        return None, None
    half = math.degrees(math.acos(x)) / 360
    return tuple((j - 2440587.5) * 86400 for j in (noon - half, noon + half))


def moon(t):
    """How far it is from one new moon (0) to the next (1), by where the sun and the moon stand. Within an hour or two."""
    d = (t / 86400 + 2440587.5 - 2451545.0)
    f = lambda a, b: math.radians((a + b * d) % 360)  # noqa: E731
    far, sun_, its, high = f(297.8502, 12.19074912), f(357.5291, 0.98560028), f(134.9634, 13.06499295), f(93.2721, 13.22935024)
    more = (6.289 * math.sin(its) + 1.274 * math.sin(2 * far - its) + 0.658 * math.sin(2 * far) + 0.214 * math.sin(2 * its) - 0.186 * math.sin(sun_)
            - 0.114 * math.sin(2 * high) - (1.915 * math.sin(sun_) + 0.020 * math.sin(2 * sun_)))
    return ((math.degrees(far) + more) % 360) / 360


def moon_next(t, want):
    """When it's there next: 0 new, 0.5 full."""
    t += (want - moon(t)) % 1 * MOON
    for _ in range(5):  # (it doesn't go round evenly, so closer and closer)
        t += ((want - moon(t) + 0.5) % 1 - 0.5) * MOON
    return t


def sky(lat, lon, now):
    today = dt.date.fromtimestamp(now)
    k = moon(now)
    return {"today": sun(lat, lon, today), "tomorrow": sun(lat, lon, today + dt.timedelta(1)), "moon": k, "phase": NAMES[round(k * 8) % 8], "south": lat < 0,
            "full": moon_next(now, 0.5), "new": moon_next(now, 0)}


# ------------------------------------------------------------------ saying it
def wind(speed, way, f=None):
    """'NW 12 mph'. Kilometers where they don't use Fahrenheit."""
    if speed is None:
        return "–"
    n, unit = (round(speed * 2.23694), "mph") if (weather.fahrenheit() if f is None else f) else (round(speed * 3.6), "km/h")
    return "Calm" if not n else f"{POINTS[round((way or 0) / 45) % 8]} {n} {unit}"


def pressure(hpa, f=None):
    return "–" if hpa is None else f"{hpa * 0.02953:.2f} in" if (weather.fahrenheit() if f is None else f) else f"{round(hpa)} hPa"
