"""python3 -m unittest discover tests   (no GTK: the categories Home and the page list show, and their upgrade migration)"""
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
        self.assertEqual(self._ids(g, "security"), ["netwatch", "sniffer", "pentest", "safety", "crypto", "wallet",
                                                    "privacy"])
        self.assertNotIn("crypto", self._ids(g, "wireless"))

    # what 3.15 had, before pages became tabs
    OLD = [("system", "System", "health drives backups power graphics display boot"),
           ("wireless", "Wireless", "network bluetooth keys wardrive scanlab channels"),
           ("security", "Security", "netwatch sniffer pentest safety crypto toolbox wallet"),
           ("devices", "Devices", "audio mouse keyboard controller capture phone watch quest"),
           ("androiddev", "Android dev", "androiddev devlogs devapp devtools"),
           ("work", "Repair kit", "jobs customers repairkit transfer"), ("hub", "Tech Station", "settings")]

    def _upgrade(self, change=lambda groups: None, hidden=()):
        groups = {i: {"id": i, "name": n, "pages": p.split()} for i, n, p in self.OLD}
        change(groups)
        self.store = {"side_layout": list(groups.values()), "side_layout_rev": 4, "side_hidden": list(hidden)}
        return layout.load(ALL + ["settings"])

    def test_every_page_has_one_spot(self):
        old = {p for _i, _n, pages in self.OLD for p in pages.split()}
        new = {"headphones", "privacy", "online", "home", "media", "tv", "lab", "ask", "flipper"}  # added since then
        self.assertEqual(old | new, set(ALL) | set(layout.INSIDE) | layout.OFF_SIDEBAR)
        self.assertEqual(len(ALL), len(set(ALL)))
        self.assertFalse(set(ALL) & (set(layout.INSIDE) | layout.OFF_SIDEBAR))
        self.assertLessEqual(set(layout.INSIDE.values()), set(ALL) | layout.OFF_SIDEBAR)

    def test_upgrading_an_untouched_sidebar_gives_the_new_one(self):
        self.assertEqual([(g["id"], g["pages"]) for g in self._upgrade()],
                         [(g["id"], g["pages"]) for g in layout.DEFAULT])

    def test_upgrade_keeps_your_own_order_and_names(self):
        def mine(g):
            g["system"]["pages"] = "boot display health graphics power drives backups".split()
            g["system"]["name"] = "My PC"
            g["androiddev"]["name"] = "Coding"
            g["wireless"]["pages"].remove("keys")
            g["work"]["pages"].insert(0, "keys")
            g["hub"]["pages"].append("wallet")
            g["security"]["pages"].remove("wallet")
        g = self._upgrade(mine)
        self.assertEqual(self._ids(g, "system"), "display health power drives backups".split())
        self.assertEqual(g[0]["name"], "My PC")
        self.assertEqual(self._ids(g, "androiddev"), ["androiddev"])  # you renamed it, so it's yours
        self.assertEqual(self._ids(g, "work"), ["keys", "jobs", "repairkit", "transfer"])
        self.assertEqual(self._ids(g, "hub"), ["wallet"])
        self.assertEqual(sorted(p for x in g for p in x["pages"]), sorted(ALL))

    def test_a_shared_page_hides_only_if_all_of_it_was_hidden(self):
        self._upgrade(hidden=["display", "power", "boot", "quest", "customers"])
        self.assertEqual(layout.hidden(), {"power", "quest"})  # Graphics was showing, so Display & graphics shows

    def test_a_hidden_audio_page_stays_hidden(self):
        self._upgrade(hidden=["audio"])  # its new Headphones tab mustn't bring it back
        self.assertIn("audio", layout.hidden())

    def test_upgrade_happens_once(self):
        self._upgrade()
        layout.load(ALL)
        self.assertEqual(self.store["side_layout_rev"], layout.REVISION)
        before = copy.deepcopy(self.store)
        layout.load(ALL)
        self.assertEqual(self.store, before)

    def test_upgrade_moves_pages_out_of_wireless(self):
        old = [{"id": "wireless", "name": "Wireless",
                "pages": ["network", "bluetooth", "netwatch", "sniffer", "pentest", "safety", "crypto", "toolbox"]}]
        self.store = {"side_layout": copy.deepcopy(old), "side_layout_rev": 3}
        g = layout.load(["network", "bluetooth", "netwatch", "sniffer", "pentest", "safety", "crypto"])
        self.assertEqual(self._ids(g, "wireless"), ["network", "bluetooth"])
        self.assertEqual(set(self._ids(g, "security")), {"netwatch", "sniffer", "pentest", "safety", "crypto"})  # the tools went to Settings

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
        g = layout.load(["network", "sniffer", "crypto", "wallet"])  # crypto/wallet weren't in the stored layout
        self.assertEqual(set(self._ids(g, "security")) & {"crypto", "wallet"}, {"crypto", "wallet"})


if __name__ == "__main__":
    unittest.main()
