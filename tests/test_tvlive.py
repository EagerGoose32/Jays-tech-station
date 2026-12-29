"""python3 -m unittest discover tests   (the TV's live news: which stations it tries, what it does when they're gone, and when it may go online. Nothing here does)"""
import os
import sys
import time
import types
import unittest
import urllib.parse
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import test_home_window as T  # noqa: E402
import test_tvset as S  # noqa: E402

import livenews  # noqa: E402
import privacy  # noqa: E402
import sysutil as su  # noqa: E402
import tv  # noqa: E402

FIRST, SECOND, THIRD, AJE, AJA = (x[2] for x in livenews.STATIONS.values())
MINE = "https://news.example/live.m3u8"
NPR, WNYC = (x[1] for x in livenews.RADIO.values())


def story(i, **more):
    return {"title": f"Story number {i} with a long headline that has to go over more than one line", "about": "What it's about. " * (i * 4), "from": "NPR", "local": i % 2 == 0,
            "at": time.time() - i * 4000, **more}


class Which(unittest.TestCase):
    def setUp(self):
        self.conf = {}
        p = mock.patch.object(su, "conf_get", lambda k, d=None: self.conf.get(k, d))
        p.start()
        self.addCleanup(p.stop)

    def test_off_until_you_switch_it_on(self):
        self.assertFalse(livenews.on())
        self.assertEqual(privacy.SERVICES["livenews"][3:], ("tv_live", False))

    def test_every_station_can_be_asked_for(self):
        for name, about, url in livenews.STATIONS.values():
            self.assertTrue(name and about)
            self.assertEqual(livenews.address(url), url)
            self.assertEqual(urllib.parse.urlsplit(url).scheme, "https")

    def test_what_you_typed(self):
        self.assertEqual(livenews.address(f"  {MINE}\n"), MINE)
        for bad in ("", None, "news", "file:///etc/passwd", "/home/me/x.m3u8", "https://", "av://lavfi:testsrc", "https://a b/x.m3u8", "https://a/x\ny", "https://a:x/", "lavf://https://a/x", "edl://a"):
            self.assertEqual(livenews.address(bad), "", bad)

    def test_yours_first_and_then_the_others(self):
        self.assertEqual([x[3] for x in livenews.line()], [FIRST, SECOND, THIRD])
        self.conf["tv_live_station"] = "cbs"
        self.assertEqual([x[3] for x in livenews.line()], [THIRD, FIRST, SECOND])
        self.conf["tv_live_station"] = "aje"                          # one from far away only if you want it, and it never stands in for a local one
        self.assertEqual([x[3] for x in livenews.line()], [AJE, FIRST, SECOND, THIRD])
        self.conf["tv_live_station"] = "aja"
        self.assertEqual([x[3] for x in livenews.line()], [AJA, FIRST, SECOND, THIRD])
        self.assertEqual([x[3] for x in livenews.line(near=True)], [FIRST, SECOND, THIRD])
        self.conf["tv_live_station"] = "cbs"
        self.assertEqual([x[3] for x in livenews.line(near=True)], [THIRD, FIRST, SECOND])
        self.conf["tv_live_station"] = "gone since the last version"
        self.assertEqual(livenews.station(), "news12")

    def test_one_of_your_own(self):
        self.conf.update(tv_live_station="own", tv_live_own="nonsense")
        self.assertEqual(livenews.station(), "news12")
        self.assertNotIn("own", dict(livenews.choices()))
        self.conf["tv_live_own"] = MINE
        self.assertEqual([x[3] for x in livenews.line()], [MINE])     # and never another one instead of it
        self.assertEqual([x[3] for x in livenews.line(near=True)], [MINE])


def feed(*items):
    return ("<rss><channel>" + "".join(f"<item><title>{t}</title><description><![CDATA[{d}]]></description><pubDate>{w}</pubDate></item>" for t, d, w in items) + "</channel></rss>").encode()


