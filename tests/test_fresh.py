"""python3 -m unittest discover tests   (keeping Kodi's library in step with the drive: real folders and a real little library, and a pretend
Kodi that does what it's told)"""
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import psutil  # noqa: E402
import test_kodi as K  # noqa: E402
import test_tv as V  # noqa: E402

import fresh  # noqa: E402
import kodi  # noqa: E402
import privacy  # noqa: E402
import sysutil as su  # noqa: E402
import tv  # noqa: E402

EP = "<episodedetails><title>{}</title><season>{}</season><episode>{}</episode><plot>{}</plot></episodedetails>"


def put(path, text="x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top, True)
        self.conf = {}
        for obj, name, new in ((su, "HOME", self.top), (su, "conf_get", lambda k, d=None: self.conf.get(k, d)), (su, "conf_set", self.conf.__setitem__),
                               (kodi, "homes", lambda: [(self.top + "/kodi", ["kodi"])])):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)


class Drive(Base):
    def test_what_is_on_it(self):
        d = self.top + "/tv"
        put(d + "/Hill/S1/a.MKV"), put(d + "/Hill/S1/a.nfo"), put(d + "/Hill/S1/a.srt"), put(d + "/.Trash/x.mkv"), put(d + "/Hill/b.mkv.part")
        os.symlink(d, d + "/Hill/round")   # a folder that leads back to itself
        os.symlink("/nowhere", d + "/dead.mkv")
        self.assertEqual(sorted(fresh.files(d)), ["Hill/S1/a.MKV", "Hill/S1/a.nfo", "dead.mkv"])
        self.assertFalse(fresh.missing(d + "/dead.mkv", d))  # the drive that link goes to isn't there. The link is
        with self.assertRaises(OSError):
            fresh.files(self.top + "/none")

    def test_half_a_list_is_no_list(self):
        put(self.top + "/tv/a/1.mkv"), put(self.top + "/tv/b/2.mkv")
        real = os.scandir
        with mock.patch.object(fresh.os, "scandir", lambda p: (_ for _ in ()).throw(OSError(5, "I/O error")) if p.endswith("/b") else real(p)), self.assertRaises(OSError):
            fresh.files(self.top + "/tv")

    def test_a_folder_that_is_not_yours(self):
        put(self.top + "/tv/a/1.mkv"), put(self.top + "/tv/lost+found/2.mkv")
        real, blind = os.scandir, []
        with mock.patch.object(fresh.os, "scandir", lambda p: (_ for _ in ()).throw(PermissionError(13, "no")) if p.endswith("found") else real(p)):
            self.assertEqual(list(fresh.files(self.top + "/tv", blind=blind)), ["a/1.mkv"])
        self.assertEqual(blind, ["lost+found"])

    def test_compare(self):
        was = {"a.mkv": [1, 1], "b.mkv": [1, 1], "a.nfo": [1, 1], "b.nfo": [1, 1], "c.nfo": [1, 1]}
        now = {"a.mkv": [9, 9], "d.mkv": [1, 1], "a.nfo": [1, 2], "b.nfo": [1, 1], "d.nfo": [1, 1]}
        self.assertEqual(fresh.compare(was, now), ({"d.mkv"}, {"b.mkv"}, {"a.nfo", "d.nfo"}))

    def test_replaced(self):
        was = {"a.mkv": [10, 1], "b.mkv": [10, 1], "c.mkv": [0, 0], "d.mkv": [10, 1], "a.nfo": [1, 1], "f.mkv": [10, 1]}
        now = {"a.mkv": [20, 1], "b.mkv": [10, 9], "c.mkv": [10, 1], "d.mkv": [0, 0], "a.nfo": [2, 1], "e.mkv": [10, 1]}
        self.assertEqual(fresh.replaced(was, now), {"a.mkv"})  # not by its date, and not a link to a drive that comes and goes

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
    def test_how_long(self):
        f = self.top + "/-odd, name.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=32x32:d=7", f], check=True)
        self.assertEqual(round(fresh.how_long(f)), 7)
        self.assertEqual((fresh.how_long(put(self.top + "/x.mkv")), fresh.how_long("/none.mkv")), (0, 0))

    def test_really_gone(self):
        d = self.top + "/tv"
        put(d + "/a.mkv")
        self.assertFalse(fresh.missing(d + "/a.mkv", d))
        self.assertTrue(fresh.missing(d + "/b.mkv", d))
        os.remove(d + "/a.mkv")
        self.assertFalse(fresh.missing(d + "/b.mkv", d))    # nothing there at all: an unplugged drive leaves its folder behind
        self.assertFalse(fresh.missing(self.top + "/none/b.mkv", self.top + "/none"))
        put(d + "/a.mkv")
        with mock.patch.object(fresh.os, "lstat", side_effect=OSError(5, "I/O error")):
            self.assertFalse(fresh.missing(d + "/b.mkv", d))

    def test_it_hears_changes(self):
        ears = fresh.Ears()
        ears.on(self.top)
        self.assertFalse(ears.wait(0))
        put(self.top + "/new.mkv")
        self.assertTrue(ears.wait(2))
        self.assertFalse(ears.wait(0))
        ears.poke()
        t = time.monotonic()
        self.assertFalse(ears.wait(5))  # awake, but nothing changed
        self.assertLess(time.monotonic() - t, 2)


