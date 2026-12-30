"""python3 -m unittest discover tests   (the TV tab: its buttons, the guide, and when it gives up. mpv is a pretend one, except in the last test)"""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import cairo  # noqa: E402
import test_home_window as T  # noqa: E402
import test_tv as V  # noqa: E402

import kodi  # noqa: E402
import mpvlib  # noqa: E402
import sysutil as su  # noqa: E402
import tube  # noqa: E402
import tv  # noqa: E402
import tvlook  # noqa: E402
import tvmine  # noqa: E402
import volume  # noqa: E402

if T.SCREEN:
    from gi.repository import Gdk, Gtk


class Fake:
    """mpv that says what you tell it to."""

    def __init__(self, _w, _h, _picture, told, **options):
        self.options = options
        self.told, self.asked, self.did, self.files, self.sounds, self.sub = told, 0, [], [], [], 1
        self.tracks, self.track, self.path, self.foreign, self.near = [], 1, "/m/a.mkv", False, []
        self.at, self.long, self.aspect = 0.0, 1300.0, 16 / 9
        self.own, self.bad_file = dict(options.get("own") or {}), "/m/no.srt"
        self.heard = dict(options.get("heard") or {})

    def play(self, path, at=0.0, secs=None):
        self.asked += 1
        self.at = 0.0
        (self.sounds if path.startswith("av://lavfi:aevalsrc") else self.files).append((path, at if secs is None else secs))  # (the click of the set isn't something you watch)
        return self.asked

    def seek(self, secs, rough=False):
        self.did.append(("seek", round(secs), rough))

    def do(self, *words):
        self.did.append(words)

    def put(self, name, value):
        self.did.append((name, value))

    def want_subs(self, on):
        self.did.append(("subs", on))
        self.foreign = False

    def want_audio(self, speak):
        self.did.append(("speak", speak))

    def hear(self, track):
        self.track = track
        return self.path

    def want_read(self, **read):
        self.did.append(("read", read))

    def reads(self):
        some = mpvlib.read_as(self.tracks, self.path, [*self.near, self.own.get(self.path, {}).get("pick")])
        return self.sub, some

    def show(self, pick):
        if pick == self.bad_file:
            return False
        self.own[self.path] = {**self.own.get(self.path, {}), "pick": pick}
        if isinstance(pick, str) and pick not in [t.get("external-filename") for t in self.tracks]:
            self.tracks.append({"type": "sub", "id": 9, "external": True, "external-filename": pick})
        return True

    def look_again(self, file):
        self.did.append(("look again", file))
        self.sub = 9
        return True

    _choice = threading.Lock()  # (and these are the real ones)
    _shown, by_hand, delay, _keep, to_hear, line_up, shift = (getattr(mpvlib.Player, k) for k in ("_shown", "by_hand", "delay", "_keep", "to_hear", "line_up", "shift"))

    def size(self, *size):
        self.did.append(("size", *size))

    def take(self, _into):
        return True

    def close(self, *_a):
        self.did.append("closed")


def tvset_tube():
    import tube
    return tube


def tvmenu_into():
    from pages import tvmenu
    return tvmenu.INTO


def tvsetup_light():
    from pages import tvlight
    return tvlight.Light


def soon(fn, secs=0.3):
    threading.Timer(secs, fn).start()


