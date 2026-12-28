"""TV channels you make yourself: a name, and rules about what's on it. "Genre is horror, year at most 1989, Mood is Chill." The first two are
things Kodi knows, and Mood is one you made up: your own variables, and which shows and movies they're about.
And what you changed about the channels that are there by themselves: see altered(). No GTK in here."""
import json
import re
import time
import zlib

import kodi
import sysutil as su

NUMBERS = [*range(14, 20), *range(100, 150)]  # the ones these channels can have. (You can move them like the others)
CARTOON = {"animation", "anime", "cartoon"}
IS, NOT, ALSO, LEAST, MOST, HAS, HASNT = "is", "not", "also", "least", "most", "has", "hasnt"
OPS = {IS: "is", NOT: "is not", ALSO: "also is", LEAST: "is at least", MOST: "is at most", HAS: "has the word", HASNT: "doesn't have the word"}
SOME, ONE, NUMBER, TEXT = (IS, NOT, ALSO), (IS, NOT), (IS, LEAST, MOST), (HAS, HASNT)  # which of those go with what
# {what it's called in your settings: (what you call it, which ops)}
BASIC = {"genre": ("Genre", SOME), "kind": ("Movie or show", ONE), "style": ("Style", ONE), "for": ("Made for", ONE), "year": ("Year", NUMBER), "long": ("Minutes long", NUMBER),
         "net": ("Network or studio", SOME), "seen": ("Watched", ONE), "fans": ("Fans' rating, 0 to 10", NUMBER), "days": ("Days on your drive", NUMBER),
         "season": ("Season", NUMBER), "title": ("Title", TEXT), "about": ("Description", TEXT), "one": ("One title", ONE)}
FIXED = {"kind": ("Movie", "Show"), "style": ("Cartoon", "Live action"), "for": ("Kids", "Family", "Teens", "Grown-ups"), "seen": ("Not yet", "Yes")}
ORDERS = {"": "The same kind at the same time every day", "order": "In order, and round again", "mixed": "All mixed up"}
RATED = (("Grown-ups", r"TV-?MA|NC-?17|\bR\b|\bX\b|\b18"), ("Teens", r"TV-?14|PG-?13|\b1[2-6]\b"), ("Family", r"TV-?PG|\bPG\b"), ("Kids", r"TV-?Y7?|TV-?G|\bG\b"))
OWN = "my:"                                   # before the name of a variable of yours


def key(name):
    return " ".join(str(name).lower().split())


def who(rated):
    """Kids, Family, Teens or Grown-ups, from what Kodi has: "Rated PG-13", "TV-MA", "us:R". "" if it doesn't know."""
    return next((name for name, r in RATED if re.search(r, rated or "", re.I)), "")


def known_as(t):
    """What we remember a title by. Not its number: Kodi gives it another one if you add it again."""
    return f"{t['kind']}:{key(t['title'])}" + (f" ({t['year']})" if t["kind"] == "movie" and t.get("year") else "")


def name_of(t):
    return t["title"] + (f" ({t['year']})" if t["kind"] == "movie" and t.get("year") else "")


# ------------------------------------------------------------------ your own variables
def variables():
    """{name: {"values": [...], "on": {title: [its values]}}}"""
    return su.conf_get("tv_variables") or {}


def variable(name, values, was=""):
    """Makes one, or changes it. was: what it was called. Returns what's wrong with it, or ""."""
    name, values = " ".join(name.split()), list(dict.fromkeys(v for v in (" ".join(v.split()) for v in values) if v))
    all_ = variables()
    if not name or not values:
        return "It needs a name, and at least one value."
    if name != was and key(name) in {key(n) for n in all_ if n != was} | {key(n) for n, _ops in BASIC.values()}:
        return f"There's one called {name} already."
    old = all_.get(was, {"on": {}})
    on = {t: keep for t, some in old["on"].items() if (keep := [v for v in some if v in values])}
    su.conf_set("tv_variables", {**{(name if n == was else n): v for n, v in all_.items()}, name: {"values": values, "on": on}})
    if was and name != was:  # and your channels go on with it
        change = lambda ch: {**ch, "rules": [[OWN + name if v == OWN + was else v, *r] for v, *r in ch["rules"]]}  # noqa: E731
        _keep([change(ch) for ch in made()])
    return ""