class Notes(Base):
    def read(self, text):
        return fresh.read_note(put(self.top + "/x.nfo", text))

    def test_reading(self):
        self.assertEqual(self.read("\ufeff<?xml version='1.0'?>\n<movie><title>Alien</title><plot>One &amp; two</plot><genre>Horror / Sci-Fi</genre><genre>Horror</genre></movie>\nhttps://x.example/1"),
                         [("movie", {"title": "Alien", "plot": "One & two", "genre": ["Horror", "Sci-Fi"]}, None, None)])
        self.assertEqual([(w["title"], s, e) for _k, w, s, e in self.read(EP.format("A", 1, 1, "x") + EP.format("B", 1, 2, "y"))], [("A", 1, 1), ("B", 1, 2)])
        self.assertEqual(self.read("  ░▒▓ RELEASED BY SOMEBODY ▓▒░ "), [])      # the other kind of .nfo
        self.assertEqual(self.read("https://www.themoviedb.org/movie/348"), [])

    def test_damaged(self):
        for text in ("<movie><title>Al", "<movie><title>A</movie>"):
            with self.assertRaises(ValueError):
                self.read(text)
        self.assertEqual(self.read('<!DOCTYPE x [<!ENTITY a "aaaa">]><movie><title>A</title></movie>'), [("movie", {"title": "A"}, None, None)])

    def test_who_it_is_about(self):
        f = {"about": "", "extra": False}
        movies = [{"kind": "movie", "id": 1, "file": "/m/A/A.mkv", **f}, {"kind": "movie", "id": 2, "file": "/m/B.mkv", **f}, {"kind": "movie", "id": 3, "file": "/m/C.mkv", **f}]
        shows = [{"kind": "show", "id": i, "episodes": [{"kind": "episode", "id": i * 10, "file": f"/tv/{i}/S1/e.mkv"}]} for i in (1, 2)]
        def who(path):
            return [(t["kind"], t["id"]) for t in fresh.about_whom(path, movies, shows)]
        self.assertEqual([who(p) for p in ("/m/A/movie.nfo", "/m/movie.nfo", "/m/B.nfo", "/tv/2/tvshow.nfo", "/tv/tvshow.nfo", "/tv/1/S1/e.nfo", "/m/Z.nfo")],
                         [[("movie", 1)], [], [("movie", 2)], [("show", 2)], [], [("episode", 10)], []])


class Words(Base):
    def test_news(self):
        shows = [{"id": 1, "title": "Hill"}, {"id": 2, "title": "Toon"}]
        def e(show, n):
            return {"kind": "episode", "show": show, "season": 1, "episode": n}
        self.assertEqual(fresh.news([], shows), "")
        self.assertEqual(fresh.news([e(1, 4), {"kind": "movie", "title": "Alien"}], shows, 1), "New in your library: Hill S1 E4 and Alien. 1 description updated.")
        self.assertEqual(fresh.news([e(2, 1), e(2, 2)], shows, 0, 2), "New in your library: 2 episodes of Toon. 2 deleted ones taken off.")
        self.assertIn("A, B, C and 2 more", fresh.news([{"kind": "movie", "title": x} for x in "ABCDE"], shows))


    def test_puzzled(self):
        self.assertEqual(fresh.puzzled([], {}), "")
        said = fresh.puzzled(["/a/b.mkv", "/a/a.mkv", "/a/c.mkv"], {"/a/c.mkv": 1})
        self.assertIn("with c.mkv. It tries again in 10 minutes. Kodi couldn't tell what this is: a.mkv and 1 more. A name like Show S01E03", said)