@unittest.skipUnless(T.SCREEN, "needs a screen")
class Set(V.Home):
    def setUp(self):
        super().setUp()
        from pages import tvset
        self.m, self.store, self.lib, self.bad = tvset, {"tv_taught": tvset.TEACH}, V.library(), set()
        self.win = types.SimpleNamespace(full=False, full_bar=mock.Mock(), bottom=mock.Mock(), toggle_full=lambda: setattr(self.win, "full", not self.win.full))
        app = types.SimpleNamespace(win=self.win, inhibit=lambda *_a: 7, uninhibit=mock.Mock(), nav=None)
        for obj, name, new in ((su, "conf_get", lambda k, d=None: self.store.get(k, d)), (su, "conf_set", self.store.__setitem__), (mpvlib, "Player", Fake),
                               (kodi, "read", lambda: self.lib), (tvset, "quiet_music", lambda: None), (tv, "ready", lambda x: x["id"] not in self.bad)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.p = tvset.TvPage(app)
        w = Gtk.Window(default_width=900, default_height=640)
        w.add(self.p.widget)
        w.show_all()
        self.addCleanup(w.destroy)
        self.p.shown()
        self.addCleanup(self.p.hidden)
        self.assertTrue(T.until(lambda: self.p.lib))

    def on(self):
        self.assertTrue(self.p.remote("open"))
        self.plays()
        return self.p.player

    def plays(self):
        """Until a file was asked for, and it plays."""
        p = self.p
        self.assertTrue(T.until(lambda: p._playing))
        p._heard("playing", p._playing)
        self.assertEqual(p.mode, "video")

    def test_what_goes_with_today(self):
        import tvtoday
        p, asked = self.p, []
        self.on()
        p.app.look_at_today = lambda now=False: asked.append(now)
        p.want_today("tv_news", True)
        p.want_today("tv_holidays", False)
        self.assertEqual((asked, self.store["tv_news"], self.store["tv_holidays"]), ([True], True, False))
        p.remote("guide")
        cell = p._cell()
        with mock.patch.object(tvtoday, "picked", lambda _day: {(cell[2]["kind"], cell[2]["id"]): ("For Christmas", 20)}), mock.patch.object(tvset_tube(), "guide", return_value=[]) as drawn:
            self.assertEqual(p._kind_of(p.n, cell), "For Christmas")
            p.compose()
            words = {c[5] for _n, _name, some in drawn.call_args[0][2] for c in some}
            self.assertIn("TODAY", words)
        p.compose()  # (and for real)
        p.remote("back")
        p.today_changed([(6, "The Sopranos · S6 E19", time.time() + 3600)], {})
        self.assertTrue(p.words.startswith("TODAY ON 6 AT"))

    # ------------------------------------------------------------ what you picked from a poster
    def pick(self, x, show=None, **more):
        """From a poster on Home."""
        self.went = []
        self.win.go = lambda pid: (self.went.append(pid), self.p.hidden())
        self.p.put_on(x, show, came="home", **more)
        self.plays()
        return self.p.player

    def test_a_movie_you_picked(self):
        import watched
        p, m = self.p, dict(self.lib["movies"][0], at=600.0, of=6000.0)
        self.store["tv_last"] = p.n = 5
        mpv = self.pick(m)
        self.assertEqual((p.n, p.chan, self.win.full, mpv.files[-1]), (tv.VIDEO, 5, True, (m["file"], 597.0)))  # a few seconds back
        self.assertIn("banner", p.until)
        with mock.patch.object(tvset_tube(), "banner") as drawn:
            p.compose()
        self.assertEqual(drawn.call_args[0][1], "VIDEO")
        p.compose()
        mpv.at, mpv.long = 700.0, 6000.0
        p._noted = -99
        p._second()
        self.assertEqual(watched.known()[m["file"]]["at"], 700)
        p.remote("back")
        self.assertTrue(p.words.startswith("PRESS") and p.words.endswith("TO STOP") and self.win.full)
        mpv.at = 720.0
        p.remote("back")
        self.assertEqual((self.went, p.on, self.win.full, p.n, self.store["tv_last"], watched.known()[m["file"]]["at"]), (["home"], False, False, 5, 5, 720))

    def test_from_your_movie_to_the_guide(self):
        p, m = self.p, self.lib["movies"][0]
        p.n = 5
        mpv = self.pick(m, over=True)
        mpv.at, mpv.long = 900.0, 6000.0
        p.remote("north")
        self.assertEqual(p.guide["rows"][p.guide["at"]][0], 5)  # the channel you were on last
        self.assertEqual(p._playing_now()[:3], ("NOW PLAYING", "VIDEO", m["title"]))
        p.compose()
        p.remote("open")  # that channel, although it's the one it would go on with
        self.plays()
        self.assertEqual((p.n, p.before, p.guide), (5, tv.VIDEO, None))
        self.assertIn("BACK TO YOUR MOVIE", p.words)
        p.remote("north", held=True)  # the last channel is your movie, where you left it
        self.plays()
        self.assertEqual((p.n, mpv.files[-1]), (tv.VIDEO, (m["file"], 900.0)))
        p.remote("up")
        self.assertEqual(p.n, 5)
        self.plays()
        p.remote("back")  # (a channel is like it always was)
        self.assertFalse(self.win.full)
        self.assertEqual(self.went, [])

    def test_an_episode_goes_on_with_the_next(self):
        import watched
        p, show = self.p, self.lib["shows"][0]
        a, b, c = show["episodes"][:3]
        mpv = self.pick(a, show)
        mpv.at, mpv.long = 1297.0, 1300.0
        p._second()
        mpv.at = mpv.long = 0.0  # (mpv forgets)
        p._heard("bad", p._playing)  # (a damaged end is an end too)
        self.plays()
        self.assertEqual((mpv.files[-1][0], p.tape.i, watched.known()[a["file"]]["at"]), (b["file"], 1, 1300))
        p.remote("r1")
        self.assertTrue(T.until(lambda: p.tape.i == 2))
        self.plays()
        self.assertEqual(mpv.files[-1][0], c["file"])

    def test_the_end_of_a_movie(self):
        p, m = self.p, self.lib["movies"][0]
        mpv = self.pick(m)
        mpv.at, mpv.long = 5990.0, 6000.0
        p._second()
        p._heard("over", p._playing)
        self.assertTrue(T.until(lambda: self.went))
        self.assertEqual((self.went, p.on), (["home"], False))
        self.store["watch_back"] = False  # you'd rather stay
        mpv = self.pick(m)
        mpv.at, mpv.long = 5990.0, 6000.0
        p._second()
        p._heard("over", p._playing)
        self.assertTrue(T.until(lambda: not p.on))
        self.assertEqual(self.went, [])

    def test_the_drive_goes_away_in_your_movie(self):
        import watched
        p, m = self.p, self.lib["movies"][0]
        mpv = self.pick(m)
        mpv.at, mpv.long = 1000.0, 6000.0
        p._second()
        p._note()
        self.bad.add(m["id"])
        p._heard("over", p._playing)  # mpv calls that the end
        self.assertTrue(T.until(lambda: p.mode == "blue"))
        self.assertEqual((self.went, watched.known()[m["file"]]["at"]), ([], 1000))
        self.bad.clear()
        p._again = 0
        p._second()
        self.plays()
        self.assertEqual(mpv.files[-1], (m["file"], 1000.0))
        p._heard("bad", p._playing)
        self.assertTrue(T.until(lambda: p.mode == "blue"))
        self.assertIn("Kodi", p.wrong)
        p.compose()

    def test_your_movie_without_any_channels(self):
        p, m = self.p, self.lib["movies"][0]
        with mock.patch.object(tv, "guide", return_value=[]):
            self.pick(m)
            p.remote("guide")
            self.assertEqual((p.guide, p.words), (None, "NO CHANNELS"))
            p.rechannel()
            self.assertEqual((p.n, p.mode), (tv.VIDEO, "video"))

    def test_a_channel_or_the_guide_from_a_poster(self):
        p = self.p
        p.put_channel(8)
        self.plays()
        self.assertEqual((p.n, self.win.full), (8, True))
        p.switch_off(quick=True)
        self.win.full = False
        p.come_for_guide()
        self.assertTrue(p.on and p.guide and not self.win.full)
        p.remote("down")
        p.remote("open")
        self.plays()
        self.assertEqual(p.n, 9)

    def test_on_and_off(self):
        p = self.p
        self.assertFalse(p.remote("up") or p.remote("back"))  # off: those are for getting around
        mpv = self.on()
        self.assertEqual((p.n, p._awake, len(mpv.files)), (4, 7, 1))
        self.assertEqual((mpv.options["ao"], mpv.options["audio_channels"], mpv.options["audio_format"]), ("pulse,", "stereo", "float"))  # see SOUND
        self.assertAlmostEqual(mpv.files[0][1], min(0.97, tv.far(tv.guide(self.lib)[0])), delta=0.01)  # (never right at the end)
        p.remote("back")
        self.assertTrue(p.on and p.words.startswith("PRESS"))
        p.remote("back")
        self.assertEqual((p.on, p._awake, self.store["tv_last"]), (False, 0, 4))
        self.assertTrue(T.until(lambda: "closed" in mpv.did))
        self.on()
        p.hidden()                                       # another tab: it goes off
        self.assertFalse(p.on)
        p.shown()

    def test_goodnight(self):
        p, mpv = self.p, self.on()
        self.win.full = True
        p.rearrange()
        self.assertTrue(p._form().bare)
        p.compose()
        p.remote("north")                                # with the guide open too
        p.remote("back", held=True)
        self.assertEqual((p.on, p.night, p._form().bare), (False, True, True))   # it goes off on the full screen, and stays black
        self.assertTrue(p._anim and p._ending)
        p.compose()
        self.assertEqual(mpv.sounds[-1][0], self.m.CLICK_OFF)
        self.assertNotIn("closed", mpv.did)              # (it still crackles)
        self.assertTrue(T.until(lambda: "closed" in mpv.did))
        p._anim = None
        p.compose()
        self.assertFalse(any(p.screen.get_data()[i] for i in range(0, 4000, 4)))
        self.assertTrue(p.remote("down"))                # anything: the room is back, and it's off
        self.assertEqual((p.on, p.night, p._form().bare), (False, False, False))
        self.assertFalse(p.remote("down"))
        self.on()
        p.remote("back", held=True)
        self.assertTrue(p.night and p.remote("open") and p.on)                    # and ✕ switches it on again
        self.plays()
        p.key(types.SimpleNamespace(state=0, keyval=Gdk.KEY_q))
        self.assertTrue(p.night)
        self.click(300, 200)
        self.assertEqual((p.on, p.night), (False, False))
        self.on()
        p.remote("back", held=True)
        p.hidden()
        self.assertFalse(p.night)
        p.shown()
        self.win.full = False
        self.on()
        p.remote("back", held=True)
        self.assertEqual((p.on, p.night), (False, False))

    def test_the_sleep_timer(self):
        p, mpv = self.p, self.on()
        p.sleep, p.sleep_at = 30, time.monotonic() + 90
        p._second()
        self.assertEqual(mpv.did[-1][0], "volume")
        self.assertAlmostEqual(mpv.did[-1][1], 30, delta=1)                       # half of 60 is left
        p.sleep_at = time.monotonic() + 40
        p._second()
        self.assertNotEqual(p.words, self.m.WARN)                                 # you said when, so it doesn't ask
        with mock.patch.object(tube, "sleepy") as said:
            p.compose()
        self.assertTrue(said.called)
        at = p.sleep_at
        p.remote("right")
        self.assertEqual((p.level, p.sleep_at), (64, at))                         # louder works, and it still goes off
        p.sleep = self.m.SLEEP[-1]
        p.sleepy()                                                                # no timer: all of the sound again
        self.assertEqual((p.sleep_at, mpv.did[-1]), (0, ("volume", 64)))
        p.sleep, p.sleep_at = 30, time.monotonic() - 1
        p._second()
        self.assertFalse(p.on)

    def test_the_light_it_gives(self):
        p = self.p
        self.on()
        p._form()
        self.assertTrue(p._shapes and p._lamp)
        data = p.video.get_data()
        data[:] = bytes((255, 0, 0, 0)) * (len(data) // 4)                        # all blue
        p.video.mark_dirty()
        p.lit = ((0, 0, 0),) * 2
        p._shine()
        first = p.lit[0][2]
        self.assertTrue(0 < first < 0.2)                                          # slowly
        for _ in range(60):
            p._shine()
        self.assertAlmostEqual(p.lit[1][2], 1, delta=0.01)
        self.assertLess(p.lit[1][0], 0.01)
        ends = []
        for i in range(240):                                                      # a scene that flashes 3 times a second
            data[:] = bytes((255 * (int(i * self.m.LAMP / 1000 * 6) % 2),) * 4) * (len(data) // 4)
            p._shine()
            ends.append(p.lit[0][0])
        self.assertLess(max(ends[120:]) - min(ends[120:]), 0.2)
        with mock.patch.object(self.m.ui, "calm", lambda: True):
            p._shine()
            self.assertAlmostEqual(p.lit[0][2], self.m.GLOW[2])                          # nothing moves
        self.assertIsNot(p._in_light(), p._set)
        p.switch_off()
        for _ in range(80):
            p._shine()
        self.assertEqual((p._lamp, max(map(max, p.lit))), (0, 0))
        p.want_light(False)
        self.on()
        self.assertEqual((p._form().lit, p._shapes, self.store["tv_light"]), (False, None, False))
        self.assertIs(p._in_light(), p._set)

    def test_what_the_set_sounds_like(self):
        p, mpv = self.p, self.on()
        self.assertEqual(mpv.sounds, [(self.m.CLICK_ON, 0.0)])
        self.assertNotIn("highpass", p._chain())
        p.want_speaker(True)
        self.assertEqual((mpv.did[-1], "highpass" in p._chain()), (("af", p._chain()), True))
        p.switch_off()
        self.store["tv_clicks"] = False
        mpv = self.on()
        self.assertEqual((mpv.sounds, mpv.files[0][0]), ([], self.m.NOISE))
        p.switch_off()
        self.assertTrue(T.until(lambda: "closed" in mpv.did))
        self.assertEqual(mpv.sounds, [])

    def test_other_rules_while_you_watch(self):
        p = self.p
        tvmine.save({"id": None, "name": "Mine", "rules": [["genre", "is", "comedy"]], "order": ""})
        self.on()
        p.tune(14)
        self.plays()
        was = tv.rules()
        self.assertFalse(p.rechannel(was))
        self.assertEqual(p.mode, "video")
        tvmine.save({"id": 14, "name": "Mine", "rules": [["genre", "is", "animation"]], "order": ""})
        p.rechannel(was)
        self.plays()
        self.assertIn(p.now[0][p.now[1]][3]["title"], ("Hill", "Toon"))

    def test_other_things_on_it_while_you_watch(self):
        """You took something else off: what you're watching goes on, and what's next is new. You took this off: something else starts."""
        p, mpv = self.p, self.on()
        self.plays()
        files, title = len(mpv.files), p.now[0][p.now[1]][3]["title"]
        other = ({"Hill", "Toon"} - {title}).pop()
        was = tv.rules()
        tv.change(4, "Cartoons", {"drop": [f"show:{other.lower()}"], "add": ["show:bench"]})
        p.rechannel(was)
        self.assertEqual((p.mode, len(mpv.files)), ("video", files))
        row, i = tv.Tuner(p.lib, 4)._newest(*p.now)
        self.assertEqual({r[3]["title"] for r in row[i:]} - {title, "Bench"}, set())
        was = tv.rules()
        tv.change(4, "Cartoons", {"fixed": True, "add": ["show:bench"]})
        p.rechannel(was)
        self.plays()
        self.assertEqual(p.now[0][p.now[1]][3]["title"], "Bench")

    def test_flipping(self):
        p, mpv = self.p, self.on()
        for _ in range(3):
            p.remote("up")
        self.assertEqual((p.n, p.mode, p.before), (9, "snow", 4))
        self.assertEqual([f for f, _at in mpv.files[1:]], [self.m.NOISE])  # one bit of hiss, and only the last one is looked up
        self.plays()
        self.assertEqual(len(mpv.files), 3)
        p.remote("north", held=True)
        self.plays()
        self.assertEqual((p.n, p.before), (4, 9))
        old = p._playing
        p.remote("down")
        p._heard("bad", old)                             # late news about the one you left
        self.assertEqual((p.mode, p._fails), ("snow", 0))
        self.plays()
        self.assertEqual(p.n, 11)

    def test_info_volume_and_from_the_start(self):
        p, mpv = self.p, self.on()
        p.remote("right")
        self.assertIn(("volume", 64), mpv.did)
        p.remote("info")
        self.assertIn("banner", p.until)
        p.compose()
        p.remote("info")
        self.assertNotIn("banner", p.until)
        p.remote("west", held=True)
        self.assertEqual(mpv.files[-1], (mpv.files[0][0], 0.0))

    def test_guide(self):
        p = self.p
        self.on()
        p.remote("north")
        self.assertEqual([r[0] for r in p.guide["rows"]], [4, 5, 8, 9, 11])
        p.compose()
        now, first = p._cell(), p.guide["first"]
        self.assertTrue(now[0] <= time.time() < now[1])
        p.remote("left")                                 # not before now
        self.assertEqual((p._cell(), p.guide["start"]), (now, first))
        was = now
        for _ in range(90):                              # one show at a time, and you always see the one you're on. Tomorrow's too
            p.remote("right")
            cell, start = p._cell(), p.guide["start"]
            self.assertTrue(cell[0] == was[1] or cell == was, (was, cell))
            self.assertTrue(start <= cell[0] < start + 3 * tube.HALF or cell == now)
            was = cell
        self.assertEqual(p._cell(), was)
        self.assertTrue(first + 24 * tube.HALF < was[0] < first + 28 * tube.HALF)
        p.compose()
        for _ in range(90):
            p.remote("left")
        self.assertEqual((p._cell(), p.guide["start"]), (now, first))  # and all the way back
        p.remote("down")
        p.remote("down")
        p.remote("open")
        self.assertEqual((p.guide, p.n), (None, 8))
        self.plays()
        p.remote("north")
        p.remote("back")
        self.assertTrue(p.on and not p.guide and "message" not in p.until)
        p.remote("north")
        p.remote("north")                                # the same button closes it
        self.assertIsNone(p.guide)

    def test_play_something_later_now(self):
        p, mpv = self.p, self.on()
        p.remote("north")
        p.remote("down")
        p.remote("right")
        p.remote("right")
        cell = p._cell()
        p.compose()
        self.assertIn("Play it now", p.hint(("✕", "○", "□", "△"), "OPTIONS"))
        p.remote("open")
        self.assertEqual((p.guide, p.n, p.before), (None, 5, 4))
        self.plays()
        self.assertEqual((mpv.files[-1], p.shifted), ((cell[2]["file"], 0.0), True))
        self.assertIn("banner", p.until)
        row, i = p.now
        p._heard("over", p._playing)                     # and then what comes after that
        self.plays()
        self.assertEqual(p.now[0][p.now[1]][0], row[i][1])
        p.remote("up")
        self.plays()
        self.assertFalse(p.shifted)                      # another channel is live again
        p.remote("north")
        p.remote("right")
        self.bad = {p._cell()[2]["id"]}                  # it's gone
        p.remote("open")
        self.assertTrue(T.until(lambda: p.mode == "blue"))
        self.assertIn("isn't there", p.wrong)
        p._again = 0
        p._second()                                      # and then it's what's on
        self.plays()
        self.assertFalse(p.shifted)

    def test_reminders(self):
        p, told = self.p, []
        self.on()
        p.app.notify = lambda *a, **k: told.append((a, k))
        p.remote("north")
        p.remote("west")                                 # that's on already
        self.assertEqual(p.marks, [])
        p.remote("down")
        p.remote("right")
        cell = p._cell()
        p.remote("west")
        self.assertEqual([(m["n"], m["at"]) for m in self.store["tv_reminders"]], [(5, cell[0])])
        p.compose()
        p.remote("west")
        self.assertEqual(self.store["tv_reminders"], [])
        p.remote("west")
        p._look_at_marks()
        self.assertEqual(len(p.marks), 1)                # not yet
        soon = lambda: p.marks[0].update(at=time.time() + 5, to=time.time() + 1300)  # noqa: E731
        with mock.patch.object(p, "_still", lambda _m: True):
            soon()
            p._look_at_marks()
            self.assertIsNone(p.offer)                   # not over the guide
            p.remote("back")
            p._look_at_marks()
            self.assertEqual((p.offer["n"], p.marks, self.store["tv_reminders"]), (5, [], []))
            p.compose()
            p.remote("right")                            # the rest of the buttons just work
            self.assertTrue(p.offer)
            p.remote("open")
            self.assertEqual((p.n, p.offer, p.paused), (5, None, False))
            self.plays()
            for close in (lambda: p.remote("back"), lambda: (p.until.pop("offer"), p.compose())):
                p.remind(4, cell)
                soon()
                p._look_at_marks()
                self.assertTrue(p.offer)
                close()
                self.assertEqual((p.offer, p.n, p.words.startswith("PRESS")), (None, 5, False))
            p.remind(5, cell)
            soon()
            p._look_at_marks()
            self.assertIsNone(p.offer)                   # you're there
            p.switch_off()
            p.remind(9, cell)
            p.renumbered({9: 4, 4: 9})                   # the channel moved
            soon()
            p._look_at_marks()
            self.assertEqual((told[-1][0][2].split(" of")[0], told[-1][1], p.n, self.store["tv_last"]), ("On channel 4", {"page": "tv"}, 4, 4))
            p.remind(5, cell)
            p.marks[0].update(at=time.time() - 4000, to=time.time() - 2000)
            p._look_at_marks()                           # your PC was asleep
        self.assertEqual((len(told), p.marks), (1, []))
        p.remind(5, cell)
        self.assertTrue(p._still(p.marks[0]))
        p.marks[0]["id"] = -1                            # something else is on there now
        self.assertFalse(p._still(p.marks[0]))

    def test_menu(self):
        p, mpv = self.p, self.on()
        rows = lambda: [r[0] for r in p.menu.rows]  # noqa: E731
        value = lambda k: next(r[2] for r in p.menu.rows if r[0] == k)  # noqa: E731
        go = lambda k: setattr(p.menu, "at", rows().index(k))  # noqa: E731
        top = ["subs", "picture", "sound", "sleep", "over", "channels", "set", "setup"]
        inside = lambda k: [w for w in rows() if p.menu.level.get(w, 1)] if p.menu.where == k else None  # noqa: E731
        p.remote("west")
        self.assertEqual((rows(), value("subs"), value("picture"), value("sound")), (top, "On", "Standard", "Normal"))
        p.compose()
        p.remote("left")                                 # from outside
        self.assertEqual((p.cc, value("subs"), rows(), "message" in p.until), (False, "Off", top, False))
        p.remote("open")
        self.assertEqual((inside("subs"), p.menu.at), (["tv_sub_size", "tv_sub_look", "more"], 0))  # off: that's what you came for
        self.assertEqual(rows()[4:], top[1:])            # and the rest is still there, under it
        p.remote("left")
        p.remote("back")
        self.assertEqual((rows(), p.menu.at), (top, 0))
        p.remote("open")
        self.assertEqual((rows()[:3], p.menu.rows[p.menu.at][0]), (["subs", "timing", "line"], "timing"))
        p.remote("up")
        p.remote("open")                                 # the heading folds it too
        self.assertEqual((rows(), p.menu.at, p.menu.where), (top, 0, ""))
        p.remote("open")
        p.compose()
        p.remote("left")
        p.remote("left")
        self.assertEqual((value("timing"), self.store["tv_subs"]["/m/a.mkv"]["shift"], p.level), ("0.2 s sooner", -0.2, 60))  # (not the volume)
        for _ in range(3):                               # and back past where they were, without 0.30000000000000004
            p.remote("right")
        self.assertEqual((value("timing"), mpv.own["/m/a.mkv"]["shift"]), ("0.1 s later", 0.1))
        mpv.tracks = [{"type": "audio", "id": 1, "lang": "spa"}, {"type": "audio", "id": 2, "lang": "eng"}, {"type": "sub", "id": 1, "lang": "eng"},
                      {"type": "sub", "id": 2, "lang": "eng", "title": "SDH"}]
        self.win.full = True
        p._second()
        self.assertEqual(inside("subs"), ["timing", "line", "pick", "tv_sub_size", "tv_sub_look", "more"])
        self.assertEqual(p.menu.rows[p.menu.at][0], "timing")  # you stay where you were
        go("pick")
        p.remote("right")
        p.remote("right")                                # before the first one is there
        self.assertIn("SDH", value("pick"))
        self.assertTrue(T.until(lambda: p.menu._going is None and self.store["tv_subs"]["/m/a.mkv"].get("pick") == 2))
        p.remote("right")
        self.assertEqual(value("pick"), "Automatic")
        go("tv_sub_size")
        p.remote("right")
        self.assertEqual((self.store["tv_sub_size"], value("tv_sub_size"), ("sub-font-size", 54) in mpv.did), ("large", "Large", True))
        p.remote("r1")                                   # the next category
        p.remote("r1")
        go("track")
        p.remote("right")
        self.assertEqual((mpv.track, value("track")), (2, "English"))
        p.remote("l1")
        go("shape")
        p.remote("right")
        self.assertEqual((self.store["tv_fit"], value("shape")), ("zoom", "Zoomed in"))
        p.compose()
        p.remote("back")
        go("sleep")
        p.remote("right")
        p.remote("right")
        p.remote("left")
        self.assertEqual((p.sleep, value("sleep")), (30, "30 minutes"))
        p.compose()
        self.win.full = False
        go("over")
        p.remote("right")                                # nothing to change there
        self.assertTrue(p.menu)
        p.remote("open")
        self.assertEqual((p.menu, mpv.files[-1][1], p.shifted), (None, 0.0, True))
        self.plays()
        p.remote("west")
        p.compose()
        p.remote("north")                                # to the guide, and that's over it
        self.assertTrue(p.guide and p.menu is None)
        p.remote("menu")
        self.assertTrue(p.menu and p.guide is None)
        p.remote("west")
        self.assertIsNone(p.menu)
        p.remote("west")
        p.remote("back")
        self.assertTrue(p.menu is None and p.on)
        self.win.full = True
        p.remote("back")                                 # one too many: that isn't "leave the full screen"
        self.assertTrue(self.win.full)
        p._closed -= 1
        p.remote("back")
        self.assertFalse(self.win.full)
        p.remote("west")
        p.remote("open")
        p.remote("west")                                 # from inside too
        self.assertIsNone(p.menu)
        p.remote("west")
        p.pressed -= 100
        p._second()
        self.assertIsNone(p.menu)
        p.remote("west")
        p.tune(5)                                        # nothing plays yet
        p.menu.fill()
        p.compose()
        self.assertEqual(rows(), [k for k in top if k != "over"])

    def test_the_mouse_on_the_screen(self):
        p = self.p
        self.on()
        def click(x, y, kind=Gdk.EventType.BUTTON_PRESS):
            a, b, w, h = p._form().tube
            p._click(None, types.SimpleNamespace(x=a + x * w / p.w, y=b + y * h / tube.H, type=kind, button=1))
        def on(what):
            p.compose()
            x, y, w, h = next(r for r, k in p._spots if k == what)
            click(x + w / 2, y + h / 2)
        def button(what):
            x, y, w, h = p._form().keys[what]
            p._click(None, types.SimpleNamespace(x=x + w / 2, y=y + h / 2, type=Gdk.EventType.BUTTON_PRESS, button=1))
        button("guide")
        later = p.guide["rows"][1][2][-1]
        on((1, later[0]))
        self.assertEqual((p.guide["at"], p._cell(), p.n), (1, later, 4))
        on((1, later[0]))                                # and once more
        self.assertEqual((p.guide, p.n), (None, 5))
        self.plays()
        button("guide")
        on((0, None))
        on((0, None))
        self.assertEqual(p.n, 4)
        self.plays()
        button("guide")
        p._wheel(None, types.SimpleNamespace(direction=Gdk.ScrollDirection.DOWN))
        self.assertEqual((p.guide["at"], p.level), (1, 60))
        button("guide")
        self.assertIsNone(p.guide)
        button("menu")
        button("menu")
        self.assertIsNone(p.menu)
        button("menu")
        on((0, 1))
        self.assertFalse(p.cc)
        on((0, -1))
        self.assertTrue(p.cc)
        on((1, 0))
        self.assertEqual(p.menu.where, "picture")
        on((2, 1))                                       # the second half of a double click
        self.assertEqual((p.menu.bar, "tv_picture" in self.store), (False, False))
        p.menu._opened -= 1
        on((2, 1))
        self.assertEqual((p.menu.bar, p.menu.rows[2][2]), (True, "+1"))
        on((2, 1))
        on((2, -1))
        self.assertEqual(p.menu.rows[2][2], "+1")
        click(300, 50)                                   # next to the bar: the menu again
        self.assertTrue(p.menu and not p.menu.bar)
        button("menu")
        button("menu")
        click(p.w - 5, tube.H - 5)                       # next to it
        self.assertTrue(p.menu is None and p.on and not self.win.full)

    def test_sharper_on_a_big_set(self):
        p = self.p
        self.on()
        self.assertEqual(p.sharp, 1)
        with mock.patch.object(self.m, "BIG", 100):
            p._shape = None
            p._form()
            self.assertEqual((p.w, p.sharp, p.compose().get_width()), (640, 1.5, 960))
            self.store["tv_fit"] = "zoom"                # that's only for a full screen
            p._fit()
            self.assertIn(("panscan", 0), p.player.did[-2:])

    # ------------------------------------------------------------ 3.74.0: how it looks and sounds
    def go(self, where, which):
        """The menu, in that category, on that row."""
        self.p.open_menu(where)
        self.p.menu.at = [r[0] for r in self.p.menu.rows].index(which)

    def shows(self, which):
        return next(r[2] for r in self.p.menu.rows if r[0] == which)

    def test_the_picture(self):
        p, mpv = self.p, self.on()
        self.assertNotIn("vf", [x[0] for x in mpv.did])  # nothing to do is nothing in between
        p.remote("west")
        p.remote("down")
        p.remote("right")
        self.assertEqual((self.shows("picture"), mpv.did[-1]), ("Movie", ("vf", tvlook.picture_chain(4))))
        p.remote("open")
        self.assertEqual((p.menu.where, p.menu.rows[p.menu.at][0]), ("picture", "bright"))
        p.remote("right")
        self.assertTrue(p.menu.bar and ("sub-pos", self.m.LIFT) in mpv.did)  # only the slider, and the subtitles make room
        p.compose()
        for _ in range(15):
            p.remote("right")
        self.assertEqual(self.shows("bright"), "+10")    # and that's the end
        p.remote("up")                                   # past the rest, to the last slider
        self.assertEqual((p.menu.rows[p.menu.at][0], p.menu.bar), ("warm", True))
        p.remote("left")
        p.remote("back")
        self.assertEqual((p.menu.bar, p.menu.where, mpv.did[-1]), (False, "picture", ("sub-pos", 100)))
        self.assertEqual(self.store["tv_picture"], {"all": {"look": "movie", "by": {"movie": {"bright": 10, "warm": -1}}}})
        p.remote("back")
        self.assertEqual(self.shows("picture"), "Movie, adjusted")
        p.remote("right")                                # another look has its own
        self.assertEqual((self.shows("picture"), tvlook.moved(4)["bright"]), ("Cartoon", 0))
        p.remote("left")
        self.assertEqual(self.shows("picture"), "Movie, adjusted")
        # one channel only, and it moves along with it
        self.go("picture", "whose")
        p.remote("right")
        self.go("picture", "picture")
        p.remote("right")
        self.assertEqual((tvlook.look(4), tvlook.look(5), tvlook.own(4), tvlook.own(5)), ("cartoon", "movie", True, False))
        p.remote("west")
        here = mpv.did[-1]
        p.remote("up")
        self.plays()
        self.assertEqual(p.n, 5)
        self.assertIn(("vf", tvlook.picture_chain(5)), mpv.did[mpv.did.index(here):])
        with mock.patch.object(tv, "ours", lambda n: {5: 4, 4: 5}.get(n, n)):
            self.assertEqual((tvlook.look(5), tvlook.look(4)), ("cartoon", "movie"))
        self.go("picture", "normal")
        p.remote("open")
        self.assertTrue(p.menu)                          # you want to see that
        self.assertEqual((tvlook.called(5), tvlook.called(4)), ("Movie", "Cartoon"))
        p.n = 4
        self.go("picture", "whose")
        p.remote("left")
        self.assertEqual((tvlook.own(4), tvlook.called(4)), (False, "Movie"))
        p.switch_off()
        self.assertIn(("vf", tvlook.picture_chain(4)), self.on().did)  # and the next time

    def test_the_sound(self):
        p, mpv = self.p, self.on()
        p.remote("west")
        p.remote("down")
        p.remote("down")
        p.remote("right")
        self.assertEqual((self.shows("sound"), mpv.did[-1], "equalizer=f=2500" in p._chain()), ("Clear voices", ("af", p._chain()), True))
        n = len(mpv.did)
        self.go("sound", "bass")
        for _ in range(6):
            p.remote("right")
        self.assertEqual((self.shows("bass"), mpv.did[n:]), ("+4", []))  # not six times: the sound stops for a moment each time
        self.assertTrue(T.until(lambda: mpv.did[n:] == [("af", p._chain())]))
        self.assertTrue("bass=g=6:" in p._chain() and tvlook.LIMIT in p._chain())
        p.remote("right")
        p._snow()                                        # the next channel already: the hiss stays as it is
        n = len(mpv.did)
        T.until(lambda: not p._resting)
        self.assertNotIn("af", [x[0] for x in mpv.did[n:]])
        p.remote("left")
        p.switch_off()
        self.assertEqual(p._resting, 0)

    def test_lips(self):
        p, out = self.p, [("bluez_output.x", "Accentum")]
        with mock.patch.object(volume, "goes_to", lambda: out[0]):
            mpv = self.on()
            self.go("sound", "late")
            self.assertTrue(T.until(lambda: p.sink))
            for _ in range(3):
                p.remote("left")
            self.assertEqual((self.shows("late"), mpv.did[-1], self.store["tv_lips"]), ("0.15 s sooner", ("audio-delay", -0.15), {"bluez_output.x": -150}))
            p.compose()
            out[0] = ("alsa_output.tv", "TV")            # another one isn't late
            p._looked -= 10
            p._second()
            self.assertTrue(T.until(lambda: mpv.did[-1] == ("audio-delay", 0)))
            self.assertEqual(self.shows("late"), "As it is")
            p._second()
            out[0] = ("bluez_output.x", "Accentum")
            p._looked -= 10
            p._second()
            self.assertTrue(T.until(lambda: mpv.did[-1] == ("audio-delay", -0.15)))
            for _ in range(3):
                p.remote("right")
            self.assertEqual(self.store["tv_lips"], {})

    def test_the_light_behind_the_screen(self):
        from pages import display, tvlight
        p, light, slow = self.p, [80], threading.Event()
        slow.set()

        def to(pct):
            slow.wait(3)
            light[0] = pct
            return True
        for obj, name, new in ((display, "backlight", lambda: ("x", light[0], 100)), (display, "set_backlight_pct", to), (tvlight.Light, "there", staticmethod(lambda _w: True))):
            m = mock.patch.object(obj, name, new)
            m.start()
            self.addCleanup(m.stop)
        self.on()
        self.go("picture", "glow")
        self.assertEqual(self.shows("glow"), "80%")
        for _ in range(20):
            p.remote("left")
        self.assertEqual((self.shows("glow"), p.menu.bar), ("10%", True))  # never so dark that you can't find the menu
        p.compose()
        self.assertTrue(T.until(lambda: light[0] == 10 and not p.glow._send.busy))
        self.win.full = True
        p.switch_off()
        self.assertEqual((p.night, light[0]), (True, 10))                 # it doesn't light up your bedroom
        p.wake()
        self.assertTrue(T.until(lambda: light[0] == 80 and self.store["tv_glow_was"] is None))
        self.on()
        self.assertTrue(T.until(lambda: light[0] == 10 and not p.glow._send.busy))
        light[0] = 50                                    # you used the keys on your keyboard: that stays
        p.hidden()
        self.assertEqual((light[0], self.store["tv_glow_was"]), (50, None))
        p.shown()
        self.on()
        self.assertTrue(T.until(lambda: light[0] == 10 and not p.glow._send.busy))
        tvlight.Light().back()                           # it crashed, and this is the next start
        self.assertTrue(T.until(lambda: light[0] == 50 and self.store["tv_glow_was"] is None))
        p.glow.on()
        slow.clear()                                     # quitting right after you moved it, on a slow PC
        soon(slow.set)
        p.glow.quit()
        self.assertTrue(T.until(lambda: light[0] == 50 and self.store["tv_glow_was"] is None))
        self.go("picture", "normal")
        p.remote("open")
        self.assertIsNone(self.store["tv_glow"])

    def test_no_light_to_change(self):
        self.on()
        self.p.open_menu("picture")
        self.assertNotIn("glow", [r[0] for r in self.p.menu.rows])  # a screen on a cable, or a PC without one
        self.p.glow.back()
        self.assertNotIn("tv_glow_was", self.store)

    def test_a_row_that_goes_away(self):
        p, mpv = self.p, self.on()
        mpv.tracks = [{"type": "audio", "id": 1, "lang": "spa"}, {"type": "audio", "id": 2, "lang": "eng"}]
        self.go("sound", "track")
        mpv.tracks = []                                  # the next episode has one
        p._second()
        before = dict(self.store)
        p.remote("right")                                # you were still holding it
        p.remote("open")
        self.assertEqual({k: v for k, v in self.store.items() if before.get(k) != v}, {})
        p.remote("up")
        p.remote("right")
        self.assertNotEqual(self.store, before)

    def test_every_row(self):
        """Each of them changes something and back, draws, says what it does, and has a name."""
        from pages import tvmenu
        p, mpv = self.p, self.on()
        mpv.tracks = [{"type": "audio", "id": 1, "lang": "spa"}, {"type": "audio", "id": 2, "lang": "eng"}, {"type": "sub", "id": 1, "lang": "eng"}, {"type": "sub", "id": 2, "lang": "eng", "title": "SDH"}]
        self.win.full = True
        with mock.patch.object(tvsetup_light(), "there", staticmethod(lambda _w: True)), mock.patch.object(p.glow, "_send"), mock.patch("pages.tvlight.now", lambda: 60):
            for where in tvmenu_into():
                p.open_menu(where)
                deep = [None, *(r[0] for r in p.menu.rows if r[0] in tvmenu.DEEP)]
                rows = []
                for d in deep:
                    p.open_menu(where)
                    if d:
                        p.menu._into_deep(d)
                    all_ = [r[0] for r in p.menu.rows]
                    self.assertEqual(len(set(all_)), len(all_))
                    rows += [(d, k) for k in all_ if p.menu.level.get(k, 1) == (2 if d else 1) or not d and k == where]
                for d, which in rows:
                    p.open_menu(where)
                    if d:
                        p.menu._into_deep(d)
                    p.menu.at = [r[0] for r in p.menu.rows].index(which)
                    p.menu.fill()
                    p.compose()
                    self.assertTrue(p.menu.top <= p.menu.at < p.menu.top + tube.SEEN)
                    if which in tvmenu.DOES or which in tvmenu.DEEP or self.shows(which) is None or which.startswith("at:"):
                        continue
                    was = self.shows(which)
                    p.remote("right")
                    T.until(lambda: not p.menu._going)
                    self.assertNotEqual(self.shows(which), was, which)
                    p.compose()
                    self.assertTrue(p.hint(("X", "O", "S", "T"), "Options"))
                    p.remote("left")
                    T.until(lambda: not p.menu._going)
                    self.assertEqual(self.shows(which), was, which)

    def test_folding(self):
        p = self.p
        self.on()
        on = lambda: p.menu.rows[p.menu.at][0]  # noqa: E731
        p.remote("west")
        for key, where in (("r1", "subs"), ("r1", "picture"), ("l1", "subs"), ("l1", "set"), ("l1", "channels")):  # one at a time
            p.remote(key)
            self.assertEqual((p.menu.where, sum(p.menu.level.get(r[0], 1) == 0 for r in p.menu.rows)), (where, 8))
        p.menu.at = [r[0] for r in p.menu.rows].index("lineup")
        p.remote("open")
        self.assertEqual((p.menu.deep, on(), len(p.menu.rows) > tube.SEEN), ("lineup", "at:4", True))
        for _ in range(2 * len(p.menu.rows)):            # all the way round: you always see where you are
            p.remote("down")
            self.assertTrue(p.menu.top <= p.menu.at < p.menu.top + tube.SEEN)
            p.compose()
            self.assertIn((p.menu.at, 0), [(row, 0) for _spot, (row, _way) in p._spots])
        p.menu.at = [r[0] for r in p.menu.rows].index("at:9")
        p.remote("back")                                 # one list at a time
        self.assertEqual((p.menu.deep, p.menu.where, on()), ("", "channels", "lineup"))
        p.remote("back")
        self.assertEqual((p.menu.where, on()), ("", "channels"))
        p.remote("back")
        self.assertIsNone(p.menu)

    def test_channels_in_the_menu(self):
        from pages import tvmenu
        p, mpv = self.p, self.on()
        def deep(which, row):
            p.open_menu("channels")
            p.menu._into_deep(which)
            p.menu.at = [r[0] for r in p.menu.rows].index(row)
        deep("lineup", "at:4")
        p.remote("left")                                 # it's the first one already
        self.assertEqual((p.n, self.shows("at:4")), (4, "Channel 4"))
        files = len(mpv.files)
        p.remote("right")
        self.assertEqual((p.n, self.shows("at:4"), self.shows("at:5"), p.menu.rows[p.menu.at][0]), (5, "Channel 5", "Channel 4", "at:4"))
        p.remote("left")
        p.remote("west")
        self.assertEqual((p.n, len(mpv.files)), (4, files))  # what's on goes on
        deep("which", "own:4")
        p.remote("right")
        self.assertEqual((self.shows("own:4"), p.n, len(mpv.files)), ("Off", 4, files))  # not while you're choosing
        p.remote("west")
        self.plays()
        self.assertEqual((p.menu, p.n), (None, 5))
        deep("which", "show:mob")
        with mock.patch.object(tv, "SHOW", ()):
            p.remote("right")
        self.assertIn("numbers are taken", p.menu._under(""))
        p.compose()
        p.open_menu("channels")                          # what goes online says so first
        for which in ("live", "news"):
            p.menu.at = [r[0] for r in p.menu.rows].index(which)
            self.assertEqual((self.shows(which), p.menu._under("x")), ("Off", tvmenu.HELP[which]))
        p.open_menu("subs")
        p.menu._into_deep("more")
        p.menu.at = [r[0] for r in p.menu.rows].index("get")
        self.assertIn("Gestdown", p.menu._under(""))

    def test_mixing_in_new_titles(self):
        """The same switch in the TV's own menu and in TV setup, off until you want it."""
        from pages import tvmenu, tvsetup
        p = self.p
        self.on()
        p.open_menu("channels")
        p.menu.at = [r[0] for r in p.menu.rows].index("mix")
        self.assertEqual((self.shows("mix"), tv.mixing(), p.menu._under("x")), ("Off", False, tvmenu.HELP["mix"]))
        p.remote("right")
        self.assertEqual((self.shows("mix"), tv.mixing()), ("On", True))
        s = tvsetup.TvSetup(None, p, "channels")
        self.addCleanup(s.d.destroy)
        self.assertTrue(s.mix.get_active() and s.order.get_children())  # (it's still there once the channels are)
        s.mix.set_active(False)
        self.assertFalse(tv.mixing())

    def test_looking_for_changes(self):
        """In the TV's own menu, which stays open and says how it goes, and in TV setup, which has what's new in its lists then."""
        from pages import tvsetup
        p = self.p
        self.on()
        def ask():
            p.open_menu("channels")
            p.menu.at = [r[0] for r in p.menu.rows].index("scan")
            p.remote("open")
            self.assertEqual((p.menu.where, p.menu.rows[p.menu.at][0]), ("channels", "scan"))
            p.compose()
            return p.menu._under("")
        self.assertIn("just started", ask())             # (before there's anybody to ask)
        k = types.SimpleNamespace(at_it=False, said="Up to date, 3:42 PM. Nothing new.", asked=0, looking=lambda: k.at_it, status=lambda: "Looking…" if k.at_it else k.said)
        k.look = lambda: (setattr(k, "at_it", True), setattr(k, "asked", k.asked + 1))
        p.app.keeper = k
        with mock.patch.object(self.m, "SCAN", 20):
            self.assertEqual((ask(), ask(), k.asked), ("Looking…", "Looking…", 2))
            k.at_it = False
            self.assertTrue(T.until(lambda: not p._scan))
            self.assertEqual(p.menu._under(""), k.said)
            k.at_it = True                               # by itself, just when you open it
            s = tvsetup.TvSetup(None, p, "channels")
            self.addCleanup(s.d.destroy)
            self.assertEqual(s.scanned.get_text(), "Looking…")
            k.at_it = False
            self.assertTrue(T.until(lambda: s.scanned.get_text() == k.said))
            s.scan.clicked()
            self.assertEqual((k.asked, s.scanned.get_text()), (3, "Looking at your drive…"))
            self.assertNotIn(("show", "newbie"), s.rows)
            self.lib = V.library()
            self.lib["shows"].append(V.show(6, "Newbie", "comedy", 9))
            k.at_it, k.said = False, "Kodi is open"
            self.assertTrue(T.until(lambda: ("show", "newbie") in s.rows))
            self.assertEqual(s.scanned.get_text(), "Kodi is open")

    def test_its_buttons(self):
        """All of them, at the bottom, and grey if they do nothing there."""
        p = self.p
        self.on()
        p.remote("west")
        self.assertEqual(p.menu._keys(), [("▲ ▼", "CHOOSE"), ("◀ ▶", "CHANGE"), ("Enter", "OPEN"), ("Esc", "CLOSE"), ("PgDn", "NEXT LIST"), ("O", "CLOSE")])
        p.remote("open")
        p.menu.at = 0
        self.assertEqual(p.menu._keys()[2:4], [("Enter", "FOLD"), ("Esc", "FOLD")])
        p.menu.at = [r[0] for r in p.menu.rows].index("over")
        self.assertEqual(p.menu._keys()[1:3], [("◀ ▶", None), ("Enter", "DO IT")])
        p.app.nav = types.SimpleNamespace(on=True, pad=types.SimpleNamespace(labels=lambda: ("✕", "○", "□", "△")))
        self.assertEqual([b for b, _does in p.menu._keys()], ["▲ ▼", "◀ ▶", "✕", "○", "L1 R1", "□"])
        p.app.nav = None
        self.assertTrue(p.key(types.SimpleNamespace(state=0, keyval=Gdk.KEY_Page_Down)))
        self.assertEqual(p.menu.where, "picture")

    def test_looks_in_tv_setup(self):
        from pages import tvsetup
        p, mpv = self.p, self.on()
        with mock.patch.object(volume, "goes_to", lambda: ("", "")):
            s = tvsetup.TvSetup(None, p, "picture")
        self.addCleanup(s.d.destroy)
        s.slides["color"].set_value(4)
        self.assertEqual((self.store["tv_picture"], mpv.did[-1]), ({"all": {"look": "", "by": {"": {"color": 4}}}}, ("vf", tvlook.picture_chain(4))))
        s.look.set_active_id("worn")
        self.assertEqual((s.slides["color"].get_value(), tvlook.moved(4)["color"]), (0, 0))  # its own ones, and nothing got copied
        s.look.set_active_id(tvsetup.AS_IS)
        self.assertEqual((s.slides["color"].get_value(), self.store["tv_picture"]["all"]), (4, {"look": "", "by": {"": {"color": 4}}}))
        s.normal.clicked()
        self.assertEqual((s.slides["color"].get_value(), mpv.did[-1]), (0, ("vf", "")))
        s.only.set_active(True)
        self.assertTrue(tvlook.own(4))
        s.voices.set_active_id("night")
        self.assertIn("acompressor", mpv.did[-1][1])
        s._on_the_tv()
        self.assertTrue(T.until(lambda: p.menu and p.menu.where == "sound"))

    # ------------------------------------------------------------ 3.62.1
    def click(self, x, y, twice=False):
        """The mouse, on the picture (640 by 480). twice: a double click, the way GTK tells it."""
        p = self.p
        a, b, w, h = p._form().tube
        for kind in [Gdk.EventType.BUTTON_PRESS] + [Gdk.EventType.BUTTON_PRESS, Gdk.EventType._2BUTTON_PRESS] * twice:
            p._click(None, types.SimpleNamespace(x=a + x * w / p.w, y=b + y * h / tube.H, type=kind, button=1))

    def click_on(self, what, **more):
        self.p.compose()
        x, y, w, h = next(r for r, k in self.p._spots if k == what)
        self.click(x + w / 2, y + h / 2, **more)

    def test_a_reminder_with_the_mouse(self):
        p = self.p
        self.on()
        def offered():
            p._offer({"n": 5, "at": time.time() - 1, "to": time.time() + 999, "id": 1, "title": "Bench", "about": ""})
        offered()
        self.click_on("back")
        self.assertEqual((p.offer, p.n), (None, 4))
        offered()
        p.compose()
        self.click(p.w - 8, tube.H - 8)                  # next to it
        self.assertTrue(p.offer)
        self.click_on("open")
        self.assertEqual((p.offer, p.n), (None, 5))

    def test_a_reminder_that_is_a_bit_early(self):
        p, mpv = self.p, self.on()
        ch = next(c for c in tv.guide(self.lib) if c["id"] == 5)
        a, b, x, show = ch["row"][ch["i"] + 1]
        p._offer({"n": 5, "at": a, "to": b, "id": x["id"], "title": show["title"], "about": ""})
        p.remote("open")
        self.plays()
        self.assertEqual((mpv.files[-1], p.n, p.before), ((x["file"], 0.0), 5, 4))  # not the end of what's before it

    def test_two_quick_clicks(self):
        p = self.p
        self.on()
        p.remote("north")
        self.click_on((1, p.guide["rows"][1][2][-1][0]), twice=True)
        self.assertEqual((p.guide, p.n, self.win.full), (None, 5, False))
        self.plays()
        p.remote("west")
        p.compose()
        self.click_on(([r[0] for r in p.menu.rows].index("over"), 0), twice=True)
        self.assertEqual((p.menu, self.win.full), (None, False))
        self.plays()
        self.click(300, 200)
        self.click(300, 200, twice=True)                 # and on the picture it's still the full screen
        self.assertTrue(self.win.full)

    def test_subtitles_on_without_a_signal(self):
        p = self.p
        self.store["tv_sub_get"], p.cc = True, False
        self.on().sub = None
        p._nothing("Nothing here.")
        p.remote("west")
        p.remote("right")
        self.assertEqual((p.cc, p.menu.rows[0][2], p._hunter), (True, "On", 0))

    def test_why_there_is_nothing_stays(self):
        p = self.p
        with mock.patch.object(tv, "guide", lambda *_a, **_k: []):
            p.remote("open")
            why = p.wrong
            self.assertIn("no channels yet", why)
            p._again = 0
            p._second()
            T.until(lambda: p.wrong != why, 1)
            self.assertEqual((p.mode, p.wrong), ("blue", why))
        p._again = 0
        p._second()                                      # and once there are some
        self.plays()
        self.assertEqual(p.n, 4)

    def test_on_before_the_library_is_there(self):
        p, wait = self.p, threading.Event()
        p.lib = None
        with mock.patch.object(kodi, "read", lambda: (wait.wait(5), self.lib)[1]):
            p._read()
            p.remote("open")
            self.assertEqual((p.mode, p.wrong), ("snow", ""))  # static, and not "no channels"
            p.compose()
            wait.set()
            self.plays()
        self.assertEqual(p.n, 4)
        p.switch_off()
        p.lib = None
        with mock.patch.object(kodi, "read", lambda: 1 / 0):
            p._read()
            p.remote("open")
            self.assertTrue(T.until(lambda: p.mode == "blue"))

    def test_still_watching_over_the_guide(self):
        p = self.p
        self.on()
        def last_minute():
            p.pressed = time.monotonic() - tv.AWAKE + 30
            p.menu and setattr(p.menu, "at", 0)
            p._second()
        for open_ in ("north", "west"):
            p.remote(open_)
            last_minute()
            with mock.patch.object(tube, "message") as said:
                p.compose()
            self.assertEqual(said.call_args[0][1], self.m.WARN)
            p.remote("down")
            self.assertEqual((p.words, p.pressed > time.monotonic() - 5), ("", True))
            p.remote("back")
        level, cc = p.level, p.cc
        x, y, w, h = p._form().keys["louder"]
        for press in (lambda: p.key(types.SimpleNamespace(state=0, keyval=Gdk.KEY_c)), lambda: self.click(300, 200),
                      lambda: p._click(None, types.SimpleNamespace(x=x + w / 2, y=y + h / 2, type=Gdk.EventType.BUTTON_PRESS, button=1)),
                      lambda: p._wheel(None, types.SimpleNamespace(direction=Gdk.ScrollDirection.UP))):
            last_minute()
            press()
            self.assertEqual((p.words, p.level, p.cc), ("", level, cc))

    def test_back_to_what_is_on(self):
        p, mpv = self.p, self.on()
        live = p.now[0][p.now[1]][2]
        p.pause()
        p.remote("north")
        p.remote("open")                                 # you're on it: only the guide closes, and you don't lose your place
        self.assertEqual((p.guide, p.paused, len(mpv.files)), (None, True, 1))
        p.remote("north")
        p.remote("right")
        p.remote("right")
        p.remote("open")
        self.plays()
        self.assertIsNot(p.now[0][p.now[1]][2], live)
        p.remote("north")
        p.remote("open")
        self.plays()
        self.assertEqual((p.now[0][p.now[1]][2]["id"], p.shifted), (live["id"], False))

    def test_the_guide_says_what_it_is_about(self):
        p = self.p
        self.on()
        def more():
            with mock.patch.object(tube, "guide", return_value=[]) as drawn:
                p.compose()
            return drawn.call_args[0][12], drawn.call_args[0][2]
        p.remote("north")
        self.assertIsNone(more()[0])                      # nothing in the whole library: no empty strip
        cell = p._cell()
        cell[3]["about"], p._stories = "Neighbours in Texas.", None
        self.assertEqual(more()[0], "Neighbours in Texas.")
        cell[2]["about"] = "A propane tank goes missing. " * 20
        self.assertEqual(more()[0], cell[2]["about"])
        self.assertFalse(any(new for _n, _t, some in more()[1] for *_x, new in some))
        p.new = {("episode", cell[2]["id"])}
        self.assertTrue(any(new for _n, _t, some in more()[1] for *_x, new in some))
        self.assertTrue(p.compose())

    def test_you_stay_on_your_channel_in_the_guide(self):
        """A channel that wasn't there comes in above the one you're on."""
        p = self.p
        self.on()
        p.remote("north")
        while p.guide["rows"][p.guide["at"]][0] != 8:
            p.remote("down")
        rows = tv.listing(self.lib, p.guide["start"], p.guide["start"] + 3 * tube.HALF)
        with mock.patch.object(tv, "listing", return_value=[(6, "New here", rows[0][2]), *rows]):
            p._read()
            self.assertTrue(T.until(lambda: p.guide["rows"][0][0] == 6))
        self.assertEqual(p.guide["rows"][p.guide["at"]][0], 8)

    def test_something_new_comes_in(self):
        p = self.p
        self.on()
        p.marks = [{"n": 4, "kind": "episode", "id": 1005, "at": 1000.0, "to": 2300.0, "title": "Hill", "about": ""}]
        p.library_changed({("episode", 1005): ("episode", 77)}, [(11, "A show with a very long name indeed · S1 E1", 5000.0)], {(4, "episode", 77, 1000.0): 3600.0})
        self.assertEqual((p.marks[0]["id"], p.marks[0]["at"], p.marks[0]["to"]), (77, 3600.0, 4900.0))
        self.assertTrue(p.words.startswith("NEW ON 11 AT ") and len(p.words) < 40)
        self.assertEqual(self.store["tv_reminders"], p.marks)

    def test_the_guide_says_what_is_playing(self):
        p, mpv = self.p, self.on()
        def strip():
            with mock.patch.object(tube, "guide", return_value=[]) as drawn:
                p.compose()
            return drawn.call_args[0][11], drawn.call_args[0][6]
        row, i = p.now
        mpv.at, mpv.long = 325.0, 1300.0
        p.remote("north")
        p.remote("down")
        p.remote("right")
        cell = p._cell()
        on, info = strip()
        self.assertEqual(on, ("NOW PLAYING", 4, row[i][3]["title"], f"{kodi.number(row[i][2])} · {row[i][2]['title']}", tube.span(*row[i][:2], self.m.weather.fahrenheit()), 0.25))
        self.assertEqual(info[0], cell[3]["title"])      # and up there it's still the one you're looking at
        self.assertIn("  ·  in ", info[2])
        self.assertTrue(p.compose())
        p.remote("back")
        p.remote("pause")
        p.remote("north")
        self.assertEqual((strip()[0][0], strip()[0][4]), ("PAUSED", "5:25 / 21:40"))  # not in step with the guide any more
        self.assertIn(" left", strip()[1][2])
        p._nothing("Nothing here.")
        self.assertEqual(strip()[0], ("NO SIGNAL", 4, "Cartoons", "", "", None))
        p.compose()
        p.tune(5)
        self.assertEqual(strip()[0][:3], ("ONE MOMENT", 5, "Comedy"))
        p.compose()

    def test_how_long_it_takes(self):
        with mock.patch.object(time, "time", lambda: 10000.0):
            for a, b, said in ((9000, 10740, "12 min left"), (9000, 13600, "1 h left"), (9000, 10010, "1 min left"), (10000 + 35 * 60, 99999, "in 35 min"), (10000 + 85 * 60, 99999, "in 1 h 25 min")):
                self.assertEqual(self.p._until((a, b)), said)

    def test_the_guide_is_not_made_for_every_picture(self):
        p = self.p
        self.on()
        self.assertTrue(T.until(lambda: p._logo))
        p.until, p._named = {}, (0, None, "")
        with mock.patch.object(tv, "guide", wraps=tv.guide) as made:
            for _ in range(30):
                p.compose()
            self.assertLess(made.call_count, 4)
        self.assertEqual(p._name(), "Cartoons")

    def test_timing_goes_inside_once(self):
        import subhunt
        p, mpv = self.p, self.on()
        path = mpv.path
        said = []
        def inside(job):
            job.number = 2
        with mock.patch.object(subhunt.PutInside, "run", inside):
            mpv.own = {path: {"shift": 3}}
            p.put_inside(said.append)
            self.assertTrue(T.until(lambda: said))
            self.assertEqual((self.store["tv_subs"][path], mpv.own[path]), ({"pick": 2}, {"shift": 3}))  # what's on still has the old file
            p.shift_subs(3.5)                            # a bit more, after that
            self.assertEqual(self.store["tv_subs"][path], {"pick": 2, "shift": 0.5})
            p.start_over()
            self.assertEqual((mpv.own[path], p._baked), ({"pick": 2, "shift": 0.5}, {}))
            self.plays()
            mpv.own = {path: {"shift": 1}}               # the TV goes off while it's at it
            said.clear()
            p.put_inside(said.append)
            self.store["tv_subs"] = {path: {"shift": 1}}
            p.switch_off()
            self.assertTrue(T.until(lambda: said))
            self.assertEqual((self.store["tv_subs"][path], p._baked), ({"pick": 2}, {}))

    def test_setup_opened_again_while_they_go_inside(self):
        import subhunt
        p, mpv = self.p, self.on()
        mpv.path = p.now[0][p.now[1]][2]["file"]
        go = threading.Event()
        with mock.patch.object(subhunt.PutInside, "run", lambda _job: go.wait(5) and None):
            p.put_inside(lambda _said: None)
            s = self.m.tvsetup.TvSetup(None, p)
            self.addCleanup(s.d.destroy)
            self.assertIn("Stop (0%)", s.inside.get_label())
            p.putting.far = 0.5
            self.assertTrue(T.until(lambda: "50%" in s.inside.get_label()))
            go.set()
            self.assertTrue(T.until(lambda: "inside the video now" in s.pick_said.get_text()))
            self.assertNotIn("Stop", s.inside.get_label())

    def test_it_shows_the_controls(self):
        p = self.p
        self.store["tv_taught"] = 0
        def drawn():
            with mock.patch.object(tube, "controls") as d:
                p.compose()
            return d.call_args and [k for k, _does in d.call_args[0][1]]
        mpv = self.on()
        self.assertEqual((drawn(), self.store["tv_taught"], mpv.did[-1]), (["Space", "G", "O", "▲ ▼", "◀ ▶", "Q"], 1, ("sub-pos", self.m.LIFT)))
        p.compose()
        p.remote("up")                                   # you know them: gone, and the button does what it does
        self.assertEqual((drawn(), p.n), (None, 5))
        self.assertIn(("sub-pos", 100), mpv.did)
        self.plays()
        self.assertIsNone(drawn())                       # not on every channel
        p.switch_off()
        p.app.nav = types.SimpleNamespace(on=True, pad=types.SimpleNamespace(labels=lambda: ("✕", "○", "□", "△")), follow=lambda: None)
        mpv = self.on()
        self.assertEqual(drawn()[:3] + drawn()[-1:], ["✕", "△", "□", "○"])
        self.win.full = True
        self.assertEqual(p._controls()[-1], ("○", "Hold: off"))
        self.win.full = False
        p.until["controls"] = 0                          # they go by themselves
        p._second()
        self.assertEqual((drawn(), mpv.did[-1]), (None, ("sub-pos", 100)))
        p.switch_off()
        self.on()
        p.switch_off()
        self.on()                                        # the fourth time
        self.assertEqual((drawn(), self.store["tv_taught"]), (None, 3))
        p.open_menu("set")                               # unless you ask
        p.menu.at = [r[0] for r in p.menu.rows].index("keys")
        p.remote("open")
        self.assertEqual((p.menu, drawn()[4:6]), (None, ["◀ ▶", "Right stick"]))
        self.store["tv_stick"] = "left"
        self.assertEqual(drawn()[4:6], ["D-pad ◀ ▶", "Left stick"])
        self.store["tv_stick"] = ""
        self.assertEqual(len(drawn()), 6)
        p.mute = True                                    # that's in the same place
        with mock.patch.object(tube, "volume") as v:
            p.compose()
        self.assertFalse(v.called)
        p.remote("right")
        self.assertIsNone(drawn())

    def test_subtitles(self):
        p, mpv = self.p, self.on()
        self.assertTrue(p.cc and mpv.options["subs"])    # on, unless you say no
        p.captions()
        self.assertEqual((p.cc, p.words, mpv.did[-1], p.n), (False, "SUBTITLES OFF", ("subs", False), 4))
        x, y, w, h = p._form().keys["subs"]
        p._click(None, types.SimpleNamespace(x=x + w / 2, y=y + h / 2, type=Gdk.EventType.BUTTON_PRESS, button=1))
        self.assertEqual((p.cc, p.words, self.store["tv_subtitles"]), (True, "SUBTITLES ON", True))
        mpv.sub = None
        p.captions()
        p.captions()
        self.assertEqual(p.words, "NO SUBTITLES FOR THIS ONE")
        p.captions()
        p.switch_off()
        self.assertFalse(self.on().options["subs"])      # and it remembers

    def test_setup(self):
        from pages import tvsetup
        p, mpv = self.p, self.on()
        self.assertEqual((mpv.options["speak"], mpv.options["mine"]), ("en", {}))
        s = tvsetup.TvSetup(None, p)
        self.addCleanup(s.d.destroy)
        self.assertFalse(s.row.get_visible())          # one track: nothing to pick
        s.speak.set_active_id("ja")
        self.assertEqual((self.store["tv_audio"], mpv.did[-1]), ("ja", ("speak", "ja")))
        s.speak.set_active_id(tvsetup.AS_IS)
        self.assertEqual((self.store["tv_audio"], mpv.did[-1]), ("", ("speak", "")))
        mpv.tracks = [{"type": "audio", "id": 1, "lang": "spa"}, {"type": "audio", "id": 2, "lang": "eng", "title": "Stereo"}]
        s._tracks()
        self.assertEqual([r[0] for r in s.now.get_model()], ["Spanish", "English · Stereo"])
        s.now.set_active_id("2")
        self.assertEqual((mpv.track, self.store["tv_tracks"]), (2, {"/m/a.mkv": 2}))
        s.now.set_active_id("1")
        mpv.path = "/m/b.mkv"                          # the next one started behind the window
        s.now.set_active_id("2")
        self.assertEqual((mpv.track, self.store["tv_tracks"]), (1, {"/m/a.mkv": 1}))
        s.subs.set_active(False)
        self.assertEqual((p.cc, self.store["tv_subtitles"], mpv.did[-1]), (False, False, ("subs", False)))

    def test_lining_up(self):
        import subsync
        from pages import tvsetup
        top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, top)
        film, asked, says = os.path.join(top, "a.mkv"), [], [-0.4]
        open(film, "w").close()
        for obj, name, new in ((su, "HOME", top), (subsync.Listen, "run", lambda job: (asked.append(job.video), says[0])[1])):
            m = mock.patch.object(obj, name, new)
            m.start()
            self.addCleanup(m.stop)
        p, mpv = self.p, self.on()
        mpv.path, mpv.tracks = film, [{"type": "audio", "id": 1, "ff-index": 1}, {"type": "sub", "id": 1, "ff-index": 2, "lang": "eng"}]

        def wait(secs=self.m.LISTEN + 1):
            now = time.monotonic()
            p._line_soon(now)
            p._line_soon(now + secs)
            return T.until(lambda: not p._listening)
        p.want_lining(False)
        wait()
        p.want_lining(True)
        wait(1)                                          # flipping past
        self.assertEqual(asked, [])
        self.assertTrue(wait())
        self.assertEqual((asked, mpv.delay(), p.words, p.timing()), ([film], -0.4, "SUBTITLES 0.4 S SOONER", "0.4 s sooner"))
        self.assertIn(("sub-delay", -0.4), mpv.did)
        self.assertNotIn("tv_subs", self.store)          # (what you did yourself is in there, and only that)
        wait()
        self.assertEqual(len(asked), 1)                  # once
        p.shift_subs(0)                                  # you know better, also if it's where they were
        self.assertEqual((mpv.delay(), self.store["tv_subs"]), (0, {film: {"shift": 0}}))
        p._lined.clear()
        wait()
        self.assertEqual((len(asked), mpv.delay()), (1, 0))
        # you ask for it
        s = tvsetup.TvSetup(None, p)
        self.addCleanup(s.d.destroy)
        says[0] = None                                   # it can't tell: yours stays
        s.line.clicked()
        self.assertTrue(T.until(lambda: s.pick_said.get_text().startswith("It can't tell")))
        self.assertEqual((mpv.delay(), mpv.by_hand()), (0, True))
        says[0] = 0.3
        s.line.clicked()
        self.assertTrue(T.until(lambda: s.pick_said.get_text() == "Done: they come 0.3 s later now."))
        self.assertEqual((mpv.delay(), s.shift_said.get_text(), self.store["tv_subs"]), (0.3, "0.3 s later", {}))
        p.remote("west")
        p.remote("open")
        p.menu.at = [r[0] for r in p.menu.rows].index("line")
        says[0] = 0
        p.remote("open")
        self.assertTrue(T.until(lambda: p.words == "THEY FIT AS THEY ARE") and p.menu is None)
        # the next time: it remembers, until one of the files is another one
        says[0] = 0.7
        subsync.keep(film, {"subs": 1, "shift": 0.3, "stamp": subsync.stamp(film, 1)})
        p.switch_off()
        mpv = self.on()
        mpv.path, mpv.tracks = film, [{"type": "audio", "id": 1, "ff-index": 1}, {"type": "sub", "id": 1, "ff-index": 2, "lang": "eng"}]
        n = len(asked)
        self.assertEqual(mpv.delay(), 0.3)               # from the first word
        wait()
        self.assertEqual((len(asked), mpv.delay()), (n, 0.3))
        with open(film, "w") as f:
            f.write("another copy")
        p._lined.clear()
        wait()
        self.assertEqual((len(asked), mpv.delay()), (n + 1, 0.7))
        mpv.sub = 2                                      # other subtitles: that wasn't about those
        self.assertEqual(mpv.delay(), 0)
        mpv.sub = 1
        # inside the video from now on, with the timing we heard
        p._baked = {film: (None, 0.7, 2)}
        self.assertEqual(p._settled({}), {film: {"pick": 2}})

    def test_listening_stops_with_the_show(self):
        import subsync
        from pages import tvsetup  # noqa: F401
        top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, top)
        film, go = os.path.join(top, "a.mkv"), threading.Event()
        open(film, "w").close()
        self.addCleanup(go.set)
        for obj, name, new in ((su, "HOME", top), (subsync.Listen, "run", lambda job: (go.wait(5), 2.0)[1])):
            m = mock.patch.object(obj, name, new)
            m.start()
            self.addCleanup(m.stop)
        p, mpv = self.p, self.on()
        mpv.path, mpv.tracks = film, [{"type": "audio", "id": 1}, {"type": "sub", "id": 1}]
        p.line_up()
        job = p._listening
        p.remote("up")
        self.plays()
        self.assertTrue(job.stopped)
        go.set()
        self.assertTrue(T.until(lambda: not p._listening))
        self.assertEqual((subsync.known(), mpv.heard), ({}, {}))

    def test_which_subtitles(self):
        from pages import tvsetup
        p, mpv = self.p, self.on()
        self.assertEqual((mpv.options["read"], mpv.options["own"], mpv.options["sub_font_size"]), ({"want": "en", "first": "", "sounds": False}, {}, 40))
        s = tvsetup.TvSetup(None, p)
        self.addCleanup(s.d.destroy)
        self.assertTrue(s.sub_row.get_visible() and s.pick is None and s.pick_said.get_visible())  # nothing to pick, but you can bring a file
        mpv.tracks, mpv.near = [{"type": "sub", "id": 1, "lang": "eng"}, {"type": "sub", "id": 2, "external": True, "external-filename": "/m/Subs/2_English.srt"}], ["/m/Subs/2_English.srt"]
        s._sub_list()
        self.assertEqual([x[0] for x in s.pick.get_model()], ["Automatic: English · inside the file", "English · inside the file", "2_English.srt"])
        p.want_subs(False)
        s.pick.set_active_id("/m/Subs/2_English.srt")
        self.assertTrue(T.until(lambda: self.store.get("tv_subs") == {"/m/a.mkv": {"pick": "/m/Subs/2_English.srt"}}))
        self.assertTrue(T.until(lambda: p.cc and s.subs.get_active()))      # you picked some, so you want to see them
        self.assertEqual([b.get_label() for b in s.nudges.values()], ["−0.5", "−0.1", "+0.1", "+0.5"])
        for by in (-0.5, -0.5, -0.1, -0.1, 0.1):
            s.nudges[by].clicked()
        self.assertEqual((self.store["tv_subs"]["/m/a.mkv"]["shift"], s.shift_said.get_text()), (-1.1, "1.1 s sooner"))
        s._show("/m/no.srt")
        self.assertTrue(T.until(lambda: "can't be used" in s.pick_said.get_text()))
        s._show("/downloads/x.srt")
        self.assertTrue(T.until(lambda: s.pick.get_active_id() == "/downloads/x.srt"))
        mpv.path = "/m/b.mkv"                          # the next one started behind the window: not for that one
        s._shift(0.5)
        self.assertNotIn("/m/b.mkv", mpv.own)
        s.first.set_active_id("file")
        s.sounds.set_active(True)
        s.lang.set_active_id("es")
        self.assertEqual(mpv.did[-1], ("read", {"want": "es", "first": "file", "sounds": True}))
        s.size.set_active_id("huge")
        s.sub_look.set_active_id("yellow")
        self.assertTrue({("sub-font-size", 70), ("sub-color", "#FFE14D")} <= {x for x in mpv.did if isinstance(x, tuple) and x[0].startswith("sub-")})
        p.switch_off()
        again = self.on()
        self.assertEqual((again.options["sub_font_size"], again.options["read"]["first"], again.options["own"]), (70, "file", self.store["tv_subs"]))
        p.switch_off()
        s._tracks()
        self.assertTrue(s.sub_none.get_visible() and not s.sub_row.get_visible())

    def test_channels_in_setup(self):
        from pages import tvsetup
        p = self.p
        self.lib["shows"][0]["networks"] = ["FOX"]
        p.lib = self.lib
        self.on()
        s = tvsetup.TvSetup(None, p)
        self.addCleanup(s.d.destroy)
        said = lambda k: s.rows[k][0].get_children()[0].get_children()[1].get_text()  # noqa: E731
        self.assertEqual((said(("net", "fox")), said(("show", "hill"))), ("1 show", "60 episodes · channel 11"))
        s.rows["net", "fox"][1].set_active(True)
        self.assertEqual((said(("net", "fox")), [c["id"] for c in tv.guide(self.lib)][-1]), ("1 show · channel 20", 20))
        s._find("HIL")
        self.assertEqual([k for (kind, k), r in s.rows.items() if kind == "show" and r[0].get_visible()], ["hill"])
        with mock.patch.object(tv, "choose", lambda *_a: None):
            s.rows["show", "mob"][1].set_active(True)
        self.assertEqual((s.rows["show", "mob"][1].get_active(), said(("show", "mob"))), (False, tvsetup.NO_ROOM))
        s.rows["own", 4][1].set_active(False)
        self.assertEqual(p.n, 4)
        p.rechannel()                                  # the one you were on is gone
        self.assertEqual(p.n, 5)
        for (kind, _k), r in s.rows.items():
            r[1].set_active(False)
        p.rechannel()
        self.assertEqual((p.mode, p.wrong), ("blue", self.m.NONE_ON))
        s.rows["net", "fox"][1].set_active(True)
        p.rechannel()
        self.plays()
        self.assertEqual(p.n, 20)

    def test_move_channels_in_setup(self):
        from pages import tvsetup
        p = self.p
        p.lib = self.lib
        mpv = self.on()
        p.remote("up")                                   # from 4 to 5
        self.plays()
        files = len(mpv.files)
        s = tvsetup.TvSetup(None, p)
        self.addCleanup(s.d.destroy)
        s.d.show()
        order = lambda: [(int(r.parts[1].get_text()), r.parts[0]) for r in s.order.get_children()]  # noqa: E731
        said = lambda k: s.rows[k][0].get_children()[0].get_children()[1].get_text()  # noqa: E731
        first = [(4, "Cartoons"), (5, "Comedy"), (8, "Movies"), (9, "Late Night"), (11, "Hill")]
        self.assertEqual((order(), s.back.get_visible()), (first, False))
        self.assertEqual([[b.get_sensitive() for b in r.parts[2:]] for r in s.order.get_children()], [[False, True]] + [[True, True]] * 3 + [[True, False]])
        hill = s.spots[11]
        up, down = hill.parts[2:]
        up.grab_focus()
        for _ in range(4):
            up.clicked()                                 # the same button all the way
        self.assertEqual(order(), [(4, "Hill"), (5, "Cartoons"), (8, "Comedy"), (9, "Movies"), (11, "Late Night")])
        self.assertEqual((s.d.get_focus(), up.get_sensitive(), s.back.get_visible()), (down, False, True))  # not left on one that's grey
        self.assertEqual([said(k) for k in (("own", 4), ("show", "hill"))], ["2 shows · channel 5", "60 episodes · channel 4"])
        self.assertEqual((p.n, p.before, self.store["tv_last"], len(mpv.files), p.mode), (8, 5, 8, files, "video"))  # the show you're watching just goes on
        p.rechannel()
        self.assertEqual((p.n, len(mpv.files)), (8, files))
        s.rows["own", 9][1].set_active(False)
        self.assertEqual(order(), [(4, "Hill"), (5, "Cartoons"), (8, "Comedy"), (9, "Movies")])
        s.rows["own", 9][1].set_active(True)
        s.back.clicked()
        self.assertEqual((order(), s.back.get_visible(), p.n, p.before), (first, False, 5, 4))
        for k in ("own", 5), ("own", 8), ("own", 9), ("show", "hill"):
            s.rows[k][1].set_active(False)
        self.assertEqual([b.get_sensitive() for b in s.spots[4].parts[2:]], [False, False])  # one channel: nothing to put in order

    def test_the_controller_starts_at_the_top(self):
        import padnav
        from pages import tvsetup
        self.p.lib = self.lib
        s, nav = tvsetup.TvSetup(None, self.p), padnav.Nav(None)
        self.addCleanup(s.d.destroy)
        close = s.d.get_widget_for_response(Gtk.ResponseType.CANCEL)
        first = s.d.start_at
        self.assertEqual((first, s.shown), (s.folds["subtitles"].head, ""))
        self.assertIs(nav._start(s.d, {close: (0, 500, 9, 9), first: (0, 0, 9, 9)}), first)
        for by, there in ((1, "subtitles"), (1, "picture"), (-1, "subtitles"), (-1, "set")):  # L1 and R1
            s.d.flip(by)
            self.assertEqual((s.shown, [k for k, f in s.folds.items() if f.body.get_visible()]), (there, [there]))
        nav.on, nav.front = True, lambda: s.d
        self.addCleanup(setattr, nav, "on", False)
        nav.do("r1")
        self.assertEqual(s.shown, "subtitles")
        s.folds["subtitles"].head.clicked()              # and fold it again
        self.assertEqual(s.shown, "")
        again = tvsetup.TvSetup(None, self.p, "subtitles")
        self.addCleanup(again.d.destroy)
        self.assertEqual((again.shown, again.d.start_at), ("subtitles", again.folds["subtitles"].head))

    def test_folded_in_tv_setup(self):
        """Folded lists say what they're on now, and what a setting does is said for the one you're on. What goes online always says so."""
        from pages import tvmenu, tvsetup
        self.p.lib = self.lib
        s = tvsetup.TvSetup(None, self.p)
        self.addCleanup(s.d.destroy)
        now = {k: f.now.get_text() for k, f in s.folds.items()}
        self.assertEqual({k: now[k] for k in ("subtitles", "picture", "sound", "channels", "own", "livenews", "today")},
                         {"subtitles": "On  ·  Normal", "picture": "Standard", "sound": "Normal", "channels": "5 on", "own": "None yet", "livenews": "Off", "today": "Only holidays"})
        s.unfold("picture")
        s.look.set_active_id("movie")
        s.unfold("")
        self.assertEqual(s.folds["picture"].now.get_text(), "Movie")
        s._explain(s.slides["warm"])
        self.assertIn("lamp", s.about.get_text())
        def words(w):
            return ([w.get_text()] if isinstance(w, Gtk.Label) else []) + ([t for k in w.get_children() for t in words(k)] if isinstance(w, Gtk.Container) else [])
        for where, said in (("livenews", "IP address"), ("today", "Reads Wikipedia"), ("subtitles", "Gestdown")):
            self.assertTrue(any(said in t for t in words(s.folds[where].area)), where)
        self.assertEqual([k for k in tvmenu.SETUP.values() if k not in s.folds], [])  # the TV's own menu opens the right one

    def test_the_ways_into_setup(self):
        p, opened = self.p, []
        with mock.patch.object(self.m.tvsetup, "TvSetup", lambda _win, page, _where="": opened.append(page) or mock.Mock()):
            def came():
                T.until(lambda: opened, 1)
                n, opened[:] = len(opened), []
                return n
            self.on()
            p.remote("west")
            p.remote("up")                             # the last one in the menu
            self.assertEqual(came(), 0)
            p.remote("open")
            self.assertEqual((p.menu, came(), p.on), (None, 1, True))
            ev = types.SimpleNamespace(state=0, keyval=Gdk.KEY_o)
            self.assertTrue(p.key(ev) and p.menu)      # on: the menu
            p.switch_off()
            self.assertTrue(p.key(ev))                 # off: there's no screen to put it on
            self.assertEqual(came(), 1)

    def test_subtitles_only_because_its_foreign(self):
        self.store["tv_subtitles"] = False
        self.p.cc = False
        mpv = self.on()
        mpv.foreign = True
        self.assertTrue(self.p._subs())
        self.p.captions()                              # off, for this one
        self.assertEqual((self.p._subs(), self.p.words, self.store["tv_subtitles"]), (False, "SUBTITLES OFF", False))
        self.p.captions()
        self.assertEqual((self.p._subs(), self.store["tv_subtitles"]), (True, True))

    def test_a_tap_or_a_hold(self):
        import padnav
        did, hints = [], []
        tv_ = types.SimpleNamespace(HOLD=40, HELD=self.p.HELD, remote=lambda key, held=False: did.append((key, held)), let_go=lambda: did.append("let go"))
        nav = types.SimpleNamespace(_tv=lambda: tv_, _for_tv=lambda _key: True, front=lambda: 1, _put_mouse_away=lambda: None, _hold=None, _kept=None, hint=lambda: hints.append(1), on=True, pad=None, way=None)
        nav._held_down, nav._let_wind = lambda: padnav.Nav._held_down(nav), lambda: padnav.Nav._let_wind(nav)
        for key in ("west", "r1"):
            padnav.Nav.press(nav, key, True, None)
            padnav.Nav.press(nav, key, False, None)
            padnav.Nav.press(nav, key, True, None)
            self.assertTrue(T.until(lambda: nav._hold is None))
            padnav.Nav.press(nav, key, False, None)
        self.assertEqual(did, [("west", False), ("west", True), "let go", ("r1", False), ("r1", True), "let go"])
        self.assertEqual(len(hints), 4)                  # it may say something else now

    def test_a_stick_winds(self):
        p, mpv = self.p, self.on()
        self.assertEqual((p.stick(), p.winds()), ("right", "right"))
        mpv.at, mpv.long = 300.0, 1300.0
        p._fresh_one = False
        seeks = lambda: [d for d in mpv.did if d[0] == "seek"]  # noqa: E731
        p.remote("ahead")                                # a flick
        self.assertEqual(seeks()[-1], ("seek", 310, False))
        p._landing = 0
        p.remote("rewind")
        self.assertEqual(seeks()[-1], ("seek", 290, False))
        p._landing = 0
        p.remote("ahead", held=True)
        self.assertEqual(p._wound[0], 1)
        self.assertTrue(T.until(lambda: p._aim > 303))
        p.let_go()
        self.assertIsNone(p._wound)
        self.assertFalse(seeks()[-1][2])                 # and it plays from there, to the second
        self.assertIn("Right stick ◀◀ ▶▶", p.hint(("✕", "○", "□", "△"), "OPTIONS"))
        p.remote("west")                                 # the menu and the guide: sticks are for getting around
        self.assertEqual(p.winds(), "")
        p.menu.into("set")
        p.menu.at = [r[0] for r in p.menu.rows].index("stick")
        self.assertEqual(self.shows("stick"), "Right stick")
        for want, says in (("left", "Left stick"), ("", "Only L1 and R1"), ("right", "Right stick"), ("left", "Left stick")):
            p.remote("right")
            self.assertEqual((self.store["tv_stick"], self.shows("stick")), (want, says))
        p.remote("west")
        self.assertEqual((p.menu, p.winds()), (None, "left"))
        self.assertIn("D-pad ◀ ▶ Volume", p.hint(("✕", "○", "□", "△"), "OPTIONS"))
        p.mode = "live"                                  # nothing to wind: it's the volume again
        self.assertEqual(p.winds(), "")
        self.store["tv_stick"] = "right"
        p.remote("ahead", held=True)                     # and it doesn't swap the news for headlines
        self.assertEqual(p.words, "THIS IS LIVE")
        self.store["tv_stick"] = "something else"
        self.assertEqual(p.stick(), "right")

    def test_a_stick_from_the_controller_to_the_tv(self):
        """The whole way, from what the kernel sends."""
        import gamepad as gp
        import padnav
        p, mpv = self.p, self.on()
        mpv.at, mpv.long, p._fresh_one = 300.0, 1300.0, False
        (r, w), nav = os.pipe(), padnav.Nav(None)
        os.set_blocking(r, False)
        self.addCleanup(os.close, r)
        self.addCleanup(os.close, w)
        pad = gp.Pad([0, 1, 2, 3, 4, 5, 0x10, 0x11], [0x130], "playstation", "Pretend", r, "js0")
        nav._tv, nav.front, nav._for_tv, nav.win = lambda: p if p.on else None, lambda: 1, lambda _k: True, types.SimpleNamespace(pad_hint=None)
        did, was = [], p.remote
        self.addCleanup(setattr, nav, "on", False)

        def send(*what):
            os.write(w, b"".join(gp.EVENT.pack(0, v, 2, n) for n, v in what))
            nav._read(pad, padnav.GLib.IOCondition.IN)
        with mock.patch.object(p, "remote", lambda key, held=False: did.append((key, held)) or was(key, held)):
            send((3, 32767), (3, 0))
            self.assertEqual(did, [("ahead", False)])
            send((3, -32767))
            self.assertTrue(T.until(lambda: p._wound))
            send((1, -32767), (1, 0))                    # not quite level: the channel stays
            self.assertEqual(did, [("ahead", False), ("rewind", True)])
            send((3, 0))
            self.assertIsNone(p._wound)
            p.on = False                                 # off: nothing to do for it, and nothing goes wrong
            send((3, 32767), (3, 0))
            self.assertEqual(len(did), 2)
            p.on = True

    def test_the_controller_dies_while_you_wind(self):
        import padnav
        nav, gone, (r, w) = padnav.Nav(None), [], os.pipe()
        os.close(w)
        nav.pads["js0"] = types.SimpleNamespace(fd=r, node="js0", scroll=0)
        nav._kept = "r1", types.SimpleNamespace(let_go=lambda: gone.append(1))
        nav.lose("js0")
        nav._let_wind()
        self.assertEqual(gone, [1])

    def then(self, by=1):
        """The file by shows from now. (Not just the next one in the row: a bit before five in the morning that's in tomorrow's)"""
        at, t = self.p.now, tv.Tuner(self.lib, self.p.n)
        for _ in range(abs(by)):
            at = t.after(*at) if by > 0 else t.earlier(*at)
        return at[0][at[1]][2]["file"]

    def file(self):
        return self.p.now and self.p.now[0][self.p.now[1]][2]["file"]

    def test_skipping(self):
        p, mpv = self.p, self.on()
        first, one, two = self.file(), self.then(), self.then(2)
        self.assertFalse(p.shifted)
        p.remote("r1")
        p.remote("r1")
        self.assertEqual((p.words, self.file()), ("NEXT SHOW ×2", first))
        self.assertTrue(T.until(lambda: self.file() == two))
        self.plays()
        self.assertEqual(mpv.files[-1], (two, 0.0))
        self.assertTrue(p.shifted and "banner" in p.until)
        p.compose()
        mpv.at = 5.0                                     # near its beginning: the one before. Later: its beginning
        p.remote("l1")
        self.assertTrue(T.until(lambda: self.file() == one))
        self.plays()
        mpv.at, many = 700.0, len(mpv.files)
        p.remote("l1")
        self.assertEqual((self.file(), mpv.files[many:]), (one, [(one, 0.0)]))
        self.plays()
        p.remote("r1")                                   # and you change your mind
        p.remote("l1")
        T.until(lambda: False, 0.5)
        self.assertEqual((self.file(), len(mpv.files)), (one, many + 1))
        p.remote("r1")                                   # another channel: that counts, and you're live again
        p.remote("up")
        self.plays()
        self.assertEqual((p.n, p.shifted, p._hop), (5, False, 0))
        T.until(lambda: False, 0.5)
        self.assertEqual(p.n, 5)
        p.remote("r1")
        p.switch_off()
        T.until(lambda: False, 0.5)

    def test_nothing_to_skip_to(self):
        p, mpv = self.p, self.on()
        self.bad = {e["id"] for s in self.lib["shows"] for e in s["episodes"]}
        p.remote("r1")
        self.assertTrue(T.until(lambda: p.words == "NOTHING AFTER THIS"))
        p.remote("l1")
        self.assertTrue(T.until(lambda: p.words == "NOTHING BEFORE THIS"))
        self.assertEqual((p.mode, len(mpv.files), p.shifted), ("video", 1, False))  # what's on just goes on

    def test_jumping(self):
        p, mpv = self.p, self.on()
        def key(name):
            return p.key(types.SimpleNamespace(keyval=Gdk.keyval_from_name(name), state=Gdk.ModifierType(0)))
        said = lambda: [x for x in mpv.did if x[0] == "seek"]  # noqa: E731
        mpv.at = 100.0
        key("l")
        key("l")                                         # before the first one is there: on top of it
        self.assertEqual(said(), [("seek", 110, False), ("seek", 120, False)])
        mpv.at = 120.0
        p._heard("playing", p._playing)
        p._tell = mock.Mock()
        for _ in range(20):
            key("j")
        self.assertEqual((said()[-1], p.mode, p.shifted, p._tell.called), (("seek", 0, False), "video", True, False))
        p.compose()
        p._heard("playing", p._playing)
        mpv.at, one = 1295.0, self.then()
        key("l")                                         # past the end
        self.assertTrue(T.until(lambda: self.file() == one))
        key("l")                                         # and it isn't there yet
        self.assertEqual(len(said()), 22)

    def test_winding(self):
        p, mpv = self.p, self.on()
        mpv.at = 600.0
        p.remote("r1", held=True)
        self.assertEqual(mpv.did[-1], ("pause", "yes"))
        self.assertTrue(T.until(lambda: ("seek", 604, True) in mpv.did))
        p._winding()
        self.assertEqual(mpv.did[-1], ("seek", 604, True))  # the drive is slow: we wait for it
        p._heard("playing", p._playing)
        p._winding()
        self.assertEqual(mpv.did[-1], ("seek", 612, True))
        p.compose()
        p._wound = 1, time.monotonic() - 6               # faster
        self.assertEqual(p._gear(), 2)
        p.compose()
        p.let_go()
        self.assertEqual(mpv.did[-2:], [("pause", "no"), ("seek", 612, False)])
        p.let_go()
        self.assertEqual((len([x for x in mpv.did if x[0] == "seek"]), p._winder, p._where()), (3, 0, 612))
        p.remote("l1", held=True)                        # back to the beginning, and there it stops
        p._aim = 2.0
        p._winding()
        self.assertEqual((p._aim, p.mode), (0.0, "video"))
        p.remote("up")                                   # (the keyboard, while you hold it)
        self.assertEqual((p._wound, p._winder), (None, 0))
        self.plays()
        one = self.then()
        p.remote("r1", held=True)
        p._aim = 1298.0
        self.assertTrue(T.until(lambda: self.file() == one))  # the end of the tape
        p.let_go()
        self.plays()
        mpv.long = 0.0                                   # (some streams don't know)
        p.remote("r1", held=True)
        self.assertIsNone(p._wound)
        mpv.long = 1300.0
        p.remote("r1", held=True)
        p.switch_off()
        self.assertEqual((p._wound, p._winder), (None, 0))

    def test_pause(self):
        p, mpv = self.p, self.on()
        paused = lambda: [v for k, v in (x for x in mpv.did if len(x) == 2) if k == "pause"][-1]  # noqa: E731
        def space():
            return p.key(types.SimpleNamespace(keyval=Gdk.KEY_space, state=Gdk.ModifierType(0)))
        p.remote("open")
        self.assertEqual((p.paused, paused(), p.shifted, p.guide), (True, "yes", True, None))
        self.assertTrue(T.until(lambda: p._k > 2))        # it won't sit still
        p.compose()
        self.assertIn("Play", p.hint(("✕", "○", "□", "△"), "OPTIONS"))
        mpv.at = 100.0                                    # rewind and jump, and it's still on pause there
        p.remote("r1", held=True)
        p.compose()
        p.let_go()
        p.jump(10)
        self.assertEqual((p.paused, paused()), (True, "yes"))
        p.remote("open")                                  # a tap: on again, not the guide
        self.assertEqual((p.paused, paused(), p.guide, p.words), (False, "no", None, "PLAY"))
        p.remote("north")
        self.assertTrue(p.guide)
        p.remote("open")                                  # in the guide that's "watch"
        self.assertEqual((p.guide, p.paused), (None, False))
        self.assertTrue(space() and p.paused and space() and not p.paused)
        space()
        p.remote("up")                                    # another channel plays
        self.assertFalse(p.paused)
        self.assertFalse(space() and p.paused)            # (nothing to pause yet)
        self.plays()
        space()
        p.remote("r1")
        self.assertTrue(T.until(lambda: not p.paused))
        self.plays()
        self.store["calm"] = True
        p.pause()
        k = p._k
        T.until(lambda: False, 0.4)
        p.compose()
        self.assertEqual(p._k, k)
        p.switch_off()
        self.assertFalse(p.paused)

    def test_a_long_pause(self):
        p = self.p
        self.on()
        p.pause()
        p._second()
        self.assertEqual((p._dim(), p._awake), (False, 7))
        p.pressed -= self.m.DIM + 1                       # dark, and your screen may go off
        p._second()
        self.assertEqual((p._dim(), p._awake), (True, 0))
        p.compose()
        p.remote("right")                                 # you're back
        p._second()
        self.assertEqual((p._dim(), p._awake, p.paused), (False, 7, True))
        p.pressed = time.monotonic() - tv.AWAKE - 1
        p._second()
        self.assertFalse(p.on)

    def test_logos(self):
        from gi.repository import GdkPixbuf
        p, folder = self.p, tv.logos()
        os.makedirs(folder)
        kodis = os.path.join(self.top, "hill.png")
        for f, size in ((kodis, (400, 100)), (os.path.join(folder, "Late Night.PNG"), (50, 50))):
            GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, *size).savev(f, "png", [], [])
        with open(os.path.join(folder, "5.png"), "w") as f:
            f.write("not a picture")
        self.lib["shows"][0]["logo"] = kodis
        self.assertEqual([tv.logo(self.lib, n) for n in (4, 5, 8, 9, 11, 77)],
                         ["", os.path.join(folder, "5.png"), "", os.path.join(folder, "Late Night.PNG"), kodis, ""])
        mpv = self.on()
        self.assertTrue(T.until(lambda: p._logo))
        self.assertEqual(p._logo, (4, None))              # so we draw one
        drawn = []
        with mock.patch.object(tube, "bug", lambda _cr, s, room, top, drift: drawn.append((s, room, top))):
            p.compose()
            self.assertEqual(drawn, [])                   # the number is there
            p.until = {}
            p.compose()
            self.assertEqual((drawn[-1][1], drawn[-1][2]), ((0, 60, 640, 360), True))  # in the picture, not in the black, and out of the way of the subtitles
            p.want_subs(False)
            mpv.aspect = 4 / 3
            p.compose()
            self.assertEqual((drawn[-1][1], drawn[-1][2]), ((0, 0, 640, 480), False))
            self.assertIs(drawn[-1][0], drawn[-2][0])     # drawn once
            for what in ("volume", "banner", "position"):
                p.until = {what: time.monotonic() + 9}
                p.compose()
            p.until = {}
            p.want_logos(False)
            p.compose()
            self.assertEqual((len(drawn), self.store["tv_logos"]), (2, False))
            p.want_logos(True)
            p.compose()
            self.assertEqual(len(drawn), 3)
        p.compose()
        p.tune(5)
        self.plays()
        self.assertTrue(T.until(lambda: p._logo))
        self.assertEqual(p._logo, (5, None))
        p.tune(11)
        self.plays()
        self.assertTrue(T.until(lambda: p._logo))
        self.assertEqual((p._logo[1].get_width(), p._logo[1].get_height()), (156, 39))
        p.until = {}
        p.compose()

    def test_drawn_logos(self):
        for n, name in ((4, "Cartoons"), (5, "Comedy"), (6, "Drama"), (11, "Aqua Teen Hunger Force"), (99, "")):
            for sharp in (1, 1.5):
                s = tube.badge(n, name, sharp)
                self.assertTrue(any(s.get_data()))
                a, b = (bytes(tube.badge(n, x, sharp).get_data())[:int(38 * sharp) * s.get_stride()] for x in ("I", "J"))
                self.assertEqual(a, b)                    # the name doesn't change the shape: no line from one to the other
                for room in ((0, 0, 640, 480), (0, 60, 640, 360), (106, 0, 640, 480)):
                    tube.bug(cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, 853, 480)), s, room, n % 2, n)

    def test_missing_subtitles(self):
        import subhunt
        asked, answer = [], [None]
        def find(x, show, long, lang, sounds, another):
            asked.append((x["id"], show["title"], long, lang, another))
            if isinstance(answer[0], Exception):
                raise answer[0]
            return answer[0]
        for obj, name, new in ((self.m, "HUNT", 0.02), (subhunt, "find", find)):
            q = mock.patch.object(obj, name, new)
            q.start()
            self.addCleanup(q.stop)
        p, plain = self.p, Fake.__init__
        def bare(self_, *a, **k):
            plain(self_, *a, **k)
            self_.sub = None
        with mock.patch.object(Fake, "__init__", bare):
            p.remote("open")
        self.plays()
        mpv = p.player
        now = lambda: p.now[0][p.now[1]]  # noqa: E731
        mpv.path = now()[2]["file"]
        T.until(lambda: False, 0.2)
        self.assertEqual(asked, [])                       # off until you say so
        answer[0] = "/m/new.en.srt"
        p.want_getting(True)
        self.assertTrue(T.until(lambda: p.words == "FOUND SUBTITLES"))
        self.assertEqual((asked, mpv.did[-1], self.store["tv_sub_get"]), ([(now()[2]["id"], now()[3]["title"], 1300.0, "en", False)], ("look again", "/m/new.en.srt"), True))
        p._hunt_soon()                                    # it has them now
        self.assertEqual(p._hunter, 0)
        mpv.sub, said = None, []
        p.want_subs(False)                                # you don't want any
        p._hunt_soon()
        self.assertEqual(p._hunter, 0)
        p.captions()
        self.assertEqual(p.words, "LOOKING FOR SUBTITLES")
        answer[0] = subhunt.Trouble("no internet")        # by itself it keeps that to itself
        self.assertTrue(T.until(lambda: len(asked) == 2 and not p._hunting))
        self.assertEqual(p.words, "LOOKING FOR SUBTITLES")
        p.hunt(True, said.append)                         # but if you asked, you hear it
        self.assertTrue(T.until(lambda: said))
        answer[0] = None
        p.hunt(False, said.append)
        p.hunt(False, said.append)
        self.assertTrue(T.until(lambda: len(said) == 3))
        self.assertEqual(said, ["no internet", "Still looking…", "Nobody seems to have subtitles for this one."])
        mpv.own[mpv.path], answer[0] = {"shift": 2}, "/m/new.en.srt"
        p.hunt(True, said.append)
        self.assertTrue(T.until(lambda: len(said) == 4))
        self.assertEqual((said[-1], self.store["tv_subs"][mpv.path]), ("", {"pick": "/m/new.en.srt"}))
        answer[0] = "/m/late.srt"                         # you flipped away meanwhile
        p.words = ""
        p.hunt(False)
        p.tune(5)
        self.assertTrue(T.until(lambda: not p._hunting))
        self.assertNotEqual(p.words, "FOUND SUBTITLES")
        p.want_getting(False)
        self.assertTrue(T.until(lambda: p.mode != "snow" or p._playing))

    def test_missing_subtitles_in_setup(self):
        import privacy
        import subhunt
        p, mpv = self.p, self.on()
        mpv.path = p.now[0][p.now[1]][2]["file"]
        s = self.m.tvsetup.TvSetup(None, p)
        self.addCleanup(s.d.destroy)
        self.assertEqual((s.hunt.get_visible(), s.hunt.get_label(), s.inside.get_visible()), (True, "Look on the internet", False))
        with mock.patch.object(privacy, "why_not", lambda _s: "Not allowed"):
            s.hunt.clicked()
        self.assertEqual(s.pick_said.get_text(), "Not allowed.")
        got = os.path.splitext(mpv.path)[0] + ".en.srt"
        with mock.patch.object(subhunt, "find", lambda *a: got):
            s.hunt.clicked()
            self.assertTrue(T.until(lambda: "Watch a bit" in s.pick_said.get_text()))
        mpv.tracks, mpv.sub, mpv.near = [{"type": "sub", "id": 1, "external": True, "external-filename": got}], got, [got]
        with mock.patch.object(subhunt, "known", lambda: {mpv.path: {"file": got}}):
            s._sub_list()
        self.assertEqual((s.hunt.get_label(), s.inside.get_visible()), ("Try others from the internet", True))
        ran = []
        with mock.patch.object(self.m.tvsetup.ui, "confirm", lambda *a, **k: True), mock.patch.object(subhunt.PutInside, "run", lambda job: ran.append((job.subs, job.shift))):
            s.inside.clicked()
            self.assertTrue(T.until(lambda: "inside the video now" in s.pick_said.get_text()))
        self.assertEqual((ran, p.putting), ([(got, 0)], None))

    def test_the_buttons_on_the_box(self):
        p, mpv = self.p, self.on()
        mpv.at = 100.0
        def mouse(what, fn, kind=Gdk.EventType.BUTTON_PRESS):
            x, y, w, h = p._form().keys[what]
            self.assertEqual(p._form().key_at(x + w / 2, y + h / 2), what)
            fn(None, types.SimpleNamespace(x=x + w / 2, y=y + h / 2, type=kind, button=1))
        mouse("ahead", p._click)
        mouse("ahead", p._unclick)
        self.assertEqual((mpv.did[-1], p._wound), (("seek", 110, False), None))
        p.HOLD = 30
        mouse("rewind", p._click)
        self.assertTrue(T.until(lambda: p._wound))
        self.assertEqual(p._wound[0], -1)
        mouse("rewind", p._unclick)
        self.assertIsNone(p._wound)
        mouse("pause", p._click)
        mouse("pause", p._unclick)
        self.assertTrue(p.paused)
        p._draw(None, cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, 900, 640)))
        mouse("pause", p._click)
        self.assertFalse(p.paused)
        one = self.then()
        mouse("after", p._click)
        mouse("after", p._unclick)
        self.assertTrue(T.until(lambda: self.file() == one))

    def test_l2_and_r2(self):
        """On a full screen they're easy to squeeze by accident, and leaving the tab switches the TV off."""
        import padnav
        nav, went = padnav.Nav(None), []
        nav.win, nav.front, nav._room = self.win, lambda: self.win, went.append
        nav._tv = lambda: self.p if self.p.on else None
        self.addCleanup(setattr, nav, "on", False)  # (it has a last look at the ring a bit later)

        def press(key):
            nav.press(key, True, None)
            nav.press(key, False, None)
            T.until(lambda: False, 0.1)
        self.on()
        self.win.toggle_full()
        for key in ("l2", "r2"):
            press(key)
        self.assertEqual((went, self.p.on, self.p.mode), ([], True, "video"))
        self.p.words = self.m.WARN  # but they are "any button"
        self.p.until["message"] = time.monotonic() + 9
        press("r2")
        self.assertEqual((went, self.p.words), ([], ""))
        press("start")              # OPTIONS still leaves the full screen, and there they switch tabs
        self.assertFalse(self.win.full)
        press("l2")
        press("r2")
        self.assertEqual(went, [-1, 1])
        self.win.toggle_full()
        self.p.switch_off()
        press("r2")                 # nothing on: they get you around, full screen or not
        self.assertEqual(went, [-1, 1, 1])

    def test_it_goes_on(self):
        p, mpv = self.p, self.on()
        row, i = p.now
        p._heard("over", p._playing)
        self.plays()
        self.assertEqual((p.now[1], mpv.files[-1]), (i + 1, (row[i + 1][2]["file"], 0.0)))
        for _ in range(tv.TRIES):                        # one bad file isn't the end. A few in a row is
            self.assertNotEqual(p.mode, "blue")
            p._heard("bad", p._playing)
            T.until(lambda: p._playing or p.mode == "blue")
        self.assertEqual(p.mode, "blue")

    def test_no_signal_and_back(self):
        p = self.p
        self.bad = {e["id"] for s in self.lib["shows"] for e in s["episodes"]}
        p.remote("open")
        self.assertTrue(T.until(lambda: p.mode == "blue"))
        self.assertIn("nothing on", p.wrong)
        p.compose()
        self.bad, p._again = set(), 0
        p._second()
        self.plays()

    def test_time(self):
        p = self.p
        self.on()
        p.pressed = time.monotonic() - tv.AWAKE + 30
        p._second()
        self.assertTrue(p.on and p.words == self.m.WARN)
        p.remote("up")                                   # that only says you're there
        self.assertEqual((p.n, "message" in p.until), (4, False))
        p.pressed = time.monotonic() - tv.AWAKE - 1
        p._second()
        self.assertFalse(p.on)

    def test_full_screen(self):
        p = self.p
        self.on()
        self.win.toggle_full()
        p.rearrange()
        self.win.full_bar.set_visible.assert_called_with(False)
        self.assertTrue(p._form().bare)
        a, mpv = p.area.get_allocation(), p.player       # all of the screen, for the show and the guide
        self.assertEqual([round(v) for v in p._form().tube], [0, 0, a.width, a.height])
        self.assertEqual(p.w, tube.wide_for(a.width, a.height))
        self.assertIn(("size", round(p.w * 1.5), 720), mpv.did)
        p.remote("north")
        self.assertEqual(p.compose().get_width(), round(p.w * 1.5))
        p.remote("back")
        for how, asked in (("zoom", ("panscan", 1)), ("stretch", ("keepaspect", "no")), ("", ("keepaspect", "yes"))):
            self.assertTrue(p.key(types.SimpleNamespace(keyval=Gdk.KEY_z, state=0)))
            self.assertEqual(self.store["tv_fit"], how)
            self.assertIn(asked, mpv.did[-2:])
        p.remote("back")                                 # first out of the full screen, and it stays on
        p.rearrange()
        self.assertEqual((p.w, p.compose().get_width()), (tube.W, tube.W))
        self.win.bottom.set_visible.assert_called_with(True)
        self.assertEqual((self.win.full, p.on, p.words.startswith("PRESS")), (False, True, False))

    def test_keyboard(self):
        p = self.p
        def key(name, state=0):
            return p.key(types.SimpleNamespace(keyval=Gdk.keyval_from_name(name), state=Gdk.ModifierType(state)))
        self.assertFalse(key("m") or key("Up"))
        self.assertTrue(key("Return"))
        self.plays()
        self.assertFalse(key("k", Gdk.ModifierType.CONTROL_MASK))  # the search box
        key("1")
        key("1")
        self.assertTrue(T.until(lambda: p.n == 11))
        key("m")
        self.assertIn(("mute", "yes"), p.player.did)
        self.plays()
        key("Return")                                    # Enter and G are the guide, Space is pause
        self.assertTrue(p.guide and not p.paused)
        key("Escape")
        key("g")
        key("Right")
        key("r")
        self.assertEqual(len(p.marks), 1)
        key("g")
        key("i")
        self.assertTrue(p.guide is None and "banner" in p.until)
        key("Tab")
        self.assertEqual(p.n, 4)

    def test_no_flicker(self):
        self.store["calm"] = True
        self.p.remote("open")
        self.assertEqual((self.p._anim, self.p.mode, self.p._snows), (None, "snow", 0))
        self.p.compose()
        self.plays()

    def test_a_screen_reader_hears_whats_on(self):
        import ui
        said = []
        with mock.patch.object(ui, "announce", lambda _w, text: said.append(text)):
            self.on()
        self.assertTrue(said[-1].startswith("Channel 4, Cartoons: "), said)
        self.assertIn(said[-1], self.p.area.get_accessible().get_name())

    def test_without_the_library(self):
        with mock.patch.object(mpvlib, "Player", side_effect=OSError("no")):
            self.p.remote("open")
        self.assertIn("libmpv", self.p.wrong)
        self.p.compose()
        self.assertTrue(self.p.remote("up") and self.p.on)
        self.p.switch_off()


