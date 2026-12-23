"""A small line graph of the last hour, drawn with cairo. Point at it to read off any moment."""
import math
import time

import gi

gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gtk, PangoCairo  # noqa: E402

import ui  # noqa: E402

BLUE, ORANGE = "#3987e5", "#d95926"  # told apart with any kind of colour blindness, and never the "bad" red
INK, DIM, GRID, BACK = "#eeeaec", "#a79fab", "#2a272c", "#17151a"
LEFT, RIGHT, TOP, BOTTOM = 40, 52, 10, 22


def rgb(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))


class LineGraph(Gtk.DrawingArea):
    """series: [(name, colour)]. Feed it with show_lines([[run, run…], …]), one list of runs per series,
    where a run is [(when, value), …] and the space between two runs is left empty."""

    def __init__(self, series, lo, hi, unit, step, span=3600, mark=None, height=150):
        super().__init__()
        self.series, self.lo, self.hi, self.unit, self.step, self.span, self.mark = series, lo, hi, unit, step, span, mark
        self.data, self.now, self.at = [[] for _s in series], time.time(), None
        self.set_size_request(-1, height)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("draw", self._draw)
        self.connect("motion-notify-event", lambda _w, e: self._point(e.x))
        self.connect("leave-notify-event", lambda *_: self._point(None))

    def show_lines(self, data, now=None):
        self.data, self.now = data, now or time.time()
        self.queue_draw()

    def _point(self, x):
        self.at = x
        self.queue_draw()
        return False

    # ------------------------------------------------------------ where things go
    def _x(self, when):
        return LEFT + (self.get_allocated_width() - LEFT - RIGHT) * (1 - (self.now - when) / self.span)

    def _y(self, v):
        v = max(self.lo, min(self.hi, v))
        return TOP + (self.get_allocated_height() - TOP - BOTTOM) * (1 - (v - self.lo) / (self.hi - self.lo))

    def _text(self, cr, text, x, y, colour=DIM, anchor=0.0):
        lay = self.create_pango_layout(text)
        fd = self.get_pango_context().get_font_description().copy()
        fd.set_size(int(fd.get_size() * 0.85))
        lay.set_font_description(fd)
        w, h = lay.get_pixel_size()
        cr.set_source_rgb(*rgb(colour))
        cr.move_to(x - w * anchor, y - h / 2)
        PangoCairo.show_layout(cr, lay)
        return w, h

    def _draw(self, _w, cr):
        width, height = self.get_allocated_width(), self.get_allocated_height()
        right, bottom = width - RIGHT, height - BOTTOM
        cr.set_line_width(1)
        v = self.lo
        while v <= self.hi:
            y = math.floor(self._y(v)) + 0.5
            cr.set_source_rgb(*rgb(GRID))
            cr.move_to(LEFT, y)
            cr.line_to(right, y)
            cr.stroke()
            self._text(cr, f"{v:g}{self.unit}", LEFT - 6, y, anchor=1.0)
            v += self.step
        for mins, name in ((60, "1 hour ago"), (30, "30 min ago"), (0, "now")):
            x = self._x(self.now - mins * 60)
            self._text(cr, name, x, bottom + 13, anchor={60: 0.0, 30: 0.5, 0: 1.0}[mins])
        if self.mark:
            value, name = self.mark
            y = math.floor(self._y(value)) + 0.5
            cr.set_dash([4, 4])
            cr.set_source_rgb(*rgb("#6a6470"))
            cr.move_to(LEFT, y)
            cr.line_to(right, y)
            cr.stroke()
            cr.set_dash([])
            self._text(cr, name, right + 6, y)
        if not any(self.data):
            self._text(cr, "Collecting… the line starts in a few seconds.", (LEFT + right) / 2, (TOP + bottom) / 2, anchor=0.5)
            return False
        cr.save()
        cr.rectangle(LEFT, 0, right - LEFT + 6, height)
        cr.clip()
        cr.set_line_width(2)
        cr.set_line_join(1)
        cr.set_line_cap(1)
        for (_name, colour), runs in zip(self.series, self.data):
            cr.set_source_rgb(*rgb(colour))
            for run in runs:
                for i, (t, val) in enumerate(run):
                    (cr.line_to if i else cr.move_to)(self._x(t), self._y(val))
                if len(run) == 1:
                    cr.line_to(self._x(run[0][0]), self._y(run[0][1]))
                cr.stroke()
        cr.restore()
        if self.at is not None and LEFT <= self.at <= right:
            self._readout(cr, bottom, right)
        return False

    def nearest(self, when, reach):
        """[(name, colour, moment, value)] closest to a moment, for the series that have something there."""
        out = []
        for (name, colour), runs in zip(self.series, self.data):
            pts = [p for r in runs for p in r]
            if pts:
                t, v = min(pts, key=lambda p: abs(p[0] - when))
                if abs(t - when) <= reach:
                    out.append((name, colour, t, v))
        return out

    def _readout(self, cr, bottom, right):
        when = self.now - self.span * (1 - (self.at - LEFT) / (right - LEFT))
        hits = self.nearest(when, max(30, self.span / 60))
        if not hits:
            return
        x = self._x(hits[0][2])
        cr.set_line_width(1)
        cr.set_source_rgb(*rgb("#6a6470"))
        cr.move_to(math.floor(x) + 0.5, TOP)
        cr.line_to(math.floor(x) + 0.5, bottom)
        cr.stroke()
        for _n, colour, t, v in hits:
            cr.arc(self._x(t), self._y(v), 6, 0, 2 * math.pi)
            cr.set_source_rgb(*rgb(BACK))
            cr.fill()
            cr.arc(self._x(t), self._y(v), 4, 0, 2 * math.pi)
            cr.set_source_rgb(*rgb(colour))
            cr.fill()
        w, h = 156, 24 + 18 * len(hits)
        bx = x + 12 if x + 12 + w < right else x - 12 - w
        cr.rectangle(bx, TOP, w, h)
        cr.set_source_rgb(*rgb("#1c1a1f"))
        cr.fill_preserve()
        cr.set_source_rgb(*rgb("#3d3843"))
        cr.stroke()
        self._text(cr, time.strftime("%H:%M:%S", time.localtime(hits[0][2])), bx + 10, TOP + 13)
        for i, (name, colour, _t, v) in enumerate(hits):
            y = TOP + 31 + 18 * i
            cr.rectangle(bx + 10, y - 1, 10, 2)
            cr.set_source_rgb(*rgb(colour))
            cr.fill()
            self._text(cr, name, bx + 26, y)
            self._text(cr, f"{v:.0f}{self.unit}", bx + w - 10, y, INK, 1.0)


def key(name, colour):
    """A legend entry: a short line in the series' colour, its name, and room for a note. Returns (box, note label)."""
    dash = Gtk.DrawingArea()
    dash.set_size_request(14, 14)

    def draw(_w, cr):
        cr.set_source_rgb(*rgb(colour))
        cr.rectangle(0, 6, 14, 2)
        cr.fill()
    dash.connect("draw", draw)
    dash.set_valign(Gtk.Align.CENTER)
    note = ui.label("", "dim", "small")
    return ui.hbox(dash, ui.label(name, "small"), note, gap=6), note
