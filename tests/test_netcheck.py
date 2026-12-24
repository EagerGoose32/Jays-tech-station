"""The router check in Network safety: real spoofing is caught, and a normal network isn't called an attack."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import netcheck  # noqa: E402
import sysutil as su  # noqa: E402

ROUTER, LAPTOP, OTHER = "aa:aa:aa:aa:aa:01", "bb:bb:bb:bb:bb:02", "cc:cc:cc:cc:cc:03"
WIFI = {"dev": "wlan0", "ssid": "Hotel", "con": "Hotel"}


class Router(unittest.TestCase):
    def check(self, neigh, known=None, addr=True):
        """Run the check against a neighbour table {address: hardware address}, on 192.168.1.50/24."""
        self.conf = {"safety_gw": dict(known or {})}

        def run(cmd, timeout=None):
            words = [w for w in cmd if not w.startswith("-")]
            if words[:2] == ["ip", "route"]:
                res = [{"dst": "default", "gateway": "192.168.1.1", "dev": "wlan0"}]
            elif words[:2] == ["ip", "neigh"]:
                res = [{"dst": ip, "lladdr": mac, "state": ["STALE"]} for ip, mac in neigh.items()]
            elif words[:2] == ["ip", "addr"]:
                res = [{"ifname": "wlan0", "addr_info": [{"family": "inet", "local": "192.168.1.50", "prefixlen": 24}]}] if addr else []
            else:
                return 0, "", ""
            return 0, json.dumps(res), ""
        with mock.patch.object(su, "run", run), mock.patch.object(su, "conf_set", self.conf.__setitem__), \
                mock.patch.object(su, "conf_get", lambda k, v=None: self.conf.get(k, v)):
            return netcheck.check_gateway(WIFI)

    def test_normal_router_is_remembered(self):
        self.assertEqual(self.check({"192.168.1.1": ROUTER, "192.168.1.9": OTHER})["level"], "ok")
        self.assertEqual(self.conf["safety_gw"], {"Hotel": ROUTER})

    def test_address_from_outside_this_wifi_is_not_an_attack(self):
        """Like a VPN server's: the router answers for it, because that's the way out."""
        self.assertEqual(self.check({"192.168.1.1": ROUTER, "185.159.157.10": ROUTER})["level"], "ok")
        self.assertEqual(self.conf["safety_gw"], {"Hotel": ROUTER})

    def test_known_router_answering_for_others_is_not_an_attack(self):
        r = self.check({"192.168.1.1": ROUTER, "192.168.1.2": ROUTER}, {"Hotel": ROUTER})
        self.assertEqual(r["level"], "info")
        self.assertIn("192.168.1.2", r["detail"])
        self.assertNotEqual(netcheck.verdict([r])[0], "bad")

    def test_spoofing_is_caught(self):
        """Someone's laptop took over the router's address: it changed, and the laptop's own address has it too."""
        r = self.check({"192.168.1.1": LAPTOP, "192.168.1.66": LAPTOP}, {"Hotel": ROUTER})
        self.assertEqual((r["level"], "192.168.1.66" in r["detail"]), ("bad", True))
        self.assertEqual(self.conf["safety_gw"], {"Hotel": ROUTER})

    def test_spoofing_is_caught_on_a_new_network(self):
        self.assertEqual(self.check({"192.168.1.1": LAPTOP, "192.168.1.66": LAPTOP})["level"], "bad")
        self.assertEqual(self.conf["safety_gw"], {})  # never learn an address while it looks wrong

    def test_changed_router_still_warns(self):
        self.assertEqual(self.check({"192.168.1.1": LAPTOP}, {"Hotel": ROUTER})["level"], "warn")

    def test_unknown_range_keeps_the_warning(self):
        self.assertEqual(self.check({"192.168.1.1": LAPTOP, "10.0.0.6": LAPTOP}, addr=False)["level"], "bad")


if __name__ == "__main__":
    unittest.main()
