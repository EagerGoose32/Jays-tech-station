"""python3 -m unittest discover tests   (Wi-Fi Hub: scanning, and what it says about Bluetooth. No radios needed)"""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "addons", "wifi-hub"))
sys.path.insert(0, os.path.join(ROOT, "app"))
import gi  # noqa: E402

try:
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gtk
    SCREEN = Gtk.init_check(None)[0] and Gdk.Screen.get_default() is not None
except (ValueError, ImportError):
    SCREEN = False
import hubcore as hub  # noqa: E402

HOME_AP = "*:1E\\:78\\:8B\\:00\\:00\\:01:The Spot:149:5745 MHz:100:WPA2\n"
HOTEL_AP = " :00\\:19\\:92\\:00\\:00\\:02:Hotel:165:5825 MHz:59:WPA2\n"
OBJS = {"/org/bluez/hci0": {"org.bluez.Adapter1": {"Address": "00:00:00:00:00:01", "Powered": False}},
        "/org/bluez/hci2": {"org.bluez.Adapter1": {"Address": "00:00:00:00:00:02", "Powered": True}},
        "/org/bluez/hci2/dev_1": {"org.bluez.Device1": {"Adapter": "/org/bluez/hci2", "Alias": "Phone", "Paired": True}},
        "/org/bluez/hci2/dev_2": {"org.bluez.Device1": {"Adapter": "/org/bluez/hci2", "Alias": "Headphones", "Paired": True,
                                                        "Connected": True}},
        "/org/bluez/hci2/dev_3": {"org.bluez.Device1": {"Adapter": "/org/bluez/hci2", "Alias": "Somebody's tag",
                                                        "ManufacturerData": {76: [16, 5]}}}}


class Scan(unittest.TestCase):
    def scan(self, *answers, **kw):
        answers, self.cmds = list(answers), []
        with mock.patch.object(hub, "run", lambda cmd, timeout=0: self.cmds.append(cmd) or answers.pop(0)):
            return hub.scan("wlan0", **kw)

    def test_waits_for_the_card_to_finish(self):
        aps, err = self.scan((0, HOTEL_AP + HOME_AP, ""))
        self.assertIsNone(err)
        self.assertEqual([a["ssid"] for a in aps], ["The Spot", "Hotel"])
        self.assertEqual(aps[0]["bssid"], "1e:78:8b:00:00:01")
        self.assertEqual(self.cmds[0][-2:], ["--rescan", "yes"])

    def test_no_new_scan_then_the_last_one(self):
        aps, err = self.scan((1, "", "busy"), (0, HOME_AP, ""))
        self.assertEqual((len(aps), err), (1, None))
        self.assertEqual(self.scan((1, "", "busy"), (1, "", "gone")), ([], "busy"))

    def test_never_with_a_parked_card(self):
        dev, parked = {"usb": "usb0", "onboard": "in0"}, {"state": "unmanaged"}
        self.assertEqual(hub.scan_iface(dev, {"usb0": parked, "in0": {"state": "disconnected"}}), "in0")
        self.assertEqual(hub.scan_iface(dev, {"usb0": {"state": "disconnected"}, "in0": parked}), "usb0")
        self.assertIsNone(hub.scan_iface(dev, {"usb0": parked, "in0": parked}))
        self.assertIsNone(hub.scan_iface({"usb": None, "onboard": None}, {}))

    def test_names_the_way_people_write_them(self):
        link = hub.parse_iw_link("Connected to 00:00:00:00:00:01 (on wlan0)\n\tSSID: Jay\\xe2\\x80\\x99s caf\\xc3\\xa9\n")
        self.assertEqual(link["ssid"], "Jay\u2019s caf\u00e9")
        self.assertEqual(hub.split_terse("a\\:b:ends in a slash\\\\:c:"), ["a:b", "ends in a slash\\", "c", ""])


class Bluetooth(unittest.TestCase):
    def test_a_tag_nearby_doesnt_hide_your_headphones(self):
        with mock.patch.object(hub, "bluez_objects", lambda: OBJS):
            adapters, devices = hub.bluez_info()
        self.assertTrue(adapters["hci2"]["powered"])
        self.assertEqual([d["name"] for d in hub.paired_on("hci2", devices)], ["Headphones", "Phone"])
        self.assertEqual(hub.paired_on("hci0", devices), [])

    def test_no_answer_isnt_off(self):
        with mock.patch.object(hub, "bluez_objects", side_effect=RuntimeError("no BlueZ")):
            self.assertEqual(hub.bluez_info(), (None, []))


