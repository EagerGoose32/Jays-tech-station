"""What's worth interrupting a show for: warnings from the National Weather Service for where you are, and stories every newsroom has at once. When and how the
TV says so is pages/tvbreak.py. No GTK in here. The rules were tried on a real week (22 to 28 December 2026, a nor'easter in New Jersey): 14 warnings for one
county became 1, and out of 296 headlines of four days 3 stories were left. Try yours on real ones too before you change them: this has to stay rare."""
import json
import math
import os
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

import forecast
import livenews
import privacy
import sysutil as su
import weather

KEPT = os.path.join(su.HOME, ".cache/jays-tech-station/tv-break.json")
NWS = "https://api.weather.gov"
DAY = 86400
KEEP = 14 * DAY        # what it told you, it remembers for so long. (Rivers can stay high for a week)
CUT = re.compile(r"tornado|flash flood|thunderstorm|extreme wind|high wind|hurricane|typhoon|blizzard|snow squall|ice storm|tsunami|earthquake|fire warning|dust storm|volcano", re.I)
# Not by a storm. They don't always end in "Warning", and don't always say how bad it is
CIVIL = {"Shelter In Place Warning", "Evacuation Immediate", "Civil Danger Warning", "Hazardous Materials Warning", "Nuclear Power Plant Warning", "Radiological Hazard Warning",
         "Law Enforcement Warning", "Child Abduction Emergency"}
SEA = re.compile(r"coastal|lakeshore|surf|gale|marine|storm surge|seas|hurricane force wind", re.I)  # for boats and beaches. (Extreme ones count anywhere)
CLOSE, ROUGH = 5, 12   # km: a warning is for a piece of the map, and this close to it counts. The second if we only know about where you are

# Stories. (whose, its feed). One newsroom counts once
WORLD = (("NPR", "https://feeds.npr.org/1001/rss.xml"), ("PBS News", "https://www.pbs.org/newshour/feeds/rss/headlines"), ("CBS News", "https://www.cbsnews.com/latest/rss/main"),
         ("ABC News", "https://abcnews.go.com/abcnews/topstories"), ("NBC News", "https://feeds.nbcnews.com/nbcnews/public/news"),
         ("BBC News", "https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml"), ("FOX 5 New York", "https://www.fox5ny.com/rss/category/news"))
LOCAL = (("FOX 5 New York", "https://www.fox5ny.com/rss/category/local-news"), ("CBS New York", "https://www.cbsnews.com/newyork/latest/rss/main"),
         ("Gothamist", "https://gothamist.com/feed"), ("NJ Spotlight News", "https://www.njspotlightnews.org/feed/"))
WITHIN = 6 * 3600      # all of them wrote about it in so many seconds
MANY, FEW = 4, 2       # so many newsrooms: out of WORLD, and out of LOCAL (then it also has to sound serious)
SERIOUS = re.compile(r"shots? fired|shooter|mass shooting|gunfire|shelter[- ]in[- ]place|evacuat|explo(sion|de)|state of emergency|derail|collaps|amber alert|tornado|earthquake|"
                     r"blackout|terror|hostage|manhunt|wildfire", re.I)


# ------------------------------------------------------------------ where you are
def place():
    """{"name", "lat", "lon", "near": km}, or None. Your town is kept rounded, so its middle comes from the list of towns. Not on the GTK thread."""
    at = weather.town() or weather.here()
    if at is None:
        return None
    if at["name"]:
        mine = at["name"].lower()  # (some maps say "Parsippany-Troy Hills")
        same = [t for t in forecast.towns() if re.match(re.escape(t[0].lower()) + r"(?!\w)", mine) and forecast.km(at["lat"], at["lon"], t[1], t[2]) < 15]
        if same:
            t = min(same, key=lambda t: forecast.km(at["lat"], at["lon"], t[1], t[2]))
            return {"name": t[0], "lat": round(t[1], 2), "lon": round(t[2], 2), "near": CLOSE}
    return {"name": at["name"], "lat": round(at["lat"], 1), "lon": round(at["lon"], 1), "near": ROUGH}


class Abroad(Exception):
    """The National Weather Service doesn't do warnings there."""


def _ask(url):
    with privacy.urlopen(urllib.request.Request(url, headers={**livenews.HEADERS, "Accept": "application/geo+json"}), "nws", timeout=12) as r:
        return json.loads(r.read(2 ** 22))


_zones = {}            # {(lat, lon): (its county and its forecast zone, the town there)}