class Drawing(unittest.TestCase):
    def test_any_size(self):
        for w, h, bare in ((420, 300, False), (700, 900, False), (1920, 1000, False), (1920, 1080, True), (700, 1200, True)):
            s = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
            shape = tube.Shape(w, h, bare)
            tube.draw_set(cairo.Context(s), shape)
            tube.lights(cairo.Context(s), shape, True, "12:45")
            x, y, tw, th = shape.tube
            self.assertTrue(x >= 0 and y >= 0 and x + tw <= w + 1 and y + th <= h + 1 and abs(tw / th - (tube.wide_for(w, h) / 480 if bare else 4 / 3)) < 0.01)
            for k, (a, b, kw, kh) in shape.keys.items():
                self.assertEqual(shape.key_at(a + kw / 2, b + kh / 2), k)

    def test_as_wide_as_your_screen(self):
        for w, h, wide in ((1920, 1080, 854), (2560, 1440, 854), (1920, 1200, 768), (3440, 1440, 1146), (1024, 768, 640), (1080, 1920, 640), (5120, 1080, tube.MOST)):
            self.assertEqual(tube.wide_for(w, h), wide)
            pic = cairo.ImageSurface(cairo.FORMAT_RGB24, wide, tube.H)
            cr, rows = cairo.Context(pic), [(n, f"Channel {n}", [(0, 9000, "Something", False, True)]) for n in range(9)]
            tube.guide(cr, lambda cr: tube.static(cr), rows, 8, 0, 60, ("Something", "about", "now"), [("X", "WATCH")], True, wide, None, ("PAUSED", 13, "A very long name " * 9, "S1 E1 · and that too " * 9, "7:30 – 8:00 PM", 1.4))
            pic.flush()
            data, at = bytes(pic.get_data()), lambda x, y: y * pic.get_stride() + x * 4  # noqa: E731
            self.assertNotEqual(data[at(wide - 30, 440):][:3], data[at(wide - 2, 440):][:3])  # the grid goes on to the right edge
            red = [y for y in range(0, tube.H, 2) for x in range(0, wide, 2) if data[at(x, y) + 2] > 200 and data[at(x, y) + 1] < 120]
            self.assertTrue(red and max(red) < 240)       # where we are now is only on the line with the times
            for draw in (lambda: tube.blue(cr, "NO SIGNAL", "why", wide), lambda: tube.calm(cr, "ONE MOMENT", wide), lambda: tube.power(cr, 0.5, wide),
                         lambda: tube.banner(cr, 1, "a", "b", "c", "d", "e", wide), lambda: tube.volume(cr, 50, w=wide), lambda: tube.number(cr, 1, "a", wide),
                         lambda: tube.controls(cr, [("Space", "Pause"), ("G", "Guide"), ("O", "Menu"), ("▲ ▼", "Channel"), ("◀ ▶", "Volume"), ("Esc", "Leave full screen")], wide, 0.5)):
                draw()

    def test_am_or_pm(self):
        at = lambda h, m: time.mktime((2026, 12, 26, h, m, 0, 0, 0, -1))  # noqa: E731
        self.assertEqual([tube.clock(at(*t)) for t in ((0, 5), (9, 30), (12, 0), (19, 45))], ["12:05 AM", "9:30 AM", "12:00 PM", "7:45 PM"])
        self.assertEqual(tube.clock(at(19, 45), False), "19:45")
        self.assertEqual([tube.span(at(*a), at(*b)) for a, b in (((19, 30), (20, 0)), ((11, 30), (12, 0)))], ["7:30 – 8:00 PM", "11:30 AM – 12:00 PM"])
        self.assertEqual(tube.span(at(19, 30), at(20, 0), False), "19:30 – 20:00")
        shape = tube.Shape(900, 640)
        for text in ("12:45 PM", "7:05 AM", "19:45", "48"):
            tube.lights(cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, 900, 640)), shape, False, text)

    def test_long_names_fit(self):
        cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, 640, 480))
        tube.font(cr, 24)
        text = tube.fit(cr, "Aqua Teen Hunger Force Colon Movie Film for Theaters", 200)
        self.assertTrue(text.endswith("…") and cr.text_extents(text).x_advance <= 200)
        self.assertEqual(tube.fit(cr, "Hi", 200), "Hi")

    def test_the_guide_over_the_morning(self):
        with mock.patch.object(tv, "_day", lambda lib, t: tv.plan(lib, *tv.day_of(t))):
            end = tv.day_of(V.NOON)[2]
            for _n, _name, some in tv.listing(V.library(), end - 1800, end + 3600, end - 1800):
                self.assertTrue(all(a[1] <= b[0] + 0.001 for a, b in zip(some, some[1:])))
                self.assertTrue(some[0][0] <= end - 1800 and some[-1][1] >= end + 3600)