def forget(name):
    """The variable is gone, and so are the rules about it."""
    su.conf_set("tv_variables", {n: v for n, v in variables().items() if n != name})
    _keep([{**ch, "rules": [r for r in ch["rules"] if r[0] != OWN + name]} for ch in made()])


def uses(name):
    """The channels with a rule about it."""
    return [ch["name"] for ch in made() if any(r[0] == OWN + name for r in ch["rules"])]


def label(name, t, value, on):
    """This title is that. Or not any more."""
    all_ = variables()
    if name not in all_:
        return
    its = all_[name]["on"]
    some = [v for v in its.get(known_as(t), []) if v != value] + [value] * bool(on)
    its.pop(known_as(t), None)
    if some:
        its[known_as(t)] = some
    su.conf_set("tv_variables", all_)


def _number(v):
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


# ------------------------------------------------------------------ rules
def ops(var, all_=None):
    """Which ones go with it. One of yours with only numbers as values can be at least or at most, too."""
    if not var.startswith(OWN):
        return BASIC[var][1] if var in BASIC else ()
    its = (variables() if all_ is None else all_).get(var[len(OWN):])
    return () if its is None else (*SOME, LEAST, MOST) if all(_number(v) is not None for v in its["values"]) else SOME


def values(var, lib, all_=None):
    """What you can pick for it, or None if you write it yourself."""
    if var.startswith(OWN):
        return (variables() if all_ is None else all_).get(var[len(OWN):], {"values": []})["values"]
    if var in FIXED:
        return list(FIXED[var])
    every = lib["shows"] + lib["movies"]
    if var == "genre":
        return sorted({g for t in every for g in t["genres"] if g})
    if var == "net":
        some = {}
        for t in every:
            for n in t.get("networks", ()):
                some.setdefault(key(n), n)
        return sorted(some.values(), key=str.casefold)
    if var == "one":
        return [name_of(t) for t in sorted(every, key=lambda t: kodi.sort_name(t["title"]))]
    return None


def fact(var, x, show, all_, now):
    """What it is, for this episode or movie: a set of words, a number, a text, or None if nobody knows."""
    t = show or x
    if var.startswith(OWN):
        return {key(v) for v in all_.get(var[len(OWN):], {"on": {}})["on"].get(known_as(t), ())}
    if var == "genre":
        return {key(g) for g in t["genres"]}
    if var == "net":
        return {key(n) for n in t.get("networks", ())}
    if var == "kind":
        return {t["kind"]}
    if var == "style":
        return {"cartoon" if t["genres"] & CARTOON else "live action"}
    if var == "for":
        return {key(who(t.get("rated")))} - {""}
    if var == "seen":
        return {"yes" if kodi.seen(x) else "not yet"}
    if var == "one":
        return {key(name_of(t))}
    if var == "year":
        return _number(t.get("year") or "")
    if var == "long":
        return x["long"] / 60 if x["long"] else None
    if var == "fans":
        return _number(t.get("fans") or "")
    if var == "season":
        return x.get("season")
    if var == "days":
        try:
            return (now - time.mktime(time.strptime(x["added"][:19], "%Y-%m-%d %H:%M:%S"))) / 86400
        except (ValueError, OverflowError):
            return None
    return " ".join((t["title"], x["title"])) if var == "title" else " ".join((t["about"], x["about"])) if var == "about" else None


def _holds(op, is_, want):
    if isinstance(is_, set):
        if op in (LEAST, MOST):
            some = [n for n in map(_number, is_) if n is not None]
            return any(n >= _number(want) if op == LEAST else n <= _number(want) for n in some)
        return (key(want) in is_) != (op == NOT)
    if isinstance(is_, str):
        return bool(re.search(rf"(?<!\w){re.escape(key(want))}", key(is_))) == (op == HAS)
    n = _number(want)
    if is_ is None:  # (nobody knows, so it isn't)
        return False
    return is_ >= n if op == LEAST else is_ <= n if op == MOST else round(is_) == n


def whole(rules, all_=None):
    """The rules that say something: not half written, and not about a variable that's gone."""
    all_ = variables() if all_ is None else all_
    out = []
    for var, op, want in rules:
        number = op in (LEAST, MOST) or not var.startswith(OWN) and ops(var, all_) == NUMBER
        if op in ops(var, all_) and str(want).strip() and not (number and _number(want) is None):
            out.append((var, op, want))
    return out


