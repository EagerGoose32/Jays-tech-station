"""python3 -m unittest discover tests   ("we interrupt this program": what's worth it, and getting back to your show. Nothing here goes online)"""
import copy
import os
import shutil
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import test_home_window as T  # noqa: E402
import test_tvset as S  # noqa: E402

import breaking  # noqa: E402
import livenews  # noqa: E402
import privacy  # noqa: E402
import weather  # noqa: E402

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone(timedelta(hours=-5))).timestamp()
HOME = {"lat": 40.86, "lon": -74.43, "near": 5}


def iso(hours):
    return datetime.fromtimestamp(NOW + hours * 3600, timezone.utc).isoformat()


def square(lat, lon, half=0.05):
    return {"type": "Polygon", "coordinates": [[[lon - half, lat - half], [lon + half, lat - half], [lon + half, lat + half], [lon - half, lat + half], [lon - half, lat - half]]]}


def warning(event="Flash Flood Warning", severity="Severe", shape=None, ends=3, onset=0, code="KPHI.FF.W.0063", **more):
    p = {"event": event, "severity": severity, "status": "Actual", "messageType": "Alert", "urgency": "Immediate", "certainty": "Likely", "onset": iso(onset), "ends": iso(ends) if ends else None,
         "expires": iso(2), "description": "FFWPHI\n\nThe office has issued a\n\nHAZARD...Flash flooding caused by\nheavy rain.\n\nSOURCE...Radar.", "instruction": "Turn around.\n\nMore.",
         "parameters": {"VTEC": [f"/O.NEW.{code}.261224T1151Z-261224T1445Z/"]}, **more}
    return {"properties": p, "geometry": shape}


def read(*some, at=HOME, now=NOW):
    return breaking.read({"features": list(some)}, at, "Parsippany", now)


