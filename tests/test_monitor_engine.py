"""python3 -m unittest discover tests   (no root, no Wi-Fi card: the monitor engine's pure parts)"""
import importlib.machinery
import importlib.util
import os
import struct
import unittest

F = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "root", "jays-tech-station-netmon")
spec = importlib.util.spec_from_loader("netmon", importlib.machinery.SourceFileLoader("netmon", F))
nm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nm)

INFO = """	Band 1:
		Frequencies:
			* 2412 MHz [1] (20.0 dBm)
			* 2417.0 MHz [2] (20.0 dBm)
			* 2437 MHz [6] (20.0 dBm)
			* 2484 MHz [14] (disabled)
	Band 2:
			* 5180 MHz [36] (20.0 dBm)
			* 5260 MHz [52] (20.0 dBm) (no IR, radar detection)
			* 5955 MHz [1] (12.0 dBm)
			* 5975 MHz [5] (12.0 dBm)
			* 6055 MHz [21] (12.0 dBm)
"""


class Engine(unittest.TestCase):
    def test_radiotap(self):
        plain = b"\0\0\x08\0\0\0\0\0" + b"x"
        self.assertEqual(nm.radiotap(plain), (8, None, False, False, 0))
        # flags, rate, channel, signal, behind an extra "what's in here" word
        body = b"\x10\x02" + struct.pack("<HH", 2437, 0xA0) + b"\xd8"
        full = struct.pack("<BBHII", 0, 0, 12 + len(body), 0x8000002E, 0) + body
        self.assertEqual(nm.radiotap(full), (19, -40, True, False, 2437))
        for bad in (b"", b"\1" * 8, b"\0\0\xff\xff" + bytes(20), b"\0\0\x08\0\xff\xff\xff\xff"):
            self.assertIsNone(nm.radiotap(bad))

    def test_channels(self):
        f = nm.usable_freqs(INFO)
        self.assertEqual(f, [2412, 2417, 2437, 5180, 5260, 5955, 5975, 6055])
        self.assertEqual(set(nm.hop_plan(f, "2")), {2412, 2417, 2437})
        self.assertEqual(set(nm.hop_plan(f, "25")), {2412, 2417, 2437, 5180, 5260})
        self.assertEqual(set(nm.hop_plan(f, "256")), {2412, 2417, 2437, 5180, 5260, 5975, 6055})
        self.assertGreater(nm.hop_plan(f, "25").count(2437), 0)
        self.assertEqual(nm.hop_plan([], "25"), [])

    def test_thinner(self):
        t = nm.Thinner()
        beacon, probe, data = b"\x80" + bytes(23), b"\x40" + bytes(23), b"\xb0" + bytes(23)
        self.assertEqual([t.keep(beacon, 10.0), t.keep(beacon, 10.5), t.keep(beacon, 12.0)], [True, False, True])
        self.assertTrue(t.keep(probe, 12.0) and t.keep(probe, 12.0))
        self.assertFalse(t.keep(data, 12.0))
        self.assertLessEqual(sum(t.keep(probe, 20.0) for _ in range(5000)), nm.MAX_LINES)


if __name__ == "__main__":
    unittest.main()