class Headlines(unittest.TestCase):
    NOW = 1798470000  # 28 December 2026

    def test_reading_a_feed(self):
        when = "Mon, 28 Dec 2026 10:00:24 -0500"
        some = livenews.read(feed(("Rain &amp;amp; wind", "<figure><img><figcaption>A man</figcaption></figure><p>It's  <b>wet</b>.</p><p>The post <a>x</a> appeared first on <a>y</a>.</p>", when),
                                  ("Op-Ed: I think", "", when), ("The best deals today", "", when), ("", "", when), ("No date", "Text. [ more › ]", "")), "X", True, self.NOW)
        self.assertEqual([(s["title"], s["about"], s["at"]) for s in some], [("Rain & wind", "It's wet.", 1798470024), ("No date", "Text.", 0)])
        self.assertEqual(livenews._plain('<img src="x"/> <p>Under the photo.</p> <p>The story.</p>'), "The story.")
        self.assertEqual(livenews._plain('<img src="x"/> <p>The story.</p>'), "The story.")
        self.assertEqual(livenews._plain("2 < 3 and AT&T"), "2 < 3 and AT&T")
        for bad in (b"<!DOCTYPE x [<!ENTITY a 'b'>]><rss/>", b"x" * livenews.MOST):
            self.assertRaises(ValueError, livenews.read, bad, "X", True, self.NOW)

    def test_in_turn_and_nothing_twice(self):
        a = [{"title": t, "from": "A", "local": True, "at": self.NOW - 60} for t in ("Storm floods Paterson streets", "Mall reopens after scare")]
        b = [{"title": t, "from": "B", "local": False, "at": self.NOW - 60} for t in ("World leaders gather", "Storm floods streets in Paterson, NJ", "Markets rise again")]
        old = [{"title": "Old thing", "from": "A", "local": True, "at": self.NOW - 9 * 86400}]
        self.assertEqual([s["title"] for s in livenews.mix([a, b, old, []], self.NOW)], [a[0]["title"], b[0]["title"], a[1]["title"], b[2]["title"]])
        self.assertEqual(livenews.mix([old], self.NOW), old)          # (better than nothing)

    # what was in the feeds on 28 December 2026, around noon
    CUBA = ["World leaders react to U.S. attack on Cuba, predominantly with condemnation", "U.S. launched strike on Cuba. And, Megaspeed charged for alleged illegal chip transfers",
            "Revelers flood Miami's Little Havana neighborhood to celebrate U.S. strikes on Cuba", "A timeline of U.S.-Cuba tensions from revolution to Trump's energy blockade"]
    STORM = ["Nor'easter hits NYC, NJ, CT after Christmas weekend with heavy rain, damaging winds, flooding", "Powerful storms bring heavy rain, snow to the East and West coasts",
             "Dangerous winds, floods expected in NY and NJ Monday. It'll be 'very unpleasant outside.'"]
    REST = ["Singapore charges Megaspeed for alleged transfers of Nvidia AI chips", "2 injured, suspect held after NJ Transit train altercation at Princeton Junction",
            "Yes, it's really called 'PISS': Inside the crude yet earnest Brooklyn queer magazine", "Flatbush building collapse leaves Brooklyn family hoping for a fresh start",
            "Trump says he won't sign AI chips export control bill but it will become law without him", "Trump targets Somali remittances in new national security move"]

    def some(self, *titles, who="A", local=False):
        return [{"title": t, "about": "", "from": who, "local": local, "at": self.NOW - 60} for t in titles]

    def test_every_story_once(self):
        same = livenews.alike(self.CUBA + self.STORM + self.REST)
        for story in (self.CUBA, self.STORM):
            for t in story[1:]:
                self.assertTrue(same(story[0], t), t)
        for i, a in enumerate(self.REST):
            for b in [*self.REST[i + 1:], self.STORM[0], self.CUBA[0]]:
                self.assertFalse(same(a, b), (a, b))
        out = [s["title"] for s in livenews.mix([self.some(*self.CUBA, *self.REST[:1]), self.some(*self.STORM, *self.REST[1:4], who="B", local=True), self.some(*self.REST[4:], who="C")], self.NOW)]
        self.assertEqual((len(out), sum("Cuba" in t for t in out), sum(t in self.STORM for t in out)), (8, 1, 1))
        many = [f"{x}{y} opens" for x in ("Alpha", "Bravo", "Delta") for y in ("quartz", "velvet", "zephyr", "walnut")]
        self.assertEqual(len(livenews.mix([self.some(*many)], self.NOW)), livenews.EACH)

    def test_it_goes_on_where_it_was(self):
        a, b, c, d = self.some(self.CUBA[0], self.REST[0], self.STORM[0], self.REST[1])
        self.assertEqual(livenews.onward([], 0, [a, b]), ([a, b], 0))
        self.assertEqual(livenews.onward([a, b, c], 1, [c, b, a]), ([a, b, c], 1))
        new, = self.some(self.CUBA[2])
        self.assertEqual(livenews.onward([a, b, c], 0, [d, new, b, c]), ([new, d, b, c], 0))     # reworded: still the one you're on, and what's new comes next
        self.assertEqual(livenews.onward([a, b, c], 1, [a, c, d]), ([a, d, c], 1))               # gone: the next one
        self.assertEqual(livenews.onward([a, b], 1, [a]), ([a], 0))
        self.assertEqual(livenews.onward([a], 0, [d]), ([d], 0))

    def test_feeds_that_are_down(self):
        def get(url, _most):
            if "npr" not in url:
                raise OSError("refused")
            return feed(("Something happened", "", "")), url
        with mock.patch.object(livenews, "_get", get), mock.patch.object(privacy, "check", lambda *_a: None):
            livenews.FRESH, was = 1e12, livenews.FRESH
            try:
                self.assertEqual([s["from"] for s in livenews.headlines()], ["NPR"])
            finally:
                livenews.FRESH = was
        with mock.patch.object(livenews, "_get", side_effect=OSError("down")), mock.patch.object(privacy, "check", lambda *_a: None):
            self.assertRaises(OSError, livenews.headlines)

    def test_is_anybody_there(self):
        web = {"https://a/m.m3u8": b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nlow/x.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=2\nhigh.m3u8", "https://a/low/x.m3u8": b"#EXTM3U\n#EXTINF:6,\n1.ts\n#EXTINF:6,\n2.ts\n",
               "https://a/low/2.ts": b"video", "https://a/plain.ts": b"G video", "https://a/empty.m3u8": b"#EXTM3U\n", "https://a/bad.m3u8": b"#EXTM3U\nfile:///etc/passwd"}
        asked = []

        def get(url, _most):
            asked.append(url)
            if url not in web:
                raise OSError(url)
            return web[url], url
        with mock.patch.object(livenews, "_get", get):
            self.assertTrue(livenews.answers("https://a/m.m3u8"))
            self.assertEqual(asked[-1], "https://a/low/2.ts")         # (all the way to a bit of video, the newest)
            self.assertTrue(livenews.answers("https://a/plain.ts"))
            self.assertRaises(ValueError, livenews.answers, "https://a/empty.m3u8")
            self.assertRaises(ValueError, livenews.answers, "https://a/bad.m3u8")
            del web["https://a/low/2.ts"]                             # a playlist, and then nothing
            self.assertRaises(OSError, livenews.answers, "https://a/m.m3u8")

    def test_a_vpn_that_leaks_is_one_too(self):
        import netcheck
        for level, on in (("ok", True), ("warn", True), ("bad", False)):
            with mock.patch.object(netcheck, "check_vpn", lambda level=level: {"level": level}):
                self.assertIs(livenews.vpn(), on)