def zones(at):
    spot = at["lat"], at["lon"]
    if spot not in _zones:
        try:
            p = _ask(f"{NWS}/points/{spot[0]:g},{spot[1]:g}")["properties"]
        except urllib.request.HTTPError as e:
            if e.code == 404:
                raise Abroad() from None
            raise
        some = [str(p.get(k) or "").rsplit("/", 1)[-1] for k in ("county", "forecastZone")]
        some = [z for z in some if re.fullmatch(r"[A-Z]{2}[CZ]\d{3}", z)]
        if not some:
            raise Abroad()
        _zones[spot] = some, ((p.get("relativeLocation") or {}).get("properties") or {}).get("city", "")
    return _zones[spot]


# ------------------------------------------------------------------ warnings
def _inside(x, y, ring):
    odd = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            odd = not odd
    return odd


def far(lat, lon, shape):
    """How many km that spot is from a piece of the map. 0: in it, or it's for the whole county."""
    if not shape:
        return 0
    best, wide = math.inf, 111.3 * math.cos(math.radians(lat))
    for piece in [shape["coordinates"]] if shape["type"] == "Polygon" else shape["coordinates"] if shape["type"] == "MultiPolygon" else []:
        ring = piece[0]
        if _inside(lon, lat, ring):
            return 0
        for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
            ax, ay, dx, dy = (x1 - lon) * wide, (y1 - lat) * 111.3, (x2 - x1) * wide, (y2 - y1) * 111.3
            long = dx * dx + dy * dy
            t = max(0, min(1, -(ax * dx + ay * dy) / long)) if long else 0
            best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return 0 if best == math.inf else best


def _time(text):
    try:
        return datetime.fromisoformat(text).timestamp()
    except (TypeError, ValueError):
        return None


def _clock(t):
    text = time.strftime("%-I:%M %p" if weather.fahrenheit() else "%H:%M", time.localtime(t))
    return text.replace(":00 ", " ")


def _first(p):
    """What it says is happening, in a line or two. Slow ones say WHAT, quick ones HAZARD, and else there's what you should do."""
    text = p.get("description") or ""
    for what in (r"\*\s*WHAT\s*\.\.\.", r"HAZARD\s*\.\.\.", r"\*\s*(?=At \d)"):
        m = re.search(what + r"(.*?)(?:\n\s*\n|\n\*|$)", text, re.S)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip()
    return re.sub(r"\s+", " ", (p.get("instruction") or "").split("\n\n")[0]).strip()


def _which(p):
    """The same for as long as a warning lasts: they send a new message about it every few hours."""
    codes = (p.get("parameters") or {}).get("VTEC") or [""]
    return ".".join(codes[0].strip("/").split(".")[2:6]) or p.get("id") or ""


def wanted(p):
    """Is this one to interrupt for? p: its properties."""
    name, bad = p.get("event") or "", p.get("severity")
    if p.get("status") != "Actual" or p.get("messageType") not in ("Alert", "Update") or p.get("urgency") in ("Past", "Future"):
        return False
    if name in CIVIL:
        return True
    return bad in ("Severe", "Extreme") and name.endswith(("Warning", "Emergency")) and (bad == "Extreme" or not SEA.search(name))


def read(some, at, name, now):
    """What the weather service says, as [{"kind", "key", "id", "big", "small", "about", "cut", "extreme"}], the worst first."""
    out = []
    for f in some.get("features", []):
        p = f.get("properties") or {}
        ends = _time(p.get("ends")) or _time(p.get("expires"))
        if not wanted(p) or ends and ends < now or far(at["lat"], at["lon"], f.get("geometry")) > at["near"]:
            continue
        extreme, civil = p.get("severity") == "Extreme", p["event"] in CIVIL
        until = _time(p.get("ends"))
        when = "Until further notice" if until is None else f"Until {_clock(until)}" + time.strftime(" on %A", time.localtime(until)) * (until - now > 18 * 3600)
        soon = (_time(p.get("onset")) or now) - now < 3600  # (what comes tomorrow can wait for the end of your show)
        out.append({"kind": "weather", "key": p["event"] + "!" * extreme, "id": _which(p), "big": p["event"], "small": " · ".join(x for x in (name, when) if x),
                    "about": _first(p), "cut": soon and (extreme or civil or bool(CUT.search(p["event"]))), "extreme": extreme and soon})
    out.sort(key=lambda x: (not x["extreme"], not x["cut"]))
    return out


def warnings(now=None):
    """(what there is, for where). Raises weather.NoPlace, Abroad, privacy.Blocked or OSError / ValueError. Not on the GTK thread."""
    privacy.check("nws")
    at = place()
    if at is None:
        raise weather.NoPlace()
    some, near = zones(at)
    name = at["name"] or near
    return read(_ask(f"{NWS}/alerts/active?zone={','.join(some)}"), at, name, now or time.time()), name


