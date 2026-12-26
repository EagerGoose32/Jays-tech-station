"""python3 -m unittest discover tests   (repair jobs: nothing you typed or attached gets lost. The window tests need a
screen; skipped without one: xvfb-run python3 -m unittest discover tests)"""
import json
import os
import shutil
import sqlite3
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
import jobs  # noqa: E402
import sysutil as su  # noqa: E402


class Bench(unittest.TestCase):
    """A repair folder and settings of their own, so your real jobs are never touched."""
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        conf = {"repair_docs": self.dir}
        for name, fake in (("conf_get", lambda k, d=None: conf.get(k, d)), ("conf_set", conf.__setitem__)):
            p = mock.patch.object(su, name, fake)
            p.start()
            self.addCleanup(p.stop)

    def new_job(self, **more):
        cid = jobs.save_customer({"name": "Alex"})
        return jobs.save_job(dict({"customer_id": cid, "device": "Laptop", "status": "checked_in", "items": []}, **more))

    def report(self, name="report.json", **more):
        path = os.path.join(self.dir, name)
        with open(path, "w") as f:
            json.dump(dict({"tool": "station-diag", "machine": {}, "findings": []}, **more), f)
        return path


class ChangeJob(Bench):
    def test_only_what_changed_is_written(self):
        jid = self.new_job(work="New SSD", items=[{"description": "SSD", "price": 60}])
        j = jobs.change_job(jid, {"transfer": "{}"})
        self.assertEqual((j["transfer"], j["work"], j["device"]), ("{}", "New SSD", "Laptop"))
        self.assertEqual([i["description"] for i in j["items"]], ["SSD"])

    def test_a_job_that_is_gone_stays_gone(self):
        self.assertIsNone(jobs.change_job(99, {"work": "x"}))
        self.assertEqual(jobs.jobs(), [])


