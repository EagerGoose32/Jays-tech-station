"""What day it is, for the TV: holidays, and what's in the news, and which of your own shows and movies go with that. tv.py puts them on.

The news is Wikipedia's: its pages of the last 30 days, and what's on its front page. Everyone gets the same pages, so nobody hears what you have:
the matching is done here. Off until you switch it on. No GTK in here."""
import datetime as dt
import json
import os
import random
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request

import kodi
import privacy
import sysutil as su
import tvmine

URL = "https://en.wikipedia.org/w/api.php?"
HEADERS = {"User-Agent": "JaysTechStation (+https://github.com/EagerGoose32/Jays-tech-station)"}
EVERY = 2 * 3600                      # seconds between looks at the news
DAYS = 30                             # days that something in the news counts
HALF = 7                              # days until it counts half as much: what's new, or in there again and again, goes first
SETTLED = 3                           # days after which Wikipedia's page of a day hardly changes any more, so it isn't asked for again
SOON = 600                            # seconds: you switch a few things on and off, and that's still one look
AGAIN = 14                            # days before the same movie or episode is the one for something again
RESTS = 7                             # days before the same subject in the news gets something on again
STALE = 14                            # but this many if nothing new happened since
ONCE = 45                             # and a person: they're on the front page for a week
MOST = 2                              # so many a day because of the news
KEEPS = 400                           # days it remembers what was on for what
_lock = threading.RLock()


