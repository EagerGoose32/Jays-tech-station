"""python3 -m unittest discover tests   (shuffling your own way: which songs, in what order, and the window with the options. That one
needs a screen; skipped without one)"""
import os
import random
import sys
import tempfile
import unittest
from collections import Counter
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import test_home_window as T  # noqa: E402

import mix  # noqa: E402
import ratings  # noqa: E402
import sysutil as su  # noqa: E402


class Mix(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.top, self.store = os.path.join(t.name, "Music"), {}
        for obj, name, new in ((su, "FAKE", None), (su, "CONF_DIR", os.path.join(t.name, "conf")), (ratings, "_known", None),
                               (su, "conf_get", lambda k, d=None: self.store.get(k, d)), (su, "conf_set", self.store.__setitem__)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.songs = [self.put(f"{who}/{album}/{n}.flac") for who in "ABC" for album in ("One", "Two") for n in range(1, 5)]
        self.loose = self.put("D/single.mp3")
        self.put("A/One/cover.jpg")
        self.put(".Trash/x.mp3")
        random.seed(7)

    def put(self, path):
        path = os.path.join(self.top, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").close()
        return path

    def rate(self, path, **what):
        ratings.put({"title": path, "artist": "", "album": "", "file": path}, **what)

    def make(self, **how):
        return mix.make(self.top, {**mix.DEFAULTS, **how})

    def who(self, songs):
        return [mix.by(s, self.top) for s in songs]

    def test_all_of_it_once(self):
        self.assertEqual(sorted(self.make()), sorted(self.songs + [self.loose]))
        self.assertEqual(len(self.make(count=5)), 5)

    def test_never_the_same_one_twice_in_a_row(self):
        for _ in range(50):
            who = self.who(self.make())
            self.assertFalse([a for a, b in zip(who, who[1:]) if a == b], who)
        self.assertEqual(len(mix.apart(["a1", "a2", "a3", "b1"], lambda s: s[0])), 4)  # can't be helped, but nothing gets lost

    def test_loved_and_stars(self):
        a, b, c = self.songs[0], self.songs[5], self.songs[9]
        self.rate(a, love=True)
        self.rate(b, stars=4)
        self.rate(c, stars=2)
        self.rate("/gone/x.flac", love=True, stars=5)
        self.assertEqual(self.make(**{"from": "loved"}), [a])
        self.assertEqual(self.make(**{"from": "stars", "stars": 3}), [b])
        self.assertEqual(set(self.make(**{"from": "stars", "stars": 2})), {b, c})

    def test_favorites_more_often_and_one_star_never(self):
        a, b = self.songs[0], self.songs[5]
        self.rate(a, love=True, stars=5)
        self.rate(b, stars=1)
        got = Counter(s for _ in range(200) for s in self.make(count=5, spread=False))
        self.assertGreater(got[a], 2 * got[self.songs[9]])
        self.assertEqual(got[b], 0)
        self.assertIn(b, self.make(skip=False))
        self.rate(b, love=True)  # one star, and a heart: you mean it
        self.assertIn(b, self.make())

    def test_whole_albums(self):
        got = self.make(**{"from": "albums", "count": 6})
        self.assertEqual([os.path.basename(s) for s in got], ["1.flac", "2.flac", "3.flac", "4.flac"] * 2)
        self.assertNotEqual(*self.who([got[0], got[4]]))

    def test_options_that_make_no_sense(self):
        self.store["shuffle"] = {"from": "mars", "stars": 99, "count": True, "favor": 1, "spread": False}
        self.assertEqual(mix.options(), {**mix.DEFAULTS, "stars": 5, "spread": False})
        self.store["shuffle"] = "?"
        self.assertEqual(mix.options(), mix.DEFAULTS)

    @unittest.skipUnless(T.SCREEN, "needs a screen")
    def test_the_window(self):
        from pages.shufflebox import ShuffleOptions
        o = ShuffleOptions(None)
        self.addCleanup(o.d.destroy)
        rows = lambda: (o.least.get_visible(), o.often.get_visible(), o.never.get_visible())  # noqa: E731
        self.assertEqual(rows(), (False, True, True))
        o.source.set_active_id("stars")
        self.assertEqual(rows(), (True, True, False))
        o.stars.set_value(4)
        o.count.set_value(80)
        o.spread.set_active(False)
        self.assertEqual(mix.options(), {**mix.DEFAULTS, "from": "stars", "stars": 4, "count": 80, "spread": False})
        o.source.set_active_id("albums")
        self.assertEqual(rows(), (False, False, False))


if __name__ == "__main__":
    unittest.main()
