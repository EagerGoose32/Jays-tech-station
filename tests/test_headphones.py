"""python3 -m unittest discover tests   (headphone settings, against a pretend ACCENTUM Plus over a real socket)"""
import os
import socket
import sys
import tempfile
import unittest
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import headphones as hp  # noqa: E402
from fake_accentum import Accentum  # noqa: E402
from headphones import finder, gaia, sennheiser  # noqa: E402
from headphones import multi  # noqa: E402
from headphones.base import Trouble  # noqa: E402
from headphones.link import Link  # noqa: E402


class Messages(unittest.TestCase):
    def test_recorded_traffic(self):
        self.assertEqual(gaia.pack(0x0495, 0x0603).hex(), "ff03000004950603")
        self.assertEqual(gaia.unpack(bytearray.fromhex("ff030001049507032a")), [(0x0495, 0x0703, b"\x2a")])
        iphone = bytes.fromhex("01010169 50686f6e6500")
        self.assertEqual(sennheiser.device(iphone), {"place": 1, "name": "iPhone", "on": True})
        self.assertIsNone(sennheiser.device(b"\xff\xff\xff\0"))  # a forgotten device leaves a gap

    def test_pieces_and_rubbish(self):
        buf, out = bytearray(), []
        for b in b"\x00\xff\x07" + bytes.fromhex("ff030001049507032a") + b"\xff" + bytes.fromhex("ff03000004950501"):
            buf.append(b)
            out += gaia.unpack(buf)
        self.assertEqual([m[1] for m in out], [0x0703, 0x0501])

    def test_checksum(self):
        msg = bytearray.fromhex("ff030101049507032a")
        good = 0
        for b in msg:
            good ^= b
        self.assertEqual(len(gaia.unpack(bytearray(msg) + bytes([good]))), 1)
        self.assertEqual(gaia.unpack(bytearray(msg) + bytes([good ^ 1])), [])


