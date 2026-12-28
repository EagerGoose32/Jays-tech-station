"""python3 -m unittest discover tests   (what's on the channels that are there by themselves: your changes, the rest of the day, and the window)"""
import json
import os
import random
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import test_home_window as T  # noqa: E402
import test_tv as V  # noqa: E402
import test_tvmine as M  # noqa: E402

import kodi  # noqa: E402
import tv  # noqa: E402
import tvmine  # noqa: E402

if T.SCREEN:
    from gi.repository import GLib, Gtk


class Changes(M.Mine):
    def setUp(self):
        super().setUp()
        for e in self.lib["shows"][0]["episodes"]:  # Hill has three seasons
            e["season"] = 1 + (e["episode"] - 1) // 20

    def inside(self, n):
        """What's on that channel: ({show: how many episodes}, [movies])"""
        some = next((x for k, _name, x in tv.channels(self.lib) if k == n), [])
        return {u[0]["title"]: len(u[1]) for u in some if not isinstance(u, dict)}, [u["id"] for u in some if isinstance(u, dict)]

    def titles(self, n, t=V.NOON):
        return {(s or x)["title"] for _a, _b, x, s in next(c for c in tv.guide(self.lib, t) if c["id"] == n)["row"]}

    def test_on_and_off_it(self):
        self.lib["shows"].append(V.show(6, "Sofa", "comedy", 9))
        names = [c[:2] for c in tv.channels(self.lib)]
        self.assertEqual(names, [(4, "Cartoons"), (5, "Comedy"), (8, "Movies"), (9, "Late Night"), (11, "Hill")])
        was = {c["id"]: c["row"] for c in tv.guide(self.lib, V.NOON)}
        tv.change(4, "Cartoons", {"add": ["show:mob", "movie:movie 3 (1990)"], "drop": ["show:hill"]})
        self.assertEqual(self.inside(4), ({"Toon": 5, "Mob": 86}, [3]))
        self.assertEqual(self.titles(4), {"Toon", "Mob", "Movie 3"})                 # today already
        self.assertEqual({c["id"]: c["row"] for c in tv.guide(self.lib, V.NOON) if c["id"] != 4}, {n: r for n, r in was.items() if n != 4})  # only that one
        self.assertEqual(self.inside(11), ({"Hill": 60}, []))                        # its own channel is still there
        self.assertEqual(tv.choices(self.lib)["own"][0], (4, "Cartoons", "2 shows and 1 movie, changed by you", 4))
        tv.change(11, "Hill", {"seasons": {"show:hill": [1, 3]}})
        self.assertEqual({x["season"] for _a, _b, x, _s in next(c for c in tv.guide(self.lib, V.NOON) if c["id"] == 11)["row"]}, {2})
        self.assertEqual(next(c for c in tv.choices(self.lib)["show"] if c[0] == "hill"), ("hill", "Hill", "1 show, changed by you", 11))
        self.lib["shows"].append(V.show(7, "Fresh", "animation", 4))                 # something new that fits
        self.assertEqual(self.inside(4)[0], {"Toon": 5, "Mob": 86, "Fresh": 4})
        for n, name in names:
            tv.change(n, name, {})
        self.assertEqual((self.store["tv_channels"]["changed"], self.inside(4)[0]), ({}, {"Hill": 60, "Toon": 5, "Fresh": 4}))

    def test_only_what_you_ticked(self):
        tv.change(8, "Movies", {"fixed": True, "add": ["movie:movie 1 (1980)", "show:bench"]})
        self.assertEqual(self.inside(8), ({"Bench": 9}, [1]))
        self.lib["movies"].append({**V.movie(99, "comedy"), "title": "New"})
        self.assertEqual(self.inside(8), ({"Bench": 9}, [1]))
        self.lib["shows"] = [s for s in self.lib["shows"] if s["title"] != "Bench"]
        self.lib["movies"] = self.lib["movies"][1:]
        self.assertNotIn(8, [n for n, *_x in tv.channels(self.lib)])                 # nothing of it is left: no empty channel
        self.assertIn(("Movies", "nothing you have now, changed by you"), [x[1:3] for x in tv.choices(self.lib)["own"]])

    def test_it_goes_with_the_channel(self):
        """Networks and single shows: not by a number, and it's still there after you switched it off, or moved it, or switched another one."""
        self.assertEqual(tv.choose(self.lib, "net", "hbo", True), 20)
        tv.change(20, "HBO", {"add": ["show:bench"]})
        tv.choose(self.lib, "net", "fox", True)
        tv.move(self.lib, 20, -1)
        self.assertEqual(self.inside(20)[0], {"Mob": 86, "Bench": 9})
        tv.choose(self.lib, "net", "hbo", False)
        self.assertEqual(self.inside(20), ({}, []))
        tv.choose(self.lib, "net", "hbo", True)
        self.assertEqual(self.inside(20)[0], {"Mob": 86, "Bench": 9})
        tvmine.save({"id": None, "name": "Mine", "rules": [["genre", "is", "horror"]], "order": ""})
        self.assertEqual(self.inside(20)[0], {"Mob": 86, "Bench": 9})

    def test_what_you_ticked_comes_back(self):
        """Whatever you tick, that's what's on it, and the window says the same the next time."""
        dice, (shows, movies) = random.Random(3), tv.everything(self.lib)
        all_ = {tvmine.known_as(tvmine.title_of(u)): u for u in shows + movies}
        for n in (4, 5, 8, 9, 11):
            usual, was = tv.by_itself(self.lib, n), {}
            fits = {tvmine.known_as(tvmine.title_of(u)) for u in usual}
            for _ in range(60):
                on, fixed = {k for k in all_ if dice.random() < 0.4}, dice.random() < 0.3
                off = {"show:hill": {dice.randint(1, 3)}} if dice.random() < 0.5 else {}
                was = tvmine.change_of(was, fits, on, off, fixed, self.lib)
                self.assertEqual(json.loads(json.dumps(was)), was)
                got = tvmine.altered(usual, was, shows, movies)
                self.assertEqual({tvmine.known_as(tvmine.title_of(u)) for u in got}, on)
                left = next(({e["season"] for e in u[1]} for u in got if not isinstance(u, dict) and u[0]["title"] == "Hill"), None)
                self.assertEqual(left, {1, 2, 3} - off.get("show:hill", set()) if "show:hill" in on else None)
            self.assertEqual(tvmine.change_of(was, fits, fits, {}, False, self.lib), {})
        away = tvmine.change_of({"drop": ["show:lost drive"], "seasons": {"show:lost drive": [2]}}, fits, fits, {}, False, self.lib)
        self.assertEqual(away, {"drop": ["show:lost drive"], "seasons": {"show:lost drive": [2]}})  # what isn't there now stays the way you had it

    def test_halfway_the_day(self):
        """What's on goes on, if it still belongs there. What was on already stays in the guide, and there's never a gap."""
        for order in ("", "order"):
            tvmine.save({"id": 14 if order else None, "name": "Mine", "rules": [["style", "is", "Cartoon"], ["kind", "is", "Show"]], "order": order})
        for hour in (0.2, 5, 9.7, 16.9):
            t = V.NOON - 7 * 3600 + hour * 3600
            with mock.patch("time.time", lambda: t):
                tv.change(4, "Cartoons", {})
                rows = lambda n: [(a, b, x["id"], s and s["title"]) for a, b, x, s in next(c for c in tv.guide(self.lib, t) if c["id"] == n)["row"]]  # noqa: E731, B023
                was = rows(4)
                now = next(r for r in was if r[0] <= t < r[1])
                other = ({"Hill", "Toon"} - {now[3]}).pop()
                tv.change(4, "Cartoons", {"drop": [f"show:{other.lower()}"], "add": ["show:bench"]})
                then = rows(4)
                i = was.index(now)
                self.assertEqual(then[:i + 1], was[:i + 1])                          # up to and with what's on
                self.assertFalse(other in {r[3] for r in then[i + 1:]})
                tv.change(4, "Cartoons", {"fixed": True, "add": ["show:bench"]})     # and now that doesn't belong there either
                last = rows(4)
                self.assertEqual((last[:i], {r[3] for r in last[i:]}), (was[:i], {"Bench"}))
                for row in (then, last):
                    self.assertTrue(all(a[1] == b[0] for a, b in zip(row, row[1:])))
                    self.assertGreaterEqual(row[-1][1], tv.day_of(t)[2])
                mine = rows(14)
                k = next(k for k, r in enumerate(mine) if r[0] <= t < r[1])
                tvmine.save({"id": 14, "name": "Mine", "rules": [["style", "is", "Cartoon"]], "order": "order"})
                self.assertEqual(rows(14)[:k + 1], mine[:k + 1])
                self.assertNotEqual(rows(14)[k + 1][2], mine[k][2])                  # on after it, not the same one again
                tvmine.save({"id": 14, "name": "Mine", "rules": [["style", "is", "Cartoon"], ["kind", "is", "Show"]], "order": "order"})

    def test_a_day_from_the_version_before(self):
        was = {c["id"]: c["row"] for c in tv.guide(self.lib, V.NOON)}
        path = os.path.join(tv._folder(), "2026-12-26.json")
        with open(path) as f:
            old = json.load(f)
        del old["picks"]["changed"]
        with open(path, "w") as f:
            json.dump(old, f)
        self.assertEqual({c["id"]: c["row"] for c in tv.guide(self.lib, V.NOON)}, was)


