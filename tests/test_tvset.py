"""python3 -m unittest discover tests   (the TV tab: its buttons, the guide, and when it gives up. mpv is a pretend one, except in the last test)"""
import os
import sys
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import cairo  # noqa: E402
import test_home_window as T  # noqa: E402
import test_tv as V  # noqa: E402

import kodi  # noqa: E402
import mpvlib  # noqa: E402
import sysutil as su  # noqa: E402
import tube  # noqa: E402
import tv  # noqa: E402

if T.SCREEN:
    from gi.repository import Gdk, Gtk


class Fake:
    """mpv that says what you tell it to."""

    def __init__(self, _w, _h, _picture, told, **options):
        self.options = options
        self.told, self.asked, self.did, self.files, self.sub = told, 0, [], [], 1

    def play(self, path, at=0.0):
        self.asked += 1
        self.files.append((path, at))
        return self.asked

    def do(self, *words):
        self.did.append(words)

    def put(self, name, value):
        self.did.append((name, value))

    def want_subs(self, on):
        self.did.append(("subs", on))

    def take(self, _into):
        pass

    def close(self, *_a):
        self.did.append("closed")


@unittest.skipUnless(T.SCREEN, "needs a screen")
class Set(V.Home):
    def setUp(self):
        super().setUp()
        from pages import tvset
        self.m, self.store, self.lib, self.bad = tvset, {}, V.library(), set()
        self.win = types.SimpleNamespace(full=False, full_bar=mock.Mock(), bottom=mock.Mock(), toggle_full=lambda: setattr(self.win, "full", not self.win.full))
        app = types.SimpleNamespace(win=self.win, inhibit=lambda *_a: 7, uninhibit=mock.Mock(), nav=None)
        for obj, name, new in ((su, "conf_get", lambda k, d=None: self.store.get(k, d)), (su, "conf_set", self.store.__setitem__), (mpvlib, "Player", Fake),
                               (kodi, "read", lambda: self.lib), (tvset, "quiet_music", lambda: None), (tv, "ready", lambda x: x["id"] not in self.bad)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.p = tvset.TvPage(app)
        w = Gtk.Window(default_width=900, default_height=640)
        w.add(self.p.widget)
        w.show_all()
        self.addCleanup(w.destroy)
        self.p.shown()
        self.addCleanup(self.p.hidden)
        self.assertTrue(T.until(lambda: self.p.lib))

    def on(self):
        self.assertTrue(self.p.remote("open"))
        self.plays()
        return self.p.player

    def plays(self):
        """Until a file was asked for, and it plays."""
        p = self.p
        self.assertTrue(T.until(lambda: p._playing))
        p._heard("playing", p._playing)
        self.assertEqual(p.mode, "video")

    def test_on_and_off(self):
        p = self.p
        self.assertFalse(p.remote("up") or p.remote("back"))  # off: those are for getting around
        mpv = self.on()
        self.assertEqual((p.n, p._awake, len(mpv.files)), (4, 7, 1))
        self.assertEqual((mpv.options["ao"], mpv.options["audio_channels"], mpv.options["audio_format"]), ("pulse,", "stereo", "float"))  # see SOUND
        self.assertAlmostEqual(mpv.files[0][1], tv.far(tv.guide(self.lib)[0]), delta=0.01)
        p.remote("back")
        self.assertTrue(p.on and p.words.startswith("PRESS"))
        p.remote("back")
        self.assertEqual((p.on, p._awake, self.store["tv_last"]), (False, 0, 4))
        self.assertTrue(T.until(lambda: "closed" in mpv.did))
        self.on()
        p.hidden()                                       # another tab: it goes off
        self.assertFalse(p.on)
        p.shown()

    def test_flipping(self):
        p, mpv = self.p, self.on()
        for _ in range(3):
            p.remote("up")
        self.assertEqual((p.n, p.mode, p.before), (9, "snow", 4))
        self.assertEqual([f for f, _at in mpv.files[1:]], [self.m.NOISE])  # one bit of hiss, and only the last one is looked up
        self.plays()
        self.assertEqual(len(mpv.files), 3)
        p.remote("north")
        self.plays()
        self.assertEqual((p.n, p.before), (4, 9))
        old = p._playing
        p.remote("down")
        p._heard("bad", old)                             # late news about the one you left
        self.assertEqual((p.mode, p._fails), ("snow", 0))
        self.plays()
        self.assertEqual(p.n, 11)

    def test_info_volume_and_from_the_start(self):
        p, mpv = self.p, self.on()
        p.remote("right")
        self.assertIn(("volume", 64), mpv.did)
        p.remote("west")
        self.assertIn("banner", p.until)
        p.compose()
        p.remote("west")
        self.assertNotIn("banner", p.until)
        p.remote("west", held=True)
        self.assertEqual(mpv.files[-1], (mpv.files[0][0], 0.0))

    def test_guide(self):
        p = self.p
        self.on()
        p.remote("open")
        self.assertEqual([r[0] for r in p.guide["rows"]], [4, 5, 8, 9, 11])
        p.compose()
        p.remote("left")                                 # not before now
        self.assertEqual(p.guide["start"], p.guide["first"])
        for _ in range(60):
            p.remote("right")
        self.assertTrue(p.guide["start"] == p.guide["first"] + 24 * tube.HALF and all(r[2] for r in p.guide["rows"]))  # tomorrow too
        p.compose()
        p.remote("west")
        p.remote("north")
        self.assertEqual((p.sleep, p.cc, self.store["tv_subtitles"]), (30, False, False))
        p.remote("down")
        p.remote("down")
        p.remote("open")
        self.assertEqual((p.guide, p.n), (None, 8))
        self.plays()
        p.remote("open")
        p.remote("back")
        self.assertTrue(p.on and not p.guide and "message" not in p.until)

    def test_subtitles(self):
        p, mpv = self.p, self.on()
        self.assertTrue(p.cc and mpv.options["subs"])    # on, unless you say no
        p.remote("north", held=True)
        self.assertEqual((p.cc, p.words, mpv.did[-1], p.n), (False, "SUBTITLES OFF", ("subs", False), 4))
        x, y, w, h = p._form().keys["subs"]
        p._click(None, types.SimpleNamespace(x=x + w / 2, y=y + h / 2, type=Gdk.EventType.BUTTON_PRESS, button=1))
        self.assertEqual((p.cc, p.words, self.store["tv_subtitles"]), (True, "SUBTITLES ON", True))
        mpv.sub = None
        p.captions()
        p.captions()
        self.assertEqual(p.words, "NO SUBTITLES FOR THIS ONE")
        p.captions()
        p.switch_off()
        self.assertFalse(self.on().options["subs"])      # and it remembers

    def test_a_tap_or_a_hold(self):
        import padnav
        did = []
        tv_ = types.SimpleNamespace(HOLD=40, HELD=self.p.HELD, remote=lambda key, held=False: did.append((key, held)))
        nav = types.SimpleNamespace(_tv=lambda: tv_, _for_tv=lambda _key: True, front=lambda: 1, _put_mouse_away=lambda: None, _hold=None, on=True, pad=None, way=None)
        nav._held_down = lambda: padnav.Nav._held_down(nav)
        for key in ("west", "north"):
            padnav.Nav.press(nav, key, True, None)
            padnav.Nav.press(nav, key, False, None)
            padnav.Nav.press(nav, key, True, None)
            self.assertTrue(T.until(lambda: nav._hold is None))
            padnav.Nav.press(nav, key, False, None)
        self.assertEqual(did, [("west", False), ("west", True), ("north", False), ("north", True)])

    def test_l2_and_r2(self):
        """On a full screen they're easy to squeeze by accident, and leaving the tab switches the TV off."""
        import padnav
        nav, went = padnav.Nav(None), []
        nav.win, nav.front, nav._room = self.win, lambda: self.win, went.append
        nav._tv = lambda: self.p if self.p.on else None

        def press(key):
            nav.press(key, True, None)
            nav.press(key, False, None)
            T.until(lambda: False, 0.1)
        self.on()
        self.win.toggle_full()
        for key in ("l2", "r2"):
            press(key)
        self.assertEqual((went, self.p.on, self.p.mode), ([], True, "video"))
        self.p.words = self.m.WARN  # but they are "any button"
        self.p.until["message"] = time.monotonic() + 9
        press("r2")
        self.assertEqual((went, self.p.words), ([], ""))
        press("start")              # OPTIONS still leaves the full screen, and there they switch tabs
        self.assertFalse(self.win.full)
        press("l2")
        press("r2")
        self.assertEqual(went, [-1, 1])
        self.win.toggle_full()
        self.p.switch_off()
        press("r2")                 # nothing on: they get you around, full screen or not
        self.assertEqual(went, [-1, 1, 1])

    def test_it_goes_on(self):
        p, mpv = self.p, self.on()
        row, i = p.now
        p._heard("over", p._playing)
        self.plays()
        self.assertEqual((p.now[1], mpv.files[-1]), (i + 1, (row[i + 1][2]["file"], 0.0)))
        for _ in range(tv.TRIES):                        # one bad file isn't the end. A few in a row is
            self.assertNotEqual(p.mode, "blue")
            p._heard("bad", p._playing)
            T.until(lambda: p._playing or p.mode == "blue")
        self.assertEqual(p.mode, "blue")

    def test_no_signal_and_back(self):
        p = self.p
        self.bad = {e["id"] for s in self.lib["shows"] for e in s["episodes"]}
        p.remote("open")
        self.assertTrue(T.until(lambda: p.mode == "blue"))
        self.assertIn("nothing on", p.wrong)
        p.compose()
        self.bad, p._again = set(), 0
        p._second()
        self.plays()

    def test_time(self):
        p = self.p
        self.on()
        p.pressed = time.monotonic() - tv.AWAKE + 30
        p._second()
        self.assertTrue(p.on and p.words == self.m.WARN)
        p.remote("up")                                   # that only says you're there
        self.assertEqual((p.n, "message" in p.until), (4, False))
        p.pressed = time.monotonic() - tv.AWAKE - 1
        p._second()
        self.assertFalse(p.on)

    def test_full_screen(self):
        p = self.p
        self.on()
        self.win.toggle_full()
        p.rearrange()
        self.win.full_bar.set_visible.assert_called_with(False)
        self.assertTrue(p._form().bare)
        p.remote("back")                                 # first out of the full screen, and it stays on
        p.rearrange()
        self.win.bottom.set_visible.assert_called_with(True)
        self.assertEqual((self.win.full, p.on, p.words.startswith("PRESS")), (False, True, False))

    def test_keyboard(self):
        p = self.p
        def key(name, state=0):
            return p.key(types.SimpleNamespace(keyval=Gdk.keyval_from_name(name), state=Gdk.ModifierType(state)))
        self.assertFalse(key("m") or key("Up"))
        self.assertTrue(key("Return"))
        self.plays()
        self.assertFalse(key("k", Gdk.ModifierType.CONTROL_MASK))  # the search box
        key("1")
        key("1")
        self.assertTrue(T.until(lambda: p.n == 11))
        key("m")
        self.assertIn(("mute", "yes"), p.player.did)

    def test_without_the_library(self):
        with mock.patch.object(mpvlib, "Player", side_effect=OSError("no")):
            self.p.remote("open")
        self.assertIn("libmpv2", self.p.wrong)
        self.p.compose()
        self.assertTrue(self.p.remote("up") and self.p.on)
        self.p.switch_off()


class Drawing(unittest.TestCase):
    def test_any_size(self):
        for w, h, bare in ((420, 300, False), (1920, 1000, False), (1920, 1080, True), (700, 1200, True)):
            s = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
            shape = tube.Shape(w, h, bare)
            tube.draw_set(cairo.Context(s), shape)
            tube.lights(cairo.Context(s), shape, True, "12:45")
            x, y, tw, th = shape.tube
            self.assertTrue(x >= 0 and y >= 0 and x + tw <= w + 1 and y + th <= h + 1 and abs(tw / th - 4 / 3) < 0.01)
            for k, (a, b, kw, kh) in shape.keys.items():
                self.assertEqual(shape.key_at(a + kw / 2, b + kh / 2), k)

    def test_long_names_fit(self):
        cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, 640, 480))
        tube.font(cr, 24)
        text = tube.fit(cr, "Aqua Teen Hunger Force Colon Movie Film for Theaters", 200)
        self.assertTrue(text.endswith("…") and cr.text_extents(text).x_advance <= 200)
        self.assertEqual(tube.fit(cr, "Hi", 200), "Hi")

    def test_the_guide_over_the_morning(self):
        with mock.patch.object(tv, "_day", lambda lib, t: tv.plan(lib, *tv.day_of(t))):
            end = tv.day_of(V.NOON)[2]
            for _n, _name, some in tv.listing(V.library(), end - 1800, end + 3600, end - 1800):
                self.assertTrue(all(a[1] <= b[0] + 0.001 for a, b in zip(some, some[1:])))
                self.assertTrue(some[0][0] <= end - 1800 and some[-1][1] >= end + 3600)


