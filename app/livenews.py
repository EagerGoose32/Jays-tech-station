"""The live news channel of the TV tab: which stations there are and which one you want, and the headlines and news radio for when there's no picture, or
you'd rather have those. Playing and showing them is pages/tvlive.py. No GTK in here.
Only streams a station gives away for free, that open without an account, a key or a lock. A station can move its stream whenever it likes, so then its line
in STATIONS needs another address, and until that's there you can give one yourself."""
import calendar
import email.utils
import html
import itertools
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import privacy
import sysutil as su

SERVICE = "livenews"
HEADERS = {"User-Agent": "JaysTechStation (+https://github.com/EagerGoose32/Jays-tech-station)"}

STATIONS = {  # key: (what to call it, what it's about, its stream). The first one is what you get if you didn't pick
    "news12": ("News 12 New York", "New York, New Jersey and Connecticut",
               "https://cda7bae2.wurl.com/master/f36d25e7e52f1ba8d7e56eb859c636563214f541/Vml6aW9fTmV3czEyTmV3WW9ya19ITFM/playlist.m3u8"),
    "fox5": ("FOX 5 New York", "New York and around it", "https://cdn-uw2-prod.tsv2.amagi.tv/linear/amg00488-foxdigital-wnyw-lgus/playlist.m3u8"),
    "cbs": ("CBS News New York", "New York, New Jersey and Connecticut", "https://cbsn-ny.cbsnstream.cbsnews.com/out/v1/ec3897d58a9b45129a77d67aa247d136/master.m3u8"),
    "aje": ("Al Jazeera English", "The Middle East, the US and the rest of the world", "https://live-hls-apps-aje-fa.getaj.net/AJE/index.m3u8"),
    "aja": ("Al Jazeera Arabic", "The Middle East and the rest of the world, in Arabic", "https://live-hls-web-aja.getaj.net/AJA/index.m3u8"),
}
WORLD = {"aje", "aja"}     # not from around here. So you only get one of these if you picked it
# Free news radio, live: (what to call it, its stream). Talk, so it's about 40 MB an hour
RADIO = {"npr": ("NPR", "https://npr-ice.streamguys1.com/live.mp3"), "wnyc": ("WNYC", "https://fm939.wnyc.org/wnycfm")}
# The headlines: (whose, is it about around here, its RSS feed). Only their title and the first lines, with the name of who wrote it
FEEDS = (("NPR", False, "https://feeds.npr.org/1001/rss.xml"), ("FOX 5 New York", True, "https://www.fox5ny.com/rss/category/local-news"),
         ("PBS News", False, "https://www.pbs.org/newshour/feeds/rss/headlines"), ("Gothamist", True, "https://gothamist.com/feed"),
         ("NJ Spotlight News", True, "https://www.njspotlightnews.org/feed/"))
SHOWS = {"video": "Live video", "read": "Headlines and radio"}
ANSWER = 6                 # seconds a server gets
GIVE = 9                   # and all of them together
MOST = 2 ** 21             # bytes of a feed. A longer one isn't one we know
EACH, ALL = 5, 18          # so many headlines from one feed, and together
FRESH = 48 * 3600          # older than this isn't news. (Unless there's nothing else)
# What isn't news: opinions, ads, newsletters, and videos you can't see here
OTHER = re.compile(r"^(op-?ed|opinion|commentary|editorial|sponsored|watch|listen|early addition|photos?)\b|\b(deals|discounts|promo codes?|newsletter)\b", re.I)
# Words that say nothing about which story it is
STOP = set("""after with from that this says said say have will over their about into what when were been they more than amid year years people first could would trump president white house
news update updates live report reports video state states city york jersey where which while your just being against before during under between there here near man woman police and for the
new his her hers its out who how why are was has had not but all can may now get gets one two three launched launch american americans u.s day days week month time make makes take takes
christmas monday tuesday wednesday thursday friday saturday sunday morning night""".split())
# and names that are in a lot of stories that have nothing to do with each other
AROUND = {"nyc", "new york", "brooklyn", "queen", "manhattan", "bronx", "staten", "island", "nassau", "suffolk", "newark", "connecticut", "princeton", "hudson", "north", "south", "east", "west",
          "america", "congress", "senate", "house", "supreme", "court", "democrat", "republican", "gov", "governor", "mayor", "january", "february", "march", "april", "june",
          "july", "august", "september", "october", "november", "december", "jan", "feb", "aug", "sept", "oct", "nov", "dec"}