class Look(unittest.TestCase):
    def setUp(self):
        self.store = {}
        for name, new in (("conf_get", lambda k, d=None: self.store.get(k, d)), ("conf_set", self.store.__setitem__)):
            m = mock.patch.object(su, name, new)
            m.start()
            self.addCleanup(m.stop)

    def test_a_damaged_setting(self):
        for bad in ("x", 3, [], {"all": "x"}, {"all": {"look": ["x"], "by": 3}}, {"all": {"look": "x]; quit", "by": {"x]; quit": {"color": 2}}}}, {"all": {"by": {"": {"color": "2,foo=1", "warm": float("nan")}}}}):
            self.store["tv_picture"] = bad
            self.assertEqual((tvlook.look(4), tvlook.picture_chain(4)), ("", ""), bad)
            tvlook.move(4, "color", 3)                   # and it works again
            self.assertEqual(tvlook.moved(4)["color"], 3)
        self.store["tv_picture"] = {"all": {"by": {"": {"color": 1e9}}}}
        self.assertEqual(tvlook.moved(4)["color"], tvlook.MOST)
        self.store.update(tv_bass="9", tv_treble=99, tv_voices=["x"], tv_lips=7)
        self.assertEqual((tvlook.tone("bass"), tvlook.tone("treble"), tvlook.voices(), tvlook.late("x")), (0, tvlook.TONE, "", 0))

    def test_where_the_sound_goes(self):
        sink = lambda name, state="SUSPENDED": {"name": name, "description": name, "state": state}  # noqa: E731
        for cur, sinks, want in (("tv", [sink("tv"), sink("bluez_output.x", "RUNNING")], "tv"),
                                 ("jamesdsp_sink", [sink("jamesdsp_sink", "RUNNING"), sink("tv", "RUNNING"), sink("bluez_output.x", "RUNNING")], "bluez_output.x"),
                                 ("jamesdsp_sink", [sink("jamesdsp_sink", "RUNNING"), sink("tv", "RUNNING"), sink("bluez_output.x")], "tv"), ("gone", [], "gone")):
            with mock.patch.object(volume, "pj", lambda _k, s=sinks: s), mock.patch.object(volume, "default", lambda _k, c=cur: c):
                self.assertEqual(volume.goes_to()[0], want)


