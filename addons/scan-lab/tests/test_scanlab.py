"""python3 -m unittest discover tests   (no radios, no internet, no GTK needed)"""
import math
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from scanlab import frames as fr  # noqa: E402
from scanlab import hearing as hr  # noqa: E402
from scanlab import planes as pl  # noqa: E402
from scanlab import signatures as sg  # noqa: E402
from scanlab import sorting as so  # noqa: E402


def u16(n):
    return f"{n:08x}-0000-1000-8000-00805f9b34fb"


def ble(mac="4a:11:22:33:44:55", name="", mfg=None, sd=None, uuids=(), rssi=-60):
    return {"mac": mac, "ssid": name, "type": "BLE", "rssi": rssi,
            "raw": {"Address": mac.upper(), "AddressType": "random", "ManufacturerData": mfg or {},
                    "ServiceData": sd or {}, "UUIDs": list(uuids)}}


def wifi(ssid, mac="02:11:22:33:44:55", rssi=-60):
    return {"mac": mac, "ssid": ssid, "type": "WIFI", "rssi": rssi}


def top(net):
    h = sg.check(net)
    return (h[0].cat, h[0].score) if h else None


class Signals(unittest.TestCase):
    def test_body_camera(self):
        self.assertEqual(top(ble(sd={u16(0xFE6B): list(b"\x01BWCDEVICE\x02")})), ("BODY_CAM", 90))
        self.assertEqual(top(ble(mfg={0x034D: [1, 2, 3]})), ("BODY_CAM", 60))
        self.assertEqual(top(wifi("AB4-X60A1234")), ("BODY_CAM", 80))

    def test_cheap_watch_is_not_a_body_camera(self):
        mac = "4a:11:22:33:44:55"
        self.assertIsNone(top(ble(mac, "ID205", {0x034D: [0x4A, 0x11, 0x22, 0x33, 0x44, 0x55, 9]})))

    def test_flock(self):
        self.assertEqual(top(wifi("Flock-A1B2C3")), ("ALPR", 88))
        self.assertEqual(top(ble(name="FS Ext Battery")), ("ALPR", 80))
        self.assertEqual(top(ble(mfg={0x09C8: [0, 1]})), ("ALPR", 45))

    def test_police_words_stand_alone(self):
        for s in ("SHERIFF-12", "PD_Unit4", "Unit K9", "police12"):
            self.assertTrue(sg.names_police(s), s)
        for s in ("PAW Patrol", "AB36PD", "Updates", "SpdNet", "NETGEAR42"):
            self.assertFalse(sg.names_police(s), s)

    def test_trackers_only_when_away(self):
        self.assertEqual(top(ble(mfg={0x004C: [0x12, 0x19] + [0] * 25})), ("TRACKER", 70))
        self.assertIsNone(top(ble(mfg={0x004C: [0x12, 0x02, 0, 1]})))     # near its owner
        self.assertIsNone(top(ble(mfg={0x004C: [0x10, 0x05, 1, 2, 3]})))  # just an iPhone

    def test_quest_is_not_glasses(self):
        self.assertEqual(top(ble(mfg={0x01AB: [1]})), ("GLASSES", 45))
        self.assertIsNone(top(ble(name="Meta Quest 3S", mfg={0x01AB: [1]})))

    def test_address_blocks(self):
        self.assertEqual(top(wifi("", "00:25:df:01:02:03")), ("BODY_CAM", 75))
        self.assertEqual(top(wifi("", "60:60:1f:01:02:03")), ("DRONE", 60))
        n = ble("60:60:1f:01:02:03", "Osmo Pocket")
        n["raw"]["AddressType"] = "public"
        self.assertIsNone(top(n))
        self.assertIsNone(top(ble("00:25:df:01:02:03")))  # random BLE address: the block means nothing

    def test_agreeing_clues_add_up(self):
        one = sg.check(ble(uuids=[u16(0xFC81)]))[0]
        n = ble("00:25:df:01:02:03", uuids=[u16(0xFC81)])
        n["raw"]["AddressType"] = "public"
        both = sg.check(n)[0]
        self.assertGreater(both.score, one.score)
        self.assertLessEqual(both.score, 90)

    def test_ordinary_things_stay_quiet(self):
        for n in (wifi("NETGEAR42", "a0:63:91:00:00:01"), wifi("xfinitywifi"), wifi(""), wifi("FBI Surveillance Van"),
                  ble(name="Galaxy Watch8", mfg={0x0075: [1, 2]}), ble(name="JBL Flip 6"), ble(), ble(name="Wireless Controller")):
            self.assertIsNone(top(n), n)

    def test_garbage_doesnt_crash(self):
        for sd in ([], [0x0D], [0x0D] * 27, [0xFF] * 40, None):
            sg.check(ble(sd={u16(0xFFFA): sd, "junk": sd}, mfg={0x004C: sd, 0x034D: sd}, uuids=["x", ""]))


