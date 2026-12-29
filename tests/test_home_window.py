"""python3 -m unittest discover tests   (the Home page itself and its headphone buttons. Needs a screen; skipped without one:
xvfb-run python3 -m unittest discover tests)"""
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import gi  # noqa: E402

try:
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    SCREEN = Gtk.init_check(None)[0] and Gdk.Screen.get_default() is not None
except (ValueError, ImportError):
    SCREEN = False
import btdev as bt  # noqa: E402
import homeinfo as hi  # noqa: E402
import kodi  # noqa: E402
import layout  # noqa: E402
import players  # noqa: E402
import shelf  # noqa: E402
import sysutil as su  # noqa: E402
import tv  # noqa: E402
import usbaudio  # noqa: E402
import volume  # noqa: E402
from fake_accentum import Accentum  # noqa: E402
from headphones import link as hl  # noqa: E402
from headphones import quick, sennheiser  # noqa: E402

BT = "/org/bluez/hci0"
CANS, PAD, OLD = (f"{BT}/dev_{n}" for n in "123")


def things(on=True):
    def dev(n, name, icon, there, **more):
        return {bt.DEV: {"Address": f"AA:BB:CC:00:00:0{n}", "Name": name, "Icon": icon, "Paired": True, "Connected": there, **more}}
    return {BT: {bt.ADAPTER: {"Address": "00:00:00:00:00:01", "Alias": "the-pc", "Powered": True}},
            CANS: dev(1, "ACCENTUM Plus", "audio-headphones", on, UUIDs=[sennheiser.Sennheiser.uuid, "0000110b-0000"]),
            PAD: dev(2, "Pad", "input-gaming", True), OLD: dev(3, "Speaker", "audio-card", False)}


def until(ok, secs=6):
    end = time.time() + secs
    while time.time() < end:
        while GLib.MainContext.default().iteration(False):
            pass
        if ok():
            return True
        time.sleep(0.01)
    return False


class PretendLine:
    """Hands out lines to a pretend ACCENTUM Plus instead of asking BlueZ."""
    fakes, fail = [], None

    def __init__(self, uuid):
        self.uuid = uuid

    def open(self, _path, talk):
        if PretendLine.fail:
            raise hl.Trouble(PretendLine.fail)
        a, b = socket.socketpair()
        fake = Accentum(b.fileno())
        fake.end = b
        PretendLine.fakes.append(fake)
        return talk(hl.Link(a.detach()))

    def close(self):
        pass


class Settings(unittest.TestCase):
    """Settings kept in memory, and a pretend Bluetooth."""

    def setUp(self):
        self.store, self.objs, self.did, self.usb, self.wired = {}, things(), [], [], []
        self.sound = {"pct": 40, "mute": False, "name": "cans", "title": "ACCENTUM Plus", "icon": "headphones",
                      "outputs": [("cans", "ACCENTUM Plus"), ("tv", "TV")]}
        PretendLine.fakes, PretendLine.fail = [], None
        guide = tempfile.mkdtemp()  # (not the one you're watching)
        self.addCleanup(shutil.rmtree, guide, True)
        for mod, name, new in ((tv, "_folder", lambda: guide), (su, "conf_get", lambda k, d=None: self.store.get(k, d)), (su, "conf_set", self.store.__setitem__),
                               (bt, "objects", lambda: self.objs), (bt, "connect", lambda p: self.did.append(("on", p))),
                               (bt, "disconnect", lambda p: self.did.append(("off", p))),
                               (bt.Watcher, "start", lambda _s: None), (quick, "Line", PretendLine),
                               (players, "everyone", list), (players.Watcher, "start", lambda _s: None),
                               (volume, "now", lambda: self.sound and dict(self.sound)), (volume.Watcher, "start", lambda _s: None),
                               (volume, "set_to", lambda v, _n="": self.did.append(("volume", int(v)))),
                               (volume, "mute", lambda on: self.did.append(("mute", on))),
                               (volume, "send_to", lambda n: self.did.append(("to", n))), (usbaudio, "devices", lambda: list(self.wired)),
                               (shelf, "plugged", lambda _m=None: list(self.usb)), (shelf, "room", lambda _p: "5.0 GB free"),
                               (kodi, "homes", list), (shelf, "starters", list), (shelf, "apps", list)):
            self.addCleanup(setattr, mod, name, getattr(mod, name))
            setattr(mod, name, new)
        self.addCleanup(lambda: [f.end.close() for f in PretendLine.fakes])


@unittest.skipUnless(SCREEN, "needs a screen")
class QuickSettings(Settings):
    def use(self, **kw):
        q = quick.Quick(lambda: None, **kw)
        self.addCleanup(q.close)
        q.use(CANS, sennheiser.Sennheiser, "the-pc")
        return q

    def test_read_change_and_let_go(self):
        q = self.use(let_go=0.6)
        q.open()
        self.assertTrue(until(lambda: q.state.get("noise") == "anc"))
        q.change("noise", "through")
        self.assertTrue(until(lambda: q.state["noise"] == "through"))
        self.assertTrue(until(lambda: q.drv is None))   # the phone app can get in now
        self.assertEqual(q.state["noise"], "through")   # Home still shows the last we heard
        q.change("noise", "off")                        # clicking gets back in first
        self.assertTrue(until(lambda: q.state["noise"] == "off"))
        self.assertEqual(len(PretendLine.fakes), 2)

    def test_asks_for_little(self):
        """The headphones share the radio with the music."""
        q = self.use()
        q.open()
        self.assertTrue(until(lambda: q.state.get("noise") == "anc"))
        self.assertEqual({k for k in q.state if k in ("battery", "worn", "anc_strength", "through_level")},
                         {"battery", "worn", "anc_strength", "through_level"})
        glance = len(PretendLine.fakes[0].told)
        q.drv.read()
        self.assertLess(glance * 2, len(PretendLine.fakes[0].told) - glance)

    def test_a_look_that_fails_says_nothing_but_a_click_does(self):
        """Coming back to Home reads the settings again. If the phone has them just then, that's no news to you."""
        q = self.use()
        q.open()
        self.assertTrue(until(lambda: q.state.get("noise") == "anc"))
        q.close()
        PretendLine.fail = "Keep them to themselves."
        q.look()
        self.assertTrue(until(lambda: not q.opening))
        self.assertEqual((q.trouble, q.state["noise"]), ("", "anc"))
        q.change("noise", "off")
        self.assertTrue(until(lambda: q.trouble))
        PretendLine.fail = None
        q.again()  # with what you clicked, not only a look
        self.assertTrue(until(lambda: q.state["noise"] == "off" and not q.trouble))

    def test_says_why_and_can_try_again(self):
        PretendLine.fail = "Something else is using them."
        q = self.use()
        q.change("noise", "off")
        self.assertTrue(until(lambda: q.trouble))
        self.assertEqual((q.trouble, q.want, q.opening), ("Something else is using them.", {}, False))
        PretendLine.fail = None
        q.open()
        self.assertTrue(until(lambda: q.state.get("noise") == "anc"))
        self.assertEqual(q.trouble, "")

    def test_they_hang_up(self):
        q = self.use()
        q.open()
        self.assertTrue(until(lambda: q.drv))
        PretendLine.fakes[0].end.shutdown(socket.SHUT_RDWR)
        self.assertTrue(until(lambda: q.drv is None))
        self.assertEqual(q.state["noise"], "anc")

    def test_leaving_while_it_opens(self):
        q = self.use()
        q.open()
        q.close()
        until(lambda: False, 0.5)
        self.assertIsNone(q.drv)


