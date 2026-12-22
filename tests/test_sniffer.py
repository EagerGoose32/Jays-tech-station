"""python3 -m unittest discover tests   (no root, no network: reading packets, and judging what they give away)"""
import importlib.machinery
import importlib.util
import os
import random
import struct
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "app"))
import sniffinfo as si  # noqa: E402

spec = importlib.util.spec_from_loader("netmon", importlib.machinery.SourceFileLoader(
    "netmon", os.path.join(ROOT, "root", "jays-tech-station-netmon")))
nm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nm)

PC, TV, GW = b"\xac\xde\x48\0\x11\x22", b"\x00\x1a\x11\xaa\xbb\xcc", b"\xa0\x63\x91\x12\x34\x56"
MDNS = b"\x01\0\x5e\0\0\xfb"


def ip(src, dst, proto, body, eth=(PC, GW)):
    a = lambda x: bytes(int(p) for p in x.split("."))  # noqa: E731
    return eth[1] + eth[0] + b"\x08\0" + struct.pack(">BBHHHBBH", 0x45, 0, 20 + len(body), 0, 0, 64, proto, 0) + a(src) + a(dst) + body


def udp(src, sp, dst, dp, body, **k):
    return ip(src, dst, 17, struct.pack(">HHHH", sp, dp, 8 + len(body), 0) + body, **k)


def tcp(src, sp, dst, dp, body=b"", **k):
    return ip(src, dst, 6, struct.pack(">HHIIBBHHH", sp, dp, 0, 0, 0x50, 0x18, 0, 0, 0) + body, **k)


def label(n):
    return b"".join(bytes([len(x)]) + x.encode() for x in n.split(".")) + b"\0"


def dns(asked=(), answers=(), reply=True):
    b = struct.pack(">HHHHHH", 1, 0x8400 if reply else 0x100, len(asked), len(answers), 0, 0)
    b += b"".join(label(n) + b"\0\1\0\1" for n in asked)
    return b + b"".join(label(n) + struct.pack(">HHIH", t, 1, 60, len(v)) + v for n, t, v in answers)


def hello(host):
    h = host.encode()
    ext = struct.pack(">HHHBH", 0, len(h) + 5, len(h) + 3, 0, len(h)) + h
    ch = b"\3\3" + bytes(32) + b"\0" + b"\0\2\x13\1" + b"\1\0" + struct.pack(">H", len(ext)) + ext
    return b"\x16\3\1" + struct.pack(">H", len(ch) + 4) + b"\1" + len(ch).to_bytes(3, "big") + ch


def run(*frames):
    s = nm.Sniffer()
    for f in frames:
        s.feed(f, nm.parse(f), 100.0)
    return s.report(101.0)


