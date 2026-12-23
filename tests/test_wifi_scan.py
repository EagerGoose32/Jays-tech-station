"""python3 -m unittest discover tests   (no radios needed)"""
import importlib.machinery
import importlib.util
import os
import sys
import types
import unittest

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "root", "jays-tech-station-helper")
sys.dont_write_bytecode = True
_l = importlib.machinery.SourceFileLoader("ts_helper", PATH)
hp = importlib.util.module_from_spec(importlib.util.spec_from_loader("ts_helper", _l))
_l.exec_module(hp)

BUSY = "command failed: Device or resource busy (-16)"
DUMP = ("BSS 60:11:22:33:44:01(on wlan0)\n\tlast seen: 1200 ms ago\n\tSSID: Fresh\n"
        "BSS 60:11:22:33:44:02(on wlan0)\n\tlast seen: 25000 ms ago\n\tSSID: Stale\n")


def answer(rc, out="", err=""):
    return types.SimpleNamespace(returncode=rc, stdout=out, stderr=err)


class BusyCard(unittest.TestCase):
    def scan(self, scans, dump=""):
        self.calls = []

        def run(*cmd, check=True):
            self.calls.append(cmd[4:])
            return answer(0, dump) if cmd[-1] == "dump" else scans.pop(0)
        old, hp.run = hp.run, run
        try:
            return hp.scan_once("wlan0", tries=3, pause=0)
        finally:
            hp.run = old

    def test_free_card(self):
        self.assertEqual(self.scan([answer(0, "BSS x")]), ("BSS x", ""))

    def test_tries_again_when_busy(self):
        self.assertEqual(self.scan([answer(240, err=BUSY), answer(0, "BSS x")])[0], "BSS x")

    def test_borrows_the_other_scans_results(self):
        nets, _ = self.scan([answer(240, err=BUSY)] * 3, DUMP)
        self.assertIn("Fresh", nets)
        self.assertNotIn("Stale", nets)  # that would be a network from before

    def test_busy_with_nothing_to_show(self):
        self.assertEqual(self.scan([answer(240, err=BUSY)] * 3), (None, BUSY))

    def test_other_errors_are_reported_right_away(self):
        self.assertEqual(self.scan([answer(240, err="command failed: Network is down (-100)")])[0], None)
        self.assertEqual(len(self.calls), 1)


if __name__ == "__main__":
    unittest.main()
