"""python3 -m unittest discover tests   (the toolkit stick: syncing never empties it by accident. Folders stand in for the
stick. The window tests need a screen; skipped without one: xvfb-run python3 -m unittest discover tests)"""
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import gi  # noqa: E402

try:
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gtk
    SCREEN = Gtk.init_check(None)[0] and Gdk.Screen.get_default() is not None
except (ValueError, ImportError):
    SCREEN = False
import drives as dv  # noqa: E402
import isosync  # noqa: E402
import sysutil as su  # noqa: E402


class Bench(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.lib, self.stick = os.path.join(self.dir, "ISOs"), os.path.join(self.dir, "Ventoy")
        os.mkdir(self.lib)
        os.mkdir(self.stick)
        self.patch(os.path, "ismount", lambda p: os.path.isdir(p))

    def patch(self, *a):
        p = mock.patch.object(*a)
        p.start()
        self.addCleanup(p.stop)

    def put(self, folder, *names, text="x"):
        for n in names:
            with open(os.path.join(folder, n), "w") as f:
                f.write(text)

    def on_stick(self):
        return sorted(os.listdir(self.stick))


class Sync(Bench):
    def test_copies_and_deletes(self):
        self.put(self.lib, "new.iso")
        self.put(self.stick, "old.iso", "notes.txt")
        p = isosync.plan(self.lib, self.stick, prune=True)
        self.assertEqual(self.on_stick(), ["notes.txt", "old.iso"])  # planning changes nothing
        self.assertEqual(isosync.run(p), (1, 1))
        self.assertEqual(self.on_stick(), ["new.iso", "notes.txt"])

    def test_without_the_tick_nothing_is_deleted(self):
        self.put(self.lib, "new.iso")
        self.put(self.stick, "old.iso")
        self.assertEqual(isosync.run(isosync.plan(self.lib, self.stick)), (1, 0))
        self.assertEqual(self.on_stick(), ["new.iso", "old.iso"])

    def test_missing_or_empty_library(self):
        self.put(self.stick, "a.iso")
        for lib in (self.lib, os.path.join(self.dir, "unplugged")):
            with self.assertRaises(isosync.CantSync):
                isosync.plan(lib, self.stick, prune=True)

    def test_an_iso_that_cant_be_opened_still_counts(self):
        """A link to a drive that's unplugged: it's in the library, so its copy on the stick stays."""
        self.put(self.lib, "a.iso")
        os.symlink("/nowhere/b.iso", os.path.join(self.lib, "b.iso"))
        self.put(self.stick, "b.iso")
        self.assertEqual(isosync.plan(self.lib, self.stick, prune=True).delete, [])

    def test_capitals(self):
        self.put(self.lib, "Mint.iso")
        self.put(self.stick, "mint.iso")
        p = isosync.plan(self.lib, self.stick, prune=True)
        self.assertEqual((p.copy, p.delete), ([], []))

    def test_a_failed_copy_deletes_nothing(self):
        self.put(self.lib, "new.iso")
        self.put(self.stick, "old.iso")
        p = isosync.plan(self.lib, self.stick, prune=True)
        with mock.patch.object(os, "fsync", side_effect=OSError(28, "No space left on device")), \
                self.assertRaises(OSError):
            isosync.run(p)
        self.assertEqual(self.on_stick(), ["old.iso"])  # and no .part left behind

    def test_library_unplugged_while_copying(self):
        self.put(self.lib, "new.iso")
        self.put(self.stick, "old.iso")
        p = isosync.plan(self.lib, self.stick, prune=True)
        with self.assertRaises(isosync.CantSync):
            isosync.run(p, lambda *_: shutil.rmtree(self.lib, ignore_errors=True))
        self.assertEqual(self.on_stick(), ["new.iso", "old.iso"])

    def test_only_what_was_agreed_to(self):
        self.put(self.lib, "a.iso")
        self.put(self.stick, "a.iso", "old.iso", "changed.iso")
        p = isosync.plan(self.lib, self.stick, prune=True)
        self.put(self.stick, "later.iso")
        self.put(self.stick, "changed.iso", text="something else")
        self.assertEqual(isosync.run(p), (0, 1))
        self.assertEqual(self.on_stick(), ["a.iso", "changed.iso", "later.iso"])

    def test_another_stick(self):
        self.put(self.lib, "a.iso")
        p = isosync.plan(self.lib, self.stick)
        with self.assertRaises(isosync.CantSync):
            isosync.run(p._replace(dev=-1))
        self.assertEqual(self.on_stick(), [])

    def test_no_stick(self):
        self.put(self.lib, "a.iso")
        with self.assertRaises(isosync.CantSync):
            isosync.plan(self.lib, os.path.join(self.dir, "gone"))

    def test_one_bad_file_doesnt_cut_the_list_short(self):
        self.put(self.lib, "a.iso", "b.iso", "c.iso")
        real = os.path.getsize

        def size(p):
            if p.endswith("b.iso"):
                raise OSError(5, "Input/output error")
            return real(p)
        with mock.patch.object(os.path, "getsize", size):
            self.assertEqual([f for f, _s, _t in dv.list_isos(self.lib)], ["a.iso", "c.iso"])


@unittest.skipUnless(SCREEN, "needs a screen (xvfb-run)")
class Page(Bench):
    def setUp(self):
        super().setUp()
        import ui
        from pages import repairkit as rk
        self.conf = {"iso_dir": self.lib, "repair_docs": self.dir}
        self.patch(su, "conf_get", lambda k, d=None: self.conf.get(k, d))
        self.patch(su, "conf_set", self.conf.__setitem__)
        disk = {"size": 1, "ventoy": True, "parts": []}
        self.patch(rk, "ventoy_mount", lambda: (disk, {"path": "/dev/null", "fsavail": 1}, self.stick))
        self.patch(dv, "title", lambda d: "Stick")
        self.asked, self.answer, self.said = [], True, []
        self.patch(ui, "confirm", lambda *a, **k: (self.asked.append(a[2]), self.answer)[1])

        def now(work, done=None):
            try:
                res = work()
            except Exception as e:  # noqa: BLE001
                res = e
            if done:
                done(res)
        self.patch(su, "background", now)
        self.rk = rk

    def sync(self, prune=True):
        page = self.rk.RepairKitPage(types.SimpleNamespace(say=self.said.append, win=None))
        self.addCleanup(page.widget.destroy)
        page.refresh()
        page.prune.set_active(prune)
        page.sync(self.stick, self.conf["iso_dir"])
        self.assertFalse(page.copying)

    def test_unplugged_library_keeps_the_stick(self):
        self.put(self.stick, "a.iso", "b.iso")
        os.rmdir(self.lib)
        self.sync()
        self.assertEqual(self.on_stick(), ["a.iso", "b.iso"])
        self.assertFalse(os.path.exists(self.lib))  # nor made up an empty one where the drive goes
        self.assertIn("plug", self.said[-1].lower())

    def test_empty_library_keeps_the_stick(self):
        self.put(self.stick, "a.iso")
        self.sync()
        self.assertEqual(self.on_stick(), ["a.iso"])

    def test_asks_first_and_names_them(self):
        self.put(self.lib, "a.iso")
        self.put(self.stick, "old.iso")
        self.answer = False
        self.sync()
        self.assertEqual(self.on_stick(), ["old.iso"])
        self.assertIn("old.iso", self.asked[0])
        self.answer = True
        self.sync()
        self.assertEqual(self.on_stick(), ["a.iso"])

    def test_no_question_when_nothing_goes(self):
        self.put(self.lib, "a.iso")
        self.put(self.stick, "old.iso")
        self.sync(prune=False)
        self.assertEqual((self.on_stick(), self.asked), (["a.iso", "old.iso"], []))


if __name__ == "__main__":
    unittest.main()