class WithHeadphones(unittest.TestCase):
    def pair(self, **kw):
        a, b = socket.socketpair()
        self.addCleanup(b.close)
        self.fake = Accentum(b.fileno(), **kw)
        link = Link(a.detach())
        drv = sennheiser.Sennheiser(link)
        drv.pc_name = "the-pc"
        link.start()
        self.addCleanup(link.close)
        return drv, drv.read()

    def test_reads_everything(self):
        _d, s = self.pair()
        for k, v in {"battery": 80, "noise": "anc", "anc_strength": 100, "worn": True, "codec": "aptX Adaptive", "wind": 0,
                     "firmware": "3.12.0", "power_off": 900, "touch": True, "hires": False}.items():
            self.assertEqual(s[k], v, k)
        self.assertEqual(s["eq"], {"gains": [0] * 5, "min": -6, "max": 6})
        self.assertEqual([(x["name"], x["on"], x["here"]) for x in s["devices"]],
                         [("the-pc", True, True), ("My phone", True, False), ("Tablet", False, False)])
        self.assertLessEqual({c.key for c in sennheiser.Sennheiser.controls}, set(s))

    def test_every_setting_sticks(self):
        d, _s = self.pair()
        for k, v in [("noise", "through"), ("noise", "adaptive"), ("noise", "off"), ("noise", "anc"), ("wind", 2), ("anc_strength", 40),
                     ("through_level", 55), ("sound", 2), ("sound", 1), ("bass", True), ("on_head", False), ("smart_pause", False),
                     ("touch", False), ("sidetone", 3), ("comfort_call", False), ("auto_answer", True), ("power_off", 3600),
                     ("prompts", 0), ("pause_through", False), ("hires", True)]:
            self.assertEqual(d.set(k, v)[k], v, k)
        self.assertEqual(self.fake.v[0x1A03], bytes([60]))          # strength 40 = letting 60 through
        self.assertEqual(self.fake.v[0x1A01], bytes((1, 2, 2, 0, 3, 0)))  # wind kept when the mode changed

    def test_equalizer(self):
        d, _s = self.pair()
        s = d.set("eq", [4, 2, -1.5, 0, -9])
        self.assertEqual(s["eq"]["gains"], [4, 2, -1.5, 0, -6])  # never past what they allow
        self.assertEqual(s["sound"], 1)                          # it switched to Equalizer mode for it

    def test_podcast_needs_high_res_off(self):
        d, _s = self.pair()
        d.set("hires", True)
        with self.assertRaisesRegex(Trouble, "High-res audio on"):
            d.set("sound", 2)

    def test_missing_settings_are_left_out(self):
        _d, s = self.pair(refuses={0x1803, 0x1009, 0x1400})
        self.assertFalse({"through_level", "bass", "devices"} & set(s))
        self.assertIn("noise", s)

    def test_plain_accentum_has_two_switches(self):
        d, s = self.pair(model="ACAEBT White")
        self.assertIn("adaptive", s["noise_without"])
        self.assertEqual(d.set("noise", "through")["noise"], "through")
        self.assertEqual((self.fake.v[0x1A05], self.fake.v[0x1805]), (b"\0", b"\1"))

    def test_a_tap_on_the_ear_cup_shows_up(self):
        d, _s = self.pair()
        seen = []
        d.changed = seen.append
        self.fake.say(0x1885, b"\1")
        d.gaia.ask(0x0603)
        self.assertEqual(seen[-1]["noise"], "through")

    # ---- multipoint
    def dev(self, s, name):
        return next(x for x in s["devices"] if x["name"] == name)

    def test_only_two_at_once(self):
        d, s = self.pair()
        with self.assertRaisesRegex(Trouble, "2 devices at once"):
            d.connect_device(self.dev(s, "Tablet"))
        self.assertNotIn(0x1402, [c for c, _p in self.fake.told])

    def test_swap(self):
        d, s = self.pair()
        s, kept = d.disconnect_device(self.dev(s, "My phone"))
        self.assertTrue(kept)
        self.assertFalse(self.dev(s, "My phone")["on"])
        self.assertTrue(self.dev(d.connect_device(self.dev(s, "Tablet")), "Tablet")["on"])

    def test_a_swap_that_fails_puts_the_old_one_back(self):
        store = {}
        for name, new in (("conf_get", lambda k, d=None: store.get(k, d)), ("conf_set", store.__setitem__)):
            self.addCleanup(setattr, multi.su, name, getattr(multi.su, name))
            setattr(multi.su, name, new)
        d, s = self.pair(asleep={"Tablet"})
        real, d._wait_for = d._wait_for, lambda p, on, _secs: real(p, on, 1)
        self.assertEqual([x["name"] for x in multi.in_the_way(s)], ["My phone"])  # never this PC
        self.assertIn("Nobody has written down", multi.warning(s))
        r = multi.swap(d, self.dev(s, "My phone"), self.dev(s, "Tablet"))
        self.assertFalse(r.ok)
        self.assertIn("My phone is connected again", r.text)
        self.assertTrue(self.dev(r.state, "My phone")["on"])
        self.assertEqual(multi.warning(r.state), "")  # it knows now that this firmware is fine
        self.fake.asleep.clear()
        r = multi.swap(d, self.dev(r.state, "My phone"), self.dev(r.state, "Tablet"))
        self.assertTrue(r.ok and self.dev(r.state, "Tablet")["on"] and not self.dev(r.state, "My phone")["on"])

    def test_a_swap_with_firmware_that_forgets(self):
        store = {}
        for name, new in (("conf_get", lambda k, d=None: store.get(k, d)), ("conf_set", store.__setitem__)):
            self.addCleanup(setattr, multi.su, name, getattr(multi.su, name))
            setattr(multi.su, name, new)
        d, s = self.pair(forgets=True)
        r = multi.swap(d, self.dev(s, "My phone"), self.dev(s, "Tablet"))
        self.assertEqual((r.ok, r.kept), (True, False))
        self.assertIn("also forget it", multi.warning(r.state))

    def test_firmware_that_forgets_is_noticed(self):
        d, s = self.pair(forgets=True)
        s, kept = d.disconnect_device(self.dev(s, "My phone"))
        self.assertFalse(kept)
        self.assertEqual(len(s["devices"]), 2)

    def test_already_gone_teaches_nothing_about_the_firmware(self):
        d, s = self.pair()
        phone = self.dev(s, "My phone")
        self.fake.known[1][1] = 0
        self.assertIsNone(d.disconnect_device(phone)[1])
        self.assertNotIn(0x1403, [c for c, _p in self.fake.told])

    def test_a_device_that_doesnt_answer(self):
        d, s = self.pair(asleep={"Tablet"})
        s, _k = d.disconnect_device(self.dev(s, "My phone"))
        real, d._wait_for = d._wait_for, lambda p, on, _secs: real(p, on, 1)
        with self.assertRaisesRegex(Trouble, "Tablet didn't answer"):
            d.connect_device(self.dev(s, "Tablet"))

    def test_the_list_moved_since_you_looked(self):
        d, s = self.pair()
        phone = self.dev(s, "My phone")
        self.fake.known = {0: ["the-pc", 1], 1: ["Tablet", 0], 2: ["My phone", 1]}
        d.disconnect_device(phone)
        self.assertIn((0x1403, b"\2"), self.fake.told)

    def test_wont_cut_off_this_pc(self):
        d, s = self.pair()
        with self.assertRaisesRegex(Trouble, "this PC"):
            d.disconnect_device(self.dev(s, "the-pc"))

    def test_nothing_dangerous_can_be_sent(self):
        d, _s = self.pair()
        for order in (0x0040, 0x0605, 0x0607, 0x0613, 0x1405, 0x1406, 0x060A):  # reset, power, forget one, forget all
            with self.assertRaises(ValueError):
                d._order(order)
        allowed = sennheiser.ORDERS | set(sennheiser.QUESTIONS) | {0x1002, 0x1003, 0x1400, 0x1401, 0x1404, 0x1407, 0x1409}
        self.assertLessEqual({c for c, _p in self.fake.told}, allowed)

    def test_switched_off_meanwhile(self):
        d, _s = self.pair()
        with socket.socket(fileno=os.dup(self.fake.fd)) as s:
            s.shutdown(socket.SHUT_RDWR)
        with self.assertRaises(Trouble):
            d.set("bass", True)


