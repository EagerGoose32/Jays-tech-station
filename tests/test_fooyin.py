"""python3 -m unittest discover tests   (the play modes Fooyin doesn't tell anyone about. The order of things here is what the real
0.16.2 does)"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import albums as al  # noqa: E402
import fooyin as fy  # noqa: E402
import players as pl  # noqa: E402
import sysutil as su  # noqa: E402

NAME = "org.mpris.MediaPlayer2.fooyin"


class Modes(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.top, self.ran, self.works = t.name, [], True
        for obj, name, new in ((su, "HOME", t.name), (su, "conf_get", lambda _k, d=None: d), (fy, "_mode", 0), (fy, "_since", 0.0), (fy, "_unsure", False),
                               (fy, "_quiet", 0.0), (fy, "_owner", None), (fy, "_able", True), (fy, "command", lambda: ["fooyin"]), (su, "run", self.run_)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)

    def run_(self, cmd, **_kw):
        self.ran.append(cmd[1:])
        return (0 if self.works else 1), "fooyin 0.16.2", ""

    def write(self, mode, when=None):
        path = fy.files()[0]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(f"[Other]\nPlayMode=1\n\n[Player]\nX=1\nPlayMode={mode}\n\n[Z]\nPlayMode=4\n")
        os.utime(path, (when or time.time() + 1,) * 2)

    def see(self, shuffle, loop="None"):
        p = fy.complete({"shuffle": shuffle, "loop": loop, "loops": pl.LOOPS, "kind": "", "unsure": False}, ":1.5")
        return p["kind"], p["loop"], p["unsure"]

    def tell(self, shuffle, loop="None"):
        """It changed: its message, and then we look."""
        fy.heard(":1.5", {"Shuffle": shuffle, "LoopStatus": loop})
        return self.see(shuffle, loop)

    def test_who(self):
        self.assertTrue(fy.mine(NAME) and fy.mine(NAME + ".instance2"))
        self.assertFalse(fy.mine("org.mpris.MediaPlayer2.vlc"))

    def test_what_it_tells(self):
        self.assertEqual([self.see(False), self.see(True), self.see(False, "Playlist"), self.see(False, "Track")],
                         [("", "None", False), ("tracks", "None", False), ("", "Playlist", False), ("", "Track", False)])

    def test_what_is_only_in_its_file(self):
        self.write(32 | 2)
        self.assertEqual(self.see(False), ("random", "Album", False))
        self.assertEqual(self.see(True, "Track"), ("tracks", "Track", False))  # what it tells wins
        self.write(8 | 1, time.time() + 2)
        self.assertEqual(self.see(True, "Playlist"), ("albums", "Playlist", False))

    def test_a_change_you_cant_see(self):
        self.assertEqual(self.see(False), ("", "None", False))
        self.assertEqual(self.tell(False), ("random", "None", False))
        self.assertEqual(self.tell(False), ("", "None", False))
        self.assertEqual(self.tell(True), ("tracks", "None", False))
        self.assertEqual(self.tell(True), ("albums", "None", False))
        self.assertEqual(self.tell(True, "Playlist"), ("albums", "Playlist", False))

    def test_off_or_random(self):
        """From shuffle to off, or to Random? It says the same. Its file tells, later."""
        self.see(True)
        self.assertEqual(self.tell(False), ("", "None", True))
        self.assertEqual(self.tell(False), ("", "None", True))  # still no idea
        self.write(32)
        self.assertEqual(self.see(False), ("random", "None", False))

    def test_an_old_file_doesnt_count(self):
        self.write(32, time.time() - 60)
        self.assertEqual(self.see(False)[0], "random")
        self.assertEqual(self.tell(False)[0], "")
        self.assertEqual(self.see(False)[0], "")

    def test_another_program_says_something(self):
        self.see(False)
        fy.heard(":1.9", {"Shuffle": False, "LoopStatus": "None"})
        self.assertEqual(self.see(False)[0], "")

    def test_our_own_buttons(self):
        with mock.patch.object(pl, "call", side_effect=AssertionError("not over the bus")):
            pl.shuffle(NAME, True)
            self.assertEqual(self.see(True)[0], "tracks")
            with mock.patch.object(su, "conf_get", lambda _k, d=None: "random"):
                pl.shuffle(NAME, True)
            fy.heard(":1.5", {"Shuffle": False, "LoopStatus": "None"})  # its answer to that
            self.assertEqual(self.see(False), ("random", "None", False))
            pl.loop(NAME, "Album")
            self.assertEqual(self.see(False), ("random", "Album", False))
            pl.shuffle(NAME, False)
            self.assertEqual(self.see(False), ("", "Album", False))
        self.assertEqual(self.ran, [["--shuffle", "tracks"], ["--shuffle", "random"], ["--repeat", "album"], ["--shuffle", "off"]])

    def test_when_it_wont(self):
        self.works, asked = False, []
        with mock.patch.object(pl, "call", lambda *a: asked.append(a[3].unpack()[1])):
            pl.shuffle(NAME, True)  # then the usual way
        self.assertEqual((asked, self.see(False)), (["Shuffle"], ("", "None", False)))

    def test_an_older_one(self):
        with mock.patch.object(fy, "_able", None), mock.patch.object(su, "run", lambda *_a, **_k: (0, "fooyin 0.9.2", "")):
            self.assertFalse(fy.modern() or fy.choose(kind="random"))
            self.assertEqual(fy.complete({"shuffle": True, "loop": "None", "loops": pl.LOOPS}, ":1.5")["loops"], pl.LOOPS)

    def test_it_gets_a_list(self):
        """It sorts loose files by name, so a shuffle played from A to Z."""
        with mock.patch.object(al.GLib, "get_user_cache_dir", lambda: self.top):
            path = al.as_list(["/m/b  2.flac", "/m/a.flac", "/m/bad\nname.flac", "/m/\udcff.flac"])
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "#EXTM3U\n/m/b  2.flac\n/m/a.flac\n")


if __name__ == "__main__":
    unittest.main()
