"""python3 -m unittest discover tests   (the TV channels: what's on when, and the buttons, with a pretend Kodi. The tiles need a screen)"""
import copy
import datetime as dt
import json
import os
import random
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
import xml.dom.minidom
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import test_home_window as T  # noqa: E402
import test_kodi as K  # noqa: E402

import kodi  # noqa: E402
import sysutil as su  # noqa: E402
import tv  # noqa: E402

NOON = dt.datetime(2026, 12, 26, 12).timestamp()


def show(i, title, genre, n, folder="/nowhere", long=1300, networks=()):
    eps = [{"kind": "episode", "id": i * 1000 + k, "show": i, "season": 1, "episode": k, "title": f"Part {k}", "file": f"{folder}/{i}-{k}.mkv", "plays": 0,
            "last": "", "at": 0, "of": 0, "added": "", "long": long, "about": ""} for k in range(1, n + 1)]
    return {"kind": "show", "id": i, "title": title, "genres": {genre} if genre else set(), "networks": list(networks), "episodes": eps, "next": eps[0], "last": "", "added": "", "poster": "", "about": ""}


def movie(i, genre="", file=None):
    return {"kind": "movie", "id": i, "title": f"Movie {i}", "year": "1999", "file": file or f"/nowhere/m{i}.mkv", "plays": 0, "last": "", "at": 0, "of": 0, "added": "",
            "long": 0, "genres": {genre}, "poster": "", "about": ""}


def library(**more):
    return {"shows": [show(1, "Hill", "animation", 60), show(2, "Toon", "animation", 5), show(3, "Bench", "comedy", 9), show(4, "Sofa", "comedy", 9, long=0),
                      show(5, "Mob", "drama", 86, long=3300)], "movies": [movie(i, "horror" if i < 7 else "") for i in range(1, 12)], "extras": [], "keep": [], **more}


class Home(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top)
        for obj, name, new in ((su, "HOME", self.top), (kodi, "homes", lambda: [(self.top, ["kodi"])])):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)


