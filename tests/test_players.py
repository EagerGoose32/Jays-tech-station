"""python3 -m unittest discover tests   (what's playing, on a private bus: it never touches your own players. The card on Home
needs a screen; skipped without one)"""
import base64
import os
import re
import shutil
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import gi  # noqa: E402

try:
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gtk
    SCREEN = Gtk.init_check(None)[0] and Gdk.Screen.get_default() is not None
except (ValueError, ImportError):
    SCREEN = False
from gi.repository import GdkPixbuf, Gio, GLib  # noqa: E402

import players as pl  # noqa: E402
import privacy  # noqa: E402
import ratings  # noqa: E402
import sysutil as su  # noqa: E402
from fake_player import Player, song  # noqa: E402

DOT = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg==")


def until(ok, wait=5):
    end = time.time() + wait
    while not ok() and time.time() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.005)
    return ok()


def said(status="Playing", **meta):
    return {"PlaybackStatus": status, "Metadata": {"xesam:title": "T", **meta}}


class Reading(unittest.TestCase):
    def test_a_tidy_player(self):
        t = pl.track({"xesam:title": " One\nTwo ", "xesam:artist": ["A", "B"], "xesam:album": "Hits", "xesam:albumArtist": ["Various Artists"],
                      "xesam:contentCreated": "1997-05-21T00:00:00", "mpris:length": 61_000_000, "mpris:artUrl": "file:///x.png"})
        self.assertEqual((t["title"], t["artist"], t["length"], t["cover"]), ("One Two", "A, B", 61, "file:///x.png"))
        self.assertEqual(pl.album_line(t), "Hits · album by Various Artists · 1997")

    def test_album_artist_only_when_it_says_something_new(self):
        t = pl.track({"xesam:artist": ["Radiohead"], "xesam:album": "OK Computer", "xesam:albumArtist": ["radiohead"]})
        self.assertEqual(pl.album_line(t), "OK Computer")
        self.assertEqual(pl.album_line(pl.track({"xesam:contentCreated": "1997"})), "")

    def test_odd_players(self):
        """Text instead of a list, a list instead of text, nonsense, nothing at all, and a file without tags."""
        self.assertEqual(pl.track({"xesam:artist": "Solo"})["artist"], "Solo")
        self.assertEqual(pl.track({"xesam:artist": [1, None, ""], "xesam:album": 7, "mpris:artUrl": 3, "mpris:length": "x"}), pl.track({}))
        self.assertEqual(pl.track({"xesam:url": "file:///m/My%20Song.mp3"})["title"], "My Song.mp3")
        self.assertEqual(pl.track({"xesam:url": "file:///m/50%25 %231 é.mp3"})["file"], "/m/50% #1 é.mp3")  # the way Fooyin writes it
        for not_here in ("https://x.example/a.mp3", "file://nas/a.mp3", "", "spotify:track:1"):
            self.assertEqual(pl.track({"xesam:url": not_here})["file"], "")
        for n in (-5, 0, 2**63 - 1, float("nan")):  # live streams
            self.assertEqual(pl.track({"mpris:length": n})["length"], 0)
        p = pl.player(pl.NAME + ".vlc", {}, {})
        self.assertEqual((p["app"], p["playing"], p["next"], pl.position(p)), ("Vlc", False, False, None))

    def test_counts_along(self):
        p = pl.player("x", {**said(**{"mpris:length": 100_000_000}), "Position": 40_000_000, "Rate": 2.0}, {}, now=1000)
        self.assertEqual([pl.position(p, t) for t in (1000, 1010, 1100)], [40, 60, 100])
        p["playing"] = False
        self.assertEqual(pl.position(p, 1010), 40)
        self.assertEqual([pl.clock(s) for s in (5, 61.9, 3725)], ["0:05", "1:01", "1:02:05"])

    def test_which_one_shows(self):
        def who(c, **status):
            r = c.pick([pl.player(k, said(v), {}) for k, v in status.items()])
            return r and r["name"]
        c = pl.Chooser()
        self.assertIsNone(who(c, a="Stopped"))
        self.assertEqual(who(c, a="Playing", b="Paused"), "a")
        self.assertEqual(who(c, a="Playing", b="Playing"), "b")    # started last
        self.assertEqual(who(c, a="Playing", b="Paused"), "a")
        self.assertEqual(who(c, a="Paused", b="Paused"), "b")      # the last one started
        self.assertIsNone(pl.Chooser().pick([pl.player("a", {"PlaybackStatus": "Playing"}, {})]))  # nothing to say about it