class Reading(unittest.TestCase):
    def test_a_tv_introduces_itself(self):
        r = run(udp("192.168.1.14", 5353, "224.0.0.251", 5353, dns(answers=[
            ("_googlecast._tcp.local", 12, label("Den TV._googlecast._tcp.local")), ("dentv.local", 1, bytes([192, 168, 1, 14]))]),
            eth=(TV, MDNS)))
        d = r["devices"]["00:1a:11:aa:bb:cc"]
        self.assertEqual((d["names"], d["ips"]), (["Den TV", "dentv"], ["192.168.1.14"]))
        self.assertEqual(si.device_kind(d)[0], "tv")
        self.assertNotIn("01:00:5e:00:00:fb", r["devices"])

    def test_dhcp(self):
        opts = b"\x63\x82\x53\x63" + b"\x35\1\1" + b"\x0c\x09Pixel-8-a" + b"\x3c\x0fandroid-dhcp-15" + b"\xff"
        d = run(udp("0.0.0.0", 68, "255.255.255.255", 67, b"\1" + bytes(235) + opts, eth=(TV, b"\xff" * 6)))["devices"]["00:1a:11:aa:bb:cc"]
        self.assertEqual((d["names"], d["system"], si.device_kind(d)[0]), (["Pixel-8-a"], "android-dhcp-15", "phone"))

    def test_sites_get_their_names(self):
        r = run(udp("9.9.9.9", 53, "192.168.1.9", 5000, dns(["ads.doubleclick.net"], [("x.cdn.net", 1, bytes([142, 250, 1, 1]))]), eth=(GW, PC)),
                tcp("192.168.1.9", 1, "142.250.1.1", 443, b"\x17data"), tcp("192.168.1.9", 2, "1.2.3.4", 443, hello("Example.org")),
                tcp("192.168.1.9", 3, "5.6.7.8", 80, b"GET / secret"))
        s = {x["name"] or x["ip"]: x for x in r["sites"]}
        self.assertEqual(si.site_info(s["ads.doubleclick.net"])[0], "ads")
        self.assertEqual(si.site_info(s["example.org"])[0], "normal")
        self.assertEqual(si.site_info(s["5.6.7.8"])[0], "plain")
        self.assertEqual(s["example.org"]["who"], ["ac:de:48:00:11:22"])
        self.assertNotIn("secret", str(r))

    def test_unencrypted_video_counts_against_the_camera(self):
        r = run(udp("192.168.1.30", 5353, "224.0.0.251", 5353, dns(), eth=(TV, MDNS)),
                tcp("192.168.1.9", 6000, "192.168.1.30", 554, b"DESCRIBE", eth=(PC, TV)))
        self.assertEqual((r["devices"]["00:1a:11:aa:bb:cc"]["plain"], r["devices"]["ac:de:48:00:11:22"]["plain"]), ({"video": 1}, {}))

    def test_vpn_interface(self):
        bare = tcp("10.2.0.2", 1, "1.2.3.4", 443, hello("example.org"))[14:]
        back = tcp("1.2.3.4", 443, "10.2.0.2", 1, b"hi")[14:]
        r = run(nm.as_ethernet(bare), nm.as_ethernet(back))
        self.assertEqual(r["sites"][0]["name"], "example.org")
        d = r["devices"]["00:00:00:00:00:00"]
        self.assertEqual((d["up"], d["down"]), (len(bare) + 14, len(back) + 14))

    def test_garbage_doesnt_crash(self):
        rnd, s = random.Random(2), nm.Sniffer()
        base = [udp("192.168.1.14", 5353, "224.0.0.251", p, dns(["a.b"], [("_x._tcp.local", 12, label("y._x")), ("z", 33, bytes(9))]))
                for p in (5353, 53, 5355, 1900, 67, 137)] + [tcp("192.168.1.9", 1, "1.2.3.4", 443, hello("example.org"))]
        for _ in range(6000):
            f = bytearray(rnd.choice(base))
            for _ in range(rnd.randrange(1, 9)):
                f[rnd.randrange(12, len(f))] = rnd.randrange(256)
            f = bytes(f[:rnd.randrange(14, len(f) + 1)])
            p = nm.parse(f)
            if p:
                s.feed(f, p, 1.0)
        s.report(2.0)
        self.assertFalse(nm.dns_message(b"\0" * 5 + b"\1" + bytes(6) + b"\xc0\x0c")[1])  # a name that points at itself


class Judging(unittest.TestCase):
    def test_types(self):
        for names, says, vendor, want in ((["Jays-iPhone"], [], "", "phone"), ([], ["_ipp._tcp.local"], "", "printer"),
                                          ([], [], "Hangzhou Hikvision", "camera"), ([], [], "Espressif Inc.", "iot"),
                                          (["DESKTOP-AB12"], [], "", "computer"), (["living-room-roku"], [], "", "tv"),
                                          ([], ["Linux UPnP/1.0 Sonos/80"], "", "speaker"), ([], [], "", "unknown"),
                                          (["technology"], [], "", "unknown"), (["Galaxy-Watch8"], [], "", "watch")):
            self.assertEqual(si.device_kind({"names": names, "says": says}, vendor)[0], want, (names, says, vendor))
        self.assertEqual(si.device_kind({}, "Netgear", gateway=True)[0], "router")
        self.assertEqual(si.device_kind({"names": ["cam"]}, me=True)[0], "me")

    def test_risk_goes_up_with_reasons(self):
        quiet, _ = si.device_risk({}, "computer", [], True)
        tv, why = si.device_risk({"dns": 4}, "tv", ["samsungacr.com", "www.doubleclick.net", "netflix.com"])
        cam, _ = si.device_risk({"plain": {"video": 9}}, "camera")
        self.assertEqual((quiet, si.level(quiet)), (0, "Low"))
        self.assertEqual(si.level(tv), "High")
        self.assertGreaterEqual(len(why), 4)
        self.assertEqual(si.level(cam), "High")
        self.assertIn("Jay's iPhone", " ".join(si.device_risk({"names": ["Jay's iPhone"]}, "phone", [], True)[1]))

    def test_lookalike_sites_dont_match(self):
        self.assertTrue(si.on_list("stats.g.doubleclick.net", si.TRACKERS))
        for n in ("notdoubleclick.net", "doubleclick.net.example.org", "net", ""):
            self.assertFalse(si.on_list(n, si.TRACKERS), n)


if __name__ == "__main__":
    unittest.main()
