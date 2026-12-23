"""python3 -m unittest discover tests   (no real sensors or logs: the last hour's notes, and what the logs mean)"""
import datetime as dt
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "kit")]
import apps as ap  # noqa: E402
import checkup as ck  # noqa: E402
import diag  # noqa: E402
import longterm as lt  # noqa: E402
import slowdown as sd  # noqa: E402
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

    def files(self, tree, smi="47, 12, 38.2, 0x0000000000000004, 900, 4096"):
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

    def test_old_driver_gets_the_short_question(self):
        asked = []

        def run(c, **k):
            asked.append(c[1])
            return (0, "50, 90, 45.0", "") if "throttle" not in c[1] else (2, 'Field "clocks_throttle_reasons.active" is not a valid field', "")
        with mock.patch.object(su, "run", run), mock.patch.object(vt, "nvidia", lambda: (True, False, False)), \
                mock.patch.dict(vt._paths, clear=True):
            self.assertEqual((vt.gpu_quick()["temp"], vt.gpu_quick()["why"]), ("50", None))
        self.assertEqual(["throttle" in a for a in asked], [True, False, False])  # and it remembers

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


MB, MIN = 2**20, 60


class Apps(unittest.TestCase):
    # pid: (name, parent, processor ticks, memory)
    PROGS = {1: ("systemd", 0, 5, MB), 2: ("kthreadd", 0, 0, 0), 9: ("kworker/0:1", 2, 9, 0), 50: ("cinnamon", 1, 100, 300 * MB),
             60: ("firefox-bin", 50, 200, 700 * MB), 61: ("Isolated Web Co", 60, 100, 500 * MB), 62: ("Web Content", 61, 10, 100 * MB),
             70: ("bash", 1, 1, MB), 71: ("make", 70, 50, 10 * MB), 80: ("steam", 50, 10, 200 * MB), 81: ("reaper", 80, 0, MB),
             82: ("pv-bwrap", 81, 0, MB), 83: ("Game.exe", 82, 900, 2000 * MB)}

    def take(self, *looks):
        m = ap.Meter()
        for ticks, progs in looks:
            with mock.patch.object(ap, "programs", lambda p=progs: p):
                out = m.take(ticks)
        return out

    def test_helpers_count_with_their_app(self):
        got = self.take((0, self.PROGS))
        self.assertEqual(got["Firefox"][1], 1300 * MB)
        self.assertEqual(got["Game"][1], 2001 * MB)        # its own app, not Steam's, and named after the game
        self.assertEqual(got["Steam"][1], 201 * MB)    # with its launcher
        self.assertIn("make", got)
        self.assertNotIn("kworker/0:1", got)

    def test_who_was_busy(self):
        later = {**self.PROGS, 61: ("Isolated Web Co", 60, 400, 500 * MB), 99: ("new", 50, 5000, MB)}
        got = self.take((1000, self.PROGS), (2000, later))
        self.assertAlmostEqual(got["Firefox"][0], 30)
        self.assertEqual(got["new"][0], 0)                  # its past isn't the last few seconds' doing
        self.assertEqual(ap.top(got, 0, 1), [("Firefox", 30.0)])

    def test_reads_the_real_proc(self):
        with mock.patch.object(su, "FAKE", None):
            self.assertGreater(ap.programs()[os.getpid()][3], MB)

    def track(self, *mb):
        return [(i * 5 * MIN, {"app": m * MB}) for i, m in enumerate(mb)]

    def test_growing(self):
        self.assertEqual(ap.growing(self.track(500, 700, 900, 1100, 1300, 1500, 1700, 1900))[0][:3], ("app", 500 * MB, 1900 * MB))
        self.assertEqual(ap.growing(self.track(500, 1900, 600, 1800, 500, 1900, 600, 1900)), [])     # up and down
        self.assertEqual(ap.growing(self.track(500, 1900, 1900, 1900, 1900, 1900, 1900, 1900)), [])  # opened something big, done
        self.assertEqual(ap.growing(self.track(500, 900, 1300, 1700)), [])                           # too soon to say
        self.assertEqual(ap.growing(self.track(100, 120, 140, 160, 180, 200, 220, 240)), [])         # small fry

    def test_nearly_full(self):
        flat = [(i * 10, 85) for i in range(8)]
        fast = [(i * 10, 70 + i * 3) for i in range(8)]     # 91% now, 0.3% a second
        self.assertFalse(ap.nearly_full(flat, 0))
        self.assertTrue(ap.nearly_full(fast, 0))
        self.assertFalse(ap.nearly_full(fast, 80))          # plenty of swap to go
        self.assertTrue(ap.nearly_full([(0, 95)], 10))
        self.assertFalse(ap.nearly_full([], 0))