HOT = 3                    # a name in so many headlines is a story of its own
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


def line(near=False):
    """[(key, name, what it's about, its stream)] in the order to try them: yours first, and if that's off the air the ones from around here. Not instead of an address
    of your own: then you'd be looking at something you never asked for. near: it's about your town, so nothing from the other side of the world."""
    k = station()
    if k == OWN:
        return [(OWN, "Your own station", "", own())]
    return [(o, *STATIONS[o]) for o in sorted(STATIONS, key=lambda o: o != k) if o not in WORLD or o == k and not near]


def host(url):
    return urllib.parse.urlsplit(url).hostname or "?"


def show():
    """What you want to see on it: "video" or "read"."""
    k = su.conf_get("tv_live_show", "video")
    return k if k in SHOWS else "video"


def radio():
    """[(key, name, stream)] in the order to try them, yours first."""
    k = su.conf_get("tv_live_radio", "")
    return sorted(((o, *x) for o, x in RADIO.items()), key=lambda x: x[0] != k)


# ------------------------------------------------------------------ is anybody there
def _get(url, most, service=SERVICE):
    """(the start of what's there, where it really was)"""
    with privacy.urlopen(urllib.request.Request(url, headers=HEADERS), service, timeout=ANSWER) as r:
        return r.read(most), r.geturl()


def _next(text, at):
    """The first address in a playlist, the last one if that's a piece of video (the newest)."""
    some = [x.strip() for x in text.splitlines() if x.strip() and not x.startswith("#")]
    url = address(urllib.parse.urljoin(at, some[0 if "#EXT-X-STREAM-INF" in text else -1])) if some else ""
    if not url:
        raise ValueError("an empty playlist")
    return url


def answers(url):
    """Does that station really send something? All the way to a bit of video: some give a VPN their playlist, and then nothing. Raises if it doesn't. Takes a
    while, so not on the GTK thread."""
    for _ in range(3):  # the list of sizes, the list of pieces, a piece
        some, at = _get(url, 65536)
        if not some.lstrip().startswith(b"#EXTM3U"):
            return bool(some)
        url = _next(some.decode("utf-8", "replace"), at)
    return bool(_get(url, 2048)[0])


def vpn():
    """Does this PC go online through a VPN now? Also if that leaks: to the station you're still behind one. Not on the GTK thread."""
    import netcheck
    try:
        return netcheck.check_vpn()["level"] != "bad"
    except Exception as e:  # noqa: BLE001 (then we just don't mention it)
        print("vpn check:", e)
        return False


# ------------------------------------------------------------------ the headlines
def _plain(text):
    """What a feed says, without its HTML, and without "The post … appeared first on …"."""
    text = re.sub(r"<(figcaption|figure|script|style)\b.*?</\1>", " ", text or "", flags=re.I | re.S)  # (what's said under a photo you don't see)
    if len(re.findall(r"<p\b", text, re.I)) > 1:
        text = re.sub(r"<img\b[^>]*>\s*<p\b[^>]*>.*?</p>", " ", text, count=1, flags=re.I | re.S)
    text = re.sub(r"</?(a|b|i|em|strong|span|u)\b[^>]*>", "", html.unescape(text), flags=re.I)
    text = html.unescape(re.sub(r"<[^>]*>", " ", text))
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s*\[\s*(more|…|\.\.\.)[^\]]*\]$", "", text)
    return re.sub(r"\s*The post .{0,300}(appeared first|first appeared) on .*$", "", text).strip()


def _when(text):
    t = email.utils.parsedate_tz(text or "")
    try:
        return calendar.timegm(t[:6] + (0, 0, 0)) - (t[9] or 0) if t else 0
    except (ValueError, OverflowError):
        return 0


