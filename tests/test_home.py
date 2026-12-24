"""python3 -m unittest discover tests   (no GTK: what the Home page says, pins, and its doors)"""
import os
import sys
import unittest

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
sys.path.insert(0, APP)
import homeinfo as hi  # noqa: E402
import layout  # noqa: E402
import sysutil as su  # noqa: E402

PAGES = [p for g in layout.DEFAULT for p in g["pages"]]
NOW = 1_800_000_000


def finding(level, title):
    return {"level": level, "title": title}


class Words(unittest.TestCase):
    def test_every_page_has_a_short_line_about_it(self):
        self.assertEqual([p for p in PAGES if p not in hi.ABOUT], [])
        self.assertEqual([p for p, text in hi.ABOUT.items() if len(text) > 52], [])

    def test_every_page_and_door_has_a_drawing(self):
        self.assertEqual([p for p in PAGES if p not in hi.ICONS], [])
        self.assertEqual(set(hi.DOORS), {g["id"] for g in layout.DEFAULT})
        names = [*hi.ICONS.values(), *(i for i, _l in hi.DOORS.values()), hi.ANY_ICON]
        self.assertEqual([n for n in names if not os.path.exists(os.path.join(APP, "icons", n + ".svg"))], [])
        self.assertEqual(len(set(hi.ICONS.values())), len(hi.ICONS))  # no two pages look the same

    def test_shortcuts_lead_somewhere(self):
        for _say, page in hi.COMMON:
            self.assertIn(layout.INSIDE.get(page, page), PAGES)
        self.assertLessEqual(set(hi.REPAIR), set(PAGES))


class Pins(unittest.TestCase):
    def setUp(self):
        self._get, self._set = su.conf_get, su.conf_set
        self.store = {}
        su.conf_get = lambda k, d=None: self.store.get(k, d)
        su.conf_set = lambda k, v: self.store.__setitem__(k, v)

    def tearDown(self):
        su.conf_get, su.conf_set = self._get, self._set

    def test_pin_and_unpin(self):
        self.assertTrue(hi.pin("drives"))
        hi.pin("jobs")
        hi.pin("jobs", True)  # already is
        self.assertEqual(hi.pins(), ["drives", "jobs"])
        self.assertFalse(hi.pin("drives"))
        self.assertEqual(hi.pins(), ["jobs"])

    def test_a_missing_addon_keeps_its_pin(self):
        self.store["home_pins"] = ["scanlab", "drives"]
        self.assertEqual(hi.pins(["drives", "health"]), ["drives"])
        hi.pin("health")
        self.assertEqual(hi.pins(), ["scanlab", "drives", "health"])


class Notices(unittest.TestCase):
    def test_quiet_when_all_is_well(self):
        notes = [(NOW, {"cpu_t": 60, "ram": 30})] * 5
        self.assertEqual(hi.notices(NOW, notes, found=[finding("info", "x"), finding("ok", "y")], last_backup=NOW - 86400), [])
        self.assertEqual(hi.notices(NOW, []), [])

    def test_hot_only_if_it_stays_hot(self):
        def notes(*temps):
            return [(NOW, {"cpu_t": t}) for t in temps]
        self.assertEqual(hi.notices(NOW, notes(60, 95, 96)), [])
        self.assertEqual(hi.notices(NOW, notes(95, None, 96)), [])
        self.assertEqual(hi.notices(NOW, notes(95, 96)), [])  # too soon to say
        self.assertIn("97", hi.notices(NOW, notes(95, 96, 97))[0][1])

    def test_problems_worst_first(self):
        out = hi.notices(NOW, [], found=[finding("warn", "A"), finding("bad", "B"), finding("info", "C")], last_backup=NOW - 30 * 86400)
        self.assertEqual([n[0] for n in out], ["bad", "warn"])
        self.assertEqual(out[0][1:3], ("2 things worth a look", "B · A"))
        self.assertIn("30 days", out[1][1])

    def test_one_problem_is_named(self):
        self.assertEqual(hi.notices(NOW, [], found=[finding("warn", "Didn't start: CUPS")])[0][1], "Didn't start: CUPS")

    def test_never_backed_up_until_you_say_so(self):
        self.assertEqual(hi.notices(NOW, [], nag=True), [hi.NO_BACKUP])
        self.assertEqual(hi.notices(NOW, [], nag=False), [])
        self.assertEqual(hi.notices(NOW, [], last_backup=NOW - 60, nag=True), [])
        self.assertEqual(hi.notices(NOW, [], last_backup=NOW - 30 * 86400, nag=False)[0][0], "warn")  # still hears about old ones

    def test_live_line_skips_what_it_cannot_read(self):
        self.assertEqual(hi.live([(NOW, {"cpu_t": 54.2, "gpu_t": None, "ram": 36.4})]), "CPU 54°C · memory 36%")
        self.assertEqual(hi.live([]), "")


class Doors(unittest.TestCase):
    def test_the_original_categories(self):
        for g in layout.DEFAULT:
            here = [p for p in g["pages"] if p not in hi.ADDONS]
            self.assertEqual(hi.door(g, here, {}), hi.DOORS[g["id"]])
            self.assertEqual(hi.door({**g, "name": "Renamed"}, g["pages"], {}), hi.DOORS[g["id"]])

    def test_rearranged_ones_say_what_is_in_them(self):
        work = {"id": "work", "name": "Repair kit"}
        names = {"jobs": "Jobs", "drives": "Drives", "mouse": "Mouse", "audio": "Audio"}
        self.assertEqual(hi.door(work, ["jobs"], names), ("wrench", "Jobs"))
        self.assertEqual(hi.door(work, ["jobs", "drives", "mouse", "audio"], names)[1], "Jobs, Drives, Mouse and 1 more")

    def test_your_own_category_gets_its_first_pages_drawing(self):
        self.assertEqual(hi.door({"id": "g12ab", "name": "Mine"}, ["mouse"], {"mouse": "Mouse"}), ("mouse", "Mouse"))
        self.assertEqual(hi.door({"id": "g12ab", "name": "Mine"}, ["new-page"], {})[0], hi.ANY_ICON)


if __name__ == "__main__":
    unittest.main()