class HeldBack(unittest.TestCase):
    def cpu(self, busy, now=2600, turbo="0", cap=5000000, heat=(5, 5)):
        d = f"{sd.CPU}/cpu0/cpufreq"
        tree = {f"{d}/scaling_cur_freq": str(now * 1000), f"{d}/cpuinfo_max_freq": "5000000", f"{d}/scaling_max_freq": str(cap),
                f"{d}/base_frequency": "2600000", f"{sd.CPU}/intel_pstate/no_turbo": turbo}
        with mock.patch.object(su, "read", lambda p, d="": tree.get(p, d)), mock.patch.object(su, "listdir", lambda p: ["cpu0", "cpufreq"]):
            return sd.cpu(busy, *heat)

    def test_cpu(self):
        self.assertIsNone(self.cpu(95, 3900))
        self.assertIsNone(self.cpu(10, 800))                # slow because there's nothing to do
        self.assertEqual(self.cpu(95, 2000), "power")
        self.assertEqual(self.cpu(95, 2000, turbo="1"), "you")
        self.assertEqual(self.cpu(95, 2000, cap=2000000), "you")
        self.assertEqual(self.cpu(40, 3900, heat=(5, 9)), "heat")
        self.assertIsNone(self.cpu(40, 3900, heat=(None, 9)))  # just started: the count is from before

    def test_gpu(self):
        self.assertEqual([sd.gpu({"why": w, "util": u}) for w, u in ((0x4, 99), (0x24, 99), (0x40, 99), (0x1, 0), (0x4, 10), (0, 99), (None, 99))],
                         ["power", "heat", "heat", None, None, None, None])

    def test_words(self):
        notes = [(i, {"cpu_slow": "heat" if i < 12 else None}) for i in range(60)]
        mins = sd.minutes(notes, "cpu_slow", 10)
        self.assertEqual(mins, {"heat": 2.0})
        level, head, text = sd.tell("cpu", None, mins)
        self.assertEqual(level, "warn")
        self.assertIn("was held back by heat · 2 min", head)
        self.assertEqual(sd.tell("gpu", None, {})[0], "ok")


