"""python3 -m unittest discover tests   (the Wi-Fi around you, in the Lab. No radios needed)"""
import os
import sys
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
import airwaves as aw  # noqa: E402

LINK = "Connected to 00:00:00:00:00:01 (on in0)\n\tSSID: Sam\\xe2\\x80\\x99s caf\\xc3\\xa9\n\tfreq: 5745.0\n\tsignal: -52 dBm\n"
HEARD = ("*:Sam\u2019s caf\u00e9:5745 MHz:80:WPA2\n :Sam\u2019s caf\u00e9:2437 MHz:90:WPA2\n"
         " :Hotel:5180 MHz:40:\n :Hotel:2412 MHz:62:\n :A\\:B\\\\:6135 MHz:75:WPA3\n ::2412 MHz:20:WPA2\n ::2412 MHz:25:WPA2\nrubbish\n")


class Air(unittest.TestCase):
    def ask(self, answers):
        self.cmds = []

        def run(cmd, **_kw):
            self.cmds.append(" ".join(cmd))
            return next(((0, v, "") for k, v in answers.items() if k in self.cmds[-1]), (1, "", "no"))
        with mock.patch.object(aw.su, "run", run):
            return aw.look()

    def test_you_and_the_others(self):
        r = self.ask({"DEVICE,TYPE": "usb0:wifi:unmanaged\nin0:wifi:connected\nlo:loopback:unmanaged\n", "dev in0 link": LINK, "ifname in0": HEARD})
        self.assertEqual(r["on"], {"name": "Sam\u2019s caf\u00e9", "dbm": -52, "signal": 80, "band": "5", "channel": 149})
        self.assertEqual([(n["name"], n["signal"], n["bands"], n["points"], n["open"]) for n in r["nets"]],
                         [("A:B\\", 75, ["6"], 1, False), ("Hotel", 62, ["2.4", "5"], 2, True), ("", 25, ["2.4"], 2, False)])
        self.assertFalse(any("usb0" in c for c in self.cmds))        # it's parked, so it hears nothing
        self.assertFalse(any("--rescan yes" in c for c in self.cmds))  # looking isn't scanning

    def test_not_connected_off_or_nothing(self):
        r = self.ask({"DEVICE,TYPE": "in0:wifi:disconnected\n", "dev in0 link": "Not connected.\n", "ifname in0": " :Hotel:2412 MHz:62:\n"})
        self.assertEqual((r["card"], r["on"], len(r["nets"])), ("in0", None, 1))
        self.assertEqual(self.ask({"DEVICE,TYPE": "in0:wifi:unavailable\n"}), {"card": "", "on": None, "nets": []})
        self.assertIsNone(self.ask({"DEVICE,TYPE": "eth0:ethernet:connected\n"}))
        self.assertIsNone(self.ask({}))

    def test_without_iw(self):
        on = self.ask({"DEVICE,TYPE": "in0:wifi:connected\n", "ifname in0": HEARD})["on"]
        self.assertEqual((on["name"], on["dbm"], on["signal"]), ("Sam\u2019s caf\u00e9", None, 90))

    def test_words(self):
        self.assertEqual([aw.percent(d) for d in (-30, -40, -70, -100, -110)], [100, 100, 50, 0, 0])
        self.assertEqual([aw.grade(p)[0] for p in (100, 75, 60, 45, 30, 0)], ["Excellent", "Excellent", "Good", "Okay", "Weak", "Rough"])
        self.assertEqual([aw.channel(m) for m in (2412, 2484, 5745, 6135)], [1, 14, 149, 37])
        self.assertEqual(aw.tidy("a\nb\t"), "a b")