class Drones(unittest.TestCase):
    ID = bytes([0x02, 0x12]) + b"1581F4TEST0000000001" + bytes(3)

    def loc(self, lat, lon):
        return bytes([0x12, 0x20, 90, 40, 0]) + struct.pack("<ii", int(lat * 1e7), int(lon * 1e7)) + \
            struct.pack("<HHH", 2100, 2100, 2200) + bytes(6)

    def test_messages_one_at_a_time(self):
        self.assertEqual((len(self.ID), len(self.loc(1, 1))), (25, 25))
        i = sg.remote_id(b"\x0d\x01" + self.ID)
        i = sg.remote_id(b"\x0d\x02" + self.loc(40.8, -74.4), i)
        self.assertEqual((i["id"], i["type"]), ("1581F4TEST0000000001", "Multirotor"))
        self.assertAlmostEqual(i["lat"], 40.8, 5)
        self.assertEqual((i["height_ft"], i["mph"], i["airborne"]), (328, 22, True))

    def test_pack_and_no_gps(self):
        pack = b"\x0d\x01\xf2\x19\x02" + self.ID + self.loc(0, 0)
        i = sg.remote_id(pack)
        self.assertEqual(i["id"], "1581F4TEST0000000001")
        self.assertNotIn("lat", i)

    def test_watcher_keeps_the_drone(self):
        w = sg.Watcher()
        for m in (self.ID, self.loc(40.8, -74.4)):
            w.feed([ble(sd={u16(0xFFFA): list(b"\x0d\x01" + m)})], None, now=1000)
        d = next(iter(w.seen.values()))
        self.assertIn("lat", d["drone"])
        self.assertIn("id", d["drone"])


class Watching(unittest.TestCase):
    def test_alert_once_and_not_for_weak(self):
        w, cats = sg.Watcher(), set(sg.DEFAULT_ON)
        flock, weak = wifi("Flock-A1B2C3"), wifi("1234-5g", "02:00:00:00:00:09")
        self.assertEqual(len(w.alerts(w.feed([flock, weak], None, now=1000), cats, 50, now=1000)), 1)
        self.assertEqual(w.alerts(w.feed([flock], None, now=1010), cats, 50, now=1010), [])
        self.assertEqual(len(w.alerts(w.feed([flock], None, now=4000), cats, 50, now=4000)), 1)

    def test_skip_and_loudest_spot(self):
        w = sg.Watcher()
        self.assertEqual(w.feed([wifi("Flock-A")], None, skip={"02:11:22:33:44:55"}, now=1), [])
        w.feed([wifi("Flock-A", rssi=-80)], {"lat": 1, "lon": 1}, now=10)
        w.feed([wifi("Flock-A", rssi=-50)], {"lat": 2, "lon": 2}, now=20)
        w.feed([wifi("Flock-A", rssi=-90)], {"lat": 3, "lon": 3}, now=30)
        self.assertEqual(next(iter(w.seen.values()))["lat"], 2)
        self.assertEqual((len(w.here(now=40)), len(w.here(now=400))), (1, 0))


def ie(i, d):
    return bytes([i, len(d)]) + d


