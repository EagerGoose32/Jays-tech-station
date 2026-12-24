"""python3 -m unittest discover tests   (what quitting may cut short, and what the tray says back. No sticks were harmed)"""
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
HELPER = os.path.join(HERE, "..", "root", "jays-tech-station-helper")

# The real helper code, writing a file instead of a stick: a "PROGRESS" line every 0.1 s, then the last byte.
WRITER = """
import importlib.machinery, importlib.util, sys
sys.dont_write_bytecode = True
l = importlib.machinery.SourceFileLoader("ts_helper", sys.argv[1])
hp = importlib.util.module_from_spec(importlib.util.spec_from_loader("ts_helper", l))
l.exec_module(hp)
if sys.argv[3] == "alone":
    sys.stdout = hp.Alone(sys.stdout)
rc = hp.progress_run(["sh", "-c", 'for i in 1 2 3 4 5 6 7 8; do echo "$i bytes"; sleep 0.1; done; echo all > "$0"', sys.argv[2]], 8)
print("Done.", rc)
open(sys.argv[2] + ".after", "w").write(str(rc))
"""


class Writer(unittest.TestCase):
    def leave_halfway(self, how):
        """Start a write, read one line of its progress and vanish, like Tech Station closing. What got written?"""
        with tempfile.TemporaryDirectory() as d:
            to = os.path.join(d, "stick")
            p = subprocess.Popen([sys.executable, "-c", WRITER, HELPER, to, how], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self.assertTrue(p.stdout.readline().startswith(b"PROGRESS 1 8"))
            p.stdout.close()
            rc = p.wait(timeout=20)
            time.sleep(1)  # (whatever it left running)
            return rc, os.path.exists(to), os.path.exists(to + ".after")

    def test_finishes_when_nobody_is_listening(self):
        self.assertEqual(self.leave_halfway("alone"), (0, True, True))

    def test_the_test_can_tell(self):
        """Without it, the write is cut off. If this one starts failing, the test above proves nothing."""
        rc, _written, after = self.leave_halfway("old")
        self.assertNotEqual(rc, 0)
        self.assertFalse(after)

    def test_the_jobs_that_must_finish(self):
        with open(HELPER, encoding="utf-8") as f:
            text = f.read()
        line = next(ln for ln in text.splitlines() if ln.startswith("FINISH = "))
        for verb in ("write-iso", "ventoy", "format", "wipe"):
            self.assertIn(f'"{verb}"', line)
        for verb in ("net-sniff", "net-watch", "net-capture"):  # these have to stop when the app lets go
            self.assertNotIn(f'"{verb}"', line)


try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gtk
    import techstation as ts
    import capture as cap
    import sysutil as su
    import ui
    from pages import boot, display as dp
    from pages.capture import CapturePage
    from pages.drives import DrivesPage
    SCREEN = Gtk.init_check(None)[0] and Gdk.Screen.get_default() is not None
except (ImportError, ValueError):
    SCREEN = False


def page(got=None, **more):
    return types.SimpleNamespace(doing=lambda: got, **more)


@unittest.skipUnless(SCREEN, "needs a screen")
class Asking(unittest.TestCase):
    def setUp(self):
        self.app = ts.App()
        self.asked, self.answer = [], False

        def confirm(_parent, title, text, **kw):
            self.asked.append((title, text, kw))
            return self.answer
        p = mock.patch.object(ui, "confirm", confirm)
        p.start()
        self.addCleanup(p.stop)

    def test_quiet_when_nothing_runs(self):
        self.app.pages = [page(), types.SimpleNamespace()]
        self.assertTrue(self.app.may_stop())
        self.assertEqual(self.asked, [])

    def test_asks_and_says_what_happens(self):
        self.app.pages = [page(("Writing mint.iso", "This carries on.")), page(parts={"b": page(("Backup, 43% done", "This stops."))})]
        self.assertFalse(self.app.may_stop())
        for words in ("Writing mint.iso", "This carries on.", "Backup, 43% done", "This stops."):
            self.assertIn(words, self.asked[0][1])
        self.answer = True
        self.assertTrue(self.app.may_stop())

    def test_a_broken_page_cannot_keep_you_in(self):
        def boom():
            raise RuntimeError("x")
        self.app.pages = [types.SimpleNamespace(id="bad", doing=boom)]
        with mock.patch("builtins.print"):
            self.assertTrue(self.app.may_stop())

    def test_closing_the_window_without_a_tray_asks_too(self):
        self.app.pages = [page(("Backup", "This stops."))]
        hidden, left = [], []
        self.app.leave = lambda: left.append(1)
        win = types.SimpleNamespace(app=self.app, pages={"a": types.SimpleNamespace(hidden=lambda: hidden.append(1))},
                                    hide=lambda: left.append("hid"))
        self.assertTrue(ts.Window._close(win))
        self.assertEqual((hidden, left), ([], []))  # still there, still updating
        self.app.tray = object()
        ts.Window._close(win)
        self.assertEqual((left, len(self.asked)), (["hid"], 1))  # with the tray it only hides: nothing to ask

    def test_tray_answers_out_loud_only_when_the_window_is_away(self):
        said = []
        self.app.notify = lambda nid, title, body, page=None: said.append((nid, title, body))
        foot = types.SimpleNamespace(set_text=lambda _t: None)
        for there, want in ((True, 0), (False, 1)):
            self.app.win = types.SimpleNamespace(foot=foot, get_visible=lambda there=there: there, is_active=lambda: True)
            self.app.tell("Wi-Fi", "The USB adapter isn't plugged in.")
            self.assertEqual(len(said), want)
        self.app.tell("Wi-Fi", "")
        self.assertEqual(said, [("jays-tech-station-tray", "Wi-Fi", "The USB adapter isn't plugged in.")])


@unittest.skipUnless(SCREEN, "needs a screen")
class Menu(unittest.TestCase):
    """The real tray menu with a pretend PC behind it."""

    def setUp(self):
        self.told, self.log = [], []
        wp = types.SimpleNamespace(id="wardrive", on=False, bt_err="")
        wp.running = lambda: wp.on
        wp.toggle = lambda: self.log.append("drive")
        self.display = types.SimpleNamespace(apply_preset=lambda n: self.log.append(n) or f"{n}: screens")
        self.app = types.SimpleNamespace(
            pages=[wp], embeds={}, win=None, said="Pick a Wi-Fi card or Bluetooth adapter first.",
            page=lambda _p: self.display, tell=lambda *a: self.told.append(a), open_page=lambda *_a: None,
            may_stop=lambda: False, leave=lambda: self.log.append("left"), open_hotspot=lambda: None)
        for target, name, new in ((su, "run", lambda cmd, **_k: (1, "", "no such thing")),
                                  (su, "background", lambda work, done=None: done(work())),
                                  (su, "conf_get", lambda _k, d=None: d)):
            p = mock.patch.object(target, name, new)
            p.start()
            self.addCleanup(p.stop)
        tray = ts.Tray.__new__(ts.Tray)
        tray.app = self.app
        self.menu = Gtk.Menu()
        tray._rebuild(self.menu)

    def click(self, text, menu=None):
        for it in (menu or self.menu).get_children():
            if (it.get_label() or "").strip("● ") == text:
                return it.activate()
            if it.get_submenu() and menu is None and any((x.get_label() or "") == text for x in it.get_submenu().get_children()):
                return self.click(text, it.get_submenu())
        self.fail(f"no {text!r} in the menu")

    def test_presets_go_through_the_page_that_asks(self):
        self.click("Gaming")
        self.assertEqual((self.log, self.told), (["Gaming"], [("Display preset", "Gaming: screens")]))

    def test_no_page_no_preset(self):
        self.display = types.SimpleNamespace()
        self.click("Gaming")
        self.assertIn("didn't load", self.told[0][1])

    def test_failures_are_told(self):
        self.click("Performance")
        self.assertEqual(self.told.pop(), ("Power", "Couldn't switch to Performance: no such thing"))
        self.click("Wardriving: start a drive")
        self.assertEqual((self.log, self.told), (["drive"], [("Wardriving", self.app.said)]))

    def test_quit_can_be_refused(self):
        self.click("Quit Tech Station")
        self.assertEqual(self.log, [])
        self.app.may_stop = lambda: True
        self.click("Quit Tech Station")
        self.assertEqual(self.log, ["left"])


@unittest.skipUnless(SCREEN, "needs a screen")
class Screens(unittest.TestCase):
    """The 15 seconds, also for presets."""

    def setUp(self):
        self.ran, self.kept, self.asked, self.answer = [], [], [], False
        self.outs = [{"name": "eDP-1", "connected": True, "primary": True, "on": True, "w": 1920, "h": 1080, "x": 0, "y": 0,
                      "rot": "normal", "rate": 60.0, "gamma": (1.0, 1.0, 1.0), "brightness": 1.0,
                      "modes": {"1920x1080": [144.0, 60.0]}}]
        for target, name, new in ((su, "run", lambda cmd, **_k: self.ran.append(cmd) or (0, "", "")),
                                  (su, "gsettings", lambda _s: None), (su, "conf_get", lambda _k, d=None: d),
                                  (dp, "parse_xrandr", lambda: self.outs), (dp, "set_backlight_pct", lambda _p: None),
                                  (dp, "remember_layout", lambda c, _o: self.kept.append(c)),
                                  (ui, "keep_changes", lambda _w: self.asked.append(1) or self.answer)):
            p = mock.patch.object(target, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.page = dp.DisplayPage.__new__(dp.DisplayPage)
        self.page.app = types.SimpleNamespace(win=None, say=lambda _t: None)
        self.page.reload = lambda: None

    def test_no_answer_goes_back_and_is_not_remembered(self):
        before = dp.build_args(dp.current_cfg(self.outs))
        self.assertIn("screens stay as they were", self.page.apply_preset("Gaming"))
        self.assertEqual((self.asked, self.kept, self.ran[-1]), ([1], [], before))

    def test_keep(self):
        self.answer = True
        self.assertTrue(self.page.apply_preset("Gaming").endswith(", screens"))
        self.assertEqual((len(self.asked), len(self.kept)), (1, 1))

    def test_no_question_when_nothing_changes(self):
        self.outs[0]["rate"] = 144.0
        self.page.apply_preset("Gaming")
        self.assertEqual(self.asked, [])


@unittest.skipUnless(SCREEN, "needs a screen")
class Pages(unittest.TestCase):
    def test_usb_jobs(self):
        p = DrivesPage.__new__(DrivesPage)
        p.job, p.job_name, p.job_alone, p.rescuing = None, "", False, None
        self.assertIsNone(p.doing())
        p.job, p.job_name, p.job_alone = object(), "Writing mint.iso", True
        self.assertEqual(p.doing()[0], "Writing mint.iso")
        self.assertIn("carries on", p.doing()[1])
        stopped = []
        p.cancel = lambda: stopped.append(1)
        p.shutdown()
        self.assertEqual(stopped, [])
        p.job_alone, p.rescuing = False, {"map": "x"}
        self.assertIn("same image file", p.doing()[1])
        p.shutdown()
        self.assertEqual(stopped, [1])

    def test_replay_clips(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(cap, "REPLAY_DIR", d), \
                mock.patch.object(cap, "loopback_off", lambda: None):
            p = CapturePage.__new__(CapturePage)
            p.app = types.SimpleNamespace(say=lambda _t: None)
            p.ff = p.mpv = p.rec_path = None
            p.saving, p._buttons, p._fill_recent = 0, lambda: None, lambda: None
            p.replay_sw = types.SimpleNamespace(get_active=lambda: False)
            p.replay_len = types.SimpleNamespace(get_active_id=lambda: "60")

            def clips():
                for n in ("seg000.ts", "seg001.ts", "list.txt"):
                    open(os.path.join(d, n), "w").close()
                p.mode = "replay"
            clips()
            self.assertEqual(p.doing()[0], "Instant replay")
            p.stop_all()
            self.assertEqual((os.listdir(d), p.doing()), ([], None))
            # pressing Save replay and then switching it off: the clips stay until the replay is made
            clips()
            waiting = []
            with mock.patch.object(su, "background", lambda _w, done: waiting.append(done)):
                p.save_replay()
            p.stop_all()
            self.assertEqual(len(os.listdir(d)), 3)
            waiting[0]((True, "/x/Replay.mp4"))
            self.assertEqual(os.listdir(d), [])

    def test_bios_has_no_later(self):
        labels = []

        def run(d):
            labels.append([b.get_label() for b in d.get_action_area().get_children()])
            return Gtk.ResponseType.CANCEL
        win = Gtk.Window()
        win.app = types.SimpleNamespace(doing=lambda: [("Writing mint.iso", "")])
        self.addCleanup(win.destroy)
        with mock.patch.object(Gtk.MessageDialog, "run", run):
            boot.restart_into(win, "firmware", lambda _t: None)
            boot.restart_into(win, "normal", lambda _t: None)
        self.assertNotIn("Set it, restart later", labels[0])
        self.assertIn("Set it, restart later", labels[1])


if __name__ == "__main__":
    unittest.main()
