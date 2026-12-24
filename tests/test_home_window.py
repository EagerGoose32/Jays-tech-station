"""python3 -m unittest discover tests   (the Home page itself and its headphone buttons. Needs a screen; skipped without one:
xvfb-run python3 -m unittest discover tests)"""
import os
import socket
import sys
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
import layout  # noqa: E402
import players  # noqa: E402
import sysutil as su  # noqa: E402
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

    def register(self):
        pass

    def open(self, _path):
        if PretendLine.fail:
            raise hl.Trouble(PretendLine.fail)
        a, b = socket.socketpair()
        fake = Accentum(b.fileno())
        fake.end = b
        PretendLine.fakes.append(fake)
        return hl.Link(a.detach())

    def close(self):
        pass


class Settings(unittest.TestCase):
    """Settings kept in memory, and a pretend Bluetooth."""

    def setUp(self):
        self.store, self.objs, self.did = {}, things(), []
        PretendLine.fakes, PretendLine.fail = [], None
        for mod, name, new in ((su, "conf_get", lambda k, d=None: self.store.get(k, d)), (su, "conf_set", self.store.__setitem__),
                               (bt, "objects", lambda: self.objs), (bt, "connect", lambda p: self.did.append(("on", p))),
                               (bt, "disconnect", lambda p: self.did.append(("off", p))),
                               (bt.Watcher, "start", lambda _s: None), (quick, "Line", PretendLine),
                               (players, "everyone", list), (players.Watcher, "start", lambda _s: None)):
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

    def test_leaving_while_it_opens(self):
        q = self.use()
        q.open()
        q.close()
        until(lambda: False, 0.5)
        self.assertIsNone(q.drv)

    def test_the_next_one_waits_for_the_last_ones_goodbye(self):
        """Home → Headphones page: the first line's 'unregister' must not land after the second one's 'register'."""
        said, slow = [], threading.Event()

        def call(_path, _iface, method, *_a, **_k):
            if method == "UnregisterProfile":
                slow.wait(2)
            said.append(method)
            if method == "ConnectProfile":
                raise GLib.Error("stop here")
        self.addCleanup(setattr, bt, "call", bt.call)
        bt.call = call
        fake_bus = types.SimpleNamespace(register_object=lambda *_a: 7, unregister_object=lambda *_a: None)
        self.addCleanup(setattr, bt, "bus", bt.bus)
        bt.bus = lambda: fake_bus
        one, two = hl.Line("u1"), hl.Line("u2")
        one.register()
        one.close()
        two.register()
        out = []
        su.background(lambda: two.open(CANS), out.append)
        until(lambda: False, 0.3)
        self.assertEqual(said, [])
        slow.set()
        self.assertTrue(until(lambda: out))
        self.assertEqual(said, ["UnregisterProfile", "RegisterProfile", "ConnectProfile"])
        two.close()
        self.assertTrue(until(lambda: said[-1] == "UnregisterProfile"))


@unittest.skipUnless(SCREEN, "needs a screen")
class Home(Settings):
    def setUp(self):
        super().setUp()
        import ui
        from pages.home import HomePage
        self.went, self.said = [], []
        win = self.win = Gtk.Window()
        win.set_default_size(1180, 820)
        app = types.SimpleNamespace(win=win, page=lambda _p: None, open_page=self.went.append, say=self.said.append,
                                    vitals=types.SimpleNamespace(notes=[], full=False), space=types.SimpleNamespace(drives=[], low=[]))
        import space
        self.addCleanup(setattr, space, "notices", space.notices)
        space.notices = lambda _s: []
        ids = [p for g in layout.DEFAULT for p in g["pages"]]
        win.pages = {p: types.SimpleNamespace(title=p.title()) for p in ids}
        win.groups, win.hidden_pages, win.go = layout.load(ids), set(), self.went.append
        ui.install_css()
        self.home = HomePage(app)
        win.add(self.home.widget)
        self.home.fill()
        win.show_all()
        self.home.shown()
        self.addCleanup(win.destroy)
        self.addCleanup(self.home.hidden)
        self.assertTrue(until(lambda: self.home.devices.quick.state and self.home.devices.rows))

    def open_doors(self):
        return [k for k, (card, _t) in self.home.room.items() if card.get_visible()]

    def test_one_door_at_a_time_and_it_is_remembered(self):
        h = self.home
        self.assertEqual(self.open_doors(), [])
        h.door["devices"].clicked()
        self.assertEqual(self.open_doors(), ["devices"])
        tile = h.keyed["page:mouse"]
        h.door["system"].clicked()
        self.assertEqual((self.open_doors(), self.store["home_door"]), (["system"], "system"))
        self.assertIs(h.keyed["page:mouse"], tile)  # shown and hidden, not made again
        h.fill()
        self.assertEqual(self.open_doors(), ["system"])
        h.door["system"].clicked()
        self.assertEqual((self.open_doors(), self.store["home_door"]), ([], None))
        h.keyed["page:mouse"].clicked()
        self.assertEqual(self.went, ["mouse"])

    def test_pins_and_questions_both_show_and_focus_stays(self):
        h = self.home
        h.door["system"].clicked()
        until(lambda: False, 0.1)
        h.keyed["page:drives"].grab_focus()
        hi.pin("drives")
        h.fill()
        self.assertIs(self.win.get_focus(), h.keyed["page:drives"])
        self.assertIn("pin:drives", h.keyed)
        self.assertEqual(len(h.quick.get_children()), 3)  # the pins, a heading, the questions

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

    def test_hello(self):
        self.assertTrue(self.home.hello.get_text().startswith("Good "))
        self.store["home_name"] = "Sam"
        self.home.refresh()
        self.assertTrue(self.home.hello.get_text().endswith(", Sam"))
        self.store["home_name"] = ""
        self.home.refresh()
        self.assertNotIn(",", self.home.hello.get_text())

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