@unittest.skipUnless(SCREEN, "needs a screen")
class Window(unittest.TestCase):
    def setUp(self):
        import embed
        with mock.patch.object(embed, "WIFI_DIR", os.path.join(ROOT, "addons", "wifi-hub")):
            mod, self.core = embed.load_wifi()
        self.cfg, self.scans = dict(self.core.DEFAULTS, bt_mode="onboard"), []
        p = mock.patch.object(self.core, "load_config", lambda: dict(self.cfg))
        p.start()
        self.addCleanup(p.stop)
        self.win = mod.HubWindow()
        self.addCleanup(self.win.destroy)
        self.win.disconnect_by_func(Gtk.main_quit)
        self.win.on_scan = lambda rescan=True: self.scans.append(self.win.scan_iface)

    def see(self, ssid, bssid, bluez=({}, [])):
        on = {"connected": True, "ssid": ssid, "bssid": bssid, "signal": -40}
        self.win.show_seen({"dev": {"usb": None, "onboard": "in0"}, "states": {"in0": {"state": "connected"}}, "bluez": bluez,
                            "links": {"usb": {"connected": False}, "onboard": on},
                            "bt": {"usb": None, "onboard": {"hci": "hci2", "hard": False, "soft": False}}})

    def rows(self):
        return [r.get_child().get_text() for r in self.win.ap_list.get_children()]

    def test_another_network_another_list(self):
        self.see("Hotel", "aa")
        self.see("Hotel", "aa")
        self.assertEqual(self.scans, ["in0"])
        ap = {"in_use": True, "bssid": "aa", "ssid": "Hotel", "chan": "1", "band": "5 GHz", "signal": 50}
        self.win._scan_done([ap, dict(ap, bssid="cc", in_use=False)], None, "in0")
        self.assertIn("\u25cf", self.rows()[0])
        self.see("Hotel", "cc")  # you walked to the other one: the dot comes along
        self.assertNotIn("\u25cf", self.rows()[0])
        self.assertIn("\u25cf", self.rows()[1])
        self.see("The Spot", "bb")
        self.assertEqual(self.scans, ["in0", "in0"])
        self.assertFalse(any("Hotel" in r for r in self.rows()))

    def test_a_failed_scan_says_so_by_the_list(self):
        self.see("Hotel", "aa")
        self.win._scan_done([], "no luck", "in0")
        self.assertIn("no luck", self.win.scan_note.get_text())
        self.assertTrue(self.win.scan_btn.get_sensitive())

    def test_what_it_says_about_bluetooth(self):
        text = self.win.bt_rows["onboard"].get_text
        with mock.patch.object(self.core, "bluez_objects", lambda: OBJS):
            self.see("Hotel", "aa", self.core.bluez_info())
        self.assertIn("Headphones (connected), Phone", text())
        self.see("Hotel", "aa", (None, []))
        self.assertIn("isn't answering", text())
        self.assertNotIn("nothing", text())

    def test_follows_the_bluetooth_page(self):
        self.see("Hotel", "aa")
        self.cfg["bt_mode"] = "both"
        with mock.patch.object(self.core, "bt_apply", side_effect=AssertionError("only show it")):
            self.see("Hotel", "aa")
        self.assertTrue(self.win.bt_radios["both"].get_active())