class Subtitles(unittest.TestCase):
    def pick(self, *tracks):
        some = [{"type": "video", "id": 1}] + [dict(type="sub", id=i + 1, **t) for i, t in enumerate(tracks)]
        return mpvlib.subtitles(some, "/tv/Show/Show S01E01.mkv")

    def test_which_ones(self):
        file = "/tv/Show/Show S01E01"
        for right, tracks in ((None, []), (1, [{}]), (1, [{"lang": "und"}]), (None, [{"lang": "spa", "default": True}]),
                              (2, [{"lang": "spa", "default": True}, {"lang": "eng"}]), (2, [{}, {"lang": "en-US"}]),
                              (2, [{"lang": "eng", "forced": True, "default": True}, {"lang": "eng"}]), (1, [{"lang": "eng", "forced": True}]),
                              (2, [{"lang": "eng", "title": "Signs & Songs", "default": True}, {"lang": "eng", "title": "Dialogue"}]),
                              (2, [{"lang": "eng", "title": "English SDH"}, {"lang": "eng"}]), (1, [{"lang": "eng", "title": "SDH"}]),
                              (1, [{"external": True, "external-filename": file + ".English.srt"}]),
                              (None, [{"external": True, "external-filename": file + "0.srt"}])):  # episode 10
            self.assertEqual(self.pick(*tracks), right, tracks)


    def test_what_youd_rather_have(self):
        def out(name):
            return {"type": "sub", "external": True, "external-filename": name}
        some = [{"type": "sub", "lang": "eng"}, {"type": "sub", "lang": "eng", "title": "SDH"}, {"type": "sub", "lang": "spa"}, out("/m/A.en.srt"), out("/m/A.es.srt"),
                out("/m/Subs/2_English.srt"), out("/m/Subs/3_French.srt"), out("/m/A.en.hi.srt")]
        some = [{**t, "id": i} for i, t in enumerate(some, 1)]
        near = ["/m/A.en.srt", "/m/A.es.srt", "/m/Subs/2_English.srt", "/m/Subs/3_French.srt", "/m/A.en.hi.srt"]
        for right, how in ((1, {}), (4, {"first": "file"}), (1, {"first": "inside"}), (2, {"sounds": True}), (8, {"sounds": True, "first": "file"}), (3, {"want": "es"}),
                           (5, {"want": "es", "first": "file"}), (7, {"want": "fr"}), (None, {"want": "ja"})):
            self.assertEqual(mpvlib.subtitles(some, "/m/A.mkv", near=near, **how), right, how)
        self.assertEqual(mpvlib.subtitles(some[5:6], "/m/A.mkv"), None)      # we don't know it's about this one
        self.assertEqual(mpvlib.read_as(some[:1] + some[5:6], "/m/A.mkv", near), [(1, "English · inside the file"), ("/m/Subs/2_English.srt", "2_English.srt")])

    def test_files_that_belong_to_it(self):
        top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, top)

        def put(*names):
            for n in names:
                os.makedirs(os.path.dirname(os.path.join(top, n)), exist_ok=True)
                open(os.path.join(top, n), "w").close()

        def near(name):
            return [os.path.relpath(f, top) for f in mpvlib.nearby(os.path.join(top, name))]
        put("Film/Film.mkv", "Film/Film.srt", "Film/Subs/2_English.srt", "Film/Subs/notes.txt", "Film/Subs/x.idx", "Film/Subs/x.sub")
        self.assertEqual(near("Film/Film.mkv"), ["Film/Film.srt", "Film/Subs/2_English.srt", "Film/Subs/x.idx"])
        put("S/S E1.mkv", "S/S E10.mkv", "S/S E10.srt", "S/subtitles/S E1.en.srt", "S/subtitles/other.srt", "S/subtitles/S E10/2_English.srt")
        self.assertEqual(near("S/S E1.mkv"), ["S/subtitles/S E1.en.srt"])
        self.assertEqual(near("S/S E10.mkv"), ["S/S E10.srt", "S/subtitles/S E10/2_English.srt"])
        self.assertEqual((mpvlib.nearby("av://lavfi:x"), near("gone/x.mkv")), ([], []))


