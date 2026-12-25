"""The top of Home: the daily line and the weather. No windows, and nothing here goes online."""
import datetime as dt
import io
import json
import os
import random
import sys
import unittest
import urllib.error
from email.message import Message
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import daily  # noqa: E402
import privacy  # noqa: E402
import sysutil as su  # noqa: E402
import weather  # noqa: E402

NOW = dt.datetime(2026, 12, 23, 15, 20, tzinfo=dt.timezone.utc).timestamp()


def forecast(*hours, start=-1):
    """hours: (temperature, code, mm) from an hour ago on"""
    first = dt.datetime.fromtimestamp(NOW - NOW % 3600, dt.timezone.utc) + dt.timedelta(hours=start)
    return {"properties": {"timeseries": [
        {"time": f"{first + dt.timedelta(hours=i):%Y-%m-%dT%H:00:00Z}", "data": {
            "instant": {"details": {"air_temperature": t}},
            "next_1_hours": {"summary": {"symbol_code": c}, "details": {"precipitation_amount": mm}}}}
        for i, (t, c, mm) in enumerate(hours)]}}


class Daily(unittest.TestCase):
    def test_every_line_gets_a_turn_and_then_a_new_order(self):
        n, day = len(daily.LINES), dt.date.fromordinal(len(daily.LINES) * 12000)
        a, b = ([daily.line(day + dt.timedelta(days=i + k * n)) for i in range(n)] for k in (0, 1))
        self.assertEqual(sorted(a), sorted(daily.LINES))
        self.assertEqual(sorted(b), sorted(daily.LINES))
        self.assertNotEqual(a, b)
        self.assertEqual(daily.line(day), daily.line(day))

    def test_the_sharp_ones(self):
        day = dt.date(2026, 12, 24)
        self.assertEqual({who for who, _x in daily.SHARP}, {"Sun Tzu", "Machiavelli", "Baltasar Gracián", "La Rochefoucauld"})
        self.assertEqual([x for _w, x in daily.SHARP if not (x[0].isupper() and x.endswith(".") and len(x) < 115)], [])
        self.assertEqual(len({x for _w, x in daily.SHARP}), len(daily.SHARP))
        self.assertTrue(daily.line(day, sharp=True).startswith("“"))
        self.assertIn(daily.line(day), daily.LINES)

    def test_lines_are_short_and_there_are_no_doubles(self):
        self.assertEqual(len(daily.LINES), len(set(daily.LINES)))
        self.assertEqual([x for x in daily.LINES if not 10 < len(x) < 75], [])


class Hello(unittest.TestCase):
    def test_time_of_day(self):
        said = [daily.hello("Sam", dt.datetime(2026, 12, 24, h)) for h in (4, 5, 12, 18, 23)]
        self.assertEqual(said, ["Still up, Sam"] + [f"Good {w}, Sam" for w in ("morning", "afternoon", "evening", "evening")])
        self.assertEqual(daily.hello("", dt.datetime(2026, 12, 24, 9)), "Good morning")

    def test_every_hello_works_with_and_without_a_name(self):
        every = sum(daily.HELLO.values(), []) + sum(daily.WEEKDAY.values(), []) + list(daily.DATE.values())
        self.assertEqual(len(every), len(set(every)))
        for x in every:
            with_, without = daily.hello("Sam", line=x), daily.hello("", line=x)
            self.assertFalse("{" in with_ + without or "Sam" in without, x)
            self.assertTrue(without[0].isupper() and without[-1] not in ", " and len(without) < 32, x)

    def test_special_days(self):
        can = lambda *when: {x for x, _n in daily.hellos(dt.datetime(*when))}  # noqa: E731
        self.assertIn("Happy Friday, {}", can(2026, 12, 18, 9))
        self.assertNotIn("Happy Friday, {}", can(2026, 12, 18, 2))  # still Thursday night, really
        self.assertNotIn("Happy Friday, {}", can(2026, 12, 17, 9))
        for hour in (2, 9, 20):
            self.assertIn("Merry Christmas, {}", can(2026, 12, 25, hour))
        self.assertNotIn("Merry Christmas, {}", can(2026, 12, 26, 9))

    def test_never_the_same_twice_in_a_row(self):
        now, last, seen, rnd = dt.datetime(2026, 12, 16, 2), None, [], random.Random(1)
        for _ in range(800):
            line = daily.pick_hello(last, now, rnd)
            self.assertNotEqual(line, last)
            seen.append(line)
            last = line
        self.assertEqual(set(seen), set(daily.HELLO["late"]))  # they all get a turn
        self.assertEqual(max(set(seen), key=seen.count), "Still up, {}")

    def test_every_time_of_day_has_a_lamp(self):
        with open(os.path.join(os.path.dirname(daily.__file__), "ui.py")) as f:
            css = f.read()
        self.assertEqual([p for p in daily.PARTS if f".lamp.{p} {{" not in css or f"\n.{p} {{" in css], [])

    def test_a_login_is_not_a_name(self):
        for full, want in (("sam chen,,,", "Sam"), ("Élodie", "Élodie"), ("jay4257", ""), ("", ""), ("root", "")):
            with mock.patch.object(daily.pwd, "getpwnam", lambda _n, full=full: mock.Mock(pw_gecos=full)):
                self.assertEqual(daily.account_name(), want)