class Frames(unittest.TestCase):
    AP, ME, ALL = bytes.fromhex("020000000100"), bytes.fromhex("e4aaea010203"), b"\xff" * 6

    def beacon(self, ssid=b"Home", extra=b"", cap=0x11, sub=0x80, src=None):
        a = src or self.AP
        return bytes([sub, 0, 0, 0]) + self.ALL + a + a + b"\0\0" + bytes(8) + b"\x64\0" + struct.pack("<H", cap) + \
            ie(0, ssid) + ie(3, b"\x06") + extra

    def read(self, *frames, freq=2437, now=100.0):
        r = fr.Reader()
        for f in frames:
            r.frame(f, freq, -50, now)
        return r.take()

    def test_network(self):
        rsn = ie(48, bytes.fromhex("0100000fac040100000fac040200000fac02000fac080000"))
        n = self.read(self.beacon(extra=rsn), freq=2442)[0][0]
        self.assertEqual((n["mac"], n["ssid"], n["freq"]), ("02:00:00:00:01:00", "Home", 2437))  # leaked from channel 6
        self.assertEqual(n["rsn"], {"akm": ["PSK", "SAE"], "ciph": ["CCMP"]})
        self.assertTrue(n["privacy"])

    def test_hidden_name_filled_in_by_a_reply(self):
        n = self.read(self.beacon(b"\0" * 8), self.beacon(b"Secret", sub=0x50), self.beacon(b""))[0]
        self.assertEqual([x["ssid"] for x in n], ["Secret"])

    def probe(self, src, ssid=b"", wfa=False):
        return b"\x40\0\0\0" + self.ALL + src + self.ALL + b"\0\0" + ie(0, ssid) + ie(1, b"\x02\x04") + \
            (ie(221, fr.WFA_FLOCK) if wfa else b"")

    def test_quiet_flock_camera(self):
        self.assertEqual(top(self.read(self.probe(self.ME))[1][0]), ("ALPR", 60))
        self.assertEqual(top(self.read(self.probe(self.ME, wfa=True), self.probe(self.ME))[1][0]), ("ALPR", 75))
        self.assertLess(top(self.read(self.probe(self.ME, b"HomeWiFi"))[1][0])[1], sg.PROBABLE)  # asks for a name: weak at best
        self.assertIsNone(top(self.read(self.probe(bytes.fromhex("a06391000001")))[1][0]))  # some other maker

    def test_phones_are_not_kept(self):
        aps, extras = self.read(self.probe(bytes.fromhex("da0102030405"), b"Moms House"))
        self.assertEqual((aps, extras), ([], []))
        self.assertNotIn("Moms House", str(self.read(self.probe(self.ME, b"Moms House"))))

    def test_wifi_drone(self):
        rid = bytes.fromhex("fa0bbc0d") + b"\x01\xf2\x19\x01" + Drones.ID
        n = self.read(self.beacon(b"RID", ie(221, rid), src=bytes.fromhex("60601f0a0b0c")))[0][0]
        self.assertEqual(top(n), ("DRONE", 95))
        w = sg.Watcher()
        w.feed([n], None)
        self.assertEqual(w.seen[n["mac"]]["drone"]["id"], "1581F4TEST0000000001")

    def bye(self, everybody=True, signed=False):
        return bytes([0xC0, 0x40 if signed else 0, 0, 0]) + (self.ALL if everybody else self.ME) + self.AP + self.AP + b"\0\0\7\0"

    def test_deauth_attack(self):
        ex = self.read(self.beacon(b"Cafe"), *[self.bye()] * 20)[1]
        self.assertEqual(top(ex[0]), ("ATTACK", 85))
        self.assertIn("Cafe", sg.check(ex[0])[0].why)
        w = sg.Watcher()
        w.feed(ex, None)
        self.assertEqual(w.seen["attack-02:00:00:00:01:00"]["addr"], "02:00:00:00:01:00")

    def test_normal_goodbyes_are_fine(self):
        self.assertEqual(self.read(*[self.bye(False)] * 12)[1], [])
        self.assertEqual(self.read(*[self.bye(signed=True)] * 200)[1], [])

    def test_slow_steady_attack(self):
        d, got = fr.Deauth(), 0
        for i in range(30):
            got = d.frame("x", False, 100 + i * 0.7)
        self.assertTrue(got)

    def test_garbage_doesnt_crash(self):
        import random
        rnd, r = random.Random(1), fr.Reader()
        base = [self.beacon(extra=ie(48, bytes(20)) + ie(221, fr.WPA_OUI + bytes(9))), self.probe(self.ME, wfa=True), self.bye()]
        for _ in range(4000):
            f = bytearray(rnd.choice(base))
            for _ in range(rnd.randrange(1, 8)):
                f[rnd.randrange(len(f))] = rnd.randrange(256)
            r.frame(bytes(f[:rnd.randrange(len(f) + 1)]), rnd.choice((2412, 5180, 6135)), rnd.choice((None, -40)), rnd.random() * 99)
        for n in sum(r.take(), []):
            sg.check(n)