class Audio(unittest.TestCase):
    def test_which_one(self):
        for right, tracks in (((None, False), []), ((1, True), [{"lang": "spa"}]), ((1, False), [{}]), ((2, False), [{"lang": "spa", "default": True}, {"lang": "eng"}]),
                              ((2, False), [{"lang": "ita", "default": True}, {"title": "English 5.1"}]), ((2, False), [{"lang": "rus", "default": True}, {}]),
                              ((2, False), [{"lang": "eng", "title": "Director's Commentary", "default": True}, {"lang": "en-US"}]),
                              ((2, True), [{"lang": "eng", "title": "Commentary", "default": True}, {"lang": "jpn"}]),
                              ((2, False), [{"lang": "eng"}, {"lang": "eng", "default": True}]), ((1, True), [{"lang": "jpn", "title": "English subs"}])):
            some = [{"type": "video", "id": 1}] + [dict(type="audio", id=i + 1, **t) for i, t in enumerate(tracks)]
            self.assertEqual(mpvlib.audio(some, "en"), right, tracks)
            self.assertEqual(mpvlib.audio(some, ""), (None, False))
        both = [{"type": "audio", "id": 1, "lang": "eng", "default": True}, {"type": "audio", "id": 2, "lang": "deu"}]
        self.assertEqual((mpvlib.audio(both, "de"), mpvlib.audio(both, "fr")), ((2, False), (1, True)))
        self.assertEqual(mpvlib.heard_as([*both, {"type": "audio", "id": 3}, {"type": "audio", "id": 4, "lang": "tha"}]), [(1, "English"), (2, "German"), (3, "Track 3"), (4, "THA")])