class Warnings(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(weather, "fahrenheit", lambda: True)
        p.start()
        self.addCleanup(p.stop)

    def test_what_it_says(self):
        x, = read(warning())
        self.assertEqual((x["big"], x["about"], x["cut"], x["extreme"], x["id"]), ("Flash Flood Warning", "Flash flooding caused by heavy rain.", True, False, "KPHI.FF.W.0063"))
        self.assertTrue(x["small"].startswith("Parsippany · Until "))
        x, = read(warning("Flood Warning", ends=None, description="* WHAT...Minor flooding is\nforecast.\n\n* WHERE...A river."))
        self.assertEqual((x["about"], x["small"], x["cut"]), ("Minor flooding is forecast.", "Parsippany · Until further notice", False))  # slow: only a note
        self.assertEqual(read(warning(description="ABC"))[0]["about"], "Turn around.")

    def test_only_what_matters(self):
        for w in (warning("Flood Watch"), warning("Wind Advisory", "Moderate"), warning(messageType="Cancel"), warning(status="Test"), warning(urgency="Past"), warning(ends=-1),
                  warning("Coastal Flood Warning"), warning("Gale Warning")):
            self.assertEqual(read(w), [], w["properties"]["event"])
        self.assertTrue(read(warning("Storm Surge Warning", "Extreme"))[0]["extreme"])
        self.assertTrue(read(warning("Shelter In Place Warning", "Unknown"))[0]["cut"])
        self.assertEqual([x["big"] for x in read(warning("Flood Warning"), warning(), warning("Tornado Warning", "Extreme"))], ["Tornado Warning", "Flash Flood Warning", "Flood Warning"])

    def test_only_near_you(self):
        self.assertEqual(len(read(warning(shape=square(40.86, -74.43)))), 1)
        self.assertEqual(len(read(warning(shape=square(40.86, -74.33)))), 1)                    # its edge is 4 km away
        self.assertEqual(read(warning(shape=square(40.86, -74.20))), [])                        # the other end of the county
        self.assertEqual(len(read(warning(shape=square(40.86, -74.25)), at={**HOME, "near": 12})), 1)
        two = {"type": "MultiPolygon", "coordinates": [square(10, 10)["coordinates"], square(40.86, -74.43)["coordinates"]]}
        self.assertEqual(breaking.far(40.86, -74.43, two), 0)
        self.assertAlmostEqual(breaking.far(40.86, -74.43, square(40.86, -74.33)), 4.2, delta=0.2)

    def test_what_comes_tomorrow_is_only_a_note(self):
        self.assertFalse(read(warning("High Wind Warning", onset=17, ends=30))[0]["cut"])
        self.assertTrue(read(warning("High Wind Warning"))[0]["cut"])

    def test_not_again_and_again(self):
        x, = read(warning("Flood Warning", code="KPHI.FL.W.0015"))
        told = [{"kind": "weather", "key": x["key"], "id": x["id"], "at": NOW}]
        other = {**x, "id": "KPHI.FL.W.0017"}
        self.assertFalse(breaking.fresh(other, told, NOW + 3600))                               # another river, the same day
        self.assertTrue(breaking.fresh(other, told, NOW + 30 * 3600))
        self.assertFalse(breaking.fresh(x, told, NOW + 5 * 86400))                              # the same one, five days later
        worse, = read(warning("Flood Warning", "Extreme"))
        self.assertTrue(breaking.fresh(worse, told, NOW + 3600))
        self.assertTrue(breaking.fresh(read(warning())[0], told, NOW))

    def test_which_place(self):
        with mock.patch.object(weather, "town", lambda: {"name": "Parsippany-Troy Hills", "lat": 40.9, "lon": -74.4}):
            self.assertEqual(breaking.place(), {"name": "Parsippany", "lat": 40.86, "lon": -74.43, "near": 5})  # (yours is rounded)
        with mock.patch.object(weather, "town", lambda: {"name": "Nowhereville", "lat": 40.9, "lon": -74.4}):
            self.assertEqual(breaking.place()["near"], 12)
        with mock.patch.object(weather, "town", lambda: None), mock.patch.object(weather, "here", lambda: {"name": "", "lat": 40.8571, "lon": -74.4263}):
            self.assertEqual(breaking.place(), {"name": "", "lat": 40.9, "lon": -74.4, "near": 12})             # never exactly where you are
        with mock.patch.object(weather, "town", lambda: None), mock.patch.object(weather, "here", lambda: None), mock.patch.object(privacy, "check", lambda *_a: None):
            self.assertRaises(weather.NoPlace, breaking.warnings)

    def test_asking(self):
        asked = []

        def ask(url):
            asked.append(url.removeprefix(breaking.NWS))
            if "points" in url:
                return {"properties": {"county": "https://x/zones/county/NJC027", "forecastZone": "https://x/zones/forecast/NJZ008", "relativeLocation": {"properties": {"city": "Parsippany"}}}}
            return {"features": [warning()]}
        breaking._zones.clear()
        self.addCleanup(breaking._zones.clear)
        with mock.patch.object(breaking, "_ask", ask), mock.patch.object(breaking, "place", lambda: {**HOME, "name": ""}), mock.patch.object(privacy, "check", lambda *_a: None):
            some, where = breaking.warnings(NOW)
            breaking.warnings(NOW)
        self.assertEqual((some[0]["big"], where), ("Flash Flood Warning", "Parsippany"))
        self.assertEqual(asked, ["/points/40.86,-74.43"] + ["/alerts/active?zone=NJC027,NJZ008"] * 2)           # where that is, only once
        err = breaking.urllib.request.HTTPError("x", 404, "no", {}, None)
        with mock.patch.object(breaking, "_ask", side_effect=err):
            self.assertRaises(breaking.Abroad, breaking.zones, {"lat": 51.5, "lon": -0.1})


def head(who, title, hours=1.0):
    return {"from": who, "title": title, "about": "", "local": False, "at": NOW - hours * 3600}


class Stories(unittest.TestCase):
    CUBA = [head("NPR", "U.S. launched strike on Cuba", 3), head("CBS News", "Photos show scenes in Havana after strikes on Cuba", 2), head("BBC News", "Cuba strikes: what we know", 1.5),
            head("PBS News", "Revelers celebrate U.S. strikes on Cuba")]

    def test_when_they_all_have_it(self):
        x, = breaking.big(self.CUBA, [], NOW)
        self.assertEqual((x["big"], x["small"], set(x["key"]) >= {"cuba", "strike"}), ("Revelers celebrate U.S. strikes on Cuba", "Now on NPR, CBS News and 2 more", True))
        self.assertEqual(breaking.big(self.CUBA[:3], [], NOW), [])
        self.assertEqual(breaking.big([*self.CUBA[:3], head("NPR", "More on Cuba strikes")], [], NOW), [])      # one newsroom counts once
        self.assertEqual(breaking.big([*self.CUBA[1:], head("NPR", "U.S. launched strike on Cuba", 9)], [], NOW), [])

    def test_around_here_it_has_to_be_serious(self):
        two = lambda t: [head("CBS New York", t), head("Gothamist", t)]  # noqa: E731
        self.assertEqual(len(breaking.big([], two("Shots fired at American Dream Mall"), NOW)), 1)
        self.assertEqual(breaking.big([], two("Boonton scores 48 against Parsippany"), NOW), [])
        self.assertEqual(breaking.big([], two("Shots fired at American Dream Mall")[:1], NOW), [])

    def test_no_more_than_two_a_day(self):
        x, = breaking.big(self.CUBA, [], NOW)
        told = [{"kind": "news", "key": x["key"], "id": "", "at": NOW}]
        self.assertFalse(breaking.fresh(x, told, NOW + 86400))
        other = {**x, "key": ["quake", "chile", "coast"]}
        self.assertTrue(breaking.fresh(other, told, NOW + 60))
        self.assertFalse(breaking.fresh({**x, "key": ["pope"]}, told + [{"kind": "news", "key": other["key"], "at": NOW}], NOW + 60))

    def test_the_same_story_in_other_words(self):
        x, = breaking.big(self.CUBA, [], NOW)
        told = [{"kind": "news", "key": x["key"], "words": x["words"], "id": "", "at": NOW}]
        later = [head(who, t, 0.1) for who, t in (("NPR", "Havana calls the strikes a crime"), ("CBS News", "Markets shaken by strikes, Havana vows a reply"), ("BBC News", "Havana after the strikes, in pictures"),
                                                  ("PBS News", "What the strikes on Havana mean"))]
        y, = breaking.big(later, [], NOW)
        self.assertNotEqual(y["big"], x["big"])
        self.assertFalse(breaking.fresh(y, told, NOW + 600))
        # none of what it was most about, but two of what they had in common
        self.assertFalse(breaking.fresh({**y, "key": ["embargo"], "words": ["embargo", "miami", "revel"]}, [{**told[0], "words": ["cuba", "miami", "revel"]}], NOW + 600))
        self.assertTrue(breaking.fresh({**y, "key": ["embargo"], "words": ["embargo", "miami"]}, [{**told[0], "words": ["cuba", "miami", "revel"]}], NOW + 600))

    def test_it_stays_told_while_they_go_on_about_it(self):
        x, = breaking.big(self.CUBA, [], NOW)
        told, day = [{"kind": "news", "key": x["key"], "id": "", "at": NOW}, {"kind": "weather", "key": "Flood Warning", "id": "A", "at": NOW}], 86400  # (the first as 3.82.0 kept it)
        top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, top)
        with mock.patch.object(breaking, "KEPT", os.path.join(top, "b.json")):
            for d in range(1, 20):
                self.assertFalse(breaking.fresh(x, told, NOW + d * day))
                told = breaking.still(told, [x], NOW + d * day)
            self.assertNotIn("seen", told[1])
            self.assertIs(breaking.still(told, [], NOW + 20 * day)[0], told[0])
            self.assertFalse(breaking.fresh(x, told, NOW + 20 * day))
            self.assertTrue(breaking.fresh(x, told, NOW + 22 * day))     # it was quiet, and there it is again
            self.assertTrue(breaking.fresh({**x, "key": ["quake"], "words": []}, told, NOW + 19 * day))

    def test_asking_and_remembering(self):
        def get(url, _most, service):
            self.assertEqual(service, "bignews")
            if "bbc" in url:
                raise OSError("down")
            when = datetime.fromtimestamp(NOW - 600, timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
            return f"<rss><channel><item><title>Strikes on Cuba begin</title><pubDate>{when}</pubDate></item></channel></rss>".encode(), url
        with mock.patch.object(livenews, "_get", get), mock.patch.object(privacy, "check", lambda *_a: None):
            x, = breaking.stories(NOW)
        with mock.patch.object(livenews, "_get", side_effect=OSError("down")), mock.patch.object(privacy, "check", lambda *_a: None):
            self.assertRaises(OSError, breaking.stories, NOW)
        top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, top)
        with mock.patch.object(breaking, "KEPT", os.path.join(top, "a", "b.json")):
            self.assertEqual(breaking.told(), [])
            breaking.tell([{"kind": "news", "key": ["old"], "id": "", "at": time.time() - 30 * 86400}], x)
            self.assertEqual([m["key"] for m in breaking.told()], [x["key"]])
            with open(breaking.KEPT, "w") as f:
                f.write("{")
            self.assertEqual(breaking.told(), [])