class Captions(unittest.TestCase):
    def test_those_of_the_picture_thats_on(self):
        import mpvlib
        video = [{"type": "video", "id": i, "selected": i == 3} for i in (1, 2, 3, 4)]
        cc = [{"type": "sub", "id": i, "codec": "eia_608"} for i in (1, 2, 3, 4)]
        self.assertEqual(mpvlib.captions([*video, *cc]), 3)
        self.assertIsNone(mpvlib.captions([*video, *cc[:2]]))         # (no telling whose those are)
        self.assertIsNone(mpvlib.captions([*video, {"type": "sub", "id": 1, "codec": "subrip"}]))
        self.assertIsNone(mpvlib.captions(cc))


class Channel(S.Set):
    """In the TV itself."""
    def setUp(self):
        self.no = ""
        self.asked = []
        self.up, self.behind, self.news = {FIRST, SECOND, THIRD, AJE, AJA, MINE}, False, lambda: [story(i) for i in range(5)]
        for obj, name, new in ((privacy, "why_not", lambda *_a: self.no), (privacy, "note", lambda service, host: self.asked.append((service, host))),
                               (livenews, "answers", self.answers), (livenews, "vpn", lambda: self.behind), (livenews, "headlines", lambda: self.news())):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        super().setUp()
        self.store["tv_live"] = True

    def answers(self, url):
        if self.up is None:                                           # (nobody even says no)
            time.sleep(60)
        if url not in self.up:
            raise OSError("refused")
        return True

    def refused(self, vpn=True):
        """You flip to it, and no station wants you."""
        self.up, self.behind = set(), vpn
        self.p.remote("open")
        self.p._to(3)
        self.assertTrue(T.until(lambda: self.p.mode == "read"))
        self.assertTrue(T.until(lambda: self.p.live.stories and self.p.live.why == (self.m.tvlive.VPN if vpn else self.m.tvlive.AWAY)))
        return self.p, self.p.live, self.p.player

    def flip(self):
        p = self.p
        p.remote("open")
        p._to(p.live.n)
        self.assertTrue(T.until(lambda: p.live.waiting))
        return p, p.live, p.player

    def watch(self):
        p, live, mpv = self.flip()
        p._heard("playing", p._playing)
        self.assertEqual(p.mode, "live")
        return p, live, mpv

    def urls(self):
        return [f for f, _at in self.p.player.files if str(f).startswith("http")]

    def test_only_if_you_switched_it_on(self):
        p = self.p
        self.assertEqual(p.channels()[3], "News")
        self.assertEqual(list(p.channels()), sorted(p.channels()))
        self.on()
        self.assertNotEqual(p.n, 3)                                   # the first time you switch the TV on, it's one of your shows
        self.store["tv_live"] = False
        self.assertNotIn(3, p.channels())

    def test_when_channel_3_is_yours(self):
        """With few shows, those are all on 3."""
        p = self.p
        self.assertEqual((p.live.number({3: "Shows", 8: "Movies"}), p.live.number({4: "Cartoons"})), (tv.NEWS_THEN, tv.NEWS))
        some = [{"id": 3, "title": "Shows"}]
        with mock.patch.object(tv, "guide", return_value=some):
            self.assertEqual(p.channels(), {1: "News", 3: "Shows"})
            self.assertEqual(p._first([1, 3]), 3)

    def test_it_comes_on(self):
        p, live, mpv = self.watch()
        self.assertEqual((self.urls(), p.now, p._late, live.waiting), ([FIRST], None, 0, False))
        self.assertEqual(self.asked, [("livenews", livenews.host(FIRST))])
        self.assertIn(("sub-create-cc-track", "yes"), mpv.did)
        self.assertIn("banner", p.until)
        p.compose()
        p.until.clear()
        p.compose()
        self.assertIn("station", p.hint(("A", "B", "X", "Y"), "Start"))
        self.assertTrue(p._show_picture() is False)

    def test_the_next_one_if_its_off_the_air(self):
        p, live, _mpv = self.flip()
        p._heard("bad", p._playing)
        self.assertEqual((self.urls(), p.mode), ([FIRST, SECOND], "snow"))
        p._late = time.monotonic() - 1                                # and this one takes too long
        p._second()
        self.assertEqual(self.urls(), [FIRST, SECOND, THIRD])
        p._heard("playing", p._playing)
        self.assertEqual((p.mode, live.name), ("live", "CBS News New York"))
        self.assertNotIn("tv_live_station", self.store)               # next time it's the one you want again

    def test_nobody_there(self):
        """Then it's the headlines, with the radio."""
        p, live, mpv = self.refused(vpn=False)
        self.assertEqual((p.now, live.why, self.urls()[-1]), (None, self.m.tvlive.AWAY, NPR))
        self.assertIn(("vid", "no"), mpv.did)
        p._heard("playing", p._playing)
        self.assertTrue(live.sound)
        for _ in range(3):
            p.compose()
            p.until.clear()
        live.turned = time.monotonic() - 0.3                          # (while one goes over into the next)
        live.was = 1
        p.compose()
        tries = live.round
        p._second()
        self.assertEqual(live.round, tries)                           # not yet
        self.assertEqual(live.wait, 60)
        live.again = 0
        p._second()
        self.assertEqual((live.round, live.wait), (tries + 1, 120))
        self.assertTrue(T.until(lambda: len(live.no) == 3))
        self.assertEqual(p.mode, "read")
        self.up, live.again = {SECOND}, 0                             # one is back
        p._second()
        self.assertTrue(T.until(lambda: live.waiting and self.urls()[-1] == SECOND))
        self.assertEqual([v for k, v in (d for d in mpv.did if isinstance(d, tuple) and len(d) == 2) if k == "vid"][-1], "auto")
        p._heard("playing", p._playing)
        self.assertEqual((p.mode, live.why, live.wait), ("live", None, 0))

    def test_nobody_says_anything(self):
        """A VPN: no refusal, just nothing. That's not a minute of static for each."""
        self.up, self.behind = None, True
        p, live = self.p, self.p.live
        p.remote("open")
        p._to(3)
        self.assertTrue(T.until(lambda: live.waiting))
        p._second()
        self.assertEqual(p.mode, "snow")
        live.since -= livenews.GIVE + 1
        p._second()
        self.assertEqual(p.mode, "read")

    def test_your_vpn(self):
        p, live, _mpv = self.refused()
        self.assertIn("VPN", live.why[0])
        p.compose()
        self.up, self.behind, live.looked = {FIRST, SECOND, THIRD, AJE, AJA}, False, 0  # you pause it
        p._second()
        self.assertTrue(T.until(lambda: live.why == self.m.tvlive.AWAY))
        live.again = 0
        p._second()
        self.assertTrue(T.until(lambda: live.waiting and self.urls()[-1] == FIRST))
        self.assertEqual(p.words, "THE PICTURE IS BACK")

    def test_it_answers_but_doesnt_play(self):
        """Then it isn't tried again and again, or you'd have static every minute."""
        p, live, _mpv = self.watch()
        for _ in range(9):
            if p.mode != "read":
                self.assertTrue(T.until(lambda: p._playing))
                p._heard("bad", p._playing)
        self.assertEqual(p.mode, "read")
        self.assertGreater(live.again, time.monotonic() + 1e6)
        self.assertNotIn("tv_live_show", self.store)                  # and next time it's live video again

    def test_the_switch(self):
        from gi.repository import Gdk
        p, live, _mpv = self.watch()
        p.remote("r1", held=True)
        self.assertEqual(self.store["tv_live_show"], "read")
        self.assertTrue(T.until(lambda: p.mode == "read" and live.stories))
        self.assertEqual((live.why, p.words), (None, "HEADLINES AND RADIO"))
        rounds = live.round
        live.again = 0
        p._second()
        self.assertEqual(live.round, rounds)                          # you want it like this, so nobody's looking for a picture
        p.compose()
        p.remote("r1")
        self.assertEqual(live.item, 1)
        p.remote("l1")
        p.remote("l1")
        self.assertEqual(live.item, 4)
        self.assertIn("live video", p.hint(("A", "B", "X", "Y"), "Start"))
        p.key(types.SimpleNamespace(state=0, keyval=Gdk.KEY_h))
        self.assertEqual(self.store["tv_live_show"], "video")
        self.assertTrue(T.until(lambda: live.waiting))
        p.key(types.SimpleNamespace(state=0, keyval=Gdk.KEY_h))       # (also before there's a picture)
        self.assertTrue(T.until(lambda: p.mode == "read"))

    def reads(self):
        self.store["tv_live_show"] = "read"
        self.p.remote("open")
        self.p._to(3)
        self.assertTrue(T.until(lambda: self.p.mode == "read" and self.p.live.stories))
        return self.p, self.p.live, self.p.player

    def test_the_radio(self):
        p, live, _mpv = self.reads()
        self.assertEqual(self.urls(), [NPR])
        p._heard("bad", p._playing)
        self.assertEqual((self.urls(), live.radio), ([NPR, WNYC], "WNYC"))
        p._heard("bad", p._playing)                                   # none at all: the headlines go on without
        self.assertEqual((p._playing, live.file, p.mode), (0, 0, "read"))
        p.compose()
        p._second()
        self.assertEqual(len(self.urls()), 2)
        live.radio_at = 0
        p._second()
        self.assertEqual(len(self.urls()), 3)
        p._heard("playing", p._playing)
        live.want_radio("wnyc")
        self.assertEqual((self.store["tv_live_radio"], self.urls()[-1]), ("wnyc", WNYC))
        live.seen = p.player.at, time.monotonic() - 60                # it stops without saying so
        live.second()
        self.assertEqual(self.urls()[-1], NPR)

    def test_headlines_go_round(self):
        p, live, _mpv = self.reads()
        live.turned -= 60
        p._second()
        self.assertEqual((live.item, live.was), (1, 0))
        self.assertTrue(T.until(lambda: live._timer == 0))
        p.remote("open")                                              # pause: it stays there
        live.turned -= 60
        p._second()
        self.assertEqual((live.item, p.paused), (1, True))
        p.compose()
        live.stopped -= 600
        p.remote("open")
        self.assertEqual((p.paused, p.words, len(self.urls())), (False, "BACK TO LIVE", 2))
        on = live.stories[1]["title"]
        self.news, live.newer = lambda: [story(9), story(8), story(1)], 0  # newer ones, and you're still on the same
        p._second()
        self.assertTrue(T.until(lambda: len(live.stories) == 3))
        self.assertEqual(live.stories[live.item]["title"], on)

    def test_new_headlines_dont_start_it_over(self):
        p, live, _mpv = self.refused()
        now = time.time()
        some = lambda *t: [{"title": x, "about": "", "from": "A", "local": False, "at": now} for x in t]  # noqa: E731
        live.stories, live.item = some("Boat sinks near Ecuador", "Strikes on Cuba begin", "Mall opens again"), 1
        self.news = lambda: some("Mall opens again", "Havana after the strikes on Cuba", "Boat sinks near Ecuador", "Train stops")
        live.feeds()
        self.assertTrue(T.until(lambda: len(live.stories) == 4))
        self.assertEqual((live.item, [s["title"] for s in live.stories]), (1, ["Boat sinks near Ecuador", "Havana after the strikes on Cuba", "Train stops", "Mall opens again"]))
        p.compose()

    def test_no_headlines_either(self):
        def none():
            raise OSError("no feed answers")
        self.news = none
        self.store["tv_live_show"] = "read"
        p, live = self.p, self.p.live
        p.remote("open")
        p._to(3)
        self.assertTrue(T.until(lambda: live.trouble))
        p.compose()
        p.remote("r1")                                                # (nothing to flip through)
        self.assertLess(live.newer - time.monotonic(), 61)

    def test_reading_in_the_guide_and_the_menu(self):
        p, live, _mpv = self.reads()
        p.remote("guide")
        self.assertEqual(p._playing_now()[2:4], ("Headlines", "With NPR"))
        self.assertIn("Headlines", p._cell()[2]["title"])
        p.compose()
        p.remote("menu")
        self.assertEqual([r[0] for r in p.menu.rows][:3], ["watch", "radio", "sound"])
        p.compose()
        p.menu.at = 1
        p.menu.press("right")
        self.assertEqual((self.store["tv_live_radio"], p.menu.rows[1][2]), ("wnyc", "WNYC"))
        p.menu.press("r1")
        self.assertEqual(p.menu.where, "sound")
        p.compose()
        p.menu.out()
        p.menu.at = 0
        p.menu.press("left")
        self.assertEqual(self.store["tv_live_show"], "video")
        self.assertTrue(T.until(lambda: live.waiting))
        self.assertEqual([r[0] for r in p.menu.rows][:3], ["watch", "station", "subs"])

    def test_reading_may_stop_too(self):
        p, live, _mpv = self.reads()
        self.no, live.looked = "Waiting for your VPN (Privacy page)", 0
        live.second()
        self.assertTrue(T.until(lambda: p.mode == "blue"))

    def test_when_it_stops(self):
        p, live, mpv = self.watch()
        mpv.at = 5.0
        live.second()
        live.seen = 5.0, time.monotonic() - 60                        # no new picture for a minute
        live.since -= 600                                             # and it was fine for ten: then the same one again
        live.second()
        self.assertEqual((self.urls(), p.mode), ([FIRST, FIRST], "snow"))
        p._heard("playing", p._playing)
        p._heard("over", p._playing)                                  # right away: another one
        self.assertEqual(self.urls(), [FIRST, FIRST, SECOND])

    def test_only_while_it_may(self):
        self.no = "Waiting for your VPN (Privacy page)"
        p, live = self.p, self.p.live
        p.remote("open")
        p._to(3)
        self.assertTrue(T.until(lambda: p.mode == "blue"))
        self.assertIn("VPN", p.wrong)
        self.assertEqual((self.urls(), self.asked), ([], []))
        self.no, p._again = "", 0
        p._second()
        self.assertTrue(T.until(lambda: live.waiting))
        p._heard("playing", p._playing)
        self.no, live.looked = "Waiting for your VPN (Privacy page)", 0  # it stops while you watch
        live.second()
        self.assertTrue(T.until(lambda: p.mode == "blue"))
        self.assertIn(("stop",), p.player.did)

    def test_also_on_pause(self):
        p, live, _mpv = self.watch()
        p.remote("open")
        self.no, live.looked = "Tech Station is set to never go online (Privacy page)", 0
        live.second()
        self.assertTrue(T.until(lambda: p.mode == "blue"))
        self.assertFalse(p.paused)

    def test_switched_off_on_the_privacy_page(self):
        p, _live, _mpv = self.watch()
        self.store["tv_live"] = False
        p._second()
        self.assertNotEqual(p.n, 3)
        self.plays()

    def test_pause(self):
        p, live, mpv = self.watch()
        p.remote("open")
        self.assertTrue(p.paused and ("pause", "yes") in mpv.did)
        p.compose()
        live.seen = 0.0, time.monotonic() - 600                       # (that isn't a station that stopped)
        live.second()
        self.assertEqual((p.mode, len(self.urls())), ("live", 1))
        p.remote("open")
        self.assertEqual((p.paused, mpv.did[-1], len(self.urls())), (False, ("pause", "no"), 1))
        p.remote("open")
        live.stopped -= 600                                           # after ten minutes you're not that far behind
        p.remote("open")
        self.assertEqual((p.paused, len(self.urls()), p.words), (False, 2, "BACK TO LIVE"))

    def test_other_stations(self):
        p, live, _mpv = self.watch()
        p.remote("r1")
        self.assertEqual((self.store["tv_live_station"], p.words), ("fox5", "FOX 5 NEW YORK"))
        self.assertTrue(T.until(lambda: live.waiting))
        self.assertEqual(self.urls()[-1], SECOND)
        p.remote("l1")                                                # (also while it's still coming on)
        p.remote("l1")
        self.assertEqual((self.store["tv_live_station"], p.words), ("aja", "AL JAZEERA ARABIC"))
        p.remote("l1")
        self.assertEqual(self.store["tv_live_station"], "aje")
        self.assertTrue(T.until(lambda: self.urls()[-1] == AJE))

    def test_what_live_tv_cant_do(self):
        p, _live, mpv = self.watch()
        before = len(mpv.files)
        for do in (lambda: p.jump(10), p.start_over):
            p.words = ""
            do()
            self.assertEqual(p.words, "THIS IS LIVE")
        p.want_subs(False)
        mpv.sub = None
        p.captions()
        self.assertEqual((p.words, p.cc), ("THIS STATION HAS NO SUBTITLES", True))
        mpv.sub = 1
        p.captions()
        p.captions()
        self.assertEqual((p.words, p.cc), ("SUBTITLES ON", True))
        self.assertEqual(len(mpv.files), before)

    def test_back_to_a_show(self):
        p, live, mpv = self.watch()
        p._to(4)
        self.plays()
        self.assertEqual(live.file, 0)
        self.assertEqual([v for k, v in (d for d in mpv.did if isinstance(d, tuple) and len(d) == 2) if k == "sub-create-cc-track"], ["yes", "no"])
        self.assertTrue(p.now)
        p.remote("last")
        self.assertTrue(T.until(lambda: live.waiting))

    def test_in_the_guide(self):
        p, _live, _mpv = self.watch()
        p.remote("guide")
        self.assertEqual(p.guide["rows"][p.guide["at"]][:2], (3, "News"))
        self.assertEqual([r[0] for r in p.guide["rows"]], sorted(r[0] for r in p.guide["rows"]))
        self.assertEqual(p._playing_now()[:3], ("NOW PLAYING", 3, "News 12 New York"))
        self.assertEqual(p._until(p._cell()), "All day")
        p.compose()
        p.remote("west")                                              # no reminder for what's always on
        self.assertEqual(p.marks, [])

    def test_its_menu(self):
        p, live, _mpv = self.watch()
        p.remote("menu")
        self.assertEqual(p.menu.rows[:2], [("watch", "Watch", "Live video"), ("station", "Station", "News 12 New York")])
        self.assertNotIn("over", [r[0] for r in p.menu.rows])
        p.compose()
        for where in ("subs", "picture", "sound", "channels", "set"):
            p.menu.into(where)
            p.compose()
        p.menu.out()
        p.menu.at = 1
        p.menu.press("right")
        self.assertEqual((self.store["tv_live_station"], p.menu.rows[1][2]), ("fox5", "FOX 5 New York"))
        self.assertTrue(T.until(lambda: live.waiting))

    def test_the_other_keys_do_no_harm(self):
        from gi.repository import Gdk
        p, _live, _mpv = self.watch()
        for name in "g g m m z j l i i n p c".split():
            p.key(types.SimpleNamespace(state=0, keyval=getattr(Gdk, f"KEY_{name}")))
            p.compose()
        self.assertTrue(p.on)
        p.remote("back", held=True)
        self.assertFalse(p.on)