class Chips(unittest.TestCase):
    """Which graphics chip unpacks the video."""

    def order(self, *vendors, version=mpvlib.LISTS):
        with tempfile.TemporaryDirectory() as top:
            for i, who in enumerate(vendors):
                os.makedirs(f"{top}/renderD{128 + i}/device")
                with open(f"{top}/renderD{128 + i}/device/vendor", "w") as f:
                    f.write(who + "\n")
            os.makedirs(f"{top}/card0-eDP-1")
            with mock.patch.object(mpvlib, "DRM", top):
                return mpvlib.decoders(version)

    def test_the_small_one_first(self):
        intel, amd, nvidia, as_it_was = "0x8086", "0x1002", "0x10de", {"hwdec": "auto-copy-safe"}
        for vendors, node in (((intel, nvidia), 128), ((nvidia, intel), 129), ((nvidia, amd), 129)):
            self.assertEqual(self.order(*vendors), {"hwdec": "vaapi-copy,auto-copy-safe", "vaapi-device": f"/dev/dri/renderD{node}"})
        for vendors in ((), (nvidia,), (intel,), (amd,)):  # nothing to choose
            self.assertEqual(self.order(*vendors), as_it_was)
        self.assertEqual(self.order(intel, nvidia, version=mpvlib.LISTS - 1), as_it_was)  # an mpv that would take the list for one odd name