class Planes(unittest.TestCase):
    def row(self, **k):
        return dict({"hex": "abc123", "flight": "N123AB  ", "r": "N123AB", "t": "C172", "category": "A1", "alt_baro": 1000,
                     "gs": 80.0, "track": 90, "lat": 40.81, "lon": -74.40}, **k)

    def one(self, **k):
        return pl.parse([self.row(**k)], 40.80, -74.40)[0]

    def test_basics(self):
        p = self.one()
        self.assertEqual((p["call"], p["dir"], p["kind"], pl.altitude(p), pl.speed(p)), ("N123AB", "N", "small", "1,000 ft", "92 mph"))
        self.assertAlmostEqual(p["miles"], 0.69, 1)
        self.assertEqual(pl.altitude(self.one(alt_baro="ground")), "on the ground")
        self.assertEqual(pl.altitude(self.one(alt_baro=-175)), "very low")

    def test_kinds(self):
        self.assertEqual(self.one(hex="a00137")["kind"], "police")          # on the list (N1NJ)
        self.assertEqual(self.one(ownOp="SOMEWHERE COUNTY SHERIFF")["kind"], "police")
        self.assertEqual(self.one(ownOp="STATE OF NEW JERSEY")["kind"], "gov")
        self.assertEqual(self.one(ownOp="BALTIMORE COUNTY MARYLAND")["kind"], "gov")
        self.assertEqual(self.one(ownOp="WEST COAST CUSTOMS LLC")["kind"], "small")
        self.assertEqual(self.one(ownOp="MORRIS COUNTY FLYING CLUB")["kind"], "small")
        self.assertEqual(self.one(flight="EJA976", t="C68A")["kind"], "jet")
        self.assertEqual(self.one(flight="EDV5455", t="CRJ9", category="A3")["kind"], "airline")
        self.assertEqual(self.one(t="R44")["kind"], "heli")
        self.assertEqual(self.one(dbFlags=1, t="C130")["kind"], "military")

    def test_bad_rows_are_skipped(self):
        self.assertEqual(pl.parse([None, {}, {"hex": "a"}, self.row(lat=None), self.row(category="C2"), self.row(lat="x")], 0, 0), [])
        self.assertTrue(pl.describe(self.one(gs=None, track=None, alt_baro=None, flight=None, r=None, t=None)))

    def test_position_is_rounded(self):
        for _n, u in pl.urls(40.812345, -74.456789, 25):
            self.assertIn("40.75/", u)  # the middle of the box, not you
            self.assertIn("-74.50/", u)

    def fly(self, path):
        lo, got = pl.Loiter(), False
        for i, (la, ln, trk) in enumerate(path):
            got = lo.update(self.one(lat=la, lon=ln, track=trk), now=1000 + i * 10)
        return got

    def test_circling(self):
        circle = [(40.8 + 0.01 * math.cos(a), -74.4 + 0.0132 * math.sin(a), (math.degrees(a) + 90) % 360)
                  for a in (i * math.radians(15) for i in range(60))]
        self.assertTrue(self.fly(circle))
        self.assertFalse(self.fly([(40.5 + i * 0.004, -74.4, 0) for i in range(60)]))


