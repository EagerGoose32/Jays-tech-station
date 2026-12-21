"""Blueprint drawing of the Venus: top view + left-side view, every button labeled
with what it does. Click a button (or its label) to pick it."""
import math

import cairo
from gi.repository import Gdk, GLib, Gtk

from mice.venus import protocol as venus

W, H = 1070, 470
RED = (0.898, 0.282, 0.302)
LINE = (0.80, 0.78, 0.82)
DIM = (0.55, 0.52, 0.57)
GRID1 = (0.085, 0.08, 0.095)
GRID2 = (0.12, 0.11, 0.135)
TEXT = (0.93, 0.92, 0.93)
AMBER = (1.0, 0.81, 0.43)


def rrect(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def body_path(cr, cx, top, bot):
    cr.new_path()
    cr.move_to(cx, top)
    cr.curve_to(cx + 100, top + 4, cx + 106, top + 120, cx + 100, top + 205)
    cr.curve_to(cx + 96, top + 320, cx + 72, bot - 2, cx, bot)
    cr.curve_to(cx - 74, bot - 2, cx - 98, top + 320, cx - 104, top + 205)
    cr.curve_to(cx - 110, top + 120, cx - 100, top + 4, cx, top)
    cr.close_path()


def glow(cr, path, rgb, strength=1.0):
    """Soft colored halo around a path (layered strokes, cheap and smooth enough)."""
    for w, a in ((26, 0.05), (18, 0.08), (11, 0.12), (6, 0.22), (3, 0.5)):
        path()
        cr.set_source_rgba(*rgb, a * strength)
        cr.set_line_width(w)
        cr.stroke()


class MouseView(Gtk.DrawingArea):
    def __init__(self, on_pick):
        super().__init__()
        self.on_pick = on_pick
        self.buttons = list(venus.FACTORY)
        self.selected = 6
        self.hover = None
        self.changed = set()
        self.glow_rgb = None     # lighting color, shown as a halo on the top view
        self.hits = []          # (slot, x, y, w, h) in design coordinates
        self.scale = 1.0
        self.off = (0, 0)
        self.set_size_request(720, 360)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("draw", self.on_draw)
        self.connect("button-press-event", self.on_click)
        self.connect("motion-notify-event", self.on_motion)
        self.connect("leave-notify-event", lambda *_: self._set_hover(None))

    # ---------------------------------------------------------------- input
    def _to_design(self, ex, ey):
        return (ex - self.off[0]) / self.scale, (ey - self.off[1]) / self.scale

    def _hit(self, ex, ey):
        x, y = self._to_design(ex, ey)
        for slot, hx, hy, hw, hh in reversed(self.hits):
            if hx <= x <= hx + hw and hy <= y <= hy + hh:
                return slot
        return None

    def on_click(self, _w, e):
        s = self._hit(e.x, e.y)
        if s is not None:
            self.selected = s
            self.queue_draw()
            self.on_pick(s)
        return True

    def _set_hover(self, s):
        if s != self.hover:
            self.hover = s
            win = self.get_window()
            if win:
                cur = Gdk.Cursor.new_from_name(self.get_display(), "pointer" if s is not None else "default")
                win.set_cursor(cur)
            self.queue_draw()

    def on_motion(self, _w, e):
        self._set_hover(self._hit(e.x, e.y))

    def update(self, buttons, changed=()):
        self.buttons = list(buttons)
        self.changed = set(changed)
        self.queue_draw()

    # ---------------------------------------------------------------- drawing helpers
    def _short(self, slot):
        return venus.describe(self.buttons[slot])[1]

    def _state_color(self, slot):
        if slot == self.selected:
            return RED
        if slot == self.hover:
            return (1, 1, 1)
        return LINE

    def _button_shape(self, cr, slot, draw_path, fill_alpha=0.10):
        draw_path()
        col = self._state_color(slot)
        if slot == self.selected:
            cr.set_source_rgba(*RED, 0.28)
        elif slot == self.hover:
            cr.set_source_rgba(1, 1, 1, 0.10)
        else:
            cr.set_source_rgba(*LINE, fill_alpha * 0.4)
        cr.fill_preserve()
        cr.set_source_rgb(*col)
        cr.set_line_width(2.0 if slot in (self.selected, self.hover) else 1.3)
        cr.stroke()

    def _text(self, cr, s, x, y, size=12, color=TEXT, bold=False, align="left", mono=False, maxw=None):
        cr.select_font_face("Monospace" if mono else "Sans", cairo.FONT_SLANT_NORMAL,
                            cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(size)
        ext = cr.text_extents(s)
        while maxw and ext.width > maxw and size > 7:
            size -= 0.5
            cr.set_font_size(size)
            ext = cr.text_extents(s)
        if maxw and ext.width > maxw:
            while len(s) > 2 and cr.text_extents(s + "…").width > maxw:
                s = s[:-1]
            s += "…"
            ext = cr.text_extents(s)
        if align == "center":
            x -= ext.width / 2 + ext.x_bearing
        elif align == "right":
            x -= ext.width + ext.x_bearing
        cr.set_source_rgb(*color)
        cr.move_to(x, y)
        cr.show_text(s)
        return ext

    def _callout(self, cr, slot, ax, ay, lx, ly, side):
        """Leader line from the button (ax, ay) to a label box at (lx, ly)."""
        bw, bh = 160, 38
        bx = lx if side == "right" else lx - bw
        col = self._state_color(slot)
        cr.set_source_rgba(*col, 0.85 if slot in (self.selected, self.hover) else 0.45)
        cr.set_line_width(1)
        cr.set_dash([4, 3])
        cr.move_to(ax, ay)
        elbow = lx - 14 if side == "right" else lx + 14
        cr.line_to(elbow, ly + bh / 2)
        cr.line_to(bx if side == "right" else bx + bw, ly + bh / 2)
        cr.stroke()
        cr.set_dash([])
        cr.arc(ax, ay, 2.6, 0, 2 * math.pi)
        cr.fill()
        rrect(cr, bx, ly, bw, bh, 6)
        cr.set_source_rgba(*((0.20, 0.06, 0.07) if slot == self.selected else (0.09, 0.085, 0.10)), 0.95)
        cr.fill_preserve()
        cr.set_source_rgb(*col)
        cr.set_line_width(1.6 if slot in (self.selected, self.hover) else 1)
        cr.stroke()
        name = venus.SLOTS[slot][1].split(" (")[0]
        self._text(cr, name.upper(), bx + 9, ly + 14, 8.5, DIM, mono=True, maxw=bw - 30)
        self._text(cr, self._short(slot), bx + 9, ly + 31, 13, TEXT, bold=True, maxw=bw - 18)
        if slot in self.changed:
            cr.set_source_rgb(*AMBER)
            cr.arc(bx + bw - 10, ly + 10, 3.5, 0, 2 * math.pi)
            cr.fill()
        self.hits.append((slot, bx, ly, bw, bh))

    # ---------------------------------------------------------------- draw
    def on_draw(self, _w, cr):
        aw, ah = self.get_allocated_width(), self.get_allocated_height()
        self.scale = min(aw / W, ah / H)
        self.off = ((aw - W * self.scale) / 2, (ah - H * self.scale) / 2)
        # blueprint paper
        cr.set_source_rgb(0.047, 0.043, 0.051)
        cr.paint()
        cr.translate(*self.off)
        cr.scale(self.scale, self.scale)
        rrect(cr, 0, 0, W, H, 12)
        cr.set_source_rgb(0.058, 0.054, 0.066)
        cr.fill()
        for i, step in ((GRID1, 16), (GRID2, 80)):
            cr.set_source_rgb(*i)
            cr.set_line_width(1)
            for x in range(0, W + 1, step):
                cr.move_to(x + 0.5, 0)
                cr.line_to(x + 0.5, H)
            for y in range(0, H + 1, step):
                cr.move_to(0, y + 0.5)
                cr.line_to(W, y + 0.5)
            cr.stroke()
        self.hits = []
        self._draw_top(cr)
        self._draw_side(cr)
        # title block, like a drawing sheet
        rrect(cr, W - 300, 12, 288, 24, 4)
        cr.set_source_rgba(*DIM, 0.6)
        cr.set_line_width(1)
        cr.stroke()
        self._text(cr, "UTECHSMART VENUS · 04D9:FC55 · CLICK A BUTTON", W - 292, 28, 9, DIM, mono=True)
        return False

    def _draw_top(self, cr):
        cx, top, bot = 300, 52, 440
        self._text(cr, "TOP VIEW", 30, 30, 11, DIM, bold=True, mono=True)

        def body():
            body_path(cr, cx, top, bot)
        if self.glow_rgb:
            glow(cr, body, self.glow_rgb, 0.8)
        body()
        cr.set_source_rgba(*LINE, 0.04)
        cr.fill_preserve()
        cr.set_source_rgb(*LINE)
        cr.set_line_width(1.6)
        cr.stroke()
        split = top + 168

        def left_btn():
            cr.new_path()
            cr.move_to(cx - 3, top + 1)
            cr.curve_to(cx - 60, top + 3, cx - 96, top + 30, cx - 100, top + 110)
            cr.line_to(cx - 101, split)
            cr.curve_to(cx - 70, split + 6, cx - 30, split + 6, cx - 18, split + 4)
            cr.line_to(cx - 18, top + 40)
            cr.curve_to(cx - 18, top + 20, cx - 10, top + 6, cx - 3, top + 1)
            cr.close_path()

        def right_btn():
            cr.new_path()
            cr.move_to(cx + 3, top + 1)
            cr.curve_to(cx + 60, top + 3, cx + 96, top + 30, cx + 98, top + 110)
            cr.line_to(cx + 98, split)
            cr.curve_to(cx + 70, split + 6, cx + 30, split + 6, cx + 18, split + 4)
            cr.line_to(cx + 18, top + 40)
            cr.curve_to(cx + 18, top + 20, cx + 10, top + 6, cx + 3, top + 1)
            cr.close_path()

        wheel = (cx - 11, top + 46, 22, 52)
        dpi_up = (cx - 12, top + 108, 24, 20)
        dpi_dn = (cx - 12, top + 132, 24, 20)
        fire = (cx - 126, top + 62, 22, 46)
        mode = (cx - 16, split + 30, 32, 16)

        self._button_shape(cr, 0, left_btn)
        self._button_shape(cr, 1, right_btn)
        self._button_shape(cr, 2, lambda: (cr.new_path(), rrect(cr, *wheel, 10)))
        # wheel ribs
        cr.set_source_rgba(*LINE, 0.35)
        cr.set_line_width(1)
        for y in range(int(wheel[1]) + 8, int(wheel[1] + wheel[3]) - 4, 7):
            cr.move_to(wheel[0] + 5, y + 0.5)
            cr.line_to(wheel[0] + wheel[2] - 5, y + 0.5)
        cr.stroke()
        self._button_shape(cr, 4, lambda: (cr.new_path(), rrect(cr, *dpi_up, 5)))
        self._button_shape(cr, 5, lambda: (cr.new_path(), rrect(cr, *dpi_dn, 5)))
        self._button_shape(cr, 3, lambda: (cr.new_path(), rrect(cr, *fire, 9)))
        self._button_shape(cr, 19, lambda: (cr.new_path(), rrect(cr, *mode, 7)))
        self.hits += [(0, cx - 100, top + 10, 80, split - top - 8), (1, cx + 20, top + 10, 78, split - top - 8),
                      (2, *wheel), (4, *dpi_up), (5, *dpi_dn), (3, *fire), (19, *mode)]
        self._text(cr, "+", cx, dpi_up[1] + 15, 12, DIM, bold=True, align="center")
        self._text(cr, "−", cx, dpi_dn[1] + 15, 12, DIM, bold=True, align="center")

        # callouts: left column
        self._callout(cr, 3, fire[0], fire[1] + 20, 166, 40, "left")
        self._callout(cr, 0, cx - 62, top + 90, 166, 150, "left")
        self._callout(cr, 19, mode[0], mode[1] + 8, 166, 300, "left")
        # right column
        self._callout(cr, 1, cx + 62, top + 90, 436, 40, "right")
        self._callout(cr, 2, wheel[0] + wheel[2], wheel[1] + 18, 436, 98, "right")
        self._callout(cr, 4, dpi_up[0] + dpi_up[2], dpi_up[1] + 10, 436, 156, "right")
        self._callout(cr, 5, dpi_dn[0] + dpi_dn[2], dpi_dn[1] + 10, 436, 214, "right")

    def _draw_side(self, cr):
        ox = 660
        self._text(cr, "LEFT SIDE", ox, 30, 11, DIM, bold=True, mono=True)
        self._text(cr, "front ◂", ox, 452, 9, DIM, mono=True)
        self._text(cr, "▸ back", ox + 380, 452, 9, DIM, mono=True, align="right")
        # silhouette (front on the left, like looking at the mouse's left flank)
        cr.new_path()
        base = 420
        cr.move_to(ox + 8, base)
        cr.curve_to(ox - 4, base - 60, ox + 4, base - 150, ox + 44, base - 196)
        cr.curve_to(ox + 110, base - 272, ox + 252, base - 304, ox + 334, base - 252)
        cr.curve_to(ox + 392, base - 214, ox + 398, base - 96, ox + 390, base)
        cr.close_path()
        cr.set_source_rgba(*LINE, 0.04)
        cr.fill_preserve()
        cr.set_source_rgb(*LINE)
        cr.set_line_width(1.6)
        cr.stroke()
        # thumb rest ledge
        cr.set_source_rgba(*LINE, 0.45)
        cr.set_line_width(1)
        cr.move_to(ox + 34, base - 8)
        cr.curve_to(ox + 140, base + 2, ox + 260, base + 2, ox + 366, base - 10)
        cr.stroke()
        # wheel peeking over the top
        cr.arc(ox + 120, base - 258, 9, math.pi, 2 * math.pi)
        cr.set_source_rgba(*LINE, 0.5)
        cr.stroke()

        # 12-key panel: 4 rows x 3 columns, 1 at the front-top
        kw, kh, gap = 76, 42, 7
        gx, gy = ox + 96, base - 206
        rrect(cr, gx - 10, gy - 10, 3 * kw + 2 * gap + 20, 4 * kh + 3 * gap + 20, 12)
        cr.set_source_rgba(*DIM, 0.55)
        cr.set_line_width(1)
        cr.set_dash([3, 3])
        cr.stroke()
        cr.set_dash([])
        for n in range(12):
            r, c = divmod(n, 3)
            slot = 6 + n
            x, y = gx + c * (kw + gap), gy + r * (kh + gap)
            self._button_shape(cr, slot, lambda x=x, y=y: (cr.new_path(), rrect(cr, x, y, kw, kh, 7)), 0.25)
            self._text(cr, str(n + 1), x + 8, y + 17, 13, RED if slot == self.selected else TEXT, bold=True)
            self._text(cr, self._short(slot), x + kw / 2, y + 36, 10.5,
                       TEXT if slot == self.selected else LINE, align="center", maxw=kw - 8)
            if slot in self.changed:
                cr.set_source_rgb(*AMBER)
                cr.arc(x + kw - 8, y + 8, 3.2, 0, 2 * math.pi)
                cr.fill()
            self.hits.append((slot, x, y, kw, kh))


class LedPreview(Gtk.DrawingArea):
    """What the lighting will roughly look like: color, and the effect animated."""
    def __init__(self):
        super().__init__()
        self.rgb = (0.9, 0.28, 0.3)
        self.mode = 1
        self.t = 0.0
        self.set_size_request(240, 300)
        self.connect("draw", self.on_draw)
        self._src = None

    def set(self, rgb, mode):
        self.rgb, self.mode = rgb, mode
        animated = mode in (0x02, 0x03)
        if animated and not self._src:
            self._src = GLib.timeout_add(40, self._tick)
        self.queue_draw()

    def _tick(self):
        if self.mode not in (0x02, 0x03) or not self.get_mapped():
            self._src = None
            return False
        self.t += 0.04
        self.queue_draw()
        return True

    def on_draw(self, _w, cr):
        aw, ah = self.get_allocated_width(), self.get_allocated_height()
        cr.set_source_rgb(0.058, 0.054, 0.066)
        rrect(cr, 0, 0, aw, ah, 12)
        cr.fill()
        s = min(aw / 240, ah / 300)
        cr.translate((aw - 240 * s) / 2, (ah - 300 * s) / 2)
        cr.scale(s * 0.62, s * 0.62)
        cx, top, bot = 194, 40, 430
        rgb, k = self.rgb, 1.0
        if self.mode == 0:
            k = 0.0
        elif self.mode == 0x02:  # breathing (pulses the chosen color)
            k = 0.12 + 0.88 * (0.5 - 0.5 * math.cos(self.t * 2 * math.pi / 3.0))
        elif self.mode == 0x03:  # color cycle: ignores the chosen color
            import colorsys
            rgb = colorsys.hsv_to_rgb((self.t / 6.0) % 1.0, 1, 1)
        path = lambda: body_path(cr, cx, top, bot)  # noqa: E731
        if k > 0:
            glow(cr, path, rgb, k * 1.3)
        path()
        cr.set_source_rgb(0.09, 0.085, 0.10)
        cr.fill_preserve()
        cr.set_source_rgba(*LINE, 0.8)
        cr.set_line_width(2)
        cr.stroke()
        # lit parts: wheel and the logo
        rrect(cr, cx - 11, top + 46, 22, 52, 10)
        cr.set_source_rgba(*rgb, 0.25 + 0.75 * k) if k else cr.set_source_rgb(0.2, 0.19, 0.21)
        cr.fill()
        cr.arc(cx, top + 270, 22, 0, 2 * math.pi)
        cr.set_source_rgba(*rgb, 0.15 + 0.85 * k) if k else cr.set_source_rgb(0.15, 0.14, 0.16)
        cr.fill()
        cr.move_to(cx, top + 168)
        cr.line_to(cx, top + 1)
        cr.set_source_rgba(*LINE, 0.35)
        cr.set_line_width(1)
        cr.stroke()
        return False
