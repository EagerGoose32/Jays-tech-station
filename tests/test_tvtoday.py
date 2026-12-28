"""python3 -m unittest discover tests   (what goes with today on TV: holidays and the news. Nothing goes online)"""
import datetime as dt
import io
import json
import os
import sys
import unittest
import urllib.parse
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import privacy  # noqa: E402
import sysutil as su  # noqa: E402
import test_home_window as T  # noqa: E402
import test_tv as V  # noqa: E402
import tv  # noqa: E402
import tvtoday  # noqa: E402

DAY = """{{Current events|year=2026}}
<!-- All news items below this line -->
'''Armed conflicts and attacks'''
*[[Middle Eastern crisis (2023–present)|Middle Eastern crisis]]
**[[2026 Iran war]]
***[[United States Marine Corps|U.S. Marines]] land on [[Kharg Island]], [[Iran]]. [https://example.org/a (Reuters)]
'''Arts and culture'''
*English actor [[Bob Star (actor)|Bob Star]] wins a [[prize]]. [https://example.org/b (''Variety'')]
"""


def story(text, part="Armed conflicts and attacks", up=("2026 Iran war",), day=dt.date(2026, 12, 29), links=()):
    return tvtoday.Story(day, part, text, links, up)


def library():
    lib = V.library()
    mob = lib["shows"][4]
    mob["title"] = "The Sopranos"
    lib["shows"].append(V.show(6, "Cops", "drama", 20, long=2600))
    lib["shows"][0]["episodes"][7]["title"] = "A Hill Christmas"
    lib["shows"][1]["episodes"][2]["about"] = "They wait for Santa."
    lib["shows"][1]["episodes"][3]["about"] = "A trip to Santa Monica."
    lib["movies"][8]["title"] = "Die Hard"
    lib["movies"] += [V.movie(i) for i in range(50, 90)]
    return lib


