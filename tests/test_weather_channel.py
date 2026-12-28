"""python3 -m unittest discover tests   (the TV's weather channel: what it says, how the pages go round, and the music. Nothing here goes online)"""
import datetime as dt
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import cairo  # noqa: E402
import test_home_window as T  # noqa: E402
import test_tvset as S  # noqa: E402

import forecast as fc  # noqa: E402
import privacy  # noqa: E402
import sysutil as su  # noqa: E402
import tubeweather as looks  # noqa: E402
import tunes  # noqa: E402
import tv  # noqa: E402
import weather  # noqa: E402


def answer(start, code=lambda t: "cloudy", temp=lambda t: 5.0, hours=60, days=9):
    """What MET Norway sends: every hour first, and every six hours after that."""
    out = []
    times = [start + k * 3600 for k in range(hours)]
    t = (times[-1] // 21600 + 1) * 21600
    times += [t + k * 21600 for k in range((days * 86400 - hours * 3600) // 21600)]
    for t in times:
        c, near = {"summary": {"symbol_code": code(t)}}, t < start + hours * 3600
        d = {"instant": {"details": {"air_temperature": temp(t), "wind_speed": 5.0, "wind_from_direction": 315.0, "relative_humidity": 70.0}}, "next_12_hours": {**c, "details": {}},
             "next_6_hours": {**c, "details": {"air_temperature_max": temp(t) + 1, "air_temperature_min": temp(t) - 1, "precipitation_amount": 0.0}}}
        if near:
            d["next_1_hours"] = {**c, "details": {"precipitation_amount": 1.0 if any(x in code(t) for x in ("rain", "snow", "sleet")) else 0.0}}
        out.append({"time": dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "data": d})
    return {"properties": {"timeseries": out}}


def at(hour, day=28):
    return dt.datetime(2026, 12, day, hour).timestamp()


class Forecast(unittest.TestCase):
    def test_the_parts_of_the_day(self):
        names = lambda h: [p["name"] for p in fc.read(answer(at(h)), at(h) + 60)["parts"]]  # noqa: E731
        self.assertEqual(names(9), ["This morning", "This afternoon", "Tonight", "Overnight"])
        self.assertEqual(names(11), ["This afternoon", "Tonight", "Overnight", "Tomorrow morning"])   # (an hour of morning isn't worth a column)
        self.assertEqual(names(20), ["Tonight", "Overnight", "Tomorrow morning", "Tomorrow afternoon"])
        self.assertEqual(names(2), ["Overnight", "This morning", "This afternoon", "Tonight"])

    def test_an_hour_of_rain_counts(self):
        r = fc.read(answer(at(9), lambda t: "rain" if t == at(14) else "clearsky_day"), at(9) + 60)
        self.assertEqual([p["words"] for p in r["parts"][:3]], ["Clear", "Rain", "Clear"])
        self.assertEqual(r["next"], ("rain", at(14)))

    def test_warm_by_day_and_cold_by_night(self):
        r = fc.read(answer(at(9), temp=lambda t: float(time.localtime(t).tm_hour)), at(9) + 60)
        self.assertEqual([(p["temp"], p["low"]) for p in r["parts"]], [(11, False), (17, False), (18, True), (0, True)])

    def test_the_week(self):
        r = fc.read(answer(at(9), lambda t: "fair_night"), at(9) + 60)
        self.assertEqual([d["day"].day for d in r["days"]], [28, 29, 30, 31, 1, 2, 3])
        self.assertTrue(all(d["icon"] == "weather-few-clouds" for d in r["days"]))                    # a day has no moon in it
        self.assertEqual(fc.read(answer(at(18)), at(18) + 60)["days"][0]["day"].day, 29)              # in the evening it starts tomorrow
        self.assertTrue(all(d["low"] < d["high"] for d in r["days"]))

    def test_an_old_answer(self):
        self.assertRaises(ValueError, fc.read, answer(at(9), hours=3, days=0), at(20))

    def test_the_moon_and_the_sun(self):
        """Against the almanac: full on 24 December 2026 at 01:28 UTC, new on 7 January 2027 at 20:24, and the sun over New York."""
        utc = lambda *a: dt.datetime(*a, tzinfo=dt.timezone.utc).timestamp()  # noqa: E731
        self.assertAlmostEqual(fc.moon_next(utc(2026, 12, 20), 0.5), utc(2026, 12, 24, 1, 28), delta=7200)
        self.assertAlmostEqual(fc.moon_next(utc(2026, 12, 28), 0), utc(2027, 1, 7, 20, 24), delta=7200)
        up, down = fc.sun(40.7, -74.0, dt.date(2026, 12, 28))
        self.assertAlmostEqual(up, utc(2026, 12, 28, 12, 19), delta=180)
        self.assertAlmostEqual(down, utc(2026, 12, 28, 21, 35), delta=180)
        self.assertEqual(fc.sun(78.2, 15.6, dt.date(2026, 12, 28)), (None, None))                     # Svalbard

    def test_the_towns_around_you(self):
        near, some = fc.around(40.7, -74.0)
        self.assertTrue(near)
        self.assertEqual(len(some), fc.MANY)
        spots = [(40.7, -74.0), *((a, b) for _n, a, b in some)]
        self.assertTrue(all(fc.km(*x, *y) >= fc.APART for i, x in enumerate(spots) for y in spots[:i]))
        self.assertEqual(fc.around(0.0, -150.0), ("", []))                                             # in the middle of the ocean
        self.assertLess(fc.km(0, 179.9, 0, -179.9), 30)

    def test_how_it_says_wind(self):
        self.assertEqual([fc.wind(5, 315, True), fc.wind(5, 359, False), fc.wind(0.1, 0, True), fc.wind(None, None, True)], ["NW 11 mph", "N 18 km/h", "Calm", "–"])


class Spells(unittest.TestCase):
    """When it rains or snows."""
    def spells(self, hours, now=None):
        """hours: {hour from now: symbol}"""
        t0 = at(9)
        return [(s["what"], round((s["from"] - t0) / 3600), s["to"] and round((s["to"] - t0) / 3600)) for s in
                fc.spells(answer(t0, lambda t: hours.get(round((t - t0) / 3600), "cloudy")), now or t0 + 60)]

    def test_from_when_to_when(self):
        self.assertEqual(self.spells({}), [])
        self.assertEqual(self.spells({3: "lightrain", 4: "rain"}), [("rain", 3, 5)])
        self.assertEqual(self.spells({3: "rain", 6: "rain"}), [("rain", 3, 7)])                         # two dry hours: still the same
        self.assertEqual(self.spells({3: "rain", 7: "rain"}), [("rain", 3, 4), ("rain", 7, 8)])
        self.assertEqual(self.spells(dict.fromkeys(range(50, 80), "rain")), [("rain", 50, None)])       # as far as they say it

    def test_rain_that_turns_into_snow(self):
        self.assertEqual(self.spells({3: "rain", 4: "rain", 5: "sleet", 6: "snow", 7: "snow"}), [("rain", 3, 6), ("snow", 6, 8)])
        self.assertEqual(self.spells({3: "rain", 4: "sleet"}), [("rain", 3, 5)])
        self.assertEqual(self.spells({3: "sleet", 4: "sleet", 5: "sleet"}), [("sleet", 3, 6)])
        self.assertEqual(self.spells({3: "snow", 4: "rain", 5: "snow"}), [("snow", 3, 6)])

    def answer_mm(self, mm):
        j = answer(at(9), lambda t: "rain")
        for e in j["properties"]["timeseries"]:
            if "next_1_hours" in e["data"]:
                e["data"]["next_1_hours"]["details"]["precipitation_amount"] = mm
        return j

    def test_a_drop_isnt_rain(self):
        self.assertEqual(fc.spells(self.answer_mm(0.05), at(9) + 60), [])
        self.assertEqual(len(fc.spells(self.answer_mm(0.1), at(9) + 60)), 1)


class Asking(unittest.TestCase):
    def setUp(self):
        fc.forget()
        self.addCleanup(fc.forget)
        self.conf, self.asked, self.down = {"home_weather": True, "weather_place": {"name": "Springfield", "lat": 40.7, "lon": -74.0}}, [], False
        for p in (mock.patch.object(su, "conf_get", lambda k, d=None: self.conf.get(k, d)), mock.patch.object(weather, "fetch", self.fetch)):
            p.start()
            self.addCleanup(p.stop)

    def fetch(self, url, where, had, now):
        self.asked.append(where)
        if self.down:
            raise OSError("no internet")
        had.update(where=where, json=answer(now // 3600 * 3600), modified=None, until=now + 1800, at=now)

    def test_only_rounded_spots_go_out(self):
        r = fc.get(at(9))
        self.assertEqual((r["name"], len(r["towns"]), len(self.asked)), ("Springfield", fc.MANY, fc.MANY + 1))
        self.assertTrue(all(round(x, 1) == x for spot in self.asked for x in spot))

    def test_no_internet_for_a_while(self):
        fc.get(at(9))
        self.down = True
        r = fc.get(at(11))
        self.assertEqual((r["made"], len(r["towns"])), (at(9), fc.MANY))     # it goes on with what it knows, and says from when that is
        self.assertGreater(r["due"], at(11))
        self.assertRaises(OSError, fc.get, at(16))                           # but not for long

    def test_rain_asks_about_one_spot(self):
        some, due = fc.coming(at(9))
        self.assertEqual((some, len(self.asked), due), ([], 1, at(9) + 1800))

    def test_forgetting(self):
        fc.get(at(9))
        with mock.patch.object(su, "conf_set"):
            weather.forget()
        self.assertEqual(fc._had, {})


class Songs(unittest.TestCase):
    def setUp(self):
        self.conf = {}
        p = mock.patch.object(su, "conf_get", lambda k, d=None: self.conf.get(k, d))
        p.start()
        self.addCleanup(p.stop)

    def test_every_song_is_there_and_credited(self):
        files = {f for f in os.listdir(tunes.HERE) if f != "CREDITS.md"}
        self.assertEqual(files, {f + ".opus" for f in tunes.OURS})
        with open(os.path.join(tunes.HERE, "CREDITS.md")) as f:
            said = f.read()
        self.assertTrue(all(f"| {f}.opus | {title} |" in said for f, title in tunes.OURS.items()))
        self.assertIn("https://creativecommons.org/licenses/by/4.0/", said)
        self.assertLess(sum(os.path.getsize(p) for p in tunes.ours()), 15e6)

    def test_yours(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + "/an album/.hidden")
            for f in ("01 - One.flac", "an album/two.MP3", "an album/cover.jpg", "an album/.hidden/no.mp3", "._three.mp3"):
                open(f"{d}/{f}", "w").close()
            self.conf = {"tv_weather_music": "mine", "tv_weather_folder": d}
            self.assertEqual({os.path.basename(p) for p in tunes.songs()}, {"01 - One.flac", "two.MP3"})
            self.assertEqual(tunes.called(d + "/01 - One.flac")[0], "One")   # (no tags: its name)
            self.conf["tv_weather_music"] = "both"
            self.assertEqual(len(tunes.songs()), 2 + len(tunes.OURS))
            self.conf["tv_weather_music"] = "off"
            self.assertEqual(tunes.songs(), [])
        self.conf["tv_weather_music"] = "mine"                                # the drive is gone
        self.assertEqual(tunes.songs(), tunes.ours())

    def test_all_of_them_before_one_comes_again(self):
        deck = tunes.Deck("abcd")
        for _ in range(20):
            self.assertEqual({deck.next() for _ in range(4)}, set("abcd"))
        some = [deck.next() for _ in range(200)]
        self.assertTrue(all(a != b for a, b in zip(some, some[1:])))
        self.assertIsNone(tunes.Deck().next())


class Looks(unittest.TestCase):
    def test_every_page_in_every_size(self):
        """Also with long names, and with what they didn't say."""
        now = time.time()
        r = fc.read(answer(now // 3600 * 3600, lambda t: "heavysleetshowersandthunder_day"), now)
        r.update(name="Llanfairpwllgwyngyllgogerychwyrndrobwll", made=now, due=now, sky=fc.sky(78.2, 15.6, now), towns=[{"name": "A town with a name that goes on and on", **r["now"]}] * 6)
        self.assertIsNone(r["now"]["press"])
        for w in (640, 854, 1280):
            for f in (True, False):
                s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, 480)
                cr = cairo.Context(s)
                for sky in looks.SKIES:
                    looks.backdrop(cr, w, sky)
                for name, _secs, draw in looks.pages(r):
                    looks.title(cr, w, name, r["name"])
                    draw(cr, w, r, f)
                looks.words(cr, w, "No weather right now", "Waiting for your VPN (Privacy page).")
                looks.bar(cr, w, "–12°", ("x" * 300, 0.5), "12:59 AM")
                self.assertTrue(any(bytes(s.get_data()[:4000])))

    def test_pages_with_nothing_on_them_are_left_out(self):
        now = time.time()
        r = {**fc.read(answer(now // 3600 * 3600), now), "towns": []}
        self.assertNotIn("Around you", [p[0] for p in looks.pages(r)])


@unittest.skipUnless(T.SCREEN, "needs a screen")
class Channel(S.Set):
    """In the TV itself."""
    def setUp(self):
        self.says = lambda: self.weather_now()
        for obj, name, new in ((fc, "get", lambda: self.says()), (tunes, "called", lambda path: (os.path.basename(path), "Someone"))):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        super().setUp()
        self.store["weather_place"] = {"name": "Springfield", "lat": 40.7, "lon": -74.0}

    @staticmethod
    def weather_now():
        now = time.time()
        r = fc.read(answer(now // 3600 * 3600), now)
        return {**r, "name": "Springfield", "made": now, "due": now + 1800, "sky": fc.sky(40.7, -74.0, now), "towns": [{"name": "Riverton", **r["now"]}]}

    def watch(self):
        self.store["home_weather"] = True
        p = self.p
        p.remote("open")
        p._to(tv.WEATHER)
        self.assertTrue(T.until(lambda: p.mode == "weather" and p.weather.data and p._playing and p.weather.song))
        return p, p.weather

    def test_only_if_the_weather_is_on(self):
        p = self.p
        self.assertNotIn(tv.WEATHER, p.channels())
        self.store["home_weather"] = True
        self.assertEqual(list(p.channels())[0], tv.WEATHER)
        self.store["tv_weather"] = False
        self.assertNotIn(tv.WEATHER, p.channels())
        self.store["tv_weather"] = True
        self.on()
        self.assertNotEqual(p.n, tv.WEATHER)      # the first time you switch it on, it's one of your shows

    def test_pages_go_round(self):
        p, wx = self.watch()
        many = len(wx._pages())
        self.assertEqual((many, wx.at, p.now, p._late), (5, 0, None, 0))
        wx.since -= 60
        wx.second()
        self.assertEqual((wx.at, wx.was), (1, 0))
        for w in (0, looks.OUT / 2, looks.OUT + 0.1, looks.TURN + 1):   # while it moves, too
            wx.since = time.monotonic() - w
            p.compose()
        self.assertTrue(T.until(lambda: wx._timer == 0))
        p.remote("l1")
        p.remote("l1")
        self.assertEqual(wx.at, many - 1)
        p.remote("r1")
        self.assertEqual(wx.at, 0)

    def test_pause(self):
        p, wx = self.watch()
        p.remote("open")
        self.assertTrue(p.paused and ("pause", "yes") in p.player.did)
        wx.since -= 60
        wx.second()
        self.assertEqual(wx.at, 0)
        p.compose()
        p.remote("open")
        self.assertFalse(p.paused)
        self.assertEqual(p.player.did[-1], ("pause", "no"))

    def test_one_song_after_another(self):
        p, wx = self.watch()
        mpv, first = p.player, p.player.files[-1][0]
        self.assertIn(("vid", "no"), mpv.did)
        p._heard("over", p._playing)
        self.assertNotEqual(mpv.files[-1][0], first)
        p.wind(1)
        self.assertEqual(len(mpv.files), len({f for f, _at in mpv.files}))
        for _ in range(9):                        # none of them plays: then it's quiet, and it doesn't go on trying
            if p._playing:
                p._heard("bad", p._playing)
        self.assertEqual(p._playing, 0)

    def test_back_to_a_show(self):
        p, wx = self.watch()
        p._to(4)
        self.assertEqual(p.mode, "snow")
        self.plays()
        self.assertIn(("vid", "auto"), p.player.did)
        self.assertEqual(p.before, tv.WEATHER)
        p.remote("last")
        self.assertTrue(T.until(lambda: p.mode == "weather"))

    def test_in_the_guide(self):
        p, _wx = self.watch()
        p.remote("guide")
        p.compose()
        self.assertEqual(p.guide["rows"][0][:2], (tv.WEATHER, "Weather"))
        start = p.guide["start"]
        for _ in range(6):
            p.remote("right")
        self.assertGreater(p.guide["start"], start)
        p.compose()
        p.remote("west")                          # no reminder for what's always on
        self.assertEqual(p.marks, [])
        p.remote("down")
        self.assertGreater(p._cell()[0], time.time())
        p.remote("up")
        for _ in range(8):
            p.remote("left")
        self.assertEqual(p.guide["start"], start)

    def test_when_there_is_none(self):
        def says():
            raise self.why
        self.why, self.says = weather.NoPlace(), says
        self.store["home_weather"] = True
        p, wx = self.p, self.p.weather
        p.remote("open")
        p._to(tv.WEATHER)
        self.assertTrue(T.until(lambda: wx.trouble))
        self.assertIn("town", wx.trouble[0])
        p.compose()
        self.assertLess(wx.next - time.time(), 60)
        self.why = privacy.Blocked("Waiting for your VPN (Privacy page)")
        wx.again()
        self.assertTrue(T.until(lambda: "VPN" in wx.trouble[1]))
        self.says = self.weather_now              # you picked one
        wx.again()
        self.assertTrue(T.until(lambda: wx.data))
        self.assertIsNone(wx.trouble)

    def test_its_menu(self):
        p, wx = self.watch()
        p.remote("menu")
        self.assertNotIn("subs", [r[0] for r in p.menu.rows])
        self.assertEqual(p.menu.rows[0][0], "sound")
        p.menu.press("right")                     # (no folder of yours, so only ours or none)
        self.assertEqual(self.store["tv_weather_music"], "off")
        p.menu.press("open")
        self.assertEqual([r[0] for r in p.menu.rows][:4], ["sound", "bass", "treble", "speaker"])  # nobody talks, so no lip sync
        p.compose()
        for there in ("channels", "set"):
            p.menu.press("r1")
            self.assertEqual(p.menu.where, there)
        p.menu.press("r1")
        self.assertEqual(p.menu.where, "sound")
        self.assertTrue(T.until(lambda: p._playing == 0 and wx.song is None))

    def test_switched_off_in_setup(self):
        p, _wx = self.watch()
        self.store["tv_weather"] = False
        p.rechannel(tv.rules())
        self.assertNotEqual(p.n, tv.WEATHER)
        self.plays()

    def spell(self, hours, long=3, what="rain", **more):
        t = time.time() + hours * 3600
        return {"what": what, "from": t, "to": t + long * 3600, "heavy": False, "thunder": False, "most": 1, "words": what.capitalize(), "icon": "weather-showers", **more}

    def rainy(self, *spells):
        """The TV on a show, with that on the way. Which chimes it plays is in self.rung."""
        self.rung = []
        self.store["home_weather"] = True
        p = self.p
        p.rain.ring = self.rung.append
        self.on()
        p.until.clear()
        p._anim = None
        p.rain.spells, p.rain.next = list(spells), time.time() + 9999
        return p, p.rain

    def test_rain_on_any_channel(self):
        p, rain = self.rainy(self.spell(5))
        rain.second()
        self.assertTrue(rain.on and rain.note[2].startswith("Rain around"))
        self.assertEqual(self.rung, ["rain"])
        for t in (0, 0.2, 5, tv_rain().SHOWN - 0.1):   # on its way down, there, and on its way up
            rain.since = time.monotonic() - t
            p.compose()
        rain.since -= 60
        self.assertTrue(T.until(lambda: not rain.on))
        rain.second()
        self.assertFalse(rain.on)                       # it said so already
        rain.spells[0]["from"] -= 4.2 * 3600            # and now it's almost there
        rain.second()
        self.assertIn("soon", rain.note[2])
        rain.note = None
        rain.second()
        self.assertEqual(self.rung, ["rain", "rain"])

    def test_what_it_doesnt_say(self):
        p, rain = self.rainy(self.spell(-1), self.spell(14, what="snow"))
        rain.second()
        self.assertFalse(rain.on)                       # it rains already, and the snow is far away
        rain.spells = [self.spell(-1, 5), self.spell(3, what="snow")]
        rain.second()
        self.assertEqual(self.rung, ["snow"])           # but rain that turns into snow is something new
        rain.note = None
        rain.spells = [self.spell(4.5, what="snow")]    # they changed their mind a bit
        rain.second()
        self.assertFalse(rain.on)

    def test_it_waits_for_you(self):
        p, rain = self.rainy(self.spell(5))
        for busy, done in (("guide", "guide"), ("menu", "menu"), ("info", "info")):
            p.remote(busy)
            rain.second()
            self.assertFalse(rain.on, busy)
            p.remote(done)
        p.until.clear()
        p._soft = 0.5                                   # you're falling asleep
        rain.second()
        self.assertFalse(rain.on)
        p._soft = 1.0
        rain.second()
        self.assertTrue(rain.on)

    def test_without_a_sound_or_not_at_all(self):
        p, rain = self.rainy(self.spell(5))
        self.store["tv_rain"] = "off"
        rain.second()
        self.assertFalse(rain.on)
        self.store["tv_rain"] = "quiet"
        rain.second()
        self.assertTrue(rain.on)
        self.assertEqual(self.rung, [])
        self.store["home_weather"] = False
        rain.note, rain.told, rain.next = None, [], 0
        rain.second()
        self.assertFalse(rain.on or rain.busy)          # the weather is off, so nobody is asked anything
        p.open_menu("set")
        self.assertNotIn("rain", [r[0] for r in p.menu.rows])

    def test_the_chime_itself(self):
        """In a player of its own, as loud as you have it, and gone afterwards."""
        made = []
        p, rain = self.rainy()
        del rain.ring

        class Bell(type(p.player)):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                made.append(self)

            def play(self, path, at=0.0):
                n = super().play(path, at)
                self.told("over", n)
                return n
        with mock.patch.object(tv_rain().mpvlib, "Player", Bell):
            rain.sample()
            self.assertTrue(T.until(lambda: made and "closed" in made[0].did))
            p.mute = True
            rain.ring("rain")
        self.assertEqual(len(made), 1)
        self.assertLess(made[0].options["volume"], p.level + 0.1)
        self.assertIsNot(made[0], p.player)
        rain.hush()

    def test_the_other_keys_do_no_harm(self):
        p, _wx = self.watch()
        for key in ("north", "back", "over", "info", "left", "right", "back", "back"):
            p.remote(key)
            p.compose()
        self.assertFalse(p.on)
        p, _wx = self.watch()
        for fn in (p.captions, lambda: p.jump(10), p.start_over, lambda: p.wind(-1), p.let_go, p._resound, p._tell):
            fn()
            p.compose()
        self.assertTrue(p.on)


def tv_rain():
    from pages import tvrain
    return tvrain


for _name in dir(S.Set):  # (what's in there is tested there already)
    if _name.startswith("test_") and _name not in vars(Channel):
        setattr(Channel, _name, None)


@unittest.skipUnless(T.SCREEN and shutil.which("ffmpeg"), "needs a screen and ffmpeg")
class Chain(unittest.TestCase):
    def test_every_way_a_song_can_sound(self):
        """ffmpeg has to understand it, or nothing plays."""
        import types

        from pages import tvset, tvweather
        for late in (True, False):
            for conf in ({}, {"tv_speaker": True, "tv_bass": 4, "tv_treble": -4, "tv_voices": "night"}):
                with mock.patch.object(su, "conf_get", lambda k, d=None, conf=conf: conf.get(k, d)), mock.patch.object(tvweather, "late", lambda late=late: late):
                    chain = tvweather.Show.chain(types.SimpleNamespace(page=tvset.TvPage))
                r = subprocess.run(["ffmpeg", "-v", "error", "-t", "1", "-i", tunes.ours()[0], "-af", chain, "-f", "null", "-"], capture_output=True, text=True)
                self.assertEqual((r.returncode, r.stderr), (0, ""), chain)

if __name__ == "__main__":
    unittest.main()
