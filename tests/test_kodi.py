"""python3 -m unittest discover tests   (movies and shows from Kodi: a little library, and a pretend Kodi to talk to. The posters on
Home need a screen; skipped without one)"""
import json
import os
import shutil
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import test_home_window as T  # noqa: E402

import kodi  # noqa: E402
import sysutil as su  # noqa: E402

FILE = "strPath TEXT, strFileName TEXT, playCount INTEGER, lastPlayed TEXT, dateAdded TEXT, resumeTimeInSeconds REAL, totalTimeInSeconds REAL"


def library(top, movies, episodes, art=()):
    """The parts of Kodi's databases we read. movies: (id, title, year, tmdb, file, plays, last, at, of). episodes: (id, show, season,
    number, title, file, plays, last, at, of)."""
    db = os.path.join(top, "Database")
    os.makedirs(db, exist_ok=True)
    open(os.path.join(db, "MyVideos99.db"), "w").close()  # an older Kodi's
    c = sqlite3.connect(os.path.join(db, "MyVideos121.db"))
    c.executescript(f"""CREATE TABLE movie_view (idMovie, c00, premiered, uniqueid_value, uniqueid_type, {FILE}, c11, c14, idFile, c01);
        CREATE TABLE episode_view (idEpisode, idShow, c00, c12, c13, {FILE}, c09, idFile, c01); CREATE TABLE tvshow_view (idShow, c00, c08, c14, c01);
        CREATE TABLE path (strPath, strContent, exclude);
        CREATE TABLE streamdetails (idFile, iVideoDuration);
        CREATE TABLE art (media_id, media_type, type, url);""")
    for i, title, year, uid, f, plays, last, at, of in movies:
        c.execute("INSERT INTO movie_view VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL,NULL,?)", (i, title, f"{year}-01-01", uid, "tmdb", os.path.dirname(f) + "/",
                                                                             os.path.basename(f), plays, last, f"2026-01-{i:02}", at, of, f"What {title} is about"))
    shows = {}
    for i, show, season, n, title, f, plays, last, at, of in episodes:
        sid = shows.setdefault(show, len(shows) + 1)
        c.execute("INSERT INTO episode_view VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL,?)", (i, sid, title, str(season), str(n), os.path.dirname(f) + "/",
                                                                               os.path.basename(f), plays, last, "2026-01-01", at, of, f"In {title}:\n  things" if n == 1 else None))
    c.executemany("INSERT INTO tvshow_view VALUES (?,?,NULL,NULL,?)", [(i, s, f"All about {s}") for s, i in shows.items()])
    c.executemany("INSERT INTO art VALUES (?,?,?,?)", art)
    c.commit()
    c.close()
    t = sqlite3.connect(os.path.join(db, "Textures13.db"))
    t.execute("CREATE TABLE texture (url, cachedurl)")
    t.execute("INSERT INTO texture VALUES ('https://x.example/1.jpg', 'a/abc.jpg')")
    t.commit()
    t.close()


M = "/media/me/Films"
MOVIES = [(1, "The Heat", 1995, "9", M + "/Heat.mkv", None, "2026-12-01", 600, 6000), (2, "Alien", 1979, "8", M + "/Alien.mkv", 1, "2026-12-02", None, None),
          (3, "The Heat", 1995, "9", M + "/old/Heat.avi", None, None, None, None), (4, "Deleted Scenes", 1979, "", M + "/Alien/Featurettes/Deleted Scenes.mkv", None, None, None, None),
          (5, "Trailer Park", 2006, "7", M + "/Trailer Park.mkv", None, None, None, None), (6, "300", 2006, "6", M + "/300.mkv", None, "2026-12-03", 5900, 6000)]