@unittest.skipUnless(T.SCREEN, "needs a screen")
class Setup(Channel):
    """TV setup. (And everything above once more is no use)"""
    def test_in_tv_setup(self):
        from pages import tvsetup
        ran = []
        with mock.patch.object(su, "run", lambda cmd, **_k: ran.append(cmd) or (0, "", "")):
            p, live, mpv = self.watch()
            box = tvsetup.TvSetup(None, p)
            try:
                box.address.set_text("file:///etc/passwd")
                box._live_own()
                self.assertTrue(box.said.get_visible())
                self.assertNotIn("tv_live_own", self.store)
                box.address.set_text(MINE)
                box._live_own()
                self.assertEqual((self.store["tv_live_station"], self.store["tv_live_own"]), ("own", MINE))
                self.assertTrue(T.until(lambda: self.urls()[-1] == MINE))
                p._heard("bad", p._playing)
                self.assertEqual((p.mode, live.why), ("read", self.m.tvlive.MINE))
                box.address.set_text("")
                box._live_own()
                self.assertEqual(livenews.station(), "news12")
                self.assertTrue(T.until(lambda: self.urls()[-1] == FIRST))
                p._heard("playing", p._playing)
                box._abc()
                self.assertTrue(p.paused)
                self.assertTrue(T.until(lambda: ["xdg-open", livenews.ABC] in ran))
                box._live_on(False)
                self.assertTrue(T.until(lambda: "address" in vars(box) and len(box.live.get_children()) == 3))
            finally:
                box.open = False
                box.d.destroy()


for _name in [k for k in dir(S.Set) if k.startswith("test_") and k not in vars(Channel)]:
    setattr(Channel, _name, None)  # (those are in test_tvset.py)
for _name in [k for k in dir(Channel) if k.startswith("test_") and k not in vars(Setup)]:
    setattr(Setup, _name, None)


if __name__ == "__main__":
    unittest.main()
