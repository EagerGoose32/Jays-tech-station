"""python3 -m unittest discover tests   (Settings: the ways into it and back. Needs a screen; skipped without one)"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import test_fullscreen as F  # noqa: E402
import test_home_window as T  # noqa: E402

if T.SCREEN:
    from gi.repository import Gdk


@unittest.skipUnless(T.SCREEN, "needs a screen")
class WaysIn(unittest.TestCase):
    """The real window around some empty pages."""
    setUp, key = F.Full.setUp, F.Full.key

    def here(self):
        return self.win.stack.get_visible_child_name()

    def lit(self, b):
        return b.get_style_context().has_class("here")

    def comma(self):
        return self.key(Gdk.KEY_comma, Gdk.ModifierType.CONTROL_MASK)

    def test_the_gear_brings_you_back(self):
        w = self.win
        for start in ("drives", "media", "home"):
            w.show_page(start)
            self.assertFalse(self.lit(w.gear) or self.lit(w.side_set))
            self.assertEqual(w.gear.get_tooltip_text(), "Settings (Ctrl+,)")
            w.gear.clicked()
            self.assertEqual(self.here(), "settings")
            self.assertTrue(self.lit(w.gear) and self.lit(w.side_set))
            self.assertIn(f"Back to {start}", w.gear.get_tooltip_text())
            w.show_page("settings")  # asked for again: that's still not where you came from
            w.gear.clicked()
            self.assertEqual(self.here(), start)

    def test_the_keyboard(self):
        self.win.show_page("drives")
        self.assertFalse(self.key(Gdk.KEY_comma))  # you're just typing one
        self.assertTrue(self.comma())
        self.assertEqual(self.here(), "settings")
        self.assertTrue(self.comma())
        self.assertEqual(self.here(), "drives")

    def test_from_the_search_results(self):
        """The gear goes to Settings, also if that's the page behind what you're looking for."""
        w = self.win
        w.show_page("settings")
        w.find.set_text("drives")
        w._find_changed()
        self.assertEqual(w.view.get_visible_child_name(), "results")
        w.gear.clicked()
        self.assertEqual((self.here(), w.view.get_visible_child_name(), w.find.get_text()), ("settings", "pages", ""))

    def test_the_page_list_has_it(self):
        w = self.win
        w.show_page("drives")
        self.assertTrue(w.side_set.get_mapped())
        w.side_set.clicked()
        self.assertEqual(self.here(), "settings")
        w.show_list(False)
        self.assertFalse(w.side_set.get_mapped())  # the gear is still there

    def test_started_on_settings(self):
        """Nowhere to go back to: then it's Home."""
        self.win._before = None
        self.win.stack.set_visible_child_name("settings")
        self.win._before = None
        self.win.gear.clicked()
        self.assertEqual(self.here(), "home")


if __name__ == "__main__":
    unittest.main()