SHOWS = [(11, "Hill", 1, 1, "One", M + "/h/1.mkv", None, "2026-12-05", 95, 100), (12, "Hill", 1, 2, "Two", M + "/h/2.mkv", None, None, None, None),
         (13, "Hill", 2, 1, "Three", M + "/h/3.mkv", None, None, None, None), (14, "Hill", 0, 1, "Special", M + "/h/0.mkv", None, None, None, None),
         (15, "New", 1, 1, "Pilot", M + "/n/1.mkv", None, None, None, None), (16, "Done", 1, 1, "Only", M + "/d/1.mkv", 1, "2026-12-04", None, None),
         (17, "Half", 3, 10, "Ten", M + "/x/10.mkv", None, "2026-12-06", 1000, 3700), (18, "Half", 3, 9, "Nine", M + "/x/9.mkv", 1, "2026-12-02", None, None)]
ART = [(1, "movie", "poster", "https://x.example/1.jpg"), (2, "movie", "poster", "https://x.example/not-saved.jpg")]


class Library(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top)
        p = mock.patch.object(kodi, "homes", lambda: [(self.top, ["kodi"])])
        p.start()
        self.addCleanup(p.stop)

    def test_nothing_without_kodi(self):
        self.assertEqual((kodi.where(), kodi.stamp(), kodi.read()), (None, None, None))
        library(self.top, [], [])
        self.assertIsNone(kodi.read())  # Kodi, but nothing in it

    def test_what_there_is(self):
        library(self.top, MOVIES, SHOWS, ART)
        self.assertTrue(kodi.where()[2].endswith("MyVideos121.db"))
        lib = kodi.read()
        self.assertEqual([m["title"] for m in lib["movies"]], ["300", "Alien", "The Heat", "Trailer Park"])  # The Heat under H, and once
        self.assertEqual(next(m["id"] for m in lib["movies"] if m["title"] == "The Heat"), 1)                # the one you're in
        self.assertEqual([m["title"] for m in lib["extras"]], ["Deleted Scenes"])
        self.assertEqual([(t["title"], kodi.line(t)) for t in lib["keep"]], [("Half", "S3 E10 · 45 min left"), ("Hill", "S1 E2 · up next"), ("The Heat", "1 h 30 min left")])
        heat, alien = (next(m for m in lib["movies"] if m["title"] == t) for t in ("The Heat", "Alien"))
        self.assertEqual((heat["poster"], alien["poster"]), (os.path.join(self.top, "Thumbnails/a/abc.jpg"), ""))

    def test_whats_next(self):
        library(self.top, MOVIES, SHOWS)
        nxt = {s["title"]: s["next"] and s["next"]["title"] for s in kodi.read()["shows"]}
        self.assertEqual(nxt, {"Hill": "Two", "New": "Pilot", "Done": None, "Half": "Ten"})  # 95% in is seen; the specials don't count
        done = next(s for s in kodi.read()["shows"] if s["title"] == "Done")
        self.assertEqual(kodi.plays(done)["title"], "Only")  # from the top again

    def test_logos(self):
        hill = list(dict.fromkeys(x[1] for x in SHOWS)).index("Hill") + 1
        library(self.top, MOVIES, SHOWS, [(hill, "tvshow", "clearlogo", "https://x.example/1.jpg"), (1, "movie", "clearlogo", "https://x.example/not-saved.jpg")])
        lib = kodi.read()
        self.assertEqual({s["title"]: (s["logo"], s["poster"]) for s in lib["shows"]}["Hill"], (os.path.join(self.top, "Thumbnails/a/abc.jpg"), ""))
        self.assertFalse(any(m["logo"] for m in lib["movies"]))

    def test_what_you_watched_on_the_tv(self):
        import watched
        with mock.patch.object(su, "HOME", self.top):
            library(self.top, MOVIES, SHOWS, ART)
            lib, was = kodi.read(), kodi.stamp()
            m = next(x for x in lib["movies"] if x["title"] == "Alien")
            watched.keep(m["file"], 20, 6000)  # a short look
            self.assertEqual(kodi.stamp(), was)
            watched.keep(m["file"], 3000, 6000)
            self.assertNotEqual(kodi.stamp(), was)
            lib = kodi.read()
            self.assertEqual((lib["keep"][0]["title"], kodi.far(lib["keep"][0])), ("Alien", 0.5))
            self.assertFalse(any("here" in x for x in kodi.everything()[0]))  # that's what Kodi has
            hill = next(s for s in lib["shows"] if s["title"] == "Hill")
            nxt = hill["next"]
            watched.keep(nxt["file"], 1250, 1300)  # the credits
            hill = next(s for s in kodi.read()["shows"] if s["title"] == "Hill")
            self.assertEqual(hill["episodes"].index(hill["next"]), hill["episodes"].index(next(e for e in hill["episodes"] if e["id"] == nxt["id"])) + 1)
            watched.moved(m["file"], "/x/new.mkv")
            self.assertEqual((watched.known()["/x/new.mkv"]["at"], m["file"] in watched.known()), (3000, False))
            with open(watched._file(), "w") as f:
                f.write("[broken")
            self.assertEqual((watched.known(), len(kodi.read()["movies"])), ({}, len(lib["movies"])))

    def test_never_writes(self):
        library(self.top, MOVIES, SHOWS)
        db = kodi.where()[2]
        with kodi.closing(kodi._open(db)) as c, self.assertRaises(sqlite3.OperationalError):
            c.execute("DELETE FROM movie_view")

    def test_letters_and_drives(self):
        self.assertEqual([kodi.letter(t) for t in ("The Wire", "A", "8 Mile", "Élite", "[Rec]")], ["W", "A", "#", "É", "#"])
        self.assertEqual([kodi.outside(p) for p in (M + "/a/b.mkv", "/run/media/me/X/b.mkv", "/home/me/b.mkv", "smb://nas/x.mkv")],
                         ["/media/me/Films", "/run/media/me/X", "", ""])
        library(self.top, MOVIES, SHOWS)
        self.assertEqual(kodi.unplugged(kodi.read()), {M})