class Today(V.Home):
    def setUp(self):
        super().setUp()
        self.conf = {}
        for obj, name, new in ((su, "conf_get", lambda k, d=None: self.conf.get(k, d)), (su, "conf_set", self.conf.__setitem__), (tvtoday.kodi, "people", lambda: {"Bob Star": [("movie", 3)]})):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)

    def rows(self, lib, t):
        """[(channel, title, why, when)] of what's on because of today, and it checks the whole day."""
        out = []
        for c in tv.guide(lib, t):
            self.assertTrue(all(a[1] == b[0] and a[1] > a[0] for a, b in zip(c["row"], c["row"][1:])))
            self.assertEqual((c["row"][0][0], c["row"][-1][1] >= tv.day_of(t)[2]), (tv.day_of(t)[1], True))
            out += [(c["id"], x["title"], tv.why(x, a), dt.datetime.fromtimestamp(a)) for a, _b, x, _s in c["row"] if tv.why(x, a)]
        return out

    @staticmethod
    def quiet(lib, some, *when):
        """One of those that isn't on by itself on any of these days."""
        on = {x["id"] for t in when for c in tv.guide(lib, t) for _a, _b, x, _s in c["row"]}
        return next(x for x in some if x["id"] not in on)

    def test_days(self):
        def names(*d):
            return [h[0] for h in tvtoday.holidays(dt.date(*d))]
        self.assertEqual([tvtoday.easter(y) for y in (2026, 2027, 2038)], [dt.date(2026, 4, 5), dt.date(2027, 3, 28), dt.date(2038, 4, 25)])
        self.assertEqual((names(2026, 11, 26), names(2026, 11, 27), names(2027, 5, 31), names(2027, 2, 14)[0]), (["Thanksgiving"], ["Black Friday"], ["Memorial Day"], "Super Bowl Sunday"))
        self.assertEqual((names(2026, 12, 31), names(2027, 1, 1), names(2026, 12, 28), names(2026, 11, 13)), (["New Year"], ["New Year"], [], ["Friday the 13th"]))
        self.assertEqual(names(2026, 12, 25)[0], "Christmas")

    def test_christmas(self):
        lib, noon = library(), dt.datetime(2026, 12, 25, 12).timestamp()
        some = self.rows(lib, noon)
        self.assertEqual({x[1] for x in some}, {"A Hill Christmas", "Part 3", "Die Hard"})        # (Santa Monica isn't Christmas)
        self.assertEqual({x[2] for x in some}, {"For Christmas"})
        self.assertTrue({18, 20, 22} & {(x[3] + dt.timedelta(minutes=30)).hour for x in some})
        self.assertEqual(tv.today(lib, None, noon), ([], {}))                                    # it's all there already
        self.assertEqual(self.rows(library(), noon), some)

    def test_not_if_you_dont_want_it(self):
        self.conf["tv_holidays"] = False
        self.assertEqual(self.rows(library(), dt.datetime(2026, 12, 25, 12).timestamp()), [])

    def test_iran(self):
        lib, t = library(), dt.datetime(2026, 12, 29, 16).timestamp()
        self.quiet(lib, lib["shows"][4]["episodes"], t, t + 86400).update(season=6, episode=19, title="The Second Coming")
        star = self.quiet(lib, lib["movies"], t, t + 86400)
        tvtoday.kodi.people = lambda: {"Bob Star": [("movie", star["id"])]}
        was = {c["id"]: c["row"] for c in tv.guide(lib, t)}
        news = tvtoday.stories(DAY, dt.date(2026, 12, 29))
        placed, _moves = tv.today(lib, news, t)
        self.assertEqual(sorted((n, name) for n, name, _at in placed), [(6, "The Sopranos · S6 E19"), (8, f"{star['title']} (1999)")])
        for c in tv.guide(lib, t):                                                              # now and next are what they were
            k = c["i"] + 2
            self.assertEqual(c["row"][:k], was[c["id"]][:k])
        some = {x[1]: x for x in self.rows(lib, t)}
        self.assertEqual((some["The Second Coming"][2], some[star["title"]][2]), ("In the news: Iran", "In the news: Bob Star"))
        self.assertLess(abs(some["The Second Coming"][3] - dt.datetime(2026, 12, 29, 21)), dt.timedelta(minutes=50))
        self.assertEqual(tv.today(lib, news, t + 7200), ([], {}))                                # the same news doesn't do it twice
        self.assertEqual(tv.today(lib, news, t + 86400)[0], [])                                  # nor the day after
        more = [story("U.S. ground troops enter Iran.", day=dt.date(2026, 12, 30))]
        self.assertEqual([p[1] for p in tv.today(lib, more, t + 86400)[0]], ["The Sopranos · S6 E19"])

    def test_switched_off(self):
        lib, t = library(), dt.datetime(2026, 12, 29, 16).timestamp()
        lib["shows"][1]["episodes"][1]["about"] = "They build a rocket and become astronauts."
        news = [story("NASA launches a crewed mission.", "Science and technology", ()), story("Bob Star wins.", "Arts and culture", (), links=["Bob Star"])]
        tvtoday.want("topic:space", False)
        tvtoday.want("people", False)
        tv.today(lib, news, t)
        self.assertEqual(tvtoday.picked("2026-12-29"), {})
        tvtoday.want("topic:space", True)
        tvtoday.want("people", True)
        tv.today(lib, news, t)
        self.assertEqual({why for why, _hour in tvtoday.picked("2026-12-29").values()}, {"In the news: space", "In the news: Bob Star"})
        self.assertEqual({x[0] for x in tvtoday.by_itself()[0]}, {"people"} | {"topic:" + x[0] for x in tvtoday.TOPICS})

    def test_a_holiday_switched_off(self):
        lib, noon = library(), dt.datetime(2026, 12, 25, 12).timestamp()
        tvtoday.want("day:Christmas", False)
        self.assertEqual(self.rows(lib, noon), [])
        tvtoday.want("day:Christmas", True)                                                      # changed your mind, on the day
        tv.today(lib, None, noon)
        some = tvtoday.picked("2026-12-25")
        self.assertEqual({why for why, _hour in some.values()}, {"For Christmas"})
        tvtoday.want("day:Festivus", True)
        tv.today(lib, None, noon)
        self.assertEqual(tvtoday.picked("2026-12-25"), some)                                     # not another three

    def test_late_at_night(self):
        """Two for one channel, just before the day ends: they don't keep pushing each other off."""
        lib, t = library(), dt.datetime(2026, 12, 13, 1, 50).timestamp()
        one = self.quiet(lib, lib["movies"], t)
        two = self.quiet(lib, [m for m in lib["movies"] if m is not one], t)
        one, two = tvtoday._id(one), tvtoday._id(two)
        tvtoday._state()["days"]["2026-12-12"] = {"holidays": True, "on": {one: ["For one", 19], two: ["For two", 20]}}
        placed = [len(tv.today(lib, None, t + n * 1800)[0]) for n in range(5)]
        self.assertGreater(placed[0], 0)
        self.assertEqual(sum(placed[1:]), 0)

    def test_which_iran_news(self):
        for text in ("U.S. Marines land on Kharg Island in Iran after a day of airstrikes.", "The United States launches a ground invasion of Iran.", "American special forces raid a nuclear facility near Isfahan, Iran.",
                     "Two U.S. soldiers are killed in fighting inside Iran.", "Navy SEALs storm an Iranian port at Bandar Abbas.", "U.S. ground troops enter Iran."):
            self.assertTrue(tvtoday.on_the_ground(story(text)), text)
        self.assertTrue(tvtoday.on_the_ground(story("The officer is recovered by U.S. special forces.", up=("2026 United States F-15E rescue operation in Iran",))))
        for text in ("The United States carries out airstrikes on military targets in Iran.", "President Trump says U.S. troops could enter Iran.", "The Pentagon considers sending ground troops into Iran.",
                     "2,200 U.S. Marines arrive in the Persian Gulf.", "Marco Rubio says no ground troops are needed in Iran.", "Israeli commandos raid a site in Iran.", "Iran seizes a U.S. tanker in the Strait of Hormuz.",
                     "Two American troops are killed in Jordan by an Iranian missile.", "The death toll of American soldiers killed in the Iran war rises to 14."):
            self.assertFalse(tvtoday.on_the_ground(story(text)), text)

    def test_bombs_too(self):
        for text in ("The U.S. CENTCOM launches strikes against Iran for a seventh consecutive night. (The Guardian)", "U.S. and Israeli warplanes strike Iranian military targets on Kharg Island.",
                     "The United States Central Command says its forces have conducted airstrikes on Iran.", 'The U.S. Central Command announces that it launched "self-defense" airstrikes in southern Iran.',
                     "The Pasteur Institute of Iran sustains heavy damage in Israeli–U.S. strikes.", "Explosions were heard amidst a new wave of U.S. strikes, including Bandar Abbas."):
            self.assertTrue(tvtoday.in_iran(story(text)), text)
        for text in ("The United States halts strikes against Iran.", "Iran reports no U.S. military strikes against Iran.", "Iranian drones strike the U.S. embassy in Kuwait City.", "Israel carries out airstrikes on Tehran.",
                     "President Trump cancels a round of strikes on Iran.", "Trump says the U.S. will strike Iran if talks fail.", "Iran carries out strikes against United States bases in Bahrain.",
                     "Protesters oppose the U.S. strikes in Iran, and call for peace."):
            self.assertFalse(tvtoday.in_iran(story(text)), text)

    def test_no_jokes_about_the_dead(self):
        lib, t = library(), dt.datetime(2026, 12, 29, 16).timestamp()
        x = self.quiet(lib, lib["shows"][4]["episodes"], t)
        x["about"] = "They build a rocket and become astronauts."
        dead = story("Three NASA astronauts are killed.", "Science and technology", ())
        self.assertEqual(tv.today(lib, [dead], t)[0], [])
        self.assertEqual([p[1] for p in tv.today(lib, [story("NASA launches a crewed mission.", "Science and technology", ())], t)[0]], [f"The Sopranos · S1 E{x['episode']}"])

    def test_reading(self):
        war, prize = tvtoday.stories(DAY, dt.date(2026, 12, 29))
        self.assertEqual((war.text, war.up, war.part), ("U.S. Marines land on Kharg Island, Iran.", ["Middle Eastern crisis", "2026 Iran war"], "Armed conflicts and attacks"))
        self.assertEqual((prize.text, prize.links), ("English actor Bob Star wins a prize.", ["Bob Star", "prize"]))
        self.assertEqual(tvtoday.stories("", dt.date(2026, 1, 1)), [])

    def test_asking(self):
        asked, day = [], dt.datetime(2026, 12, 29, 12, tzinfo=dt.timezone.utc)
        jobs = {"Bob Star": "English actor (born 1960)", "Keith Kick": "American football player", "Old Name": "President of somewhere"}

        def urlopen(req, service, timeout=15):
            self.assertEqual((service, req.full_url.partition("?")[0]), ("news", "https://en.wikipedia.org/w/api.php"))
            q = {k: v[0] for k, v in urllib.parse.parse_qs(req.full_url.partition("?")[2]).items()}
            names = q["titles"].split("|")
            self.assertLessEqual(len(names), 50)                                                  # (Wikipedia doesn't take more)
            asked.append((q["prop"], names))
            pages = [{"title": n, "missing": True} if n.endswith("December 29") else {"title": n, "description": jobs.get(n, "")} if q["prop"] == "description" else
                     {"title": n, "revisions": [{"slots": {"main": {"content": "*[[Keith Kick]] and [[Bob Star (footballer)]] are here." if n.startswith("Template") else DAY}}}]} for n in names]
            return io.BytesIO(json.dumps({"query": {"pages": pages}}).encode())
        tvtoday._looked[0] = 0.0
        self.addCleanup(tvtoday._looked.__setitem__, 0, 0.0)
        with mock.patch.object(privacy, "urlopen", urlopen), mock.patch.object(tvtoday, "_today", lambda now=None: day.date()):
            self.assertIsNone(tvtoday.news())                                                    # off until you switch it on
            self.assertEqual(asked, [])
            self.conf["tv_news"] = True
            got = tvtoday.news()
            self.assertEqual((len(got), min(n.day for n in got), max(n.day for n in got)), (1 + 30 * 2, dt.date(2026, 11, 29), dt.date(2026, 12, 29)))
            self.assertEqual(([(p, len(n)) for p, n in asked], asked[1][1]), ([("revisions", 32), ("description", 2)], ["Keith Kick", "prize"]))
            self.assertEqual({w for n in got for w in n.links}, {"Bob Star"})                      # (the actor. Not the two who play football)
            self.assertTrue(all("Bob Star" not in n.links for n in got if n.part == tvtoday.FRONT))
            self.assertIsNone(tvtoday.news())                                                    # not again so soon
            self.assertEqual((len(tvtoday.news(now=True)), len(asked)), (61, 2))                   # you changed a switch: it goes by what it has
            tvtoday._looked[0] = 0.0
            tvtoday.news()
            self.assertEqual(asked[2:], [("revisions", ["Template:In the news", *(f"Portal:Current events/2026 December {d}" for d in (29, 28, 27))])])  # only what can still change

        def gone(*_a, **_k):
            raise privacy.Blocked("no")
        tvtoday._looked[0] = 0.0
        with mock.patch.object(privacy, "urlopen", gone), mock.patch.object(tvtoday, "_today", lambda now=None: dt.date(2027, 1, 10)):
            got = tvtoday.news()                                                                 # no internet: what it has still counts, up to 30 days
            self.assertEqual((min(n.day for n in got), max(n.day for n in got if n.part != tvtoday.FRONT)), (dt.date(2026, 12, 11), dt.date(2026, 12, 28)))
        os.remove(tvtoday._news_file())
        with mock.patch.object(privacy, "urlopen", gone):
            self.assertIsNone(tvtoday.news(now=True))

    def test_thirty_days(self):
        lib, t, d = library(), dt.datetime(2026, 12, 29, 16).timestamp(), lambda n: dt.date(2026, 12, 29) - dt.timedelta(days=n)
        a, b = self.two(lib, t)
        a["about"], b["about"] = "They build a rocket and become astronauts.", "A robot takes over the house."
        tech = "Science and technology"
        news = [story("NASA launches a probe.", tech, (), d(1)), *(story("OpenAI releases a model.", tech, (), d(n)) for n in (20, 21, 22))]
        self.assertGreater(tvtoday.matters(news, tvtoday.EVENTS["space"][2])[0], tvtoday.matters(news, tvtoday.EVENTS["ai"][2])[0])
        tv.today(lib, news, t)
        self.assertEqual({why for why, _hour in tvtoday.picked("2026-12-29").values()}, {"In the news: space", "In the news: AI, 20 days ago"})
        for later, name in ((8, set()), (15, {"space", "AI"})):              # nothing new since: twice as long until it's on again
            tv.today(lib, news, t + later * 86400)
            self.assertLessEqual({why.partition(": ")[2].partition(",")[0] for why, _hour in tvtoday.picked(str(d(-later))).values()}, name)

    def two(self, lib, t):
        a = self.quiet(lib, lib["shows"][4]["episodes"], t)
        return a, self.quiet(lib, [x for x in lib["shows"][4]["episodes"] if x is not a], t)

    def test_on_purpose(self):
        show = V.show(20, "The Twilight Zone (1959)", "drama", 8)
        for x, (title, about) in zip(show["episodes"], (("A Thing About Machines", "A writer is a very rude man."), ("From Agnes - With Love", "He can't get a date."), ("The Bard", "Shakespeare writes for television."),
                                                       ("Steel", ""), ("Long Distance Call", "A boy calls his grandmother."), ("Execution", "A cowboy ends up in 1960 in a time machine."),
                                                       ("Something", "The robot butler takes over."), ("The Robot", "Oh no."))):
            x.update(title=title, about=about)
        units = [(x, show) for x in show["episodes"]]
        ai = next(t for t in tvtoday.TOPICS if t[0] == "artificial intelligence")
        self.assertEqual([(w, u[0]["title"]) for w, u in tvtoday.fits(units, *ai[2:4], grown=True)], [
            (tvtoday.BY_HAND, "A Thing About Machines"), (tvtoday.BY_HAND, "From Agnes - With Love"), (tvtoday.BY_HAND, "Steel"), (tvtoday.BY_NAME, "The Robot"), (tvtoday.BY_WORDS, "Something")])

    def test_what_counts(self):
        """Headlines of 2026 that got it wrong before."""
        for event, text, part, yes in (
                ("hack", "A factory worker is hacked to death after filming clashes.", "Law and crime", False), ("hack", "Supermarket chain Woolworths is hit by a cyberattack.", "Law and crime", True),
                ("hack", "Jean Smart wins an Emmy for her role in Hacks.", "Arts and culture", False), ("flood", "In South Australia, the Labor Party wins a landslide victory.", "Politics and elections", False),
                ("heist", "Japan executes two men, one convicted of murdering a woman during a robbery in 1992.", "Law and crime", False), ("heist", "Hackers steal €100 million from a bank.", "Law and crime", True),
                ("heist", "Several cattle are stolen by militants.", "Law and crime", False), ("resign", "Ousted Prime Minister of Bangladesh Sheikh Hasina arrives at the border.", "Law and crime", False),
                ("resign", "A judge dismisses a corruption case against a former president.", "Law and crime", False), ("resign", "Paul Weiss chairman Brad S. Karp resigns.", "Politics and elections", True),
                ("protest", "Far-right protests backed by Benjamin Netanyahu erupt in opposition to the new prime minister.", tvtoday.FRONT, True), ("space", "Iranian rocket launchers are destroyed.", "Armed conflicts and attacks", False),
                ("space", "Hamas hands over its rocket launchers.", "International relations", False), ("racing", "In figure skating, Ilia Malinin wins the Grand Prix Final.", "Sports", False),
                ("storm", "Britain deploys Typhoon fighter jets.", "International relations", False), ("tariffs", "Sri Lanka raises electricity tariffs.", "Business and economy", False),
                ("deal", "Meta agrees to purchase millions of chips from AMD.", "Business and economy", False), ("peace", "Israeli strikes kill nine people, violating the ceasefire.", "Armed conflicts and attacks", False),
                ("coup", "Myanmar votes for the first time since the 2021 coup.", "Politics and elections", False), ("strike", "The U.S. launches a drone strike.", "Armed conflicts and attacks", False),
                ("cuba", "The United States launches a military strike on the Port of Havana.", "Armed conflicts and attacks", True)):
            self.assertEqual(tvtoday.happened(event, story(text, part, ())), yes, (event, text))
        about = {t[0]: t[1] for t in tvtoday.TOPICS}
        for topic, text, yes in (("baseball", "In archery, he wins gold at the Indoor Archery World Series.", False), ("baseball", "Major League Baseball begins a lockout.", True),
                                 ("the election", "A Nigerian court invalidates the African Democratic Congress candidate for the presidential election.", False),
                                 ("the Olympics", "They qualify for the upcoming Summer Olympics.", False)):
            self.assertEqual(about[topic](story(text, "Sports" if topic != "the election" else "Politics and elections", ())), yes, (topic, text))
        self.assertTrue(tvtoday.fine("hackers", False, story("Hackers steal data.", "Law and crime")))
        self.assertFalse(tvtoday.fine("a robbery", False, story("Two die in a bank robbery.", "Law and crime")))
        self.assertFalse(tvtoday.fine("space", False, story("Three astronauts die.", "Science and technology")))

    def test_who(self):
        lib, t = library(), dt.datetime(2026, 12, 29, 16).timestamp()
        x = self.quiet(lib, lib["movies"], t)
        y = self.quiet(lib, [m for m in lib["movies"] if m is not x], t)
        tvtoday.kodi.people = lambda: {"Bob Star": [("movie", x["id"])], "Ann Star": [("movie", y["id"])]}
        bad = story("Actor Bob Star is arrested for assault.", "Arts and culture", (), links=["Bob Star"])
        self.assertEqual(tv.today(lib, [bad], t)[0], [])
        old = story("Bob Star wins.", "Arts and culture", (), dt.date(2026, 12, 9), ["Bob Star"])
        tv.today(lib, [old, story("Ann Star wins.", "Arts and culture", (), links=["Ann Star"])], t)
        self.assertEqual([why for why, _hour in tvtoday.picked("2026-12-29").values()], ["In the news: Ann Star"])          # the newest, and one a day
        tv.today(lib, [old], t + 86400)
        self.assertEqual([why for why, _hour in tvtoday.picked("2026-12-30").values()], ["In the news: Bob Star, 21 days ago"])

    def test_another_number(self):
        lib, t = library(), dt.datetime(2026, 12, 25, 12).timestamp()
        tv.guide(lib, t)
        tv.swap({("movie", 9): ("movie", 509)})
        self.assertIn(("movie", 509), tvtoday.picked("2026-12-25"))