class Radios(unittest.TestCase):
    """Two radios: hci0 on the USB adapter, hci2 built in."""
    USB, IN = "00:00:00:00:00:01", "00:00:00:00:00:02"

    def setUp(self):
        self.cfg = dict(hub.DEFAULTS, bt_off={})
        self.radio = {"usb": {"hci": "hci0", "rfkill": 1, "soft": False, "hard": False},
                      "onboard": {"hci": "hci2", "rfkill": 2, "soft": False, "hard": False}}
        self.on, self.cmds, self.works, self.told = {"hci0": True, "hci2": True}, [], True, []
        self.devices = [{"adapter": "hci0", "name": "Wireless Controller", "paired": True, "connected": True}]
        for name, fake in (("load_config", lambda: dict(self.cfg)), ("read_config", lambda: dict(self.cfg)),
                           ("update_config", lambda **kw: self.cfg.update(kw)),
                           ("bt_detect", lambda cfg=None: self.radio), ("bluez_info", self.info), ("run", self.run_),
                           ("log", lambda m: self.told.append(m)), ("notify", lambda t, _b: self.told.append(t))):
            p = mock.patch.object(hub, name, fake)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(hub.time, "sleep", lambda _s: None)
        p.start()
        self.addCleanup(p.stop)
        self.keeper, self.now = hub.BtKeeper(), 1000.0

    def info(self):
        return {h: {"address": self.USB if h == "hci0" else self.IN, "powered": on} for h, on in self.on.items()}, self.devices

    def run_(self, cmd, timeout=0):
        self.cmds.append(cmd)
        if cmd[1] == "set-property" and self.works:
            self.on[cmd[3].rsplit("/", 1)[1]] = True
        if cmd[0] == "rfkill":
            next(c for c in self.radio.values() if str(c["rfkill"]) == cmd[2])["soft"] = cmd[1] == "block"
        return 0, "", ""

    def rounds(self, n=1):
        for _ in range(n):
            self.now += 3
            self.keeper.step(self.cfg, self.radio, *self.info(), now=self.now)

    # picking which ones to use
    def test_both_on_means_both_on(self):
        self.on["hci0"] = False                     # not blocked, just off
        self.cfg["bt_off"] = {self.USB: 1.0}
        self.assertTrue(hub.bt_apply("both")[0])
        self.assertTrue(self.on["hci0"])
        self.assertEqual(self.cfg["bt_off"], {})

    def test_says_so_if_it_stays_off_and_keeps_the_other(self):
        self.on["hci0"], self.works = False, False
        ok, msg = hub.bt_apply("usb")
        self.assertFalse(ok)
        self.assertIn("didn't switch on", msg)
        self.assertFalse(self.radio["onboard"]["soft"])

    def test_nothing_to_do_does_nothing(self):
        self.assertTrue(hub.bt_apply("both")[0])
        self.assertEqual(self.cmds, [])

    def test_only_one(self):
        self.assertTrue(hub.bt_apply("onboard")[0])
        self.assertEqual([c["soft"] for c in self.radio.values()], [True, False])

    # one that goes off by itself
    def test_comes_back_after_the_controller_took_it_down(self):
        self.rounds(2)
        self.on["hci0"], self.devices = False, []
        self.rounds()
        self.assertFalse(self.on["hci0"])           # maybe it's only starting up
        self.rounds()
        self.assertTrue(self.on["hci0"])
        self.assertIn("Wireless Controller", self.told[-1])

    def test_also_with_another_number(self):
        self.rounds()
        del self.on["hci0"]
        self.rounds()
        self.on["hci0"] = False
        self.rounds(2)
        self.assertTrue(self.on["hci0"])

    def test_off_on_purpose_stays_off(self):
        def by_hand():
            hub.bt_note_off(self.USB, True)
            self.cfg["bt_off"][self.USB] = self.now
        for why in (by_hand, lambda: self.on.update(hci2=False), lambda: self.radio["usb"].update(soft=True),
                    lambda: self.cfg.update(bt_mode="onboard")):
            self.setUp()
            self.rounds()
            why()
            self.on["hci0"] = False
            self.rounds(5)
            self.on["hci2"] = True                  # and it's not a surprise later either
            self.rounds(5)
            self.assertFalse(self.on["hci0"])

    def test_a_note_goes_away_once_its_on_again(self):
        self.cfg["bt_off"] = {self.USB: self.now}
        self.rounds(2)
        self.assertIn(self.USB, self.cfg["bt_off"])  # written just before it goes off
        self.rounds(10)
        self.assertEqual(self.cfg["bt_off"], {})

    def test_gives_up_and_says_so_once(self):
        self.rounds()
        self.on["hci0"], self.works = False, False
        self.rounds(20)
        self.assertEqual(len([c for c in self.cmds if c[1] == "set-property"]), 3)
        self.assertEqual(len([t for t in self.told if t == "USB adapter Bluetooth keeps going off"]), 1)

    def test_no_answer_is_not_off(self):
        self.rounds()
        self.keeper.step(self.cfg, self.radio, None, [], now=self.now + 3)
        self.assertEqual(self.cmds, [])


if __name__ == "__main__":
    unittest.main()
