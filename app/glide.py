"""The controller's ring as one thing that glides from button to button, like on a console. It floats above the page. While you use the
controller the mouse pointer is out of the way too, and a nudge of the mouse brings it back."""
import math

import cairo
from gi.repository import Gdk, Gtk

import sysutil as su
import ui

GLIDE, TAP, BUMP = 170, 130, 170  # ms: from one button to the next, the squeeze when you press, and the bounce when there's nowhere to go
LINE, GLOW = 3, 16                # px: how thick the ring is, and how far it shines
SOFT = 10                         # how many layers of shine
FROM = 14                         # px: it lands on its first button from this much around it
AWAY = 9                          # px: how far the bounce goes
MOVED = 4                         # px: less than this is a bump against the table, not you taking the mouse
WAYS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}


def ease(p):
    """Off quickly, and a soft landing."""
    return 1 - (1 - min(1.0, max(0.0, p))) ** 3


def between(a, b, p):
    return tuple(x + (y - x) * p for x, y in zip(a, b))


def color(text):
    return tuple(int(text[i:i + 2], 16) / 255 for i in (1, 3, 5))


def outline(cr, x, y, w, h, r):
    r = max(0, min(r, w / 2, h / 2))
    cr.new_sub_path()
    for i, (cx, cy) in enumerate(((x + w - r, y + r), (x + w - r, y + h - r), (x + r, y + h - r), (x + r, y + r))):
        cr.arc(cx, cy, r, (i - 1) * math.pi / 2, i * math.pi / 2)
    cr.close_path()


