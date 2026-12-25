"""python3 -m unittest discover tests   (no GTK: what the Home page says, pins, and its doors)"""
import os
import sys
import unittest

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
sys.path.insert(0, APP)
import homeinfo as hi  # noqa: E402
import layout  # noqa: E402
import shelf  # noqa: E402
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
            if page.startswith(shelf.APP):
                continue  # one of Mint's own. Only there if you have it
            self.assertIn(layout.INSIDE.get(page, page), PAGES)
        self.assertLessEqual(set(hi.REPAIR), set(PAGES))


class Pins(unittest.TestCase):
    def setUp(self):
        self._get, self._set = su.conf_get, su.conf_set
        self.store = {}
        su.conf_get = lambda k, d=None: self.store.get(k, d)
        su.conf_set = lambda k, v: self.store.__setitem__(k, v)
        self._starters, shelf.starters = shelf.starters, lambda: list(self.given)
        self.given = []

    def tearDown(self):
        su.conf_get, su.conf_set, shelf.starters = self._get, self._set, self._starters

    def test_folders_and_apps_stay_among_the_pages(self):
        self.store["home_pins"] = ["dir:/media/me/Movies", "gone", "app:steam.desktop", "drives", 7]
        self.assertEqual(hi.pins(["drives"]), ["dir:/media/me/Movies", "app:steam.desktop", "drives"])

    def test_someone_new_gets_a_few_folders_until_they_change_them(self):
        self.given = ["dir:/home/me/Music", "dir:/home/me/Pictures"]
        self.assertFalse(hi.chosen())
        self.assertEqual(hi.pins(PAGES), self.given)
        hi.pin("drives")
        self.assertTrue(hi.chosen())
        self.assertEqual(hi.pins(), [*self.given, "drives"])
        for p in hi.pins():
            hi.pin(p, False)
        self.assertEqual(hi.pins(), [])  # and they don't come back

    def test_moving(self):
        self.store["home_pins"] = ["a", "b", "c"]
        hi.move("c", -1)
        self.assertEqual(hi.pins(), ["a", "c", "b"])
        hi.move("a", 2)
        self.assertEqual(hi.pins(), ["c", "b", "a"])
        hi.move("a", 5)
        self.assertEqual(hi.pins(), ["c", "b", "a"])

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
    def test_memory_says_who_has_it(self):
        out = hi.notices(NOW, [], full=True, big=[("Firefox", 6 * 10**9), ("Steam", 10**9)])[0]
        self.assertTrue(out[2].startswith("Biggest: Firefox (6.0 GB), Steam (1.0 GB). Save your work"))
        self.assertTrue(hi.notices(NOW, [], full=True)[0][2].startswith("Save your work"))

    def test_no_backup_talk_in_the_first_days(self):
        store = {}
        get, su.conf_get = su.conf_get, lambda k, d=None: store.get(k, d)
        try:
            self.assertTrue(hi.nag(NOW))  # here from before this existed
            store["home_since"] = NOW - 86400
            self.assertFalse(hi.nag(NOW))
            store["home_since"] = NOW - 4 * 86400
            self.assertTrue(hi.nag(NOW))
            store["home_no_nag"] = True
            self.assertFalse(hi.nag(NOW))
        finally:
            su.conf_get = get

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

    def test_lines_on_the_doors(self):
        says = lambda gid, **facts: hi.door_line(gid, facts)  # noqa: E731
        self.assertEqual([hi.door_line(g, {}) for g in (*hi.DOORS, "my own")], [""] * (len(hi.DOORS) + 1))  # nothing known, nothing said
        self.assertEqual(says("wireless", signal="78", online=True), "Wi-Fi signal 78%")
        self.assertEqual((says("wireless", online=True), says("wireless", online=False)), ("Online", "Offline"))
        self.assertEqual(says("security", vpn="VPN is on, IPv6 leaks"), "VPN is on, IPv6 leaks")
        self.assertEqual(says("security", vpn="VPN is on, can't tell where name lookups go"), "VPN is on")
        self.assertEqual([says("work", jobs=n) for n in (0, 1, 3)], ["", "1 open job", "3 open jobs"])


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
