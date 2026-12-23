"""python3 -m unittest discover tests   (no real drives: when a drive counts as low, and who gets the blame)"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import homeinfo as hi  # noqa: E402
import space as sp  # noqa: E402
import sysutil as su  # noqa: E402

GB = sp.GB
HOME = "/home/sam"
MOUNTS = "/dev/sda4 / ext4 rw,relatime 0 0\ntmpfs /run tmpfs rw 0 0\n/dev/sda2 /media/sam/Games fuseblk rw 0 0\n"


def drive(free, total=122 * GB, mount="/", **more):
    return {"mount": mount, "tops": [mount], "name": sp.NAMES[mount], "total": total, "used": total - free, "free": free,
            "level": sp.level(free, total), **more}


# A real one: Timeshift filled a 114 GB partition one morning, and Steam then said its libraries were missing
FULL = {"/": 99, "/usr": 16, "/var": 12, "/var/log": 1, "/var/cache/apt": 2, "/timeshift": 42, "/timeshift/snapshots": 42,
        "/timeshift/snapshots/2026-12-23_10-00-01/localhost/home": 14, "/home": 30, HOME: 30, HOME + "/.steam": 16, HOME + "/.var": 7,
        HOME + "/.var/app": 7, HOME + "/.var/app/com.jeffser.Alpaca": 5, HOME + "/Downloads": 1, HOME + "/.cache": 2}
FULL = {k: v * GB for k, v in FULL.items()}


class HowFull(unittest.TestCase):
    def test_levels(self):
        for free, total, want in ((54, 122, "ok"), (9.3, 122, "warn"), (1.5, 122, "bad"), (0, 122, "bad"), (90, 1000, "ok"), (9, 1000, "warn"),
                                  (4, 30, "ok"), (2, 30, "warn"), (0.5, 30, "bad")):
            self.assertEqual(sp.level(free * GB, total * GB), want, (free, total))

    def drives(self, mounts, rooms):
        with mock.patch.object(su, "read", lambda p, d="": mounts), mock.patch.object(sp, "_room", lambda m: rooms.get(m)):
            return sp.drives()

    def test_only_the_drives_linux_lives_on(self):
        got = self.drives(MOUNTS, {"/": (100 * GB, 60 * GB, 35 * GB)})
        self.assertEqual([(d["mount"], d["level"]) for d in got], [("/", "ok")])

    def test_live_usb_is_left_alone(self):
        self.assertEqual(self.drives("/cow / overlay rw 0 0\n", {"/": (GB, GB, 0)}), [])

    def test_btrfs_is_one_drive_with_two_tops(self):
        got = self.drives("/dev/sda2 / btrfs rw 0 0\n/dev/sda2 /home btrfs rw 0 0\n/dev/sda1 /boot ext4 rw 0 0\n",
                          {m: (100 * GB, 0, 100 * GB) for m in sp.WATCHED})
        self.assertEqual([d["tops"] for d in got], [["/", "/home"], ["/boot"]])


class WhoIsToBlame(unittest.TestCase):
    def rows(self, sizes=FULL, d=None, **k):
        return sp.explain(d or drive(0, used=99 * GB), sizes, home=HOME, **k)

    def test_timeshift_gets_named(self):
        rows = self.rows()
        self.assertEqual([r["key"] for r in sp.culprits(rows)], ["timeshift", "steam"])
        self.assertEqual(sp.blame(rows), "System snapshots (Timeshift): 42.0 GB · Steam and its games: 16.0 GB")

    def test_nothing_is_counted_twice(self):
        rows = {r["key"]: r["size"] / GB for r in self.rows()}
        self.assertEqual(sum(rows.values()), 99)
        self.assertEqual((rows["ai"], rows["appdata"], rows["packages"], rows["logs"]), (5, 2, 2, 1))
        self.assertEqual(rows["system"], 99 - 42 - 30 - 3)
        self.assertEqual(rows["loose"], 30 - 16 - 7 - 1 - 2)

    def test_linux_itself_is_never_to_blame(self):
        rows = self.rows({"/": 30 * GB, "/usr": 28 * GB}, drive(1 * GB, 31 * GB))
        self.assertEqual((rows[0]["key"], sp.culprits(rows)), ("system", []))

    def test_full_boot_blames_old_kernels(self):
        rows = self.rows({"/boot": 1.9 * GB}, drive(0, 2 * GB, "/boot"))
        self.assertIn("kernels", sp.blame(rows))

    def test_says_what_it_could_not_see(self):
        rows = {r["key"]: r for r in self.rows(d=drive(0, used=120 * GB), denied=["/root", "/var/lib/docker", HOME + "/x"])}
        self.assertEqual(rows["unseen"]["size"], 21 * GB)
        self.assertEqual(rows["unseen"]["tip"], "For example /root, /var/lib/docker.")
        self.assertNotIn("unseen", {r["key"] for r in self.rows()})

    def test_closed_snapshots_still_get_named(self):
        sizes = {"/": 40 * GB, "/usr": 38 * GB, "/timeshift": 4096}
        rows = self.rows(sizes, denied=["/root", "/timeshift/snapshots"])
        self.assertEqual((rows[0]["key"], round(rows[0]["size"] / GB)), ("timeshift", 59))
        self.assertIn("Timeshift): 59.0 GB", sp.blame(rows))

    def test_snapshot_advice_fits(self):
        self.assertIn("Exclude All", self.rows()[0]["tip"])
        self.assertIn("There are 5", sp.snapshot_tip(["a"] * 5))
        self.assertIn("Location", sp.snapshot_tip(["a"]))

    def test_home_on_its_own_drive(self):
        rows = self.rows({"/home": 50 * GB, HOME: 50 * GB, HOME + "/Videos": 45 * GB}, drive(0, 50 * GB, "/home"))
        self.assertEqual([(r["name"], r["size"] / GB) for r in rows], [("Videos folder", 45), ("Files loose in your home folder", 5)])


class RealFolders(unittest.TestCase):
    @unittest.skipIf(su.FAKE, "needs real commands")
    def test_measures_and_survives_odd_names(self):
        with tempfile.TemporaryDirectory() as t:
            os.mkdir(os.path.join(os.fsencode(t), b"bad\xff\nname"))
            with open(os.path.join(t, "big"), "wb") as f:
                f.write(b"x" * 3_000_000)
            sizes, denied = sp.measure([t])
        self.assertGreaterEqual(sizes[t], 3_000_000)
        self.assertEqual((len(sizes), denied), (2, []))

    def test_a_failed_look_says_why(self):
        with mock.patch.object(su, "run", lambda *a, **k: (124, "", "")), self.assertRaisesRegex(RuntimeError, "too long"):
            sp.measure(["/"])


class KeepingAnEye(unittest.TestCase):
    def test_tells_you_once_per_step(self):
        w, heard = sp.Watch(), []
        for free in (50, 9, 8, 1, 1, 9, 1, 10.5, 9, 50, 9):  # down, wobbling, room again, down again
            w.drives = [drive(free * GB)]
            heard += [(free, d["level"]) for d in w.news()]
        self.assertEqual(heard, [(9, "warn"), (1, "bad"), (9, "warn")])

    def test_home_says_it_with_the_name(self):
        w = sp.Watch()
        w.drives = [drive(3 * GB)]
        self.assertTrue(w.start(w.drives[0]))
        self.assertFalse(w.start(w.drives[0]))
        self.assertIn("Looking", sp.notices(w)[0][2])
        w.finish(w.drives[0], sp.explain(w.drives[0], FULL, home=HOME))
        level, title, detail, page = hi.notices(0, [], space=sp.notices(w))[0]
        self.assertEqual((level, title, page), ("warn", "Your Linux drive is getting full: 3.0 GB left", "drives"))
        self.assertIn("Timeshift): 42.0 GB", detail)
        w.drives = [drive(50 * GB)]
        self.assertEqual(sp.notices(w), [])

    def test_a_failed_look_still_warns(self):
        w = sp.Watch()
        w.drives = [drive(0)]
        w.finish(w.drives[0], RuntimeError("no"))
        self.assertEqual(sp.notices(w)[0][:2], ("bad", "Your Linux drive is full"))


if __name__ == "__main__":
    unittest.main()