class Pretend(fresh.Keeper):
    """With a Kodi that changes the little library the way the real one does."""

    def __init__(self, test):
        self.test, self.did, self.told = test, [], []
        super().__init__(lambda *a: self.told.append(a))

    @contextmanager
    def _kodi(self, online):
        self.did.append(("open", online))
        self._ours = self._port = None
        yield

    def _room(self):
        pass

    def _scan(self):
        self.did.append("scan")
        self.test.scan()

    def _ask(self, method, wait=20, **params):
        self.did.append((method.split(".")[1], params))


class Keeping(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(fresh, "STILL", 0.01)
        p.start()
        self.addCleanup(p.stop)
        self.d = self.top + "/drive"
        self.films, self.eps = [], []
        for n in (1, 2, 3):
            self.eps.append((10 + n, "Hill", 1, n, f"Part {n}", put(f"{self.d}/Hill/S1/{n}.mkv"), None, "", 0, 0))
        self.films.append((1, "Alien", 1979, "8", put(self.d + "/Alien.mkv"), None, "2026-12-01", 600, 6000))
        self.scan()
        self.k = Pretend(self)
        with mock.patch.object(tv, "welcome", lambda *_a: ([], {})):
            self.look()
        self.k.did.clear(), self.k.told.clear()

    def scan(self):
        shutil.rmtree(self.top + "/kodi", True)
        K.library(self.top + "/kodi", self.films, self.eps)
        with sqlite3.connect(kodi.where()[2]) as c:
            c.executemany("INSERT INTO path VALUES (?,?,?)", [(self.d + "/", "tvshows", None), (self.d + "/Hill/", "tvshows", 0), ("smb://nas/", "movies", 0), ("/off/", "movies", 1), ("/x/", None, 0)])

    def look(self):
        self.k._update([self.d])
        did = list(self.k.did)
        self.k.did.clear()
        return did

    def test_the_folders_kodi_looks_in(self):
        self.assertEqual(kodi.folders(), [self.d])

    def test_nothing_changed(self):
        self.assertEqual(self.look(), [])
        put(self.d + "/Hill/S1/1.srt")
        self.assertEqual(self.look(), [])
        self.assertEqual(self.k.told, [])

    def test_the_first_time_is_a_scan_and_nothing_goes(self):
        os.remove(fresh._place())
        os.remove(self.d + "/Alien.mkv")  # (gone before we ever looked: not ours to take off)
        self.assertEqual(self.look(), [("open", True), "scan"])

    def test_a_new_one(self):
        self.eps.append((20, "Hill", 1, 4, "Part 4", put(self.d + "/Hill/S1/4.mkv"), None, "", 0, 0))
        self.assertEqual(self.look(), [("open", True), "scan"])
        said, ids, placed, _moves = self.k.told[0]
        self.assertEqual((said, ids), ("New in your library: Hill S1 E4.", {}))
        self.assertEqual(tv.new_ones(), {("episode", 20)})
        self.assertEqual(privacy.LOG[-1]["service"], "library")

    def test_a_description(self):
        put(self.d + "/Hill/S1/2.nfo", EP.format("Two", 1, 2, "New words"))
        self.assertEqual(self.look(), [("open", False), ("SetEpisodeDetails", {"episodeid": 12, "title": "Two", "plot": "New words"})])  # doesn't need the internet
        self.assertEqual(self.k.told[0][0], "1 description updated.")
        self.assertEqual(self.look(), [])
        put(self.d + "/Hill/S1/1.nfo", EP.format("Part 1", 1, 1, "In Part 1: things"))  # it says that already: no Kodi needed
        self.assertEqual(self.look(), [])

    def test_a_damaged_one_changes_nothing_and_gets_another_chance(self):
        f = put(self.d + "/Hill/S1/2.nfo", "<episodedetails><title>Tw")
        self.assertEqual(self.look(), [])
        s = os.stat(f)
        put(f, EP.format("Two", 1, 2, "New words"))
        os.utime(f, (s.st_atime, s.st_mtime))
        self.assertEqual(len(self.look()), 2)

    def test_another_name_keeps_your_place(self):
        new = self.d + "/Alien (1979).mkv"
        os.rename(self.d + "/Alien.mkv", new)
        self.films.append((2, "Alien", 1979, "8", new, None, "", 0, 0))
        self.assertEqual(self.look(), [("open", True), "scan", ("SetMovieDetails", {"movieid": 2, "playcount": 0, "lastplayed": "2026-12-01", "resume": {"position": 600, "total": 6000}}),
                                       ("RemoveMovie", {"movieid": 1})])
        self.assertEqual(self.k.told[0][:2], ("", {("movie", 1): ("movie", 2)}))

    def test_another_name_that_kodi_does_not_know(self):
        """The site is down, or it's an odd name. It isn't deleted, so it stays, with your place in it."""
        os.rename(self.d + "/Hill/S1/3.mkv", self.d + "/Hill/S1/zzz.mkv")
        for _ in range(fresh.CHANCES + 1):
            did = self.look()
            self.assertFalse([x for x in did if x[0].startswith("Remove")], did)
        self.assertEqual(did, [])  # and it doesn't ask for ever
        put(self.d + "/Hill/S1/4.mkv", "another")
        self.eps.append((20, "Hill", 1, 4, "Part 4", self.d + "/Hill/S1/4.mkv", None, "", 0, 0))
        self.assertEqual(self.look(), [("open", True), "scan"])

    def test_kodi_gets_another_chance(self):
        put(self.d + "/Hill/S1/4.mkv")
        self.assertEqual(self.look(), [("open", True), "scan", "scan"])  # it was interrupted, say
        self.assertTrue(self.k._again_at)
        self.eps.append((20, "Hill", 1, 4, "Part 4", self.d + "/Hill/S1/4.mkv", None, "", 0, 0))
        self.look()
        self.assertEqual(self.k.told[-1][0], "New in your library: Hill S1 E4.")
        self.assertEqual((self.k._again_at, self.look()), (None, []))

    def test_another_copy_with_the_same_name(self):
        """Kodi isn't needed for it. The TV goes by the new length, and you only hear about it if that's another one."""
        f = self.d + "/Alien.mkv"
        long = lambda: next(m["long"] for m in kodi.read()["movies"])  # noqa: E731
        self.assertEqual(long(), 6000)
        put(f, "another one")
        with mock.patch.object(fresh, "how_long", lambda _p: 7200.04):
            self.assertEqual(self.look(), [])
        self.assertEqual((self.k.told[0][0], self.k.found, long()), ("1 video replaced.", "1 video replaced.", 7200))
        self.k.told.clear()
        put(f, "with subtitles inside")
        with mock.patch.object(fresh, "how_long", lambda _p: 7201):
            self.look()
        self.assertEqual((self.k.told, self.k.found, long()), ([], "1 video replaced.", 7201))
        put(f, "and it's gone while we look at it")
        with mock.patch.object(fresh, "how_long", lambda _p: os.path.exists(f) and os.rename(f, f + "~") or 0):
            self.look()
        os.rename(f + "~", f)
        self.assertEqual(self.k.found, "")
        with mock.patch.object(fresh, "how_long", lambda _p: 50):
            self.look()
        self.assertEqual((self.k.found, long()), ("1 video replaced.", 50))
        self.assertEqual((self.look(), self.k.found), ([], ""))
        os.remove(f)
        self.look()
        self.assertEqual(kodi.lengths(), {})

    def test_what_it_says(self):
        put(self.d + "/Hill/S1/zzz.mkv")
        self.look()
        self.assertIn("zzz.mkv. It tries again in 10 minutes", self.k.found)
        for _ in range(fresh.CHANCES - 1):
            self.look()
        self.assertIn("couldn't tell what this is: zzz.mkv", self.k.found)
        with mock.patch.object(kodi, "installed", lambda: ["kodi"]):
            self.k.at = time.mktime((2026, 12, 29, 15, 42, 0, 0, 0, -1))
            self.conf["weather_unit"] = "f"
            self.assertTrue(self.k.status().startswith("Up to date, 3:42 PM. Kodi couldn't"), self.k.status())
            self.look()
            self.conf["weather_unit"] = "c"
            self.assertEqual(self.k.status(), "Up to date, 15:42. Nothing new.")
            self.k.look()
            self.assertEqual((self.k.looking(), self.k.status()), (True, "Looking at your drive…"))

    def test_kodi_was_quicker(self):
        self.eps.append((20, "Hill", 1, 4, "Part 4", put(self.d + "/Hill/S1/4.mkv"), None, "", 0, 0))
        self.scan()
        self.look()
        self.assertEqual((self.k.told[0][0], tv.new_ones()), ("New in your library: Hill S1 E4.", {("episode", 20)}))

    def test_the_drive_goes_while_kodi_looks(self):
        put(self.d + "/Hill/S1/4.mkv")
        kodis = self.k._scan
        self.k._scan = lambda: (kodis(), setattr(self.k, "_drives", dict))
        with self.assertRaises(OSError):
            self.look()
        self.k._scan = kodis
        del self.k._drives
        self.k.did.clear()
        self.assertEqual(self.look()[1:], ["scan", "scan"])  # nothing was written down as seen

    def test_two_copies_and_the_newest_place(self):
        other = put(self.d + "/old/Alien.avi")
        self.films.append((2, "Alien", 1979, "8", other, 2, "2025-01-01", 20, 6000))
        self.look()
        os.remove(self.d + "/Alien.mkv")
        self.assertIn(("SetMovieDetails", {"movieid": 2, "playcount": 2, "lastplayed": "2026-12-01", "resume": {"position": 600, "total": 6000}}), self.look())

    def test_a_scan_of_its_own_is_left_alone(self):
        k = fresh.Keeper(lambda *_a: None)
        with mock.patch.object(k, "_ask", lambda *_a, **_k: {"Library.IsScanningVideo": True}, create=True), self.assertRaisesRegex(fresh.Later, "itself"):
            k._scan_once()

    def test_kodi_that_just_started(self):
        """It answers, but with nothing."""
        k, said = Pretend(self), [None, None, {"Library.IsScanningVideo": True}]
        with mock.patch.object(fresh.time, "sleep"), mock.patch.object(k, "_ask", lambda *_a, **_k: said.pop(0), create=True):
            self.assertTrue(k._scanning())
        with mock.patch.object(kodi, "START_UP", 0.01), mock.patch.object(k, "_ask", lambda *_a, **_k: None, create=True), self.assertRaises(kodi.Trouble):
            k._scanning()

    def test_kodi_that_keeps_closing(self):
        k = fresh.Keeper(lambda *_a: None)
        k._update = mock.Mock(side_effect=OSError("Kodi closed"))
        k._ready = lambda *_a: None
        self.assertEqual([k._go([self.d]) for _ in range(fresh.CHANCES)], [False] * (fresh.CHANCES - 1) + [True])

    def test_deleted(self):
        os.remove(self.d + "/Hill/S1/3.mkv")
        self.assertEqual(self.look()[2:], [("RemoveEpisode", {"episodeid": 13})])
        self.assertEqual(self.k.told[0][0], "1 deleted one taken off.")

    def test_a_drive_that_is_not_there(self):
        shutil.rmtree(self.d)
        os.mkdir(self.d)  # what's left when you pull it out
        self.assertEqual(self.look(), [])
        shutil.rmtree(self.d)
        self.assertEqual(self.look(), [])

    def test_too_many_at_once(self):
        with mock.patch.object(fresh, "FEW", 1):
            for n in (1, 2, 3):
                os.remove(f"{self.d}/Hill/S1/{n}.mkv")
            self.assertEqual(self.look(), [("open", False), "scan"])
        self.assertIn("to be safe", self.k.told[0][0])

    def test_not_now(self):
        k = fresh.Keeper(lambda *_a: None, lambda: True)
        with mock.patch.object(kodi, "running", lambda *_a: False), self.assertRaisesRegex(fresh.Later, "movie"):
            k._ready()
        k.busy = lambda: False
        self.conf["net_mode"] = "off"
        with self.assertRaisesRegex(fresh.Later, "never go online"):
            k._ready(online=True)
        with mock.patch.object(kodi, "running", lambda *_a: True), mock.patch.object(kodi, "awake", lambda *_a: True), \
                mock.patch.object(kodi, "ask", lambda *_a, **_k: [{"playerid": 1}]), self.assertRaisesRegex(fresh.Later, "playing"):
            k._ready()
        self.conf["net_mode"] = "normal"

    def test_a_scan_that_crashed_is_done_again(self):
        log = put(self.top + "/temp/kodi.log", "")
        k, n = fresh.Keeper(lambda *_a: None), []
        k._room = lambda: None
        def once():
            n.append(1)
            if len(n) < 3:
                with open(log, "a") as f:
                    f.write("error <general>: VideoInfoScanner: Exception while scanning.\n")
        k._scan_once = once
        with mock.patch.object(fresh.time, "sleep"):
            k._scan()
        self.assertEqual(len(n), 3)

    def test_the_thread(self):
        """It looks by itself, hears a change, and stops when told."""
        busy = threading.Event()
        with mock.patch.multiple(fresh, QUIET=0.1, EVERY=0.2), mock.patch.object(kodi, "running", lambda *_a: False), mock.patch.object(kodi, "drop_keys"), \
                mock.patch.object(kodi, "installed", lambda: ["kodi"]):
            self.k.tell = lambda *_a: busy.set()
            self.k.start()
            end = time.monotonic() + 5
            while not self.k.at and time.monotonic() < end:
                time.sleep(0.02)
            self.assertIn("Up to date", self.k.status())
            put(self.d + "/Hill/S1/2.nfo", EP.format("Two", 1, 2, "New words"))
            self.assertTrue(busy.wait(10))
            self.k.stop()
        self.assertFalse(self.k._thread.is_alive())


class Settings(Base):
    def test_put_back_after_a_crash(self):
        d = self.top + "/kodi"
        K.library(d, [], [])
        def line(on, x="services.webserver"):
            return f'<setting id="{x}">{on}</setting>'
        put(d + "/guisettings.xml", line("false") + line("7", "volume"))
        put(d + "/guisettings.xml.tech-station", line("true") + line("5", "volume"))
        put(d + "/keymaps/tech-station-tv.xml")
        with mock.patch.object(kodi, "running", lambda *_a: True):
            kodi.mend()
        self.assertTrue(os.path.exists(d + "/guisettings.xml.tech-station"))
        with mock.patch.object(kodi, "running", lambda *_a: False):
            kodi.mend()
        with open(d + "/guisettings.xml") as f:
            self.assertEqual(f.read(), line("true") + line("7", "volume"))  # what you changed since stays
        self.assertEqual((os.path.exists(d + "/guisettings.xml.tech-station"), os.listdir(d + "/keymaps")), (False, []))


class Leftover(Base):
    """A hidden Kodi whose Tech Station was stopped halfway, by an update."""

    def pretend(self, folder, boss="sh"):
        """Something that looks like Kodi, and the process that started it."""
        os.makedirs(f"{self.top}/{folder}")
        kid = f"bash -c 'while :; do sleep 0.1; done' kodi.bin --settings={self.top}/{folder}/ours.xml & echo $!; wait"
        p = subprocess.Popen(["bash", "-c", kid, boss], stdout=subprocess.PIPE, text=True, start_new_session=True)
        self.addCleanup(lambda: (os.killpg(p.pid, 9), p.wait(), p.stdout.close()))
        return p, int(p.stdout.readline())

    def test_only_those_go(self):
        alive = lambda pid: psutil.pid_exists(pid) and psutil.Process(pid).status() != "zombie"  # noqa: E731
        _p, left = self.pretend("tech-station-kodi-a")
        _p, busy = self.pretend("tech-station-kodi-b", "/x/techstation.py")   # its Tech Station is still there
        _p, yours = self.pretend("my-kodi")
        kodi.sweep()
        self.assertEqual([alive(x) for x in (left, busy, yours)], [False, True, True])
        self.assertEqual(sorted(x for x in os.listdir(self.top) if "kodi-" in x or x == "my-kodi"), ["my-kodi", "tech-station-kodi-b"])


class OnTv(V.Home):
    def setUp(self):
        super().setUp()
        self.conf = {}
        for name, new in (("conf_get", lambda k, d=None: self.conf.get(k, d)), ("conf_set", self.conf.__setitem__)):
            p = mock.patch.object(su, name, new)
            p.start()
            self.addCleanup(p.stop)

    def row(self, lib, n):
        return next(c for c in tv.guide(lib, V.NOON) if c["id"] == n)

    def test_new_ones_get_on_today(self):
        old = V.library()
        before = self.row(old, 4)
        other = [r[:2] for r in self.row(old, 5)["row"]]
        lib = V.library()
        lib["shows"][1] = V.show(2, "Toon", "animation", 9)  # four more
        new = {("episode", 2000 + n) for n in (6, 7, 8, 9)}
        placed, moves = tv.welcome(lib, new, V.NOON)
        now = self.row(lib, 4)
        i = before["i"]
        ids = [(r[0], r[2]["id"]) for r in now["row"]]
        self.assertEqual(ids[:i + 2], [(r[0], r[2]["id"]) for r in before["row"]][:i + 2])     # what's on, and what's next, stay
        self.assertEqual([x for _a, x in ids[i + 2:i + 5]], [2006, 2007, 2008])                  # three of them, and then it goes on
        self.assertEqual([p[0] for p in placed], [4, 4, 4])
        self.assertEqual(placed[0][1:], ("Toon · S1 E6", ids[i + 2][0]))
        for a, b in zip(now["row"], now["row"][1:]):
            self.assertEqual(a[1], b[0])                                                        # no holes
        a = before["row"][i + 2]
        self.assertEqual(moves[4, "episode", a[2]["id"], a[0]], a[0] + 3 * 1300)
        self.assertEqual([r[:2] for r in self.row(lib, 5)["row"]], other)
        self.assertEqual(tv.welcome(lib, new, V.NOON)[0], [(4, "Toon · S1 E9", ids[i + 2][0])])  # asked again: those three are on already
        self.assertEqual(len(self.row(lib, 4)["row"][-1]), 4)

    def test_mixed_in(self):
        """At any time today if you want that. What's on and what's next stay, there are no holes, and a show's episodes stay in order."""
        self.conf["tv_mix_new"] = True
        spots, first = set(), None
        for many in range(6, 26):
            shutil.rmtree(tv._folder(), True)
            before = self.row(V.library(), 4)
            i, lib = before["i"], V.library()
            lib["shows"][1] = V.show(2, "Toon", "animation", many)
            new = {("episode", 2000 + n) for n in range(6, many + 1)}
            placed, moves = tv.welcome(lib, new, V.NOON)
            now = self.row(lib, 4)["row"]
            key = lambda r: (r[0], r[2]["id"])  # noqa: E731
            self.assertEqual([key(r) for r in now[:i + 2]], [key(r) for r in before["row"][:i + 2]])
            at = [j for j, r in enumerate(now) if r[2]["id"] in range(2006, 2100) and j > i + 1]
            self.assertEqual([now[j][2]["id"] for j in at], [2005 + x for x in range(1, min(3, many - 5) + 1)])
            self.assertEqual([p[2] for p in placed], [now[j][0] for j in at])
            self.assertTrue(all(b - a > 1 for a, b in zip(at, at[1:])))           # not one right after the other
            self.assertTrue(all(a[1] == b[0] for a, b in zip(now, now[1:])))
            self.assertLess(now[-1][0], tv.day_of(V.NOON)[2])
            old = {key(r) for r in now}
            self.assertTrue(all((to, what) in old for (_n, _k, what, _a), to in moves.items()))  # (a reminder finds its show again)
            spots |= set(at)
            first = first or (new, [key(r) for r in now])
        self.assertGreater(len(spots), 8)

    def test_mixed_in_where_it_fits(self):
        """Something for kids doesn't get on between what's for grown-ups, if there's a part of the day for kids."""
        self.conf["tv_mix_new"] = True
        def rated(i, name, many, by):
            return {**V.show(i, name, "animation", many), "rated": by}
        kids = [rated(i, f"Kid{i}", 9, "TV-Y7") for i in (1, 2)]
        late = [rated(i, f"Late{i}", 9, "TV-MA") for i in (3, 4)]
        morning, seen = tv.day_of(V.NOON)[1] + 60, set()
        for many in range(10, 22):
            shutil.rmtree(tv._folder(), True)
            tv.guide(V.library(shows=kids + late, movies=[]), morning)
            lib = V.library(shows=[rated(1, "Kid1", many, "TV-Y7"), kids[1], *late], movies=[])
            placed, _m = tv.welcome(lib, {("episode", 1000 + many)}, morning)
            seen |= {tv.kind_of(4, p[2]) for p in placed if p[0] == 4}
        self.assertTrue(seen and all("for kids" in x for x in seen), seen)

    def test_mixed_in_late_at_night(self):
        """Hardly anything left of the day: it doesn't fall over, and nothing starts after it's over."""
        self.conf["tv_mix_new"] = True
        lib = V.library()
        end = tv.day_of(V.NOON)[2]
        lib["shows"][1] = V.show(2, "Toon", "animation", 9)
        for t in (end - 3000, end - 60):
            placed, _m = tv.welcome(lib, {("episode", 2000 + n) for n in (6, 7, 8, 9)}, t)
            self.assertTrue(all(p[2] < end for p in placed))

    def test_what_is_on_goes_on_in_the_new_guide(self):
        old, lib = V.library(), V.library()
        was = self.row(old, 4)
        lib["shows"][1] = V.show(2, "Toon", "animation", 6)
        tv.welcome(lib, {("episode", 2006)}, V.NOON)
        with mock.patch.object(tv, "ready", lambda _x: True):
            t = tv.Tuner(lib, 4)
            row, i = t.after(*t.after(was["row"], was["i"]))
        self.assertEqual(row[i][2]["id"], 2006)

    def test_a_first_show_makes_its_channel(self):
        few = V.library(movies=[])
        few["shows"] = few["shows"][:2]
        self.assertEqual([c["id"] for c in tv.guide(few, V.NOON)], [4, 11])
        placed, _m = tv.welcome(V.library(movies=[]), {("episode", 3001)}, V.NOON)
        self.assertIn(5, [c["id"] for c in tv.guide(V.library(movies=[]), V.NOON)])

    def test_over_five_in_the_morning(self):
        """What comes after it is what comes after it, also if it's on again later that day."""
        lib = V.library(shows=[V.show(1, "Hill", "drama", 60)], movies=[])
        for d in range(12):
            end = tv.day_of(V.NOON + d * 86400)[2]
            row = next(c for c in tv.guide(lib, end - 1))["row"]
            with mock.patch.object(tv, "ready", lambda _x: True):
                n = tv.guide(lib, end - 1)[0]["id"]
                to, k = tv.Tuner(lib, n).after(row, len(row) - 1)
            self.assertLess(to[k][0], end + 3600)

    def test_a_number_that_goes_to_another_show(self):
        few = [V.show(i, name, "", many) for i, name, many in ((1, "Hill", 60), (2, "Toon", 50), (3, "Bench", 90))]
        old = V.library(shows=few, movies=[])
        was = {c["id"]: c["title"] for c in tv.guide(old, V.NOON)}
        lib = V.library(shows=[*few, V.show(4, "Newbie", "", 70)], movies=[])
        tv.welcome(lib, {("episode", 4001)}, V.NOON)
        for c in tv.guide(lib, V.NOON):
            if c["id"] in was and c["id"] > 10:
                self.assertEqual({r[3]["title"] for r in c["row"]}, {c["title"]})

    def test_the_first_day(self):
        self.assertEqual(tv.guide(V.library(shows=[], movies=[V.movie(1)]), V.NOON), [])
        self.assertTrue(tv.guide(V.library(), V.NOON))  # nothing was on yet, so that's no plan to keep

    def test_tomorrow_too(self):
        few = V.library(movies=[])
        few["shows"] = few["shows"][:2]
        tv.guide(few, V.NOON), tv.guide(few, V.NOON + 86400)  # (you looked ahead)
        tv.welcome(V.library(movies=[]), {("episode", 3001)}, V.NOON)
        self.assertIn(5, [c["id"] for c in tv.guide(V.library(movies=[]), V.NOON + 86400)])

    def test_new_for_a_few_days(self):
        tv.note_new({("movie", 1)}, 1000)
        tv.note_new({("episode", 2)}, 1000 + 2 * 86400)
        self.assertEqual(tv.new_ones(1000 + 2 * 86400), {("movie", 1), ("episode", 2)})
        self.assertEqual(tv.new_ones(1000 + 4 * 86400), {("episode", 2)})
        tv.swap({("episode", 2): ("episode", 7)})
        self.assertEqual(tv.new_ones(1000 + 4 * 86400), {("episode", 7)})

    def test_another_number_in_the_same_place(self):
        lib = V.library()
        r = self.row(lib, 11)["on"]["id"]
        tv.swap({("episode", r): ("episode", 77777)})
        next(e for e in lib["shows"][0]["episodes"] if e["id"] == r)["id"] = 77777
        self.assertEqual(self.row(lib, 11)["on"]["id"], 77777)


if __name__ == "__main__":
    unittest.main()