# ------------------------------------------------------------------ the calendar
def _nth(y, month, weekday, n):
    """The nth Monday (0) of that month. n -1: the last one."""
    if n < 0:
        last = dt.date(y + month // 12, month % 12 + 1, 1) - dt.timedelta(days=1)
        return last - dt.timedelta(days=(last.weekday() - weekday) % 7)
    first = dt.date(y, month, 1)
    return first + dt.timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    n = h + k - 7 * ((a + 11 * h + 22 * k) // 451) + 114
    return dt.date(y, n // 31, n % 31 + 1)


# (its name, when(year) = the day itself, days before and after it that count too, words in a title or description, titles that go with it anyway, a day for grown-ups?)
# A title is a movie, a whole show, or "Show: Episode". What you don't have doesn't matter.
HOLIDAYS = (
    ("New Year", lambda y: dt.date(y, 1, 1), 1, 0, r"new year'?s (eve|day|party)|happy new year",
     ("The Twilight Zone", "When Harry Met Sally...", "Strange Days", "200 Cigarettes", "New Year's Eve", "The Hudsucker Proxy", "Ghostbusters II"), False),
    ("Martin Luther King Day", lambda y: _nth(y, 1, 0, 3), 0, 0, r"martin luther king\w*|civil rights", ("Selma", "Malcolm X", "The Boondocks: Return of the King"), False),
    ("Groundhog Day", lambda y: dt.date(y, 2, 2), 0, 0, r"groundhog day|time loop|same day over and over", ("Groundhog Day", "Edge of Tomorrow", "Palm Springs", "Happy Death Day"), False),
    ("Super Bowl Sunday", lambda y: _nth(y, 2, 6, 2), 0, 0, r"super bowl|football (team|game|coach|star|player)s?", ("Any Given Sunday", "The Longest Yard", "The Waterboy", "Friday Night Lights"), False),
    ("Valentine's Day", lambda y: dt.date(y, 2, 14), 1, 0, r"valentine'?s day", ("My Bloody Valentine", "True Romance", "Eternal Sunshine of the Spotless Mind"), False),
    ("St. Patrick's Day", lambda y: dt.date(y, 3, 17), 0, 0, r"(st\.?|saint) patrick\S*|leprechaun\w*", ("Leprechaun", "The Boondock Saints", "The Departed", "Gangs of New York"), False),
    ("April Fools' Day", lambda y: dt.date(y, 4, 1), 0, 0, r"april fool\S*|prank\w*|practical jokes?", ("April Fool's Day",), False),
    ("Easter", easter, 1, 0, r"easter(?! egg)", ("Life of Brian", "Monty Python's Life of Brian", "The Passion of the Christ", "Ben-Hur"), False),
    ("4/20", lambda y: dt.date(y, 4, 20), 0, 0, r"marijuana|weed|cannabis|stoners?|pot-?smok\w*|potheads?|bong|gets? stoned|4/20",
     ("Half Baked", "Friday", "Up in Smoke", "Pineapple Express", "Harold & Kumar Go to White Castle", "The Big Lebowski", "Dazed and Confused", "How High", "Super Troopers", "Grandma's Boy"), True),
    ("Earth Day", lambda y: dt.date(y, 4, 22), 0, 0, r"earth day|pollution|environmental\w*|global warming|climate change", ("Soylent Green", "WALL·E", "Food, Inc."), False),
    ("Mother's Day", lambda y: _nth(y, 5, 6, 2), 0, 0, r"mother'?s day", ("Psycho", "Serial Mom", "Throw Momma from the Train"), False),
    ("Memorial Day", lambda y: _nth(y, 5, 0, -1), 0, 0, r"memorial day", ("Saving Private Ryan", "Platoon", "Full Metal Jacket", "Band of Brothers", "The Thin Red Line"), False),
    ("Father's Day", lambda y: _nth(y, 6, 6, 3), 0, 0, r"father'?s day", ("The Godfather", "Finding Nemo"), False),
    ("the 4th of July", lambda y: dt.date(y, 7, 4), 1, 0, r"(4th|fourth) of july|independence day|july (4|fourth)\w*", ("Independence Day", "Born on the Fourth of July", "Jaws", "Team America: World Police"), False),
    ("Labor Day", lambda y: _nth(y, 9, 0, 1), 0, 0, r"labor day|on strike|labor union", ("Office Space", "Clerks", "Severance"), False),
    ("Talk Like a Pirate Day", lambda y: dt.date(y, 9, 19), 0, 0, r"pirates?", (), False),
    ("Columbus Day", lambda y: _nth(y, 10, 0, 2), 0, 0, r"columbus day", ("The Sopranos: Christopher",), False),
    ("Halloween", lambda y: dt.date(y, 10, 31), 8, 0, r"halloween|hallowe'en|trick[ -]or[ -]treat\w*|jack-o'-?lanterns?", ("Halloween", "Halloween II", "Hocus Pocus", "Trick 'r Treat", "The Cabin in the Woods", "Shaun of the Dead"), False),
    ("Veterans Day", lambda y: dt.date(y, 11, 11), 0, 0, r"veterans day|war (veteran|hero)s?|vietnam vets?", ("Generation Kill", "Jarhead", "Platoon", "Full Metal Jacket", "Gran Torino", "First Blood"), False),
    ("Thanksgiving", lambda y: _nth(y, 11, 3, 4), 3, 0, r"thanksgiving", ("Planes, Trains and Automobiles", "Squidbillies: Thanks-taking"), False),
    ("Black Friday", lambda y: _nth(y, 11, 3, 4) + dt.timedelta(days=1), 0, 0, r"black friday|shopping mall|consumerism", ("Dawn of the Dead", "Mallrats"), False),
    ("Festivus", lambda y: dt.date(y, 12, 23), 0, 0, r"festivus", ("Seinfeld: The Strike",), False),
    ("Christmas", lambda y: dt.date(y, 12, 25), 13, 1, r"christmas|x-?mas|santa(?! (monica|barbara|fe|cruz|ana|clara|maria|rosa))|yuletide|kris kringle",
     ("Die Hard", "Die Hard 2", "Home Alone", "Home Alone 2: Lost in New York", "Gremlins", "Elf", "Bad Santa", "Krampus", "It's a Wonderful Life", "A Christmas Story", "Trading Places",
      "Lethal Weapon", "Eyes Wide Shut", "The Sopranos: ...To Save Us All From Satan's Power", "The Twilight Zone: The Night of the Meek"), False),
)
# (they follow the Jewish calendar: the first evening)
HANUKKAH = {2026: (12, 4), 2027: (12, 24), 2028: (12, 12), 2029: (12, 1), 2030: (12, 20), 2031: (12, 9), 2032: (11, 27), 2033: (12, 16), 2034: (12, 6), 2035: (12, 25)}


def holidays(day):
    """[(its name, is it the day itself?, words, titles, for grown-ups?)] of that day. The day itself goes first."""
    out = []
    for name, when, before, after, words, titles, grown in HOLIDAYS:
        for y in (day.year, day.year + 1):
            off = (day - when(y)).days
            if -before <= off <= after:
                out.append((name, off == 0 or name == "New Year", words, titles, grown))
    if day.weekday() == 4 and day.day == 13:
        out.append(("Friday the 13th", True, r"friday the 13th|bad luck|jinx\w*|curse[ds]?", ("Friday the 13th", "Final Destination", "Final Destination 2", "Final Destination 5", "Freaky Friday"), False))
    if day.year in HANUKKAH and 0 <= (day - dt.date(day.year, *HANUKKAH[day.year])).days < 8:
        out.append(("Hanukkah", (day - dt.date(day.year, *HANUKKAH[day.year])).days == 0, r"han+uk+ah|chanukah|menorah|dreidel", ("The Hebrew Hammer", "Eight Crazy Nights", "Uncut Gems"), False))
    return sorted(out, key=lambda h: not h[1])


# ------------------------------------------------------------------ the news
class Story:
    """One line of it. up: the headings it's under ("2026 Iran war"). links: the articles it links to."""

    def __init__(self, day, part, text, links=(), up=(), full=()):
        self.day, self.part, self.text, self.links, self.up = day, part, text, list(links), list(up)
        self.full = list(full or links)  # (the same, with what's in brackets: "Keith Bostic (American football)")


def _bare(wiki):
    """(the words, the articles it links to, those with what's in brackets) of a line of Wikipedia's own writing."""
    links = []

    def link(m):
        to, _, shown = m[1].partition("|")
        links.append(to.split("#")[0].strip())
        return shown or to
    text = re.sub(r"<!--.*?-->|<ref.*?</ref>|</?\w[^>]*>", "", wiki)
    text = re.sub(r"\[https?://\S+(\s[^\]]*)?\]", "", text)
    text = re.sub(r"\[\[([^\[\]]+)\]\]", link, text)
    for _ in range(3):
        text = re.sub(r"\{\{[^{}|]*\|?([^{}|]*)[^{}]*\}\}", r"\1", text)
    return " ".join(text.replace("&nbsp;", " ").replace("'''", "").replace("''", "").split()), [_no_brackets(x) for x in links], links


def _no_brackets(name):
    return re.sub(r" \([^)]*\)$", "", name)


def stories(wiki, day):
    """[Story] of a page. Only the ends of its lists: the rest is headings."""
    lines, part, up, out = re.sub(r"<!--.*?-->", "", wiki, flags=re.S).split("\n"), "", {}, []
    deep = [len(re.match(r"\**", x)[0]) for x in lines]
    for i, line in enumerate(lines):
        if not deep[i]:
            if m := re.fullmatch(r"\s*'''(.+?)'''\s*", line):
                part, up = m[1], {}
            elif line.startswith("|"):  # (the front page: |recentdeaths =)
                part, up = line.strip("|= "), {}
            continue
        text, links, full = _bare(line.lstrip("* "))
        up = {**{d: t for d, t in up.items() if d < deep[i]}, deep[i]: text}
        if not (i + 1 < len(lines) and deep[i + 1] > deep[i]) and text:
            out.append(Story(day, part, text, links, [t for d, t in sorted(up.items()) if d < deep[i]], full))
    return out


FRONT = "front page"
_ITN = "Template:In the news"
_FILM = re.compile(r"\b(act(or|ress)|film ?maker|(film|television|TV|theatre|stage|voice|animation|music video)\b.*\bdirector|comedian|screenwriter|entertainer|singer|rapper|musician|television (host|presenter|personality)|puppeteer)", re.I)


def _page_of(d):
    return f"Portal:Current events/{d.year} {d:%B} {d.day}"


def _ask(**what):
    """Wikipedia's answer about up to 50 pages at once. Raises OSError if it can't, or may not."""
    url = URL + urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": 2, "redirects": 1, **what})
    with privacy.urlopen(urllib.request.Request(url, headers=HEADERS), "news") as r:
        got = json.loads(r.read(8_000_000).decode("utf-8", "replace"))
    if "query" not in got:
        raise OSError(f"Wikipedia says {str(got.get('error', got))[:200]}")
    return got["query"]


def _news_file():
    return os.path.join(su.HOME, ".cache/jays-tech-station/tv-news.json")


def _kept_news():
    """{"days": {day: its page}, "at": {day: the day we asked}, "front": the front page, "who": {article: is that an actor or so?}}"""
    try:
        with open(_news_file()) as f:
            got = json.load(f)
        return {"days": dict(got["days"]), "at": dict(got["at"]), "front": str(got["front"]), "who": dict(got["who"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"days": {}, "at": {}, "front": "", "who": {}}


def _keep_news(kept):
    path = _news_file()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".new", "w") as f:
            json.dump(kept, f)
        os.replace(path + ".new", path)
    except OSError as e:
        print("tv, news:", e)


def _read_news(kept, today):
    """[Story] out of what we have, the newest first."""
    out = stories(kept["front"], today)
    for s in out:
        s.part = FRONT
    for d in (today - dt.timedelta(days=i) for i in range(DAYS + 1)):
        out += stories(kept["days"].get(d.isoformat(), ""), d)
    for s in out:
        s.links = [n for n, full in zip(s.links, s.full) if _in_film(full, s, kept["who"])] if s.part in (FRONT, "Arts and culture") else []
    return out


def _in_film(name, story, who):
    """Is that somebody who acts or directs? Not a football player with the same name."""
    if name != _no_brackets(name):
        return bool(_FILM.search(name))
    return who[name] if name in who else bool(_FILM.search(story.text))


def _today(now=None):
    return dt.datetime.fromtimestamp(time.time() if now is None else now, dt.timezone.utc).date()


def fetch(now=None):
    """The news of the last 30 days, and the front page. The first time that's one question for all of it, after that only for the days that can still change.
    Raises OSError if it can't, or may not."""
    today, kept = _today(now), _kept_news()
    days = [today - dt.timedelta(days=i) for i in range(DAYS + 1)]
    ask = {_page_of(d): d for d in days if d.isoformat() not in kept["days"] or _ago(kept["at"].get(d.isoformat(), "2000-01-01"), d.isoformat()) < SETTLED}
    names = [_ITN, *ask]
    for i in range(0, len(names), 40):
        for page in _ask(prop="revisions", rvprop="content", rvslots="main", titles="|".join(names[i:i + 40])).get("pages", ()):
            if page.get("revisions"):  # (today's isn't there yet, early in the day)
                wiki = page["revisions"][0]["slots"]["main"]["content"]
                if page["title"] == _ITN:
                    kept["front"] = wiki
                elif page["title"] in ask:
                    d = ask[page["title"]].isoformat()
                    kept["days"][d], kept["at"][d] = wiki, today.isoformat()
    there = {d.isoformat() for d in days}
    for k in ("days", "at"):
        kept[k] = {d: x for d, x in kept[k].items() if d in there}
    _keep_news(kept)
    if _look_up(kept, today):
        _keep_news(kept)
    return _read_news(kept, today)


def _look_up(kept, today):
    """Ask what everybody in the arts news and on the front page does. All of them, not only who's in your movies: then nobody hears who that is."""
    pages = stories(kept["front"], today) + [s for w in kept["days"].values() for s in stories(w, today) if s.part == "Arts and culture"]
    names = list(dict.fromkeys(n for s in pages for n in s.full if n and n == _no_brackets(n) and not re.search(r"\d|[:|{}<>]", n)))
    kept["who"] = {n: x for n, x in kept["who"].items() if n in set(names)}
    names = [n for n in names if n not in kept["who"]][:250]
    try:
        for i in range(0, len(names), 50):
            got = _ask(prop="description", titles="|".join(names[i:i + 50]))
            to = {x["from"]: x["to"] for k in ("normalized", "redirects") for x in got.get(k, ())}
            about = {p["title"]: p.get("description", "") for p in got.get("pages", ())}
            for n in names[i:i + 50]:
                end = to.get(n, n)
                kept["who"][n] = bool(_FILM.search(about.get(to.get(end, end), "")))
    except (OSError, ValueError, KeyError, TypeError) as e:  # then it goes by what the news says about them
        print("tv, news, people:", e)
    return bool(names)


GRIM = re.compile(r"\b(kill(s|ed|ing)?|dead|deaths?|die[sd]?|dying|injur\w+|wounded|murder\w*|massacre\w*|shooting|stabb\w+|bomb\w*|attack\w*|crash\w*|rape\w*|abus\w+|suicide|execut(es|ed|ions?)|victims?|missing)\b", re.I)
SAD = ("Disasters and accidents", "Law and crime", "Armed conflicts and attacks")
HURT = re.compile(r"\b(kill(s|ed|ing)?|dead|deaths?|die[sd]?|dying|injur\w+|wounded|murder\w*|shooting|shot|shootouts?|stabb\w+|rape\w*|abus\w+|suicide|hostages?|victims?)\b", re.I)
CRIMES = ("hackers", "a robbery", "surveillance", "artificial intelligence")   # these are often in "Law and crime", or about a cyberattack: fine, as long as nobody got hurt


def fine(name, grim, story):
    """May that be the reason for something funny?"""
    if name in CRIMES:
        return not HURT.search(story.text)
    return grim or not (GRIM.search(story.text) or story.part in SAD)

# Americans in Iran: on the ground, or bombing it. Not plans, threats, or ships on their way there.
_US = r"(U\.?S\.?|United States|American)('s)?"
_UNIT = rf"({_US}( [\w-]+){{0,3}} (troops|soldiers|(ground|special|special operations) forces|marines|paratroopers|commandos|rangers|special operators|infantry)|(U\.?S\.? )?(marines|navy seals|seal team \w+|delta force|green berets|army rangers|(82nd|101st) airborne)|(troops|soldiers|marines) from the {_US})"
_DOES = r"(land(s|ed|ing)?|raid(s|ed|ing)?|storm(s|ed|ing)?|seiz(e|es|ed|ing)|captur(e|es|ed|ing)|enter(s|ed|ing)?|cross(es|ed|ing)?|invad(e|es|ed|ing)|secur(e|es|ed|ing)|recover(s|ed|ing)?|rescu(e|es|ed|ing)|clash(es|ed|ing)?|fight(s|ing)?|fought|kill(s|ed)?|wound(s|ed)?|withdr(aw|aws|ew|awing)|advanc(e|es|ed|ing)|parachut\w+|launch(es|ed)?|carr(y|ies|ied) out|conduct(s|ed)?|are on the ground|occup(y|ies|ied)|take control|took control|deployed (in|inside|into|to|on))"
_THERE = r"((in|into|inside|on|onto|near|within|across|at|enter\w*|invad\w*|raid\w*|storm\w*|seiz\w*|captur\w*|occup\w*)( the| southern| northern| western| eastern| central| mainland| an?)*( [\w'’-]+){0,3} (Iran(?!ian| war| conflict)|Iranian (soil|territory|mainland|coast|island|islands|city|port|nuclear)|Kharg|Qeshm|Abu Musa|Larak|Hormuz Island|Greater Tunb|Lesser Tunb|Bandar Abbas|Chabahar|Bushehr|Isfahan|Natanz|Fordow|Tehran|Abadan|Khorramshahr|Khuzestan))"
_AIR = r"\b(air ?strikes?|strikes?|struck|missiles?|drones?|bombs?|bombing|sorties)\b"
_FEET = r"\b(land(s|ed)?|raid\w*|storm(s|ed|ing)?|seiz(e|es|ed|ing)|enter(s|ed|ing)?|invad\w+|invasion|ground (troops|forces|operations?|offensive|assault)|special forces|commandos|paratroopers|on the ground)\b"
_MAYBE = r"\b(could|may|might|would|will|plan(s|ned|ning)?|considers?|considering|weigh(s|ing)|threat\w*|warn(s|ed|ing)?|rul(es|ed|ing) out|no (ground )?troops|if|prepar\w+|propos\w+|calls? for|urg(e|es|ed|ing)|den(y|ies|ied)|oppos\w+|against (a|any|sending)|demand\w*|options?|to (invade|send|deploy)|intelligence that)\b"


def _parts(text):
    """Its sentences."""
    return re.split(r"(?<!\b[A-Z]\.)(?<!\bNo\.)(?<!\bSt\.)(?<!\bDr\.)(?<!\bLt\.)(?<!\bCol\.)(?<=[.;])\s+(?=[A-Z])", text)


def on_the_ground(s):
    """Is this about American troops, doing something on the ground in Iran?"""
    where = " / ".join(s.up)
    if "Iran" not in s.text + where:
        return False
    for part in _parts(s.text):
        if re.search(_MAYBE, part, re.I) or re.search(_AIR, part, re.I) and not re.search(_FEET, part, re.I):
            continue
        there = re.search(_THERE, part) or re.search(r"(operation|raid|invasion|landing|battle|offensive|incursion|assault)s?( \w+)? (in|on|of) (Iran\b|Kharg|Qeshm)", where, re.I)
        if there and (re.search(rf"\b{_UNIT}\b.*\b{_DOES}\b|\b{_DOES}\b.*\b{_UNIT}\b", part, re.I) or
                      re.search(rf"\b{_US} .*\b(ground (invasion|offensive|assault|operations?|raid|incursion)|amphibious (assault|landing)|boots on the ground)\b", part, re.I)):
            return True
    return False


_ROLE = r"(?i:military|army|navy|air force|marine corps|forces|warplanes|jets|bombers|fighter jets|aircraft|drones?|warships?|central command|centcom|armed forces)"
_WHO = rf"({_US}( {_ROLE})*|CENTCOM|Pentagon)( \([^)]*\))?( B-?(2|52|1) [\w ]*bombers)?( and (Israel|Israeli)( {_ROLE})?)?"
_SAYS = rf"( (says?|said|announces?|announced|confirms?|confirmed|reports?|claims?|states?|on X|that|its?|they|their|the|{_US}|{_ROLE}|has|have|had|also|again|jointly|\w+ly))*"
_HITS = r"((carr(y|ies|ied) out|conduct(s|ed)?|launch(es|ed)?|begin(s)?|began|complet(e|es|ed)|start(s|ed)?|resum(e|es|ed)|continu(e|es|ed)|perform(s|ed)?|expand(s|ed)?)( [\"\w,'’-]+){0,6} (air ?strikes?|strikes?|bombings?|bombing campaign|attacks?|raids?|sorties)|bomb(s|ed)?|strikes?|struck|attack(s|ed)?|hit(s)?|target(s|ed)?|destroy(s|ed)?|airstrikes?)"
_PLACES = r"(Iran(?!ian|[–-]backed| war| conflict)|Iranian (military|nuclear|missile|naval|air|oil|coastal|radar|drone|government|soil|territory|targets?|sites?|bases?|ports?|cit(y|ies)|positions?|facilit(y|ies)|infrastructure|islands?)|Tehran|Kharg|Qeshm|Bandar Abbas|Chabahar|Bushehr|Isfahan|Natanz|Fordow|Abadan|Ahvaz|Shiraz|Tabriz|Kermanshah|Khuzestan|IRGC|Islamic Revolutionary Guard)"


_OVER = r"\b(no( \S+){0,3} (air ?)?strikes|not (conduct\w*|strik\w+)|halt(s|ed|ing)?|paus(e|es|ed|ing)|cancel\w*|call(s|ed)? off|suspend\w*|stop(s|ped)?|funeral|fears?|marches|protest\w*|potential|first day of|initial|early stages)\b"


def bombing(s):
    """Is this about Americans bombing Iran?"""
    if "Iran" not in s.text + " / ".join(s.up):
        return False
    does = rf"\b{_WHO}{_SAYS} {_HITS}\b[^.;]*\b{_PLACES}"
    did = rf"\b{_US}([ –-]Israeli)?( military)? (\"self-defense\" )?(missile |air|air |drone |bunker buster )?(strikes?|bombings?|raids?)\b[^.;]*\b{_PLACES}"
    by = rf"\b{_PLACES}\b[^.;]*\b(hit|struck|damag\w+|destroyed|killed|bombed|sustains[^.;]*) [^.;]*\b(Israeli( and |[ –-]))?{_US}([ –-]Israeli)? (military )?(air ?)?(strikes?|missiles?)"
    return any(re.search(does, x) or re.search(did, x) or re.search(by, x) for x in _parts(re.sub(r"\s*\([A-Z][^)]*\)", "", s.text)) if not re.search(_MAYBE, x, re.I) and not re.search(_OVER, x, re.I))


def in_iran(s):
    return on_the_ground(s) or bombing(s)


def _takeover(s):
    return s.part.startswith("Business") and _DEAL(s)


def _past(text, m, year):
    """Is that about long ago? "the 2021 coup", "a robbery in 1992" """
    if m.end() - m.start() > 70:
        return False
    after = re.match(r"[^.,;:]{0,25}?\b(in|since|of|from|during|on)( the| early| late| mid)*( \w+)?( \d+,)? ((19|20)\d\d)\b", text[m.end():])
    before = re.search(r"\b((19|20)\d\d)(?:[–-]\d+)?(?: [\w'’-]+){0,2} $", text[:m.start()])
    return any(x and int(x) < year for x in (after and after[5], before and before[1]))


class Says:
    """Is a story about something? key: the words that say so. need: words that have to be in the same sentence too. no: words that make it about something else.
    parts, skip: only in, or never in, these parts of the news. What was long ago doesn't count."""

    def __init__(self, key, need=None, no=None, parts=None, skip=None):
        self.key, self.need, self.no = (x and re.compile(rf"(?<!\w)(?:{x})(?!\w)", re.I) for x in (key, need, no))
        self.parts, self.skip = parts, skip

    def __call__(self, s):
        if self.parts and not s.part.startswith(self.parts) or self.skip and s.part.startswith(self.skip):
            return False
        for x in _parts(s.text):
            if any(not _past(x, m, s.day.year - (s.day.month < 4)) for m in self.key.finditer(x)) and (not self.need or self.need.search(x)) and not (self.no and self.no.search(x)):
                return True
        return False


# (the parts of the news)
_WAR, _BAD, _NATURE, _TECH, _LAW, _ART, _BIZ = "Armed", "Disasters", "Health", "Science", "Law", "Arts", "Business"
_CHIEF = r"president|(prime |deputy |foreign |interior |finance |defen[cs]e |education |transport |health )?ministers?|premier|governor|mayor|director|chair(man|woman|person)|CEO|chief( executive)?|secretary|senator|commissioner|government|cabinet|chancellor|general|leader|representative|congress(man|woman)|king|queen|coach"
_DEAL = Says(r"acquires?|acquired|acquisition of|to (buy|purchase)|buyout|merges?|merger|takeover", r"billion|million|compan(y|ies)|corporation|firm|bank|airlines?|manufacturer|platform|conglomerates?|Corp|Inc",
             r"chips|aircraft|jets|air ?liners?|stakes?|shares? of|submarines?|weapons|missiles|LNG|crude|vaccines?|tariffs?")

# What you can play something for (Settings, or TV setup → Holidays and news): {what it's called in your settings: (what you pick, what the guide says, is a story about it?, on how many days of
# 2026 that was in there)}. Only what's in the news about once a month, or you'd wait forever. The numbers are from Wikipedia's news of that year.
EVENTS = {
    "iran": ("Americans bomb Iran, or are on the ground there", "Iran", in_iran, 48),
    "ukraine": ("Russia and Ukraine", "Russia and Ukraine", Says(r"Ukrain\w*|Kyiv|Zelenskyy?", r"Russia\w*|Moscow|Kremlin|Putin", skip="Sports"), 166),
    "cuba": ("Cuba", "Cuba", Says(r"Cubans?|Cuba|Havana|Fidel Castro|Ra[uú]l Castro|D[ií]az-Canel", None, r"Cuban[- ]American|sandwich\w*", skip="Sports"), 51),
    "korea": ("North Korea", "North Korea", Says(r"North Korea\w*|Kim Jong Un|Pyongyang"), 34),
    "peace": ("A ceasefire or a peace deal", "a ceasefire", Says(
        r"ceasefires?|peace (deal|agreement|treaty|accord)|truce", r"agree(s|d|ment)?|announc\w+|reach(es|ed)?|sign(s|ed)?|accept(s|ed)?|declar\w+|extend(s|ed)?|extension|begins?|began|(takes?|took|goes|went|comes|came) into (effect|force)|takes? effect|broker(s|ed)?|approv(es|ed)",
        r"violat\w+|breach\w*|despite|until|unless|collaps\w+|reject\w*|refus\w*|den(y|ies|ied)|not|never|no|former|accus\w+|break(s|ing)? the|broke|kill(s|ed|ing)?|wounded|injured|since|if|amid(st)?|prices?|could|proposal|propos\w+|would|stocks?|fragile|ends? the|launches|strikes a|cancel\w*|unfulfilled|released?|implement\w*|didn\'t|support a"), 17),
    "coup": ("A coup", "a coup", Says(
        r"coup( d'état|s| attempts?| plot)?|overthrows?|seizes? power", r"attempt\w*|stag\w+|thwart\w*|foil\w*|plot\w*|launch\w*|announce\w*|soldiers|military|army|officers|armed forces|junta|declar\w+",
        r"coup-related|sentenc\w+|convict\w*|trial|charged|court|anniversary|since|(weeks?|months?|years?) after|elections?|described? .* as|describes|declassif\w+|died|postpone\w*|calls? on|accuses", skip=("Sports", _ART)), 2),
    "vote": ("An election, anywhere", "an election", Says(
        r"votes? to elect|(wins?|won|win) (?:[^.;]{0,90} )?(re-?)?election|(re-?)?elected( as)?( the)?( \w+){0,3} (president|prime minister|governor|mayor|chancellor|speaker|leader)|(is|are|was|been) (re-?)?elected|holds? (?!no )[^.;]{0,60}\belections?|wins? [^.;]{0,120}by-election|(general|presidential|parliamentary|legislative|midterm|state|local|snap) elections? (is|are) (being )?held|defeats [^.;]{0,60}\b(election|runoff|primary)",
        None, r"newly[ -]elected|postpone\w*|invalidat\w+|fraud|after being elected|was elected in|pope|cardinals?|annul\w*|awards?|landslide in|former [^.]{0,60}(arrest|sentenc|charg)\w+|until a new|resignation|further elections|(ahead of|before) (the|its|an?|this|next|upcoming)[^.;]{0,40} elections?"), 88),
    "resign": ("Somebody in power quits or gets thrown out", "somebody quit", Says(
        r"resigns?|resigned|steps? down|stepped down|announces? (his|her|their) (resignation|retirement)|(is|are|been|gets?) (ousted|sacked|fired|impeached|(dismissed|removed) (as|from office|from (his|her|their) (post|position)))|ousts|impeaches|(sacks|fires|dismisses)( [\w'’-]+){0,8} (minister|secretary|director|chief|commissioner|general|chair\w*|governor|ambassador|commander|cabinet)|(motion|vote) of no confidence passes",
        _CHIEF, r"demand\w*|call(s|ed|ing)? (for|on)|urg(e|es|ed|ing)|refus\w*|reject\w*|not (to )?(resign|step down)|(case|charges?|lawsuit|appeal|claims?|allegations?|petition|complaint) against|dismisses (a|an|the|his|her|their)? ?(\w+ )?(case|charges?|lawsuit|appeal|claims?|allegations?|reports?|request|petition)|survives|(would|could|may|might|will|should|he|she|they) (not )?(resign|step down)|threaten\w*|to resign|won't", skip=("Sports", _BAD)), 63),
    "protest": ("Big protests", "protests", Says(
        r"(thousands|hundreds|millions|[\d,.]+,000|half a million|mass|nationwide|large-scale|widespread)\b[^.;]{0,90}\b(protest(s|ers|ed|ing)?|rall(y|ies)|demonstrat(e|es|ed|ors|ions?|ing)|march(es|ed)?)|(protests?|demonstrations?|riots?|unrest)\b[^.;]{0,60}\b(erupts?|breaks? out|broke out|spreads?)|(protesters|demonstrators|rioters) (storm|clash|block|occupy)\w*",
        None, r"in protest of|resigns?|pardon\w*|sentenced|convicted|anniversary of the \d{4}|charged with|vote to elect|vote for|report(s|ed)? that|general strikes?|ahead of", skip="Sports"), 48),
    "tariffs": ("Tariffs", "tariffs", Says(r"tariffs?", None, r"(electricity|power|energy|water|fuel|gas)( \w+)? tariffs?|(power|electricity) (outages?|generation)|load[ -]shedding|to avoid"), 31),
    "pope": ("The pope", "the pope", Says(r"(?-i:Pope [A-Z]\w+|[Tt]he Pope)|the pope|papal|Vatican|Holy See|conclave", None, r"in anticipation of|embezzl\w+|appeals court", skip="Sports"), 17),
    "strike": ("Workers go on strike", "a strike", Says(
        r"(go|goes|went|are|is|remain) on (an? |the )?([\w-]+ )?strike|walkouts?|strike action|general strikes?|(workers|unions?|employees|nurses|teachers|drivers|staff|pilots|doctors|crews?|actors|writers|dockworkers|syndicate)\b[^.;]{0,80}\b(stage|begin|hold|start|launch|organize)s? (an?|their|its)\b[^.;]{0,40}\bstrike",
        None, r"hunger strikes?|air ?strikes?|drone|missiles?|militar\w+|armed|political violence|avert\w*|platoons|ends? (a|the|their)|calls for a", skip=(_WAR, "Sports")), 9),
    "deal": ("One big company buys another", "a takeover", _takeover, 14),
    "arms": ("The military-industrial complex", "the military-industrial complex", Says(
        r"Lockheed Martin|Raytheon|(?-i:RTX)|Northrop( Grumman)?|General Dynamics|BAE Systems|Rheinmetall|Anduril|Palantir|arms (sales?|deals?|manufacturers?|exports?|makers?|shipments?|agreements?|embargo|industry|packages?)|weapons (sales?|deals?|manufacturers?|exports?|packages?|contracts?|makers?)|(defen[cs]e|military) (contractors?|contracts?|spending|budgets?|export deal)|military aid|(sale|purchase|sell|buy|export) (of )?[^.;]{0,60}\b(fighter jets|missiles|weapons|tanks|warplanes|submarines|F-35s?|F-16s?|air[ -]defen[cs]e systems?|radar system)",
        None, r"robbery|cotton|rare earth|nuclear weapons sales"), 14),
    "space": ("Rockets, astronauts and space", "space", Says(
        r"(?-i:NASA|ESA|JAXA|ISRO)|SpaceX|Starship|astronauts?|cosmonauts?|taikonauts?|space (station|telescope|probe|agency|shuttle|mission)|Blue Origin|rocket launch(es|ed)?|spacecraft|spaceflight|lunar (lander|orbit|rover|mission)|(Mars|moon) (rover|landing)",
        None, r"Nasdaq|IPO|initial public offering|stocks?|shares|debuts?|bonds?|trillionaire|Hamas|flood\w*|wildfires?", skip=("Sports", _WAR)), 33),
    "ai": ("Artificial intelligence", "AI", Says(
        r"artificial[ -]intelligence|(?-i:A\.?I\.?)|(?-i:AI-\w+)|chat ?bots?|ChatGPT|OpenAI|Anthropic|humanoid robots?|deep ?fakes?|large language models?|self-driving|robotaxis?|autonomous (weapons?|vehicles?|agents?)",
        None, r"demand (for|driven)|citing demand|amid (a |an )?(surge|gains?|increased|boom)|surge of investment|record exports?|exports (reach|rise|rose|hit|grew)\w*|value of [^.]*exports?|bonus agreement|index|cooling|Amnesty|bonds?", skip="Sports"), 51),
    "hack": ("Hackers", "hackers", Says(r"hackers?|(?-i:hacks?)|hacking|hacked|cyber-?attacks?|data (breach|leak)|ransomware|spyware|malware", None, r"hack(ed|ing|s)( \w+){0,3} (to|into) (death|pieces)|machetes?|axes?|life ?hacks?", skip="Sports"), 22),
    "cartel": ("Drug cartels and smugglers", "the cartels", Says(r"(?<!price )cartels?|drug (traffick|smuggl|lord|ring)\w*|(cocaine|fentanyl|heroin|methamphetamine)( \w+){0,3} (smuggl|traffick|seiz|bust)\w*|seiz\w+[^.;]{0,80} (cocaine|fentanyl|heroin|methamphetamine)|(tonnes?|tons|kilograms|kilos|kg|pounds|shipment|smuggl\w+|seiz\w+)( \w+){0,4} (of )?(cocaine|fentanyl|heroin|methamphetamine)",
                                                                      None, r"antitrust|price-fixing|electricity exports|her husband|overdos\w+", skip="Sports"), 63),
    "heist": ("A robbery or something stolen", "a robbery", Says(
        r"heists?|steals?|stole|stolen|theft|robber(y|ies|s)|robbed|robs|thieves|burglar\w*|loot(s|ed|ers|ing)?", r"museum|bank|jewel\w*|diamonds?|gold|painting?s?|artworks?|necklace|treasures?|helmet|crown|cash|vault|stores?|shops?|thieves|robbers|burglars?|trucks?|armou?red|heists?|[mb]illion|casino|crypto\w*|statues?|manuscripts?|relics?|artifacts?",
        r"cattle|murder\w*|executes|execution|election|vot(es?|ing)|data|databases?|records|secrets?|fraud|militants?|alerts?|rape\w*|sentenced to death|insurgents?|rebels|indict\w+|resigns?|probe|goals?|soldiers|troops|settlers|Grand Theft Auto", parts=(_LAW, _ART, _BIZ)), 14),
    "corrupt": ("Corruption", "corruption", Says(r"corruption|brib(e|es|ery|ed|ing)|embezzl\w+|money[ -]laundering|kickbacks?|graft|racketeering", None, r"dismisses|acquitted|skin graft|anti-corruption (protests?|party)", skip="Sports"), 74),
    "spies": ("Spies", "spies", Says(r"spy|spies|spying|spied|espionage|double agent|(?-i:MI5|MI6|Mossad)|secret agents?|wiretap\w*", None, r"spy (satellite|plane|balloon)|extramarital|murder|aircraft|released from", skip="Sports"), 20),
    "storm": ("A hurricane or tornado", "a storm", Says(r"hurricanes?|typhoons?|cyclones?|tropical storm|tornado(es)?|superstorm", None, r"without a hurricane|Eurofighter|fighter jets|football|baseball|basketball|rugby", skip=("Sports", _WAR)), 39),
    "fire": ("Wildfires", "wildfires", Says(r"wild ?fires?|bush ?fires?|forest fires?|brush fires?", None, r"helicopter|parliament|vaccin\w+|reopens", skip=("Sports", _WAR)), 46),
    "flood": ("Floods", "floods", Says(r"floods?|flooding|flooded|landslides?|mudslides?|dam (collapse|failure|burst)s?", None, r"landslide (victory|win|election|majority|defeat|vote)|by a landslide|flood[ -]?(control|mitigation)|flood of|mine|plunder|garbage", skip=("Sports", _WAR, "Politics", _LAW)), 105),
    "quake": ("An earthquake", "an earthquake", Says(r"earthquakes?|aftershocks?|quakes?|tsunami", None, r"anniversary|political earthquake", skip=("Sports", _WAR, "Politics", _LAW)), 36),
    "heat": ("A heat wave", "the heat", Says(r"heat ?waves?|hottest (ever )?(day|month|year|summer|temperatures?|june|july|august)|record(-breaking)? (heat|high temperature|temperatures?)s?|highest (ever )?temperature|(national |all-time )?temperature records?", None, r"butterfl\w+|pride|protest\w*|coldest|record low", parts=(_NATURE, _BAD, _TECH)), 21),
    "snow": ("Snowstorms and avalanches", "the snow", Says(r"blizzards?|snow ?storms?|nor'easter|winter storms?|avalanches?|heavy snow\w*|record snow\w*|snowfall", None, r"Gaza|refugee tents|flooding", skip=("Sports", _WAR)), 24),
    "plane": ("A plane crash", "a plane crash", Says(r"(plane|aircraft|jet|helicopter|airliner|airplane|flight|Boeing|Airbus|Cessna)\b[^.;]{0,120}\b(crash(es|ed)?|crash-land\w*)|(plane|air|helicopter|jet|aviation) crash", None, r"shot down|drones?|car crash|stock|market|train|convict\w*|trial|anniversary", skip="Sports"), 68),
    "virus": ("An outbreak of a disease", "an outbreak", Says(r"outbreaks?|epidemic|ebola|measles|cholera|bird flu|mpox|marburg|hantavirus|pandemic|avian influenza", None, r"(tornado|wildfire) outbreak|outbreak of (the )?(war|violence|fighting|hostilities|conflict)|pre-\S*pandemic|before the pandemic|since the( \S+)? pandemic|computer virus|world cup|trains?", skip=("Sports", _WAR)), 109),
    "awards": ("Oscars, Emmys, Grammys and so on", "the awards", Says(r"(Academy|Emmy|Grammy|Golden Globe|Tony|BAFTA|Primetime Emmy|MTV Video Music|VMA|Game) Awards?|The Game Awards|Oscars|Emmys|Grammys|Palme d'Or|Eurovision|Golden (Globes?|Lion|Bear)", None, r"boycott\w*|withdraws?", parts=(_ART,)), 17),
    "football": ("American football", "football", Says(r"American football|(?-i:NFL)|Super Bowl|college football|gridiron"), 18),
    "soccer": ("Soccer", "soccer", Says(r"association football|FIFA|World Cup final|UEFA|Champions League|Copa América|Premier League", None, r"basketball|cricket|rugby|volleyball|hockey|visas?|ebola|futsal"), 86),
    "basketball": ("Basketball", "basketball", Says(r"basketball|(?-i:W?NBA)"), 26),
    "racing": ("Car racing", "racing", Says(r"auto racing|stock car|motorsport|NASCAR|Formula One|IndyCar|Indianapolis 500|Daytona 500|Le Mans|Grand Prix", None, r"motorcycle|MotoGP|cycling|horse|former NASCAR|skat\w+|judo|athletics"), 17),
}
SPORTS = ("football", "soccer", "basketball", "racing")
DAY_NAMES = [h[0] for h in HOLIDAYS] + ["Hanukkah", "Friday the 13th"]
DAY = "day:"                          # before the name of a holiday, in a trigger
RESTING = {1: "Every time", 7: "Once a week at most", 30: "Once a month at most"}
YOURS = 4                             # so many of yours a day. (What's left has its turn on the next day of news)
# Yours: {"id", "event": one of EVENTS or DAY + a holiday, "kind": "movie", "title": tvmine.known_as() of it} or {"kind": "show", "title", "season", "episode" (or None for any), "name": the
# episode's title}, and "hour", and "rest": the days in between. This one is there until you change something
READY = [{"id": 1, "event": "iran", "kind": "show", "title": "show:the sopranos", "season": 6, "episode": 19, "name": "The Second Coming", "hour": 21, "rest": 1}]  # A.J. saw it coming


def triggers():
    mine = su.conf_get("tv_when")
    return READY if mine is None else mine


def save_trigger(tr):
    """A new one (without an id), or one you changed."""
    some = list(triggers())
    if tr.get("id") is None:
        tr = {**tr, "id": max([t["id"] for t in some] + [0]) + 1}
        some.append(tr)
    else:
        some = [tr if t["id"] == tr["id"] else t for t in some]
    su.conf_set("tv_when", some)
    with _lock:  # (it starts over)
        _state()["used"].pop(f"trigger:{tr['id']}", None)
        _state()["used"].pop(f"fired:{tr['id']}", None)
        _save()
    return tr["id"]


def drop_trigger(i):
    su.conf_set("tv_when", [t for t in triggers() if t["id"] != i])


def happened(event, story):
    """Is that story about it?"""
    if story.part == "Sports" and event not in SPORTS:  # (a team that beats the president's isn't an election)
        return False
    return EVENTS[event][2](story)


def called(event):
    """What you pick: 'Hackers', 'Christmas'"""
    return event.removeprefix(DAY) if event.startswith(DAY) else EVENTS[event][0] if event in EVENTS else "Something that isn't there any more"


def its_units(tr, units):
    """What it can play, out of everything you have: [(episode or movie, its show)]"""
    if tr["kind"] == "movie":
        return [(x, s) for x, s in units if s is None and tvmine.known_as(x) == tr["title"]]
    its = [(x, s) for x, s in units if s and tvmine.known_as(s) == tr["title"]]
    if tr.get("episode") is None:
        return its
    named = [u for u in its if tr.get("name") and tvmine.key(u[0]["title"]) == tvmine.key(tr["name"]) and u[0]["season"] == tr["season"]]
    return (named or [u for u in its if (u[0]["season"], u[0]["episode"]) == (tr["season"], tr["episode"])])[:1]


def _of(show, *names):
    return tuple(f"{show}: {n}" for n in names)


_TZ, _KOTH, _MIRROR, _AQUA = "The Twilight Zone", "King of the Hill", "Black Mirror", "Aqua Teen Hunger Force"
_VOTES = Says(r"midterms?|midterm elections?|gubernatorial|(U\.S\.|United States) (presidential|Senate|House)( of Representatives)?|(Republican|Democratic)( Party)? (primary|nominee|candidate|presidential)|presidential primary|electoral college",
              r"elections?|elected|nominee|primary|ballots?|candidates?|campaign|runoff", r"African Democratic|Federal High Court|indictment|resigns|sanctions|drone|intelligence", skip=("Sports", _WAR))


def _american_vote(s):
    return _VOTES(s) and bool(re.search(r"U\.S\.|United States|America", " / ".join([s.text, *s.up])))


# Other news there's something for: (its name, is a story about it?, words in a title or description, titles that go with it, is it fine if people died? Only where all of it is serious)
TOPICS = (
    ("space", EVENTS["space"][2], r"astronauts?|outer space|space (ship|shuttle|station|travel)|spaceships?|rocket ship|to the moon|NASA",
     ("Apollo 13", "The Martian", "Interstellar", "Gravity", "First Man", "2001: A Space Odyssey", "Alien", "Moon", "Sunshine", *_of(_MIRROR, "Beyond the Sea", "USS Callister"), *_of(_AQUA, "Banana Planet"),
      *_of(_TZ, "Where Is Everybody?", "And When the Sky Was Opened", "I Shot an Arrow into the Air", "People Are Alike All Over", "Elegy", "The Little People", "Death Ship", "The Parallel", "On Thursday We Leave for Home",
           "Probe 7, Over and Out", "The Long Morrow")), False),
    ("aliens", Says(r"UFOs?|(?-i:UAPs?)|extraterrestrials?( life)?|unidentified (anomalous|flying|aerial)( \w+)?|alien life"), r"UFOs?|(space |grey |evil )?aliens?(?! (elves|immigrants?))|flying saucers?|extraterrestrials?|martians?",
     ("Paul", "The X-Files", "Independence Day", "Mars Attacks!", "Signs", "They Live", "Men in Black", "Close Encounters of the Third Kind", *_of(_KOTH, "Of Mice and Little Green Men"), *_of("Squidbillies", "Lerm"),
      *_of(_AQUA, "Mayhem of the Mooninites", "Space Conflict from Beyond Pluto"),
      *_of(_TZ, "The Monsters Are Due on Maple Street", "To Serve Man", "Will the Real Martian Please Stand Up?", "The Invaders", "Hocus-Pocus and Frisby", "The Gift", "Black Leather Jackets", "Mr. Dingle, the Strong")), False),
    ("the election", _american_vote, r"elections?|re-?election|runs? for (mayor|office|public office|president|congress|governor|city council|school board)|political campaign",
     ("Black Sheep", "Idiocracy", "Election", "The Campaign", "Napoleon Dynamite", *_of(_KOTH, "The Perils of Polling", "Board Games"), *_of(_MIRROR, "The Waldo Moment"), *_of("The Boondocks", "It's a Black President, Huey Freeman")), False),
    ("artificial intelligence", EVENTS["ai"][2],
     r"artificial intelligence|(?-i:A\.?I\.?)|robots?|robotic|androids?(?! phones?)|cyborgs?|cybernetic|super ?computer|sentient (computer|machine|robot|hologram|digital)\w*|(hates?|afraid of|fear of) (all )?(machines|technology|computers)|machines (are |come |turn |rebel|conspir|hate|take over)[^.]{0,30}|(replace|replaces|replaced)[^.]{0,50} (with|by) (a )?(machines?|computers?)|computer (that|which|falls|is in love|takes)",
     ("Ex Machina", "Her", "The Terminator", "Terminator 2: Judgment Day", "The Matrix", "2001: A Space Odyssey", "WarGames", "Blade Runner", "RoboCop", "M3GAN", "I, Robot", "Maximum Overdrive", "Westworld", "Demon Seed", "Chopping Mall",
      *_of(_TZ, "A Thing About Machines", "The Lonely", "The Mighty Casey", "The Lateness of the Hour", "I Sing the Body Electric", "In His Image", "Uncle Simon", "From Agnes—With Love", "The Brain Center at Whipple's",
           "The Old Man in the Cave", "Steel", "The Fever", "Living Doll"),
      *_of(_MIRROR, "Be Right Back", "Hated in the Nation", "Metalhead", "Rachel, Jack and Ashley Too", "Joan Is Awful", "Hotel Reverie", "Plaything", "White Christmas", "Black Museum", "USS Callister"),
      *_of("The Boondocks", "I Dream of Siri"), *_of("Squidbillies", "Webnecks"), *_of(_AQUA, "Super Computer", "Robots Everywhere", "eDork", "Rabbot", "The Dressing")), False),
    ("hackers", EVENTS["hack"][2], r"hackers?|hacks|hacked|hacking|computer virus|identity theft|pop-up ads?|blackmail\w* (him|her|them) online",
     ("Hackers", "WarGames", "Sneakers", "The Net", "Swordfish", "Mr. Robot", "The Girl with the Dragon Tattoo", *_of(_MIRROR, "Shut Up and Dance", "Hated in the Nation"), *_of(_AQUA, "Interfection", "Shaketopia"), *_of("The Boondocks", "I Dream of Siri")), False),
    ("a strike", EVENTS["strike"][2], r"on strike|(labor|trade|workers'?) union|the union|unionize\w*|replace[^.]{0,30} (workers|employees)",
     ("SpongeBob SquarePants: Squid on Strike", "Office Space", "Norma Rae", "Sorry to Bother You", *_of(_TZ, "The Brain Center at Whipple's")), False),
    ("weed", Says(r"cannabis|marijuana"), r"marijuana|cannabis|stoners?|pot-?smok\w*|weed",
     ("Half Baked", "Up in Smoke", "Pineapple Express", "Friday", "How High", *_of("The Boondocks", "Mr. Medicinal"), *_of("Squidbillies", "The Need for Weed"), *_of(_AQUA, "Moonajuana"), *_of(_KOTH, "High Anxiety", "The Son Also Roses")), False),
    ("the heat", EVENTS["heat"][2], r"heat ?waves?|hottest day|scorching|air condition\w+", ("Falling Down", "Do the Right Thing", "Friday", *_of(_TZ, "The Midnight Sun"), *_of(_KOTH, "Four Wave Intersection", "Death Buys a Timeshare")), False),
    ("the snow", EVENTS["snow"][2], r"blizzards?|snow ?storms?|snowed in|snow day|snowman", ("The Thing", "The Shining", "Fargo", "Misery", *_of("The Sopranos", "Pine Barrens"), *_of(_KOTH, "Snow Job"), *_of("Squidbillies", "Snow Daddy")), False),
    ("baseball", Says(r"Major League Baseball|World Series|baseball", r"baseball|(?-i:MLB)|Yankees|Dodgers|Mets", r"college|softball|archery|poker"), r"baseball|world series|little league",
     ("Moneyball", "The Sandlot", "Major League", "Field of Dreams", "The Bad News Bears", *_of(_TZ, "The Mighty Casey"), *_of(_KOTH, "Bad News Bill", "Take Me Out of the Ball Game"), *_of("Squidbillies", "Debased Ball")), False),
    ("football", EVENTS["football"][2], r"football (team|game|coach|star|player|camp|record)s?|high[ -]school football|Super Bowl|Dallas Cowboys",
     ("Any Given Sunday", "The Longest Yard", "The Waterboy", "Friday Night Lights", "Remember the Titans", *_of(_KOTH, "Bills Are Made to Be Broken", "Three Coaches and a Bobby", "A Beer Can Named Desire", "Any Given Hill-Day"),
      *_of("Squidbillies", "Lean Green Touchdown Makifying Machine", "Jacksonville Jackass")), False),
    ("soccer", Says(r"FIFA|World Cup final|UEFA|Champions League", None, r"basketball|cricket|rugby|volleyball|hockey|visas?|ebola|futsal", parts=("Sports", _ART)), r"soccer", ("Shaolin Soccer", *_of(_KOTH, "New Ref in Town", "Three Coaches and a Bobby")), False),
    ("the Olympics", Says(r"(Summer|Winter|2026|2028) Olympics|Olympic (Games|flame|torch)", None, r"upcoming|qualif\w+|candidate|venue|(to|will) host|bid|20[3-9]\d|first Olympic"), r"olympics?", ("Cool Runnings", "I, Tonya", *_of(_KOTH, "Torch Song Hillogy"), *_of(_AQUA, "Dusty Gozongas")), False),
    ("NASCAR", Says(r"NASCAR|Daytona 500|stock car racing", None, r"former NASCAR"), r"NASCAR|stock car|Daytona", ("Talladega Nights: The Ballad of Ricky Bobby", "Days of Thunder", *_of(_KOTH, "Enrique-cilable Differences")), False),
    ("the pope", EVENTS["pope"][2], r"\bpope\b|vatican|catholic (school|church)", ("Conclave", "The Two Popes", "The Pope's Exorcist", *_of(_KOTH, "Are You There God? It's Me, Margaret Hill"), *_of("The Sopranos", "Commendatori")), False),
    ("the stock market", Says(r"stock market|Dow Jones|S&P 500|Wall Street|Nasdaq", None, r"Wall Street Journal|Kospi"), r"stock market|wall street|stockbrokers?|pump and dump",
     ("The Big Short", "Wall Street", "The Wolf of Wall Street", "Trading Places", "American Psycho", "Boiler Room", *_of("The Sopranos", "Guy Walks into a Psychiatrist's Office...", "Mergers and Acquisitions"), *_of(_KOTH, "A Bill Full of Dollars")), False),
    ("a takeover", EVENTS["deal"][2], r"merger|corporate takeover|megastore|big[ -]box store|(is|gets) bought (out )?by", (*_of(_KOTH, "Hillennium"), *_of("The Sopranos", "Mergers and Acquisitions"), "Sorry to Bother You", "Other People's Money"), False),
    ("video games", Says(r"video ?games?|Grand Theft Auto|Nintendo|PlayStation|Xbox|Game Awards|esports?"), r"video ?games?|arcade|virtual reality",
     ("Grandma's Boy", "Tron", "Scott Pilgrim vs. the World", "The Wizard", "eXistenZ", *_of(_KOTH, "Grand Theft Arlen"), *_of(_MIRROR, "Playtest", "Bandersnatch", "USS Callister", "Plaything", "Striking Vipers"),
      *_of(_AQUA, "Moon Master", "Video Ouija", "Super Computer")), False),
    ("a robbery", EVENTS["heist"][2], r"heists?|robber(y|ies)|bank robbers?|burglar\w*|(gang of|gold|jewel) thieves|robs? (a|an|the) (bank|store|truck|casino|elite)",
     ("Heat", "Reservoir Dogs", "Point Break", "Ocean's Eleven", "The Italian Job", "Dog Day Afternoon", "Inside Man", "Goodfellas", "Baby Driver", *_of(_TZ, "The Rip Van Winkle Caper"), *_of("The Sopranos", "46 Long", "Amour Fou"),
      *_of("The Boondocks", "Pretty Boy Flizzy")), False),
    ("surveillance", Says(r"mass surveillance|surveillance (state|program|programme|law|system|cameras?)|spyware|National Security Agency|facial recognition|wiretap\w*|data breach", None, r"disease|mpox|ebola|marburg|virus|maritime|radar|border", skip=("Sports", _NATURE, _WAR)),
     r"surveillance|(?-i:N\.?S\.?A\.?)|wiretap\w*|bugged|wearing a wire|hidden cameras?|security cameras?",
     ("Enemy of the State", "The Conversation", "Minority Report", "The Truman Show", "1984", "Nineteen Eighty-Four", *_of(_MIRROR, "Arkangel", "The Entire History of You", "Shut Up and Dance", "Nosedive"), *_of("The Sopranos", "Mr. Ruggerio's Neighborhood")), False),
    ("nuclear weapons", Says(r"nuclear (weapons? tests?|tests?|warheads?|arsenals?|missiles?|bombs?|strike|war|weapons? treaty)|(tests?|deploys?|launch(es)?|develops?|produc\w+)( [\w'’-]+){0,6} nuclear weapons?|ballistic missile tests?", None, r"power (plant|station)|reactor|not |never|movie|peace prize"),
     r"nuclear (war|attack|bomb|weapon|holocaust)s?|atomic (bomb|war)s?|bomb shelter",
     ("When the Wind Blows", "Dr. Strangelove", "Dr. Strangelove or: How I Learned to Stop Worrying and Love the Bomb", "Threads", "The Day After", "Oppenheimer", "WarGames",
      *_of(_TZ, "Time Enough at Last", "The Shelter", "Third from the Sun", "One More Pallbearer", "Two", "The Old Man in the Cave", "Probe 7, Over and Out")), True),
    ("Cuba", EVENTS["cuba"][2], r"cuban?|castro|havana", ("The Godfather Part II", "Scarface", "Thirteen Days", "Che", *_of(_TZ, "The Mirror")), True),
    ("Iraq", Says(r"Iraq", r"(U\.S\.|United States|American|Pentagon|CENTCOM)( [\w-]+){0,4} (troops|forces|soldiers|military|embassy|strikes?|air ?strikes?|army|invasion|base)|withdrawal from Iraq", None, skip="Sports"), r"iraq war|invasion of iraq|baghdad", ("Generation Kill", "Jarhead", "The Hurt Locker", "Green Zone", "Three Kings"), True),
    ("the cartels", Says(r"cartels?|cartel leader", r"Mexic\w+|Sinaloa|Jalisco|drug|Guadalajara", r"antitrust|price"), r"(?<!oil )(drug|mexican) cartels?|drug lords?", ("Sicario", "Sicario: Day of the Soldado", "Traffic", "No Country for Old Men", "Breaking Bad", "Narcos"), True),
)


PEOPLE = "people"
SHORT = {"artificial intelligence": "AI"}  # for the guide
TOPIC = "topic:"
# What it picks by itself, and what that's called where you switch it on and off (the first word of TOPICS is how the guide says it)
SAID = {"hackers": "Hackers", "football": "American football", "a takeover": "Big companies that buy each other", "a robbery": "Robberies", "Cuba": "Cuba", "space": "Space", "aliens": "UFOs and aliens", "the election": "American elections", "artificial intelligence": "Artificial intelligence", "a strike": "Workers on strike", "weed": "Weed",
        "the heat": "Heat waves", "the snow": "Snowstorms", "baseball": "Baseball", "soccer": "The soccer World Cup", "the Olympics": "The Olympics", "NASCAR": "NASCAR", "the pope": "The pope",
        "the stock market": "The stock market", "video games": "Video games", "surveillance": "Surveillance", "nuclear weapons": "Nuclear weapons", "Iraq": "Iraq", "the cartels": "The Mexican cartels"}


def by_itself():
    """What it picks for without you saying so: ([(key, name)] of the news, [(key, name)] of the holidays)"""
    return ([(PEOPLE, "Actors and directors")] + sorted(((TOPIC + t[0], SAID[t[0]]) for t in TOPICS), key=lambda x: x[1].casefold()),
            [(DAY + n, n[:1].upper() + n[1:]) for n in DAY_NAMES])


def wanted(key):
    return key not in su.conf_get("tv_today_off", [])


def want(key, on):
    """One of those on or off. What's on TV today already stays."""
    su.conf_set("tv_today_off", [k for k in su.conf_get("tv_today_off", []) if k != key] + [key] * (not on))
    if on and key.startswith(DAY):  # (that can be today)
        with _lock:
            for d in _state()["days"].values():
                d.pop("holidays", None)
            _save()


# ------------------------------------------------------------------ what you have that goes with it
def _plain(name):
    """A name without what's written differently from site to site: "From Agnes - With Love", "The Twilight Zone (1959)" """
    name = unicodedata.normalize("NFKD", re.sub(r" \((19|20)\d\d\)$", "", name.strip())).lower().replace("&", " and ")
    return "".join(c for c in name if c.isalnum())


def _known_as(x, show):
    return {_plain(show["title"]), f"{_plain(show['title'])}:{_plain(x['title'])}"} if show else {_plain(x["title"])}


def _title(t):
    """One out of the lists here: a movie, a show, or "Show: Episode"."""
    show, colon, episode = t.partition(": ")
    return {_plain(t), f"{_plain(show)}:{_plain(episode)}"} if colon else {_plain(t)}


BY_HAND, BY_NAME, BY_WORDS = 8, 3, 1  # how much sooner it's picked if it's in the lists here, if the title says it, or only the description


def fits(units, words, titles=(), grown=False):
    """[(how well, (episode or movie, its show or None))] of what goes with it, the best first."""
    rx, titles = re.compile(rf"(?<!\w)({words})(?!\w)", re.I), {n for t in titles for n in _title(t)}
    out = []
    for x, show in units:
        if grown and tvmine.who((show or x).get("rated")) == "Kids":
            continue
        well = BY_HAND if _known_as(x, show) & titles else BY_NAME if rx.search(x["title"]) else BY_WORDS if rx.search(x["about"]) else 0
        if well:
            out.append((well, (x, show)))
    return sorted(out, key=lambda f: -f[0])


def fitting(units, words, titles=(), grown=False):
    """[(episode or movie, its show or None)] that go with it. The ones it's in the name of come first."""
    return [u for _well, u in fits(units, words, titles, grown)]


def _id(x):
    return f"{x['kind']}:{x['id']}"


# ------------------------------------------------------------------ what it remembers
def _file():
    return os.path.join(su.HOME, ".cache/jays-tech-station/tv-today.json")


_had = {}  # what's in it: {file: {"days": {day: {"holidays": True once they're picked, "on": {"movie:3": [why, hour]}}}, "used": {subject: day}, "aired": {"movie:3": day}}}


def _state():
    path = _file()
    if path not in _had:
        try:
            with open(path) as f:
                got = json.load(f)
            _had[path] = {k: dict(got[k]) for k in ("days", "used", "aired")}
        except (OSError, ValueError, KeyError, TypeError):
            _had[path] = {"days": {}, "used": {}, "aired": {}}
    return _had[path]


def _save(day=None):
    """day: the one it's about. It keeps the few around it."""
    s, path = _state(), _file()
    if day:
        s["days"] = {d: s["days"][d] for d in sorted(sorted(s["days"], key=lambda d: abs(_ago(day, d)))[:4])}
    old = (dt.date.today() - dt.timedelta(days=KEEPS)).isoformat()
    for k in ("used", "aired"):
        s[k] = {x: d for x, d in s[k].items() if d > old}
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".new", "w") as f:
            json.dump(s, f)
        os.replace(path + ".new", path)
    except OSError as e:
        print("tv, today:", e)


def picked(day):
    """{(kind, id): (why, the hour it should be on, maybe True: you asked for it)} of that TV day ("2026-12-28")."""
    with _lock:
        return {(k.split(":")[0], int(k.split(":")[1])): tuple(v) for k, v in _state()["days"].get(day, {}).get("on", {}).items()}


def swap(ids):
    """Kodi gave some another number. ids: {(kind, id): (kind, new id)}"""
    new = {f"{a}:{i}": f"{b}:{j}" for (a, i), (b, j) in ids.items()}
    with _lock:
        s = _state()
        for d in s["days"].values():
            d["on"] = {new.get(k, k): v for k, v in d.get("on", {}).items()}
        s["aired"] = {new.get(k, k): v for k, v in s["aired"].items()}
        _save()


def _ago(day, then):
    return (dt.date.fromisoformat(day) - dt.date.fromisoformat(then)).days if then else 10 ** 6


def _choose(day, some, dice):
    """One of them (see fits) that wasn't it lately. What fits best has the best chance."""
    aired, on = _state()["aired"], _state()["days"].get(day, {}).get("on", {})
    shows = {}                        # (a show with a hundred of them doesn't get a hundred chances, but four at most)
    for well, u in some:
        if _id(u[0]) not in on and abs(_ago(day, aired.get(_id(u[0])))) >= AGAIN:
            shows.setdefault((u[1] or u[0])["title"], []).append((well, u))
    if not shows:
        return None
    names = sorted(shows)
    its = shows[dice.choices(names, [sum(sorted((w for w, _u in shows[n]), reverse=True)[:4]) for n in names])[0]]
    return dice.choices([u for _w, u in its], [w for w, _u in its])[0]


def _said(day, when, what):
    """'In the news: space', and how long ago that was. In that order: the guide cuts off what doesn't fit."""
    ago = _ago(day, when)
    return f"In the news: {SHORT.get(what, what)}" + (f", {ago} days ago" if ago > 1 else "")


def _put(day, u, why, hour, yours=False):
    """yours: you asked for it, so it gets on some channel in any case."""
    s = _state()
    s["days"].setdefault(day, {}).setdefault("on", {})[_id(u[0])] = [why, hour] + [True] * yours
    s["aired"][_id(u[0])] = day


def pick_holidays(day, units):
    """Chooses them for that TV day, once. On the day itself it's three, and one in the days before."""
    if not su.conf_get("tv_holidays", True):
        return
    with _lock:
        its = _state()["days"].setdefault(day, {})
        if its.get("holidays"):
            return
        dice = random.Random(f"today|{day}")
        for name, itself, words, titles, grown in [h for h in holidays(dt.date.fromisoformat(day)) if wanted(DAY + h[0])][:2]:
            if any(why == f"For {name}" for why, _hour, *_yours in its.get("on", {}).values()):
                continue  # (it has some already: you switched another one on)
            some = fits(units, words, titles, grown)
            for hour in (20, 18, 22) if itself else (20,):
                u = _choose(day, some, dice)
                if u:
                    _put(day, u, f"For {name}", hour)
        its["holidays"] = True
        _save(day)


def pick_yours(day, units, news=()):
    """What you said to play when something happens (triggers()). Each day of news about it counts once, and a holiday on the day itself."""
    with _lock:
        s, dice = _state(), random.Random(f"yours|{day}")
        its, days = s["days"].setdefault(day, {}).setdefault("on", {}), {h[0] for h in holidays(dt.date.fromisoformat(day)) if h[1]}
        changed = False
        for tr in triggers():
            event, key, fired = tr["event"], f"trigger:{tr['id']}", s["used"].get(f"fired:{tr['id']}")
            if sum(len(x) > 2 for x in its.values()) >= YOURS or fired and _ago(day, fired) < tr["rest"]:
                continue
            if event.startswith(DAY):
                when, why = day if event[len(DAY):] in days else "", f"For {event[len(DAY):]}"
            elif event in EVENTS:
                when = max((n.day.isoformat() for n in news or () if happened(event, n)), default="")
                why = _said(day, when, EVENTS[event][1]) if when else ""
            else:
                continue
            some = its_units(tr, units) if when and when > s["used"].get(key, "") else []
            u = some[0] if len(some) == 1 else _choose(day, [(1, u) for u in some], dice) or (dice.choice(some) if some else None)
            if u:
                _put(day, u, why, tr["hour"], yours=True)
                s["used"].update({key: when, f"fired:{tr['id']}": day})
                changed = True
        if changed:
            _save(day)


def matters(news, about):
    """(how much it's in the news, its last day) of what about(story) says yes to. A day of it counts half after a week, and many days count more than one."""
    days = {n.day for n in news if about(n)}
    if not days:
        return 0, ""
    last = max(n.day for n in news)
    return sum(0.5 ** ((last - d).days / HALF) for d in days), max(days).isoformat()


_NOT_THEM = re.compile(r"\b(rap(e|ed|ist)|sexual\w*|assault\w*|abus\w+|murder\w*|convict\w*|sentenc\w+|charged|arrest\w*|alleg\w+|accus\w+|lawsuit|sues?)\b", re.I)


def pick_news(day, units, news, people):
    """The same for the news of the last 30 days. people: {name: [(kind, id)]}, who's in it or made it (kodi.people)."""
    with _lock:
        s, dice = _state(), random.Random(f"news|{day}")
        its = s["days"].setdefault(day, {}).setdefault("on", {})
        mine = [why for why, _hour, *yours in its.values() if why.startswith("In the news") and not yours]
        count, somebody = len(mine), any(re.sub(r", \d+ days ago$", "", why.partition(": ")[2]) in people for why in mine)
        by_id = {(x["kind"], x["id"]): (x, sh) for x, sh in units}
        shows = {}
        for x, sh in units:
            if sh:
                shows.setdefault(sh["id"], []).append((x, sh))
        for n in sorted((n for n in news if n.part in (FRONT, "Arts and culture") and wanted(PEOPLE) and not _NOT_THEM.search(n.text)), key=lambda n: n.day, reverse=True):
            for who in n.links:
                if count >= MOST or somebody or who not in people or _ago(day, s["used"].get(f"person:{who}")) < ONCE:  # (one of them a day, so there's room for the rest)
                    continue
                u = _choose(day, [(1, u) for kind, i in people[who] for u in (shows.get(i, []) if kind == "show" else [by_id[kind, i]] if (kind, i) in by_id else [])], dice)
                if u:
                    _put(day, u, _said(day, n.day.isoformat(), who), 20)
                    s["used"][f"person:{who}"] = day
                    count, somebody = count + 1, True
        some = []
        for name, about, words, titles, grim in TOPICS:
            if wanted(TOPIC + name):
                much, last = matters(news, lambda n, name=name, about=about, grim=grim: about(n) and fine(name, grim, n))
                used = s["used"].get(f"topic:{name}")
                if much and _ago(day, used) >= (RESTS if not used or last > used else STALE):
                    some.append((much, name, last, words, titles))
        for _much, name, last, words, titles in sorted(some, key=lambda x: (-x[0], x[1])):
            if count >= MOST:
                break
            u = _choose(day, fits(units, words, titles, grown=True), dice)
            if u:
                _put(day, u, _said(day, last, name), 19)
                s["used"][f"topic:{name}"] = day
                count += 1
        _save(day)


# ------------------------------------------------------------------ looking
_looked = [0.0]


def news_on():
    return privacy.switched_on("news")


def news(now=False):
    """The news, if it's time to look again and you want that. Else None. now: also if it isn't time yet."""
    if not news_on():
        return None
    since = time.monotonic() - _looked[0] if _looked[0] else None
    if since is not None and since < (SOON if now else EVERY):
        return _read_news(_kept_news(), _today()) if now else None
    try:
        got = fetch()
    except (OSError, ValueError, KeyError, TypeError) as e:  # no internet, or not allowed right now: it tries again the next time, and goes by what it has
        print("tv, news:", e)
        return _read_news(_kept_news(), _today()) or None
    _looked[0] = time.monotonic()
    return got


def people():
    try:
        return kodi.people()
    except Exception as e:  # noqa: BLE001 (Kodi is writing in it, or has another idea of what's in there)
        print("tv, people:", e)
        return {}
