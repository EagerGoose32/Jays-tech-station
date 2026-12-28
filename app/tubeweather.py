"""What the weather channel looks like: a local forecast from around 2005, with a look of its own. Glass over a sky, white letters with a hard shadow, and
yellow numbers. The screen is 480 high and `w` wide, like in tube.py. Only drawing in here: no GTK, no files, and nothing of a real network, please."""
import math
import random
import time

import cairo

import forecast
import tube
import weather

FACE = "Liberation Sans"       # like the ones on TV then, and SLIM makes it narrow. (Not there? Then it's whatever comes closest)
SLIM = 0.87
WHITE, YELLOW, ICE, INK = (1, 1, 1), (1, 0.86, 0.2), (0.72, 0.88, 1), (0.02, 0.05, 0.16)
TOP, BOTTOM = 86, 404          # what changes from page to page is between these
SLIDE = 80                     # how far the new one comes from the right
OUT, IN = 0.22, 0.45           # seconds: the old page fades, and then the new one glides in
TURN = OUT + IN
SKIES = {"day": ((0.03, 0.17, 0.47), (0.10, 0.42, 0.76), (0.58, 0.80, 0.93)), "grey": ((0.10, 0.17, 0.29), (0.25, 0.37, 0.50), (0.56, 0.66, 0.74)),
         "night": ((0.01, 0.03, 0.13), (0.05, 0.10, 0.30), (0.20, 0.24, 0.47))}


# ------------------------------------------------------------------ letters and glass
def edge(w):
    """Those sets cut off the edges. A flat screen doesn't."""
    return tube.SAFE if w == tube.W else 22


