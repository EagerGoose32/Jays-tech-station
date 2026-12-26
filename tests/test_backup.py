"""python3 -m unittest discover tests   (no real drives: a stand-in for rsync says what the real one said on a full or dying drive)"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
from gi.repository import GLib  # noqa: E402

import backup as bk  # noqa: E402
import sysutil as su  # noqa: E402

# How rsync 3.2 really prints it: the error comes right behind the progress, on the same line
PROGRESS = "      2,000,000  50%  938.05MB/s    0:00:00 (xfr#2, to-chk=2/5)"
FULL = 'rsync: [receiver] mkstemp "/media/sam/Stick/x/.f3.LHKbz2" failed: No space left on device (28)'
FULL_WRITE = 'rsync: [receiver] write failed on "/media/sam/Stick/x/f3": No space left on device (28)'
READ_ONLY = 'rsync: [receiver] mkstemp "/media/sam/Stick/x/.f3.7hOfCT" failed: Read-only file system (30)'
DRIVE_IO = 'rsync: [generator] recv_generator: mkdir "/media/sam/Stick/x" failed: Input/output error (5)'
LOCKED = 'rsync: [sender] send_files failed to open "/home/sam/Documents/no": Permission denied (13)'
BAD_NAME = 'rsync: [receiver] mkstemp "/media/sam/Stick/x/.what?.7hOfCT" failed: Invalid argument (22)'
HOME_IO = 'rsync: [sender] read errors mapping "/home/sam/Documents/old": Input/output error (5)'
TOO_BIG = 'rsync: [receiver] write failed on "/media/sam/Stick/x/film": File too large (27)'


class Backups(unittest.TestCase):
    fstype = "ext4"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home, self.mount, self.bin = (os.path.join(tmp.name, n) for n in ("home", "drive", "bin"))
        for d in (os.path.join(self.home, "Documents"), self.mount, self.bin):
            os.makedirs(d)
        with open(os.path.join(self.home, "Documents", "letter"), "w") as f:
            f.write("hi")
        self.dest = {"mount": self.mount, "fstype": self.fstype, "uuid": "1", "label": "Stick"}
        for p in (mock.patch.object(su, "HOME", self.home), mock.patch.object(su, "FAKE", None),
                  mock.patch.object(su, "conf_get", lambda k, d=None: d),
                  mock.patch.object(bk, "WARD_DB", os.path.join(self.home, "none.db"))):
            p.start()
            self.addCleanup(p.stop)
        self.base = bk.base_dir(self.dest)

    def old(self, *names):
        for n in names:
            os.makedirs(os.path.join(self.base, n, "Documents"))
            with open(os.path.join(self.base, n, "Documents", "letter"), "w") as f:
                f.write("hi")

    def there(self):
        return sorted(n for n in os.listdir(self.base) if n != "LAST")

    def go(self, sources=("Documents",), keep=10, stop=False):
        out = []
        job = bk.Job(self.dest, list(sources), keep, lambda *a: None, lambda ok, msg: out.append((ok, msg)))
        job.start()
        if stop:
            job.stop()
        end = time.time() + 20
        while not out and time.time() < end:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.002)
        self.assertEqual(len(out), 1)
        return (*out[0], job)

    def rsync_says(self, rc, *errors, **kw):
        """A run in which rsync copies a bit, prints these errors and ends with rc."""
        script = os.path.join(self.bin, "rsync")
        with open(script, "w") as f:
            f.write('#!/bin/sh\nfor t; do :; done\nmkdir -p "$t/Documents"\necho half > "$t/Documents/f1"\n')
            for e in errors:
                f.write(f"printf '\\r%s%s\\n' '{PROGRESS}' '{e}'\n")
            f.write(f"exit {rc}\n")
        os.chmod(script, 0o755)
        with mock.patch.dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"]):
            return self.go(**kw)

    def test_a_drive_in_trouble_is_not_a_backup(self):
        self.old("2026-01-01_1000")
        for rc, error, words in ((23, FULL, "full"), (11, FULL_WRITE, "full"), (23, READ_ONLY, "read-only"), (11, READ_ONLY, "read-only"),
                                 (23, DRIVE_IO, "stopped answering"), (11, TOO_BIG, "too big"),
                                 (23, LOCKED.replace("sender", "receiver"), "not allowed")):
            with self.subTest(rc=rc, error=error):
                ok, msg, _ = self.rsync_says(rc, LOCKED, error)
                self.assertFalse(ok, msg)
                self.assertIn(words, msg)
                self.assertEqual(self.there(), ["2026-01-01_1000"])  # the good one stays, the half one doesn't

    def test_one_awkward_file_does_not_stop_backups(self):
        for error in (LOCKED, BAD_NAME):
            with self.subTest(error=error):
                ok, msg, job = self.rsync_says(23, error)
                self.assertTrue(ok, msg)
                self.assertIn("1 file(s) couldn't be copied", msg)
                self.assertEqual(self.there(), [job.stamp])
                bk._discard(os.path.join(self.base, job.stamp), self.base)

    def test_read_errors_at_home_keep_every_old_version(self):
        self.old("2026-01-01_1000", "2026-01-02_1000")
        ok, msg, job = self.rsync_says(23, HOME_IO, keep=1)
        self.assertTrue(ok, msg)
        self.assertIn("has errors", msg)
        self.assertEqual(self.there(), ["2026-01-01_1000", "2026-01-02_1000", job.stamp])

    def test_leftovers_go_before_copying_starts(self):
        self.old(".partial-2026-01-01_1000", "2026-01-01_0900")
        locked = os.path.join(self.base, ".partial-2026-01-01_1000", "Documents")
        os.chmod(locked, 0o500)  # a folder that was read-only at home
        seen = []
        real = su.stream
        with mock.patch.object(su, "stream", lambda *a, **k: (seen.append(self.there()), real(*a, **k))[1]):
            self.rsync_says(0)
        self.assertEqual(seen, [["2026-01-01_0900"]])

    def test_nothing_to_copy_is_not_a_backup(self):
        ok, msg, _ = self.go(sources=["Gone"])
        self.assertFalse(ok)
        self.assertIn("nothing to back up", msg)
        self.assertEqual(self.there(), [])

    def test_stopped_before_it_started(self):
        ok, msg, _ = self.go(stop=True)
        self.assertFalse(ok)
        self.assertIn("Stopped", msg)
        self.assertEqual(self.there(), [])

    @unittest.skipUnless(su.shutil.which("rsync"), "needs rsync")
    def test_a_real_one(self):
        self.old("2026-01-01_1000", "2026-01-02_1000")
        ok, msg, job = self.go(keep=2)
        self.assertTrue(ok, msg)
        self.assertIn("Removed 1 old version", msg)
        self.assertEqual(self.there(), ["2026-01-02_1000", job.stamp])
        with open(os.path.join(self.base, job.stamp, "Documents", "letter")) as f:
            self.assertEqual(f.read(), "hi")


class OnAStick(Backups):
    """FAT and exFAT: one copy that's kept up to date, so there's no half version to clear up."""
    fstype = "exfat"

    def there(self):
        return [n for n in super().there() if n not in ("current", "changed")]

    def test_one_awkward_file_does_not_stop_backups(self):
        ok, msg, _ = self.rsync_says(23, LOCKED)
        self.assertTrue(ok, msg)

    def test_read_errors_at_home_keep_every_old_version(self):
        self.old("changed/2026-01-01_1000", "changed/2026-01-02_1000")
        ok, msg, _ = self.rsync_says(23, HOME_IO, keep=1)
        self.assertTrue(ok, msg)
        self.assertEqual(len(os.listdir(os.path.join(self.base, "changed"))), 2)

    @unittest.skipUnless(su.shutil.which("rsync"), "needs rsync")
    def test_a_real_one(self):
        ok, msg, _ = self.go()
        self.assertTrue(ok, msg)
        self.assertTrue(os.path.exists(os.path.join(self.base, "current", "Documents", "letter")))


if __name__ == "__main__":
    unittest.main()
