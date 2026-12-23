"""Reading what nameless Bluetooth things send. No radios needed; uses a small made-up maker list."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import broadcast as bc  # noqa: E402
import gadgets as gd  # noqa: E402


def uuid(s):
    return f"0000{s.lower()}-0000-1000-8000-00805f9b34fb"


def dev(mac="4a:11:22:33:44:55", mfg=None, data=None, ids=(), random=True, **k):
    raw = {"Address": mac.upper(), "AddressType": "random" if random else "public", "ManufacturerData": mfg or {},
           "ServiceData": {uuid(a): b for a, b in (data or {}).items()}, "UUIDs": [uuid(i) for i in ids], **k}
    return {"mac": mac, "type": "BLE", "rssi": -60, "random": random, "raw": raw}


class Broadcast(unittest.TestCase):
    def setUp(self):
        self.keep = dict(bc._lists)
        bc._lists.update({"20-bluetooth-vendor-product.hwdb": {"004C": "Apple, Inc.", "0075": "Samsung Electronics Co. Ltd.",
                                                               "0000": "Ericsson AB"},
                          "20-OUI.hwdb": {"001992": "Adtran Inc", "70B3D5": "IEEE Registration", "70B3D5ABC": "Tiny Co"}})

    def tearDown(self):
        bc._lists.clear()
        bc._lists.update(self.keep)

    def model(self, **k):
        p = gd.identify(dev(**k)["raw"])
        return p["model"], p["kind"]

    def text(self, **k):
        return "\n".join(f"{a}: {b}" for a, b in bc.explain(dev(**k)))

    def test_nameless_things_get_a_useful_name(self):
        self.assertEqual(self.model(mfg={0x4C: [0x0C, 0x01, 0x00]}), ("Apple device", "phone"))
        self.assertEqual(self.model(mfg={0x4C: [0x06, 0x01, 0x00]}), ("HomeKit gadget", "smart"))
        self.assertEqual(self.model(data={"FEF3": [1, 2]}), ("Android phone or tablet", "phone"))
        self.assertEqual(self.model(mfg={0x75: [1]}), ("Samsung device", "other"))
        self.assertEqual(self.model(ids=["FE61"])[1], "input")
        self.assertEqual(self.model(), ("Unnamed device", "other"))
        self.assertEqual(self.model(mfg={0: [1]})[0], "Unnamed device")  # a borrowed number proves nothing

    def test_it_says_what_it_is(self):
        self.assertEqual(self.model(mfg={0x75: [1]}, Appearance=5 << 6), ("Samsung TV or streamer", "tv"))
        self.assertEqual(self.model(Class=0x20C), ("Phone", "phone"))
        self.assertEqual(self.model(mfg={0x4C: [0x0C, 1, 0]}, Appearance=1 << 6)[0], "Apple device")
        self.assertEqual(self.model(data={"FEF3": [1]}, Appearance=1 << 6)[0], "Android phone or tablet")

    def test_a_real_name_always_wins(self):
        self.assertEqual(self.model(Name="Kitchen", mfg={0x75: [1]})[0], "Kitchen")

    def test_made_up_addresses_arent_looked_up(self):
        self.assertIn("changes every few minutes", self.text())
        t = self.text(mac="00:19:92:33:44:55")  # looks like Adtran's, but Bluetooth says it's made up
        self.assertNotIn("Adtran", t)
        self.assertIn("block owned by Adtran", self.text(mac="00:19:92:33:44:55", random=False))
        self.assertIn("stays the same", self.text(mac="c4:19:92:33:44:55"))

    def test_the_smallest_block_wins(self):
        self.assertEqual(bc.maker_of("70:b3:d5:ab:c1:23"), "Tiny Co")
        self.assertEqual(bc.maker_of("70:b3:d5:00:01:23"), "IEEE Registration")

    def test_beacon_and_raw(self):
        b = bytes([2, 0x15]) + bytes(range(16)) + bytes([0, 5, 0, 9, 0xC5])
        t = self.text(mfg={0x4C: list(b)})
        self.assertIn("00010203-0405-0607-0809-0a0b0c0d0e0f · 5 / 9", t)
        self.assertIn("Raw 0x004C: 02 15 00", t)

    def test_wifi_extra_networks(self):
        n = {"mac": "02:19:92:00:00:01", "type": "WIFI", "ssid": "", "channel": 6, "freq": 2437, "auth": "[WPA2-PSK-CCMP][ESS]"}
        t = dict(bc.explain(n))
        self.assertIn("Adtran", t["Address"])
        self.assertIn("hidden", t["Name"])

    def test_junk(self):
        for k in ({"mfg": {0x4C: []}}, {"mfg": {0x4C: [0x10]}}, {"mfg": {0x4C: [2, 0x15, 1]}},
                  {"data": {"FEF3": None}}, {"TxPower": 4, "Modalias": "bluetooth:v004C"}):
            self.assertTrue(bc.explain(dev(**k)))
            gd.identify(dev(**k)["raw"])
        self.assertEqual(bc.explain({"mac": "attack:1", "type": "ATTACK"}), [])


if __name__ == "__main__":
    unittest.main()