class Reading(unittest.TestCase):
    def test_now_and_the_next_day(self):
        w = weather.read(forecast((9, "fog", 0), (1.8, "cloudy", 0), (4, "cloudy", 0), (-2, "lightsnow", 0.4), (-3, "snow", 1)), NOW)
        self.assertEqual((w["temp"], w["words"], w["low"], w["high"]), (1.8, "Cloudy", -3, 4))  # the hour that's over doesn't count
        self.assertEqual(w["next"], ("snow", NOW - NOW % 3600 + 2 * 3600))

    def test_when_it_stops(self):
        w = weather.read(forecast((5, "rain", 1), (5, "rain", 1), (5, "rain", 0.5), (5, "cloudy", 0)), NOW)
        self.assertEqual(w["next"][0], "stops")
        self.assertIsNone(weather.read(forecast((5, "rain", 1), (5, "rain", 1), (5, "rain", 1)), NOW)["next"])

    def test_an_old_answer_is_an_error_not_yesterdays_weather(self):
        self.assertRaises(ValueError, weather.read, forecast((5, "rain", 1), start=-9), NOW)

    def test_words_and_icons(self):
        for code, want in {"clearsky_night": ("Clear", "weather-clear-night", None), "heavyrain": ("Heavy rain", "weather-showers", "rain"),
                           "lightsnowshowers_day": ("Light snow showers", "weather-snow", "snow"),
                           "lightssleetshowersandthunder_day": ("Light sleet showers and thunder", "weather-storm", "sleet"),
                           "": ("", "weather-overcast", None)}.items():
            self.assertEqual(weather.sky(code), want)

    def test_saying_it(self):
        w = {"where": "Whippany", "low": -1.6, "high": 5, "next": None}
        self.assertEqual(weather.small_print(w, True), "Whippany · 29° to 41° over the next day")
        self.assertEqual(weather.small_print({**w, "where": ""}, False), "-2° to 5° over the next day")
        self.assertEqual(weather.degrees(-0.3, False), "0°")

    def test_towns(self):
        got = weather.towns([{"lat": "40.8", "lon": "-74.4", "display_name": "07981, Hanover Township, NJ", "address": {
            "postcode": "07981", "town": "Hanover Township"}}, {"lat": "x"}, {"lat": "1", "lon": "2", "name": "Whippany", "address": {}}])
        self.assertEqual([t["name"] for t in got], ["Hanover Township", "Whippany"])

    def test_how_big_a_town_is(self):
        f = {"lat": "40.8", "lon": "-74.4", "name": "Whippany", "display_name": "Whippany, NJ"}
        box = lambda b: weather.towns([dict(f, boundingbox=b)])[0].get("box")  # noqa: E731
        self.assertEqual(box(["40.7", "40.9", "-74.5", "-74.3"]), (40.7, -74.5, 40.9, -74.3))  # south, west, north, east
        for junk in (None, [], ["1", "2"], ["a", "b", "c", "d"], 7):
            self.assertIsNone(box(junk))


class Asking(unittest.TestCase):
    def setUp(self):
        self.conf = {"home_weather": True}
        for obj, name, new in ((su, "conf_get", lambda k, v=None: self.conf.get(k, v)), (su, "conf_set", self.conf.__setitem__)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        weather._had.clear()
        self.addCleanup(weather._had.clear)
        self.asked = []

    def _answer(self, code=200):
        def opened(req, service, timeout=15):
            self.asked.append((req, service))
            h = Message()
            h["Last-Modified"] = "Wed, 23 Dec 2026 15:00:00 GMT"
            if code != 200:
                raise urllib.error.HTTPError(req.full_url, code, "", h, None)
            r = io.BytesIO(json.dumps(forecast(*[(5, "cloudy", 0)] * 6)).encode())
            r.headers = h
            return r
        return mock.patch.object(privacy, "urlopen", opened)

    def test_only_a_rough_spot_leaves_this_pc(self):
        weather.set_town({"name": "Whippany", "lat": 40.82828, "lon": -74.41237})
        self.assertEqual(self.conf["weather_place"], {"name": "Whippany", "lat": 40.8, "lon": -74.4})
        self.conf["weather_place"] = None
        with self._answer(), mock.patch.object(weather, "here", return_value={"name": "", "lat": 40.82828, "lon": -74.41237}):
            weather.get(NOW)
        self.assertTrue(self.asked[0][0].full_url.endswith("?lat=40.8&lon=-74.4"))
        self.assertEqual(self.asked[0][1], "weather")

    def test_it_doesnt_ask_again_too_soon(self):
        weather.set_town({"name": "x", "lat": 1, "lon": 2})
        with self._answer():
            weather.get(NOW)
            weather.get(NOW + 600)
            self.assertEqual(len(self.asked), 1)
            weather.set_town({"name": "y", "lat": 3, "lon": 4})
            weather.get(NOW + 601)
            self.assertEqual(len(self.asked), 2)
        with self._answer(304):
            weather.get(NOW + 2500)
        self.assertEqual(self.asked[2][0].get_header("If-modified-since"), "Wed, 23 Dec 2026 15:00:00 GMT")
        self.assertGreater(weather.due(), NOW + 2500)

    def test_never_means_never(self):
        weather.set_town({"name": "x", "lat": 1, "lon": 2})
        self.conf["net_mode"] = "off"
        self.assertRaises(privacy.Blocked, weather.get, NOW)
        self.assertRaises(privacy.Blocked, weather.find_town, "Whippany")

    def test_off_until_switched_on(self):
        self.conf.clear()
        self.assertFalse(weather.on())

    def test_no_idea_where(self):
        with mock.patch.object(weather, "here", return_value=None):
            self.assertRaises(weather.NoPlace, weather.get, NOW)

    def test_forget(self):
        weather.set_town({"name": "x", "lat": 1, "lon": 2})
        weather.forget()
        self.assertIsNone(weather.town())


if __name__ == "__main__":
    unittest.main()