class Hearing(unittest.TestCase):
    def test_silence_is_never_an_all_clear(self):
        t = hr.empty(0, 0, True, True, 60)
        self.assertIn("NOT an all-clear", t)
        self.assertIn("Wi-Fi:", t)
        self.assertIn("Bluetooth:", t)
        self.assertEqual(hr.listening(0, 0, True, True, 60), "Not hearing anything.")

    def test_give_it_a_moment_first(self):
        self.assertIn("few seconds", hr.empty(0, 0, True, True, 5))
        self.assertEqual(hr.deaf(0, 0, True, True, 5), [])

    def test_heard_plenty_but_nothing_flagged(self):
        t = hr.empty(14, 1, True, True, 60)
        self.assertIn("14 Wi-Fi networks and 1 Bluetooth device.", t)
        self.assertIn("nothing to flag", t)
        self.assertNotIn("isn't hearing", t)

    def test_hidden_weak_guesses_are_mentioned(self):
        self.assertIn("1 weak guess is hidden", hr.empty(3, 3, True, True, 60, hidden=1))
        self.assertIn("2 weak guesses are hidden", hr.empty(3, 3, True, True, 60, hidden=2))

    def test_one_silent_radio(self):
        self.assertIn("isn't hearing any Wi-Fi", hr.empty(0, 5, True, True, 60))
        self.assertEqual(hr.deaf(0, 5, False, True, 60), [])  # switched off on purpose
        self.assertIn("Monitor mode", hr.empty(0, 5, True, True, 60, monitor=True))
        self.assertIn("password", hr.empty(0, 5, True, True, 60, no_password=True))
        self.assertIn("busy", hr.empty(0, 5, True, True, 60, busy=True))

    def test_only_hearing_its_own_router(self):
        self.assertIn("one channel (165)", hr.empty(3, 2, True, True, 60, channel=165))
        self.assertNotIn("one channel", hr.empty(3, 2, True, True, 8, channel=165))  # too early to say

    def test_no_verdict_while_a_radio_is_still_starting(self):
        t = hr.empty(0, 2, True, True, 8)
        self.assertIn("Still waiting for the first Wi-Fi", t)
        self.assertNotIn("nothing to flag", t)

    def test_around_lists_everything_flagged_first(self):
        live = [dict(wifi("Cafe", mac="02:00:00:00:00:01", rssi=-40), seen=100),
                dict(ble(mac="02:00:00:00:00:02", rssi=-80), seen=100, maker="Acme"),
                dict(wifi("Gone", mac="02:00:00:00:00:03"), seen=10)]
        hit = [sg.Hit("BODY_CAM", "Body camera", 90, "test")]
        f = {"mac": "02:00:00:00:00:02", "addr": "02:00:00:00:00:02", "type": "BLE", "name": "", "rssi": -80,
             "last": 100, "hits": hit}
        attack = dict(f, mac="attack:1", addr="02:00:00:00:00:09", type="ATTACK")
        rows = hr.around(live, {f["mac"]: f, "attack:1": attack}, now=110)
        self.assertEqual([n["mac"][-2:] for n, _f in rows], ["02", "09", "01"])  # flags first, the old one gone
        self.assertIsNone(rows[-1][1])
        self.assertEqual(len(hr.around(live, {}, "acme", 110)), 1)
        self.assertEqual(len(hr.around(live, {}, "zzz", 110)), 0)

    def test_planes_that_dont_answer_arent_still_loading(self):
        self.assertEqual(hr.planes_line(True, False, 0, False, "", 0, ""), "Looking…")
        t = hr.planes_line(True, False, 0, False, "adsb.fi: error 403", 40, "")
        self.assertIn("aren't answering", t)
        self.assertIn("40 s", t)
        self.assertIn("5 min ago", hr.planes_line(True, True, 3, False, "timed out", 0, "5 min ago"))
        self.assertEqual(hr.planes_line(True, True, 3, False, "", 0, ""), "3 in the air")
        self.assertEqual(hr.planes_line(False, True, 3, False, "x", 0, ""), "Off")
        self.assertEqual(hr.planes_line(True, False, 0, False, "", 0, "", "Waiting for your VPN"), "Waiting for your VPN")