class OverMonths(unittest.TestCase):
    TODAY = dt.date(2026, 12, 22)

    def data(self, then, now, fan=(2000, 2000), start=100, cleaned=()):
        days = {}
        for ago in range(start, -1, -1):
            t, f = (then, fan[0]) if ago > 50 else (now, fan[1])
            days[(self.TODAY - dt.timedelta(days=ago)).isoformat()] = {"cpu_t": {"busy": [100, 100 * t]}, "fan": {"busy": [100, 100 * f]}}
        return {"days": days, "cleaned": list(cleaned)}

    def test_cooling(self):
        c = lambda *a, **k: lt.cooling(self.data(*a, **k), self.TODAY)  # noqa: E731
        self.assertEqual((c(70, 79)["level"], c(70, 71)["level"], c(80, 70)["level"]), ("warn", "ok", "ok"))
        self.assertIn("9° hotter", c(70, 79)["title"])
        self.assertIn("Cooler", c(80, 70)["title"])
        self.assertIn("fans work 25% harder", c(70, 71, fan=(2000, 2500))["title"])   # before it gets any hotter
        both = c(70, 75, fan=(2000, 2500))
        self.assertEqual(both["level"], "warn")
        self.assertIn("5° hotter, with the fans", both["title"])
        self.assertIsNotNone(c(70, 70, start=10)["ready"])
        self.assertIsNotNone(c(70, 79, cleaned=["2026-12-15"])["ready"])              # cleaned last week: start over
        self.assertIsNone(lt.cooling({"days": {}, "cleaned": []}, self.TODAY)["since"])

    def test_diary_waits_for_the_heat_to_settle(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x", "health.json")
            diary = lt.Diary(path)
            now = dt.datetime(2026, 12, 22, 12).timestamp()
            for i, busy in enumerate([50] * 8 + [5] * 3 + [None] + [5] * 6):
                diary.note(now + i * 10, {"cpu": busy, "cpu_t": 70 if busy == 50 else 45, "gpu_t": None, "fan": 2000})
            diary.save()
            day = lt.Diary(path).data["days"]["2026-12-22"]
            self.assertEqual(day["cpu_t"], {"busy": [3, 210], "idle": [1, 45]})
            self.assertNotIn("gpu_t", day)
            with open(path, "w") as f:
                f.write("broken")
            self.assertEqual(lt.Diary(path).data["days"], {})

    def log(self, *life, step=30, bad=0):
        n = len(life)
        return [[(self.TODAY - dt.timedelta(days=(n - 1 - i) * step)).isoformat(), v, 10 + i, 1000, bad] for i, v in enumerate(life)]

    def test_drives(self):
        o = lambda log: lt.outlook(log, self.TODAY)  # noqa: E731
        level, head, text = o(self.log(65, 58, 51, 44))              # 21% in 90 days: 34% to go is 146 days
        self.assertEqual((level, head), ("warn", "44% life left"))
        self.assertIn("around May 2027", text)
        self.assertEqual(o(self.log(100, 100, 99))[0], "ok")
        self.assertIn("more than ten years", o(self.log(100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 99, step=90))[2])
        self.assertIn("needs about a month", o(self.log(44))[2])
        self.assertEqual(o(self.log(15))[0], "warn")
        self.assertEqual(o(self.log(None, None))[0], "ok")
        self.assertEqual(o([["2026-12-01", 90, 1, 1, 0], ["2026-12-22", 90, 1, 1, 8]])[0], "bad")

    def test_the_drive_note(self):
        spec = importlib.util.spec_from_loader("drivelog", importlib.machinery.SourceFileLoader(
            "drivelog", os.path.join(ROOT, "root", "jays-tech-station-drivelog")))
        log = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(log)
        nvme = {"power_on_time": {"hours": 9}, "nvme_smart_health_information_log": {"percentage_used": 56, "data_units_written": 2000000}}
        self.assertEqual(log.wear(nvme), [44, 1.02, 9, 0])
        self.assertEqual(log.wear({"ata_smart_attributes": {"table": [
            {"id": 5, "name": "Reallocated_Sector_Ct", "raw": {"value": 3}}, {"id": 231, "name": "SSD_Life_Left", "value": 98, "raw": {"value": 1}}]}}),
            [98, None, None, 3])
        self.assertIsNone(log.wear({}))                       # asleep, or says nothing
        answers = {"lsblk": {"blockdevices": [{"name": "nvme0n1", "type": "disk", "tran": "nvme", "model": "Q5", "serial": "SECRET1", "rota": False},
                                              {"name": "sdb", "type": "disk", "tran": "usb", "model": "Stick", "serial": "2"}]}, "smartctl": nvme}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(log, "ask", lambda *c: answers[c[0]]), mock.patch("builtins.print"):
            log.OUT = os.path.join(d, "drives.json")
            log.main()
            log.main()                                        # twice a day is still one note
            with open(log.OUT) as f:
                text = f.read()
            self.assertNotIn("SECRET1", text)
            with mock.patch.object(lt, "DRIVES", log.OUT), mock.patch.object(su, "read", lambda p, d="": text):
                self.assertEqual([(x["model"], len(x["log"])) for x in lt.drives()], [("Q5", 1)])


class Checkup(unittest.TestCase):
    def cpu(self, **k):
        return {"mbs": 900, "drop_pct": 5, "peak_c": 80, "heat_events": 0, "wrong": 0, "stopped": None, **k}

    def levels(self, laptop=True, mem=0, **k):
        return {t: lv for lv, t, _d in ck.judge({"laptop": laptop, "idle_c": 45, "memory": {"gb": 2, "bad": mem}, "cpu": self.cpu(**k), "drives": []})}

    def test_verdicts(self):
        self.assertEqual(set(self.levels().values()), {"ok"})
        self.assertEqual(self.levels(wrong=1)["The processor gave wrong answers"], "bad")
        self.assertEqual(self.levels(mem=1)["Memory didn't give back what was put in"], "bad")
        self.assertEqual(self.levels(stopped="hot")["Stopped early: too hot"], "bad")
        self.assertEqual(self.levels(drop_pct=25)["It settles 25% below its first burst"], "info")                 # a laptop, normal
        self.assertEqual(self.levels(laptop=False, drop_pct=25)["It loses 25% of its speed when it works hard"], "warn")
        self.assertIn("Couldn't read the processor's temperature", self.levels(peak_c=None))

    def test_summary(self):
        rows = [{"t": t, "mbs": 1000 if t < 30 else 700, "c": 60 + min(t, 30), "mhz": 4000 if t < 30 else 2800} for t in range(1, 111)]
        s = ck.summary(rows, 0, 3, None)
        self.assertEqual((round(s["drop_pct"]), s["peak_c"], s["mhz"], s["heat_events"]), (30, 90, 2800, 3))

    def test_really_works(self):
        ticks = []
        s = ck.cpu_test(2, None, lambda *a: ticks.append(a))
        self.assertEqual((s["wrong"], s["peak_c"], len(ticks)), (0, None, 2))
        self.assertGreater(s["mbs"], 10)
        with mock.patch.object(ck, "MEM_MAX", 64 * MB):
            m = ck.memory_test(0, lambda *a: None)
        self.assertEqual(m["bad"], 0)
        self.assertGreater(m["checked_gb"], 0.05)

    def test_on_a_job_report(self):
        rep = lambda **k: {"checkup": {"cpu": self.cpu(**k), "drives": [{"read": 500}], "findings": [["ok", "x", "y"]]}}  # noqa: E731
        a, b = rep(peak_c=97, mbs=700, drop_pct=30), rep(peak_c=84, mbs=850, drop_pct=8)
        self.assertEqual(diag.headline(a, b), "13°C cooler under load, 21% faster under load.")
        self.assertEqual({r[0]: r[3] for r in diag.compare(a, b)}["Hottest under full load"], "better")
        self.assertEqual({r[3] for r in diag.compare(a, rep(peak_c=98, mbs=690, drop_pct=31))}, {"same"})  # just noise
        self.assertIn("passed", diag.section_html(b))
        self.assertEqual(diag.compare({}, b), [])            # an older report without a checkup


if __name__ == "__main__":
    unittest.main()