@unittest.skipUnless(SCREEN, "needs a screen (xvfb-run)")
class Editor(Bench):
    def setUp(self):
        super().setUp()
        from pages.jobs import JobsPage
        self.said = []
        self.page = JobsPage(types.SimpleNamespace(say=self.said.append, win=None))
        self.page.widget.show_all()
        self.addCleanup(self.page.widget.destroy)

    def type(self, key, text):
        w = self.page.e[key]
        w.set_text(text) if isinstance(w, Gtk.Entry) else w.get_buffer().set_text(text)

    def on_board(self):
        return self.page.stack.get_visible_child_name() == "board"

    # ------------------------------------------------------------ 1: attached while the job was open
    def test_all_jobs_keeps_what_was_attached_meanwhile(self):
        jid = self.new_job()
        self.page.open_job(jid)
        rep = self.report()
        jobs.save_job(dict(jobs.job(jid), diag_before=rep, encryption="no_key", diagnosis="Bad drive", transfer='{"files": 3}'))
        self.type("work", "Cloned it")
        self.page.back()
        j = jobs.job(jid)
        self.assertEqual((j["diag_before"] != "", j["encryption"], j["diagnosis"], j["transfer"]),
                         (True, "no_key", "Bad drive", '{"files": 3}'))
        self.assertEqual(j["work"], "Cloned it")

    def test_attaching_in_repair_kit_while_the_job_is_open(self):
        from pages.repairkit import RepairKitPage
        jid = self.new_job()
        self.page.open_job(jid)
        kit = types.SimpleNamespace(app=self.page.app, status=self.said.append)
        with mock.patch.object(Gtk.Dialog, "run", lambda _d: Gtk.ResponseType.OK):
            RepairKitPage.attach(kit, self.report("from-stick.json", findings=["The drive is failing"],
                                                    bitlocker=[{"drive": "C:", "protection": "On"}]))
        self.page.back()
        j = jobs.job(jid)
        self.assertEqual(j["diag_before"], os.path.join(jobs.job_dir(j), "from-stick.json"))
        self.assertEqual((j["diagnosis"], j["encryption"]), ("The drive is failing", "no_key"))

    def test_coming_back_to_the_open_job_shows_the_new_report(self):
        jid = self.new_job()
        self.page.open_job(jid)
        self.type("work", "Cloned it")
        jobs.save_job(dict(jobs.job(jid), diag_before=self.report(), encryption="no_key"))
        self.page.shown()
        self.assertTrue(self.page.e["diag_before"].get_active_id())
        self.assertEqual(self.page.e["encryption"].get_active_id(), "no_key")
        self.assertEqual(jobs.job(jid)["work"], "Cloned it")

    def test_a_bitlocker_warning_beats_an_older_not_encrypted(self):
        jid = self.new_job()
        self.page.open_job(jid)
        self.page.e["encryption"].set_active_id("none")
        jobs.save_job(dict(jobs.job(jid), encryption="no_key"))
        self.page.back()
        self.assertEqual(jobs.job(jid)["encryption"], "no_key")

    def test_you_can_still_take_a_report_off(self):
        jid = self.new_job(diag_before=self.report())
        self.page.open_job(jid)
        self.page.e["diag_before"].set_active_id("")
        self.page.back()
        self.assertEqual(jobs.job(jid)["diag_before"], "")

    def test_a_wipe_certificate_that_left_the_list_stays_attached(self):
        jid = self.new_job(wipe="/old/certificate.json")
        self.page.open_job(jid)
        self.page.back()
        self.assertEqual(jobs.job(jid)["wipe"], "/old/certificate.json")

    # ------------------------------------------------------------ 2: a check-in without a name
    def test_a_check_in_without_a_name_is_kept(self):
        self.page.open_job(None)
        self.type("device", "HP Pavilion")
        self.type("problem", "Won't start")
        self.page.back()
        self.assertTrue(self.on_board())
        (j,) = jobs.jobs()
        self.assertEqual((j["device"], j["problem"], j["customer_id"]), ("HP Pavilion", "Won't start", None))
        self.assertTrue(any("name" in s for s in self.said), self.said)

    def test_anything_you_filled_in_counts(self):
        for key, text in (("condition", "Cracked"), ("cu_name", "Alex"), ("serial", "123")):
            with self.subTest(key):
                before = len(jobs.jobs())
                self.page.open_job(None)
                self.type(key, text)
                self.page.back()
                self.assertEqual(len(jobs.jobs()), before + 1)

    def test_an_untouched_check_in_leaves_nothing_behind(self):
        self.page.open_job(None)
        self.page.back()
        self.page.open_job(None, customer_id=jobs.save_customer({"name": "Alex"}))
        self.page.back()
        self.assertEqual(jobs.jobs(), [])

    def test_a_phone_number_without_a_name_is_kept(self):
        self.page.open_job(None)
        self.type("cu_phone", "555-0100")
        self.page.back()
        self.assertEqual([(c["name"], c["phone"]) for c in jobs.customers()], [("555-0100", "555-0100")])

    def test_emptying_the_customer_keeps_the_one_it_had(self):
        jid = self.new_job()
        self.page.open_job(jid)
        self.page.e["customer"].set_active_id("new")
        self.type("work", "Cleaned the fan")
        self.page.back()
        j = jobs.job(jid)
        self.assertEqual((j["customer"], j["work"]), ("Alex", "Cleaned the fan"))

    def test_opening_another_job_saves_this_one(self):
        jid = self.new_job()
        self.page.open_job(None)
        self.type("device", "Half typed")
        self.page.open_job(jid)
        self.assertEqual(sorted(j["device"] for j in jobs.jobs()), ["Half typed", "Laptop"])
        self.assertEqual(self.page.j["id"], jid)

    def test_when_saving_fails_the_job_stays_open(self):
        self.page.open_job(None)
        self.type("device", "HP Pavilion")
        with mock.patch.object(jobs, "save_job", side_effect=sqlite3.OperationalError("disk is full")):
            self.page.back()
        self.assertFalse(self.on_board())
        self.assertEqual(self.page.e["device"].get_text(), "HP Pavilion")
        self.assertIn("disk is full", self.said[-1])

    def test_quitting_saves_what_you_typed(self):
        self.page.shutdown()
        jid = self.new_job()
        self.page.open_job(jid)
        self.type("work", "Cleaned the fan")
        self.page.shutdown()
        self.assertEqual(jobs.job(jid)["work"], "Cleaned the fan")

    def test_papers_need_a_name_but_the_job_is_saved(self):
        self.page.open_job(None)
        self.type("device", "HP Pavilion")
        with mock.patch("pages.jobs.open_doc") as opened:
            self.page.print_checkin()
            opened.assert_not_called()
            self.assertEqual(len(jobs.jobs()), 1)
            self.type("cu_name", "Sam")
            self.page.print_checkin()
            opened.assert_called_once()
        self.assertEqual([(j["device"], j["customer"]) for j in jobs.jobs()], [("HP Pavilion", "Sam")])

    # ------------------------------------------------------------ 3: one new customer, once
    def test_a_new_customer_is_made_once(self):
        jid = self.new_job()
        self.page.open_job(jid)
        self.page.e["customer"].set_active_id("new")
        self.type("cu_name", "Sam")
        self.page.save()
        self.page.save()
        self.page.e["status"].set_active_id("diagnosing")
        self.page.back()
        self.assertEqual(sorted(c["name"] for c in jobs.customers()), ["Alex", "Sam"])
        self.assertEqual(jobs.job(jid)["customer"], "Sam")

    def test_a_new_customer_is_made_once_when_the_first_save_fails(self):
        self.page.open_job(None)
        self.type("cu_name", "Sam")
        with mock.patch.object(jobs, "save_job", side_effect=sqlite3.OperationalError("disk is full")):
            self.page.save()
        self.page.save()
        self.assertEqual([c["name"] for c in jobs.customers()], ["Sam"])
        self.assertEqual(jobs.jobs()[0]["customer"], "Sam")


if __name__ == "__main__":
    unittest.main()
