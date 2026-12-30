"""python3 -m unittest discover tests   (game controllers, with a pretend one. The moving around needs a screen; skipped without)"""
import os
import sys
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import gi  # noqa: E402

try:
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    SCREEN = Gtk.init_check(None)[0] and Gdk.Screen.get_default() is not None
except (ValueError, ImportError):
    SCREEN = False
import gamepad as gp  # noqa: E402

# how the kernel numbers a DualShock 4: sticks, triggers and d-pad, then the buttons
AXES = [0, 1, 2, 3, 4, 5, 0x10, 0x11]
KEYS = [0x130, 0x131, 0x133, 0x134, 0x136, 0x137, 0x138, 0x139, 0x13A, 0x13B, 0x13C, 0x13D, 0x13E]


def sent(kind, n, value):
    return gp.EVENT.pack(0, value, kind, n)


class Reading(unittest.TestCase):
    def pad(self, brand="playstation"):
        return gp.Pad(AXES, KEYS, brand)

    def test_buttons(self):
        p = self.pad()
        self.assertEqual(p.feed(sent(1, 0, 1) + sent(1, 0, 0) + sent(1, 1, 1)), [("open", True), ("open", False), ("back", True)])
        self.assertEqual(p.feed(sent(1, 6, 1) + sent(1, 99, 1)), [])           # L2, which counts as a lever, and one that isn't there
        self.assertEqual(p.feed(sent(1 | gp.FIRST, 0, 1)), [])                 # already down when we opened it: not a press
        half = sent(1, 0, 1)
        self.assertEqual(p.feed(half[:5]) + p.feed(half[5:]), [("open", True)])  # arrives in pieces

    def test_xbox_has_x_and_y_the_other_way_round(self):
        self.assertEqual(self.pad().feed(sent(1, 2, 1)), [("north", True)])
        self.assertEqual(self.pad("xbox").feed(sent(1, 2, 1)), [("west", True)])

    def test_directions(self):
        p = self.pad()
        self.assertEqual(p.feed(sent(2, 7, 32767) + sent(2, 7, 0)), [("down", True), ("down", False)])
        self.assertEqual(p.feed(sent(2, 0, 12000)), [])                          # a worn stick that drifts
        self.assertEqual(p.feed(sent(2, 0, 25000) + sent(2, 0, 15000) + sent(2, 0, 21000)), [("right", True)])  # one push
        self.assertEqual(p.feed(sent(2, 0, -32767)), [("right", False), ("left", True)])  # all the way across
        self.assertEqual(p.feed(sent(2, 2, 32767)), [("l2", True)])              # a trigger. (More in test_rooms.py)

    def test_a_missed_release_doesnt_stick(self):
        """Linux drops events when we're slow, and then says how everything is now, marked FIRST."""
        p, now = self.pad(), gp.FIRST
        p.feed(sent(2, 7, 32767) + sent(2, 2, 32767) + sent(1, 0, 1))
        self.assertEqual(p.feed(sent(2 | now, 7, 0) + sent(2 | now, 2, -32767) + sent(1 | now, 0, 0)),
                         [("down", False), ("l2", False), ("open", False)])
        self.assertEqual(p.feed(sent(2 | now, 7, 0) + sent(1 | now, 0, 0)), [])  # only once
        self.assertEqual(p.feed(sent(2 | now, 7, 32767) + sent(1 | now, 0, 1)), [])  # and it never presses anything

    def test_a_trigger_that_presses_itself(self):
        """A broken D-pad that leaks into L2: over half way for a few ms, again and again."""
        def pull(p, when, ms, axis=2):
            return p.feed(gp.EVENT.pack(when, 32767, 2, axis) + gp.EVENT.pack((when + ms) & 0xFFFFFFFF, -32767, 2, axis))
        p = self.pad()
        for i in range(9):
            pull(p, i * 200, 90)                     # quick, but a finger
        self.assertFalse(p.worn("l2"))
        pull(p, 5000, 8)
        pull(p, 0xFFFFFFFC, 8)                       # the kernel's clock goes round
        self.assertEqual((p.worn("l2"), p.lasted["l2"]), (False, 8))
        pull(p, 6000, 3)
        self.assertEqual((p.worn("l2"), p.worn("r2")), (True, False))

    def test_options_is_for_the_full_screen(self):
        self.assertEqual(self.pad().feed(sent(1, KEYS.index(0x13B), 1)), [("start", True)])

    def test_a_stick_that_winds(self):
        p = self.pad()
        self.assertEqual(p.feed(sent(2, 3, 32767) + sent(2, 3, 0)), [])        # the right stick to the side does nothing, unless the TV is on
        p.winds = "right"
        self.assertEqual(p.feed(sent(2, 3, 32767) + sent(2, 3, 25000) + sent(2, 3, 0)), [("ahead", True), ("ahead", False)])
        self.assertEqual(p.feed(sent(2, 3, 32767) + sent(2, 3, -32767)), [("ahead", True), ("ahead", False), ("rewind", True)])
        self.assertEqual(p.feed(sent(2, 0, 32767) + sent(2, 0, 0)), [("right", True), ("right", False)])  # the left one is still the volume
        p.winds = ""                                                             # the menu opens meanwhile: you still let go of the same thing
        self.assertEqual(p.feed(sent(2, 3, 0)), [("rewind", False)])
        p.winds = "left"
        self.assertEqual(p.feed(sent(2, 0, -32767) + sent(2, 0, 0)), [("rewind", True), ("rewind", False)])
        self.assertEqual(p.feed(sent(2, 6, 32767) + sent(2, 6, 0)), [("right", True), ("right", False)])  # and the d-pad is
        self.assertEqual(p.feed(sent(2, 1, -32767) + sent(2, 0, 22000)), [("up", True)])  # mostly up
        old = gp.Pad([0, 1, 2, 5, 0x10, 0x11], KEYS, "xbox")                   # there it's on other numbers
        old.winds = "right"
        self.assertEqual(old.feed(sent(2, 2, 32767)), [("ahead", True)])

    def test_scrolling(self):
        p = self.pad()
        p.feed(sent(2, 4, 32767))
        self.assertEqual(p.scroll, 1.0)
        p.feed(sent(2, 4, 900))
        self.assertEqual(p.scroll, 0.0)