# ------------------------------------------------------------------ stories
def _same(key, words, m):
    """Is that the story of m? They keep finding other words for it: one of what it's most about is enough, or two of all they have in common."""
    return bool(set(key) & set(m["key"])) or len(set(words) & set(m.get("words", []))) >= 2


def big(world, local, now):
    """The stories they all have: [{"kind", "key", "big", "small", ...}]. world, local: headlines from livenews.read()."""
    out = []
    for some, need, serious in ((world, MANY, False), (local, FEW, True)):
        some = [(s, livenews.words(s["title"])) for s in some if now - WITHIN < s["at"] <= now + 600 and (not serious or SERIOUS.search(s["title"]))]
        for s, words in sorted(some, key=lambda x: -x[0]["at"]):  # (the newest title is the one that knows most)
            like = [(o, w) for o, w in some if len(w & words) >= 2]
            who = list(dict.fromkeys(o["from"] for o, _w in like))
            if len(who) < need:
                continue
            count = {}
            for _o, w in like:
                for x in w & words:
                    count[x] = count.get(x, 0) + 1
            key = sorted(count, key=lambda x: (-count[x], x))[:3]
            all_ = sorted((x for x in count if count[x] > 1), key=lambda x: (-count[x], x))[:12]
            if any(_same(key, all_, o) for o in out):
                continue
            said = ", ".join(who[:2]) + (f" and {len(who) - 2} more" if len(who) > 2 else "")
            out.append({"kind": "news", "key": key, "words": all_, "id": "", "big": s["title"], "small": f"Now on {said}", "about": s["about"], "cut": True, "extreme": False})
    return out


def stories(now=None):
    """What's big right now. Raises privacy.Blocked, or OSError if nobody answers. Not on the GTK thread."""
    privacy.check("bignews")
    now, got = now or time.time(), {True: [], False: []}

    def one(name, url, local):
        try:
            got[local] += livenews.read(livenews._get(url, livenews.MOST, "bignews")[0], name, local, now)
        except (OSError, ValueError, ET.ParseError) as e:
            print(f"big news, {name}:", repr(e))
    some = [threading.Thread(target=one, args=(*f, local), daemon=True) for feeds, local in ((WORLD, False), (LOCAL, True)) for f in feeds]
    for t in some:
        t.start()
    until = time.monotonic() + livenews.GIVE + 3
    for t in some:
        t.join(max(0.0, until - time.monotonic()))
    if not any(got.values()):
        raise OSError("no feed answers")
    return big(list(got[False]), list(got[True]), now)


# ------------------------------------------------------------------ what it said already
def told():
    """[{"kind", "key", "id", "at"}] of the last days. Kept, so switching the TV off and on doesn't say it again."""
    try:
        with open(KEPT) as f:
            some = json.load(f)
        return [m for m in some if time.time() - m.get("seen", m["at"]) < KEEP and m["kind"] in ("weather", "news")]
    except (OSError, ValueError, TypeError, KeyError):
        return []


def tell(some, x, now=None):
    """You've heard about this one. Returns the new list."""
    now = now or time.time()
    some = [m for m in some if now - m.get("seen", m["at"]) < KEEP] + [{"kind": x["kind"], "key": x["key"], "words": x.get("words", []), "id": x["id"], "at": now}]
    _keep(some)
    return some


def still(some, stories, now=None):
    """These are big now. What you heard about already stays told for as long as they go on about it. Returns the new list."""
    now, new = now or time.time(), []
    for m in some:
        on = m["kind"] == "news" and any(_same(x["key"], x.get("words", []), m) for x in stories)
        new.append({**m, "seen": now} if on else m)
    if new != some:
        _keep(new)
    return new


def _keep(some):
    try:
        os.makedirs(os.path.dirname(KEPT), exist_ok=True)
        with open(KEPT, "w") as f:
            json.dump(some, f)
    except OSError as e:
        print("tv break:", e)


def fresh(x, some, now=None):
    """Haven't you heard about it? The same warning counts once, and the same kind once a day (unless it got a lot worse), a story once until
    nobody had it for two days, and two stories a day is enough."""
    now = now or time.time()
    mine = [m for m in some if m["kind"] == x["kind"]]
    if x["kind"] == "weather":
        return not any(m["key"] == x["key"] and (now - m["at"] < DAY or x["id"] and m.get("id") == x["id"]) for m in mine)
    return sum(now - m["at"] < DAY for m in mine) < 2 and not any(_same(x["key"], x.get("words", []), m) and now - m.get("seen", m["at"]) < 2 * DAY for m in mine)
