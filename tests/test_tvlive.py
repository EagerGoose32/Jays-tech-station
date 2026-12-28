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

FIRST, SECOND, THIRD = (x[2] for x in livenews.STATIONS.values())
MINE = "https://news.example/live.m3u8"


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
        self.conf["tv_live_station"] = "gone since the last version"
        self.assertEqual(livenews.station(), "news12")

    def test_one_of_your_own(self):
        self.conf.update(tv_live_station="own", tv_live_own="nonsense")
        self.assertEqual(livenews.station(), "news12")
        self.assertNotIn("own", dict(livenews.choices()))
        self.conf["tv_live_own"] = MINE
        self.assertEqual([x[3] for x in livenews.line()], [MINE])     # and never another one instead of it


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
        for name, new in (("why_not", lambda *_a: self.no), ("note", lambda service, host: self.asked.append((service, host)))):
            p = mock.patch.object(privacy, name, new)
            p.start()
            self.addCleanup(p.stop)
        super().setUp()
        self.store["tv_live"] = True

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
        p, live, _mpv = self.flip()
        waits = []
        for _ in range(6):
            for _station in range(3):
                self.assertTrue(T.until(lambda: live.waiting))
                p._heard("bad", p._playing)
            self.assertEqual(p.mode, "blue")
            waits.append(round(p._again - time.monotonic()))
            p.compose()
            p._second()
            self.assertFalse(live.waiting)                            # not yet
            p._again = 0
            p._second()
        self.assertEqual(waits, [10, 20, 40, 80, 120, 120])
        self.assertTrue(T.until(lambda: live.waiting))
        p._again = 0
        many = len(self.urls())
        p._second()                                                   # it's busy with that one
        self.assertEqual(len(self.urls()), many)
        p._heard("playing", p._playing)
        self.assertEqual((p.mode, live.wait), ("live", 0))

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
        self.assertEqual(self.store["tv_live_station"], "cbs")
        self.assertTrue(T.until(lambda: self.urls()[-1] == THIRD))

    def test_what_live_tv_cant_do(self):
        p, _live, mpv = self.watch()
        before = len(mpv.files)
        for do in (lambda: p.wind(1), lambda: p.jump(10), p.start_over):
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
        self.assertEqual(p.menu.rows[0], ("station", "Station", "News 12 New York"))
        self.assertNotIn("over", [r[0] for r in p.menu.rows])
        p.compose()
        for where in ("subs", "picture", "sound", "set"):
            p.menu.into(where)
            p.compose()
        p.menu.out()
        p.menu.at = 0
        p.menu.press("right")
        self.assertEqual((self.store["tv_live_station"], p.menu.rows[0][2]), ("fox5", "FOX 5 New York"))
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
                self.assertEqual(p.mode, "blue")
                self.assertIn("TV setup", p.wrong)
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