@unittest.skipUnless(SCREEN, "needs a screen")
class Box(unittest.TestCase):
    def setUp(self):
        from pages.airbox import AirBox
        self.jobs = []
        p = mock.patch.object(aw.su, "background", lambda work, done: self.jobs.append((work, done)))
        p.start()
        self.addCleanup(p.stop)
        self.box = AirBox(types.SimpleNamespace(open_page=None))
        self.box.in_front = lambda: True

    def net(self, name, signal=50, **kw):
        return {"name": name, "signal": signal, "bands": ["5"], "points": 1, "open": False, "on": False, **kw}

    def texts(self):
        return [w.get_text() for w in reversed(self.box.grid.get_children()) if isinstance(w, Gtk.Label) and w.get_text()]

    def test_shows_you_and_the_rest(self):
        self.assertFalse(self.box.get_visible())
        on = {"name": "Home", "dbm": -40, "signal": 100, "band": "5", "channel": 149}
        self.box.show_seen({"card": "in0", "on": on, "nets": [self.net(f"N{i}") for i in range(8)] + [self.net("", 9, points=3)]})
        self.assertTrue(self.box.get_visible())
        self.assertEqual((self.box.name.get_text(), self.box.dbm.get_text()), ("Home", "100%  \u00b7  -40 dBm"))
        self.assertIn("Connected \u00b7 Excellent", self.box.line.get_text())
        self.assertTrue(self.box.bar.get_style_context().has_class("q-excellent"))
        self.assertTrue(self.box.count.get_text().startswith("11 other networks"))
        self.assertNotIn("N7", self.texts())
        self.box.more.clicked()
        self.assertIn("N7", self.texts())
        self.assertIn("3 hidden networks", self.texts())
        self.box.show_seen({"card": "in0", "on": None, "nets": [self.net("Cafe", open=True)]})
        self.assertEqual(self.box.name.get_text(), "Not connected")
        self.assertIn("no password", self.texts())
        self.assertFalse(self.box.more.get_visible())
        self.box.show_seen(None)
        self.assertFalse(self.box.get_visible())

    def test_scans_when_you_open_it_and_not_all_the_time(self):
        seen = {"card": "in0", "on": None, "nets": []}
        self.box.refresh()
        self.box.refresh()
        self.assertEqual(len(self.jobs), 1)      # one at a time
        self.jobs.pop()[1](seen)
        self.assertEqual(self.box.count.get_text(), "Listening\u2026")
        self.assertFalse(self.box.scan_btn.get_sensitive())
        self.jobs.pop()[1](True)                 # the scan is done, so it looks again
        self.assertTrue(self.box.scan_btn.get_sensitive())
        self.jobs.pop()[1](seen)
        self.assertEqual(self.jobs, [])          # and doesn't scan again right away
        self.assertEqual(self.box.count.get_text(), "Nobody else in range.")
        self.box._scanned -= 100
        self.box.refresh()
        self.jobs.pop()[1](seen)
        self.assertEqual(len(self.jobs), 1)
        self.jobs.pop()[1](OSError("a failed scan"))
        self.assertTrue(self.box.scan_btn.get_sensitive())

    def test_leaves_the_radio_alone(self):
        """One card for Wi-Fi and Bluetooth: a scan makes your music stutter."""
        seen = {"card": "in0", "on": None, "nets": []}
        self.box.in_front = lambda: False        # minimized, with the Lab open
        self.box.refresh()
        self.jobs.pop()[1](seen)
        self.assertEqual(self.jobs, [])
        self.box.in_front = lambda: True         # headphones on
        self.box.refresh()
        self.jobs.pop()[1](dict(seen, ears=True))
        self.assertEqual(self.jobs, [])
        self.assertIn("only when you ask", self.box.count.get_text())
        self.box.scan_btn.clicked()              # but you're the boss
        self.assertEqual(len(self.jobs), 1)
        self.jobs.pop()[1](True)
        self.jobs.pop()[1](seen)                 # headphones off again
        self.assertNotIn("only when you ask", self.box.count.get_text())

    def test_minimized_isnt_in_front(self):
        del self.box.in_front
        self.assertFalse(self.box.in_front())

    def test_knows_when_you_listen_over_bluetooth(self):
        sink = "0000110b-0000-1000-8000-00805f9b34fb"
        for d, want in (({"Connected": True, "UUIDs": [sink]}, True), ({"Connected": False, "UUIDs": [sink]}, False),
                        ({"Connected": True, "Name": "Wireless Controller"}, False)):
            with mock.patch.object(aw.bt, "objects", lambda d=d: {"/org/bluez/hci0": {}, "/org/bluez/hci0/dev_1": {aw.bt.DEV: d}}):
                self.assertEqual(aw.ears(), want)
        with mock.patch.object(aw.bt, "objects", side_effect=OSError("no bluetooth")):
            self.assertFalse(aw.ears())


@unittest.skipUnless(SCREEN, "needs a screen")
class Searching(unittest.TestCase):
    def test_a_stop_that_came_too_early_still_counts(self):
        """Stopping before the search had started left the radio searching until you quit."""
        from pages import bluetooth, headphones
        for page, go, stop in ((bluetooth, bluetooth.BluetoothPage.search, "stop_search"), (headphones, headphones.HeadphonesPage._find, "_stop_finding")):
            jobs, did = [], []
            me = mock.MagicMock(finding=None, busy={}, _round=0, d={}, searching=None)
            with mock.patch.object(page.su, "background", lambda work, done=None: jobs.append((work, done))), \
                    mock.patch.object(page.bt, "search", lambda _r, on: did.append(on)), \
                    mock.patch.object(page.bt, "adapter_of", lambda p: p), mock.patch.object(page.GLib, "timeout_add", lambda *_a: 7):
                go(me)
                work, done = jobs.pop()
                me.finding = None                # you left the page
                work()
                done(None)
                jobs.pop()[0]()
                self.assertEqual(did, [True, False], stop)


if __name__ == "__main__":
    unittest.main()
