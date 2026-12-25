"""python3 -m unittest discover tests   (the controller's ring that glides, the page that scrolls along, and the mouse pointer that gets out
of the way. Needs a screen; skipped without one)"""
import os
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import test_controller as C  # noqa: E402

if C.SCREEN:
    from gi.repository import Gdk, GLib, Gtk

    import cairo
    import glide
    import sysutil as su
    import ui


@unittest.skipUnless(C.SCREEN, "needs a screen")
class Gliding(unittest.TestCase):
    def setUp(self):
        self.store = {}
        p = mock.patch.object(su, "conf_get", lambda k, d=None: self.store.get(k, d))
        p.start()
        self.addCleanup(p.stop)
        anim = Gtk.Settings.get_default()
        self.addCleanup(anim.set_property, "gtk-enable-animations", anim.get_property("gtk-enable-animations"))
        anim.set_property("gtk-enable-animations", True)
        ui.install_css()
        w = self.win = Gtk.Window(default_width=500, default_height=400)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.sc = ui.scrolled(self.box)
        over = Gtk.Overlay()
        over.add(self.sc)
        self.a, self.b, self.far = (ui.button(t, lambda: None) for t in ("A", "B", "far"))
        for x in (self.a, self.b, self.far):
            x.set_halign(Gtk.Align.START)
            self.box.add(x)
        self.far.set_margin_top(900)
        self.touched = []
        self.g = glide.Glide(over, self.touched.append)
        w.add(over)
        w.show_all()
        self.addCleanup(w.destroy)
        self.assertTrue(C.until(lambda: self.far.get_allocated_width() > 1))
        self.clock = 1000.0  # ours, so a slow computer doesn't matter
        self.g._now = lambda: self.clock
        self.g._run = lambda: None

    def after(self, ms):
        self.clock += ms
        return self.g._step(None, types.SimpleNamespace(get_frame_time=lambda: self.clock * 1000))

    def spot(self, w):
        a = w.get_allocation()
        return (*w.translate_coordinates(self.g.over, 0, 0), a.width, a.height)

    def test_from_one_button_to_the_next(self):
        g = self.g
        g.go(self.a)
        self.assertLess(g.at[0], self.spot(self.a)[0])  # it lands from a little around it
        self.assertFalse(self.after(500) and self.after(500))
        self.assertEqual(g.at[:4], self.spot(self.a))
        g.go(self.b)
        self.assertEqual(g.at[:4], self.spot(self.a))  # no jump
        self.assertTrue(self.after(glide.GLIDE / 2))
        self.assertTrue(self.spot(self.a)[1] < g.at[1] < self.spot(self.b)[1])
        half = g.at
        g.go(self.a)  # changed your mind halfway: on from there
        self.assertEqual(g.at, half)
        self.after(glide.GLIDE)
        self.assertEqual(g.at[:4], self.spot(self.a))
        self.assertFalse(self.after(1))  # and then it rests, instead of drawing on and on

    def test_the_page_comes_along(self):
        g, adj = self.g, self.sc.get_vadjustment()
        g.go(self.far)
        g.slide(adj, 99999)
        end = adj.get_upper() - adj.get_page_size()
        self.assertEqual((adj.get_value(), g.heading(adj)), (0, end))
        self.after(glide.GLIDE / 2)
        self.assertTrue(0 < adj.get_value() < end)
        self.after(glide.GLIDE)
        self.assertEqual((adj.get_value(), g.adj), (end, None))
        g.slide(adj, 0)
        self.after(20)
        adj.set_value(300)  # something else scrolls it: that wins
        self.after(20)
        self.assertEqual((adj.get_value(), g.adj), (300, None))

    def test_bounce_and_squeeze(self):
        g = self.g
        g.go(self.a)
        self.after(1000)
        rest = g._box()
        g.bump("right")
        self.clock += glide.BUMP / 2
        self.assertGreater(g._box()[0], rest[0] + 5)
        self.after(glide.BUMP)
        g.tap()
        self.clock += glide.TAP / 2
        self.assertLess(g._box()[2], rest[2])
        self.after(glide.TAP)
        self.assertEqual((g._box(), g.tap0, g.bump0), (rest, None, None))

    def test_no_gliding_if_you_dont_want_it(self):
        g, adj = self.g, self.sc.get_vadjustment()
        for how in ("ours", "the desktop's"):
            g.clear()
            self.store["pad_glide"] = how != "ours"
            Gtk.Settings.get_default().set_property("gtk-enable-animations", how == "ours")
            g.go(self.a)
            g.go(self.b)
            self.assertEqual(g.at[:4], self.spot(self.b))
            g.bump("left")
            g.tap()
            self.assertEqual((g.bump0, g.tap0), (None, None))
            g.slide(adj, 100)
            self.assertEqual(adj.get_value(), 100)
            adj.set_value(0)

    def test_it_goes_when_its_button_goes(self):
        self.g.go(self.a)
        self.a.hide()
        self.assertEqual((self.g.w, self.g.at, self.g.area.get_visible(), self.g._sigs), (None, None, False, []))

    def test_it_draws_around_the_button_and_not_in_it(self):
        g = self.g
        g.go(self.b)
        self.after(1000)
        pic = cairo.ImageSurface(cairo.FORMAT_ARGB32, 500, 400)
        g._draw(None, cairo.Context(pic))
        x, y, w, h = self.spot(self.b)
        pic.flush()
        seen = lambda px, py: pic.get_data()[py * pic.get_stride() + px * 4 + 3]  # noqa: E731  (how solid that dot is)
        self.assertEqual((seen(x + w // 2, y + h // 2), seen(x + w // 2, y + h + 60)), (0, 0))
        self.assertGreater(seen(x + w // 2, y + h + 1), 200)
        self.assertGreater(seen(x + w // 2, y + h + 8), 0)

    def test_the_pointer(self):
        g, at = self.g, [100, 100]
        g._mouse = lambda: tuple(at)
        g.pointer(False)
        self.assertTrue(g.glass.get_visible())
        move, click = (types.SimpleNamespace(type=t) for t in (Gdk.EventType.MOTION_NOTIFY, Gdk.EventType.BUTTON_PRESS))
        g._touched(None, move)      # the page moved under it, not the mouse
        at[0] = 102
        g._touched(None, move)      # you bumped into the table
        self.assertEqual((g.glass.get_visible(), self.touched), (True, []))
        at[0] = 130
        g._touched(None, move)
        self.assertEqual((g.glass.get_visible(), self.touched), (False, [False]))
        g.pointer(False)
        g._touched(None, click)
        self.assertEqual((g.glass.get_visible(), self.touched), (False, [False, True]))


@unittest.skipUnless(C.SCREEN, "needs a screen")
class WithTheController(C.Moving):
    """Everything test_controller.py asks of the ring, now with one that glides."""

    def setUp(self):
        real = C.Gtk.Window

        class Window(real):
            def add(self, child):
                over = Gtk.Overlay()
                over.add(child)
                self.glide = glide.Glide(over)
                real.add(self, over)
        with mock.patch.object(C.Gtk, "Window", Window):
            super().setUp()

    def test_it_floats_and_the_pointer_goes(self):
        g = self.win.glide
        self.push("down", "right")
        self.assertIs(g.w, self.nav.ringed)
        self.assertTrue(self.nav.ringed.get_style_context().has_class("pad-glide") and g.glass.get_visible())
        self.nav.sleep()
        self.assertEqual((g.w, g.glass.get_visible()), (None, False))

    def test_another_page(self):
        g = self.win.glide
        self.push("down", "right")
        C.until(lambda: False, 0.4)
        at = g.at
        self.win.stack.set_visible_child_name("home")
        self.assertEqual((g.w, g.at), (None, at))  # it waits there
        self.nav.follow()
        self.assertTrue(C.until(lambda: g.w is self.nav.ringed is not None))

    def test_a_button_outside_of_it(self):
        """In a window the title bar isn't under the ring, and the tabs move there when you leave the full screen."""
        self.push("down")
        b = self.nav.ringed
        self.assertTrue(b.get_style_context().has_class("pad-glide"))
        with mock.patch.object(self.win.glide, "can", lambda _w: False):
            self.nav.ring(self.win, b)
        self.assertTrue(b.get_style_context().has_class("pad-here"))
        self.assertFalse(b.get_style_context().has_class("pad-glide") or self.win.glide.w)

    def test_a_list_that_pops_up_has_its_own(self):
        self.push("down", "down", "down", "✕")
        self.assertTrue(C.until(lambda: self.nav.picker and self.nav.ringed.is_ancestor(self.nav.picker)))
        self.assertIsNone(self.win.glide.w)
        self.assertFalse(self.nav.ringed.get_style_context().has_class("pad-glide"))
        self.push("○")
        self.assertTrue(C.until(lambda: self.win.glide.w is self.combo))


if __name__ == "__main__":
    unittest.main()
