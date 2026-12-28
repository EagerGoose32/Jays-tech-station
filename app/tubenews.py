"""What the news channel looks like without a picture: one headline at a time, over dark red, with the letters and the glass of the weather channel (tubeweather.py).
Only drawing in here: no GTK, no files, and nothing of a real network, please. The names of who wrote it are only words."""
import cairo

import tube
import tubeweather as looks

TOP, BOTTOM = looks.TOP, looks.BOTTOM
WARN = 54              # how high the warning is
SAND = (0.93, 0.90, 0.86)
RED = (0.62, 0.05, 0.08)


def backdrop(cr, w):
    g = cairo.LinearGradient(0, 0, 0, tube.H)
    for at, *rgb in ((0, 0.10, 0.02, 0.05), (0.55, 0.27, 0.04, 0.08), (1, 0.45, 0.10, 0.10)):
        g.add_color_stop_rgb(at, *rgb)
    cr.set_source(g)
    cr.paint()
    for k, a in ((0, 0.07), (1, 0.05), (2, 0.04)):  # slow, wide light, like behind every news desk then
        cr.set_source_rgba(1, 0.75, 0.6, a)
        cr.set_line_width(60 - 14 * k)
        cr.arc(w * 0.85 - 70 * k, -340 + 30 * k, 640 + 74 * k, 0, 6.2832)
        cr.stroke()
    cr.rectangle(0, 25, w, 50)
    g = cairo.LinearGradient(0, 25, 0, 75)
    for at, *rgba in ((0, 0.72, 0.08, 0.10, 0.96), (0.5, *RED, 0.96), (0.51, 0.45, 0.02, 0.05, 0.96), (1, 0.55, 0.04, 0.07, 0.96)):
        g.add_color_stop_rgba(at, *rgba)
    cr.set_source(g)
    cr.fill()
    cr.set_source_rgb(1, 0.78, 0.25)
    cr.rectangle(0, 75, w, 3)
    cr.fill()


def warning(cr, w, big, small):
    """Why there's no picture. It stays there."""
    e = looks.edge(w)
    looks.strip(cr, e, TOP, w - 2 * e, WARN - 6, 8, warm=True)
    looks.font(cr, 18)
    looks.text(cr, e + 14, TOP + 21, tube.fit(cr, big, w - 2 * e - 28), looks.WHITE, shadow=1)
    looks.font(cr, 15)
    looks.text(cr, e + 14, TOP + 40, tube.fit(cr, small, w - 2 * e - 28), looks.WHITE, shadow=1)


def ago(secs):
    mins = max(0, secs) / 60
    return "just now" if mins < 5 else f"{mins:.0f} min ago" if mins < 60 else f"{mins / 60:.0f} h ago" if mins < 36 * 60 else f"{mins / 1440:.0f} days ago"


def story(cr, w, s, now, place, low):
    """place: '3 of 18'. low: there's a warning above it."""
    e, top = looks.edge(w), TOP + WARN * low
    room, x = w - 2 * e - 44, e + 22
    looks.glass(cr, e, top, w - 2 * e, BOTTOM - top, dark=0.42)
    size, most = (27, 3) if low else (31, 4)
    looks.font(cr, size)
    y = top + 24 + size * 0.7
    for line in looks.lines(cr, s["title"], room, most):
        looks.text(cr, x, y, line, looks.YELLOW)
        y += size * 1.16
    foot = BOTTOM - 18
    looks.font(cr, 19, bold=False, slim=0.94)
    many = int((foot - 30 - y) / 24) + 1
    if s["about"] and many > 0:
        y += 4
        for line in looks.lines(cr, s["about"], room, many):
            looks.text(cr, x, y, line, looks.WHITE, shadow=1)
            y += 24
    looks.font(cr, 16)
    looks.text(cr, w - e - 22, foot, place, SAND, "right", 1)
    looks.text(cr, x, foot, tube.fit(cr, s["from"] + (f"  ·  {ago(now - s['at'])}" if s["at"] else ""), room - looks.wide(cr, place) - 20), looks.ICE, shadow=1)


def words(cr, w, big, small, low):
    e, top = looks.edge(w), TOP + WARN * low
    looks.glass(cr, e, top, w - 2 * e, BOTTOM - top, dark=0.42)
    looks.font(cr, 32)
    looks.text(cr, w / 2, top + 110, big, looks.YELLOW, "middle")
    looks.font(cr, 19)
    for i, x in enumerate(looks.lines(cr, small, w - 2 * e - 70, 4)):
        looks.text(cr, w / 2, top + 148 + 26 * i, x, looks.WHITE, "middle", 1)