def fits(rules, x, show, all_, now):
    """All of them. But two that say what the same thing is: either will do (genre is horror, genre is mystery)."""
    either = {}
    for var, op, want in rules:
        if op == IS:
            either.setdefault(var, []).append(want)
        elif not _holds(op, fact(var, x, show, all_, now), want):
            return False
    return all(any(_holds(IS, is_, want) for want in some) for var, some in either.items() for is_ in [fact(var, x, show, all_, now)])


def members(rules, shows, movies, now=None):
    """What's on a channel with these rules: [(show, [its episodes that fit])] and [movies]. Without a rule there's nothing on it."""
    all_, now = variables(), time.time() if now is None else now
    rules = whole(rules, all_)
    if not rules:
        return [], []
    some = [(s, [e for e in eps if fits(rules, e, s, all_, now)]) for s, eps in shows]
    return [(s, eps) for s, eps in some if eps], [m for m in movies if fits(rules, m, None, all_, now)]


# ------------------------------------------------------------------ what you changed about the others
def title_of(unit):
    return unit if isinstance(unit, dict) else unit[0]


def altered(some, ch, shows, movies):
    """What's on a channel that's there by itself, with your changes. some: what would be on it. ch: {"add": [titles, see known_as()], "drop": [...],
    "fixed": True if it's only what you ticked, so nothing new gets on by itself, "seasons": {title: [the ones that stay off]}}."""
    want = (set() if ch.get("fixed") else {known_as(title_of(u)) for u in some}) | set(ch.get("add", ()))
    want -= set(ch.get("drop", ()))
    off = ch.get("seasons", {})
    out = [(s, [e for e in eps if e["season"] not in off.get(known_as(s), ())]) for s, eps in shows if known_as(s) in want]
    return [(s, eps) for s, eps in out if eps] + [m for m in movies if known_as(m) in want]


def change_of(was, fits, on, off, fixed, lib):
    """The change to keep, so altered() gives what you ticked. {}: none. was: the one from before. fits: the titles that would be on it by themselves.
    on: those you ticked. off: {title: its seasons that stay off}. What isn't in your library now stays the way you had it."""
    there = {known_as(t) for t in lib["shows"] + lib["movies"]}
    gone = lambda some: {k for k in some if k not in there}  # noqa: E731
    out = {"fixed": True, "add": sorted(on | gone(was.get("add", ())))} if fixed else \
        {"add": sorted((on - fits) | gone(was.get("add", ()))), "drop": sorted((fits - on) | gone(was.get("drop", ())))}
    out["seasons"] = {**{k: v for k, v in was.get("seasons", {}).items() if k not in there}, **{k: sorted(v) for k, v in off.items() if v and k in on}}
    return {k: v for k, v in out.items() if v}


# ------------------------------------------------------------------ the channels
def made():
    """[{"id": its number, "name", "rules": [[variable, op, value]], "order": one of ORDERS}]"""
    return (su.conf_get("tv_channels") or {}).get("made", [])


def _keep(some):
    mine = su.conf_get("tv_channels") or {}
    if some or "made" in mine:
        su.conf_set("tv_channels", {**mine, "made": some})


def save(ch, taken=()):
    """A new one, or one you changed. taken: numbers others have. Its number, or None if there's none left."""
    some = made()
    if ch.get("id") is None:
        n = next((n for n in NUMBERS if n not in {c["id"] for c in some} | set(taken)), None)
        if n is None:
            return None
        ch = {**ch, "id": n}
        some = [*some, ch]
    else:
        some = [ch if c["id"] == ch["id"] else c for c in some]
    _keep(some)
    return ch["id"]


def remove(n):
    _keep([c for c in made() if c["id"] != n])


def print_of(ch):
    """Changes when something else belongs on it because you changed something: its rules, or which titles are what. (Not when you watched
    something: then today would change while you're looking at it.)"""
    all_ = variables()
    on = {v: all_.get(v[len(OWN):], {}).get("on") for v, *_r in ch["rules"] if v.startswith(OWN)}
    return zlib.crc32(json.dumps([ch["rules"], ch.get("order", ""), on], sort_keys=True).encode())


def said(rule):
    """'Genre is horror'"""
    var, op, want = rule
    return f"{var[len(OWN):] if var.startswith(OWN) else BASIC[var][0]} {OPS[op]} {int(want) if isinstance(want, float) and want == int(want) else want}"