class Yours(Today):
    """Play this when that happens."""

    def test_an_event(self):
        lib, t = library(), dt.datetime(2026, 12, 29, 16).timestamp()
        x = self.quiet(lib, lib["shows"][4]["episodes"], t)
        i = tvtoday.save_trigger({"event": "hack", "kind": "show", "title": "show:the sopranos", "season": 1, "episode": x["episode"], "name": x["title"], "hour": 20, "rest": 7})
        self.assertEqual((i, [tr["id"] for tr in self.conf["tv_when"]]), (2, [1, 2]))                 # (A.J.'s stays)
        news = lambda d: [story("Hackers break into a bank.", "Law and crime", (), day=dt.date(2026, 12, d))]  # noqa: E731
        self.assertEqual([p[1] for p in tv.today(lib, news(29), t)[0]], [f"The Sopranos · S1 E{x['episode']}"])
        self.assertEqual(tv.why(x, t), "In the news: hackers")
        for d in (30, 31):                                                                        # once a week at most
            tv.today(lib, news(d), t + (d - 29) * 86400)
            self.assertNotIn(("episode", x["id"]), tvtoday.picked(f"2026-12-{d}"))
        tv.today(lib, news(29), t + 7 * 86400)                                                    # not for old news
        self.assertNotIn(("episode", x["id"]), tvtoday.picked("2027-01-05"))
        tv.today(lib, [story("Hackers did it.", day=dt.date(2027, 1, 5))], t + 7 * 86400)
        self.assertIn(("episode", x["id"]), tvtoday.picked("2027-01-05"))
        tvtoday.drop_trigger(2)
        tvtoday.drop_trigger(1)
        self.assertEqual(tvtoday.triggers(), [])                                                  # (also A.J., if you want)

    def test_a_holiday(self):
        self.conf["tv_holidays"] = False
        lib, t = library(), dt.datetime(2027, 3, 17, 12).timestamp()
        m = self.quiet(lib, lib["movies"], t)
        tvtoday.save_trigger({"event": "day:St. Patrick's Day", "kind": "movie", "title": f"movie:{m['title'].lower()} (1999)", "hour": 21, "rest": 1})
        self.assertEqual(len(tv.today(lib, None, t)[0]), 1)
        self.assertEqual({(x[1], x[2]) for x in self.rows(lib, t)}, {(m["title"], "For St. Patrick's Day")})
        self.assertEqual(self.rows(lib, t + 86400), [])
        self.assertTrue(all(any(h[0] == n for y in (2026, 2027) for d in range(365) for h in tvtoday.holidays(dt.date(y, 1, 1) + dt.timedelta(days=d)) if h[1]) for n in tvtoday.DAY_NAMES))

    def test_on_no_channel(self):
        lib, t = library(), dt.datetime(2026, 12, 29, 16).timestamp()
        lib["shows"].append(V.show(9, "Nowhere", "western", 5))
        self.assertFalse([u for u in tv.on_a_channel(lib) if u[1] and u[1]["title"] == "Nowhere"])
        tvtoday.save_trigger({"event": "space", "kind": "show", "title": "show:nowhere", "season": None, "episode": None, "hour": 22, "rest": 30})
        placed = tv.today(lib, [story("A rocket launches astronauts.", "Science and technology", ())], t)[0]
        self.assertEqual((len(placed), placed[0][0] not in (8, 9), placed[0][1].startswith("Nowhere")), (1, True, True))
        self.rows(lib, t)

    def test_every_event(self):
        said = {"ukraine": "Russia attacks Kyiv, Ukraine.", "cuba": "Cuba has a blackout.", "korea": "North Korea fires a missile.", "peace": "Both sides agree to a ceasefire.", "coup": "Soldiers announce a coup d'état.",
                "vote": "She wins the presidential election.", "resign": "Prime minister Bob Example resigns.", "protest": "Thousands of people protest in Paris.", "tariffs": "New tariffs begin.", "pope": "Pope Leo XIV visits Spain.",
                "strike": "Nurses go on strike.", "deal": "Big Corp agrees to acquire Small Corp.", "arms": "The U.S. approves arms sales worth $10 billion.", "space": "NASA launches a probe.", "ai": "OpenAI releases a model.",
                "hack": "A cyberattack hits a city.", "cartel": "Police seize cocaine.", "heist": "Thieves steal three paintings.", "corrupt": "He is charged with bribery.", "spies": "Two spies are arrested.", "storm": "A tornado hits Ohio.",
                "fire": "Wildfires spread in Spain.", "flood": "Heavy rain causes floods.", "quake": "A 7.0 earthquake strikes.", "heat": "A heat wave begins.", "snow": "A blizzard closes roads.", "plane": "A small plane crashes.",
                "virus": "A measles outbreak grows.", "awards": "The Academy Awards are held.", "football": "In American football, they win.", "soccer": "In association football, they win.", "basketball": "In basketball, they win.",
                "racing": "In NASCAR, he wins.", "iran": "U.S. Marines land on Kharg Island, Iran."}
        self.assertEqual(set(said), set(tvtoday.EVENTS))
        for k, text in said.items():
            part = {"heat": "Health and environment", "awards": "Arts and culture"}.get(k, "Business and economy")
            self.assertTrue(tvtoday.happened(k, story(text, part)), k)
            self.assertFalse(tvtoday.happened(k, story("A man opens a small shop in town.", part)), k)
        self.assertFalse(tvtoday.happened("vote", story("Their team wins against the president's eleven.", "Sports")))
        self.assertFalse(tvtoday.happened("space", story("The Nasa, an Indigenous group, protest.")))
        self.assertFalse(tvtoday.happened("deal", story("The militia completes a merger with the army.")))
        self.assertEqual({k for k, e in tvtoday.EVENTS.items() if e[3] < 9}, {"coup"})              # about once a month, or it isn't worth waiting for (coups: it says so)


