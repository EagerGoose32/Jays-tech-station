"""python3 -m unittest discover tests   (TV channels you make yourself: the rules, your own variables, and the windows for them)"""
import copy
import os
import sys
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import test_home_window as T  # noqa: E402
import test_kodi as K  # noqa: E402
import test_tv as V  # noqa: E402

import kodi  # noqa: E402
import sysutil as su  # noqa: E402
import tv  # noqa: E402
import tvmine  # noqa: E402

if T.SCREEN:
    from gi.repository import GLib, Gtk


def library():
    lib = V.library(shows=[V.show(1, "Hill", "animation", 60, networks=["FOX"]), V.show(2, "Toon", "animation", 5, long=680, networks=["Adult Swim"]),
                           V.show(3, "Bench", "comedy", 9), V.show(5, "Mob", "drama", 86, long=3300, networks=["HBO"])])
    for s, more, rated, year in zip(lib["shows"], ({"comedy"}, {"horror"}, set(), {"crime"}), ("TV-PG", "Rated TV-MA", "", "TV-MA"), ("1997", "2004", "", "1999")):
        s["genres"] |= more
        s["rated"], s["year"] = rated, year
    for m in lib["movies"]:
        m["year"], m["rated"], m["fans"], m["long"] = str(1975 + 5 * m["id"]), "Rated R" if m["id"] < 7 else "PG", m["id"] - 1, 6000
        m["genres"] -= {""}
    lib["shows"][2]["episodes"][0]["plays"] = 1
    lib["movies"][0]["about"] = "A cellar with something in it."
    lib["movies"][1]["added"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 2 * 86400))
    return lib


