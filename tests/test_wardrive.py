"""python3 -m unittest discover tests   (no radios needed)"""
import os
import sys
import tempfile
import unittest
import xml.dom.minidom

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import wardrive as wd  # noqa: E402

A = "org.bluez.Adapter1"


class Bluetooth(unittest.TestCase):
    def setUp(self):
        self.calls, self.objs = [], {"/org/bluez/hci0": {A: {"Address": "AA", "Powered": True, "Discovering": True}}}
        self.keep = wd.bluez_objects, wd._bluez_call
        wd.bluez_objects = lambda: self.objs
        wd._bluez_call = lambda path, iface, method, args=None, fine=None: self.calls.append(method) or True
        self.s = wd.BtScanner("/org/bluez/hci0")
        self.s.start()
        self.calls.clear()

    def tearDown(self):
        wd.bluez_objects, wd._bluez_call = self.keep

    def test_left_alone_while_it_works(self):
        for _ in range(5):
            self.s.keep_going(self.objs)
        self.assertEqual(self.calls, [])

    def test_starts_again_after_bluetooth_restarts(self):
        self.objs["/org/bluez/hci0"][A]["Discovering"] = False
        self.s.keep_going(self.objs)
        self.assertEqual(self.calls, [])  # once can be a pause between rounds
        self.s.keep_going(self.objs)
        self.assertIn("StartDiscovery", self.calls)

    def test_notices_a_different_adapter_under_the_same_name(self):
        self.assertTrue(self.s.present(self.objs))
        self.assertFalse(self.s.present({"/org/bluez/hci0": {A: {"Address": "BB"}}}))
        self.assertFalse(self.s.present({"/org/bluez/hci1": {A: {"Address": "AA"}}}))


class Export(unittest.TestCase):
    def test_odd_network_names(self):
        import sqlite3
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE networks(mac, ssid, sec, lat, lon, type, best_rssi)")
        for name in ("a\x01b", "<&>", "caf\u00e9 \U0001f600", "\x00"):
            db.execute("INSERT INTO networks VALUES('00:11:22:33:44:55', ?, 'WPA2', 1.0, 2.0, 'WIFI', -50)", (name,))
        with tempfile.TemporaryDirectory() as d:
            doc = xml.dom.minidom.parse(wd.export_kml(db, d))
        names = [n.firstChild.data for n in doc.getElementsByTagName("name")[1:]]
        self.assertEqual(names[1:3], ["<&>", "caf\u00e9 \U0001f600"])


if __name__ == "__main__":
    unittest.main()
