"""python3 -m unittest discover tests   (bars and sliders keep their shape. Needs a screen; skipped without one)"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import gi  # noqa: E402

try:
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gtk
    SCREEN = Gtk.init_check(None)[0] and Gdk.Screen.get_default() is not None
except (ValueError, ImportError):
    SCREEN = False


@unittest.skipUnless(SCREEN, "needs a screen")
class Shapes(unittest.TestCase):
    def test_a_bar_stays_thin_next_to_a_button(self):
        import ui
        row, bar, button = Gtk.Box(), ui.level(0.5), Gtk.Button(label="Open")
        button.set_size_request(-1, 40)
        row.pack_start(bar, False, False, 0)
        row.pack_start(button, False, False, 0)
        w = Gtk.OffscreenWindow()
        w.add(row)
        w.show_all()
        while Gtk.events_pending():
            Gtk.main_iteration()
        self.assertGreaterEqual(button.get_allocated_height(), 40)
        self.assertLess(bar.get_allocated_height(), 20)
        w.destroy()


if __name__ == "__main__":
    unittest.main()
