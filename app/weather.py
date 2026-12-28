"""The weather for the top of Home, from MET Norway (free, covers the world, no account). Off until you switch it on.

They get your position rounded to a tenth of a degree, so within about 5 miles, and only while Home or the TV's weather channel
(forecast.py) is open. The position comes from a town you picked, or from the places this PC already knows; nobody is asked where
you are. Nothing is saved except the town. No windows in here."""
import datetime as dt
import email.utils
import gzip
import json
import locale
import time
import urllib.error
import urllib.parse
import urllib.request

import privacy
import sysutil as su

URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
TOWNS = "https://nominatim.openstreetmap.org/search"
HEADERS = {"User-Agent": "JaysTechStation (+https://github.com/EagerGoose32/Jays-tech-station)", "Accept-Encoding": "gzip"}
CREDIT = "Weather from MET Norway (CC BY 4.0). Towns from OpenStreetMap contributors and GeoNames (CC BY 4.0)."
EVERY = 1800         # seconds between asks, or longer if they say so
WET = 0.1            # mm in an hour that counts as rain
FAHRENHEIT = {"US", "PR", "GU", "VI", "BS", "BZ", "KY", "PW", "FM", "MH", "LR"}
_had = {}            # the last answer: {"where", "json", "modified", "until"}


class NoPlace(Exception):
    """It's on, but there's no town and this PC doesn't recognise where it is."""


def on():
    return privacy.switched_on("weather")


# ---------------------------------------------------------------- where
def town():
    """The town you picked, {"name", "lat", "lon"}, or None for "wherever this PC is"."""
    t = su.conf_get("weather_place")
    try:
        return {"name": str(t["name"]), "lat": float(t["lat"]), "lon": float(t["lon"])}
    except (TypeError, KeyError, ValueError):
        return None


def set_town(t):
    su.conf_set("weather_place", {"name": t["name"], "lat": round(t["lat"], 1), "lon": round(t["lon"], 1)} if t else None)


def here():
    """Where this PC is, going by the Wi-Fi around it and what it already knows. Never asks anyone. None if it can't tell."""
    import wardrive as wd
    nets = wd.nm_scan()
    fix = wd.locate(nets, online=False)[0] if nets else None
    if fix is None and not wd.somewhere_new(nets):
        fix = wd.my_spot()
    return {"name": "", "lat": fix["lat"], "lon": fix["lon"]} if fix else None


def find_town(text):
    """[{"name", "full", "lat", "lon", maybe "box"}] for a town or ZIP. Sends what you typed to OpenStreetMap, once."""
    q = {"q": text.strip(), "format": "jsonv2", "limit": 5, "addressdetails": 1, "accept-language": _language()}
    with privacy.urlopen(urllib.request.Request(f"{TOWNS}?{urllib.parse.urlencode(q)}", headers=HEADERS), "town") as r:
        return towns(json.loads(_text(r)))


def towns(found):
    out = []
    for f in found:
        try:
            lat, lon, a = float(f["lat"]), float(f["lon"]), f.get("address") or {}
        except (KeyError, TypeError, ValueError):
            continue
        name = next((a[k] for k in ("city", "town", "village", "hamlet", "municipality", "suburb", "county") if a.get(k)),
                    f.get("name") or "")
        full = f.get("display_name") or name
        if name and full not in [t["full"] for t in out]:
            t = {"name": name, "full": full, "lat": lat, "lon": lon}
            try:
                south, north, west, east = (float(x) for x in f["boundingbox"])
                t["box"] = (south, west, north, east)
            except (KeyError, TypeError, ValueError):
                pass
            out.append(t)
    return out


# ---------------------------------------------------------------- asking
def _text(r):
    data = r.read()
    return (gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data).decode()


def get(now=None):
    """What to show now: {"where", "temp", "words", "icon", "low", "high", "next"}. Asks only if the last answer is too old.
    Raises NoPlace, privacy.Blocked (they aren't allowed to be asked), or OSError / ValueError. Not on the GTK thread."""
    now = now or time.time()
    at = town() or here()
    if at is None:
        raise NoPlace()
    where = (round(at["lat"], 1), round(at["lon"], 1))
    fetch(URL, where, _had, now)
    return {"where": at["name"], **read(_had["json"], now)}