class HangingUp(unittest.TestCase):
    """The line has to be really gone after closing it, or the headphones think someone still has their settings."""

    def test_nobody_else_can_keep_it_open(self):
        for start in (True, False):
            ours, theirs = socket.socketpair()
            self.addCleanup(theirs.close)
            copy = os.dup(ours.fileno())
            self.addCleanup(os.close, copy)
            link = hl.Link(ours.detach())
            if start:
                link.start()
            link.close()
            theirs.settimeout(2)
            self.assertEqual(theirs.recv(1), b"")


class FindingTheWayIn(unittest.TestCase):
    """The ACCENTUM Plus has its settings on two channels, and can refuse one, stay silent on it, or hide both for a moment."""
    PATH, SERVICE = "/org/bluez/hci1/dev_AA_BB_CC_00_00_01", "a2129ff3-081b-4c45-8afe-469d9c4842ec"

    def setUp(self):
        self.lists, self.ways, self.went, self.fakes = [], {1: "talks", 15: "talks"}, [], []

        def channels(address, uuid, here):
            self.went.append(("ask", address, here))
            got = self.lists.pop(0) if self.lists else list(self.ways)
            if isinstance(got, Exception):
                raise got
            return got

        def dial(address, channel, here):
            self.went.append(channel)
            how = self.ways[channel]
            if isinstance(how, Exception):
                raise how
            a, b = socket.socketpair()
            self.addCleanup(b.close)
            if how == "talks":
                self.fakes.append(Accentum(b.fileno()))
            elif how == "hangs up":
                b.shutdown(socket.SHUT_RDWR)
            return a.detach()
        for mod, name, new in ((hl.sdp, "channels", channels), (hl, "dial", dial), (hl, "PAUSE", 0.01), (hl, "PATIENCE", 0.3), (hl, "_worked", {}),
                               (bt, "call", lambda *_a, **_k: GLib.Variant("(v)", (GLib.Variant("s", "11:22:33:44:55:66"),)))):
            self.addCleanup(setattr, mod, name, getattr(mod, name))
            setattr(mod, name, new)
        self.line = hl.Line(self.SERVICE)

    def open(self):
        def talk(link):
            drv = sennheiser.Sennheiser(link)
            link.start()
            self.addCleanup(link.close)
            return drv.gaia.ask(0x0603, wait=0.1)[0]
        return self.line.open(self.PATH, talk)

    def test_the_first_one_that_talks(self):
        self.assertEqual(self.open(), 80)
        self.assertEqual(self.went, [("ask", "AA:BB:CC:00:00:01", "11:22:33:44:55:66"), 1])  # over the adapter they're on

    def test_next_door(self):
        for how in (ConnectionRefusedError(111, "Connection refused"), OSError(16, "Device or resource busy"), "silent", "hangs up"):
            self.went.clear()
            hl._worked.clear()
            self.ways = {1: how, 15: "talks"}
            self.assertEqual(self.open(), 80, how)
            self.assertEqual(self.went[1:], [1, 15])
            self.assertEqual(self.open(), 80)
            self.assertEqual(self.went[4], 15)  # it knows now

    def test_hidden_for_a_moment(self):
        self.lists = [[], TimeoutError("timed out"), [15]]
        self.assertEqual(self.open(), 80)
        self.assertEqual(self.went[-1], 15)

    def test_says_what_is_wrong(self):
        for ways, words in (({}, hl.HIDDEN), ({1: ConnectionRefusedError(111, "x"), 15: OSError(16, "x")}, hl.TAKEN), ({1: TimeoutError()}, hl.QUIET),
                            ({1: "silent"}, "The headphones didn't answer. Are they still on and nearby?")):
            self.ways = ways
            with self.assertRaises(hl.Trouble) as e:
                self.open()
            self.assertEqual(str(e.exception), words)

    def test_stops_when_you_leave(self):
        self.ways = {}
        threading.Timer(0.05, self.line.close).start()
        with self.assertRaises(hl.Trouble) as e:
            self.open()
        self.assertIn("Closed", str(e.exception))


class AskingWhere(unittest.TestCase):
    """The question to the headphones, and what comes back."""

    def test_two_channels_in_an_answer_in_pieces(self):
        def lst(*x):
            b = b"".join(x)
            return b"\x36" + len(b).to_bytes(2, "big") + b

        def service(kind, *how):
            return lst(b"\x09\0\1", lst(kind), b"\x09\0\4", lst(lst(b"\x19\1\0"), *how))
        ours = b"\x1c" + bytes.fromhex(FindingTheWayIn.SERVICE.replace("-", ""))
        blob = lst(service(b"\x19\x11\x0b"), service(ours, lst(b"\x19\0\3", b"\x08\x01")),
                   service(b"\x19\x11\x1e", lst(b"\x19\0\3", b"\x08\x0c")), service(ours, lst(b"\x19\0\3", b"\x08\x0f")))
        pieces, asked, did = [blob[:30], blob[30:]], [], []

        class Socket:
            def __init__(self, *_a):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                did.append("closed")

            def settimeout(self, _s):
                pass

            def bind(self, at):
                did.append(at)

            def connect(self, to):
                did.append(to)

            def send(self, b):
                asked.append(b)

            def recv(self, _n):
                p = pieces.pop(0)
                body = len(p).to_bytes(2, "big") + p + (b"\x02ab" if pieces else b"\0")
                return b"\x07" + asked[-1][1:3] + len(body).to_bytes(2, "big") + body
        self.addCleanup(setattr, hl.sdp, "socket", hl.sdp.socket)
        hl.sdp.socket = types.SimpleNamespace(socket=Socket, AF_BLUETOOTH=31, SOCK_SEQPACKET=5, BTPROTO_L2CAP=0)
        self.assertEqual(hl.sdp.channels("them", FindingTheWayIn.SERVICE, "us"), [1, 15])
        self.assertEqual(did, [("us", 0), ("them", 1), "closed"])
        self.assertTrue(asked[0].endswith(b"\0") and asked[1].endswith(b"\x02ab"))
        pieces[:] = [b"\x35\0"]  # an empty list: no such service
        self.assertEqual(hl.sdp.channels("them", FindingTheWayIn.SERVICE, "us"), [])
        pieces[:] = [blob[:-4]]
        with self.assertRaises(OSError):
            hl.sdp.channels("them", FindingTheWayIn.SERVICE, "us")