def read(some, name, local, now):
    """The headlines in a feed: [{"title", "about", "from", "local", "at"}], in its own order: that's what they think matters most."""
    if len(some) >= MOST or b"<!DOCTYPE" in some or b"<!ENTITY" in some:
        raise ValueError("not a feed")
    out = []
    for x in ET.fromstring(some).iter("item"):
        title, at = _plain(x.findtext("title")), _when(x.findtext("pubDate"))
        if title and not OTHER.search(title) and at < now + 3600:
            out.append({"title": title, "about": _plain(x.findtext("description")), "from": name, "local": local, "at": at})
    return out


def words(title):
    """What a title is about: its words without the ones that are in every title, and floods, flooded and flooding are the same."""
    some = {re.sub(r"'s?$", "", w) for w in re.findall(r"[a-z][a-z']{2,}", title.lower().replace("’", "'"))} - STOP
    return {re.sub(r"(?<=[a-z]{4})(ing|ed)$|(?<=[a-z]{3})(?<!s)s$", "", w) for w in some} - STOP


def alike(titles, many=HOT):
    """How to tell if two of them are about the same thing: same(a, b). Newsrooms all word it their own way, so two words in common is enough, and for a name
    that's in a lot of them today (Cuba, say) that one."""
    names, titles = {}, set(titles)
    for t in titles:
        for w in {w for x in re.findall(r"\b[A-Z][\w'’]{2,}", t) for w in words(x)} - AROUND:
            names[w] = names.get(w, 0) + 1
    hot = {w for w, n in names.items() if n >= many}

    def same(a, b):
        both = words(a) & words(b)
        return a == b or len(both) >= 2 or bool(both & hot)
    return same


def mix(feeds, now):
    """All of them as one list: around here and the rest of the world in turn, each feed in turn, and every story once, however they word it."""
    fresh = [[s for s in some if now - s["at"] < FRESH] for some in feeds]
    if not any(fresh):  # (a quiet week)
        fresh = feeds
    same = alike(s["title"] for some in fresh for s in some)
    turns = {which: [s for row in itertools.zip_longest(*(some for some in fresh if some and some[0]["local"] is which)) for s in row if s] for which in (True, False)}
    out, many = [], {}
    while any(turns.values()) and len(out) < ALL:
        for which in (True, False):
            while turns[which] and len(out) < ALL:
                s = turns[which].pop(0)
                if many.get(s["from"], 0) < EACH and not any(same(s["title"], o["title"]) for o in out):
                    many[s["from"]] = many.get(s["from"], 0) + 1
                    out.append(s)
                    break
    return out


def onward(old, at, new):
    """The feeds were read again while you were at old[at]. (the list from now on, where you are in it). It goes on where it was, also if they reworded that one:
    what's new comes next, and what you had already keeps its turn."""
    if not old:
        return new, 0
    same, there, kept = alike((s["title"] for s in [*old, *new]), 2), {s["title"]: s for s in new}, []  # (2: a story is in each of them only once by now)
    had = {s["title"] for s in old}
    left = [s for s in new if s["title"] not in had]
    for i, o in enumerate(old):
        s = there.get(o["title"])
        if s:
            kept.append((i, s))
            continue
        s = next((s for s in left if same(s["title"], o["title"])), None)
        if s:
            left.remove(s)
            kept.append((i, s))
    before, after = [s for i, s in kept if i <= at], [s for i, s in kept if i > at]
    here = before and kept[len(before) - 1][0] == at  # (or it's gone, and then you get the next one)
    return before + left + after, (len(before) - 1 if here else len(before) % max(1, len(new)))


def headlines():
    """What's in the news now. Raises OSError if nobody answers. Not on the GTK thread."""
    privacy.check(SERVICE)
    got, now = {}, time.time()

    def one(i, name, local, url):
        try:
            got[i] = read(_get(url, MOST)[0], name, local, now)
        except (OSError, ValueError, ET.ParseError) as e:
            print(f"headlines, {name}:", repr(e))
    some = [threading.Thread(target=one, args=(i, *f), daemon=True) for i, f in enumerate(FEEDS)]
    for t in some:
        t.start()
    until = time.monotonic() + GIVE
    for t in some:
        t.join(max(0.0, until - time.monotonic()))
    out = mix([got[i] for i in sorted(got)], now)
    if not out:
        raise OSError("no feed answers")
    return out
