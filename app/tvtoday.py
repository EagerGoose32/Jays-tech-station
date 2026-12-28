"""What day it is, for the TV: holidays, and what's in the news, and which of your own shows and movies go with that. tv.py puts them on.

The news is Wikipedia's: its page of each day, and what's on its front page. Everyone gets the same pages, so nobody hears what you have: the
matching is done here. Off until you switch it on. No GTK in here."""
import datetime as dt
import json
import os
import random
import re
import threading
import time
import urllib.parse
import urllib.request

import kodi
import privacy
import sysutil as su
import tvmine

URL = "https://en.wikipedia.org/w/index.php?action=raw&title="
HEADERS = {"User-Agent": "JaysTechStation (+https://github.com/EagerGoose32/Jays-tech-station)"}
EVERY = 2 * 3600                      # seconds between looks at the news
AGAIN = 14                            # days before the same movie or episode is the one for something again
RESTS = 7                             # days before the same subject in the news gets something on again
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

    def __init__(self, day, part, text, links=(), up=()):
        self.day, self.part, self.text, self.links, self.up = day, part, text, list(links), list(up)


def _bare(wiki):
    """(the words, the articles it links to) of a line of Wikipedia's own writing."""
    links = []

    def link(m):
        to, _, shown = m[1].partition("|")
        links.append(re.sub(r" \([^)]*\)$", "", to.split("#")[0].strip()))
        return shown or to
    text = re.sub(r"<!--.*?-->|<ref.*?</ref>|</?\w[^>]*>", "", wiki)
    text = re.sub(r"\[https?://\S+(\s[^\]]*)?\]", "", text)
    text = re.sub(r"\[\[([^\[\]]+)\]\]", link, text)
    for _ in range(3):
        text = re.sub(r"\{\{[^{}|]*\|?([^{}|]*)[^{}]*\}\}", r"\1", text)
    return " ".join(text.replace("&nbsp;", " ").replace("'''", "").replace("''", "").split()), links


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
        text, links = _bare(line.lstrip("* "))
        up = {**{d: t for d, t in up.items() if d < deep[i]}, deep[i]: text}
        if not (i + 1 < len(lines) and deep[i + 1] > deep[i]) and text:
            out.append(Story(day, part, text, links, [t for d, t in sorted(up.items()) if d < deep[i]]))
    return out


FRONT = "front page"


def fetch(now=None):
    """The news of today and yesterday, and the front page. Raises OSError if it can't, or may not."""
    today, out = dt.datetime.fromtimestamp(time.time() if now is None else now, dt.timezone.utc).date(), []
    for d in (today, today - dt.timedelta(days=1)):
        out += stories(_get(f"Portal:Current events/{d.year} {d:%B} {d.day}"), d)
    front = stories(_get("Template:In the news"), today)
    for s in front:
        s.part = FRONT
    return out + front


def _get(page):
    with privacy.urlopen(urllib.request.Request(URL + urllib.parse.quote(page.replace(" ", "_")), headers=HEADERS), "news") as r:
        return r.read(2_000_000).decode("utf-8", "replace")


GRIM = re.compile(r"\b(kill(s|ed|ing)?|dead|deaths?|die[sd]?|dying|injur\w+|wounded|murder\w*|massacre\w*|shooting|stabb\w+|bomb\w*|attack\w*|crash\w*|rape\w*|abus\w+|suicide|execut(es|ed|ions?)|victims?|missing)\b", re.I)
SAD = ("Disasters and accidents", "Law and crime", "Armed conflicts and attacks")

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
    return re.split(r"(?<!\bU\.S\.)(?<!\bNo\.)(?<=[.;])\s+(?=[A-Z])", text)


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
    return s.part.startswith("Business") and bool(re.search(r"\b(acquires?|acquisition of|(agree(s|d) to|to) (buy|acquire|purchase)|merger|takeover)\b", s.text))