class Sorting(unittest.TestCase):
    WPA2 = "[WPA2-PSK-CCMP][ESS]"

    def net(self, name, mac, rssi=-60, auth=WPA2, ch=36, seen=100.0):
        return {"mac": mac, "ssid": name, "type": "WIFI", "rssi": rssi, "auth": auth, "channel": ch,
                "freq": 5000 + 5 * ch, "seen": seen}

    def test_groups(self):
        for name, auth, want in (("Smith family", self.WPA2, "wifi"), ("Hotel guest", "[ESS]", "open"), ("", self.WPA2, "hidden"),
                                 ("Jo's iPhone", self.WPA2, "phone"), ("DIRECT-roku-123", self.WPA2, "tv"),
                                 ("DIRECT-4F-HP OfficeJet", self.WPA2, "smart"), ("Toyota Corolla", self.WPA2, "car"),
                                 ("Bedford Inn", self.WPA2, "wifi"), ("Kiana", self.WPA2, "wifi")):
            self.assertEqual(so.group(self.net(name, "02:00:00:00:00:01", auth=auth)), want, name)
        led = {"mac": "02:00:00:00:00:02", "ssid": "MELK-AB12", "type": "BLE", "gadget": {"kind": "other"}}
        self.assertEqual(so.group(led), "smart")
        self.assertEqual(so.group(dict(led, ssid="", gadget={"kind": "watch"})), "wear")
        self.assertEqual(so.group(led, mine=True), "mine")
        self.assertEqual(so.group(led, flagged=True, mine=True), "flag")

    def test_one_name_is_one_row_and_hidden_ones_find_their_box(self):
        rows = [(self.net("Inn", "00:19:92:00:00:0a", -70), None), (self.net("Inn", "00:19:92:00:01:0a", -80, ch=48), None),
                (self.net("", "00:19:92:00:00:09", -70), None), (self.net("", "00:19:92:00:00:08", ch=40), None)]
        got = so.Sorter().sort(rows, now=100)
        self.assertEqual([(r["title"], len(r["devs"])) for r in got["wifi"]], [("Inn", 2)])
        self.assertIn("2 signals · 5 GHz ch 36, 48", got["wifi"][0]["sub"])
        self.assertEqual(sorted(r["box"] for r in got["hidden"]), ["", "Inn"])  # the other one is on another channel

    def test_hidden_twin_with_a_changed_front(self):
        named = so.named_boxes([(self.net("Moms", "bc:af:6e:5b:82:57"), None)])
        look = lambda mac, ch=36: so.sibling(self.net("", mac, ch=ch), named)  # noqa: E731
        self.assertEqual(look("be:af:6e:7b:82:57"), "Moms")
        self.assertEqual(look("be:af:6e:7b:82:57", 40), "")   # another channel
        self.assertEqual(look("be:af:6e:7b:82:99"), "")       # another end
        self.assertEqual(look("be:aa:6e:7b:82:57"), "")       # another maker
        self.assertEqual(look("bc:af:6e:7b:82:57"), "")       # both are real addresses, so two different routers

    def test_a_name_you_gave_gets_its_own_row(self):
        a, b = self.net("Inn", "00:19:92:00:00:0a"), dict(self.net("Inn", "00:19:92:00:01:0a"), called="Lobby box")
        got = so.Sorter().sort([(a, None), (b, None)], now=100)["wifi"]
        self.assertEqual({r["title"]: len(r["devs"]) for r in got}, {"Inn": 1, "Lobby box": 1})
        self.assertIn('"Inn"', next(r["sub"] for r in got if r["title"] == "Lobby box"))
        self.assertEqual(len(hr.around([a, b], {}, "lobby", 100)), 1)

    def test_closest_first_without_the_jitter(self):
        s = so.Sorter()
        order = lambda a, b, t: [r["title"] for r in s.sort([  # noqa: E731
            (self.net("A", "02:00:00:00:00:01", a, seen=t), None), (self.net("B", "02:00:00:00:00:02", b, seen=t), None)], now=t)["wifi"]]
        self.assertEqual(order(-50, -60, 100), ["A", "B"])
        self.assertEqual(order(-61, -60, 104), ["A", "B"])  # one wobble isn't a reason to swap
        for t in range(108, 140, 4):
            last = order(-80, -50, t)
        self.assertEqual(last, ["B", "A"])

    def test_new_things_are_marked_but_not_at_the_start(self):
        s = so.Sorter()
        a, b = self.net("A", "02:00:00:00:00:01"), self.net("B", "02:00:00:00:00:02", seen=160.0)
        self.assertFalse(s.sort([(a, None)], now=100)["wifi"][0]["new"])
        got = s.sort([(dict(a, seen=160.0), None), (b, None)], order="new", now=160)["wifi"]
        self.assertEqual([(r["title"], r["new"]) for r in got], [("B", True), ("A", False)])

    def test_odd_input(self):
        rows = [({"mac": "attack:1", "type": "ATTACK", "ssid": None, "rssi": None, "seen": 1}, None),
                ({"mac": "x", "type": "BLE", "seen": 1}, None)]
        got = so.Sorter().sort(rows, now=2)
        self.assertEqual(sum(len(r["devs"]) for g in got.values() for r in g), 2)
        self.assertEqual(so.summary([{"title": t} for t in "abcdef"]), "a, b, c, d and 2 more")


if __name__ == "__main__":
    unittest.main()
