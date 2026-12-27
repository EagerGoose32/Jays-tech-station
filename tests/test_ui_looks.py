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


def contrast(a, b):
    """How well you can tell two colors apart, 1 to 21. Letters need 4.5 (WCAG AA)."""
    def light(c):
        some = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        return sum(k * (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4) for k, v in zip((0.2126, 0.7152, 0.0722), some))
    a, b = sorted((light(a), light(b)), reverse=True)
    return (a + 0.05) / (b + 0.05)


@unittest.skipUnless(SCREEN, "needs a screen")
class ForEveryone(unittest.TestCase):
    def test_you_can_read_every_accent_color(self):
        import ui
        for name, main, _bright, hover, dark, _edge, light in ui.ACCENTS.values():
            for a, b in (("#ffffff", main), ("#ffffff", hover), (light, dark), (light, "#151012")):
                self.assertGreaterEqual(contrast(a, b), 4.5, (name, a, b))

    def test_every_control_has_a_name(self):
        import ui
        said = lambda w: w.get_accessible().get_name() or ""  # noqa: E731
        sw, pick, both = Gtk.Switch(), ui.combo([("a", "One"), ("b", "Two")], "a"), ui.hbox(Gtk.Switch(), ui.button("Set up…", print))
        rows = [ui.setting_row("Night light", sw, "Warmer in the evening"), ui.setting_row("Speed", pick), ui.setting_row("Fan", both)]
        self.assertEqual((said(sw), sw.get_accessible().get_description()), ("Night light", "Warmer in the evening"))
        toggle = ui._inside(pick)[0]
        self.assertEqual(said(toggle), "Speed: One")
        pick.set_active_id("b")
        self.assertEqual(said(toggle), "Speed: Two")
        self.assertEqual([said(w) for w in both.get_children()], ["Fan", "Set up…"])
        # what isn't in a row
        play, find, bare, own = Gtk.Button(), Gtk.Entry(placeholder_text="Find a show"), Gtk.SpinButton(), Gtk.Switch()
        play.set_tooltip_text("Pause")
        ui.describe(own, "Mine")
        rows.append(ui.vbox(play, find, ui.hbox(ui.label("Minutes"), bare), ui.hbox(ui.label("Not this"), own)))
        rows[-1].show_all()
        ui.name_all(rows[-1])
        self.assertEqual([said(w) for w in (play, find, bare, own)], ["Pause", "Find a show", "Minutes", "Mine"])
        play.set_tooltip_text("Play")
        self.assertEqual(said(play), "Play")

    def test_contrast_and_calm(self):
        import sysutil as su
        import ui
        store, before = {}, su.conf_get
        self.addCleanup(lambda: (setattr(su, "conf_get", before), ui.install_css()))
        su.conf_get = lambda k, d=None: store.get(k, d)
        usual, moves = ui.sized_css(), Gtk.Settings.get_default().get_property("gtk-enable-animations")
        self.assertEqual(ui.calm(), not moves)
        store.update(contrast=True, calm=True)
        ui.install_css()                           # (GTK says so if it can't read it)
        self.assertGreater(len(ui.sized_css()), len(usual))
        self.assertTrue(ui.calm() and not Gtk.Settings.get_default().get_property("gtk-enable-animations"))
        store.clear()
        ui.install_css()
        self.assertEqual((ui.sized_css(), Gtk.Settings.get_default().get_property("gtk-enable-animations")), (usual, moves))


if __name__ == "__main__":
    unittest.main()