class Glide:
    """over: the Gtk.Overlay with everything the ring can go to. woken(clicked): you touched the mouse."""

    def __init__(self, over, woken=lambda clicked: None):
        self.over, self.woken = over, woken
        self.w = None                      # the button it's on, or on its way to
        self.at = self.start = None        # where it is and where it left from: (x, y, wide, high, how round)
        self.t0 = self.tap0 = self.bump0 = None  # when that began, in ms. None: it isn't doing that
        self.way = (0, 0)
        self.adj = self.adj_from = self.adj_to = self.adj_last = self.adj_t0 = None  # the page that's scrolling along
        self._tick, self._sigs, self._drawn = 0, [], None
        self.area = Gtk.DrawingArea(no_show_all=True)
        self.area.set_has_window(False)
        self.area.connect("draw", self._draw)
        over.add_overlay(self.area)
        over.set_overlay_pass_through(self.area, True)
        # a pane of glass over everything while the pointer is hidden, or whatever lies under it would light up and show its tooltip
        self.glass = Gtk.EventBox(visible_window=False, above_child=True, no_show_all=True)
        self.glass.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.SCROLL_MASK |
                              Gdk.EventMask.SMOOTH_SCROLL_MASK)
        for sig in ("motion-notify-event", "button-press-event", "scroll-event"):
            self.glass.connect(sig, self._touched)
        over.add_overlay(self.glass)
        self._spot = None

    # ------------------------------------------------------------ the pointer
    def pointer(self, on):
        """Show the mouse pointer, or put it away."""
        if on == (not self.glass.get_visible()):
            return
        win = self.over.get_toplevel().get_window()
        self._spot = None if on else self._mouse()
        self.glass.set_visible(not on)
        if win:
            win.set_cursor(None if on else Gdk.Cursor.new_from_name(win.get_display(), "none"))

    def _mouse(self):
        return self.over.get_display().get_default_seat().get_pointer().get_position()[1:]

    def _touched(self, _w, ev):
        """The page can move under the mouse, and that looks like the mouse moving. So ask where it really is."""
        clicked = ev.type != Gdk.EventType.MOTION_NOTIFY
        now, was = self._mouse(), self._spot or (0, 0)
        if clicked or math.hypot(now[0] - was[0], now[1] - was[1]) >= MOVED:
            self.pointer(True)
            self.woken(clicked)
        return True

    # ------------------------------------------------------------ where it goes
    def can(self, w):
        return w is not None and w.is_ancestor(self.over)

    def still(self):
        """No gliding: you turned it off, or your desktop has animations off."""
        return not (su.conf_get("pad_glide", True) and Gtk.Settings.get_default().get_property("gtk-enable-animations"))

    def go(self, w):
        """Glide to this button. Pressed again halfway? Then on from where it is now."""
        if w is not self.w:
            new = self.at is None
            self._listen(w)
            self.w, self.bump0 = w, None
            to = self._target()
            if to is None:
                return self.clear()
            if self.still():
                self.at, self.t0 = to, None
            else:
                x, y, wide, high, r = to
                self.start = (x - FROM, y - FROM, wide + 2 * FROM, high + 2 * FROM, r + FROM) if new else self.at
                self.at, self.t0 = self.start, self._now()
            self.area.show()
        self._run()
        self._redraw()

    def clear(self):
        self._listen(None)
        self.w = self.at = self.t0 = self.tap0 = self.bump0 = None
        self._redraw()
        self.area.hide()

    def hold(self):
        """Another page is coming in. Wait where you are, so it can glide on from there."""
        if self.at is not None:
            self._listen(None)
            self.w = self.t0 = self.tap0 = self.bump0 = None
            self._redraw()

    def tap(self):
        """You pressed ✕ on it."""
        if self.w is not None and not self.still():
            self.tap0 = self._now()
            self._run()

    def bump(self, way):
        """Nothing there."""
        if self.w is not None and self.bump0 is None and not self.still():
            self.way, self.bump0 = WAYS[way], self._now()
            self._run()

    def slide(self, adj, to):
        """Scroll there, together with the ring."""
        to = max(adj.get_lower(), min(to, adj.get_upper() - adj.get_page_size()))
        if self.still():
            return adj.set_value(to)
        self.adj, self.adj_from, self.adj_to, self.adj_last, self.adj_t0 = adj, adj.get_value(), to, adj.get_value(), self._now()
        self._run()

    def heading(self, adj):
        """Where this page is, or where it will be once it's done scrolling."""
        return self.adj_to if adj is self.adj else adj.get_value()

    def _listen(self, w):
        """Stay on the button when the page scrolls or moves things over."""
        for obj, sig in self._sigs:
            if obj.handler_is_connected(sig):
                obj.disconnect(sig)
        self._sigs = []
        if w is not None:
            self._sigs = [(w, w.connect("size-allocate", self._shifted)), (w, w.connect("unmap", self._left))]
            sc = w.get_ancestor(Gtk.ScrolledWindow)
            if sc:
                adj = sc.get_vadjustment()
                self._sigs.append((adj, adj.connect("value-changed", self._shifted)))

    def _shifted(self, *_):
        self._run()

    def _left(self, *_):
        self.clear()

    def _target(self):
        if self.w is None or not self.w.get_mapped():
            return None
        at, a = self.w.translate_coordinates(self.over, 0, 0), self.w.get_allocation()
        if not at or a.width < 2:
            return None
        ctx = self.w.get_style_context()
        r = ctx.get_property("border-radius", ctx.get_state())
        return at[0], at[1], a.width, a.height, r or ui.px(8)

    # ------------------------------------------------------------ moving
    def _now(self):
        clock = self.over.get_frame_clock()
        return clock.get_frame_time() / 1000 if clock else 0

    def _run(self):
        if not self._tick and self.over.get_realized():
            self._tick = self.over.add_tick_callback(self._step)

    def _step(self, _w, clock):
        now, busy = clock.get_frame_time() / 1000, False
        if self.adj is not None:
            if abs(self.adj.get_value() - self.adj_last) > 1:  # you scroll it yourself, or the page went somewhere else
                self.adj = None
            else:
                p = (now - self.adj_t0) / GLIDE
                self.adj.set_value(self.adj_from + (self.adj_to - self.adj_from) * ease(p))
                self.adj_last = self.adj.get_value()
                if p >= 1:
                    self.adj = None
                busy = True
        to = self._target()
        if to is not None:
            if self.t0 is not None:
                p = (now - self.t0) / GLIDE
                self.at = between(self.start, to, ease(p))
                self.t0 = self.t0 if p < 1 else None
                busy = True
            else:
                self.at = to
            for name, long in (("tap0", TAP), ("bump0", BUMP)):
                if getattr(self, name) is not None:
                    busy = True
                    if now - getattr(self, name) >= long:
                        setattr(self, name, None)
            self._redraw()
        if busy:
            return True
        self._tick = 0
        return False

    # ------------------------------------------------------------ what it looks like
    def _box(self):
        """Where to draw it now, with the squeeze and the bounce."""
        x, y, w, h, r = self.at
        now, more = self._now(), LINE / 2 + 0.5
        if self.tap0 is not None:
            more -= ui.px(5) * math.sin(math.pi * min(1, max(0, now - self.tap0) / TAP))
        if self.bump0 is not None:
            off = ui.px(AWAY) * math.sin(math.pi * min(1, max(0, now - self.bump0) / BUMP))
            x, y = x + self.way[0] * off, y + self.way[1] * off
        return x - more, y - more, max(4, w + 2 * more), max(4, h + 2 * more), r + more

    def _redraw(self):
        """Only the bit it left and the bit it's on now."""
        new = None
        if self.at is not None:
            x, y, w, h, _r = self._box()
            m = ui.px(GLOW) + LINE
            new = int(x - m), int(y - m), int(w + 2 * m) + 2, int(h + 2 * m) + 2
        for r in (self._drawn, new):
            if r:
                self.area.queue_draw_area(*r)
        self._drawn = new

    def _draw(self, _w, cr):
        if self.at is None:
            return False
        x, y, w, h, _r = self._box()
        seen, m = Gdk.cairo_get_clip_rectangle(cr), ui.px(GLOW) + LINE
        if not seen[0] or seen[1].x >= x + w + m or seen[1].y >= y + h + m or seen[1].x + seen[1].width <= x - m or seen[1].y + seen[1].height <= y - m:
            return False  # something else on the page changed, and the ring isn't there
        sc = self.w and self.w.get_ancestor(Gtk.ScrolledWindow)
        if sc and self.t0 is None:  # scrolled half out of sight: so is the ring
            at = sc.translate_coordinates(self.over, 0, 0)
            if at:
                cr.rectangle(at[0] - ui.px(GLOW), at[1], sc.get_allocated_width() + 2 * ui.px(GLOW), sc.get_allocated_height())
                cr.clip()
        look = ui.ACCENTS.get(su.conf_get("accent", "red"), ui.ACCENTS["red"])
        held = self.w is not None and self.w.get_style_context().has_class("pad-held")
        x, y, w, h, r = self._box()
        cr.save()  # it shines outward only, or it would wash out what's in the button
        cr.set_fill_rule(cairo.FillRule.EVEN_ODD)
        m = ui.px(GLOW) + LINE
        cr.rectangle(x - m, y - m, w + 2 * m, h + 2 * m)
        outline(cr, x, y, w, h, r)
        cr.clip()
        cr.set_source_rgba(*color(look[2]), 0.075 if held else 0.055)
        for i in range(SOFT):  # wide and faint, many times on top of each other
            cr.set_line_width(LINE + 2 * ui.px(GLOW) * ((i + 1) / SOFT) ** 1.4)
            outline(cr, x, y, w, h, r)
            cr.stroke()
        cr.restore()
        cr.set_source_rgba(*((1, 1, 1) if held else color(look[6])), 1)
        cr.set_line_width(LINE)
        outline(cr, x, y, w, h, r)
        cr.stroke()
        return False