class Mine(V.Home):
    def setUp(self):
        super().setUp()
        self.store = {}
        for name, new in (("conf_get", lambda k, d=None: copy.deepcopy(self.store.get(k, d))), ("conf_set", lambda k, v: self.store.__setitem__(k, copy.deepcopy(v)))):
            p = mock.patch.object(su, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.lib = library()

    def on(self, *rules):
        """What's on a channel with these: titles of shows (how many episodes), numbers of movies."""
        shows, movies = tv.try_out(self.lib, [r.split("|") for r in rules])
        return {s["title"]: len(eps) for s, eps in shows}, [m["id"] for m in movies]

    def test_what_kodi_knows(self):
        scary = [1, 2, 3, 4, 5, 6]
        self.assertEqual(self.on("genre|is|Horror"), ({"Toon": 5}, scary))
        self.assertEqual(self.on("genre|is|horror", "kind|is|Movie"), ({}, scary))
        self.assertEqual(self.on("genre|is|horror", "genre|is|crime", "kind|is|Show"), ({"Toon": 5, "Mob": 86}, []))       # either will do
        self.assertEqual(self.on("genre|is|animation", "genre|also|comedy"), ({"Hill": 60}, []))                             # and this one means both
        self.assertEqual(self.on("genre|not|horror", "kind|not|Show"), ({}, [7, 8, 9, 10, 11]))
        self.assertEqual(self.on("genre|is|horror", "year|most|1990"), ({}, [1, 2, 3]))
        self.assertEqual(self.on("year|least|1995", "year|most|2000"), ({"Hill": 60, "Mob": 86}, [4, 5]))                    # Bench: nobody knows
        self.assertEqual(self.on("style|is|Cartoon"), ({"Hill": 60, "Toon": 5}, []))
        self.assertEqual(self.on("for|is|Grown-ups"), ({"Toon": 5, "Mob": 86}, scary))
        self.assertEqual(self.on("for|is|Family"), ({"Hill": 60}, [7, 8, 9, 10, 11]))
        self.assertEqual(self.on("long|most|15"), ({"Toon": 5}, []))
        self.assertEqual(self.on("long|least|50", "kind|is|Show"), ({"Mob": 86}, []))
        self.assertEqual(self.on("net|is|fox", "net|is|HBO"), ({"Hill": 60, "Mob": 86}, []))
        self.assertEqual(self.on("title|has|ben"), ({"Bench": 9}, []))                                                      # the start of a word
        self.assertEqual(self.on("title|has|ench"), ({}, []))
        self.assertEqual(self.on("about|has|cellar"), ({}, [1]))
        self.assertEqual(self.on("days|most|7"), ({}, [2]))
        self.assertEqual(self.on("fans|least|9"), ({}, [10, 11]))
        self.assertEqual(self.on("seen|is|Yes"), ({"Bench": 1}, []))
        self.assertEqual(self.on("seen|is|Not yet", "title|has|bench"), ({"Bench": 8}, []))
        self.assertEqual(self.on("one|is|Hill", "one|is|Movie 3 (1990)"), ({"Hill": 60}, [3]))
        self.assertEqual(self.on("season|is|1", "one|is|Toon"), ({"Toon": 5}, []))
        for nothing in ((), ("genre|is|",), ("year|most|old",), ("nope|is|x",), ("my:Mood|is|chill",), ("year|has|19",)):
            self.assertEqual(self.on(*nothing), ({}, []), nothing)
        self.lib["movies"][0]["file"] = "/m/shockumentaries/x.avi"
        self.assertEqual(self.on("genre|is|horror", "kind|is|Movie")[1], scary[1:])                                         # those stay off everything

    def test_who_it_is_for(self):
        for rated, who in (("TV-MA", "Grown-ups"), ("Rated R", "Grown-ups"), ("us:NC-17", "Grown-ups"), ("Rated PG-13", "Teens"), ("TV-14", "Teens"), ("TV-PG", "Family"), ("Rated PG", "Family"),
                           ("TV-Y7", "Kids"), ("TV-G", "Kids"), ("G", "Kids"), ("Not Rated", ""), ("", ""), (None, "")):
            self.assertEqual(tvmine.who(rated), who, rated)

    def test_your_own_variables(self):
        self.assertTrue(tvmine.variable("", ["a"]) and tvmine.variable("Mood", [" "]) and tvmine.variable("genre", ["a"]))
        self.assertEqual(tvmine.variable(" Mood ", ["chill", "loud ", "chill"]), "")
        self.assertTrue(tvmine.variable("mood", ["x"]))                              # there's one already
        hill, m3 = self.lib["shows"][0], self.lib["movies"][2]
        for t, v in ((hill, "chill"), (hill, "loud"), (m3, "chill")):
            tvmine.label("Mood", t, v, True)
        self.assertEqual(self.on("my:Mood|is|chill"), ({"Hill": 60}, [3]))
        self.assertEqual(self.on("my:Mood|is|chill", "my:Mood|also|loud"), ({"Hill": 60}, []))
        self.assertEqual(self.on("my:Mood|not|chill", "kind|is|Show")[0], {"Toon": 5, "Bench": 9, "Mob": 86})
        tvmine.label("Mood", hill, "loud", False)
        self.assertEqual(self.on("my:Mood|is|loud"), ({}, []))
        hill["id"] = 77                                                              # Kodi gave it another number
        self.assertEqual(self.on("my:Mood|is|chill")[0], {"Hill": 60})

        self.assertEqual(tvmine.ops("my:Mood"), tvmine.SOME)                         # words aren't more or less
        tvmine.variable("Mine", ["1", "2", "3"])
        tvmine.label("Mine", hill, "3", True)
        tvmine.label("Mine", m3, "1", True)
        self.assertIn(tvmine.LEAST, tvmine.ops("my:Mine"))
        self.assertEqual((self.on("my:Mine|least|2"), self.on("my:Mine|most|2")), (({"Hill": 60}, []), ({}, [3])))

        n = tvmine.save({"id": None, "name": "Easy", "rules": [["my:Mood", "is", "chill"], ["kind", "is", "Show"]], "order": ""})
        self.assertEqual((n, tvmine.uses("Mood"), tvmine.uses("Mine")), (14, ["Easy"], []))
        self.assertEqual(tvmine.variable("Feeling", ["chill"], was="Mood"), "")      # another name: the channel goes on with it
        self.assertEqual((tvmine.made()[0]["rules"][0], list(tvmine.variables())), (["my:Feeling", "is", "chill"], ["Feeling", "Mine"]))
        self.assertEqual(self.on("my:Feeling|is|chill"), ({"Hill": 60}, [3]))
        tvmine.forget("Feeling")
        self.assertEqual((tvmine.made()[0]["rules"], list(tvmine.variables())), ([["kind", "is", "Show"]], ["Mine"]))

    def guide(self, t=V.NOON):
        return {c["id"]: c for c in tv.guide(self.lib, t)}

    def test_a_channel(self):
        was = {n: c["row"] for n, c in self.guide().items()}
        ch = {"id": None, "name": "Old Horror", "rules": [["genre", "is", "horror"], ["year", "most", 1990]], "order": ""}
        n = tvmine.save(ch, was)
        now = self.guide()
        self.assertEqual((n, now[14]["title"], {x["id"] for _a, _b, x, _s in now[14]["row"]}), (14, "Old Horror", {1, 2, 3}))
        self.assertEqual({k: c["row"] for k, c in now.items() if k != 14}, was)      # the rest of today stays
        self.assertIn((14, "Old Horror"), tv.lineup(self.lib))
        self.assertEqual({x[3] for x in tv.choices(self.lib)["show"]} & {14}, set())

        row = now[14]["row"]
        tv.move(self.lib, 14, -1)                                                    # it moves like the others
        there = next(k for k, c in self.guide().items() if c["title"] == "Old Horror")
        self.assertEqual((there != 14, self.guide()[there]["row"], tv.ours(there)), (True, row, 14))
        tv.put_back()
        self.lib["movies"][0]["plays"] = 1                                           # (what you watch changes nothing today)
        self.assertEqual(self.guide()[14]["row"], row)
        tvmine.save({**ch, "id": 14, "rules": [["one", "is", "Toon"]]})              # but its rules do, right away
        self.assertEqual({s["title"] for *_x, s in self.guide()[14]["row"]}, {"Toon"})
        self.assertEqual(self.guide()[4]["row"], was[4])
        tvmine.save({**ch, "id": 14, "rules": [["genre", "is", "western"]]})         # nothing fits: it's off, and still yours
        self.assertEqual((14 in self.guide(), len(tvmine.made())), (False, 1))
        tvmine.remove(14)
        self.assertEqual((set(self.guide()), tvmine.made()), (set(was), []))

    def test_your_labels_change_it_today(self):
        tvmine.variable("Mood", ["chill"])
        tvmine.label("Mood", self.lib["shows"][0], "chill", True)
        tvmine.save({"id": None, "name": "Easy", "rules": [["my:Mood", "is", "chill"]], "order": ""})
        self.assertEqual({s["title"] for *_x, s in self.guide()[14]["row"]}, {"Hill"})
        tvmine.label("Mood", self.lib["shows"][2], "chill", True)
        self.assertEqual({s["title"] for *_x, s in self.guide()[14]["row"]}, {"Hill", "Bench"})

    def test_shows_and_movies_and_orders(self):
        ch = {"id": None, "name": "All of it", "rules": [["year", "least", 1900]], "order": "mixed"}
        tvmine.save(ch)
        kinds = {x["kind"] for _a, _b, x, _s in self.guide()[14]["row"]}
        self.assertEqual(kinds, {"movie", "episode"})
        tvmine.save({**ch, "id": 14, "order": "order", "rules": [["one", "is", "Toon"], ["one", "is", "Movie 3 (1990)"]]})
        ids = [x["id"] for _a, _b, x, _s in self.guide()[14]["row"]]
        self.assertEqual(ids[:7], [2001, 2002, 2003, 2004, 2005, 3, 2001])
        after = {2001: 2002, 2002: 2003, 2003: 2004, 2004: 2005, 2005: 3, 3: 2001}
        self.assertEqual(self.guide(V.NOON + 86400)[14]["row"][0][2]["id"], after[ids[-1]])  # and tomorrow it goes on

    def test_numbers(self):
        for i in range(len(tvmine.NUMBERS)):
            self.assertEqual(tvmine.save({"id": None, "name": f"C{i}", "rules": [], "order": ""}), tvmine.NUMBERS[i])
        self.assertIsNone(tvmine.save({"id": None, "name": "one too many", "rules": [], "order": ""}))
        tvmine.remove(15)
        self.assertEqual(tvmine.save({"id": None, "name": "again", "rules": [], "order": ""}), 15)
        self.assertFalse(set(tvmine.NUMBERS) & {*range(1, 14), *tv.NET, *tv.SHOW})

    def test_from_kodi(self):
        """The columns a real Kodi has, and one that doesn't have them."""
        K.library(self.top, K.MOVIES, [])
        self.assertTrue(all((m["rated"], m["networks"], m["fans"]) == ("", [], 0) for m in kodi.read()["movies"]))
        import sqlite3
        c = sqlite3.connect(kodi.where()[2])
        for col in ("c12", "c18", "rating"):
            c.execute(f"ALTER TABLE movie_view ADD COLUMN {col}")
        c.execute("UPDATE movie_view SET c12 = 'Rated PG-13', c18 = 'Big Pictures / Small Pictures', rating = 7.4")
        c.commit()
        c.close()
        m = kodi.read()["movies"][0]
        self.assertEqual((tvmine.who(m["rated"]), m["networks"], m["fans"]), ("Teens", ["Big Pictures", "Small Pictures"], 7.4))


@unittest.skipUnless(T.SCREEN, "needs a screen")
class Windows(Mine):
    def setUp(self):
        super().setUp()
        from pages import tvchannel
        self.m = tvchannel

    def answers(self, w, r, *steps):
        """Does these, then answers with r."""
        def go():
            for s in steps:
                s()
            w.d.response(r)
            return False
        GLib.idle_add(go)
        return w.run()

    def test_make_change_and_delete(self):
        w = self.m.Channel(None, self.lib)
        self.assertEqual([r[0] for r in w.rules], ["genre"])
        def fill():
            w._fill([["genre", "is", "horror"], ["year", "most", 1990]])
            w._count()
            self.assertIn("3 movies", w.said.get_text())
        self.assertEqual(self.answers(w, Gtk.ResponseType.OK, fill), 14)
        self.assertEqual(tvmine.made(), [{"id": 14, "name": "Horror, 1990", "rules": [["genre", "is", "horror"], ["year", "most", 1990.0]], "order": ""}])
        w = self.m.Channel(None, self.lib, tvmine.made()[0])
        def change():
            w._fill([["genre", "is", "western"]])
            w._count()
            self.assertFalse(w.ok.get_sensitive())                                   # nothing fits
            w._fill([["long", "most", 15]])
            w.name.set_text("Short")
            w._count()
            self.assertTrue(w.ok.get_sensitive())
        self.assertEqual(self.answers(w, Gtk.ResponseType.OK, change), 14)
        self.assertEqual((tvmine.made()[0]["name"], tvmine.made()[0]["rules"]), ("Short", [["long", "most", 15.0]]))
        self.assertIsNone(self.answers(self.m.Channel(None, self.lib, tvmine.made()[0]), Gtk.ResponseType.CANCEL))
        with mock.patch.object(self.m.ui, "confirm", lambda *_a, **_k: True):
            self.assertEqual(self.answers(self.m.Channel(None, self.lib, tvmine.made()[0]), Gtk.ResponseType.REJECT), 0)
        self.assertEqual(tvmine.made(), [])

    def test_every_rule_can_be_written(self):
        tvmine.variable("Mood", ["chill"])
        w = self.m.Channel(None, self.lib)
        for var in [*tvmine.BASIC, "my:Mood"]:
            w._fill([[var, tvmine.ops(var)[0], ""]])
            self.assertTrue(tvmine.whole(w.rules) or tvmine.ops(var) == tvmine.TEXT, var)  # it starts with something, or you write it
        w._fill([["my:Gone", "is", "x"], ["genre", "is", "polka"]])                 # neither is there any more, and nothing breaks
        w._count()
        self.answers(w, Gtk.ResponseType.CANCEL)

    def test_the_variables(self):
        w = self.m.Variables(None, self.lib)
        self.assertFalse(w.titles.get_visible())
        def fill():
            w.name.set_text("Mood")
            w.values.set_text("chill, loud")
            w._save()
            self.assertEqual((w.now, w.titles.get_visible()), ("Mood", True))
            w.find.set_text("hill")
            w._list()
            box, = w.list_.get_children()
            box.set_active(True)
        self.answers(w, Gtk.ResponseType.CANCEL, fill)
        self.assertEqual(tvmine.variables(), {"Mood": {"values": ["chill", "loud"], "on": {"show:hill": ["chill"]}}})

    def test_in_tv_setup(self):
        from pages import tvset, tvsetup
        app = types.SimpleNamespace(win=None, inhibit=lambda *_a: 7, uninhibit=mock.Mock(), nav=None)
        tvmine.save({"id": None, "name": "Old Horror", "rules": [["genre", "is", "horror"]], "order": ""})
        with mock.patch.object(kodi, "read", lambda: self.lib):
            page = tvset.TvPage(app)
            page.lib = self.lib
            d = tvsetup.TvSetup(None, page)
            with mock.patch("pages.tvchannel.Channel") as window:
                window.return_value.run.side_effect = lambda: tvmine.remove(14) or 0
                self.assertIn("Old Horror", [name for _n, name in tv.lineup(self.lib)])
                d._edit(tvmine.made()[0])
            self.assertNotIn("Old Horror", [r.parts[0] for r in d.spots.values()])
            d.open = False
            d.d.destroy()


if __name__ == "__main__":
    unittest.main()
