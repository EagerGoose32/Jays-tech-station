"""The internet gate and the places this PC knows. No windows, and nothing here goes online."""
import json
import os
import re
import stat
import sys
import tempfile
import unittest
import urllib.request
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.append(os.path.join(ROOT, "addons", "scan-lab"))
import places  # noqa: E402
import privacy  # noqa: E402
import sysutil as su  # noqa: E402
import wardrive as wd  # noqa: E402
from scanlab import planes as pl  # noqa: E402


def ap(i, rssi=-60, ssid="x"):
    return {"mac": f"00:19:92:00:00:{i:02x}", "rssi": rssi, "type": "WIFI", "ssid": ssid, "freq": 5180}


class Base(unittest.TestCase):
    def setUp(self):
        self.conf, d = {}, tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for obj, name, new in ((su, "conf_get", lambda k, v=None: self.conf.get(k, v)),
                               (su, "conf_set", self.conf.__setitem__),
                               (places, "PATH", os.path.join(d.name, "sub", "places.json"))):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.dir = d.name
        privacy.LOG.clear()
        wd._unknown.clear()


class Gate(Base):
    def test_nothing_else_opens_connections(self):
        """If this fails, use privacy.urlopen(request, service) so the Privacy page's promise stays true."""
        bad = []
        for top in ("app", "addons"):
            for folder, _d, files in os.walk(os.path.join(ROOT, top)):
                for f in files:
                    path = os.path.join(folder, f)
                    if not f.endswith(".py") or os.path.samefile(path, privacy.__file__):
                        continue
                    with open(path, encoding="utf-8") as fh:
                        text = fh.read()
                    if re.search(r"urllib\.request\.(urlopen|build_opener|urlretrieve)|http\.client|import requests|"
                                 r"from urllib\.request import", text) or re.search(r"[\"'](curl|wget)[\"']\s*,", text):
                        bad.append(os.path.relpath(path, ROOT))
        self.assertEqual(bad, [])

    def _open(self, service="planes"):
        with mock.patch.object(urllib.request.OpenerDirector, "open", return_value="answer") as o:
            try:
                return privacy.urlopen("https://example.com/secret?lat=1", service), o.call_count
            except privacy.Blocked as e:
                return str(e), o.call_count

    def test_modes(self):
        self.assertEqual(self._open(), ("answer", 1))
        self.conf["net_mode"] = "off"
        self.assertEqual(self._open()[1], 0)
        self.conf["net_mode"] = "vpn"
        for up, n in ((True, 1), (False, 0)):
            with mock.patch.object(privacy, "vpn_on", return_value=up):
                self.assertEqual(self._open()[1], n)
        self.conf["net_mode"] = "garbage"
        self.assertEqual(self._open()[1], 0)
        self.conf.update(net_mode="normal", net_maps=False)
        self.assertEqual(self._open("maps")[1], 0)

    def test_a_leaky_or_unknown_vpn_doesnt_count(self):
        import netcheck
        for level, want in (("ok", True), ("warn", False), ("bad", False)):
            privacy._vpn = (0.0, False)
            with mock.patch.object(netcheck, "check_vpn", return_value={"level": level}):
                self.assertEqual(privacy.vpn_on(), want)
        privacy._vpn = (0.0, True)
        with mock.patch.object(netcheck, "check_vpn", side_effect=RuntimeError):
            self.assertFalse(privacy.vpn_on())

    def test_the_log_has_the_site_but_not_what_was_asked(self):
        self._open()
        self._open()
        self.assertEqual([(e["host"], e["times"]) for e in privacy.LOG], [("example.com", 2)])
        self.assertNotIn("secret", repr(privacy.LOG))

    def test_your_own_network_isnt_the_internet(self):
        self.conf["net_mode"] = "off"
        privacy.check_host("192.168.1.1")
        privacy.check_host("printer.local")
        for h in ("example.com", "8.8.8.8"):
            self.assertRaises(privacy.Blocked, privacy.check_host, h)

    def test_locating_you_is_offline_unless_asked(self):
        with mock.patch.object(privacy, "urlopen", side_effect=AssertionError("went online")):
            self.assertIsNone(wd.locate([ap(1), ap(2)], db=wd.connect(os.path.join(self.dir, "w.db")))[0])


