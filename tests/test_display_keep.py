"""python3 -m unittest discover tests   (no real screens: what the Display page remembers and when it puts it back)"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
try:
    import gi
    gi.require_version("Gtk", "3.0")
    from pages import display as dp
    import sysutil as su
except (ImportError, ValueError) as e:
    raise unittest.SkipTest(f"needs GTK: {e}")


def out(name, w=1920, h=1080, rate=60.0, x=0, primary=False, on=True, connected=True):
    return {"name": name, "connected": connected, "primary": primary, "on": on, "w": w if on else 0, "h": h if on else 0,
            "x": x, "y": 0, "rot": "normal", "rate": rate if on else None, "gamma": (1.0, 1.0, 1.0), "brightness": 1.0,
            "modes": {"1920x1080": [144.0, 60.0], "1280x720": [60.0]}}


class Keep(unittest.TestCase):
    def setUp(self):
        self.store, self.ran, self.rc = {}, [], 0
        self.outs = [out("eDP-1", primary=True), out("HDMI-0", connected=False, on=False)]
        self.cinnamon, self.night = "a", False

        def run(cmd, **_k):
            self.ran.append(cmd)
            return self.rc, "", ""
        for target, name, new in ((su, "conf_get", lambda k, d=None: self.store.get(k, d)),
                                  (su, "conf_set", self.store.__setitem__), (su, "run", run),
                                  (dp, "parse_xrandr", lambda: self.outs), (dp, "night_light_now", lambda: self.night),
                                  (dp, "_cinnamon_layout", lambda: self.cinnamon)):
            p = mock.patch.object(target, name, new)
            p.start()
            self.addCleanup(p.stop)

    def keep(self, **change):
        cfg = dp.current_cfg(self.outs)
        cfg["eDP-1"].update(change)
        dp.remember_layout(cfg, self.outs)

    def test_layout_comes_back(self):
        self.keep(rate=144.0)
        self.assertEqual(dp.restore(), ["screens"])
        self.assertIn("144.00", self.ran[0])

    def test_nothing_to_do_means_no_flicker(self):
        self.keep()
        self.assertEqual((dp.restore(), self.ran), ([], []))

    def test_other_screens_plugged_in(self):
        self.outs = [out("eDP-1", on=False), out("HDMI-0", primary=True)]  # TV only
        dp.remember_layout(dp.current_cfg(self.outs), self.outs)
        self.outs = [out("eDP-1", primary=True), out("HDMI-0", connected=False, on=False)]
        self.assertEqual((dp.restore(), self.ran), ([], []))

    def test_never_everything_off_or_a_missing_mode(self):
        self.keep(rel="off")
        self.assertEqual(dp.restore(), [])
        self.keep(mode="3840x2160")
        self.assertEqual((dp.restore(), self.ran), ([], []))

    def test_cinnamons_own_settings_win(self):
        self.keep(rate=144.0)
        self.cinnamon = "b"
        self.assertEqual(dp.restore(), [])

    def test_dim_and_color_keep_each_other(self):
        dp.set_color("eDP-1", gamma=[1, .9, .8])
        dp.set_color("eDP-1", dim=.6)
        self.assertEqual(self.ran[-1][3:], ["--gamma", "1.00:0.90:0.80", "--brightness", "0.60"])
        self.assertEqual(dp.restore(), ["color on eDP-1"])
        self.night = True
        self.assertEqual(dp.restore(), [])

    def test_back_to_normal_is_forgotten(self):
        dp.set_color("eDP-1", dim=.6)
        dp.set_color("eDP-1", dim=1)
        self.assertEqual(self.store["display_keep"]["color"], {})

    def test_refused_is_not_saved(self):
        self.rc = 1
        self.assertFalse(dp.set_color("eDP-1", dim=.6))
        self.assertNotIn("display_keep", self.store)

    def test_switched_off(self):
        self.keep(rate=144.0)
        self.store["display_keep_on"] = False
        self.assertEqual(dp.restore(), [])
        dp.set_color("eDP-1", dim=.6)
        self.assertEqual(self.store["display_keep"]["color"], {})

    def test_once_per_login(self):
        self.keep(rate=144.0)
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.dict(os.environ, XDG_RUNTIME_DIR=d, XDG_SESSION_ID="3"):
                self.assertEqual((dp.restore_once(), dp.restore_once()), (["screens"], []))
            with mock.patch.dict(os.environ, XDG_RUNTIME_DIR=d, XDG_SESSION_ID="4"):
                self.assertEqual(dp.restore_once(), ["screens"])


if __name__ == "__main__":
    unittest.main()