FLASH = {"kind": "weather", "key": "Flash Flood Warning", "id": "A.1", "big": "Flash Flood Warning", "small": "Springfield · Until 6 PM", "about": "Flash flooding caused by heavy rain. " * 6,
         "cut": True, "extreme": False}
RIVER = {**FLASH, "key": "Flood Warning", "id": "A.2", "big": "Flood Warning", "cut": False}
TORNADO = {**FLASH, "key": "Tornado Warning!", "id": "A.3", "big": "Tornado Warning", "extreme": True}
STORY = {"kind": "news", "key": ["cuba"], "id": "", "big": "A very long headline about something that happened and that goes on for more than a line", "small": "Now on NPR, PBS News and 2 more", "about": "",
         "cut": True, "extreme": False}


class Screen(S.Set):
    """On the TV itself."""
    def setUp(self):
        from pages import tvbreak, tvweather
        self.some, self.news, self.night, self.rang = [], [], False, []
        top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, top)
        self.b = tvbreak
        for obj, name, new in ((breaking, "KEPT", os.path.join(top, "told.json")), (breaking, "warnings", lambda: (copy.deepcopy(self.some), "Springfield")), (breaking, "stories", lambda: copy.deepcopy(self.news)),
                               (tvweather, "late", lambda: self.night), (privacy, "why_not", lambda *_a: ""), (privacy, "note", lambda *_a: None), (livenews, "answers", lambda _u: True),
                               (livenews, "vpn", lambda: False), (livenews, "headlines", lambda: [head("NPR", "One")])):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        super().setUp()
        self.p.rain.ring = self.rang.append
        self.store.update(tv_live=True, tv_break_weather=True, tv_break_news=True)

    def show_on(self, *some, news=()):
        """A show, 8 minutes in, and that happens."""
        p = self.p
        self.some, self.news = list(some), list(news)
        p.remote("open")
        p.tune(4)
        self.plays()
        p.until.clear()
        p._anim = None
        p.player.at, p.player.long = 480.0, 1200.0
        p.brk.next = dict.fromkeys(self.b.KINDS, 0)
        p._second()
        self.assertTrue(T.until(lambda: not p.brk.busy))
        p._second()
        return p, p.brk, p.player

    def arrives(self):
        p = self.p
        self.assertTrue(T.until(lambda: p.live.waiting))
        p._heard("playing", p._playing)
        self.assertEqual((p.n, p.mode, p.brk.away), (3, "live", True))

    def test_there_and_back(self):
        p, b, mpv = self.show_on(FLASH)
        now, file = p.now, mpv.files[-1][0]
        self.assertTrue(b.on and b.card["cut"])
        self.assertEqual((mpv.did[-1], self.rang), (("pause", "yes"), ["break"]))
        p.compose()
        self.assertEqual([what for _spot, what in p._spots], ["back", "open"])
        p._second()
        self.assertTrue(b.on)
        b.card["until"] = 0                                           # you did nothing
        p._second()
        self.arrives()
        p.compose()
        self.assertEqual([what for _spot, what in p._spots], ["back"])
        self.assertIn("Back to your show", p.hint(("A", "B", "X", "Y"), "Start"))
        p.remote("back")
        self.assertEqual((p.n, p.now, p.words, b.back), (4, now, "BACK TO YOUR SHOW", None))
        self.assertEqual(mpv.files[-1][0], file)
        self.assertEqual(mpv.files[-1][1], 478.0)                     # two seconds before where it stopped
        p._heard("playing", p._playing)
        self.assertEqual((p.mode, p.paused, p.shifted), ("video", False, True))
        T.until(lambda: False, 0.6)                                   # (and nothing that was looked up for the channel comes after it)
        self.assertEqual(mpv.files[-1][0], file)
        p.brk.next = dict.fromkeys(self.b.KINDS, 0)
        p._second()
        self.assertTrue(T.until(lambda: not b.busy))
        p._second()
        self.assertFalse(b.on or b.waits)                             # you've heard that one

    def test_your_town_isnt_on_al_jazeera(self):
        aje, news12 = (livenews.STATIONS[k][2] for k in ("aje", "news12"))
        self.store["tv_live_station"] = "aje"
        p, b, mpv = self.show_on(FLASH)
        p.remote("open")
        self.arrives()
        self.assertEqual((mpv.files[-1][0], p.live.name, self.store["tv_live_station"]), (news12, "News 12 New York", "aje"))
        p.live.want("aje")                                            # you do want that one
        self.arrives()
        self.assertEqual(mpv.files[-1][0], aje)
        p.remote("back")
        self.plays()
        p.tune(3)                                                     # and by yourself it's always yours
        self.assertTrue(T.until(lambda: p.live.waiting))
        self.assertEqual(mpv.files[-1][0], aje)

    def test_a_big_story_goes_to_the_one_you_watch(self):
        self.store["tv_live_station"] = "aje"
        p, b, mpv = self.show_on(FLASH)
        b.card["kind"] = "news"
        p.remote("open")
        self.arrives()
        self.assertEqual(mpv.files[-1][0], livenews.STATIONS["aje"][2])

    def test_stay(self):
        p, b, mpv = self.show_on(FLASH)
        many = len(mpv.files)
        p.remote("back")
        self.assertEqual((b.on, p.n, mpv.did[-1], len(mpv.files), p.on), (False, 4, ("pause", "no"), many, True))
        p.compose()

    def test_right_away(self):
        for key in ("open", "pause"):
            p, b, _mpv = self.show_on({**FLASH, "key": key, "id": key})
            self.assertTrue(b.on)
            p.remote(key)
            self.arrives()
            p.remote("last")
            self.assertEqual(p.n, 4)
            p.switch_off(quick=True)

    def test_doing_something_else(self):
        p, b, mpv = self.show_on(FLASH)
        level = p.level
        p.remote("left")
        self.assertTrue(b.on and p.level < level)
        p.remote("guide")
        self.assertTrue(p.guide and not b.on and ("pause", "no") in mpv.did)

    def test_only_a_note(self):
        p, b, mpv = self.show_on(RIVER)
        self.assertTrue(b.on and not b.card["cut"])
        self.assertNotIn(("pause", "yes"), mpv.did)
        p.compose()
        p.remote("open")
        self.arrives()
        p.remote("back")
        p._heard("playing", p._playing)
        b.waits = [{**RIVER, "key": "x", "id": "x"}]
        p.until.clear()
        p._second()
        self.assertTrue(b.on)
        b.card["until"] = 0
        p._second()
        self.assertEqual((b.on, p.n), (False, 4))                     # nobody pressed anything: your show goes on

    def test_stories_are_a_note_unless_you_say_so(self):
        p, b, _mpv = self.show_on(news=[STORY])
        self.assertEqual((b.on, b.card["cut"]), (True, False))
        p.compose()
        p.remote("back")
        self.b.want("news", "cut")
        self.assertTrue(b.cuts(STORY))
        self.b.want("news", "off")
        self.assertEqual((self.store["tv_break_news"], self.b.how("news")), (False, "off"))
        self.b.want("weather", "note")
        self.assertFalse(b.cuts(TORNADO))

    def test_at_night_only_the_worst(self):
        self.night = True
        p, b, _mpv = self.show_on(FLASH)
        self.assertEqual((b.on, b.card["cut"], self.rang), (True, False, []))
        self.assertTrue(b.cuts(TORNADO))

    def test_it_waits_for_you(self):
        p, b, _mpv = self.show_on()
        p.remote("guide")
        b.waits = [FLASH]
        p._second()
        self.assertFalse(b.on)
        p.remote("back")
        p._second()
        self.assertTrue(b.on)
        p.switch_off(quick=True)
        self.assertFalse(b.on or b.waits)

    def test_when_youre_on_the_news(self):
        p, b, _mpv = self.show_on()
        p._to(3)
        self.assertTrue(T.until(lambda: p.live.waiting))
        p._heard("playing", p._playing)
        p.until.clear()
        b.waits = [TORNADO]
        p._second()
        self.assertTrue(b.on and not b.card["cut"] and not b.away)    # you see it, and there's nowhere to go
        p.compose()
        p.remote("open")
        self.assertEqual((b.on, b.back, p.n), (False, None, 3))

    def test_it_goes_back_by_itself(self):
        p, b, _mpv = self.show_on(FLASH)
        b.card["until"] = 0
        p._second()
        self.arrives()
        p.until.clear()
        b.back["since"] -= self.b.RETURN - 10
        p.pressed = b.back["since"] - 1
        p._second()
        self.assertTrue(p.words.startswith("YOUR SHOW IN A MOMENT"))
        p.remote("right")                                             # you're watching
        b.back["since"] -= 60
        p._second()
        self.assertEqual(p.n, 3)
        p.pressed = b.back["since"] - 1
        p._second()
        self.assertEqual(p.n, 4)

    def test_somewhere_else_is_somewhere_else(self):
        p, b, _mpv = self.show_on(FLASH)
        p.remote("open")
        self.arrives()
        p.remote("up")
        p._second()
        self.assertIsNone(b.back)
        self.plays()
        p.until.clear()
        b.waits = [TORNADO]
        p._second()
        p.remote("open")
        self.assertTrue(T.until(lambda: p.live.waiting))
        n = b.back["n"]
        p.remote("back", held=True)                                   # off, on the news: next time it's your own channel
        self.assertEqual((p.on, self.store["tv_last"]), (False, n))

    def test_from_the_weather(self):
        """That isn't a show, so it only goes back there."""
        p, b, _mpv = self.show_on()
        p.now, p.mode, b.waits = None, "weather", [FLASH]
        p._second()
        p.compose()
        p.remote("open")
        self.arrives()
        self.assertIsNone(b.back["now"])
        p.remote("back")
        self.assertEqual(p.n, 4)
        self.plays()

    def test_off_by_itself_and_without_live_news(self):
        self.store.update(tv_break_weather=False, tv_break_news=False)
        _p, b, _mpv = self.show_on(FLASH, news=[STORY])
        self.assertEqual((b.checked, b.on), ({}, False))
        for service, key in (("nws", "tv_break_weather"), ("bignews", "tv_break_news")):
            self.assertEqual(privacy.SERVICES[service][3:], (key, False))
        self.store.update(tv_break_weather=True, tv_live=False)
        b.next = dict.fromkeys(self.b.KINDS, 0)
        b.second()
        self.assertEqual(b.busy, set())

    def test_the_mouse(self):
        p, b, _mpv = self.show_on(FLASH)
        p.compose()
        (x, y, w, h), _what = next(s for s in p._spots if s[1] == "back")
        a, t, wide, high = p._form().tube
        import tube
        p._press_on_screen(a + (x + w / 2) * wide / p.w, t + (y + h / 2) * high / tube.H)
        self.assertEqual((b.on, p.n), (False, 4))

    def test_every_size(self):
        import cairo
        import tubenews
        for w in (640, 853, 1100):
            for x in (FLASH, RIVER, TORNADO, STORY):
                cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, w, 480))
                for (a, _b, wide, _c), _what in tubenews.note(cr, w, x, [("Enter", "Go to the news"), ("Esc", "Stay")]) + tubenews.note(cr, w, x, [("Esc", "OK")]) + tubenews.card(cr, w, x, 9, [("Enter", "Go now"), ("Esc", "Stay")]) + tubenews.way_back(cr, w, "Esc", "Back to your show"):
                    self.assertTrue(0 <= a and a + wide <= w)

    def test_in_the_menu_and_tv_setup(self):
        from pages import tvsetup
        p, b, _mpv = self.show_on()
        p.remote("menu")
        p.menu.into("channels")
        self.assertIn(("break-news", "Big stories", "Just a note"), p.menu.rows)
        p.menu.at = [r[0] for r in p.menu.rows].index("break-news")
        p.menu.press("right")
        self.assertEqual(self.b.how("news"), "cut")
        p.menu = None
        box = tvsetup.TvSetup(None, p, "breaks")
        try:
            self.assertEqual((box.shown, box._said_breaks()), ("breaks", "Warnings and stories"))
            self.assertIn("for Springfield", box.checks["weather"].get_text())
            for r, said in ((weather.NoPlace(), "town"), (breaking.Abroad(), "United States"), (privacy.Blocked("Waiting for your VPN (Privacy page)"), "VPN"), (OSError("x"), "Couldn't check")):
                b._got("weather", r)
                box._checked()
                self.assertIn(said, box.checks["weather"].get_text())
            box._want_break("weather", "off")
            self.assertFalse(box.checks["weather"].get_visible())
            box._live_on(False)
            self.assertTrue(T.until(lambda: not box.checks))
            self.assertEqual(box.folds["breaks"].now.get_text(), "" if box.folds["breaks"].open else "Off")
            box._live_on(True)
            self.assertTrue(T.until(lambda: box.checks))
            box._try_break()
            self.assertTrue(T.until(lambda: b.on))
            self.assertTrue(b.card["cut"] and "test" in b.card["big"])
            self.assertEqual(breaking.told(), [])
        finally:
            box.open = False
            box.d.destroy()


for _name in [k for k in dir(S.Set) if k.startswith("test_") and k not in vars(Screen)]:
    setattr(Screen, _name, None)  # (those are in test_tvset.py)


if __name__ == "__main__":
    unittest.main()