def fetch(url, where, had, now):
    """The forecast for that spot in had["json"]. had is the answer of last time (or {}): it only asks if that one is too old. had["at"]: when they said it."""
    if had.get("where") == where and now < had["until"]:
        return
    head = dict(HEADERS)
    if had.get("where") == where and had["modified"]:
        head["If-Modified-Since"] = had["modified"]
    req = urllib.request.Request(f"{url}?lat={where[0]}&lon={where[1]}", headers=head)
    try:
        with privacy.urlopen(req, "weather") as r:
            j, h = json.loads(_text(r)), r.headers
            had.update(where=where, json=j, modified=h.get("Last-Modified"), until=_until(h, now), at=now)
    except urllib.error.HTTPError as e:
        if e.code != 304:
            raise
        had.update(until=_until(e.headers, now), at=now)  # nothing new since last time


def _until(headers, now):
    try:
        t = email.utils.parsedate_to_datetime(headers.get("Expires")).timestamp()
    except (TypeError, ValueError):
        t = 0
    return max(now + EVERY, min(t, now + 6 * 3600))


def due():
    """When the next ask makes sense."""
    return _had.get("until", 0)


def forget():
    import forecast
    su.conf_set("weather_place", None)
    _had.clear()
    forecast.forget()


# ---------------------------------------------------------------- reading the answer
def sky(code):
    """'lightsnowshowers_day' → ('Light snow showers', icon name, what's falling or None)"""
    base, _, when = code.partition("_")
    night = "-night" if when == "night" else ""
    plain = {"clearsky": ("Clear", "weather-clear" + night), "fair": ("Mostly clear", "weather-few-clouds" + night),
             "partlycloudy": ("Partly cloudy", "weather-few-clouds" + night), "cloudy": ("Cloudy", "weather-overcast"),
             "fog": ("Fog", "weather-fog")}.get(base)
    if plain:
        return (*plain, None)
    fall = next((f for f in ("sleet", "snow", "rain") if f in base), None)
    if not fall:
        return "", "weather-overcast", None
    words = ("light " if base.startswith("light") else "heavy " if base.startswith("heavy") else "") + fall + \
            (" showers" if "showers" in base else "") + (" and thunder" if "thunder" in base else "")
    icon = "storm" if "thunder" in base else "snow" if fall != "rain" else "showers-scattered" if "showers" in base else "showers"
    return words[0].upper() + words[1:], "weather-" + icon, fall


def read(j, now):
    hours = []
    for e in j["properties"]["timeseries"]:
        t = dt.datetime.fromisoformat(e["time"].replace("Z", "+00:00")).timestamp()
        if now - 3600 < t <= now + 24 * 3600:
            d = e["data"]
            ahead = d.get("next_1_hours") or d.get("next_6_hours") or {}
            hours.append({"t": t, "temp": d["instant"]["details"]["air_temperature"], "code": (ahead.get("summary") or {}).get(
                "symbol_code", ""), "mm": (ahead.get("details") or {}).get("precipitation_amount") or 0})
    if not hours:
        raise ValueError("no forecast for now")  # an old answer, or this PC's clock is off
    words, icon, falling = sky(hours[0]["code"])
    wet = bool(falling) and hours[0]["mm"] >= WET
    nxt = None
    for h in hours[1:]:
        fall = sky(h["code"])[2]
        if (bool(fall) and h["mm"] >= WET) != wet:
            nxt = ("stops" if wet else fall, h["t"])
            break
    temps = [h["temp"] for h in hours]
    return {"temp": hours[0]["temp"], "words": words, "icon": icon, "low": min(temps), "high": max(temps), "next": nxt}


# ---------------------------------------------------------------- saying it
def _locale():
    for kind in (locale.LC_MEASUREMENT, locale.LC_TIME) if hasattr(locale, "LC_MEASUREMENT") else (locale.LC_TIME,):
        try:
            name = locale.setlocale(kind) or ""
        except locale.Error:
            name = ""
        if "_" in name:
            return name
    import os
    return next((os.environ[k] for k in ("LC_ALL", "LC_MEASUREMENT", "LANG") if "_" in os.environ.get(k, "")), "")


def _language():
    return (_locale()[:2] or "en") + ",en"


def fahrenheit():
    u = su.conf_get("weather_unit")
    return u == "f" if u in ("c", "f") else _locale().partition("_")[2][:2] in FAHRENHEIT


def degrees(c, f=None):
    f = fahrenheit() if f is None else f
    n = round(c * 9 / 5 + 32 if f else c)
    return f"{n}°"


def clock(t, f=None):
    f = fahrenheit() if f is None else f
    return time.strftime("%-I %p" if f else "%H:%M", time.localtime(t))


def small_print(w, f=None):
    """'Whippany · 29° to 41° over the next day · snow around 3 PM'"""
    out = [w["where"], f"{degrees(w['low'], f)} to {degrees(w['high'], f)} over the next day"]
    if w["next"]:
        what, t = w["next"]
        out.append(f"{what} around {clock(t, f)}")
    return " · ".join(x for x in out if x)
