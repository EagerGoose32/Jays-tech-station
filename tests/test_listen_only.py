"""A card kept for listening stays offline, whatever Wi-Fi Hub would normally do. No radios needed."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "addons", "wifi-hub"))
sys.path.append(os.path.join(ROOT, "addons", "scan-lab"))
import hubcore as hub  # noqa: E402
from scanlab import hearing as hr  # noqa: E402


class Hub(unittest.TestCase):
    def setUp(self):
        self.cmds, self.cfg, self.kept = [], dict(hub.DEFAULTS), {"usb0"}
        states = {"usb0": {"state": "unmanaged", "connection": None}, "in0": {"state": "connected", "connection": "x"}}
        for name, new in (("load_config", lambda: dict(self.cfg)), ("save_config", self.cfg.update),
                          ("detect", lambda cfg=None: {"usb": "usb0", "onboard": "in0"}), ("device_states", lambda: states),
                          ("listen_only", lambda i: i in self.kept), ("hosting_hotspot", lambda i: False),
                          ("active_conn_uuid", lambda i: "u" if i == "in0" else None), ("wait_state", lambda *a: "disconnected"),
                          ("wifi_connections", lambda: [{"uuid": "u"}]), ("conn_ifname", lambda u: ""),
                          ("run", lambda cmd, timeout=0: self.cmds.append(" ".join(cmd)) or (0, "", ""))):
            p = mock.patch.object(hub, name, new)
            p.start()
            self.addCleanup(p.stop)

    def touched(self):
        return [c for c in self.cmds if "usb0" in c and ("connection up" in c or "managed yes" in c)]

    def test_the_login_watcher_leaves_it_alone(self):
        self.assertEqual(self.cfg["preferred"], "usb")  # what a fresh install prefers
        ok, _msg = hub.apply_preference()
        self.assertTrue(ok)
        self.assertEqual(self.touched(), [])

    def test_switching_to_it_says_why_not(self):
        ok, msg = hub.swap_to("usb", remember=False)
        self.assertFalse(ok)
        self.assertIn("Scan Lab", msg)
        self.assertEqual(self.touched(), [])

    def test_without_the_setting_it_still_goes_back(self):
        self.kept = set()
        self.assertTrue(hub.apply_preference()[0])
        self.assertTrue(self.touched())


class Stuck(unittest.TestCase):
    def test_only_when_the_other_card_proves_it(self):
        self.assertEqual(hr.stuck_text(165, 1, False, False), ("", False))   # maybe there really is just one
        self.assertEqual(hr.stuck_text(None, 6, False, False), ("", False))
        text, button = hr.stuck_text(165, 6, False, False)
        self.assertTrue(button)
        self.assertIn("channel 165", text)
        text, button = hr.stuck_text(165, 6, True, True)
        self.assertFalse(button)
        self.assertIn("plug it back in", text)


if __name__ == "__main__":
    unittest.main()
