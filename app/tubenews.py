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


def card(cr, w, x, secs, keys):
    """"We interrupt this program", over all of it. x: from breaking.py. secs: until it goes there. Returns [((x, y, w, h), "open" or "back")], for the mouse."""
    backdrop(cr, w)
    e = looks.edge(w)
    looks.font(cr, 30)
    looks.text(cr, w / 2, 61, "We interrupt this program", looks.WHITE, "middle")
    top, low = TOP + 4, 366
    looks.glass(cr, e, top, w - 2 * e, low - top, dark=0.5)
    room, y = w - 2 * e - 56, top + 52
    looks.font(cr, 36 if x["kind"] == "weather" else 29)
    for line in looks.lines(cr, x["big"], room, 3):
        looks.text(cr, w / 2, y, line, looks.YELLOW, "middle")
        y += 37
    looks.font(cr, 20)
    looks.text(cr, w / 2, y, tube.fit(cr, x["small"], room), looks.WHITE, "middle", 1)
    y += 34
    looks.font(cr, 18, bold=False, slim=0.94)
    many = int((low - 14 - y) / 23) + 1
    for line in looks.lines(cr, x["about"], room, many) if x["about"] and many > 0 else ():
        looks.text(cr, w / 2, y, line, SAND, "middle", 1)
        y += 23
    looks.strip(cr, e, 380, w - 2 * e, 62, 9, warm=True)
    looks.font(cr, 23)
    looks.text(cr, e + 18, 419, f"Live news in {secs}" if secs else "Live news", looks.WHITE)
    x0, some = w - e - 14, []
    for (button, does), what in reversed(list(zip(keys, ("open", "back")))):
        looks.font(cr, 17)
        wide_ = looks.wide(cr, button) + looks.wide(cr, does) + 34
        tube.round_box(cr, x0 - wide_, 392, wide_, 38, 7)
        cr.set_source_rgba(0.1, 0.02, 0.04, 0.72)
        cr.fill()
        looks.text(cr, x0 - wide_ + 13, 417, button, looks.YELLOW, shadow=1)
        looks.text(cr, x0 - 13, 417, does, looks.WHITE, "right", 1)
        some.append(((x0 - wide_, 392, wide_, 38), what))
        x0 -= wide_ + 8
    return some


def note(cr, w, x, keys):
    """The same for what can wait: over your show, and that goes on. keys: with only one, there's nowhere to go. Returns what the mouse can press."""
    e = looks.edge(w)
    wide_ = min(w - 2 * e, 640)
    left, room = (w - wide_) / 2, wide_ - 40
    looks.font(cr, 24)
    title = looks.lines(cr, x["big"], room, 2)
    looks.font(cr, 17, bold=False, slim=0.94)
    more = looks.lines(cr, x["about"], room, 1) if x["about"] and x["kind"] == "weather" else []
    high = 50 + 27 * len(title) + 21 * len(more) + 24
    tube.round_box(cr, left, 22, wide_, high, 11)
    cr.set_source_rgba(0.13, 0.02, 0.05, 0.93)
    cr.fill_preserve()
    cr.set_source_rgba(1, 0.78, 0.25, 0.9)
    cr.set_line_width(1.5)
    cr.stroke()
    y = 50
    looks.font(cr, 24)
    for line in title:
        looks.text(cr, left + 20, y, line, looks.YELLOW)
        y += 27
    looks.font(cr, 17)
    looks.text(cr, left + 20, y - 2, tube.fit(cr, x["small"], room), looks.WHITE, shadow=1)
    looks.font(cr, 17, bold=False, slim=0.94)
    for line in more:
        y += 21
        looks.text(cr, left + 20, y - 2, line, SAND, shadow=1)
    y += 25
    at, some = left + 20, []
    for (button, does), what in zip(keys, ("open", "back") if len(keys) > 1 else ("back",)):
        looks.font(cr, 15)
        long = looks.wide(cr, button) + looks.wide(cr, does) + 8
        looks.text(cr, at, y, button, looks.YELLOW, shadow=1)
        looks.text(cr, at + long, y, does, looks.WHITE, "right", 1)
        some.append(((at - 6, y - 18, long + 12, 26), what))
        at += long + 24
    return some


def way_back(cr, w, button, words):
    """In the corner of the news: how to get back to your show. Returns where, for the mouse."""
    looks.font(cr, 17)
    wide_ = looks.wide(cr, button) + looks.wide(cr, words) + 36
    x, y = w - looks.edge(w) - wide_, 24
    tube.round_box(cr, x, y, wide_, 34, 8)
    cr.set_source_rgba(0.1, 0.02, 0.04, 0.82)
    cr.fill()
    looks.text(cr, x + 13, y + 23, button, looks.YELLOW, shadow=1)
    looks.text(cr, x + wide_ - 13, y + 23, words, looks.WHITE, "right", 1)
    return [((x, y, wide_, 34), "back")]