@unittest.skipUnless(SCREEN, "needs a screen")
class Home(Settings):
    def setUp(self):
        super().setUp()
        import ui
        from pages.home import HomePage
        self.went, self.said, self.jobs = [], [], []
        win = self.win = Gtk.Window()
        win.set_default_size(1180, 820)
        app = types.SimpleNamespace(win=win, page=lambda _p: None, open_page=self.went.append, say=self.said.append,
                                    running=lambda: self.jobs, biggest=lambda: [("Firefox", 6 * 10**9)],
                                    vitals=types.SimpleNamespace(notes=[], full=False), space=types.SimpleNamespace(drives=[], low=[]))
        import space
        self.addCleanup(setattr, space, "notices", space.notices)
        space.notices = lambda _s: []
        ids = [p for g in layout.DEFAULT for p in g["pages"]]
        win.pages = {p: types.SimpleNamespace(title=p.title()) for p in ids}
        win.groups, win.hidden_pages, win.go = layout.load(ids), set(), self.went.append
        ui.install_css()
        self.app, self.home = app, HomePage(app)
        win.pages["home"] = self.home
        win.add(self.home.widget)
        self.home.fill()
        win.show_all()
        self.home.shown()
        self.addCleanup(win.destroy)
        self.addCleanup(self.home.hidden)
        self.assertTrue(until(lambda: self.home.devices.quick.state and self.home.devices.rows))

    def open_doors(self):
        return [k for k, (card, _t) in self.home.room.items() if card.get_visible()]

    def test_starts_with_every_door_closed(self):
        self.store["home_door"] = "devices"  # what older versions wrote down
        self.home.fill()
        self.assertEqual(self.open_doors(), [])

    def test_one_door_at_a_time_and_it_stays_open(self):
        h = self.home
        self.assertEqual(self.open_doors(), [])
        h.door["devices"].clicked()
        self.assertEqual(self.open_doors(), ["devices"])
        tile = h.keyed["page:mouse"]
        h.door["system"].clicked()
        self.assertEqual((self.open_doors(), h.open), (["system"], "system"))
        self.assertIs(h.keyed["page:mouse"], tile)  # shown and hidden, not made again
        h.fill()
        self.assertEqual(self.open_doors(), ["system"])
        h.door["system"].clicked()
        self.assertEqual((self.open_doors(), h.open), ([], None))
        h.keyed["page:mouse"].clicked()
        self.assertEqual(self.went, ["mouse"])

    def flow(self):
        import ui
        return next((w for w in self.home.ask.get_children() if isinstance(w, ui.Flow)), None)

    def test_questions_are_one_line_once_you_have_pins(self):
        self.assertTrue(self.flow().get_visible())  # new here: all of them
        hi.pin("drives")
        self.home.fill()
        self.assertFalse(self.flow().get_visible())
        self.home.keyed["ask"].clicked()
        self.assertTrue(self.flow().get_visible())
        self.store["home_ask"] = False
        self.home.fill()
        self.assertIsNone(self.flow())

    def test_your_own_folders(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.store["home_pins"] = ["dir:" + d, "dir:/media/me/Gone", "drives", "app:not-installed.desktop"]
            opened = []
            self.addCleanup(setattr, shelf, "open_folder", shelf.open_folder)
            shelf.open_folder = lambda p: opened.append(p) or ""
            self.home.fill()
            items = self.home.shelf.items
            self.assertEqual(list(items), ["dir:" + d, "dir:/media/me/Gone", "drives"])  # the app is skipped…
            self.assertEqual(len(hi.pins()), 4)                                          # …not forgotten
            self.assertTrue(until(lambda: items["dir:/media/me/Gone"].line.get_text() == "Not plugged in"))
            self.assertFalse(items["dir:" + d].line.get_visible())
            items["dir:" + d].btn.clicked()
            self.assertTrue(until(lambda: opened == [d]))

    def test_a_drive_comes_and_goes(self):
        import drives
        sh = self.home.shelf
        self.usb = [{"name": "Movies", "path": "/media/me/Movies", "dev": "/dev/sdb1"}]
        sh.look()
        t = sh.usb["/dev/sdb1"]
        self.assertTrue(until(lambda: t.line.get_text() == "5.0 GB free"))
        self.addCleanup(setattr, drives, "eject_part", drives.eject_part)
        drives.eject_part = lambda dev: (False, f"Couldn't unmount {dev}")
        t.eject.clicked()
        self.assertEqual((t.line.get_text(), t.eject.get_sensitive()), ("Ejecting…", False))
        self.assertTrue(until(lambda: self.said[-1:] == ["Couldn't unmount /dev/sdb1"]))
        self.assertTrue(until(lambda: t.line.get_text() == "5.0 GB free" and t.eject.get_sensitive()))
        self.usb = []
        sh.look()
        self.assertEqual(sh.usb, {})

    def test_phone_keys_reminds_you_until_you_pin_or_hide_it(self):
        sh = self.home.shelf
        self.assertIsNotNone(sh.phone)
        hi.pin("keys")
        self.home.fill()
        self.assertIsNone(sh.phone)
        self.assertIn("keys", sh.items)
        hi.pin("keys")
        self.store["home_keys"] = False
        self.home.fill()
        self.assertIsNone(sh.phone)

    def test_volume_everywhere_at_once(self):
        h = self.home
        self.assertTrue(until(lambda: h.sound.state))
        song = players.player("x", {"PlaybackStatus": "Playing", "Metadata": {"xesam:title": "One"}}, {})
        h.music._show(song)
        a, b = h.music.volume, h.strip.volume
        self.assertEqual((a.slider.get_value(), b.slider.get_value()), (40, 40))
        self.assertFalse(b.pick.get_visible())  # the music card has it
        self.assertEqual([x for x in self.did if x[0] == "volume"], [])  # showing it isn't changing it
        b.slider.set_value(55)
        self.assertEqual(a.slider.get_value(), 55)
        self.assertTrue(until(lambda: ("volume", 55) in self.did))
        a.mute.clicked()
        self.assertTrue(until(lambda: ("mute", True) in self.did))
        a.slider.set_value(60)  # turning it up means you want to hear it
        self.assertTrue(until(lambda: ("mute", False) in self.did))
        h.music._show(None)
        self.assertTrue(b.pick.get_visible())
        next(i for i in b.menu.get_children() if "TV" in (i.get_label() or "")).activate()
        self.assertTrue(until(lambda: ("to", "tv") in self.did))

    def test_the_volume_keys_right_after_the_slider(self):
        from pages import soundbox
        self.addCleanup(setattr, soundbox, "TOUCHED", soundbox.TOUCHED)
        soundbox.TOUCHED = 0.3
        s = self.home.sound
        self.assertTrue(until(lambda: s.state))
        self.home.strip.volume.slider.set_value(70)
        self.sound["pct"] = 20
        s.refresh()
        self.assertTrue(until(lambda: s.state["pct"] == 20 and self.home.strip.volume.slider.get_value() == 20, 3))

    def test_no_sound_no_volume(self):
        self.sound = None
        self.home.sound.refresh()
        self.assertTrue(until(lambda: not self.home.strip.volume.get_visible()))

    def test_a_number_that_changes_keeps_its_button(self):
        h, v = self.home, self.app.vitals
        self.store["home_no_nag"] = True
        v.notes = [(1, {"cpu_t": t}) for t in (95, 96, 97)]
        h.refresh()
        row = next(iter(h.rows.values()))
        self.assertIn("97", row.title.get_text())
        v.notes = [(1, {"cpu_t": t}) for t in (95, 96, 99)]
        h.refresh()
        self.assertIs(next(iter(h.rows.values())), row)
        self.assertIn("99", row.title.get_text())
        v.notes = []
        h.refresh()
        self.assertFalse(h.notes.get_visible())  # or it leaves a gap

    def test_still_running(self):
        h = self.home
        self.assertFalse(h.busy.get_visible())
        self.jobs = [("backups", ("Backup, 43% done", "This stops"))]
        h._show_busy()
        row = h.jobs["backups"]
        self.assertEqual((row.what.get_text(), row.how.get_text(), row.bar.get_value()), ("Backup", "43% done", 0.43))
        self.jobs = [("backups", ("Backup, 44% done", "This stops"))]
        h._show_busy()
        self.assertIs(h.jobs["backups"], row)
        self.assertEqual(row.how.get_text(), "44% done")
        self.jobs = [("wardrive", ("Wardriving", "The drive ends here"))]
        h._show_busy()
        self.assertEqual((list(h.jobs), h.jobs["wardrive"].how.get_text()), (["wardrive"], "Still running"))
        self.jobs = []
        h._show_busy()
        self.assertFalse(h.busy.get_visible())

    def test_someone_new_hears_hello_before_anything_scary(self):
        h = self.home
        self.store.update(home_new=True, home_since=int(time.time()))
        h.refresh()
        self.assertEqual((h.hi_card.get_visible(), h.notes.get_visible()), (True, False))
        h._met()
        self.assertEqual((h.hi_card.get_visible(), h.notes.get_visible()), (False, False))
        self.store["home_since"] -= 4 * 86400
        h.refresh()
        self.assertTrue(h.notes.get_visible())  # the reminder does come

    def test_gets_narrow_again(self):
        """The music beside your devices used to be the narrowest the window could be."""
        h = self.home
        h.music._show(players.player("x", {"PlaybackStatus": "Playing", "Metadata": {"xesam:title": "One"}}, {}))
        until(lambda: h.pair.get_orientation() == Gtk.Orientation.HORIZONTAL)
        self.assertLess(h.widget.get_preferred_width()[0], 900)
        self.win.resize(900, 820)
        self.assertTrue(until(lambda: self.win.get_size()[0] == 900 and h.pair.get_orientation() == Gtk.Orientation.VERTICAL))
        until(lambda: False, 0.1)
        self.assertLessEqual(h.body.get_preferred_width()[0], 900)

    def test_bigger_only_when_all_of_it_fits(self):
        h = self.home
        h._size = (1900, 1400)
        h._arrange()
        self.assertTrue(h.tall)
        h._size = (1900, 560)
        h._arrange()
        self.assertFalse(h.tall)

    def test_pins_and_questions_both_show_and_focus_stays(self):
        h = self.home
        h.door["system"].clicked()
        until(lambda: False, 0.1)
        h.keyed["page:drives"].grab_focus()
        hi.pin("drives")
        h.fill()
        self.assertIs(self.win.get_focus(), h.keyed["page:drives"])
        self.assertIn("pin:drives", h.keyed)
        self.assertTrue(h.shelf.tiles.get_visible() and h.ask.get_visible())

    def test_music_beside_the_devices_when_it_fits(self):
        import ui
        h = self.home
        across = lambda: h.pair.get_orientation() == Gtk.Orientation.HORIZONTAL  # noqa: E731
        h._arrange_pair(1300)
        self.assertFalse(across())  # no music, so your devices get the whole row
        song = players.player("x", {"PlaybackStatus": "Playing", "Metadata": {"xesam:title": "One"}}, {})
        h.music._show(song)
        for room, want in ((1400, True), (1120, True), (800, False)):  # (1120: the size the window starts at)
            h._arrange_pair(room)
            self.assertEqual(across(), want, (room, h.devices.least(), ui.chars_wide(h.widget, 1)))
            until(lambda: False, 0.05)
            self.assertLessEqual(h.pair.get_preferred_width()[0], room)
        h.music._show(None)
        self.assertTrue(until(lambda: not across()))  # by itself

    @staticmethod
    def cover(*colors):
        """A cover with stripes in these colors."""
        from gi.repository import GdkPixbuf
        data = bytes(c for y in range(48) for _x in range(48) for c in colors[y * len(colors) // 48])
        return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, False, 8, 48, 48, 48 * 3)

    def test_the_cover_lights_the_room(self):
        from pages import playerbox as pb
        blue, pink = pb.tint(self.cover((10, 20, 200), (10, 20, 200), (220, 30, 120)))
        self.assertTrue(blue[2] == 255 and blue[0] < 130, blue)
        self.assertTrue(pink[0] == 255 and pink[1] < 130, pink)
        self.assertIsNone(pb.tint(self.cover((0, 0, 0), (128, 128, 128), (255, 255, 255))))
        h = self.home
        h.music._show(players.player("x", {"PlaybackStatus": "Playing", "Metadata": {"xesam:title": "One"}}, {}))
        h.music._wear(self.cover((10, 20, 200)))
        self.assertIsNotNone(h._lit)
        self.assertIn(b"radial-gradient", h.light.css)
        h.music._show(None)
        self.assertIsNone(h._lit)  # back to the time of day
        h.music._show(players.player("x", {"PlaybackStatus": "Playing", "Metadata": {"xesam:title": "One"}}, {}))
        h.music._wear(self.cover((10, 20, 200)))
        self.store["home_glow"] = False
        h.fill()
        self.assertIsNone(h._lit)

    def test_albums_when_its_quiet(self):
        import albums as al
        import tempfile
        with tempfile.TemporaryDirectory() as top:
            for i in range(8):
                os.makedirs(f"{top}/Band/{i}")
                for t in "12":
                    open(f"{top}/Band/{i}/{t}.ogg", "w").close()
            self.store["music_dir"] = top
            h = self.home
            song = players.player("x", {"PlaybackStatus": "Playing", "Metadata": {"xesam:title": "One"}}, {})
            h.music.watch.start = h.music.refresh = lambda: None
            h.music.on = h.albums.on = h.music.asked = True
            h.music._show(song)
            h._music_moved()
            self.assertFalse(h.albums.widget.get_visible())
            h.music.flip.clicked()  # over to the albums while it plays
            self.assertTrue(until(lambda: h.albums.widget.get_visible() and len(h.albums.tiles) == 6))
            self.assertFalse(h.music.widget.get_visible())
            self.assertTrue(h.albums.back.get_visible())
            h.albums.back.clicked()
            self.assertTrue(h.music.widget.get_visible())
            self.assertFalse(h.albums.widget.get_visible())
            h.music._show(None)  # it stopped
            h._music_moved()
            self.assertTrue(h.albums.widget.get_visible())
            self.assertFalse(h.albums.back.get_visible())
            put_on = []
            info = types.SimpleNamespace(get_id=lambda: "p.desktop", get_display_name=lambda: "P")
            real = al.apps, al.play
            al.apps, al.play = lambda: [info], lambda _i, files, _c=None: put_on.append(files) or ""
            try:
                h.albums.tiles[0].widget.clicked()
                self.assertTrue(until(lambda: put_on))
            finally:
                al.apps, al.play = real
            self.assertEqual([os.path.basename(f) for f in put_on[0]], ["1.ogg", "2.ogg"])
            self.store["music_dir"] = "/media/nobody/Gone"
            h.albums.look(True)
            self.assertTrue(until(lambda: h.albums.slim and h.albums.drives.get_visible()))
            self.store["home_albums"] = False
            h.fill()
            self.assertFalse(h.albums.widget.get_visible())
            self.assertFalse(h.music.flip.get_visible())

    def test_text_is_readable_in_every_light(self):
        import colorsys

        def bright(c):
            r, g, b = ((x / 255 / 12.92 if x / 255 <= 0.03928 else ((x / 255 + 0.055) / 1.055) ** 2.4) for x in c)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b
        base, small = (0x15, 0x10, 0x12), (0xb8, 0xa7, 0xa5)
        for k in range(72):
            lamp = [c * 255 for c in colorsys.hsv_to_rgb(k / 72, 0.45, 1)]  # the palest we make them, right under the lamp
            behind = [0.2 * a + 0.8 * b for a, b in zip(lamp, base)]
            self.assertGreaterEqual((bright(small) + 0.05) / (bright(behind) + 0.05), 4.5, k)

    def test_the_line_of_the_day_swaps(self):
        h = self.home
        self.assertFalse(h.say.get_text().startswith("“"))
        h.say_btn.clicked()
        self.assertTrue(h.say.get_text().startswith("“"))
        self.assertTrue(self.store["home_sharp"])
        self.assertEqual(h.say_other.get_text(), "Kind")  # the button says what you'd get
        h.say_btn.clicked()
        self.assertFalse(h.say.get_text().startswith("“"))

    def test_hello(self):
        self.store.update(home_hellos=False, home_name="Sam")
        self.home.refresh()
        self.assertTrue(self.home.hello.get_text().endswith(", Sam"))
        self.store["home_name"] = ""
        self.home.refresh()
        self.assertNotIn(",", self.home.hello.get_text())

    def test_another_hello_only_when_you_come_back(self):
        h = self.home
        h.refresh()
        first = h._greeting
        h.refresh()
        self.assertEqual(h._greeting, first)  # not while you're looking at it
        h.hidden()
        h.shown()
        self.assertEqual(h._greeting, first)  # nor after a quick look at another page
        h.hidden()
        h._left -= 3600
        h.shown()
        self.assertNotEqual(h._greeting[0], first[0])

    def test_the_controllers_ring_shows_on_everything(self):
        """It was there on the category tiles and on USB drives, but their own look was painted over it, so it seemed stuck."""
        import padnav
        self.usb.append({"dev": "/dev/sdb1", "name": "Stick", "path": "/media/me/Stick"})
        look_of = Gtk.Settings.get_default()
        self.addCleanup(look_of.set_property, "gtk-enable-animations", look_of.get_property("gtk-enable-animations"))
        look_of.set_property("gtk-enable-animations", False)  # or the theme fades the ring in, and we look too early
        h = self.home
        h.shelf.look()
        h._open("devices")
        until(lambda: False, 0.3)
        whole = self.win.get_window()

        def look():
            until(lambda: False, 0.03)
            return Gdk.pixbuf_get_from_window(whole, 0, 0, whole.get_width(), whole.get_height())
        unseen, n = [], 0
        for w in list(padnav.inside(h.widget)):
            padnav.Nav._into_view(w)
            plain = look()
            w.get_style_context().add_class("pad-here")
            ring = look()
            w.get_style_context().remove_class("pad-here")
            x, y = w.translate_coordinates(self.win, w.get_allocated_width() // 2, 0)
            spot = [y * ring.get_rowstride() + d * ring.get_rowstride() + x * ring.get_n_channels() for d in range(-3, 4)]
            a, b = plain.get_pixels(), ring.get_pixels()
            n += 1
            if not any(abs(a[i] - b[i]) > 60 for i in spot if 0 <= i < len(a)):
                unseen.append(w.get_accessible().get_name() or type(w).__name__)
        self.assertGreater(n, 20)
        self.assertEqual(unseen, [])

    def test_headphones_on_their_cable_dont_ask_to_be_connected(self):
        """The same ones are paired too. Bluetooth is still there, in their menu."""
        def cable(**k):
            return {"card": "alsa_card.usb-x", "name": "ACCENTUM Plus", "kind": "headphones", "sink": "alsa_output.usb-x", "here": True, **k}
        self.objs.update(things(on=False))
        self.objs[CANS][bt.DEV]["Alias"] = "My cans"  # renamed: they still know their own name
        self.wired.append(cable())
        d, key = self.home.devices, "usb:alsa_card.usb-x"
        offers = lambda: [b.get_label() for b in d.offers.get_children()]  # noqa: E731
        d.refresh()
        self.assertTrue(until(lambda: key in d.cards))
        self.assertEqual(offers(), ["Connect Speaker", "+ Add a device"])
        self.assertTrue(d.cards[key].air.get_visible() and d.cards[key].more.get_visible())
        went = []
        d.connect = went.append
        d.cards[key].air.activate()
        self.assertEqual(went, [CANS])
        d.busy[CANS] = "Connecting"
        d._draw()
        self.assertEqual(d.cards[key].sub.get_text(), "Connecting…")
        d.busy.clear()
        for w, want in ((cable(sink="", here=False), "Connect My cans"),       # the cable only charges them
                        (cable(name="MOMENTUM 4"), "Connect My cans")):        # other headphones
            self.wired[:] = [w]
            d.refresh()
            self.assertTrue(until(lambda want=want: want in offers()), offers())
            self.assertFalse(d.cards[key].air.get_visible())

    def test_a_controller_on_a_charger(self):
        """It says so within seconds, and what it does then is in its menu."""
        power, core = [(45, "Discharging")], types.SimpleNamespace(READY={"ready-buzz": ("Buzz when it's full", "", {}, {})},
                                                                   is_ready=lambda cfg, rid: rid in cfg)
        hub = types.SimpleNamespace(cfg=set(), new_charge_event=lambda: self.went.append("new event"))
        hub.set_ready = lambda rid, on: (hub.cfg.add if on else hub.cfg.discard)(rid)
        self.app.embeds, self.app.open_page = {"ds4_win": hub, "ds4_core": core}, self.went.append
        self.objs[PAD][bt.DEV]["Name"] = "Wireless Controller"
        for name, fake in (("pad_power", lambda m: power[0] if m.endswith("02") else None), ("ds4_on_usb", lambda: False)):
            self.addCleanup(setattr, bt, name, getattr(bt, name))
            setattr(bt, name, fake)
        d = self.home.devices
        d.refresh()
        self.assertTrue(until(lambda: d.cards[PAD].sub.get_text() == "Battery 45%"))
        power[0] = (45, "Charging")
        d._look_at_cables()
        self.assertTrue(until(lambda: d.cards[PAD].sub.get_text() == "Charging from a USB charger · 45%"))
        self.assertTrue(d.cards[PAD].sub.get_style_context().has_class("ok"))
        buzz = d.cards[PAD].ready["ready-buzz"]
        buzz.activate()
        self.assertEqual(hub.cfg, {"ready-buzz"})
        hub.cfg.clear()  # switched off on the Controller page
        d._draw()
        self.assertFalse(buzz.get_active() or hub.cfg)
        next(i for i in d.cards[PAD].menu.get_children() if i.get_label() == "Something else…").activate()
        self.assertEqual(self.went[-2:], ["controller", "new event"])
        self.assertFalse(d.cards[CANS].ready)  # headphones don't have this
        power[0] = (100, "Full")
        d._look_at_cables()
        self.assertTrue(until(lambda: d.cards[PAD].sub.get_text() == "Full, still on a USB charger"))

    def test_a_controller_thats_only_half_paired(self):
        """Home says so and fixes it, instead of offering a Connect that can't work."""
        from pages.padfix import PadFix
        for name, fake in (("ds4_on_usb", lambda: False), ("pad_power", lambda _m: None)):
            self.addCleanup(setattr, bt, name, getattr(bt, name))
            setattr(bt, name, fake)
        d, sick = self.home.devices, self.objs[PAD][bt.DEV]
        self.assertFalse(d.broken.get_visible())
        sick.update(Name="Wireless Controller", Paired=False, Bonded=False, Trusted=True, Connected=False)
        d.refresh()
        self.assertTrue(until(d.broken.get_visible))
        self.assertNotIn("Connect DualShock 4", [b.get_label() for b in d.offers.get_children()])
        for name in ("start", "stop"):  # (no system bus here)
            self.addCleanup(setattr, bt.Agent, name, getattr(bt.Agent, name))
            setattr(bt.Agent, name, lambda _s: None)
        answers = ["unseen", RuntimeError("Bluetooth is off."), "works"]
        asked = []

        def again(address, say, stop, agent):
            asked.append(address)
            say("Found it. Pairing…")
            r = answers.pop(0)
            if isinstance(r, Exception):
                raise r
            sick["Bonded"] = r == "works"
            return r
        self.addCleanup(setattr, bt, "pair_again", bt.pair_again)
        bt.pair_again = again
        d.fix.clicked()
        w = PadFix.open_one
        d.fix.clicked()
        self.assertIs(PadFix.open_one, w)  # not two of them
        bt.ds4_on_usb = lambda: True
        w.go.clicked()
        self.assertIn("Unplug", w.now.get_text())
        self.assertFalse(asked)
        bt.ds4_on_usb = lambda: False
        for words in ("Didn't see it", "Bluetooth is off", "It works"):
            w.go.clicked()
            self.assertTrue(until(lambda: words in w.now.get_text() and not w.busy), words)  # noqa: B023
        self.assertEqual(asked, [sick["Address"]] * 3)
        self.assertFalse(w.go.get_visible())
        w.close_btn.clicked()
        self.assertIsNone(PadFix.open_one)
        self.assertTrue(until(lambda: not d.broken.get_visible()))

    def test_a_controllers_leftover_on_the_other_radio(self):
        """The same controller twice: the good one works as always, the leftover can only be forgotten."""
        ghost, good = "/org/bluez/hci1/dev_2", self.objs[PAD][bt.DEV]
        good.update(Name="Wireless Controller", Bonded=True, Trusted=True, Connected=False)
        self.objs["/org/bluez/hci1"] = {bt.ADAPTER: {"Address": "00:00:00:00:00:02", "Powered": True}}
        self.objs[ghost] = {bt.DEV: {**good, "Paired": False, "Bonded": False}}
        self.addCleanup(setattr, bt, "forget", bt.forget)
        bt.forget = lambda p: (self.did.append(("forget", p)), self.objs.pop(p))
        d = self.home.devices
        d.refresh()
        offered = lambda: [b.get_label() for b in d.offers.get_children()]  # noqa: E731
        self.assertTrue(until(lambda: "Connect DualShock 4" in offered()))
        self.assertEqual(offered().count("Connect DualShock 4"), 1)
        self.assertFalse(d.broken.get_visible())
        from pages.bluetooth import BluetoothPage
        self.app.embeds, self.app.status = {}, self.said.append
        page = BluetoothPage(self.app)
        page.refresh()
        self.assertTrue(until(lambda: {PAD, ghost} <= set(page.rows)))
        self.assertEqual([page.rows[p].btn.get_label() for p in (PAD, ghost)], ["Connect", "Forget"])
        page.rows[ghost].btn.clicked()
        self.assertTrue(until(lambda: ghost not in page.rows))
        self.assertEqual([x for x in self.did if x[0] in ("forget", "on")], [("forget", ghost)])
        self.assertIn(PAD, page.rows)

    def test_only_moods_go_under_your_devices(self):
        h = self.home
        h.strip.mood_box.set_visible(True)
        for sliders, home in ((True, h.body), (False, h.side), (True, h.body)):
            self.store["home_strip"] = sliders
            h.strip.refresh()
            h.strip.night.set_visible(False)
            h.strip.mood_box.set_visible(True)
            h.strip.settle()
            h._arrange()
            self.assertIs(h.strip.widget.get_parent(), home)
            self.assertEqual(h.strip.widget.get_style_context().has_class("card"), sliders)
        at = h.body.get_children().index
        self.assertEqual(at(h.strip.widget), at(h.pair) + 1)  # back where it was

    def test_chips_wrap(self):
        import ui
        f = ui.Flow(gap=10, row_gap=5)
        f.show()
        for wide in (100, 100, 100, 400):
            b = Gtk.Box(visible=True)
            b.set_size_request(wide, 20)
            f.put(b)
        self.assertEqual([[n for _w, n in line] for line in f._lines(330)], [[100, 100, 100], [400]])
        self.assertEqual([len(line) for line in f._lines(250)], [2, 1, 1])
        self.assertEqual(f.get_preferred_height_for_width(420)[0], 2 * 20 + 5)
        f.tiles[0].hide()
        self.assertEqual([len(line) for line in f._lines(250)], [2, 1])

    def test_the_last_tile_takes_the_rest(self):
        import ui
        t = ui.Tiles()
        for _ in range(4):
            t.put(Gtk.Box())
        spots = lambda: [tuple(t.child_get_property(w, k) for k in ("left-attach", "top-attach", "width")) for w in t.tiles]  # noqa: E731
        t.set_columns(2, first=2, fill=True)
        self.assertEqual(spots(), [(0, 0, 2), (0, 1, 1), (1, 1, 1), (0, 2, 2)])
        t.set_columns(3)
        self.assertEqual(spots(), [(0, 0, 1), (1, 0, 1), (2, 0, 1), (0, 1, 1)])

    def test_doors_say_whats_going_on(self):
        h = self.home
        self.app.vitals.notes.append((0, {"cpu_t": 50, "ram": 40}))
        h.refresh()
        self.assertEqual(h.door["system"].live.get_text(), "CPU 50°C · memory 40%")
        self.assertNotIn("CPU", h.live.get_text())  # said once
        self.assertEqual(h.door["devices"].live.get_text(), "2 connected")
        self.assertIn("2 connected", h.door["devices"].get_accessible().get_description())

    def test_no_big_square_without_a_cover(self):
        m = self.home.music
        m.cover.resize(240)
        m._wear(None)
        self.assertEqual(m.cover.get_size_request()[0], 96)
        m.cover.resize(176)
        self.assertEqual(m.cover.get_size_request()[0], 96)
        m._wear(self.cover((10, 20, 200)))
        self.assertEqual(m.cover.get_size_request()[0], 176)

    def test_resizing_moves_tiles_without_making_new_ones(self):
        h = self.home
        before = dict(h.keyed)
        for width in (700, 1900, 1000):
            h._width = width
            h._arrange()
        self.assertEqual(h.keyed, before)
        spots = [(h.doors.child_get_property(w, "left-attach"), h.doors.child_get_property(w, "top-attach")) for w in h.doors.tiles]
        self.assertEqual(len(set(spots)), len(spots))

    def test_screen_readers_hear_what_a_page_is_for(self):
        a = self.home.keyed["page:health"].get_accessible()
        self.assertEqual((a.get_name(), a.get_description()), ("Health", hi.ABOUT["health"]))

    def test_devices(self):
        d = self.home.devices
        self.assertEqual(list(d.cards), [CANS, PAD])
        self.assertTrue(d.cards[CANS].wide)
        self.assertIn("80%", d.cards[CANS].sub.get_text())
        self.assertTrue(d.rows["noise"].btns["anc"].get_active())
        self.assertTrue(d.rows["anc_strength"].widget.get_visible())
        self.assertFalse(d.rows["through_level"].widget.get_visible())
        d.rows["noise"].btns["through"].clicked()
        self.assertTrue(until(lambda: d.quick.state["noise"] == "through" and d.rows["through_level"].widget.get_visible()))
        self.assertEqual([b.get_label() for b in d.offers.get_children()], ["Connect Speaker", "+ Add a device"])
        d.offers.get_children()[0].clicked()
        self.assertTrue(until(lambda: ("on", OLD) in self.did))
        card = d.cards[PAD]
        self.objs = things(on=False)
        d.refresh()
        self.assertTrue(until(lambda: CANS not in d.cards))
        self.assertIsNone(d.quick.drv)
        self.assertIsNot(card, None)

    def test_which_devices_the_headphones_are_on(self):
        from pages import multibox
        d, asked = self.home.devices, []
        m, say = d.multi, {"yes": True}
        for name in ("sure", "sure_swap"):
            self.addCleanup(setattr, multibox, name, getattr(multibox, name))
            setattr(multibox, name, lambda *a, name=name: asked.append((name, a[1]["name"])) or say["yes"])
        look = lambda: [(b.get_label(), b.get_active(), b.get_sensitive()) for b in m.chips]  # noqa: E731
        self.assertTrue(until(lambda: m.widget.get_visible()))
        self.assertEqual(look(), [("✓ This PC", True, False), ("✓ My phone", True, True), ("Tablet", False, True)])
        self.assertIn("2 of 2", m.title.get_text())
        chips, fake = list(m.chips), PretendLine.fakes[0]
        # full: it swaps, but only if you say so
        say["yes"] = False
        m.chips[2].clicked()
        self.assertEqual((asked, look()[2]), ([("sure_swap", "My phone")], ("Tablet", False, True)))
        self.assertFalse([c for c, _p in fake.told if c in (0x1402, 0x1403)])
        say["yes"] = True
        m.chips[2].clicked()
        self.assertFalse(any(b.get_sensitive() for b in m.chips))  # one thing at a time
        self.assertTrue(until(lambda: look()[1:] == [("My phone", False, True), ("✓ Tablet", True, True)]))
        self.assertTrue(until(lambda: "Tablet connected instead of My phone." in self.said))
        # letting go, and there's room again
        m.chips[2].clicked()
        self.assertTrue(until(lambda: "1 of 2" in m.title.get_text() and m.chips[1].get_sensitive()))
        m.chips[1].clicked()
        self.assertTrue(until(lambda: look()[1] == ("✓ My phone", True, True)))
        self.assertEqual(asked[-1], ("sure", "Tablet"))
        self.assertEqual(m.chips, chips)  # the same buttons all along, so the controller's ring stays

    def test_a_device_that_doesnt_answer_can_be_tried_again(self):
        d = self.home.devices
        self.assertTrue(until(lambda: d.multi.widget.get_visible()))
        answers = [quick.Trouble("Tablet didn't answer."), None]

        def job(drv):
            a = answers.pop(0)
            if a:
                raise a
            return drv.state()
        d.quick.change(quick.DEVICES, job)
        self.assertTrue(until(lambda: d.trouble.get_visible() and d.again.get_visible()))
        d.again.clicked()
        self.assertTrue(until(lambda: not answers and not d.trouble.get_visible()))

    def test_changing_the_noise_later_keeps_the_devices(self):
        d = self.home.devices
        self.assertTrue(until(lambda: d.multi.widget.get_visible() and not d.quick.busy))
        d.quick.close()  # it let go
        d.rows["noise"].btns["off"].clicked()
        seen = []
        self.assertTrue(until(lambda: seen.append(d.multi.widget.get_visible()) or d.quick.state["noise"] == "off"))
        self.assertTrue(all(seen))

    def test_nothing_to_choose_no_row(self):
        d = self.home.devices
        self.assertTrue(until(lambda: d.multi.widget.get_visible()))
        PretendLine.fakes[0].known = {0: ["the-pc", 1]}
        d.quick._who = True
        d.quick._pump()
        self.assertTrue(until(lambda: not d.multi.widget.get_visible()))

    def test_whats_connected_always_gets_a_button(self):
        from pages import multibox
        devs = [{"place": i, "name": f"D{i}", "on": i in (0, 9), "here": i == 0} for i in range(10)]
        self.assertEqual([x["place"] for x in multibox.pick(devs)], [0, 1, 2, 3, 4, 9])

    def test_an_old_complaint_goes_away_when_it_works_after_all(self):
        def no(_p):
            raise GLib.Error("GDBus.Error:org.bluez.Error.Failed: br-connection-page-timeout")
        d, bt.connect = self.home.devices, no
        d.connect(OLD)
        self.assertTrue(until(lambda: d.note.get_visible() and "No answer" in d.note.get_text()))
        d.refresh()
        until(lambda: False, 0.2)
        self.assertTrue(d.note.get_visible())
        self.objs[OLD][bt.DEV]["Connected"] = True  # it called us instead
        d.refresh()
        self.assertTrue(until(lambda: OLD in d.cards and not d.note.get_visible()))

    def test_says_when_a_search_is_in_the_way_of_the_music(self):
        d = self.home.devices
        self.assertFalse(d.note.get_visible())
        self.objs[BT][bt.ADAPTER]["Discovering"] = True
        d.refresh()
        self.assertTrue(until(lambda: d.note.get_visible() and "stutter" in d.note.get_text()))
        self.objs[BT][bt.ADAPTER]["Discovering"] = False
        d.refresh()
        self.assertTrue(until(lambda: not d.note.get_visible()))

    def test_everything_on_one_row_when_it_fits(self):
        d = self.home.devices
        place = lambda p: tuple(d.tiles.child_get_property(d.cards[p], k) for k in ("left-attach", "top-attach", "width"))  # noqa: E731
        for room in (500, 900, 1120, 1400):
            d.arrange(room)
            (x, y, w), pad = place(CANS), place(PAD)
            self.assertEqual((x, y), (0, 0))
            self.assertTrue(pad[1] == 1 or pad[0] >= w, (room, pad))
            self.assertLessEqual(pad[0] + pad[2], d.tiles.columns)
        self.assertEqual(place(PAD)[1], 0)

    def test_coming_back_soon_does_not_ask_again(self):
        self.home.hidden()
        lines = len(PretendLine.fakes)
        self.home.shown()
        until(lambda: False, 0.4)
        self.assertEqual(len(PretendLine.fakes), lines)
        self.home.devices.rows["noise"].btns["off"].clicked()
        self.assertTrue(until(lambda: self.home.devices.quick.state["noise"] == "off"))

    def test_leaving_home_lets_go_of_the_headphones(self):
        self.home.hidden()
        self.assertIsNone(self.home.devices.quick.drv)


if __name__ == "__main__":
    unittest.main()
