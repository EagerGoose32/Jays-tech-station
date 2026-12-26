"""python3 -m unittest discover tests   (bars and sliders keep their shape. Needs a screen; skipped without one)"""
import os
import sys
import time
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


@unittest.skipUnless(SCREEN, "needs a screen")
class TheLight(unittest.TestCase):
    def test_you_can_see_it_and_it_is_only_worked_out_once(self):
        """It's drawn by hand, behind the page. A background on the page itself would hide it."""
        import ui
        ui.install_css()
        win, room = Gtk.Window(default_width=900, default_height=600), ui.page_box()
        ui.cls(room, "lamp")
        win.add(room)
        self.addCleanup(win.destroy)
        light = ui.Light(room)
        light.set(part="evening")
        win.show_all()

        def spot(x, y):
            end = time.time() + 0.8
            while time.time() < end:
                while Gtk.events_pending():
                    Gtk.main_iteration()
                time.sleep(0.01)
            return tuple(Gdk.pixbuf_get_from_window(win.get_window(), x, y, 1, 1).get_pixels()[:3])
        warm, made = spot(180, 8), light._made
        self.assertGreater(warm[0], 0x15 + 15)
        room.queue_draw()
        self.assertEqual(spot(180, 8), warm)
        self.assertIs(light._made, made)
        light.set(ui.lamps((40, 90, 255), (40, 90, 255)))
        blue = spot(180, 8)
        self.assertGreater(blue[2], blue[0] + 15)
        self.assertIsNone(light._t0)  # done fading, so it's not drawing all the time


if __name__ == "__main__":
    unittest.main()