class Covers(unittest.TestCase):
    def setUp(self):
        self.conf = {}
        for name, new in (("conf_get", lambda k, d=None: self.conf.get(k, d)),):
            p = mock.patch.object(su, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def file(self, name, data):
        path = os.path.join(self.dir, name)
        with open(path, "wb") as f:
            f.write(data)
        return GLib.filename_to_uri(path)

    def test_from_this_pc(self):
        self.assertEqual(pl.cover(self.file("a b.png", DOT)), DOT)
        self.assertEqual(pl.cover("data:image/png;base64," + base64.b64encode(DOT).decode()), DOT)
        self.assertIsNone(pl.cover(self.file("secret.png", b"not a picture")))
        self.assertIsNone(pl.cover(self.file("big.png", DOT + b"\0" * pl.BIGGEST)))
        pipe = os.path.join(self.dir, "pipe")
        os.mkfifo(pipe)
        for url in (GLib.filename_to_uri(pipe), "file:///nope.png", "", "http://192.168.1.1/x.png", "data:image/png;base64,!", "file:"):
            self.assertIsNone(pl.cover(url), url)

    def test_from_the_web_only_if_you_allow_it(self):
        went = []

        class Opener:
            def open(self, url, timeout):
                went.append(url)
                import io
                return io.BytesIO(DOT)
        with mock.patch.object(privacy.urllib.request, "build_opener", lambda *_a: Opener()):
            self.conf = {"net_covers": True}
            self.assertEqual(pl.cover("https://i.example/1"), DOT)
            for shut in ({}, {"net_covers": True, "net_mode": "off"}):  # ({}: off until you say so)
                self.conf = shut
                self.assertIsNone(pl.cover("https://i.example/2"))
        self.assertEqual(went, ["https://i.example/1"])


class Files(unittest.TestCase):
    def test_names_stay_as_they_are(self):
        got = pl.track({"xesam:title": "A  B", "xesam:url": "file:///m/Two  Spaces/50%25 %231\u00a0x.flac"})
        self.assertEqual((got["title"], got["file"]), ("A B", "/m/Two  Spaces/50% #1\u00a0x.flac"))
        self.assertEqual(pl.track({"xesam:url": "file:///m/Loose%20one.mp3"})["title"], "Loose one.mp3")

    def test_nonsense_for_an_address(self):
        """One of those took every player down with it."""
        self.assertEqual(pl.track({"xesam:url": "http://[x"})["file"], "")
        self.assertEqual(pl.track({"xesam:url": 5})["file"], "")


@unittest.skipUnless(shutil.which("dbus-daemon"), "needs dbus-daemon")
class OnABus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        old = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
        cls.daemon = Gio.TestDBus.new(Gio.TestDBusFlags.NONE)
        cls.daemon.up()
        flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
        cls.app, cls.other = (Gio.DBusConnection.new_for_address_sync(cls.daemon.get_bus_address(), flags, None, None) for _ in range(2))
        for c in (cls.app, cls.other):
            c.set_exit_on_close(False)
        os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
        if old:
            os.environ["DBUS_SESSION_BUS_ADDRESS"] = old
        cls.addClassCleanup(cls.daemon.stop)

    def setUp(self):
        for obj, name, new in ((pl, "bus", lambda: self.app), (su, "conf_get", lambda k, d=None: d), (su, "FAKE", None)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)

    def start(self, *a, **kw):
        p = Player(self.other, *a, **kw)
        self.addCleanup(p.close)
        return p

    def ask(self, work):
        out = []
        su.background(work, out.append)
        self.assertTrue(until(lambda: out))
        return out[0]

    def test_sees_changes_and_controls_it(self):
        changes = []
        w = pl.Watcher(lambda: changes.append(1))
        w.start()
        self.addCleanup(w.stop)
        p = self.start("fake.instance1", "Fake", [song("One", "A", "X", by="Various", year="1999"), song("Two", "B", "Y")])
        self.assertTrue(until(lambda: changes))
        got = self.ask(pl.everyone)
        self.assertEqual([(g["app"], g["track"]["title"], g["at"]) for g in got], [("Fake", "One", 61)])
        before = len(changes)
        self.ask(lambda: pl.skip(p.name))
        self.ask(lambda: pl.toggle(p.name))
        self.ask(lambda: pl.show(p.name))
        self.assertEqual(p.told, ["Next", "PlayPause", "Raise"])
        self.assertTrue(until(lambda: len(changes) > before))
        got = self.ask(pl.everyone)[0]
        self.assertEqual((got["track"]["title"], got["status"]), ("Two", "Paused"))

    def test_the_echo_is_left_out(self):
        self.start("playerctld", "playerctld", [song("One", "A", "X")])
        until(lambda: False, 0.1)
        self.assertEqual(self.ask(pl.everyone), [])

    @unittest.skipUnless(SCREEN, "needs a screen")
    def test_the_card_on_home(self):
        import ui
        from pages.playerbox import PlayerBox
        ui.install_css()
        messages = []
        box = PlayerBox(types.SimpleNamespace(say=messages.append))
        win = Gtk.OffscreenWindow()
        win.add(box.widget)
        win.show_all()
        self.addCleanup(win.destroy)
        box.shown()
        self.addCleanup(box.hidden)
        until(lambda: False, 0.3)
        self.assertFalse(box.widget.get_visible())  # nothing open, nothing there
        art = "data:image/png;base64," + base64.b64encode(DOT).decode()
        with mock.patch("pages.playerbox.picture", lambda data, _s: GdkPixbuf.Pixbuf.new(0, False, 8, 4, 4)):
            p = self.start("fake", "Fake", [song("One", "A", "X", by="Various", year="1999", cover=art), song("Two & <3", "B", "Y")])
            self.assertTrue(until(lambda: box.widget.get_visible() and box.cover.pix is not None))
        self.assertEqual([w.get_text() for w in (box.where, box.title, box.artist, box.album, box.length)],
                         ["NOW PLAYING · FAKE", "One", "A", "X · album by Various · 1999", "4:00"])
        self.assertTrue(box.time.get_visible() and box._tick)
        box.next.clicked()
        self.assertTrue(until(lambda: box.title.get_text() == "Two & <3" and box.cover.pix is None))
        self.assertEqual(box.album.get_text(), "Y")
        self.assertTrue(box.shuffle.get_visible() and box.loop.get_visible())
        box.shuffle.clicked()
        self.assertTrue(until(lambda: p.shuffle and box.shuffle.get_tooltip_text() == "Shuffle is on"))
        seen = []
        for how in ("Playlist", "Track", "None"):
            box.loop.clicked()
            self.assertTrue(until(lambda: p.loop == how and box.now["loop"] == how))
            seen.append((box.loop.icon.name, box.loop.get_style_context().has_class("on")))
        self.assertEqual(seen, [("repeat", True), ("repeat-1", True), ("repeat", False)])
        self.ask(lambda: pl.in_order("org.other.Player.desktop"))  # not its business
        self.assertTrue(p.shuffle)
        self.ask(lambda: pl.in_order("org.x.Fake.desktop"))
        self.assertTrue(until(lambda: not p.shuffle and not box.now["shuffle"]))
        no = pl.player("x", {"PlaybackStatus": "Playing", "Metadata": {"xesam:title": "Tab"}}, {})  # a browser can't
        box._modes(no)
        self.assertFalse(box.shuffle.get_visible() or box.loop.get_visible())
        box.play.clicked()
        self.assertTrue(until(lambda: box.where.get_text().startswith("PAUSED")))
        self.assertEqual((box.play.get_tooltip_text(), box.play.icon.name, box._tick), ("Play", "play", 0))
        p.close()
        self.assertTrue(until(lambda: not box.widget.get_visible()))
        box.hidden()
        self.assertEqual((box.watch.subs, box._due, box._tick), ([], 0, 0))
        self.assertEqual(messages, [])


class Loved(unittest.TestCase):
    """Hearts and stars, in a settings folder of their own."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for obj, name, new in ((su, "FAKE", None), (su, "CONF_DIR", os.path.join(t.name, "conf")), (ratings, "_known", None)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def song(title="One", artist="A", album="X", file=""):
        return {"title": title, "artist": artist, "album": album, "file": file}

    def test_keeps_what_you_said(self):
        one = self.song()
        self.assertEqual(ratings.of(one), (False, 0))
        ratings.put(one, love=True)
        ratings.put(one, stars=4)
        ratings._known = None  # Tech Station started again
        self.assertEqual(ratings.of(one), (True, 4))
        self.assertEqual(ratings.of(self.song("ONE ", "a", "The best of A", "/m/other.mp3")), (True, 4))  # the same song somewhere else
        self.assertEqual(ratings.of(self.song(artist="B")), (False, 0))
        self.assertEqual(os.stat(ratings.path()).st_mode & 0o777, 0o600)
        ratings.put(one, love=False)
        ratings.put(one, stars=0)
        self.assertEqual(ratings.load(), {})  # nothing left to say about it

    def test_songs_without_a_name(self):
        ratings.put(self.song("track01.flac", "", "", "/m/a/track01.flac"), love=True)
        self.assertEqual(ratings.of(self.song("track01.flac", "", "", "/m/b/track01.flac")), (False, 0))
        ratings.put(self.song("", "", ""), love=True)
        self.assertEqual(len(ratings.load()), 1)

    def test_a_broken_list_is_kept_aside(self):
        os.makedirs(su.CONF_DIR)
        with open(ratings.path(), "w") as f:
            f.write('{"half a li')
        ratings.put(self.song(), stars=3)
        self.assertEqual(ratings.of(self.song()), (False, 3))
        with open(ratings.path() + ".broken") as f:
            self.assertEqual(f.read(), '{"half a li')

    @unittest.skipUnless(SCREEN, "needs a screen")
    def test_the_heart_and_the_stars(self):
        from pages.playerbox import Rating
        said, now = [], [self.song()]
        home, media = (Rating(types.SimpleNamespace(say=said.append), lambda: now[0]) for _ in range(2))
        lit = lambda r: (r.heart.icon.filled, [b.icon.filled for b in r.star].count(True))  # noqa: E731
        home.look()
        self.assertEqual(lit(home), (False, 0))
        home.heart.clicked()
        home.star[3].clicked()
        self.assertEqual(lit(home), (True, 4))
        media.look()
        self.assertEqual(lit(media), (True, 4))  # the same on both
        now[0] = self.song("Two")
        home.look()
        self.assertEqual(lit(home), (False, 0))
        now[0] = self.song()
        home.look()
        home.star[1].clicked()
        self.assertEqual(lit(home), (True, 2))
        home.star[1].clicked()  # the same one again takes them off
        self.assertEqual((lit(home), ratings.of(now[0])), ((True, 0), (True, 0)))
        with mock.patch.object(su, "write_private", side_effect=OSError("full")):
            home.star[4].clicked()
        self.assertEqual((lit(home), len(said)), ((True, 0), 1))  # never shows what it couldn't keep
        now[0] = None
        home.look()
        self.assertFalse(home.get_visible())


@unittest.skipUnless(SCREEN, "needs a screen")
class Pictures(unittest.TestCase):
    def test_square_and_no_bigger_than_needed(self):
        from pages.playerbox import picture
        ok, png = GdkPixbuf.Pixbuf.new(0, False, 8, 640, 360).save_to_bufferv("png", [], [])
        self.assertTrue(ok)
        pix = picture(bytes(png), 92)
        self.assertEqual((pix.get_width(), pix.get_height()), (92, 92))
        self.assertIsNone(picture(DOT[:30], 92))

    def test_text_stays_readable_on_any_cover(self):
        """The smallest text on the card needs 4.5 : 1, the usual rule for reading comfortably."""
        import ui
        from pages.playerbox import BASE, glow

        def light(rgb):
            r, g, b = ((c / 255 / 12.92) if c / 255 <= 0.04045 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in rgb)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b
        dim = re.search(r"\.dim { color: #(\w{6})", ui.CSS.decode())[1]
        text = light([int(dim[i:i + 2], 16) for i in (0, 2, 4)])
        for color in (0xffffffff, 0xffff00ff, 0x00ff00ff, 0xff0000ff, 0x2040ffff, 0x000000ff):
            pix = GdkPixbuf.Pixbuf.new(0, False, 8, 92, 92)
            pix.fill(color)
            blurry, much = glow(pix)
            behind = light([b * (1 - much) + c * much for b, c in zip(BASE, blurry.get_pixels()[:3])])
            self.assertGreaterEqual((text + 0.05) / (behind + 0.05), 4.5, hex(color))


if __name__ == "__main__":
    unittest.main()
