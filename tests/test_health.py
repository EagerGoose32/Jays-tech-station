"""python3 -m unittest discover tests   (no real sensors or logs: the last hour's notes, and what the logs mean)"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import sysutil as su  # noqa: E402
import trouble as tr  # noqa: E402
import vitals as vt  # noqa: E402


def log(*lines, t=1000.0):
    return "\n".join(f"{t + i:.6f} kernel: {x}" for i, x in enumerate(lines))


def kernel(*lines):
    p = tr.Pile()
    tr.read_kernel(log(*lines), p)
    return p.sorted()


class LastHour(unittest.TestCase):
    def test_cpu_and_memory(self):
        self.assertEqual(vt.cpu_ticks("cpu  100 0 50 800 50 0 0 0 30 0\ncpu0 1 1"), (150, 1000))
        self.assertIsNone(vt.cpu_ticks(""))
        self.assertAlmostEqual(vt.ram_used("MemTotal: 1000 kB\nMemFree: 1 kB\nMemAvailable:  250 kB\n"), 75)
        self.assertIsNone(vt.ram_used("MemTotal: 1000 kB"))

    def test_forgets_after_an_hour_and_leaves_holes(self):
        h = vt.History()
        for t in (0, 10, 20, 500, 510):  # asleep between 20 and 500
            h.add(t, {"cpu_t": 40 + t / 100, "gpu_t": None})
        self.assertEqual([len(r) for r in h.lines("cpu_t")], [3, 2])
        self.assertEqual(h.lines("gpu_t"), [])
        self.assertEqual(h.peak("cpu_t"), (45.1, 510))
        self.assertIsNone(h.peak("gpu_t"))
        h.add(4000, {"cpu_t": 50})
        self.assertEqual(h.notes[0][0], 500)

    def files(self, tree, smi="47, 12, 38.2"):
        """A pretend /sys and /proc. Returns the commands that were run."""
        ran = []
        return ran, [mock.patch.object(su, "read", lambda p, d="": tree.get(p, d)),
                     mock.patch.object(su, "listdir", lambda p: sorted({k[len(p) + 1:].split("/")[0] for k in tree if k.startswith(p + "/")})),
                     mock.patch.object(su, "run", lambda c, **k: (ran.append(c[0]), (0, smi, ""))[1]),
                     mock.patch.object(su, "FAKE", None), mock.patch.dict(vt._paths, clear=True)]

    def take(self, tree, *times):
        ran, patches = self.files(tree)
        h = vt.History()
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        for t in times:
            h.take(t)
        return h, ran

    GPU = "/sys/bus/pci/devices/0000:01:00.0"

    def nvidia(self, status, control):
        return {f"{self.GPU}/vendor": "0x10de", f"{self.GPU}/class": "0x030200",
                f"{self.GPU}/power/runtime_status": status, f"{self.GPU}/power/control": control}

    def test_never_wakes_a_sleeping_graphics_card(self):
        h, ran = self.take(self.nvidia("suspended", "auto"), 0, 10, 20)
        self.assertEqual((ran, h.lines("gpu_t")), ([], []))

    def test_asks_a_card_that_naps_less_often(self):
        h, ran = self.take(self.nvidia("active", "auto"), 100, 110, 120, 130)
        self.assertEqual(len(ran), 2)
        self.assertEqual([v for _t, v in h.lines("gpu_t")[0]], [47, 47, 47, 47])
        self.assertEqual(len(self.take(self.nvidia("active", "on"), 100, 110, 120, 130)[1]), 4)

    def test_no_nvidia_means_no_nvidia_smi(self):
        d = "/sys/class/hwmon/hwmon"
        tree = {f"{d}0/name": "nvme", f"{d}0/temp1_input": "30000", f"{d}1/name": "k10temp", f"{d}1/temp3_input": "49000",
                f"{d}1/temp3_label": "Tccd1", f"{d}1/temp1_input": "54000", f"{d}1/temp1_label": "Tctl",
                f"{d}2/name": "amdgpu", f"{d}2/temp1_input": "61000", f"{d}2/temp1_label": "edge"}
        h, ran = self.take(tree, 0)
        self.assertEqual((ran, h.peak("cpu_t")[0], h.peak("gpu_t")[0]), ([], 54, 61))


class WhatWentWrong(unittest.TestCase):
    def one(self, *lines):
        got = kernel(*lines)
        self.assertEqual(len(got), 1, got)
        return got[0]

    def test_out_of_memory_is_counted_per_app(self):
        line = "Out of memory: Killed process 4321 (firefox) total-vm:123kB, anon-rss:1kB, UID:1000"
        f = self.one(line, line)
        self.assertEqual((f["count"], f["level"], f["last"]), (2, "warn", 1001.0))
        self.assertIn("firefox", f["title"])
        p = tr.Pile()
        tr.read_earlyoom('5.0 earlyoom[812]: sending SIGTERM to process 77 uid 1000 "Web Content": badness 900, VmRSS 1 MiB', p)
        self.assertIn("Web Content", p.sorted()[0]["title"])

    def test_drive_errors(self):
        sys_block = {"/sys/block/nvme0n1/device/model": "WD Blue", "/sys/block/sda/device/model": "Old Disk"}
        with mock.patch.object(su, "read", lambda p, d="": sys_block.get(p, d)), mock.patch.object(su, "bus_of", lambda p: "scsi"):
            f = self.one("I/O error, dev nvme0n1, sector 1234 op 0x0:(READ) flags 0x80700",
                         "EXT4-fs error (device nvme0n1p2): ext4_lookup:1700: inode #2: comm ls", "nvme nvme0: I/O 12 QID 3 timeout, aborting")
            self.assertEqual((f["level"], f["page"]), ("bad", "drives"))
            self.assertIn("WD Blue", f["title"])
            self.assertEqual(self.one("critical medium error, dev sda, sector 99")["level"], "bad")
            self.assertEqual(self.one("I/O error, dev sdc, sector 99")["level"], "info")  # gone: a stick that was pulled out
            self.assertEqual(kernel("I/O error, dev loop3, sector 0", "I/O error, dev sr0, sector 0", "I/O error, dev fd0, sector 0"), [])

    def test_the_rest_of_the_kernel(self):
        self.assertEqual(self.one("mce: CPU3: Core temperature is above threshold, cpu clock is throttled (total events = 9)",
                                  "CPU3: Package temperature above threshold, cpu clock throttled")["level"], "info")
        self.assertEqual(self.one("thermal thermal_zone0: acpitz: critical temperature reached, shutting down")["level"], "bad")
        self.assertEqual(self.one("NVRM: Xid (PCI:0000:01:00): 31, pid=1, name=game")["page"], "graphics")
        self.assertIn("nemo crashed", self.one("nemo[991]: segfault at 0 ip 00007f sp 00007f error 4 in libgtk")["title"])
        self.assertIn("steam crashed", self.one("traps: steam[12] general protection fault ip:7f sp:7f error:0")["title"])
        self.assertEqual(kernel("usb 1-2: new high-speed USB device number 5", "CPU3: Core temperature/speed normal"), [])

    def test_worst_first(self):
        got = kernel("nemo[991]: segfault at 0", "thermal thermal_zone0: critical temperature reached", "NVRM: Xid (PCI:1): 31")
        self.assertEqual([f["level"] for f in got], ["bad", "warn", "info"])
        self.assertEqual([tr.verdict(x)[0] for x in (got, got[1:], got[2:], [])], ["bad", "warn", "ok", "ok"])

    def test_no_false_comfort(self):
        self.assertEqual(tr.verdict([], readable=False)[0], "info")
        self.assertIn("cleared", tr.verdict([], cleared=True)[1])
        with mock.patch.object(su, "run", lambda *a, **k: (1, "", "")):  # no log at all
            self.assertEqual(tr.look(), ([], False))

    def test_services(self):
        p = tr.Pile()
        tr.read_units("● cups.service loaded failed failed CUPS Scheduler\n  casper-md5check.service loaded failed failed casper-md5check "
                      "Verify Live ISO checksums\n0 loaded units listed.\n", p)
        got = p.sorted()
        self.assertEqual([(f["key"][1], f["level"]) for f in got], [("cups.service", "warn"), ("casper-md5check.service", "info")])
        self.assertIn("CUPS Scheduler", got[0]["title"])

    def test_how_a_session_ended(self):
        self.assertEqual(tr.how_it_ended("Reached target reboot.target - System Reboot.\nJournal stopped"), "clean")
        self.assertEqual(tr.how_it_ended("Reached target poweroff.target - System Power Off."), "clean")
        self.assertEqual(tr.how_it_ended("PM: suspend entry (deep)"), "asleep")
        self.assertEqual(tr.how_it_ended("PM: suspend entry (deep)\nPM: suspend exit\nStarted something"), "cut")
        boots = tr.read_boots("IDX BOOT ID FIRST ENTRY LAST ENTRY\n"
                              " -1 " + "a" * 32 + " Mon 2026-12-21 10:00:00 EST Mon 2026-12-21 22:30:00 EST\n"
                              "  0 " + "b" * 32 + " Tue 2026-12-22 10:00:00 EST Tue 2026-12-22 11:00:00 EST\n")
        self.assertEqual([b for b, _e in boots], ["a" * 32])  # not the one you're in
        self.assertEqual(tr.when_text(boots[0][1], boots[0][1] + 86400), "yesterday 22:30")

    def test_cleared_until_it_happens_again(self):
        store = {}
        with mock.patch.object(su, "conf_get", lambda k, d=None: store.get(k, d)), \
                mock.patch.object(su, "conf_set", store.__setitem__):
            p = tr.Pile()
            tr.read_kernel(log("nemo[1]: segfault at 0"), p)
            tr.read_units("cups.service loaded failed failed CUPS", p)
            found = p.sorted()
            self.assertEqual(len(tr.fresh(found)), 2)
            tr.clear(found)
            self.assertEqual(tr.fresh(found), [])
            again = tr.Pile()
            tr.read_kernel(log("nemo[2]: segfault at 0", t=5000.0), again)
            self.assertEqual(len(tr.fresh(again.sorted())), 1)      # crashed again
            self.assertEqual(len(tr.fresh([f for f in found if f["last"] is None])), 1)  # cups worked meanwhile, then failed again


if __name__ == "__main__":
    unittest.main()
