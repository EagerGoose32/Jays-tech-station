"""python3 -m unittest discover tests   (no Bluetooth needed: sorting devices, and explaining what went wrong)"""
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "app"))
import btdev as bt  # noqa: E402

A = "/org/bluez/hci0"


def dev(n, **props):
    return f"{A}/dev_{n}", {bt.DEV: {"Address": f"AA:BB:CC:00:00:0{n}", **props}}


class Devices(unittest.TestCase):
    def test_yours_and_others(self):
        objs = dict([dev(1, Name="Zed", Paired=True), dev(2, Name="Buds", Paired=True, Connected=True),
                     dev(3, Name="Far", RSSI=-90), dev(4, Name="Near", RSSI=-40), dev(5, Alias="AA-BB-CC-00-00-05", RSSI=-20),
                     dev(6, Name="Gone"), dev(7, Name="Watch", Bonded=True)])
        objs[f"{A}/dev_2"]["org.bluez.Battery1"] = {"Percentage": 63}
        mine, others = bt.devices(objs)
        self.assertEqual([d["Name"] for _p, d, _b in mine], ["Buds", "Watch", "Zed"])       # connected first
        self.assertEqual(mine[0][2], [("Battery", 63, False)])
        self.assertEqual([bt.name_of(d) for _p, d, _b in others], ["Near", "Far", "AA-BB-CC-00-00-05"])  # nameless last

    def test_battery_zero_is_a_level(self):
        self.assertEqual(bt.battery({"Connected": True}, 0), [("Battery", 0, False)])
        self.assertEqual(bt.battery({"Connected": True, "Address": "AA:BB:CC:00:00:99"}), [])

    def test_names(self):
        self.assertFalse(bt.has_name({"Name": "AA-BB-CC-00-00-01", "Address": "AA:BB:CC:00:00:01"}))
        self.assertFalse(bt.has_name({"Alias": "x"}))
        self.assertEqual(bt.name_of({"Name": "Wireless Controller"}), "DualShock 4")
        self.assertEqual(bt.name_of({"Name": "Wireless Controller", "Alias": "Red pad"}), "Red pad")

    def test_drawings_and_battery_words(self):
        self.assertEqual(bt.drawing_of({"Icon": "audio-headset"}), "headphones")
        self.assertEqual(bt.drawing_of({"Name": "Wireless Controller"}), "gamepad-2")
        self.assertEqual(bt.drawing_of({"Name": "Thing"}), "bluetooth")
        for n in [*bt.DRAWN.values(), "bluetooth"]:
            self.assertTrue(os.path.exists(os.path.join(ROOT, "app", "icons", n + ".svg")), n)
        self.assertEqual(bt.battery_text([("Battery", 80, True)]), "80% ⚡")
        self.assertEqual(bt.battery_text([("Left", 80, False), ("Right", 75, False)]), "Left 80% · Right 75%")

    def test_adapter_of(self):
        self.assertEqual(bt.adapter_of(f"{A}/dev_1"), A)


class Explain(unittest.TestCase):
    def test_plain_english(self):
        for err, word in (("GDBus.Error:org.bluez.Error.Failed: br-connection-page-timeout", "No answer"),
                          ("GDBus.Error:org.bluez.Error.Failed: br-connection-profile-unavailable", "sound system"),
                          ("GDBus.Error:org.bluez.Error.Failed: br-connection-key-missing", "Forget"),
                          ("GDBus.Error:org.bluez.Error.AuthenticationCanceled: Authentication Canceled", "cancelled"),
                          ("GDBus.Error:org.bluez.Error.AuthenticationTimeout: Authentication Timeout", "gave up"),
                          ("GDBus.Error:org.bluez.Error.AuthenticationRejected: Authentication Rejected", "turned this PC away"),
                          ("GDBus.Error:org.bluez.Error.ConnectionAttemptFailed: Page Timeout", "No answer"),
                          ("GDBus.Error:org.bluez.Error.InProgress: Operation already in progress", "already working"),
                          ("GDBus.Error:org.bluez.Error.NotReady: Resource Not Ready", "radio is off"),
                          ("GDBus.Error:org.freedesktop.DBus.Error.ServiceUnknown: The name org.bluez was not provided by any "
                           ".service files", "isn't running")):
            self.assertIn(word, bt.explain(err), err)

    def test_unknown_error_is_shown_without_the_jargon(self):
        self.assertEqual(bt.explain("GDBus.Error:org.bluez.Error.Failed: strange thing"), "Didn't work: strange thing")


if __name__ == "__main__":
    unittest.main()
