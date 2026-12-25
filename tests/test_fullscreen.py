"""python3 -m unittest discover tests   (the full screen: the tabs come along, everything gets bigger, and the window comes back as it was.
Needs a screen; skipped without one)"""
import os
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import test_home_window as T  # noqa: E402

if T.SCREEN:
    from gi.repository import Gdk, Gtk

    import sysutil as su
    import techstation as ts
    import ui


@unittest.skipUnless(T.SCREEN, "needs a screen")
class Zoom(unittest.TestCase):
    def tearDown(self):
        ui.set_zoom(1.0)

    def test_how_big(self):
        self.assertEqual(ui.zoom_for(1366, 768), 1)      # never smaller
        self.assertEqual(ui.zoom_for(1920, 1080), 1.27)
        self.assertEqual(ui.zoom_for(3440, 1440), 1.69)  # a very wide one goes by its height
        self.assertEqual(ui.zoom_for(7680, 4320), ui.MOST_ZOOM)

    def test_the_style_grows_but_thin_lines_stay_thin(self):
        css = b".a { border: 1px solid #101010; padding: 10px 0px; font-size: 90%; }"
        self.assertEqual(ui.zoomed(css), css)
        ui.set_zoom(2.0)
        self.assertEqual(ui.zoomed(css), b".a { border: 1px solid #101010; padding: 20px 0px; font-size: 90%; }")
        for sheet in (ui.sized_css(), ui.full_css(3840), ui.lamps((1, 2, 3), (4, 5, 6))):  # GTK can read all of it
            Gtk.CssProvider().load_from_data(sheet)
        self.assertIn(b"font-size: ", ui.sized_css())

    def test_icons_follow(self):
        icon = ui.Icon("lamp", 20)
        ui.set_zoom(1.5)
        self.assertEqual((icon.size, icon.get_size_request()[0]), (20, 30))
        icon.resize(10)
        self.assertEqual(icon.get_size_request()[0], 15)
        ui.set_zoom(1.0)
        self.assertEqual(icon.get_size_request()[0], 10)


@unittest.skipUnless(T.SCREEN, "needs a screen")
class Full(unittest.TestCase):
    """The real window around some empty pages. There's no window manager here, so we say ourselves that the screen is full."""

    def setUp(self):
        self.store = {}
        for obj, name, new in ((su, "conf_get", lambda k, d=None: self.store.get(k, d)), (su, "conf_set", self.store.__setitem__)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        app = Gtk.Application()
        app.say, app.open_page = lambda text: self.win.foot.set_text(text), lambda *_: None
        app.pages = []
        for pid in ("home", "media", "lab", "settings", "drives"):
            p = ui.Page(app)
            p.id, p.title, p.door, p.fill = pid, pid, {}, lambda: None
            app.pages.append(p)
        ui.install_css()
        self.win = ts.Window(app)
        self.addCleanup(self.win.destroy)
        self.addCleanup(ui.set_zoom, 1.0)
        self.win.show_page("home")
        T.until(lambda: self.win.find.get_allocated_width() > 1)

    def be(self, full):
        self.win._state(self.win, types.SimpleNamespace(new_window_state=Gdk.WindowState.FULLSCREEN if full else Gdk.WindowState(0)))

    def order(self, bar):
        return [w for w in bar.get_children() if w is not self.win.find]

    def key(self, val, state=0):
        return self.win._win_keys(self.win, types.SimpleNamespace(keyval=val, state=Gdk.ModifierType(state), is_modifier=False))

    def test_the_tabs_and_the_search_come_along(self):
        w = self.win
        before = self.order(w.bar)
        for _ in range(2):  # and twice is the same as once
            self.be(True)
            self.assertIs(w.full_bar.get_custom_title(), w.find)
            self.assertTrue(all(x.get_ancestor(Gtk.HeaderBar) is w.full_bar for x in (w.rooms["lab"], w.full_btn, w.pin_btn, w.upd_btn, w.now)))
            self.assertTrue(w.full_bar.get_visible() and w.now.get_visible() and w.get_style_context().has_class("full"))
            self.be(False)
            self.assertIs(w.bar.get_custom_title(), w.find)
            self.assertEqual(self.order(w.bar), before)
            self.assertFalse(w.full_bar.get_visible() or w.get_style_context().has_class("full") or w._tick)
            self.assertEqual(ui.ZOOM, 1)

    def test_what_you_typed_stays(self):
        self.win.find.set_text("wifi")
        self.be(True)
        self.assertEqual(self.win.find.get_text(), "wifi")

    def test_the_switch_for_bigger(self):
        with mock.patch.object(ui, "zoom_for", lambda *_: 1.5):
            self.be(True)
            self.assertEqual(ui.ZOOM, 1.5)
            self.store["full_big"] = False
            self.win.fit_screen()
            self.assertEqual(ui.ZOOM, 1)

    def test_words_at_the_bottom(self):
        w = self.win
        self.be(True)
        self.assertFalse(w.foot.get_visible())
        w.foot.set_text("Saved.")
        self.assertTrue(w.foot.get_visible() and w._quiet)
        w._foot_done()
        self.assertFalse(w.foot.get_visible())
        self.be(False)
        self.assertTrue(w.foot.get_visible() and w.bottom.get_parent() is w.main)

    def test_keys(self):
        w, did = self.win, []
        w.fullscreen, w.unfullscreen = lambda: did.append("full"), lambda: did.append("window")
        self.assertFalse(self.key(Gdk.KEY_Escape))  # in a window it means nothing
        self.key(Gdk.KEY_F11)
        self.be(True)
        w.find.grab_focus()
        self.assertFalse(self.key(Gdk.KEY_Escape))  # it's for the search box
        w.set_focus(None)
        self.key(Gdk.KEY_Escape)
        self.key(Gdk.KEY_F11)
        self.assertEqual(did, ["full", "window", "window"])
        w.show_page("media")
        self.assertTrue(self.key(Gdk.KEY_F11, Gdk.ModifierType.SHIFT_MASK))  # dims there, and never makes it a window
        self.assertEqual(len(did), 3)

    def test_opens_full_screen_if_you_want(self):
        w, did = self.win, []
        w.fullscreen = lambda: did.append("full")
        w.hide()
        w.show_page("home")
        self.assertEqual(did, [])
        w.hide()
        self.store["start_full"] = True
        w.show_page("home")
        w.show_page("drives")
        self.assertEqual(did, ["full"])


if __name__ == "__main__":
    unittest.main()