@unittest.skipUnless(T.SCREEN, "needs a screen")
class Window(Changes):
    def open(self, n, name):
        from pages import tvinside
        return tvinside.Inside(None, self.lib, n, name)

    def answers(self, w, r, *steps):
        def go():
            for s in steps:
                s()
            w.d.response(r)
            return False
        GLib.idle_add(go)
        return w.run()

    def line(self, w, title):
        return next(x for x in w.list_.get_children() if hasattr(x, "box") and x.box.get_label().startswith(title))

    def test_tick_and_untick(self):
        w = self.open(4, "Cartoons")
        self.assertEqual([x.box.get_label() for x in w.list_.get_children()][:4], ["Hill", "Toon", "Bench", "Mob"])  # what's on it first
        self.assertEqual((w.said.get_text(), w.back.get_sensitive()), ("On it now: 2 shows (65 episodes).", False))

        def steps():
            self.line(w, "Toon").box.set_active(False)
            hill = self.line(w, "Hill")
            self.assertEqual((hill.which.get_label(), hill.ticks[1].get_visible() and hill.get_children()[1].get_visible()), ("All 3 seasons", False))
            hill.which.clicked()
            self.assertTrue(hill.get_children()[1].get_visible())
            hill.ticks[2].set_active(False)
            self.assertEqual((hill.which.get_label(), w.said.get_text()), ("2 of 3 seasons", "On it now: 1 show (40 episodes)."))
            w.find.set_text("movie 7")
            w._list()
            self.line(w, "Movie 7").box.set_active(True)
            self.assertIn("1 show and 1 movie", w.said.get_text())
        self.assertTrue(self.answers(w, Gtk.ResponseType.OK, steps))
        self.assertEqual(self.store["tv_channels"]["changed"], {"4": {"add": ["movie:movie 7 (2010)"], "drop": ["show:toon"], "seasons": {"show:hill": [2]}}})
        self.assertEqual(self.inside(4), ({"Hill": 40}, [7]))

        w = self.open(4, "Cartoons")                                                 # the next time it says so
        self.assertEqual((w.on, self.line(w, "Hill").which.get_label()), ({"show:hill", "movie:movie 7 (2010)"}, "2 of 3 seasons"))
        self.assertFalse(self.answers(w, Gtk.ResponseType.OK))                       # nothing else: nothing to save
        w = self.open(4, "Cartoons")
        self.assertFalse(self.answers(w, Gtk.ResponseType.CANCEL, w._none))
        w = self.open(4, "Cartoons")
        self.assertTrue(self.answers(w, Gtk.ResponseType.OK, w._back))
        self.assertEqual(self.store["tv_channels"]["changed"], {})

    def test_nothing_left(self):
        w = self.open(11, "Hill")
        hill = self.line(w, "Hill")
        self.assertTrue(hill.get_children()[1].get_visible())                        # one show: you came for its seasons
        for s in (1, 2, 3):
            hill.ticks[s].set_active(False)
        self.assertEqual((hill.box.get_active(), w.ok.get_sensitive(), w.said.get_text()[:4]), (False, False, "Tick"))
        hill.box.set_active(True)
        self.assertEqual((hill.which.get_label(), all(b.get_active() for b in hill.ticks.values()), w.change()), ("All 3 seasons", True, {}))
        self.answers(w, Gtk.ResponseType.CANCEL)

    def test_start_from_nothing(self):
        w = self.open(5, "Comedy") if any(n == 5 for n, *_x in tv.channels(self.lib)) else self.open(4, "Cartoons")
        def steps():
            w._none()
            self.assertFalse(w.ok.get_sensitive())
            w.auto.set_active(False)
            self.line(w, "Mob").box.set_active(True)
        self.assertTrue(self.answers(w, Gtk.ResponseType.OK, steps))
        self.assertEqual(self.store["tv_channels"]["changed"], {"4": {"fixed": True, "add": ["show:mob"]}})

    def test_a_long_list(self):
        self.lib["movies"] = [{**V.movie(i, "horror"), "title": f"Film {i:03}"} for i in range(150)]
        w = self.open(8, "Movies")
        lines = lambda: [x for x in w.list_.get_children() if hasattr(x, "box")]  # noqa: E731
        self.assertEqual(len(lines()), 60)
        w._more()
        w._more()
        self.assertEqual((len(lines()), len(w.list_.get_children())), (154, 154))
        self.answers(w, Gtk.ResponseType.CANCEL)

    def test_in_tv_setup(self):
        from pages import tvset, tvsetup
        app = types.SimpleNamespace(win=None, inhibit=lambda *_a: 7, uninhibit=mock.Mock(), nav=None)
        tvmine.save({"id": None, "name": "Old Horror", "rules": [["genre", "is", "horror"]], "order": ""})
        with mock.patch.object(kodi, "read", lambda: self.lib):
            page = tvset.TvPage(app)
            page.lib = self.lib
            s = tvsetup.TvSetup(None, page)
            change = lambda name: next(r for r in s.spots.values() if r.parts[0] == name).get_children()[2]  # noqa: E731
            self.assertEqual({r.get_children()[2].get_label() for r in s.spots.values()}, {"Change…"})
            with mock.patch.object(s, "_edit") as edit, mock.patch("pages.tvinside.Inside") as window:
                change("Old Horror").clicked()                                       # one you made: its rules
                self.assertEqual((edit.call_args.args[0]["id"], window.called), (14, False))
                tv.move(self.lib, 8, -1)                                             # Movies is somewhere else now
                s._lineup()
                window.return_value.run.side_effect = lambda: tv.change(8, "Movies", {"add": ["show:bench"]}) or True
                change("Movies").clicked()
                self.assertEqual(window.call_args.args[2:], (8, "Movies"))
            said = s.rows["own", 8][0].get_children()[0].get_children()[1].get_text()
            self.assertEqual(said, f"1 show and 11 movies, changed by you · channel {tv.place(8)}")
            s.open = False
            s.d.destroy()


if __name__ == "__main__":
    unittest.main()