def font(cr, size, bold=True, slim=SLIM):
    cr.select_font_face(FACE, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_matrix(cairo.Matrix(size * slim, 0, 0, size))


def wide(cr, text):
    return cr.text_extents(text).x_advance


def text(cr, x, y, words, color=WHITE, to="left", shadow=2):
    """to: "left", "right" or "middle" of x."""
    x -= wide(cr, words) * {"left": 0, "right": 1, "middle": 0.5}[to]
    if shadow:
        cr.set_source_rgba(0, 0.02, 0.1, 0.75)
        cr.move_to(x + shadow, y + shadow)
        cr.show_text(words)
    cr.set_source_rgb(*color)
    cr.move_to(x, y)
    cr.show_text(words)


def lines(cr, words, room, most=2):
    """At most so many lines, in the middle of nowhere if it doesn't fit."""
    out = tube._lines(cr, words, room)
    return [tube.fit(cr, x, room) for x in out[:most - 1] + [" ".join(out[most - 1:])] * (len(out) >= most)]


def _down(y0, y1, *stops):
    g = cairo.LinearGradient(0, y0, 0, y1)
    for at, *rgba in stops:
        g.add_color_stop_rgba(at, *rgba)
    return g


def glass(cr, x, y, w, h, r=12, dark=0.34):
    """A panel you see the sky through, with light on its upper half."""
    tube.round_box(cr, x + 2, y + 4, w, h, r)
    cr.set_source_rgba(0, 0.03, 0.12, 0.22)
    cr.fill()
    tube.round_box(cr, x, y, w, h, r)
    cr.set_source(_down(y, y + h, (0, 0.04, 0.16, 0.42, dark + 0.10), (1, 0.01, 0.07, 0.24, dark + 0.22)))
    cr.fill_preserve()
    cr.save()
    cr.clip()
    cr.set_source(_down(y, y + min(h * 0.5, 60), (0, 1, 1, 1, 0.30), (1, 1, 1, 1, 0.03)))
    cr.rectangle(x, y, w, min(h * 0.5, 60))
    cr.fill()
    cr.restore()
    tube.round_box(cr, x + 0.75, y + 0.75, w - 1.5, h - 1.5, r)
    cr.set_source(_down(y, y + h, (0, 1, 1, 1, 0.62), (1, 0.7, 0.88, 1, 0.22)))
    cr.set_line_width(1.5)
    cr.stroke()


def strip(cr, x, y, w, h, r=8, warm=False):
    """The bar a column starts with. warm: orange, for what's now."""
    a, b = ((1, 0.66, 0.16), (0.86, 0.33, 0.02)) if warm else ((0.30, 0.60, 0.94), (0.06, 0.25, 0.62))
    tube.round_box(cr, x, y, w, h, r)
    cr.set_source(_down(y, y + h, (0, *a, 0.98), (0.5, *(p + (q - p) * 0.55 for p, q in zip(a, b)), 0.98), (0.51, *b, 0.98), (1, *(p + (q - p) * 0.7 for p, q in zip(a, b)), 0.98)))
    cr.fill()


# ------------------------------------------------------------------ the pictures of the weather
def _cloud(cr, x, y, s, dark=0.0):
    """s: how wide it is."""
    puffs = ((-0.27, 0.05, 0.17), (-0.08, -0.09, 0.23), (0.17, -0.03, 0.19), (0.32, 0.07, 0.13))
    base = 0.215

    def shape(dx=0, dy=0, grow=0):
        cr.new_path()
        for px, py, r in puffs:
            cr.new_sub_path()
            cr.arc(x + px * s + dx, y + py * s + dy, r * s + grow, 0, 2 * math.pi)
        cr.new_sub_path()
        tube.round_box(cr, x - 0.44 * s + dx - grow, y + 0.02 * s + dy - grow, 0.89 * s + 2 * grow, (base - 0.02) * s + 2 * grow, 0.095 * s)
    cr.save()
    cr.push_group()
    shape(0.02 * s, 0.035 * s)
    cr.set_source_rgb(0, 0.04, 0.16)
    cr.fill()
    cr.pop_group_to_source()
    cr.paint_with_alpha(0.32)
    shape()
    light, low = 1 - dark * 0.42, 0.72 - dark * 0.34
    cr.set_source(_down(y - 0.32 * s, y + base * s, (0, light, light, light, 1), (0.55, light * 0.95, light * 0.97, light, 1), (1, low * 0.92, low, low * 1.12, 1)))
    cr.fill()
    cr.restore()


def _sun(cr, x, y, r):
    glow = cairo.RadialGradient(x, y, r * 0.8, x, y, r * 2.1)
    glow.add_color_stop_rgba(0, 1, 0.85, 0.3, 0.55)
    glow.add_color_stop_rgba(1, 1, 0.8, 0.2, 0)
    cr.set_source(glow)
    cr.arc(x, y, r * 2.1, 0, 2 * math.pi)
    cr.fill()
    cr.set_source_rgb(1, 0.80, 0.12)
    for k in range(12):
        a, far = k * math.pi / 6, r * (1.72 if k % 2 == 0 else 1.5)
        cr.new_path()
        cr.move_to(x + math.cos(a - 0.13) * r * 1.13, y + math.sin(a - 0.13) * r * 1.13)
        cr.line_to(x + math.cos(a) * far, y + math.sin(a) * far)
        cr.line_to(x + math.cos(a + 0.13) * r * 1.13, y + math.sin(a + 0.13) * r * 1.13)
        cr.close_path()
        cr.fill()
    ball = cairo.RadialGradient(x - r * 0.35, y - r * 0.4, r * 0.1, x, y, r)
    ball.add_color_stop_rgb(0, 1, 0.98, 0.72)
    ball.add_color_stop_rgb(0.55, 1, 0.85, 0.2)
    ball.add_color_stop_rgb(1, 0.98, 0.58, 0.05)
    cr.set_source(ball)
    cr.arc(x, y, r, 0, 2 * math.pi)
    cr.fill()


def moon(cr, x, y, r, k, south=False):
    """k: 0 new, 0.25 first quarter, 0.5 full. South of the equator it's the other way round."""
    cr.save()
    cr.translate(x, y)
    if south:
        cr.scale(-1, 1)
    ball = cairo.RadialGradient(0, 0, r * 0.2, 0, 0, r)
    ball.add_color_stop_rgb(0, 0.13, 0.17, 0.29)
    ball.add_color_stop_rgb(1, 0.07, 0.10, 0.20)
    cr.set_source(ball)
    cr.arc(0, 0, r, 0, 2 * math.pi)
    cr.fill()
    side = 1 if k <= 0.5 else -1                  # which half is lit
    bulge = math.cos(2 * math.pi * k)             # 1: a thin crescent, -1: full
    cr.new_path()
    cr.save()
    cr.scale(side, 1)
    cr.arc(0, 0, r, -math.pi / 2, math.pi / 2)
    if abs(bulge) > 0.01:
        cr.scale(abs(bulge), 1)
        (cr.arc_negative if bulge > 0 else cr.arc)(0, 0, r, math.pi / 2, -math.pi / 2 if bulge > 0 else 3 * math.pi / 2)
    cr.close_path()
    cr.restore()
    lit = cairo.RadialGradient(-r * 0.3, -r * 0.3, r * 0.1, 0, 0, r * 1.05)
    lit.add_color_stop_rgb(0, 1, 0.99, 0.92)
    lit.add_color_stop_rgb(1, 0.80, 0.82, 0.80)
    cr.set_source(lit)
    cr.fill_preserve()
    cr.clip()
    for px, py, pr in ((-0.32, -0.28, 0.22), (0.12, -0.42, 0.13), (0.30, -0.02, 0.19), (-0.12, 0.18, 0.15), (-0.45, 0.22, 0.12), (0.18, 0.5, 0.14)):
        cr.set_source_rgba(0.55, 0.58, 0.62, 0.35)
        cr.arc(px * r, py * r, pr * r, 0, 2 * math.pi)
        cr.fill()
    cr.restore()


def _drops(cr, x, y, s, many, snow=False):
    for i in range(many):
        px, py = x + (i - (many - 1) / 2) * s * 0.72 / many, y + (0.05 if i % 2 else 0.0) * s
        for row in range(2):
            qx, qy = px - row * 0.05 * s + (row * 0.09 * s if snow else 0), py + row * 0.15 * s
            if snow:
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                for color, line in (((0.15, 0.3, 0.55), 0.036), ((1, 1, 1), 0.022)):
                    cr.set_source_rgb(*color)
                    cr.set_line_width(max(1, line * s))
                    for a in range(3):
                        dx, dy = (math.cos(a * math.pi / 3) * 0.045 * s, math.sin(a * math.pi / 3) * 0.045 * s)
                        cr.move_to(qx - dx, qy - dy)
                        cr.line_to(qx + dx, qy + dy)
                    cr.stroke()
            else:
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                for color, line in (((0.02, 0.12, 0.35), 0.046), ((0.42, 0.80, 1), 0.028)):
                    cr.set_source_rgb(*color)
                    cr.set_line_width(max(1.2, line * s))
                    cr.move_to(qx + 0.022 * s, qy - 0.04 * s)
                    cr.line_to(qx - 0.022 * s, qy + 0.05 * s)
                    cr.stroke()


def _bolt(cr, x, y, s):
    for dx, color in ((0.015 * s, (0.05, 0.08, 0.2)), (0, (1, 0.84, 0.1))):
        cr.new_path()
        for px, py in ((0.05, -0.06), (-0.09, 0.13), (-0.005, 0.13), (-0.06, 0.31), (0.12, 0.07), (0.03, 0.07), (0.11, -0.06)):
            cr.line_to(x + px * s + dx, y + py * s + dx)
        cr.close_path()
        cr.set_source_rgb(*color)
        cr.fill()


def icon(cr, name, x, y, s, words=""):
    """name: what weather.sky() calls it. (x, y): its middle. s: how wide and high."""
    what, night = name.replace("weather-", "").replace("-night", ""), name.endswith("-night")
    small = lambda: moon(cr, x - 0.14 * s, y - 0.17 * s, 0.19 * s, 0.16) if night else _sun(cr, x - 0.15 * s, y - 0.15 * s, 0.17 * s)  # noqa: E731
    if what == "clear":
        moon(cr, x, y, 0.33 * s, 0.16) if night else _sun(cr, x, y, 0.27 * s)
    elif what == "few-clouds":
        small()
        _cloud(cr, x + 0.06 * s, y + 0.10 * s, 0.78 * s if "Mostly" not in words else 0.56 * s)
    elif what == "fog":
        _cloud(cr, x, y - 0.10 * s, 0.8 * s, 0.25)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for i, (a, b) in enumerate(((-0.36, 0.30), (-0.28, 0.38), (-0.38, 0.22))):
            cr.set_source_rgba(0.92, 0.95, 1, 0.92 - 0.16 * i)
            cr.set_line_width(0.045 * s)
            cr.move_to(x + a * s, y + (0.17 + 0.10 * i) * s)
            cr.line_to(x + b * s, y + (0.17 + 0.10 * i) * s)
            cr.stroke()
    elif what in ("showers", "showers-scattered", "snow", "storm"):
        heavy, light = words.startswith("Heavy"), words.startswith("Light")
        if what == "showers-scattered" or what == "snow" and "showers" in words:
            small()
        many = 3 if light else 5 if heavy else 4
        if "leet" in words:
            _drops(cr, x - 0.17 * s, y + 0.20 * s, s * 0.62, 2)
            _drops(cr, x + 0.17 * s, y + 0.20 * s, s * 0.62, 2, snow=True)
        elif what != "storm" or "rain" in words.lower():
            _drops(cr, x + (0.02 * s), y + 0.20 * s, s, many, snow=what == "snow")
        elif "now" in words:
            _drops(cr, x, y + 0.20 * s, s, many, snow=True)
        _cloud(cr, x + 0.02 * s, y - 0.06 * s, 0.84 * s, 1.0 if what == "storm" else 0.8 if heavy else 0.25 if light else 0.5)
        if what == "storm":
            _bolt(cr, x + 0.02 * s, y + 0.08 * s, s * 0.95)
    else:
        _cloud(cr, x - 0.13 * s, y - 0.09 * s, 0.6 * s, 0.75)
        _cloud(cr, x + 0.05 * s, y + 0.06 * s, 0.82 * s, 0.35)


# ------------------------------------------------------------------ what stays: the sky, the title and the bar
def sky_for(data):
    icon_ = data["now"]["icon"] if data else "weather-clear"
    rise, down = data["sky"]["today"] if data else (None, None)
    if rise and not rise - 1200 < time.time() < down + 1200 or icon_.endswith("-night"):
        return "night"
    return "day" if any(x in icon_ for x in ("clear", "few-clouds")) else "grey"


def backdrop(cr, w, which):
    top, mid, low = SKIES[which]
    cr.set_source(_down(0, tube.H, (0, *top, 1), (0.5, *mid, 1), (1, *low, 1)))
    cr.paint()
    dice = random.Random(2005)
    if which == "night":
        for _ in range(70):
            cr.set_source_rgba(1, 1, 1, dice.uniform(0.15, 0.7))
            cr.arc(dice.uniform(0, w), dice.uniform(0, 300), dice.uniform(0.4, 1.1), 0, 2 * math.pi)
            cr.fill()
    tint = {"day": (1, 1, 1), "grey": (0.86, 0.9, 0.95), "night": (0.45, 0.55, 0.85)}[which]
    for _ in range(int(46 * w / tube.W)):  # soft clouds, long and thin
        x, y, r = dice.uniform(-60, w + 60), dice.gauss(300, 95), dice.uniform(50, 170)
        cr.save()
        cr.translate(x, y)
        cr.scale(1, dice.uniform(0.13, 0.30))
        g = cairo.RadialGradient(0, 0, 0, 0, 0, r)
        g.add_color_stop_rgba(0, *tint, dice.uniform(0.07, 0.20))
        g.add_color_stop_rgba(1, *tint, 0)
        cr.set_source(g)
        cr.arc(0, 0, r, 0, 2 * math.pi)
        cr.fill()
        cr.restore()
    for k, a in ((0, 0.10), (1, 0.07), (2, 0.05)):  # and wide arcs of light: that was everywhere then
        cr.set_source_rgba(1, 1, 1, a)
        cr.set_line_width(46 - 12 * k)
        cr.arc(w * 0.18 + 60 * k, 900 + 40 * k, 760 + 62 * k, 0, 2 * math.pi)
        cr.stroke()
    e = edge(w)  # the slab behind the title
    tube.round_box(cr, e - 40, 25, w - 2 * e + 80, 50, 0)
    cr.set_source(_down(25, 75, (0, 0.05, 0.20, 0.50, 0.92), (0.5, 0.03, 0.13, 0.38, 0.92), (0.51, 0.01, 0.07, 0.25, 0.94), (1, 0.03, 0.13, 0.36, 0.92)))
    cr.fill()
    g = cairo.LinearGradient(0, 0, w, 0)
    g.add_color_stop_rgba(0, 1, 0.55, 0.05, 1)
    g.add_color_stop_rgba(0.6, 1, 0.78, 0.2, 0.9)
    g.add_color_stop_rgba(1, 1, 0.85, 0.4, 0)
    cr.set_source(g)
    cr.rectangle(0, 75, w, 3)
    cr.fill()


def title(cr, w, words, where):
    e = edge(w)
    font(cr, 19)
    room = wide(cr, where)
    text(cr, w - e, 57, where, ICE, "right")
    font(cr, 31)
    text(cr, e, 61, tube.fit(cr, words, w - 2 * e - room - 18))


def bar(cr, w, left, middle, clock):
    """Along the bottom, always. left: like '42°'. middle: (words, how much of it you see)."""
    e, y, h = edge(w), 414, 38
    tube.round_box(cr, e, y, w - 2 * e, h, 7)
    cr.set_source(_down(y, y + h, (0, 0.08, 0.20, 0.44, 0.97), (0.5, 0.03, 0.10, 0.28, 0.97), (0.51, 0, 0.04, 0.16, 0.97), (1, 0.03, 0.10, 0.27, 0.97)))
    cr.fill_preserve()
    cr.set_source_rgba(0.7, 0.86, 1, 0.35)
    cr.set_line_width(1)
    cr.stroke()
    x = e + 12
    if left:
        font(cr, 23)
        room = wide(cr, left) + 24
        strip(cr, e, y, room, h, 7, warm=True)
        text(cr, e + room / 2, y + 27, left, WHITE, "middle")
        x = e + room + 12
    font(cr, 19)
    text(cr, w - e - 12, y + 26, clock, WHITE, "right")
    room = w - e - 12 - wide(cr, clock) - 16 - x
    words, seen = middle
    font(cr, 17)
    if seen >= 1:
        text(cr, x, y + 25, tube.fit(cr, words, room), ICE, shadow=1)
    elif seen > 0:
        cr.push_group()
        text(cr, x, y + 25, tube.fit(cr, words, room), ICE, shadow=1)
        cr.pop_group_to_source()
        cr.paint_with_alpha(seen)


# ------------------------------------------------------------------ the pages
def _deg(c, f):
    return weather.degrees(c, f)


def _now(cr, w, d, f):
    e, n, h = edge(w), d["now"], BOTTOM - TOP
    left = (w - 2 * e) * (0.5 if w == tube.W else 0.46)
    glass(cr, e, TOP, left - 8, h)
    s = min(172, left * 0.5)
    icon(cr, n["icon"], e + left * 0.27, TOP + 104, s, n["words"])
    font(cr, 88 if w > 700 else 80)
    text(cr, e + left - 26, TOP + 134, _deg(n["temp"], f), WHITE, "right", 3)
    font(cr, 30)
    said = lines(cr, n["words"], left - 44)
    for i, x in enumerate(said):
        text(cr, e + (left - 8) / 2, TOP + 216 + 32 * i - 12 * (len(said) - 1), x, YELLOW, "middle")
    if d["next"]:
        what, t = d["next"]
        font(cr, 18)
        falls = weather.sky("rain")[2] if what == "stops" else what
        words = f"{'Dry' if what == 'stops' else falls.capitalize()} from around {weather.clock(t, f)}"
        text(cr, e + (left - 8) / 2, BOTTOM - 24, tube.fit(cr, words, left - 30), WHITE, "middle")
    x, room = e + left + 4, w - 2 * e - left - 4
    glass(cr, x, TOP, room, h)
    rows = (("Feels like", _deg(n["feels"], f) if n["feels"] is not None else "–"), ("Wind", forecast.wind(n["wind"], n["from"], f)),
            ("Humidity", f"{round(n['humid'])}%" if n["humid"] is not None else "–"), ("Dew point", _deg(n["dew"], f) if n["dew"] is not None else "–"),
            ("Pressure", forecast.pressure(n["press"], f)), ("Clouds", f"{round(n['cloud'])}%" if n["cloud"] is not None else "–"))
    step = (h - 16) / len(rows)
    for i, (what, value) in enumerate(rows):
        y = TOP + 8 + step * i
        if i % 2 == 0:
            cr.set_source_rgba(0.6, 0.82, 1, 0.13)
            cr.rectangle(x + 4, y, room - 8, step)
            cr.fill()
        font(cr, 21)
        text(cr, x + 16, y + step / 2 + 8, what, ICE)
        font(cr, 25)
        text(cr, x + room - 16, y + step / 2 + 9, value, WHITE, "right")


def _columns(cr, w, many, gap):
    e = edge(w)
    wide_ = (w - 2 * e - gap * (many - 1)) / many
    return [(e + i * (wide_ + gap), wide_) for i in range(many)]


def _parts(cr, w, d, f):
    for i, ((x, room), p) in enumerate(zip(_columns(cr, w, max(1, len(d["parts"])), 8), d["parts"])):
        glass(cr, x, TOP, room, BOTTOM - TOP)
        strip(cr, x, TOP, room, 50, 12, warm=i == 0)
        font(cr, 18)
        mid, name = x + room / 2, lines(cr, p["name"], room - 10)
        for k, part in enumerate(name):
            text(cr, mid, TOP + (31 if len(name) == 1 else 22 + 19 * k), part, WHITE, "middle", 1)
        icon(cr, p["icon"], mid, TOP + 112, min(108, room * 0.78), p["words"])
        font(cr, 19)
        said = lines(cr, p["words"], room - 12, 3)
        for k, part in enumerate(said):
            text(cr, mid, TOP + 187 + 20 * k, part, WHITE, "middle", 1)
        font(cr, 15)
        text(cr, mid, TOP + 246, "LOW" if p["low"] else "HIGH", ICE, "middle", 1)
        font(cr, 40)
        text(cr, mid, TOP + 281, _deg(p["temp"], f), ICE if p["low"] else YELLOW, "middle")
        font(cr, 15)
        text(cr, mid, TOP + 306, tube.fit(cr, forecast.wind(p["wind"], p["from"], f), room - 8), WHITE, "middle", 1)


def _towns(cr, w, d, f):
    e = edge(w)
    rows = [{"name": d["name"] or "Here", **d["now"]}, *d["towns"]]
    glass(cr, e, TOP, w - 2 * e, BOTTOM - TOP)
    step = min(52, (BOTTOM - TOP - 34) / len(rows))
    where = (e + 16, e + (w - 2 * e) * 0.445, e + (w - 2 * e) * 0.53, w - e - 16)  # name, temperature, the sky, wind
    font(cr, 14)
    for x, words, to in ((where[1], "TEMP", "right"), (where[2] + 44, "SKY", "left"), (where[3], "WIND", "right")):
        text(cr, x, TOP + 21, words, ICE, to, 1)
    for i, r in enumerate(rows):
        y = TOP + 28 + step * i
        if i == 0:
            strip(cr, e + 5, y + 1, w - 2 * e - 10, step - 2, 6, warm=True)
        elif i % 2 == 0:
            cr.set_source_rgba(0.6, 0.82, 1, 0.13)
            cr.rectangle(e + 5, y, w - 2 * e - 10, step)
            cr.fill()
        mid = y + step / 2
        font(cr, 21)
        text(cr, where[0], mid + 7, tube.fit(cr, r["name"], where[1] - where[0] - 58), WHITE, shadow=1)
        font(cr, 25)
        text(cr, where[1], mid + 9, _deg(r["temp"], f), WHITE if i == 0 else YELLOW, "right", 1)
        icon(cr, r["icon"], where[2] + 18, mid, step * 0.94, r["words"])
        font(cr, 18)
        wind = forecast.wind(r["wind"], r["from"], f)
        text(cr, where[3], mid + 6, wind, WHITE, "right", 1)
        room = where[3] - wide(cr, wind) - 12 - (where[2] + 44)
        text(cr, where[2] + 44, mid + 6, tube.fit(cr, r["words"], room), WHITE, shadow=1)


def _days(cr, w, d, f):
    for i, ((x, room), p) in enumerate(zip(_columns(cr, w, max(1, len(d["days"])), 6), d["days"])):
        glass(cr, x, TOP, room, BOTTOM - TOP, 10)
        strip(cr, x, TOP, room, 50, 10, warm=p["day"].weekday() >= 5)
        mid = x + room / 2
        font(cr, 22)
        text(cr, mid, TOP + 25, p["day"].strftime("%a").upper(), WHITE, "middle", 1)
        font(cr, 14)
        text(cr, mid, TOP + 42, p["day"].strftime("%b %-d") if f else p["day"].strftime("%-d %b"), WHITE, "middle", 1)
        icon(cr, p["icon"], mid, TOP + 98, min(92, room * 0.92), p["words"])
        font(cr, 16)
        for k, part in enumerate(lines(cr, p["words"], room - 8, 3)):
            text(cr, mid, TOP + 160 + 18 * k, part, WHITE, "middle", 1)
        font(cr, 13)
        text(cr, mid, TOP + 217, "HIGH", YELLOW, "middle", 1)
        font(cr, 33)
        text(cr, mid, TOP + 246, _deg(p["high"], f), YELLOW, "middle")
        font(cr, 13)
        text(cr, mid, TOP + 269, "LOW", ICE, "middle", 1)
        font(cr, 28)
        text(cr, mid, TOP + 296, _deg(p["low"], f), ICE, "middle")


def _sky(cr, w, d, f):
    e, s, h = edge(w), d["sky"], BOTTOM - TOP
    half = (w - 2 * e - 10) / 2
    glass(cr, e, TOP, half, h)
    strip(cr, e, TOP, half, 36, 12, warm=True)
    font(cr, 21)
    text(cr, e + half / 2, TOP + 26, "The sun", WHITE, "middle", 1)
    cr.save()  # over the horizon
    cr.rectangle(e + 2, TOP + 38, half - 4, 88)
    cr.clip()
    _sun(cr, e + half / 2, TOP + 124, 40)
    cr.restore()
    cr.set_source_rgba(1, 1, 1, 0.5)
    cr.rectangle(e + 20, TOP + 126, half - 40, 1.5)
    cr.fill()
    a, b = e + half * 0.62, e + half - 16
    font(cr, 15)
    for x, words in ((a, "TODAY"), (b, "TOMORROW")):
        text(cr, x, TOP + 154, words, ICE, "right", 1)
    font(cr, 19)
    clock = lambda t: tube.clock(t, f) if t else "–"  # noqa: E731
    for i, what in enumerate(("Sunrise", "Sunset")):
        y = TOP + 188 + 40 * i
        text(cr, e + 14, y, what, WHITE, shadow=1)
        text(cr, a, y, clock(s["today"][i]), YELLOW, "right", 1)
        text(cr, b, y, clock(s["tomorrow"][i]), YELLOW, "right", 1)
    (r0, d0), (r1, d1) = s["today"], s["tomorrow"]
    if r0 and r1:
        long, more = round((d0 - r0) / 60), round(((d1 - r1) - (d0 - r0)) / 60)
        font(cr, 17)
        text(cr, e + half / 2, BOTTOM - 38, f"{long // 60} h {long % 60} min of daylight", WHITE, "middle", 1)
        text(cr, e + half / 2, BOTTOM - 16, "Tomorrow about the same" if not more else f"Tomorrow {abs(more)} min {'more' if more > 0 else 'less'}", ICE, "middle", 1)
    x = e + half + 10
    glass(cr, x, TOP, half, h)
    strip(cr, x, TOP, half, 36, 12)
    font(cr, 21)
    text(cr, x + half / 2, TOP + 26, "The moon", WHITE, "middle", 1)
    moon(cr, x + half / 2, TOP + 118, 66, s["moon"], s["south"])
    font(cr, 24)
    text(cr, x + half / 2, TOP + 218, s["phase"], YELLOW, "middle")
    font(cr, 19)
    for i, (what, t) in enumerate(sorted((("Full moon", s["full"]), ("New moon", s["new"])), key=lambda v: v[1])):
        y = BOTTOM - 54 + 28 * i
        text(cr, x + 16, y, what, WHITE, shadow=1)
        text(cr, x + half - 16, y, time.strftime("%a, %b %-d" if f else "%a %-d %b", time.localtime(t)), YELLOW, "right", 1)


NOTE = (500, 78)               # the most room a note takes


def note(cr, w, icon_, said, big, small, k):
    """Over whatever is on: rain or snow is coming. k: how far it has come down, 0 to 1."""
    wide_, high = min(NOTE[0], w - 2 * edge(w)), NOTE[1]
    x, y = (w - wide_) / 2, 24 - (1 - k) * (high + 34)
    tube.round_box(cr, x, y, wide_, high, 13)
    cr.set_source_rgba(0.02, 0.09, 0.27, 0.72)  # (a show can be any color, so there's more behind it than on the channel)
    cr.fill()
    glass(cr, x, y, wide_, high, 13, 0.5)
    strip(cr, x + 6, y + 6, 72, high - 12, 9)
    icon(cr, icon_, x + 42, y + high / 2, 62, said)
    font(cr, 29)
    text(cr, x + 92, y + 35, tube.fit(cr, big, wide_ - 106))
    font(cr, 19)
    text(cr, x + 92, y + 61, tube.fit(cr, small, wide_ - 106), YELLOW, shadow=1)


def words(cr, w, big, small):
    """No weather (yet), and why."""
    e = edge(w)
    glass(cr, e, TOP, w - 2 * e, BOTTOM - TOP)
    font(cr, 34)
    text(cr, w / 2, TOP + 130, big, YELLOW, "middle")
    font(cr, 20)
    for i, x in enumerate(lines(cr, small, w - 2 * e - 70, 4)):
        text(cr, w / 2, TOP + 172 + 28 * i, x, WHITE, "middle", 1)


PAGES = (("Right now", 10, _now), ("The next hours", 12, _parts), ("Around you", 10, _towns), ("The next 7 days", 12, _days), ("Sun and moon", 8, _sky))


def pages(d):
    """[(title, seconds, how it's drawn)] of what there's something to say about."""
    return [p for p in PAGES if not (p[2] is _towns and not d["towns"] or p[2] is _parts and len(d["parts"]) < 2)]


def ease(k):
    return 1 - (1 - max(0.0, min(1.0, k))) ** 3
