"""python3 -m unittest discover tests   (what goes with today on TV: holidays and the news. Nothing goes online)"""
import datetime as dt
import io
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import privacy  # noqa: E402
import sysutil as su  # noqa: E402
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
        asked = []

        def urlopen(req, service, timeout=15):
            asked.append((req.full_url, service))
            return io.BytesIO(DAY.encode())
        tvtoday._looked[0] = 0.0
        self.addCleanup(tvtoday._looked.__setitem__, 0, 0.0)
        with mock.patch.object(privacy, "urlopen", urlopen):
            self.assertIsNone(tvtoday.news())                                                    # off until you switch it on
            self.assertEqual(asked, [])
            self.conf["tv_news"] = True
            self.assertEqual(len(tvtoday.news()), 6)
            self.assertIsNone(tvtoday.news())                                                    # not again so soon
        self.assertEqual((len(asked), {s for _u, s in asked}), (3, {"news"}))
        self.assertTrue(all(u.startswith("https://en.wikipedia.org/") for u, _s in asked))

        def gone(*_a, **_k):
            raise privacy.Blocked("no")
        with mock.patch.object(privacy, "urlopen", gone):
            self.assertIsNone(tvtoday.news(now=True))

    def test_another_number(self):
        lib, t = library(), dt.datetime(2026, 12, 25, 12).timestamp()
        tv.guide(lib, t)
        tv.swap({("movie", 9): ("movie", 509)})
        self.assertIn(("movie", 509), tvtoday.picked("2026-12-25"))


if __name__ == "__main__":
    unittest.main()