# What you can play something for (Settings, or TV setup → Special days): {what it's called in your settings: (what you pick, what the guide says, words in the news or a function, on how many
# days of 2026 that was in there)}. Only what's in the news about once a month or more, or you'd wait forever. The numbers are from Wikipedia's news of that year.
EVENTS = {
    "iran": ("Americans bomb Iran, or are on the ground there", "Iran", in_iran, 48),
    "ukraine": ("Russia and Ukraine", "Russia and Ukraine", r"(?=.*(Ukrain|Kyiv))(?=.*(Russia|Moscow|Kremlin)).*", 168),
    "korea": ("North Korea", "North Korea", r"North Korea\w*|Kim Jong Un", 34),
    "peace": ("A ceasefire or a peace deal", "a ceasefire", r"ceasefires?|peace (deal|agreement|treaty)|truce", 118),
    "coup": ("A coup", "a coup", r"coup( d'état|s| attempt)?", 13),
    "vote": ("An election, anywhere", "an election", r"(wins?|won|re-?elected|elected|vote to elect|votes to elect)\b.*\b(elections?|president|prime minister|parliament|governor|mayor)", 65),
    "resign": ("Somebody in power quits or gets thrown out", "somebody quit", r"(?=.*(president|minister|governor|mayor|director|chairman|CEO|secretary|chief|senator|commissioner)).*\b(resigns?|resigned|steps? down|stepped down|announces (his|her|their) resignation|ousted|sacked|dismisses|impeache?[ds])", 76),
    "protest": ("Big protests", "protests", r"(thousands|hundreds|tens of thousands|millions|mass|nationwide|large)\b.*\b(protests?|protesters|protest(ed|ing)|rally|demonstrat(e|ors|ions?))|(protests?|demonstrations?) (are held|erupt|break out)", 45),
    "tariffs": ("Tariffs", "tariffs", r"tariffs?", 34),
    "pope": ("The pope", "the pope", r"Pope|Vatican|papal", 18),
    "strike": ("Workers go on strike", "a strike", r"on strike|walkouts?|strike action|general strike|(workers|unions?|employees|nurses|teachers|drivers|staff|pilots|doctors)\b[^.]*\b(stage|begin|hold|start|launch|end)s? (a|an|their)\b[^.]*\bstrike", 12),
    "deal": ("One big company buys another", "a takeover", _takeover, 15),
    "arms": ("The military-industrial complex", "the military-industrial complex", r"Lockheed Martin|Raytheon|(?-i:RTX)|Northrop( Grumman)?|General Dynamics|BAE Systems|Rheinmetall|Anduril|Palantir|arms (sales?|deals?|manufacturers?|exports?|makers?|shipments?|agreements?|embargo|industry)|weapons (sales?|deals?|manufacturers?|exports?|packages?|contracts?)|(defen[cs]e|military) (contractors?|contracts?|spending|budgets?|industry|companies|company|aid)|(sale|purchase) of [^.]*\b(fighter jets|missiles|weapons|tanks|warplanes|F-35s?|F-16s?)", 17),
    "space": ("Rockets, astronauts and space", "space", r"(?-i:NASA)|SpaceX|astronauts?|cosmonauts?|space station|Blue Origin|rocket launch\w*|spacecraft", 34),
    "ai": ("Artificial intelligence", "AI", r"artificial intelligence|(?-i:AI)|chatbots?|OpenAI|Anthropic|humanoid robots?", 52),
    "hack": ("Hackers", "hackers", r"hack(ed|ers?|ing)|cyber-?attacks?|data breach|ransomware|spyware", 22),
    "cartel": ("Drug cartels and smugglers", "the cartels", r"cartels?|drug (traffick|smuggl)\w*|cocaine|fentanyl", 64),
    "heist": ("A robbery or something stolen", "a robbery", r"steals?|stole|stolen|robber(y|ies|s)|heist|thieves|burglar\w*", 20),
    "corrupt": ("Corruption", "corruption", r"corruption|brib(e|es|ery)|embezzl\w+|money laundering", 73),
    "spies": ("Spies", "spies", r"spy|spies|spying|espionage", 18),
    "storm": ("A hurricane or tornado", "a storm", r"hurricanes?|typhoons?|cyclones?|tropical storm|tornado(es)?", 41),
    "fire": ("Wildfires", "wildfires", r"wildfires?|bushfires?|forest fires?", 49),
    "flood": ("Floods", "floods", r"flood(s|ing)?|landslides?", 111),
    "quake": ("An earthquake", "an earthquake", r"earthquakes?|aftershocks?", 37),
    "heat": ("A heat wave", "the heat", r"heat ?waves?|hottest|record (heat|high temperature)s?|highest ever temperature", 22),
    "snow": ("Snowstorms and avalanches", "the snow", r"blizzards?|snowstorms?|nor'easter|winter storm|avalanches?|heavy snow\w*", 23),
    "plane": ("A plane crash", "a plane crash", r"(plane|aircraft|jet|helicopter|airliner|flight)\b[^.]*\bcrash\w*", 67),
    "virus": ("An outbreak of a disease", "an outbreak", r"outbreaks?|epidemic|ebola|measles|cholera|bird flu|pandemic", 107),
    "awards": ("Oscars, Emmys, Grammys and so on", "the awards", r"(Academy|Emmy|Grammy|Golden Globe|Tony|BAFTA|Primetime Emmy|MTV Video Music|VMA) Awards?|Oscars|Palme d'Or|Eurovision", 15),
    "football": ("American football", "football", r"American football|NFL|Super Bowl", 15),
    "soccer": ("Soccer", "soccer", r"association football|FIFA|World Cup final", 87),
    "basketball": ("Basketball", "basketball", r"basketball|NBA", 26),
    "racing": ("Car racing", "racing", r"auto racing|NASCAR|Formula One|Indianapolis 500|Daytona 500", 16),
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
    is_it = EVENTS[event][2]
    if story.part == "Sports" and event not in SPORTS:  # (a team that beats the president's isn't an election)
        return False
    return is_it(story) if callable(is_it) else bool(re.search(rf"(?<!\w)(?:{is_it})(?!\w)", story.text, re.I))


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


# Other news there's something for: (its name, words in the news, words in a title or description, titles that go with it, is it fine if people died? Only where all of it is serious)
TOPICS = (
    ("space", r"NASA|astronauts?|SpaceX|space station|lunar (mission|lander|orbit)|crewed mission|Mars rover", r"astronauts?|outer space|space (ship|shuttle|station|travel)|to the moon|NASA", ("Apollo 13", "The Martian", "Interstellar", "Gravity"), False),
    ("aliens", r"UFOs?|extraterrestrial\w*|unidentified anomalous", r"UFOs?|aliens?|flying saucers?|extraterrestrial", ("Paul", "The X-Files", "Independence Day", "Mars Attacks!"), False),
    ("the election", r"(?=.*(U\.S\.|United States|American|Republican|Democrat))(?=.*(midterm|presidential|gubernatorial|Senate|House of Representatives)).*\b(elections?|elected|primary|ballot)\b", r"elections?|runs? for (mayor|office|president|congress|governor|city council|school board)|political campaign", ("Black Sheep", "Idiocracy", "Election"), False),
    ("artificial intelligence", r"artificial intelligence|AI (model|chatbot|company)|chatbots?|humanoid robots?|OpenAI|Anthropic|NVIDIA", r"artificial intelligence|robots?|androids?", ("Black Mirror", "Ex Machina", "Her", "The Terminator"), False),
    ("a strike", r"(workers|union|employees|nurses|teachers|drivers|writers|actors).*\b(on strike|walkout|strike action|general strike)\b", r"on strike|labor union|the union|hunger strike", ("SpongeBob SquarePants: Squid on Strike", "Office Space"), False),
    ("weed", r"cannabis|marijuana", r"marijuana|cannabis|stoners?|pot-?smok\w*", ("Half Baked", "Up in Smoke", "Pineapple Express", "The Boondocks: Mr. Medicinal"), False),
    ("the heat", r"heat ?wave|hottest (day|month|year|temperature)|record (heat|high temperature)", r"heat ?wave|hottest day|scorching|air condition\w+", ("Falling Down", "Do the Right Thing", "Friday"), False),
    ("the snow", r"blizzard|snowstorm|nor'easter|record snow\w*", r"blizzard|snowstorm|snowed in|snow day", ("The Thing", "The Shining", "The Sopranos: Pine Barrens"), False),
    ("baseball", r"World Series|Major League Baseball", r"baseball|world series|little league", ("Moneyball", "The Sandlot", "Major League"), False),
    ("soccer", r"FIFA World Cup|World Cup final", r"soccer", ("Shaolin Soccer",), False),
    ("the Olympics", r"(Summer|Winter) Olympics", r"olympics?", ("Cool Runnings",), False),
    ("NASCAR", r"NASCAR|Daytona 500", r"NASCAR|stock car", ("Talladega Nights: The Ballad of Ricky Bobby",), False),
    ("the pope", r"\bpope\b|papal", r"\bpope\b|vatican|catholics?", ("Conclave",), False),
    ("the stock market", r"stock market|Dow Jones|S&P 500|Wall Street", r"stock market|wall street|stockbrokers?", ("The Big Short", "Wall Street", "The Wolf of Wall Street", "Trading Places"), False),
    ("video games", r"video games?|Grand Theft Auto", r"video ?games?|arcade", (), False),
    ("surveillance", r"surveillance|spyware|National Security Agency|facial recognition|data breach", r"surveillance|N\.?S\.?A\.?|wiretap\w*", ("Enemy of the State", "Black Mirror", "The Conversation"), False),
    ("nuclear weapons", r"nuclear (weapons? test|test|warheads?|arsenal|missiles?|treaty)", r"nuclear (war|attack|bomb|weapon|holocaust)s?|atomic bomb", ("When the Wind Blows", "Dr. Strangelove", "Threads", "The Twilight Zone: Time Enough at Last"), True),
    ("Iraq", r"(?=.*\bIraq\b)(?=.*(U\.S\.|United States|American)).*", r"iraq war|invasion of iraq|baghdad", ("Generation Kill", "Jarhead", "The Hurt Locker", "Green Zone"), True),
    ("the cartels", r"(?=.*\bcartels?\b)(?=.*Mexic).*", r"drug cartels?|mexican cartel", ("Sicario", "Sicario: Day of the Soldado", "Traffic"), True),
)


PEOPLE = "people"
TOPIC = "topic:"
# What it picks by itself, and what that's called where you switch it on and off (the first word of TOPICS is how the guide says it)
SAID = {"space": "Space", "aliens": "UFOs and aliens", "the election": "American elections", "artificial intelligence": "Artificial intelligence", "a strike": "Workers on strike", "weed": "Weed",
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
def _known_as(x, show):
    k = tvmine.key
    return {k(show["title"]), f"{k(show['title'])}: {k(x['title'])}"} if show else {k(x["title"])}


def fitting(units, words, titles=(), grown=False, case=False):
    """[(episode or movie, its show or None)] that go with it. The ones it's in the name of come first."""
    rx, titles = re.compile(rf"(?<!\w)({words})(?!\w)", 0 if case else re.I), {tvmine.key(t) for t in titles}
    sure, also = [], []
    for x, show in units:
        if grown and tvmine.who((show or x).get("rated")) == "Kids":
            continue
        if _known_as(x, show) & titles or rx.search(x["title"]):
            sure.append((x, show))
        elif rx.search(x["about"]):
            also.append((x, show))
    return sure + also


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
    """One of them that wasn't it lately. The first ones, whose name says it, more often."""
    aired, on = _state()["aired"], _state()["days"].get(day, {}).get("on", {})
    some = [u for u in some if _id(u[0]) not in on and abs(_ago(day, aired.get(_id(u[0])))) >= AGAIN]
    shows = {}                        # (a show with a hundred of them doesn't get a hundred chances)
    for u in some:
        shows.setdefault((u[1] or u[0])["title"], []).append(u)
    return dice.choice(shows[dice.choice(sorted(shows))]) if shows else None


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
            some = fitting(units, words, titles, grown)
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
                when, why = max((n.day.isoformat() for n in news or () if happened(event, n)), default=""), f"In the news: {EVENTS[event][1]}"
            else:
                continue
            some = its_units(tr, units) if when and when > s["used"].get(key, "") else []
            u = some[0] if len(some) == 1 else _choose(day, some, dice) or (dice.choice(some) if some else None)
            if u:
                _put(day, u, why, tr["hour"], yours=True)
                s["used"].update({key: when, f"fired:{tr['id']}": day})
                changed = True
        if changed:
            _save(day)


def pick_news(day, units, news, people):
    """The same for the news. people: {name: [(kind, id)]}, who's in it or made it (kodi.people)."""
    with _lock:
        s, dice = _state(), random.Random(f"news|{day}")
        its = s["days"].setdefault(day, {}).setdefault("on", {})
        count = sum(why.startswith("In the news") for why, _hour, *yours in its.values() if not yours)
        by_id = {(x["kind"], x["id"]): (x, sh) for x, sh in units}
        shows = {}
        for x, sh in units:
            if sh:
                shows.setdefault(sh["id"], []).append((x, sh))
        for n in news:
            if n.part not in (FRONT, "Arts and culture") or not wanted(PEOPLE):
                continue
            for who in n.links:
                if count >= MOST or who not in people or _ago(day, s["used"].get(f"person:{who}")) < ONCE:
                    continue
                u = _choose(day, [u for kind, i in people[who] for u in (shows.get(i, []) if kind == "show" else [by_id[kind, i]] if (kind, i) in by_id else [])], dice)
                if u:
                    _put(day, u, f"In the news: {who}", 20)
                    s["used"][f"person:{who}"] = day
                    count += 1
        for name, said, words, titles, grim in TOPICS:
            if count >= MOST:
                break
            if not wanted(TOPIC + name) or _ago(day, s["used"].get(f"topic:{name}")) < RESTS or not any(
                    re.search(rf"(?<!\w)({said})(?!\w)", n.text, re.I) and (grim or not (GRIM.search(n.text) or n.part in SAD)) for n in news):
                continue
            u = _choose(day, fitting(units, words, titles, grown=True), dice)
            if u:
                _put(day, u, f"In the news: {name}", 19)
                s["used"][f"topic:{name}"] = day
                count += 1
        _save(day)


# ------------------------------------------------------------------ looking
_looked = [0.0]


def news_on():
    return privacy.switched_on("news")


def news(now=False):
    """The news, if it's time to look again and you want that. Else None. now: also if it isn't time yet."""
    if not news_on() or not now and _looked[0] and time.monotonic() - _looked[0] < EVERY:
        return None
    try:
        got = fetch()
    except (OSError, ValueError) as e:  # no internet, or not allowed right now: it tries again the next time
        print("tv, news:", e)
        return None
    _looked[0] = time.monotonic()
    return got


def people():
    try:
        return kodi.people()
    except Exception as e:  # noqa: BLE001 (Kodi is writing in it, or has another idea of what's in there)
        print("tv, people:", e)
        return {}