class Files(Base):
    def test_only_you_can_read_them(self):
        places.learn(40.69, -74.17, [ap(1)], "test")
        conf = os.path.join(self.dir, "c.json")
        open(conf, "w").close()
        os.chmod(conf, 0o644)
        su.write_private(conf, "{}")  # an old, readable one gets locked down by the next save
        wd.connect(os.path.join(self.dir, "w.db")).close()
        for p in (places.PATH, conf, os.path.join(self.dir, "w.db")):
            self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600, p)

    def test_no_addresses_or_names_in_the_file(self):
        places.learn(40.691234, -74.171234, [ap(1, ssid="My Home")], "test")
        with open(places.PATH) as f:
            text = f.read()
        self.assertNotIn("00:19:92", text)
        self.assertNotIn("My Home", text)
        self.assertNotIn("40.6912", text)
        self.assertEqual(json.loads(text)["places"][0]["lat"], 40.691)


class Places(Base):
    def test_learn_then_recognise(self):
        self.assertEqual(wd.save_spot(40.69, -74.17, [ap(i) for i in range(1, 7)]), 6)
        fix, how = wd.locate([ap(2), ap(3), ap(9)])
        self.assertEqual((fix["lat"], fix["lon"], how), (40.69, -74.17, "a place this PC knows"))
        self.assertIsNone(places.recognise([ap(1), ap(20), ap(21), ap(22)]))  # one familiar router could be a coincidence
        self.assertIsNone(places.recognise([]))

    def test_the_better_match_wins(self):
        places.learn(40.0, -74.0, [ap(i) for i in range(1, 5)], "a")
        places.learn(41.0, -75.0, [ap(i) for i in range(10, 15)], "b")
        self.assertEqual(places.recognise([ap(1), ap(2), ap(10), ap(11), ap(12)])["lat"], 41.0)

    def test_new_routers_join_only_when_its_sure(self):
        places.learn(40.0, -74.0, [ap(i) for i in range(1, 5)], "a")
        places.recognise([ap(1), ap(2), ap(30), ap(31), ap(32)])  # down the road
        self.assertIsNone(places.recognise([ap(30), ap(31), ap(32)]))
        places.recognise([ap(1), ap(2), ap(3), ap(40), ap(41)])
        self.assertIsNotNone(places.recognise([ap(40), ap(41), ap(1)]))

    def test_somewhere_new_drops_the_saved_spot(self):
        here, away = [ap(i) for i in range(1, 5)], [ap(i) for i in range(50, 55)]
        self.conf["wd_home"] = {"lat": 40.69, "lon": -74.17}
        self.assertFalse(wd.somewhere_new(away))  # never learned what home sounds like, so it can't say
        wd.save_spot(40.69, -74.17, here)
        self.assertFalse(wd.somewhere_new(here))
        self.assertFalse(wd.somewhere_new(away[:2]))
        self.assertTrue(wd.somewhere_new(away))

    def test_an_online_answer_is_asked_for_once(self):
        db = wd.connect(os.path.join(self.dir, "w.db"))
        fix = {"lat": 40.69, "lon": -74.17, "alt": 0.0, "acc": 50.0, "src": "wifi", "via": "beaconDB"}
        with mock.patch.object(wd, "locate_beacondb", return_value=(fix, "")) as ask:
            self.assertEqual(wd.locate([ap(1), ap(2)], online=True, db=db)[1], "beaconDB")
            self.assertEqual(wd.locate([ap(1), ap(2)], online=True, db=db)[1], "a place this PC knows")
        self.assertEqual(ask.call_count, 1)

    def test_forget(self):
        places.learn(40.0, -74.0, [ap(1), ap(2)], "a")
        places.learn(41.0, -74.0, [ap(3), ap(4)], "b")
        places.forget(40.0, -74.0)
        self.assertEqual([p["lat"] for p in places.all_places()], [41.0])
        places.forget()
        self.assertFalse(os.path.exists(places.PATH))

    def test_damaged_file(self):
        os.makedirs(os.path.dirname(places.PATH))
        for junk in ("", "[]", '{"places": 3}', "{"):
            with open(places.PATH, "w") as f:
                f.write(junk)
            self.assertIsNone(places.recognise([ap(1), ap(2)]))


class Planes(unittest.TestCase):
    def test_everyone_in_the_box_asks_the_same_question(self):
        self.assertEqual(pl.urls(40.70, -74.20, 25), pl.urls(40.84, -74.34, 25))

    def test_the_circle_always_covers_you(self):
        for lat in (0.0, 0.124, 40.63, 40.8749, 64.1, -33.9, 89.99):
            for lon in (0.0, 0.124, -74.38, -74.1251, 179.99):
                url = pl.urls(lat, lon, 25)[0][1]
                la, lo, nm = map(float, re.search(r"lat/([-\d.]+)/lon/([-\d.]+)/dist/(\d+)", url).groups())
                self.assertLessEqual(abs(lo), 180)
                self.assertGreaterEqual(nm * 1.15078 - 25, pl.metres(lat, lon, la, lo) / pl.MILE)


if __name__ == "__main__":
    unittest.main()