class Subtitles(unittest.TestCase):
    def pick(self, *tracks):
        some = [{"type": "video", "id": 1}] + [dict(type="sub", id=i + 1, **t) for i, t in enumerate(tracks)]
        return mpvlib.subtitles(some, "/tv/Show/Show S01E01.mkv")

    def test_which_ones(self):
        file = "/tv/Show/Show S01E01"
        for right, tracks in ((None, []), (1, [{}]), (1, [{"lang": "und"}]), (None, [{"lang": "spa", "default": True}]),
                              (2, [{"lang": "spa", "default": True}, {"lang": "eng"}]), (2, [{}, {"lang": "en-US"}]),
                              (2, [{"lang": "eng", "forced": True, "default": True}, {"lang": "eng"}]), (1, [{"lang": "eng", "forced": True}]),
                              (2, [{"lang": "eng", "title": "Signs & Songs", "default": True}, {"lang": "eng", "title": "Dialogue"}]),
                              (2, [{"lang": "eng", "title": "English SDH"}, {"lang": "eng"}]), (1, [{"lang": "eng", "title": "SDH"}]),
                              (1, [{"external": True, "external-filename": file + ".English.srt"}]),
                              (None, [{"external": True, "external-filename": file + "0.srt"}])):  # episode 10
            self.assertEqual(self.pick(*tracks), right, tracks)


@unittest.skipUnless(mpvlib.lib(), "needs libmpv")
class RealMpv(unittest.TestCase):
    def test_pictures_and_news(self):
        got, news = [], []
        p = mpvlib.Player(64, 48, lambda: got.append(1), lambda *a: news.append(a), ao="null")
        try:
            a, b = p.play("/nowhere/x.mkv"), None
            T_end = time.time() + 10
            while not news and time.time() < T_end:
                time.sleep(0.02)
            b = p.play("av://lavfi:testsrc=size=64x48:duration=1")
            while ("over", b) not in news and time.time() < T_end:
                time.sleep(0.02)
            px = bytearray(64 * 48 * 4)
            p.take(px)
        finally:
            p.close()
        self.assertEqual(news, [("bad", a), ("playing", b), ("over", b)])
        self.assertTrue(got and any(px))
        p.play("x")  # after it's closed: nothing, and no crash


if __name__ == "__main__":
    unittest.main()