class PretendKodi:
    """Answers the way Kodi does: one after the other, with nothing in between."""

    def __init__(self, test):
        self.asked, self.playing, self.full, self.ears = [], False, False, []
        self.s = socket.create_server(("127.0.0.1", 0))
        p = mock.patch.object(kodi, "PORT", self.s.getsockname()[1])
        p.start()
        test.addCleanup(p.stop)
        test.addCleanup(self.s.close)
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            threading.Thread(target=self._talk, args=(c,), daemon=True).start()

    def _talk(self, c):
        self.ears.append(c)
        while data := c.recv(65536):
            m = json.loads(data)
            self.asked.append((m["method"], m["params"]))
            if m["method"] == "Player.Open":
                self.playing = True
            if m["method"] == "Input.ExecuteAction":
                self.full = not self.full
            out = {"JSONRPC.Ping": "pong", "XBMC.GetInfoBooleans": {"System.IsFullscreen": self.full}, "Player.GetActivePlayers": [{"playerid": 1}] if self.playing else []}.get(m["method"], "OK")
            noise = json.dumps({"jsonrpc": "2.0", "method": "Player.OnPlay", "params": {"t": "é"}}, ensure_ascii=False).encode()
            reply = noise + json.dumps({"id": 1, "jsonrpc": "2.0", **({"error": {"message": "Invalid params."}} if m["method"] == "Bad" else {"result": out})}).encode()
            cut = noise.index("é".encode()) + 1  # in the middle of a letter
            c.sendall(reply[:cut])
            time.sleep(0.02)
            c.sendall(reply[cut:])

    def stop(self):
        self.playing = False
        for c in self.ears:
            try:
                c.sendall(b'{"jsonrpc":"2.0","method":"Player.OnStop","params":{}}')
            except OSError:
                pass


