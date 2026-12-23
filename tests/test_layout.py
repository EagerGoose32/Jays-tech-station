"""python3 -m unittest discover tests   (no GTK: the sidebar's category layout and its upgrade migration)"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import layout  # noqa: E402
import sysutil as su  # noqa: E402

ALL = [p for g in layout.DEFAULT for p in g["pages"]]


class Sidebar(unittest.TestCase):
    def setUp(self):
        self._get, self._set = su.conf_get, su.conf_set
        self.store = {}
        su.conf_get = lambda k, d=None: self.store.get(k, d)
        su.conf_set = lambda k, v: self.store.__setitem__(k, v)

    def tearDown(self):
        su.conf_get, su.conf_set = self._get, self._set

    def _ids(self, groups, gid):
        return next((g["pages"] for g in groups if g["id"] == gid), None)

    def test_default_has_a_security_category(self):
        g = layout.load(ALL)
        self.assertEqual(self._ids(g, "security"), ["netwatch", "sniffer", "pentest", "safety", "crypto", "toolbox", "wallet"])
        self.assertNotIn("crypto", self._ids(g, "wireless"))

    def test_upgrade_moves_pages_out_of_wireless(self):
        old = [{"id": "wireless", "name": "Wireless",
                "pages": ["network", "bluetooth", "netwatch", "sniffer", "pentest", "safety", "crypto", "toolbox"]}]
        self.store = {"side_layout": copy.deepcopy(old), "side_layout_rev": 3}
        g = layout.load(["network", "bluetooth", "netwatch", "sniffer", "pentest", "safety", "crypto", "toolbox"])
        self.assertEqual(self._ids(g, "wireless"), ["network", "bluetooth"])
        self.assertEqual(set(self._ids(g, "security")), {"netwatch", "sniffer", "pentest", "safety", "crypto", "toolbox"})

    def test_upgrade_respects_a_page_the_user_moved(self):
        old = [{"id": "wireless", "name": "Wireless", "pages": ["network", "sniffer"]},
               {"id": "system", "name": "System", "pages": ["health", "crypto"]}]
        self.store = {"side_layout": copy.deepcopy(old), "side_layout_rev": 3}
        g = layout.load(["network", "sniffer", "health", "crypto"])
        self.assertIn("crypto", self._ids(g, "system"))  # stayed where the user put it
        self.assertIn("sniffer", self._ids(g, "security"))

    def test_new_pages_land_in_security_after_upgrade(self):
        old = [{"id": "wireless", "name": "Wireless", "pages": ["network", "sniffer"]}]
        self.store = {"side_layout": copy.deepcopy(old), "side_layout_rev": 3}
        g = layout.load(["network", "sniffer", "crypto", "toolbox"])  # crypto/toolbox weren't in the stored layout
        self.assertEqual(set(self._ids(g, "security")) & {"crypto", "toolbox"}, {"crypto", "toolbox"})


if __name__ == "__main__":
    unittest.main()