def until(ok, wait=4):
    end = time.time() + wait
    while not ok() and time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.005)
    return ok()


@unittest.skipUnless(SCREEN, "needs a screen")
class Nearest(unittest.TestCase):
    def test_straight_ahead_beats_close_by(self):
        import padnav
        spots = {"below": (0, 200, 100, 40), "beside": (300, 60, 100, 40), "right": (150, 0, 100, 40)}
        here = (0, 0, 100, 40)
        self.assertEqual(padnav.nearest(here, spots, "down"), "below")
        self.assertEqual(padnav.nearest(here, spots, "right"), "right")
        self.assertIsNone(padnav.nearest(here, spots, "up"))
        self.assertEqual(padnav.nearest(spots["right"], {"here": here, **spots}, "left"), "here")


@unittest.skipUnless(SCREEN, "needs a screen")
class Moving(unittest.TestCase):
    def setUp(self):
        import padnav
        import sysutil as su
        import ui
        ui.install_css()
        self.store = {}
        for obj, name, new in ((su, "conf_get", lambda k, d=None: self.store.get(k, d)), (su, "conf_set", self.store.__setitem__),
                               (su, "FAKE", "x"), (gp, "nodes", lambda: self.nodes), (gp, "mapper_open", lambda: self.mapper),
                               (gp, "open_pad", self.open_pad)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.nodes, self.mapper, self.ends = ["js0"], False, []
        self.did = []
        w = self.win = Gtk.Window(default_width=700, default_height=500)
        w.stack, w.pages, w.pad_hint, w.pin_btn = Gtk.Stack(), {}, ui.hideable(ui.label("")), Gtk.Button()
        w.go = lambda p: self.did.append("go " + p) or w.stack.set_visible_child_name(p)
        home, page = (Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8) for _ in range(2))
        w.stack.add_named(home, "home")
        w.stack.add_named(ui.scrolled(page), "page")
        home.add(ui.button("only", lambda: self.did.append("only")))
        row = Gtk.Box(spacing=8)
        self.a, self.b = ui.button("A", lambda: self.did.append("A")), ui.button("B", lambda: self.did.append("B"))
        row.add(self.a)
        row.add(self.b)
        self.slider = ui.slider(5, 0, 10, 1, lambda v: self.did.append(v), on_release=True)
        self.combo = ui.combo([("x", "Ex"), ("y", "Why")], "x", lambda v: self.did.append(v))
        self.sw = ui.switch(False)
        self.entry = Gtk.Entry(text="abc")
        for x in (row, self.slider, self.combo, self.sw, self.entry):
            x.set_halign(Gtk.Align.START)
            page.add(x)
        self.far = ui.button("far", lambda: None)
        self.far.set_margin_top(900)
        page.add(self.far)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.pack_start(w.stack, True, True, 0)
        box.pack_start(w.pad_hint, False, False, 0)
        w.add(box)
        w.show_all()
        w.stack.set_visible_child_name("page")
        self.nav = padnav.Nav(None)
        self.top = w
        self.nav.front = lambda: self.top
        self.nav.attach(w)
        until(lambda: self.nav.pads and self.far.get_allocated_width() > 1)
        self.addCleanup(w.destroy)
        self.addCleanup(lambda: (setattr(self, "top", None), self.nav.stop()))

    def open_pad(self, node):
        r, w = os.pipe()
        os.set_blocking(r, False)
        self.ends.append(w)
        return gp.Pad(AXES, KEYS, "playstation", "Pretend", r, node)

    def push(self, *names):
        """Press and let go of buttons, the way they'd arrive."""
        if self.nav.on:
            until(lambda: self.nav.ringed)
        for n in names:
            code = {"down": (2, 7, 32767), "up": (2, 7, -32767), "left": (2, 6, -32767), "right": (2, 6, 32767), "✕": (1, 0, 1),
                    "○": (1, 1, 1)}[n]
            os.write(self.ends[-1], sent(*code) + sent(*code[:2], 0))
            until(lambda: False, 0.25)

    def test_first_press_only_shows_the_ring(self):
        self.push("✕")
        self.assertTrue(until(lambda: self.nav.ringed is self.a))
        self.assertEqual(self.did, [])
        self.assertTrue(self.win.pad_hint.get_visible() and "✕ Open" in self.win.pad_hint.get_text())
        self.push("right", "✕")
        self.assertEqual((self.did, self.nav.ringed), (["B"], self.b))
        self.nav.sleep()
        self.assertFalse(self.win.pad_hint.get_visible() or self.b.get_style_context().has_class("pad-here"))

    def test_slider_switch_and_scrolling_along(self):
        self.push("down", "down")
        self.assertIs(self.nav.ringed, self.slider)
        self.push("right")
        self.assertIs(self.nav.ringed, self.slider)  # nothing to the right, and it doesn't change by accident
        self.assertEqual(self.slider.get_value(), 5)
        self.push("✕", "right", "right", "left", "✕")
        self.assertEqual((self.slider.get_value(), self.did), (6, [6]))  # told once, when you let go
        self.push("down", "down", "✕")
        self.assertTrue(self.sw.get_active())
        self.push("down", "down")
        self.assertIs(self.nav.ringed, self.far)
        self.assertGreater(self.nav.ringed.get_ancestor(Gtk.ScrolledWindow).get_vadjustment().get_value(), 300)
        self.push("up", "up", "up", "up", "up")
        self.assertIn(self.nav.ringed, (self.a, self.b))

    def test_list(self):
        self.push("down", "down", "down", "✕")
        self.assertTrue(until(lambda: self.nav.picker and self.nav.ringed.is_ancestor(self.nav.picker)))
        self.push("down", "✕")
        self.assertEqual((self.did, self.combo.get_active_id(), self.nav.picker), (["y"], "y", None))
        self.assertIs(self.nav.ringed, self.combo)
        self.push("✕", "up", "○")
        self.assertEqual((self.combo.get_active_id(), self.nav.picker), ("y", None))

    def key(self):
        ev = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        ev.window = self.win.get_window()
        ev.set_device(self.win.get_display().get_default_seat().get_keyboard())
        self.win.emit("key-press-event", ev)

    def test_text_box_points_you_to_your_phone(self):
        nav, e = self.nav, self.entry
        self.push("down", "down", "down", "down", "down")
        self.assertIs(nav.ringed, e)
        self.assertIn("✕ Type", self.win.pad_hint.get_text())
        self.assertEqual((nav.tip, e.get_selection_bounds()), (None, ()))  # nothing selected, so nothing gets typed over
        e.set_position(0)
        self.push("✕")
        self.assertTrue(nav.tip.get_mapped())
        self.assertEqual((e.get_position(), self.win.pad_hint.get_text().strip()), (3, "✕ Done"))
        self.key()  # your phone types: that's not you going back to the keyboard
        self.assertTrue(nav.on and nav.held is e)
        self.push("left", "down")
        self.assertEqual((e.get_position(), nav.ringed), (2, e))
        self.push("✕")
        self.assertEqual((nav.tip, nav.held, nav.ringed), (None, None, e))
        self.push("✕")
        self.far.grab_focus()  # Tab, on your phone
        self.assertTrue(until(lambda: nav.tip is None and nav.ringed is self.far))
        self.key()
        self.assertFalse(nav.on)

    def test_a_question_with_a_text_box_starts_there(self):
        d = Gtk.Dialog(title="Rename", transient_for=self.win)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        e = Gtk.Entry()
        d.get_content_area().add(e)
        d.show_all()
        self.addCleanup(d.destroy)
        self.push("✕")
        self.top = d
        self.assertTrue(until(lambda: self.nav.tip and self.nav.held is e))
        d.hide()
        self.top = self.win
        self.assertTrue(until(lambda: self.nav.tip is None))

    def test_what_the_note_says(self):
        from pages import keys
        said = {}
        for name, st in (("off", None), ("alone", {"clients": {}}), ("on", {"clients": {"usb:1": "Pixel 8", "bt:2": "Pixel 8"}})):
            with mock.patch.object(keys, "receiver", lambda st=st: st), mock.patch.object(keys, "installed", lambda: True):
                said[name] = " ".join(keys.where_to_type())
        self.assertIn("isn't running", said["off"])
        self.assertIn("tap Connect", said["alone"])
        self.assertIn("phone Pixel 8 is connected", said["on"])
        with mock.patch.object(keys, "installed", lambda: False):
            self.assertIn("add-ons", keys.where_to_type()[1])

    def test_back_goes_home(self):
        self.push("✕", "○")
        self.assertEqual(self.did, ["go home"])

    def test_a_question_starts_on_cancel_and_hears_the_pad(self):
        import ui
        said = []
        d = ui.question(self.win, "Erase it?")
        no, yes = d.add_button("Cancel", Gtk.ResponseType.CANCEL), d.add_button("Erase", Gtk.ResponseType.OK)

        def ask():
            self.top = d
            said.append(d.run())  # its own loop, started from inside a click
            d.destroy()
            self.top = self.win
        self.a.connect("clicked", lambda *_: ask())
        steps = iter([(self.push, "✕"), (self.push, "✕")])
        GLib.timeout_add(1500, lambda: (self.assertIs(self.nav.ringed, no), os.write(self.ends[-1], sent(1, 0, 1) + sent(1, 0, 0)), False)[2])
        for f, k in steps:
            f(k)
        self.assertTrue(until(lambda: said))
        self.assertEqual(said, [Gtk.ResponseType.CANCEL])
        self.assertIsNotNone(yes)

    def test_leaves_the_pad_alone(self):
        self.mapper = True
        self.nav._look()
        self.assertEqual(self.nav.pads, {})
        self.mapper = False
        self.nav._look()
        self.assertEqual(list(self.nav.pads), ["js0"])
        self.top = None  # another program is in front
        self.assertTrue(self.nav._look() and self.nav.pads)  # or it's the moment between two of our windows
        self.nav.press("open", True, self.nav.pads["js0"])
        self.assertFalse(self.nav.on)  # either way, nothing happens
        self.assertFalse(self.nav._look())
        self.assertEqual((self.nav.pads, self.nav._check), ({}, 0))
        self.top, self.store["pad_nav"] = self.win, False
        self.nav.changed()
        self.assertEqual(self.nav.pads, {})

    def pull(self, ms, axis=2, stamp=None):
        """L2 (or R2, 5) for that long. `stamp`: how long the kernel says it was, if it all arrives at once."""
        now = int(time.monotonic() * 1000) & 0xFFFFFFFF
        down, up = gp.EVENT.pack(now, 32767, 2, axis), gp.EVENT.pack((now + (stamp or ms)) & 0xFFFFFFFF, -32767, 2, axis)
        if stamp:
            os.write(self.ends[-1], down + up)
        else:
            os.write(self.ends[-1], down)
            until(lambda: False, ms / 1000)
            os.write(self.ends[-1], up)
        until(lambda: False, 0.2)

    def test_l2_that_twitches_changes_nothing(self):
        went, said = [], []
        self.nav.app, self.nav._room = types.SimpleNamespace(say=said.append), went.append
        self.win.toggle_full = lambda: None
        self.nav.on, self.nav.pad = True, self.nav.pads["js0"]
        self.pull(150)
        self.pull(150, axis=5)
        self.pull(0, stamp=120)                      # we were busy, but it was a real one
        self.assertEqual(went, [-1, 1, -1])
        for _ in range(12):
            self.pull(0, stamp=6)
        self.assertEqual((went, len(said)), ([-1, 1, -1], 1))
        self.pull(200)                               # by now even a long one isn't trusted
        self.assertEqual(went, [-1, 1, -1])
        self.pull(150, axis=5)                       # R2 is fine
        self.assertEqual((went, self.nav._rooms_by_pad()), ([-1, 1, -1, 1], "R2"))
        self.store["pad_rooms"] = False
        self.pull(150, axis=5)
        self.assertEqual((went[4:], self.nav._rooms_by_pad(), self.nav._squeezed), ([], "", {}))

    def test_unplugged_while_l2_is_down(self):
        went = []
        self.nav._room = went.append
        os.write(self.ends[-1], gp.EVENT.pack(0, 32767, 2, 2))
        self.assertTrue(until(lambda: self.nav._squeezed))
        self.nav.lose("js0")
        until(lambda: False, 0.2)
        self.assertEqual((went, self.nav._squeezed), ([], {}))

    def test_unplugged(self):
        self.push("✕")
        self.nodes = []
        os.close(self.ends[-1])
        self.assertTrue(until(lambda: not self.nav.pads))
        self.assertFalse(self.nav.on)


if __name__ == "__main__":
    unittest.main()
