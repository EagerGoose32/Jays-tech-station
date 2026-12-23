"""What a wireless device is called. No radios needed."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import devnames as dn  # noqa: E402
import sysutil as su  # noqa: E402


def bt(mac="c4:11:22:33:44:55", random=True, **k):
    return {"mac": mac, "type": "BLE", "random": random, **k}


class Names(unittest.TestCase):
    def setUp(self):
        self.conf = {}
        for name, fn in (("conf_get", lambda k, d=None: self.conf.get(k, d)), ("conf_set", self.conf.__setitem__)):
            p = mock.patch.object(su, name, fn)
            p.start()
            self.addCleanup(p.stop)

    def test_best_name_first(self):
        n = bt(ssid="LE_WH", gadget={"model": "Sony device"})
        self.assertEqual(dn.title(n, "My headphones"), "My headphones")
        self.assertEqual(dn.title(n), "LE_WH")
        self.assertEqual(dn.title(dict(n, ssid="")), "Sony device")
        self.assertEqual(dn.title(bt()), "Unnamed device")

    def test_hidden_wifi(self):
        n = {"mac": "00:19:92:54:45:49", "type": "WIFI", "ssid": ""}
        self.assertEqual(dn.title(n), "(hidden)")
        self.assertIn("ESAconnect", dn.title(n, box="ESAconnect"))

    def test_only_addresses_that_stay_put(self):
        self.assertTrue(dn.can_name(bt())[0])                                       # made up, but it keeps it
        self.assertFalse(dn.can_name(bt("4a:11:22:33:44:55"))[0])                   # changes every few minutes
        self.assertFalse(dn.can_name(bt("21:89:32:21:9e:55"))[0])
        self.assertTrue(dn.can_name(bt("4a:11:22:33:44:55", random=False))[0])
        self.assertFalse(dn.can_name({"mac": "attack:1", "type": "ATTACK"})[0])

    def test_save_and_remove(self):
        dn.set_name("aa:bb", "  my   toothbrush ")
        dn.set_name("cc:dd", "x" * 90)
        self.assertEqual(dn.saved()["aa:bb"], "my toothbrush")
        self.assertEqual(len(dn.saved()["cc:dd"]), 40)
        dn.set_name("aa:bb", " ")
        self.assertEqual(list(dn.saved()), ["cc:dd"])

    def test_damaged_setting(self):
        self.conf[dn.KEY] = ["junk"]
        self.assertEqual(dn.saved(), {})


if __name__ == "__main__":
    unittest.main()