class Which(unittest.TestCase):
    def test_matching(self):
        dev = {"Name": "ACCENTUM Plus", "Address": "80:C3:BA:00:00:01", "Paired": True, "Connected": True, "Icon": "audio-headphones",
               "UUIDs": ["0000110b-0000-1000-8000-00805f9b34fb", sennheiser.Sennheiser.uuid.upper()]}
        other = dict(dev, Name="Other buds", Address="80:C3:BA:00:00:02", Connected=False, UUIDs=dev["UUIDs"][:1])
        phone = dict(other, Name="Phone", Icon="phone")
        rows = hp.paired({f"/org/bluez/hci0/dev_{i}": {"org.bluez.Device1": d} for i, d in enumerate((phone, other, dev))})
        self.assertEqual([(r[1]["Name"], r[3] and r[3].__name__) for r in rows], [("ACCENTUM Plus", "Sennheiser"), ("Other buds", None)])


class Finding(unittest.TestCase):
    def test_closeness(self):
        self.assertEqual([finder.closeness(v)[1] for v in (0, -4, -10, -18)], ["Very close", "Close", "A room or a wall away", "Far off"])
        self.assertEqual(finder.closeness(-45)[1], "Right here")
        self.assertEqual(finder.closeness(None)[1], "No signal")

    def test_trend(self):
        self.assertEqual(finder.trend([-12, -11, -12, -6, -5, -5]), "warmer")
        self.assertEqual(finder.trend([-2, -2, -3, -9, -8, -9]), "colder")
        self.assertEqual(finder.trend([-5, -6, -5, -5, -6, -5]), "")

    def test_sink(self):
        sinks = [{"name": "alsa_output.pci"}, {"name": "bluez_output.80_C3_BA_00_00_01.1"}]
        self.assertEqual(finder.sink_of("80:C3:BA:00:00:01", sinks), "bluez_output.80_C3_BA_00_00_01.1")
        self.assertEqual(finder.sink_of("80:C3:BA:00:00:02", sinks), "")

    def test_chirp(self):
        with tempfile.NamedTemporaryFile(suffix=".wav") as f:
            finder.make_chirp(f.name)
            with wave.open(f.name) as w:
                self.assertAlmostEqual(w.getnframes() / w.getframerate(), 1.95, places=2)

    def test_last_seen_is_off_until_asked_and_deleted_after(self):
        keep = finder.su.conf_get, finder.su.conf_set, finder.wifi_name, finder.place
        store = {}
        finder.su.conf_get, finder.su.conf_set = lambda k, d=None: store.get(k, d), store.__setitem__
        finder.wifi_name, finder.place = lambda: "Home", lambda: {"lat": 40.1, "lon": -74.2, "acc": 80.0}
        try:
            finder.note([("AA", "Mine")])
            self.assertEqual(store, {})
            finder.remember(True)
            finder.note([("AA", "Mine")])
            self.assertEqual((finder.last_seen("AA")["wifi"], finder.last_seen("AA")["lat"]), ("Home", 40.1))
            finder.remember(False)
            self.assertIsNone(finder.last_seen("AA"))
        finally:
            finder.su.conf_get, finder.su.conf_set, finder.wifi_name, finder.place = keep


if __name__ == "__main__":
    unittest.main()