class Guide(Home):
    def test_channels(self):
        def names(lib):
            return [(n, name) for n, name, _some in tv.channels(lib)]
        self.assertEqual(names(library()), [(4, "Cartoons"), (5, "Comedy"), (8, "Movies"), (9, "Late Night"), (11, "Hill")])  # no Mob: it would tell too much
        self.assertEqual(names(library(movies=[])), [(4, "Cartoons"), (5, "Comedy"), (11, "Hill")])
        self.assertEqual(names(library(shows=[show(5, "Mob", "drama", 86), show(6, "X", "", 3)], movies=[])), [(3, "Shows"), (11, "Mob")])
        self.assertEqual(names(library(shows=[show(5, "Mob", "drama", 86)], movies=[])), [(3, "Shows")])  # the same thing twice is no use
        self.assertEqual(names(library(shows=[], movies=[movie(i, file=f"/x/{i}.iso") for i in range(9)])), [])
        self.assertFalse(any(tv.plain({"file": f}) for f in ("smb://nas/x.mkv", "/m/VIDEO_TS/VTS_01_1.VOB", "stack:///a.avi , /b.avi", "/m/x.ISO")))

    def test_drama(self):
        some = [show(5, "Mob", "drama", 86, long=3300), show(6, "Street", "crime", 60, long=3500), show(7, "Office", "comedy", 9), show(8, "Diner", "comedy", 9)]
        some[2]["genres"].add("drama")
        some[1]["genres"].add("drama")
        lib = library(shows=some)
        on = {n: (name, [s["title"] for s, _eps in x]) for n, name, x in tv.channels(lib) if n < 8}
        self.assertEqual(on, {5: ("Comedy", ["Office", "Diner"]), 6: ("Drama", ["Mob", "Street"])})
        turns = [s["title"] for *_x, s in next(c for c in tv.guide(lib, NOON) if c["id"] == 6)["row"]]
        self.assertTrue(all(a != b for a, b in zip(turns, turns[1:])))  # an hour each, and then the other one
        self.assertEqual([n for n, *_x in tv.channels(library(shows=some[:2], movies=[]))][:1], [3])  # nothing else: not the same thing twice
        self.assertNotIn(6, [n for n, *_x in tv.channels(library(shows=some[:2], movies=[]))])

    def test_the_mob(self):
        def about(t, text, *genres, title=None):
            return {**t, "about": text, "genres": set(genres), "title": title or t["title"]}
        boss = about(show(5, "Boss", "", 86, long=3300), "The story of a New Jersey mobster and his two families.", "crime", "drama")
        some = [about(movie(20), "Two friends run a casino for the Mafia.", "crime", "drama"), about(movie(21), "He gets rich in Miami.", "crime", title="Scarface"),
                about(movie(22), "A prosecutor against a crime family.", "crime")]
        self.assertTrue(all(map(tv.mob, [boss, *some])))
        for no in (about(movie(30), "An angry mob storms the castle.", "crime"), about(movie(31), "A masked hero hunts the crime boss of a dark city.", "crime", "science fiction"),
                   about(movie(32), "The heir of a yakuza family goes to school.", "crime", "animation"), about(movie(33), "He gets rich.", "crime", title="Casino Night"),
                   about(movie(34), "Two musicians run from gangsters.", "comedy"), about(movie(35), "He counts cards.", "documentary", title="Casino"), movie(36)):
            self.assertFalse(tv.mob(no), no["about"])
        base = library()
        lib = {**base, "shows": [*base["shows"][:4], boss], "movies": base["movies"] + some}
        on = {n: (name, x) for n, name, x in tv.channels(lib)}
        self.assertEqual(sorted(on), [4, 5, 7, 8, 9, 11])
        self.assertEqual((on[7][0], [tv.tvmine.title_of(u)["id"] for u in on[7][1]]), ("The Mob", [5, 20, 21, 22]))
        self.assertLessEqual({20, 21, 22}, {m["id"] for m in on[8][1]})          # still on Movies
        row = next(c for c in tv.guide(lib, NOON) if c["id"] == 7)["row"]
        self.assertEqual({x["kind"] for _a, _b, x, _s in row}, {"episode", "movie"})
        self.assertNotIn(7, [n for n, *_x in tv.channels({**lib, "movies": base["movies"]})])                       # one show
        self.assertNotIn(7, [n for n, *_x in tv.channels({**lib, "shows": base["shows"][:4]})])                     # three movies
        self.assertIn(7, [n for n, *_x in tv.channels({**lib, "shows": [], "movies": [{**some[0], "id": i} for i in range(6)] + base["movies"]})])

    def test_your_own_channels(self):
        store = {}
        for name, new in (("conf_get", lambda k, d=None: copy.deepcopy(store.get(k, d))), ("conf_set", store.__setitem__)):
            p = mock.patch.object(su, name, new)
            p.start()
            self.addCleanup(p.stop)
        lib = library(shows=[show(1, "Hill", "animation", 60, networks=["FOX"]), show(2, "Toon", "animation", 5, networks=["Cartoon Network", "Adult Swim"]),
                             show(3, "Bench", "comedy", 9, networks=["fox"]), show(4, "Sofa", "comedy", 9), show(5, "Mob", "drama", 86, networks=["HBO"])])
        on = lambda: [(c["id"], c["title"]) for c in tv.guide(lib, NOON)]  # noqa: E731
        first, was = [(4, "Cartoons"), (5, "Comedy"), (8, "Movies"), (9, "Late Night"), (11, "Hill")], {c["id"]: c["row"] for c in tv.guide(lib, NOON)}
        self.assertEqual(on(), first)
        some = tv.choices(lib)
        self.assertEqual([x[1:] for x in some["net"]], [("FOX", "2 shows", None), ("Adult Swim", "1 show", None), ("Cartoon Network", "1 show", None), ("HBO", "1 show", None)])
        self.assertEqual([(x[0], x[3]) for x in some["show"]], [("bench", None), ("hill", 11), ("mob", None), ("sofa", None), ("toon", None)])
        self.assertEqual([x[3] for x in some["own"]], [4, 5, 8, 9])

        self.assertEqual((tv.choose(lib, "net", "hbo", True), tv.choose(lib, "net", "fox", True), tv.choose(lib, "show", "sofa", True)), (20, 21, 40))
        self.assertEqual(on(), first + [(20, "HBO"), (21, "FOX"), (40, "Sofa")])  # a drama too: you asked for it
        now = {c["id"]: c["row"] for c in tv.guide(lib, NOON)}
        self.assertEqual({n: now[n] for n in was}, was)                          # the rest of today stays
        self.assertEqual({s["title"] for *_x, s in now[21]}, {"Hill", "Bench"})
        self.assertEqual({s["title"] for *_x, s in now[40]}, {"Sofa"})

        self.assertIsNone(tv.choose(lib, "net", "hbo", False))
        self.assertEqual(tv.choose(lib, "net", "adult swim", True), 22)          # not the number of HBO
        self.assertEqual(tv.choose(lib, "net", "hbo", True), 20)                 # which has it again
        self.assertIsNone(tv.choose(lib, "show", "hill", False))                 # one that's there by itself
        self.assertIsNone(tv.choose(lib, "own", 5, False))
        self.assertEqual([n for n, _t in on()], [4, 8, 9, 20, 21, 22, 40])
        self.assertEqual((tv.choose(lib, "show", "hill", True), tv.choose(lib, "own", 5, True)), (11, 5))
        self.assertEqual({c["id"]: c["row"] for c in tv.guide(lib, NOON)}[5], was[5])

        gone = {**lib, "shows": [s for s in lib["shows"] if s["title"] not in ("Sofa", "Mob")]}  # not in Kodi any more
        self.assertFalse({20, 40} & {n for n, _name, _some in tv.channels(gone)})
        for f in ("/m/Mondo/a.mkv",):
            bad = library(shows=[show(1, "Real", "", 3, networks=["X"])])
            for e in bad["shows"][0]["episodes"]:
                e["file"] = f
            self.assertEqual((tv.choices(bad)["net"], tv.choices(bad)["show"]), ([], []))

        for n in (4, 5, 8, 9):
            tv.choose(lib, "own", n, False)
        for kind, k in (("net", "hbo"), ("net", "fox"), ("net", "adult swim"), ("show", "sofa"), ("show", "hill")):
            tv.choose(lib, kind, k, False)
        self.assertEqual((on(), on()), ([], []))

    def test_move_a_channel(self):
        store = {}
        with mock.patch.object(su, "conf_get", lambda k, d=None: copy.deepcopy(store.get(k, d))), mock.patch.object(su, "conf_set", store.__setitem__):
            lib = library()
            on = lambda: [(c["id"], c["title"]) for c in tv.guide(lib, NOON)]  # noqa: E731
            first, was = on(), {c["title"]: c["row"] for c in tv.guide(lib, NOON)}
            self.assertEqual(first, [(4, "Cartoons"), (5, "Comedy"), (8, "Movies"), (9, "Late Night"), (11, "Hill")])
            self.assertEqual((tv.move(lib, 4, -1), tv.move(lib, 11, 1), tv.move(lib, 7, 1), store), ({}, {}, {}, {}))  # nowhere to go
            self.assertEqual([tv.move(lib, n, -1) for n in (11, 9, 8)], [{11: 9, 9: 11}, {9: 8, 8: 9}, {8: 5, 5: 8}])
            self.assertEqual(on(), [(4, "Cartoons"), (5, "Hill"), (8, "Comedy"), (9, "Movies"), (11, "Late Night")])
            self.assertEqual(tv.lineup(lib), on())
            self.assertEqual({c["title"]: c["row"] for c in tv.guide(lib, NOON)}, was)  # what's on moved along
            tomorrow = NOON + 86400
            self.assertTrue(all(x["kind"] == "movie" for x in [r[2] for r in next(c for c in tv.guide(lib, tomorrow) if c["id"] == 9)["row"]]))
            self.assertEqual([r[:2] for r in tv.listing(lib, NOON, NOON + 3600, NOON)], on())
            self.assertEqual([x[3] for x in tv.choices(lib)["own"]], [4, 8, 9, 11])
            self.assertEqual(tv.Tuner(lib, 5).channel(5)["title"], "Hill")
            self.assertIsNone(tv.choose(lib, "own", 5, False))                    # off and on again: still where you put it
            self.assertEqual(tv.move(lib, 9, -1), {9: 5, 5: 9})                   # past the hole
            self.assertEqual((tv.choose(lib, "own", 5, True), tv.choose(lib, "show", "sofa", True)), (8, 40))
            self.assertEqual(on(), [(4, "Cartoons"), (5, "Movies"), (8, "Comedy"), (9, "Hill"), (11, "Late Night"), (40, "Sofa")])
            os.makedirs(tv.logos())
            for f in ("5.png", "hill.png"):
                open(os.path.join(tv.logos(), f), "w").close()
            with mock.patch("time.time", lambda: NOON):
                self.assertEqual([os.path.basename(tv.logo(lib, n)) for n in (5, 9)], ["5.png", "hill.png"])
            back = tv.put_back()
            self.assertEqual((back[5], back[9], on()), (8, 11, first + [(40, "Sofa")]))
            tv.move(lib, 4, 1)
            tv.move(lib, 4, 1)
            self.assertEqual(store["tv_channels"]["places"], {})                  # the same thing as never moved

    def test_moved_every_which_way(self):
        """Whatever you move and switch off or on: never two on one number, and nobody's day changes."""
        store, dice = {}, random.Random(7)
        with mock.patch.object(su, "conf_get", lambda k, d=None: copy.deepcopy(store.get(k, d))), mock.patch.object(su, "conf_set", store.__setitem__):
            lib = library(shows=[show(1, "Hill", "animation", 60, networks=["FOX"]), show(2, "Toon", "animation", 5, networks=["CN"]), show(3, "Bench", "comedy", 9, networks=["fox"]),
                                 show(4, "Sofa", "comedy", 9)])
            rows = {}
            for _ in range(300):
                on = [n for n, _name in tv.lineup(lib)]
                if on and dice.random() < 0.6:
                    tv.move(lib, dice.choice(on), dice.choice((-1, 1)))
                else:
                    kind, k = dice.choice([("own", 4), ("own", 5), ("own", 8), ("own", 9), ("net", "fox"), ("net", "cn"), ("show", "hill"), ("show", "sofa")])
                    tv.choose(lib, kind, k, dice.random() < 0.7)
                now = tv.guide(lib, NOON)
                self.assertEqual(len({c["id"] for c in now}), len(tv.channels(lib)))
                self.assertEqual([(c["id"], c["title"]) for c in now], tv.lineup(lib))
                for c in now:
                    self.assertEqual(rows.setdefault(c["title"], c["row"]), c["row"])

    def test_no_numbers_left(self):
        store = {}
        with mock.patch.object(su, "conf_get", lambda k, d=None: copy.deepcopy(store.get(k, d))), mock.patch.object(su, "conf_set", store.__setitem__):
            lib = library(shows=[show(1, "All", "", 3, networks=[f"N{i:02}" for i in range(22)])])
            self.assertEqual([tv.choose(lib, "net", f"n{i:02}", True) for i in range(21)], [*range(20, 40), None])
            tv.choose(lib, "net", "n05", False)
            self.assertEqual((tv.choose(lib, "net", "n20", True), tv.choose(lib, "net", "n05", True)), (25, None))
            self.assertEqual(len({n for n, *_x in tv.channels(lib)}), len(tv.channels(lib)))

    def test_a_plan_from_before(self):
        """Made by a version with fewer channels: what was on them is kept."""
        lib = library()
        was = tv.guide(lib, NOON)[0]["row"]
        path = os.path.join(tv._folder(), "2026-12-26.json")
        with open(path) as f:
            old = json.load(f)
        del old["picks"], old["5"], old["11"]
        with open(path, "w") as f:
            json.dump(old, f)
        self.assertEqual([c["id"] for c in tv.guide(lib, NOON)], [4, 5, 8, 9, 11])  # what's new since is there today
        self.assertEqual(tv.guide(lib, NOON)[0]["row"], was)

    def test_the_version_before(self):
        """It shuffled each day. You see the habits the day you update, and not only tomorrow."""
        lib = self.many()
        was = tv.guide(lib, NOON)[0]["row"]
        path = os.path.join(tv._folder(), "2026-12-26.json")
        with open(path) as f:
            old = json.load(f)
        old["picks"] = {"ours": 2, "off": [], "nets": [], "shows": []}
        del old["parts"], old["gone"]
        old["4"][1].reverse()
        os.remove(tv._mind_file())
        with open(path, "w") as f:
            json.dump(old, f)
        self.assertEqual(tv.guide(lib, NOON)[0]["row"], was)
        self.assertTrue(tv.kind_of(4, NOON))

    def test_a_day(self):
        name, start, end = tv.day_of(NOON)
        self.assertEqual((name, tv.day_of(dt.datetime(2026, 12, 27, 4, 59).timestamp())[0]), ("2026-12-26", "2026-12-26"))
        day = tv.plan(library(), name, start, end)
        self.assertEqual(day, tv.plan(library(), name, start, end))
        self.assertNotEqual(day, tv.plan(library(), "2026-12-27", start, end))
        for _title, row in day.values():
            self.assertEqual((row[0][0], row[-1][1] >= end), (start, True))
            self.assertTrue(all(a[1] == b[0] and a[1] > a[0] for a, b in zip(row, row[1:])))
        turns = [i // 1000 for _a, _b, _k, i in day[4][1]]
        self.assertTrue(all(turns[i] == turns[i + 1] != turns[i + 2] for i in range(0, 20, 2)))  # two of one, two of the other
        hill = [i for _a, _b, _k, i in day[11][1]]
        self.assertTrue(all(b - a in (1, -59) for a, b in zip(hill, hill[1:])))                  # in order, and round again
        self.assertEqual({b - a for a, b, _k, i in day[5][1] if i // 1000 == 4}, {25 * 60})      # nobody knows how long
        for scary in (True, False):                                                              # every movie of a kind before one comes back
            first = [i for _a, _b, _k, i in day[8][1] if (i < 7) == scary][:6 if scary else 5]
            self.assertEqual(len(set(first)), len(first))

    def many(self):
        def of(i, title, genres, n, long, rated=""):
            return {**show(i, title, "", n, long=long), "genres": set(genres), "rated": rated}
        lib = library(shows=[of(1, "Hill", ("animation", "comedy"), 250, 1310, "TV-PG"), of(2, "Pals", ("animation", "comedy"), 90, 680, "TV-PG"), of(3, "Pub", ("animation", "comedy", "sci-fi & fantasy"), 120, 1320, "TV-PG"),
                             of(4, "Portal", ("animation", "science fiction"), 70, 1350, "TV-PG"), of(5, "Sponge", ("animation", "family"), 200, 670, "TV-Y7"), of(6, "Bench", ("comedy",), 9, 1300),
                             of(7, "Sofa", ("comedy",), 9, 1300)], movies=[])
        dice = random.Random(3)
        for i in range(1, 80):
            m = movie(i)
            m["genres"], m["long"] = set(dice.sample(["horror", "comedy", "action", "drama", "thriller", "romance"], 2)), dice.randrange(4800, 8000)
            lib["movies"].append(m)
        return lib

    def test_the_same_kind_at_the_same_time(self):
        lib, genre = self.many(), {}
        for d in range(12):
            t = NOON + d * 86400 + 9.5 * 3600                                         # well into the part that starts at 8 PM
            for c in tv.guide(lib, t):
                a, _b, x, s = c["row"][c["i"]]
                kind = tv.kind_of(c["ours"], a + tv.LATE_FOR[s is None])
                if c["id"] in (4, 9):  # (few enough kinds for every day to be the same)
                    self.assertEqual(genre.setdefault(c["id"], kind), kind)
                word = {"Sci-fi": "science fiction"}.get(kind.split()[0], kind.split()[0].lower()) if kind else ""
                if word and word not in ("cartoons", "movies"):
                    self.assertIn(word, tv._genres_of(s or x), (kind, x["title"]))
        self.assertEqual(set(genre), {4, 9})
        self.assertEqual(tv.kind_name(("science fiction", False, True, "Kids")), "Sci-fi cartoons for kids")
        self.assertEqual((tv.kind_name(("horror", True, False, "")), tv.kind_name(("", False, True, ""))), ("Horror movies", "Cartoons"))
        kids = [k for k in tv.kinds(next(x for n, _t, x in tv.channels(lib) if n == 4)) if k[3] == "Kids"]
        self.assertEqual(kids, [("family", False, True, "Kids")])                  # those don't mix with the others

    def test_shows_go_on_the_next_day(self):
        lib, last, seen = self.many(), {}, set()
        for d in range(9):
            if d == 5:
                continue                                                             # the PC was off that day
            for c in tv.guide(lib, NOON + d * 86400):
                for _a, _b, x, s in c["row"]:
                    if s:
                        k = s["episodes"].index(x)
                        if (c["id"], s["id"]) in last:
                            self.assertEqual(k, (last[c["id"], s["id"]] + 1) % len(s["episodes"]), (d, c["title"], s["title"]))
                        last[c["id"], s["id"]] = k
                    else:
                        seen.add(x["id"])
        self.assertGreater(len(seen), 70)                                            # and the movies take turns
        self.assertLessEqual(len(tv._mind()), tv.MINDS)
        ids = {("episode", e["id"]): ("episode", e["id"] + 50000) for s in lib["shows"] for e in s["episodes"]}
        tv.swap(ids)                                                                 # Kodi numbered them all again
        for s in lib["shows"]:
            for e in s["episodes"]:
                e["id"] += 50000
        for c in tv.guide(lib, NOON + 9 * 86400):
            for i, s in {r[3]["id"]: r[3] for r in reversed(c["row"]) if r[3]}.items():
                first = next(r[2] for r in c["row"] if r[3] is s)
                self.assertEqual(s["episodes"].index(first), (last[c["id"], i] + 1) % len(s["episodes"]))
        with open(tv._mind_file(), "w") as f:
            f.write("[oops")
        self.assertTrue(tv.guide(lib, NOON + 10 * 86400))

    def test_not_on_two_channels_at_once(self):
        lib = self.many()
        for d in range(20):
            on = {c["id"]: c["row"] for c in tv.guide(lib, NOON + d * 86400)}
            self.assertFalse([1 for a in on[8] for b in on[9] if a[2] is b[2] and a[0] < b[1] and b[0] < a[1]])

    def test_a_habit_stays(self):
        lib = self.many()
        some = next(x for n, _t, x in tv.channels(lib) if n == 4)
        was = tv._habit("Cartoons", tv.kinds(some), 11)
        self.assertEqual(len(was), 11)
        more = [*some, ({**show(9, "New", "", 30), "genres": {"animation", "western"}, "rated": ""}, [])]
        self.assertEqual(tv._habit("Cartoons", tv.kinds(more), 11, [list(k) for k in was]), was)          # something new: they stay
        less = tv._habit("Cartoons", tv.kinds([u for u in some if u[0]["title"] != "Sponge"]), 11, was)   # only the kids' hours go to something else
        self.assertTrue(all((a == b) == (a[3] != "Kids") for a, b in zip(was, less)))

    def test_the_clock_changes(self):
        old = os.environ.get("TZ")
        self.addCleanup(lambda: (os.environ.__setitem__("TZ", old) if old else os.environ.pop("TZ", None), time.tzset()))
        os.environ["TZ"] = "America/New_York"
        time.tzset()
        for day, hours in ((dt.datetime(2027, 3, 13, 12), 23), (dt.datetime(2026, 10, 31, 12), 25)):
            name, start, end = tv.day_of(day.timestamp())
            self.assertEqual((end - start) / 3600, hours)
            self.assertGreaterEqual(tv.plan(library(), name, start, end)[4][1][-1][1], end)

    def test_it_stays_the_way_it_was(self):
        lib = library()
        was = tv.guide(lib, NOON)
        more = library(movies=lib["movies"] + [movie(99)])
        more["shows"][0]["episodes"][3]["long"] = 5000  # you watched one, and now Kodi knows
        self.assertEqual([(c["id"], c["on"]["id"], c["from"]) for c in tv.guide(more, NOON)], [(c["id"], c["on"]["id"], c["from"]) for c in was])
        gone = was[0]["on"]["id"]
        for s in more["shows"]:
            s["episodes"] = [e for e in s["episodes"] if e["id"] != gone]
        now = tv.guide(more, NOON)[0]
        self.assertGreaterEqual(now["from"], was[0]["to"])  # what comes after it, then
        self.assertEqual(tv.far(now, NOON), 0)
        tv.guide(lib, NOON + 5 * 86400)
        self.assertEqual(os.listdir(tv._folder()), ["2026-12-31.json"])
        with open(os.path.join(tv._folder(), "2026-12-31.json"), "w") as f:
            f.write('{"4": 1')
        self.assertTrue(tv.guide(lib, NOON + 5 * 86400))

    def test_no_shockumentaries(self):
        def on(title, file, year="1999"):
            return not tv.shock({**movie(1, "horror", file), "title": title, "year": year})
        for folder in ("shockumenteries", "Shockumentaries", "shock documentaries", "Shock Docs", "Mondo Movies", "snuff"):
            self.assertFalse(on("Ghost Videos", f"/media/me/My Drive/Movies/{folder}/sub/a.avi"), folder)
        self.assertFalse(on("Ghost Videos", "/m/Banned From TV 1 1998.avi"))  # Kodi took it for something else
        self.assertFalse(on("Faces of Death II", "/m/a.mkv", "1981"))
        self.assertFalse(on("x", "/m/Traces.Of_Death.III.mpg"))
        for title, file, year in (("Faces of Death", "/m/Faces.of.Death.2026.1080p.mkv", "2026"), ("Shock", "/m/Shock (1946)/Shock.mkv", "1946"), ("Final Destination", "/m/f.mkv", "2000"),
                                  ("Mondo Cane", "/m/Aftershock/x.mkv", "1962"), ("Shock Treatment", "/m/Shock Treatment/x.mkv", "1981")):
            self.assertTrue(on(title, file, year), title)

        lib = library()
        tv.guide(lib, NOON)  # today is planned already, with all of them in it
        for i in (0, 1, 7):
            lib["movies"][i]["file"] = f"/nowhere/shockumenteries/{i}.avi"
        lib["movies"].extend(movie(i, "horror") for i in (20, 21))
        rows = {c["id"]: [x["id"] for _a, _b, x, _show in c["row"]] for c in tv.guide(lib, NOON)}
        self.assertFalse({1, 2, 8} & {*rows[8], *rows[9]})
        self.assertEqual({*rows[9]}, {3, 4, 5, 6, 20, 21})
        self.assertEqual(len(lib["movies"]), 13)

    def test_words(self):
        ch = next(c for c in tv.guide(library(), NOON) if c["id"] == 11)
        self.assertRegex(tv.line(ch, NOON), r"^Hill · S1 E\d+ · \d+ min left$")
        self.assertEqual(tv.called(movie(3), None), "Movie 3 (1999)")
        self.assertEqual((kodi.plays(ch), tv.guide(None)), (ch["on"], []))


class Links(Home):
    def test_another_name_for_the_same_file(self):
        d = os.path.join(self.top, "drive")
        os.mkdir(d)
        for f in ("1-1.mkv", "1-1.en.srt", "1-1.nfo", "1-10.mkv", "1-10.srt"):
            with open(os.path.join(d, f), "w") as h:
                h.write(f)
        s = show(1, "Who: What/Why?", "", 1, d)
        for _ in range(2):  # again is fine
            to = tv.link(s["episodes"][0], s)
        self.assertEqual((os.path.basename(to), os.path.realpath(to)), ("Who What Why S1 E1 Part 1.mkv", os.path.join(d, "1-1.mkv")))
        self.assertEqual(sorted(os.listdir(os.path.dirname(to))), ["Who What Why S1 E1 Part 1.en.srt", "Who What Why S1 E1 Part 1.mkv"])
        os.makedirs(os.path.join(d, "Subs", "1-1"))
        open(os.path.join(d, "Subs", "1-1", "2_English.srt"), "w").close()
        self.assertIn("Who What Why S1 E1 Part 1.2_English.srt", os.listdir(os.path.dirname(tv.link(s["episodes"][0], s))))
        mine = os.path.join(os.path.dirname(to), "mine.txt")
        open(mine, "w").close()
        tv.sweep()
        self.assertEqual((os.listdir(os.path.dirname(to)), len(os.listdir(d))), (["mine.txt"], 6))  # never more than its own links

    def test_the_one_from_flathub(self):
        K.library(self.top, K.MOVIES, [])
        with mock.patch.object(kodi, "homes", lambda: [(self.top, ["flatpak", "run", "tv.kodi.Kodi"])]):
            self.assertIn(".var/app/tv.kodi.Kodi/cache", tv.links())

    def test_buttons(self):
        x = xml.dom.minidom.parseString(tv.keymap())
        def does(where, key):
            return [k.firstChild.data for k in x.getElementsByTagName(where)[0].getElementsByTagName(key)]
        self.assertEqual(does("keyboard", "pageup"), ["NotifyAll(techstation,up)"] * 2)  # also held down
        self.assertEqual((does("joystick", "b"), does("joystick", "leftbumper"), does("joystick", "back")),
                         (["NotifyAll(techstation,off)"] * 2, ["NotifyAll(techstation,down)"], ["noop"]))


class Watching(Home):
    """What it does with what comes in, one message at a time."""

    def setUp(self):
        super().setUp()
        K.library(self.top, K.MOVIES, [])
        self.asked, self.active, self.bad, self.sound = [], [], set(), {}
        for obj, name, new in ((kodi, "ask", self.ask), (tv, "link", lambda x, s: x["file"]), (tv, "ready", lambda x: x["id"] not in self.bad), (time, "time", lambda: NOON)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.box = tv.Television(library(), 4)
        self.box.start(*self.box.pick(4))

    def ask(self, method, _wait=5, **params):
        self.asked.append((method, params))
        return self.active if method == "Player.GetActivePlayers" else self.sound if method == "Player.GetProperties" else "OK"

    def hears(self, what, **data):
        return self.box.heard({"method": what, "params": {"sender": tv.SENDER if what.startswith("Other.") else "xbmc", "data": data}})

    def due(self):
        for k in ("flip_at", "late_at", "quiet_at"):
            if getattr(self.box, k):
                setattr(self.box, k, 1)
        return self.box.look()

    def opened(self):
        return [p["item"]["file"] for m, p in self.asked if m == "Player.Open"]

    def test_mid_episode_and_on_to_the_next(self):
        ch = tv.guide(self.box.lib)[0]
        self.assertAlmostEqual(self.asked[0][1]["options"]["resume"], tv.far(ch) * 100, delta=0.01)
        self.assertIsInstance(self.asked[0][1]["options"]["resume"], float)
        self.hears("Player.OnAVStart")
        self.assertEqual([p["title"] for m, p in self.asked if m == "GUI.ShowNotification"], ["4 · Cartoons"])
        self.assertEqual(self.asked[-1], ("Playlist.Add", {"playlistid": 1, "item": [{"file": ch["row"][ch["i"] + 1][2]["file"]}]}))
        self.hears("Player.OnStop", end=True)
        self.hears("Player.OnAVStart")
        self.assertEqual((self.box.now[1], self.box.quiet_at, len(self.opened())), (ch["i"] + 1, None, 1))

    def test_your_language(self):
        def switched():
            self.asked.clear()
            self.hears("Player.OnAVStart")
            return [p["stream"] for m, p in self.asked if m == "Player.SetAudioStream"]
        spanish, english = {"index": 0, "language": "spa", "name": "", "isdefault": True}, {"index": 1, "language": "eng", "name": "Stereo", "isdefault": False}
        self.sound = {"audiostreams": [spanish, english], "currentaudiostream": spanish}
        self.assertEqual(switched(), [1])
        self.sound["currentaudiostream"] = english
        self.assertEqual(switched(), [])
        with mock.patch.object(su, "conf_get", lambda k, d=None: "" if k == "tv_audio" else d):
            self.sound["currentaudiostream"] = spanish
            self.assertEqual(switched(), [])
        self.sound = {"audiostreams": [], "currentaudiostream": {}}
        self.assertEqual(switched(), [])

    def test_your_subtitles(self):
        store, film = {}, self.box.now[0][self.box.now[1]][2]["file"]

        def shown(**conf):
            store.clear()
            store.update(conf)
            self.asked.clear()
            self.box.next = None  # (it's still the same one)
            self.hears("Player.OnAVStart")
            return [p["subtitle"] for m, p in self.asked if m in ("Player.SetSubtitle", "Player.AddSubtitle")]
        self.sound = {"audiostreams": [], "subtitles": [{"index": i, "language": lang, "name": name} for i, (lang, name) in
                                                       enumerate((("", "2_English (External)"), ("eng", "(External)"), ("eng", ""), ("eng", "SDH"), ("spa", "")))]}
        with mock.patch.object(su, "conf_get", lambda k, d=None: store.get(k, d)):
            self.assertEqual(shown(), [2])
            self.assertEqual(shown(tv_sub_first="file"), [0])
            self.assertEqual(shown(tv_sub_sounds=True), [3])
            self.assertEqual(shown(tv_sub_lang="es"), [4])
            self.assertEqual(shown(tv_sub_lang="ja"), ["off"])
            self.assertEqual(shown(tv_subtitles=False), ["off"])
            self.assertEqual(shown(tv_subs={film: {"pick": 3}}), [4])  # the third one inside
            self.assertEqual(shown(tv_subs={film: {"pick": __file__}}), [__file__])
            self.assertEqual(shown(tv_subs={film: {"pick": "/gone.srt"}}), [2])
            spanish = {"index": 0, "language": "spa", "name": ""}
            self.sound = {**self.sound, "audiostreams": [spanish], "currentaudiostream": spanish}
            self.assertEqual(shown(tv_subtitles=False), [2])  # another language than you want: then you get them anyway

    def test_flipping(self):
        self.hears("Player.OnAVStart")
        for _ in range(3):
            self.hears("Other.up")
        self.assertEqual(len(self.opened()), 1)  # not yet
        self.assertTrue(self.due())
        self.assertEqual((self.box.n, len(self.opened())), (9, 2))
        self.hears("Other.last")
        self.assertEqual((self.box.n, self.box.before), (4, 9))
        self.hears("Other.down")
        self.due()
        self.assertEqual(self.box.n, 11)  # round to the other end
        self.hears("Other.over")
        self.assertIs(self.asked[-1][1]["options"]["resume"], False)
        self.assertFalse(self.hears("Other.off"))
        self.assertTrue(self.box.heard({"method": "Other.off", "params": {"sender": "someone else"}}))

    def test_a_slow_drive_isnt_the_end(self):
        self.hears("Player.OnStop", end=False)  # what was on before
        self.assertGreater(self.box.quiet_at - time.monotonic(), 5)
        self.hears("Player.OnAVStart")
        self.assertIsNone(self.box.quiet_at)
        self.active = [{"playerid": 1}]
        self.hears("Player.OnStop", end=False)
        self.assertTrue(self.due())
        self.active = []
        self.hears("Player.OnStop", end=False)
        self.assertFalse(self.due())  # you stopped it

    def test_bad_files(self):
        first = self.box.now[1]
        self.assertTrue(self.due())   # never started: the next one
        self.assertEqual(self.box.now[1], first + 1)
        self.assertTrue(self.due())
        with self.assertRaisesRegex(kodi.Trouble, "couldn't play"):
            self.due()
        ch = tv.guide(self.box.lib)[0]
        self.bad = {ch["on"]["id"]}
        self.assertEqual(self.box.pick(4)[1:], (ch["i"] + 1, 0.0))
        self.bad = {e["id"] for s in self.box.lib["shows"] for e in s["episodes"]}
        with self.assertRaisesRegex(kodi.Trouble, "nothing on"):
            self.box.pick(4)
        self.box.tune(5)              # says so, and stays where it is
        self.assertEqual(self.box.n, 4)

    def test_you_fell_asleep(self):
        self.box.pressed -= tv.AWAKE + 1
        self.hears("Player.OnAVStart")
        self.assertNotIn("Playlist.Add", [m for m, _p in self.asked])
        self.hears("Player.OnStop", end=True)
        self.assertFalse(self.due())

    def test_past_the_end_of_the_day(self):
        row = self.box.now[0]
        there, i = self.box.after(row, len(row) - 1)
        self.assertGreaterEqual(there[i][0], tv.day_of(NOON)[2])

    def test_before_the_start_of_the_day(self):
        row = self.box.now[0]
        self.assertEqual(self.box.earlier(row, 3), (row, 2))
        there, i = self.box.earlier(row, 0)               # last night
        self.assertTrue(i == len(there) - 1 and there[i][0] < tv.day_of(NOON)[1] <= there[i][1])
        self.assertEqual(self.box.earlier(there, i), (there, i - 1))
        self.assertEqual(self.box.earlier(row[1:], 0)[0][-1][0], there[i][0])  # (also if the first one is deleted)


@unittest.skipUnless(T.SCREEN, "needs a screen")
class Tiles(T.Home):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top)
        K.library(self.top, K.MOVIES, K.SHOWS, K.ART)
        super().setUp()
        for obj, name, new in ((su, "HOME", self.top), (kodi, "homes", lambda: [(self.top, ["kodi"])]), (kodi, "unplugged", lambda _l: set())):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        c = sqlite3.connect(os.path.join(self.top, "Database/MyVideos121.db"))
        c.execute("UPDATE tvshow_view SET c08 = CASE WHEN idShow < 3 THEN 'Animation' ELSE 'Comedy / Drama' END")
        c.commit()
        c.close()
        self.w = self.home.watch
        self.w.look()
        self.assertTrue(T.until(lambda: self.w.tv.shown and self.w.tv.shown[0].get_allocated_width() > 1))

    def test_the_row(self):
        w = self.w
        self.assertEqual([p.text.get_text() for p in w.tv.shown], ["Cartoons", "Comedy"])
        p = w.tv.shown[0]
        self.assertRegex(p.get_tooltip_text(), "min left\n\n")
        self.assertIs(w.title_at(p), p.t["on"])  # □: that one from the start, and then it counts as watching it
        later = p.t["to"] + 1
        with mock.patch.object(time, "time", lambda: later):
            w._now_on()
        self.assertGreaterEqual(p.t["from"], later - 1)
        self.assertIs(w.tv.shown[0], p)          # the same tile, so the ring stays where it is

    def test_on_and_off(self):
        w, seen = self.w, []
        from pages import watchbox

        def watch(box, full, _on_air):
            seen.append((box.n, full, w.playing))
            box.n, box.ours = 5, "ours"          # you flipped, and switched it off there
        for obj, name, new in ((watchbox, "quiet_music", lambda: None), (tv.Television, "watch", watch), (kodi, "close", seen.append), (watchbox, "now_for", lambda _w: 0)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        w.tv.shown[0].clicked()
        self.assertTrue(T.until(lambda: not w.playing and w.tv.shown[1].has_focus()))
        self.assertEqual(seen, [(4, True, True), "ours"])
        said = []
        self.app.say = said.append
        with mock.patch.object(tv.Television, "watch", side_effect=kodi.Trouble("Films isn't plugged in")):
            w.tv.shown[0].clicked()
            self.assertTrue(T.until(lambda: "Films isn't plugged in" in said))
        self.assertFalse(w.playing)


for name in [n for n in dir(T.Home) if n.startswith("test_") and n not in Tiles.__dict__]:
    setattr(Tiles, name, None)  # those run in their own file


if __name__ == "__main__":
    unittest.main()