@unittest.skipUnless(mpvlib.lib(), "needs libmpv")
class RealMpv(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg") and T.SCREEN, "needs ffmpeg")
    def test_every_look_and_sound_plays(self):
        """mpv takes a filter it doesn't understand, and then nothing plays any more. So here's every choice, and both ends of every slider."""
        from pages import tvset
        top, store = tempfile.mkdtemp(), {}
        self.addCleanup(shutil.rmtree, top)
        f = os.path.join(top, "a.mkv")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=0x806040:size=96x54:duration=30", "-f", "lavfi", "-i", "sine=300:duration=30", f], check=True)
        news, page = [], types.SimpleNamespace()
        p = mpvlib.Player(96, 54, lambda: None, lambda *a: news.append(a), ao="null")
        self.addCleanup(p.close)

        def until(ok):
            end = time.time() + 10
            while not ok() and time.time() < end:
                time.sleep(0.01)
            return ok()

        def middle():
            into = bytearray(96 * 54 * 4)
            until(lambda: p.take(into) and any(into))
            return tuple(into[96 * 27 * 4 + 192:][:3])[::-1]
        with mock.patch.object(su, "conf_get", lambda k, d=None: store.get(k, d)):
            seen = {}
            by = [{}] + [{k: v} for k, *_x in tvlook.SLIDERS for v in (-10, 10)] + [{k: v for k, *_x in tvlook.SLIDERS} for v in (-10, 10)]
            for look, some in [(k, {}) for k in tvlook.LOOKS] + [("", x) for x in by] + [("night", by[-2]), ("worn", by[-1])]:
                store["tv_picture"] = {"all": {"look": look, "by": {look: some}}}
                p.put("vf", tvlook.picture_chain(4))
                n = p.play(f)
                self.assertTrue(until(lambda n=n: any(x[1] == n for x in news)))
                self.assertIn(("playing", n), news, (look, some))
                time.sleep(0.05)
                seen[look, tuple(some.items())] = middle()
                self.assertAlmostEqual(p.aspect, 96 / 54, 2)
            plain = seen["", ()]
            self.assertGreater(seen["", (("bright", 10),)][0], plain[0] + 20)
            self.assertLess(seen["", (("bright", -10),)][0], plain[0] - 20)
            grey = seen["", (("color", -10),)]
            self.assertLess(max(grey) - min(grey), 8)
            warm, cold = seen["", (("warm", 10),)], seen["", (("warm", -10),)]
            self.assertTrue(warm[0] - warm[2] > plain[0] - plain[2] > cold[0] - cold[2])
            p.put("vf", "")
            for voices in tvlook.VOICES:
                for tone in ({}, {"tv_bass": 4, "tv_treble": 4}, {"tv_bass": -4, "tv_treble": -4}):
                    for speaker in (False, True):
                        store.clear()
                        store.update(tone, tv_voices=voices, tv_speaker=speaker)
                        p.put("af", tvset.TvPage._chain(page))
                        n = p.play(f)
                        self.assertTrue(until(lambda n=n: any(x[1] == n for x in news)))
                        self.assertIn(("playing", n), news, store)
                        self.assertTrue(until(lambda: "lavfi" in p._get("af") and float(p._get("audio-pts") or 0) > 0), store)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_english_comes_out(self):
        top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, top)

        def made(name, *langs):
            f, sound = os.path.join(top, name), [x for i in range(len(langs)) for x in ("-f", "lavfi", "-i", f"sine={300 + 300 * i}:duration=4")]
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:duration=4", *sound, *[x for i in range(len(langs) + 1) for x in ("-map", str(i))],
                            *[x for i, k in enumerate(langs) for x in (f"-metadata:s:a:{i}", f"language={k}")], "-disposition:a:0", "default", f], check=True)
            return f
        three, one, news = made("three.mkv", "spa", "fre", "eng"), made("one.mkv", "spa"), []
        p = mpvlib.Player(64, 48, lambda: None, lambda *a: news.append(a), ao="null", speak="en")

        def until(ok):
            end = time.time() + 10
            while not ok() and time.time() < end:
                time.sleep(0.02)
            return ok()

        def play(f):
            n = p.play(f)
            self.assertTrue(until(lambda: ("playing", n) in news))
        try:
            play(three)
            self.assertTrue(until(lambda: p._get("current-tracks/audio/lang") == "eng"))
            play(one)            # the number the last one had isn't in here
            self.assertTrue(until(lambda: p._get("current-tracks/audio/lang") == "spa"))
            self.assertTrue(p.foreign)
            play(three)
            self.assertTrue(until(lambda: p._get("current-tracks/audio/lang") == "eng"))
            p.want_audio("fr")   # while it plays
            self.assertTrue(until(lambda: p._get("current-tracks/audio/lang") == "fre"))
            self.assertEqual(p.hear(1), three)
            self.assertTrue(until(lambda: p._get("current-tracks/audio/lang") == "spa"))
            play(three)          # and it's kept
            self.assertTrue(until(lambda: p._get("current-tracks/audio/lang") == "spa"))
        finally:
            p.close()

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_subtitle_files_and_sizes(self):
        top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, top)

        def words(name, said):
            f = os.path.join(top, name)
            os.makedirs(os.path.dirname(f), exist_ok=True)
            with open(f, "w") as o:
                o.write("".join(f"{i + 1}\n00:00:{i:02},000 --> 00:00:{i:02},900\n{said}\n\n" for i in range(20)))
            return f
        inside, film = words("in/in.srt", "inside"), os.path.join(top, "Film.mkv")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:duration=20", "-i", inside, "-map", "0", "-map", "1", "-metadata:s:s:0", "language=eng", film], check=True)
        folder, yours, news = words("Subs/2_English.srt", "folder"), words("elsewhere/mine.srt", "mine"), []
        p = mpvlib.Player(64, 48, lambda: None, lambda *a: news.append(a), ao="null", subs=True, speak="en")

        def until(ok):
            end = time.time() + 10
            while not ok() and time.time() < end:
                time.sleep(0.02)
            return ok()

        def play():
            n = p.play(film)
            self.assertTrue(until(lambda: ("playing", n) in news))
        said = lambda what: until(lambda: p._get("sub-text") == what)  # noqa: E731
        try:
            play()
            self.assertTrue(said("inside"))
            p.want_read(first="file")
            self.assertTrue(said("folder"))
            self.assertEqual(p.reads(), (folder, [(1, "English · inside the file"), (folder, "2_English.srt")]))
            self.assertFalse(p.show(film + ".nothing.srt"))
            self.assertTrue(p.show(yours) and said("mine"))
            p.shift(-1.5)
            play()                # and it's kept
            self.assertTrue(said("mine") and float(p._get("sub-delay")) == -1.5)
            self.assertTrue(p.show(None) and said("folder"))
            self.assertEqual(p.own, {film: {"shift": -1.5}})
            late = words("Film.en.srt", "just got it")       # one that came while it plays
            self.assertTrue(p.look_again(late) and p.show(late) and said("just got it"))
            words("Film.en.srt", "another one")              # and then other words in it
            self.assertTrue(p.look_again(late) and said("another one"))
            os.remove(late)
            wide = bytearray(128 * 72 * 4)
            self.assertFalse(p.take(wide))
            p.size(128, 72)
            self.assertTrue(until(lambda: p.take(wide)) and any(wide))
        finally:
            p.close()

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_going_somewhere_else_in_it(self):
        top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, top)
        film, news = os.path.join(top, "a.mkv"), []
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:duration=60", "-f", "lavfi", "-i", "sine=duration=60", film], check=True)
        p = mpvlib.Player(64, 48, lambda: None, lambda *a: news.append(a), ao="null")

        def until(ok):
            end = time.time() + 10
            while not ok() and time.time() < end:
                time.sleep(0.02)
            return ok()
        try:
            for start in (0.0, 0.5):      # (the same file again: its length didn't change, and we still know it)
                n = p.play(film, start)
                self.assertTrue(until(lambda n=n: ("playing", n) in news))
                self.assertAlmostEqual(p.long, 60, delta=0.5)
                self.assertAlmostEqual(p.aspect, 4 / 3, delta=0.01)
                self.assertAlmostEqual(p.at, 60 * start, delta=2)
            p.put("pause", "yes")
            for to, rough in ((40, False), (20, True), (3, False)):
                news.clear()
                p.seek(to, rough)
                self.assertTrue(until(lambda: ("playing", n) in news))  # also while it's paused
                self.assertAlmostEqual(p.at, to, delta=11 if rough else 0.2)
            p.put("pause", "no")
            self.assertTrue(until(lambda: p.at > 4))
        finally:
            p.close()

    @unittest.skipUnless(T.SCREEN, "needs a screen")
    def test_the_sounds_of_the_set(self):
        from pages import tvset
        news = []
        p = mpvlib.Player(64, 48, lambda: None, lambda *a: news.append(a), ao="null")
        try:
            for what in (tvset.CLICK_ON, tvset.NOISE, tvset.CLICK_OFF):
                n = p.play(what)
                end = time.time() + 10
                while not any(x[1] == n for x in news) and time.time() < end:
                    time.sleep(0.02)
                self.assertEqual([x for x in news if x[1] == n][:1], [("playing", n)], what[:40])
        finally:
            p.close()

    def test_pictures_and_news(self):
        got, news = [], []
        p = mpvlib.Player(64, 48, lambda: got.append(1), lambda *a: news.append(a), ao="null")
        try:
            a, b = p.play("/nowhere/x.mkv"), None
            T_end = time.time() + 10
            while not news and time.time() < T_end:
                time.sleep(0.02)
            b = p.play("av://lavfi:testsrc=size=64x48:duration=1")
            while ("over", b) not in news and time.time() < T_end:
                time.sleep(0.02)
            px = bytearray(64 * 48 * 4)
            p.take(px)
        finally:
            p.close()
        self.assertEqual(news, [("bad", a), ("playing", b), ("over", b)])
        self.assertTrue(got and any(px))
        p.play("x")  # after it's closed: nothing, and no crash


if __name__ == "__main__":
    unittest.main()
