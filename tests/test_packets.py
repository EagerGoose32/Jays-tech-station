"""python3 -m unittest discover tests   (no root, no network: taking single packets apart for the Packets tab)"""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_sniffer import GW, MDNS, PC, TV, dns, hello, label, nm, run, tcp, udp  # noqa: E402

import packets  # noqa: E402

GET = b"GET /status?x=1 HTTP/1.1\r\nHost: printer.lan\r\nUser-Agent: test\r\n\r\nhello"
ARP = b"\xff" * 6 + TV + b"\x08\x06\0\1\x08\0\6\4\0\1" + TV + bytes([192, 168, 1, 14]) + bytes(6) + bytes([192, 168, 1, 1])


class Decoding(unittest.TestCase):
    def test_plain_http_is_readable(self):
        p = packets.Packet(tcp("192.168.1.9", 5000, "192.168.1.30", 80, GET))
        self.assertEqual((p.src, p.dst, p.sport, p.dport, p.kind), ("192.168.1.9", "192.168.1.30", 5000, 80, "HTTP"))
        self.assertEqual(p.info, "GET /status?x=1 HTTP/1.1  (printer.lan)")
        self.assertIn("hello", p.text())
        self.assertIn(("User-Agent", "test"), p.layers[-1][1])
        self.assertEqual([t.split(":")[0] for t, _f in p.layers], ["Ethernet", "IPv4", "TCP", "HTTP"])

    def test_encrypted_stays_closed(self):
        p = packets.Packet(tcp("192.168.1.9", 1, "1.2.3.4", 443, hello("example.org")))
        self.assertEqual((p.kind, p.info, p.encrypted, p.text()), ("TLS", "Client Hello for example.org", True, ""))
        p = packets.Packet(tcp("192.168.1.9", 1, "1.2.3.4", 443, b"\x17\3\3\0\x05looks like text"))
        self.assertEqual((p.encrypted, p.text()), (True, ""))
        self.assertEqual(packets.Packet(udp("192.168.1.9", 1, "1.2.3.4", 443, b"\xc0" + bytes(50))).kind, "QUIC")

    def test_names(self):
        q = packets.Packet(udp("192.168.1.9", 5000, "9.9.9.9", 53, dns(["example.org"], reply=False)))
        self.assertEqual((q.kind, q.info), ("DNS", "Looking up example.org (A)"))
        a = packets.Packet(udp("9.9.9.9", 53, "192.168.1.9", 5000, dns(["example.org"], [("example.org", 1, bytes([1, 2, 3, 4]))])))
        self.assertEqual(a.info, "Answer: example.org (A) → 1.2.3.4")
        self.assertEqual(a.talk, q.talk)  # both ways of one conversation
        m = packets.Packet(udp("192.168.1.14", 5353, "224.0.0.251", 5353, dns(answers=[
            ("_googlecast._tcp.local", 12, label("Den TV._googlecast._tcp.local"))]), eth=(TV, MDNS)))
        self.assertIn("Den TV", m.info)

    def test_housekeeping(self):
        p = packets.Packet(ARP)
        self.assertEqual((p.kind, p.info), ("ARP", "Who has 192.168.1.1? Tell 192.168.1.14"))
        self.assertEqual(packets.Packet(tcp("1.1.1.1", 1, "2.2.2.2", 2)).info, "Got it (ACK)")

    def test_padding_isnt_part_of_the_message(self):
        self.assertEqual(packets.Packet(tcp("1.1.1.1", 1, "2.2.2.2", 2) + bytes(6)).body, b"")

    def test_vpn_has_no_ethernet_layer(self):
        p = packets.Packet(nm.as_ethernet(tcp("10.2.0.2", 1, "1.2.3.4", 80, GET)[14:]))
        self.assertEqual((p.kind, p.layers[0][0].split(":")[0]), ("HTTP", "IPv4"))

    def test_garbage_doesnt_crash(self):
        rnd = random.Random(3)
        base = [udp("192.168.1.14", 5353, "224.0.0.251", p, dns(["a.b"], [("z", t, bytes(9)) for t in (1, 12, 16, 33, 28)]))
                for p in (5353, 53, 67, 1900)] + [tcp("1.1.1.1", 1, "1.2.3.4", 443, hello("x.org")), tcp("1.1.1.1", 1, "1.2.3.4", 80, GET),
                                                 ARP, tcp("1.1.1.1", 1, "1.2.3.4", 53, b"\0\x20" + dns(["a.b"]))]
        for _ in range(12000):
            f = bytearray(rnd.choice(base))
            for _ in range(rnd.randrange(0, 9)):
                f[rnd.randrange(12, len(f))] = rnd.randrange(256)
            f = bytes(f[:rnd.randrange(0, len(f) + 1)])
            p = packets.Packet(f)
            p.text(), p.talk, p.encrypted, packets.hexdump(f)
        p = packets.Packet(udp("1.1.1.1", 53, "2.2.2.2", 1, b"\0" * 5 + b"\1" + bytes(6) + b"\xc0\x0c"))
        self.assertEqual(p.kind, "DNS")  # a name that points at itself

    def test_hexdump(self):
        self.assertEqual(packets.hexdump(b"Hi\0" + bytes(14)).splitlines()[0],
                         "0000  48 69 00 00 00 00 00 00  00 00 00 00 00 00 00 00  Hi..............")


class Engine(unittest.TestCase):
    def test_budget(self):
        b = nm.Budget()
        got = [b.take(bytes(100), 5.0) for _ in range(500)]
        self.assertEqual((sum(x is not None for x in got), b.skipped), (b.PER_SECOND, 500 - b.PER_SECOND))
        self.assertEqual(len(b.take(bytes(9000), 6.0)), b.EACH)  # a new second
        self.assertLessEqual(sum(len(b.take(bytes(9000), 7.0) or b"") for _ in range(500)), b.BYTES)

    def test_the_summary_still_has_no_contents(self):
        r = run(tcp("192.168.1.9", 5000, "192.168.1.30", 80, GET, eth=(PC, GW)))
        self.assertNotIn("hello", str(r))
        self.assertNotIn("packet", r)


if __name__ == "__main__":
    unittest.main()
