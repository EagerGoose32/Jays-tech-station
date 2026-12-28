"""The live news channel of the TV tab: which stations there are and which one you want. Playing them is pages/tvlive.py. No GTK in here.
Only streams a station gives away for free, that open without an account, a key or a lock. A station can move its stream whenever it likes, so then its line
in STATIONS needs another address, and until that's there you can give one yourself."""
import urllib.parse

import sysutil as su

STATIONS = {  # key: (what to call it, what it's about, its stream). The first one is what you get if you didn't pick
    "news12": ("News 12 New York", "New York, New Jersey and Connecticut",
               "https://cda7bae2.wurl.com/master/f36d25e7e52f1ba8d7e56eb859c636563214f541/Vml6aW9fTmV3czEyTmV3WW9ya19ITFM/playlist.m3u8"),
    "fox5": ("FOX 5 New York", "New York and around it", "https://cdn-uw2-prod.tsv2.amagi.tv/linear/amg00488-foxdigital-wnyw-lgus/playlist.m3u8"),
    "cbs": ("CBS News New York", "New York, New Jersey and Connecticut", "https://cbsn-ny.cbsnstream.cbsnews.com/out/v1/ec3897d58a9b45129a77d67aa247d136/master.m3u8"),
}
OWN = "own"
ABC = "https://abc7ny.com/watch/live/"  # free too, but locked to their own player. So that one is for your browser


def on():
    return bool(su.conf_get("tv_live", False))


def address(text):
    """The address you typed, if it can be a stream, or "". Only from the web: mpv would open files and much more."""
    text = (text or "").strip()
    try:
        u = urllib.parse.urlsplit(text)
        ok = u.scheme.lower() in ("http", "https") and u.hostname and (u.port or 1)
    except ValueError:  # (a port that isn't one)
        return ""
    return text if ok and text.isprintable() and not any(c.isspace() for c in text) else ""


def own():
    return address(su.conf_get("tv_live_own", ""))


def choices():
    """[(key, what to call it)] of what you can pick from."""
    return [*((k, name) for k, (name, _about, _url) in STATIONS.items()), *[(OWN, "Your own station")] * bool(own())]


def station():
    """The one you want."""
    k = su.conf_get("tv_live_station", "")
    return k if k in dict(choices()) else next(iter(STATIONS))


def line():
    """[(key, name, what it's about, its stream)] in the order to try them: yours first, and if that's off the air the others. Not instead of an address of your own:
    then you'd be looking at something you never asked for."""
    k = station()
    if k == OWN:
        return [(OWN, "Your own station", "", own())]
    return [(k, *STATIONS[k]), *((o, *x) for o, x in STATIONS.items() if o != k)]


def host(url):
    return urllib.parse.urlsplit(url).hostname or "?"