class Talking(unittest.TestCase):
    def setUp(self):
        self.fake = PretendKodi(self)
        for k, v in (("QUIET", 0.05), ("LOOK", 0.3)):
            p = mock.patch.object(kodi, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.movie = {"kind": "movie", "id": 7, "title": "X", "file": "smb://nas/x.mkv"}

    def test_play(self):
        self.assertTrue(kodi.awake())
        with mock.patch.object(kodi, "where", lambda: ("", ["kodi"], "")):
            self.assertIsNone(kodi.play(self.movie))  # it was open already, so it isn't ours to close
            kodi.play({**self.movie, "kind": "episode"}, over=True)
            with self.assertRaisesRegex(kodi.Trouble, "Films isn't plugged in"):
                kodi.play({**self.movie, "file": M + "/x.mkv"})
        opened = [p for m, p in self.fake.asked if m == "Player.Open"]
        self.assertEqual(opened, [{"item": {"movieid": 7}, "options": {"resume": True}}, {"item": {"episodeid": 7}, "options": {"resume": False}}])
        with self.assertRaisesRegex(kodi.Trouble, "Invalid params"):
            kodi.ask("Bad")

    def test_full_screen(self):
        def play(**how):
            self.fake.asked.clear()
            kodi.play(self.movie, **how)
            return [m for m, _p in self.fake.asked if m in ("Input.ExecuteAction", "Player.Open")]
        with mock.patch.object(kodi, "where", lambda: ("", ["kodi"], "")):
            self.assertEqual(play(full=False), ["Player.Open"])
            self.assertEqual(play(), ["Input.ExecuteAction", "Player.Open"])  # before the movie, so you don't see it jump
            self.assertEqual(play(), ["Player.Open"])                         # it is already: the key would make it small again
            with mock.patch.object(kodi, "ask", side_effect=kodi.Trouble("no")):
                kodi.fill_screen()                                            # won't? No reason to miss the movie
            with mock.patch.object(kodi, "awake", lambda: False), mock.patch.object(kodi, "_start") as start:
                self.assertEqual((play(), play(full=False)), (["Player.Open"], ["Player.Open"]))
            self.assertEqual([c.args[0] for c in start.call_args_list], [["kodi", "-fs"], ["kodi"]])

    def test_until_its_over(self):
        self.fake.playing = True
        over = threading.Event()
        threading.Thread(target=lambda: (kodi.wait_till_over(), over.set()), daemon=True).start()
        self.assertFalse(over.wait(0.8))
        self.fake.stop()
        self.assertTrue(over.wait(3))

    def test_one_that_never_started(self):
        over = threading.Event()
        threading.Thread(target=lambda: (kodi.wait_till_over(), over.set()), daemon=True).start()
        self.assertTrue(over.wait(3))


@unittest.skipUnless(T.SCREEN, "needs a screen")
class OnHome(T.Home):
    """The posters on Home, with the library from above."""

    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top)
        library(self.top, MOVIES, SHOWS, ART)
        super().setUp()
        p = mock.patch.object(kodi, "homes", lambda: [(self.top, ["kodi"])])
        p.start()
        self.addCleanup(p.stop)
        self.w = self.home.watch
        self.w.seasons.clear()
        self.w.look()
        self.assertTrue(T.until(lambda: self.w.lib and self.w.keep.shown and self.w.keep.shown[0].get_allocated_width() > 1))
        self.played = []
        self.w.play = lambda t, over=False: self.played.append((t["title"], over))

    def names(self, some):
        return [p.t["title"] for p in some if p.get_visible()]

    def test_what_it_is_about(self):
        p = self.w.movies.shown[0]
        self.w.rest(p)
        self.assertTrue(T.until(lambda: self.w.movies.story.get_text()))
        self.assertIn(f"What {p.t['title']} is about", self.w.movies.story.get_text())
        self.assertEqual(self.w.shows.story.get_text(), "")
        self.assertIn(f"What {p.t['title']} is about", p.get_tooltip_text())
        self.w.rest(None)
        self.assertTrue(T.until(lambda: not self.w.movies.story.get_text()))

    def test_what_an_episode_is_about(self):
        hill = next(p for p in self.w.shows.shown if p.t["title"] == "Hill")
        self.w.press(hill)
        panel = self.w.panel
        self.assertEqual(panel.story.get_text(), "All about Hill")
        panel.pick(1)
        panel.rows[0].emit("enter-notify-event", T.Gdk.Event.new(T.Gdk.EventType.ENTER_NOTIFY))
        self.assertEqual(panel.story.get_text(), "S1 E1 · One  In One: things")
        panel.rows[0].emit("leave-notify-event", T.Gdk.Event.new(T.Gdk.EventType.LEAVE_NOTIFY))
        self.assertEqual(panel.story.get_text(), "All about Hill")

    def test_no_kodi(self):
        box = self.w
        with mock.patch.object(kodi, "homes", list), mock.patch.object(kodi, "installed", lambda: None):
            box.look()
            self.assertTrue(T.until(lambda: box.setup.get_visible()))
        self.assertTrue(box.widget.get_visible())
        self.assertFalse(any(s.widget.get_visible() for s in box.sections))
        self.assertIn("missing", box.set_title.get_text())
        with mock.patch.object(kodi, "homes", list), mock.patch.object(kodi, "installed", lambda: ["kodi"]):
            box.look()
            self.assertTrue(T.until(lambda: not box.widget.get_visible()))  # there, but empty: Home doesn't nag, Media says how
            box.roomy = True
            box.look()
            self.assertTrue(T.until(box.widget.get_visible))
        box.look()
        self.assertTrue(T.until(lambda: not box.setup.get_visible()))
        self.assertTrue(box.movies.widget.get_visible())

    def test_rows(self):
        w = self.w
        self.assertEqual(self.names(w.keep.shown), ["Half", "Hill", "The Heat"])
        self.assertEqual(self.names(w.movies.shown), ["300", "Trailer Park", "Alien", "The Heat"])  # newest first
        self.assertTrue(all(p.away for p in w.keep.shown) and "Films isn't plugged in" in w.note.get_text())
        w.keep.shown[1].clicked()
        self.assertEqual(self.played, [("Two", False)])
        self.assertEqual(w.title_at(w.keep.shown[1])["title"], "Two")  # what □ starts over
        self.store["home_watch"] = False
        w.look()
        self.assertFalse(w.widget.get_visible())

    def test_a_show_opens_on_the_next_episode(self):
        w = self.w
        p = next(p for p in w.shows.shown if p.t["title"] == "Hill")
        p.clicked()
        self.assertTrue(T.until(lambda: w.panel.go.has_focus()))
        self.assertEqual(list(w.panel.tabs), [1, 2, 0])  # the specials last
        w.panel.go.clicked()
        self.assertEqual((self.played, w.jumps(w.panel.go), w.inside(w.panel.go)), ([("Two", False)], "Season", True))
        self.assertIs(w.jump(w.panel.go, 1), w.panel.tabs[2])
        w.panel.rows[0].clicked()
        self.assertEqual(self.played[-1], ("Three", False))
        self.assertTrue(w.back())
        self.assertTrue(T.until(lambda: p.has_focus()))
        self.assertFalse(w.back())

    def tv(self):
        """The TV tab, that writes down what you want of it."""
        did = []
        page = types.SimpleNamespace(put_on=lambda t, show, over, came: did.append((t["title"], show and show["title"], over, came)), put_channel=lambda n: did.append(n), come_for_guide=lambda: did.append("guide"))
        self.app.page = lambda p: page if p == "tv" else None
        self.win.stack = types.SimpleNamespace(get_visible_child_name=lambda: "home")
        self.w.__dict__.pop("play", None)
        self.w.off = set()
        for obj, name, new in ((kodi, "unplugged", lambda _l: set()), (kodi, "play", lambda *a: did.append(("kodi", a[0]["title"])) or "ours")):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        return did

    def test_posters_play_on_the_tv(self):
        w, did = self.w, self.tv()
        w.keep.shown[0].clicked()
        w.keep.shown[1].clicked()
        self.assertEqual((did, self.went), ([("Ten", "Half", False, "home"), ("Two", "Hill", False, "home")], ["tv", "tv"]))
        self.assertEqual(w._back_to[:3], ("keep", w.keep.shown[1].t["id"], w.keep.shown[1].t["next"]["id"]))
        p = next(p for p in w.movies.shown if p.t["title"] == "Alien")
        p.clicked()
        self.assertEqual((did[-1], w._back_to), (("Alien", None, False, "home"), None))
        self.win.set_focus(None)
        w.look()  # you're back
        self.assertTrue(T.until(lambda: any(p.has_focus() and p.t["title"] == "Alien" for p in w.movies.shown)))
        w.play(p.t, over=True)
        w.open_guide()
        w.switch_on({"id": 4})
        self.assertEqual(did[-3:], [("Alien", None, True, "home"), "guide", 4])

    def test_or_in_kodi(self):
        from pages import watchbox
        w, did = self.w, self.tv()
        with mock.patch.object(watchbox, "quiet_music", lambda: None), mock.patch.object(watchbox, "window_of_kodi", lambda: None), \
                mock.patch.object(watchbox.WatchBox, "_wait", staticmethod(lambda _r: False)):
            t = next(p.t for p in w.movies.shown if p.t["title"] == "Alien")
            w.play(t, where="kodi")
            self.assertTrue(T.until(lambda: did and not w.playing))
            self.store["watch_on"] = "kodi"
            w.play(t)
            self.assertTrue(T.until(lambda: len(did) == 2 and not w.playing))
            w.play(t, where="tv")
            self.store["watch_on"] = "tv"
            w.play({**t, "file": "smb://nas/alien.iso"})  # only Kodi can
            self.assertTrue(T.until(lambda: len(did) == 4 and not w.playing))
        self.assertEqual(did, [("kodi", "Alien"), ("kodi", "Alien"), ("Alien", None, False, "home"), ("kodi", "Alien")])

    def test_all_of_them(self):
        w = self.w
        w.movies.last.clicked()
        self.assertTrue(T.until(lambda: w.movies.all and w.movies.all[0].has_focus()))
        self.assertEqual(self.names(w.movies.all), ["300", "Alien", "The Heat", "Trailer Park", "Deleted Scenes"])
        at, seen = w.movies.all[0], []
        for _ in range(5):
            at = w.jump(at, 1)
            seen.append(at.t["title"])
        self.assertEqual(seen, ["Alien", "The Heat", "Trailer Park", "Deleted Scenes", "300"])
        self.assertEqual(w.jump(at, -1).t["title"], "Deleted Scenes")
        w.back()
        self.assertTrue(T.until(lambda: w.movies.last.has_focus()))

    def test_you_stay_on_a_title_when_its_place_changes(self):
        w = self.w
        w.keep.shown[2].grab_focus()
        c = sqlite3.connect(os.path.join(self.top, "Database/MyVideos121.db"))
        c.execute("UPDATE movie_view SET lastPlayed = '2026-12-24', resumeTimeInSeconds = 3000 WHERE idMovie = 1")
        c.commit()
        c.close()
        w.look()
        self.assertTrue(T.until(lambda: self.names(w.keep.shown)[0] == "The Heat" and w.keep.shown[0].has_focus()))
        self.assertEqual(w.keep.shown[0].text.get_text(), "50 min left")

    def watched(self, *rows):
        """Kodi writes down what you watched: (episode, when, how far)."""
        c = sqlite3.connect(os.path.join(self.top, "Database/MyVideos121.db"))
        c.executemany("UPDATE episode_view SET lastPlayed = ?, resumeTimeInSeconds = ?, totalTimeInSeconds = 100 WHERE idEpisode = ?",
                      [(when, far, i) for i, when, far in rows])
        c.commit()
        c.close()

    def play_for_real(self, *rows):
        """Press play, with a Kodi that's done right away. rows: what it writes down."""
        from pages import watchbox
        for obj, name, new in ((kodi, "play", lambda *_a: "ours"), (watchbox, "quiet_music", lambda: None), (watchbox, "window_of_kodi", lambda: None),
                               (watchbox.WatchBox, "_wait", staticmethod(lambda _r: (self.watched(*rows), True)[1])), (watchbox, "now_for", lambda _w: 0),
                               (kodi, "unplugged", lambda _l: set())):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.w.__dict__.pop("play", None)
        self.w.off = set()

    def test_back_in_the_season_you_were_in(self):
        w = self.w
        self.play_for_real((13, "2026-12-25 20:00:00", 99))
        next(p for p in w.shows.shown if p.t["title"] == "Hill").clicked()
        w.panel.tabs[2].clicked()
        w.panel.rows[0].clicked()  # the only one of season 2, so what's next isn't in it any more
        self.assertTrue(T.until(lambda: not w.playing and w.panel.rows and w.panel.rows[0].has_focus()))
        self.assertEqual((w.panel.season, w.panel.rows[0].t["id"], w.panel.section.name), (2, 13, "shows"))
        w.back()
        self.assertTrue(T.until(lambda: any(p.has_focus() and p.t["title"] == "Hill" for p in w.shows.shown)))
        w.open_show(next(s for s in w.lib["shows"] if s["title"] == "Hill"), w.shows)
        self.assertEqual(w.panel.season, 2)  # still, when you open it again

    def test_back_from_keep_watching(self):
        w = self.w
        self.play_for_real((12, "2026-12-25 20:00:00", 99), (13, "2026-12-25 20:30:00", 40))  # Kodi went on by itself, into season 2
        w.keep.shown[1].clicked()
        self.assertTrue(T.until(lambda: not w.playing and w.panel.t and any(b.has_focus() for b in w.panel.rows)))
        self.assertEqual((w.panel.season, w.panel.section.name, next(b.t["id"] for b in w.panel.rows if b.has_focus())), (2, "keep", 13))
        self.assertTrue(w.back())
        self.assertTrue(T.until(lambda: any(p.has_focus() and p.t["title"] == "Hill" for p in w.keep.shown)))

    def test_back_from_the_very_last_episode(self):
        w = self.w
        self.play_for_real((17, "2026-12-25 20:00:00", 100))
        w.keep.shown[0].clicked()  # it leaves Keep watching, so its episodes open under your shows
        self.assertTrue(T.until(lambda: not w.playing and w.panel.t and any(b.has_focus() for b in w.panel.rows)))
        self.assertEqual((w.panel.section.name, w.panel.widget.get_mapped()), ("shows", True))

    def test_you_stay_on_an_episode_when_kodi_writes_something_down(self):
        w = self.w
        next(p for p in w.shows.shown if p.t["title"] == "Hill").clicked()
        self.assertTrue(T.until(lambda: w.panel.go.has_focus()))
        w.panel.rows[1].grab_focus()
        old = w.panel.rows[1]
        self.watched((15, "2026-12-25 20:00:00", 50))
        w.look()
        self.assertTrue(T.until(lambda: w.panel.rows[1] is not old and w.panel.rows[1].has_focus()))

    def test_on_the_media_page_too(self):
        import padnav
        from pages.media import MediaPage
        self.home.hidden()
        media = MediaPage(self.app)
        self.win.remove(self.home.widget)
        self.win.add(media.widget)
        self.win.pages["media"] = media
        media.widget.show_all()
        media.shown()
        self.addCleanup(media.hidden)
        w = media.watch
        self.assertTrue(T.until(lambda: w.movies.shown and w.movies.shown[0].get_allocated_width() > 1))
        self.assertEqual(self.names(w.keep.shown), ["Half", "Hill", "The Heat"])
        self.assertGreater(w.wide, self.w.wide)  # bigger than on Home
        nav = padnav.Nav(self.app)
        nav.win, page = self.win, ["media"]
        nav._page = lambda: page[0]
        self.assertIs(nav._watch(), w)
        next(p for p in w.shows.shown if p.t["title"] == "Hill").clicked()
        self.assertTrue(T.until(lambda: w.panel.go.has_focus()))
        nav.ringed = w.panel.go
        nav._back(self.win)  # closes the show first, and only then goes home
        self.assertEqual((w.panel.t, self.went), (None, []))
        nav.ringed = None
        nav._back(self.win)
        self.assertEqual(self.went, ["home"])
        page[0] = "drives"
        self.assertIsNone(nav._watch())

    def test_asking_for_the_front_never_hangs(self):
        from pages import watchbox
        done = []
        threading.Timer(5, lambda: done or os._exit(3)).start()  # it used to wait forever, and took the whole app with it
        watchbox.now_for(self.win)
        watchbox.bring_forward(self.win.get_window().get_xid() if hasattr(self.win.get_window(), "get_xid") else 1, self.win)
        done.append(True)


for name in [n for n in dir(T.Home) if n.startswith("test_") and n not in OnHome.__dict__]:
    setattr(OnHome, name, None)  # those run in their own file