@unittest.skipUnless(T.SCREEN, "needs a screen")
class Windows(Today):
    def setUp(self):
        super().setUp()
        from pages import tvwhen
        self.m, self.lib, self.did = tvwhen, library(), []
        self.conf["weather_unit"] = "f"
        self.lib["shows"][4]["episodes"][70].update(season=6, episode=19, title="The Second Coming")

    def when(self, tr=None):
        w = self.m.When(None, self.lib, tv.units(self.lib), tr)
        self.addCleanup(w.d.destroy)
        return w

    def test_making_one(self):
        w = self.when()
        self.assertEqual((w.event.get_active_id(), w.season.get_active_id(), w.rest_row.get_visible()), ("space", "1", True))
        self.assertIn("The news is off now", w.often.get_text())
        w.event.set_active_id("arms")
        self.assertIn("of 2026", w.often.get_text())
        w.title.set_active_id("movie:die hard (1999)")
        self.assertFalse(any(row.get_visible() for row in w.show_rows))
        self.assertEqual(w.what(), {"id": None, "event": "arms", "kind": "movie", "title": "movie:die hard (1999)", "hour": 20, "rest": 7})
        w.kind.set_active_id("days")
        w.event.set_active_id("day:Christmas")
        w.title.set_active_id("show:hill")
        w.season.set_active_id("any")
        self.assertEqual((w.rest_row.get_visible(), w.show_rows[1].get_visible(), w.often.get_text()), (False, False, "Once a year, on the day itself."))
        out = w.what()
        self.assertEqual((out["event"], out["season"], out["episode"], out["rest"]), ("day:Christmas", None, None, 1))
        self.assertEqual(len(tvtoday.its_units(out, tv.units(self.lib))), 60)

    def test_changing_one(self):
        w = self.when(tvtoday.READY[0])
        self.assertEqual(w.what(), tvtoday.READY[0])  # (opening it and pressing Save changes nothing)

    def test_the_list(self):
        from gi.repository import Gtk
        w = self.m.Whens(None, self.lib, lambda on: (self.did.append(on), self.conf.__setitem__("tv_news", on)), lambda: self.did.append("look"))
        self.addCleanup(w.d.destroy)
        tr = tvtoday.READY[0]
        its = tvtoday.its_units(tr, w.units)
        self.assertEqual((w.name_of(tr, its), w.said(tr, its)), ("The Sopranos: The Second Coming", "Americans bomb Iran, or are on the ground there, around 9 PM. Every time"))
        self.assertIn("don't have this one", w.said(tr, []))
        self.assertTrue(w.off.get_visible())
        with mock.patch.object(Gtk.Dialog, "run", return_value=Gtk.ResponseType.OK):  # Save, right away
            w._edit()
        self.assertEqual((self.did, len(self.conf["tv_when"]), w.off.get_visible(), len(w.list_.get_children())), ([True, "look"], 2, False, 2))
        with mock.patch.object(Gtk.Dialog, "run", return_value=Gtk.ResponseType.REJECT), mock.patch.object(self.m.ui, "confirm", return_value=True):
            w._edit(self.conf["tv_when"][1])
        self.assertEqual(len(self.conf["tv_when"]), 1)

    def test_switches(self):
        w = self.m.Whens(None, self.lib, lambda _on: 0, lambda: self.did.append("look"))
        self.addCleanup(w.d.destroy)
        self.assertEqual(len(w.switches), 1 + len(tvtoday.TOPICS) + len(tvtoday.DAY_NAMES))
        self.assertTrue(all(sw.get_active() for sw in w.switches.values()))
        w.switches["topic:space"].set_active(False)
        w.switches["day:Christmas"].set_active(False)
        self.assertEqual((self.conf["tv_today_off"], self.did), (["topic:space", "day:Christmas"], []))
        w.switches["topic:space"].set_active(True)
        self.assertEqual((self.conf["tv_today_off"], self.did), (["day:Christmas"], ["look"]))
        again = self.m.Whens(None, self.lib, lambda _on: 0, lambda: 0)
        self.addCleanup(again.d.destroy)
        self.assertEqual([k for k, sw in again.switches.items() if not sw.get_active()], ["day:Christmas"])
        self.conf["tv_holidays"] = False
        with mock.patch.object(self.m.Gtk, "Expander", wraps=self.m.Gtk.Expander) as fold:
            self.addCleanup(self.m.Whens(None, self.lib, lambda _on: 0, lambda: 0).d.destroy)
        self.assertEqual([c.kwargs["label"] for c in fold.call_args_list], ["In the news", "Holidays (all off, in TV setup)"])

    def test_no_library(self):
        w = self.m.When(None, {"shows": [], "movies": []}, [])
        self.addCleanup(w.d.destroy)
        self.assertFalse(w.ok.get_sensitive())


for _c in (Yours, Windows):
    for _n in [n for n in dir(Today) if n.startswith("test_") and n not in vars(_c)]:
        setattr(_c, _n, None)  # (those ran already)


if __name__ == "__main__":
    unittest.main()
