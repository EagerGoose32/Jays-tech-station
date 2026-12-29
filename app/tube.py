"""What a TV from around 2003 looks like: the set, and what it writes on its own screen. The screen is 640 by 480, which is about what those
had. On a full screen it's just as high, but as wide as yours (wide_for): that's the `w` everywhere. Only drawing in here: no GTK, no files."""
import math
import os
import time

import cairo

W, H = 640, 480
GREEN, YELLOW, WHITE, NAVY = (0.25, 1, 0.3), (1, 0.87, 0.2), (1, 1, 1), (0.05, 0.08, 0.3)
MONO, SANS = "DejaVu Sans Mono", "DejaVu Sans"
HALF = 1800                    # seconds in a column of the guide
ROWS = 7                       # channels on a page of it. One less if it says what a show is about
SEEN = 9                       # rows of the TV's own menu you see at a time. More would cover the subtitles
SAFE = 26                      # those sets cut off the edges, so nothing important was there
MOST = 1280                    # no wider than this, however wide your screen is
WIDE, SLIM = 1.62, 1.4         # how wide the set is for its height: with big speakers, and with thin ones
BUG = (104, 54)                # the most room a channel's logo takes
WALL, RIM = 0.30, 0.62         # how much of the picture's light the wall gets, and the plastic right next to the tube
FADED = 4                      # the light has no sharp edges, so its shapes are drawn this many times smaller
OUT = 0.24                     # of the time it takes to go off: the picture is a line then
_noise = []


# ------------------------------------------------------------------ letters
def font(cr, size, name=MONO, bold=True):
    cr.select_font_face(name, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_size(size)


def fit(cr, text, room):
    """The text, or as much of it as there's room for."""
    if cr.text_extents(text).x_advance <= room:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if cr.text_extents(text[:mid].rstrip() + "…").x_advance <= room else (lo, mid - 1)
    return text[:lo].rstrip() + "…" if lo else ""


def write(cr, x, y, text, color=GREEN, right=False, shadow=2):
    """right: x is where it ends."""
    if right:
        x -= cr.text_extents(text).x_advance
    if shadow:
        cr.set_source_rgba(0, 0, 0, 0.85)
        for dx, dy in ((shadow, shadow), (-1, 0), (0, -1), (shadow, 0)):
            cr.move_to(x + dx, y + dy)
            cr.show_text(text)
    cr.set_source_rgb(*color)
    cr.move_to(x, y)
    cr.show_text(text)


def clock(t, twelve=True):
    return time.strftime("%-I:%M %p" if twelve else "%H:%M", time.localtime(t)).strip()


def span(a, b, twelve=True):
    """From when to when. AM or PM once, if it's the same: 7:30 – 8:00 PM."""
    a, b = clock(a, twelve), clock(b, twelve)
    return f"{a.partition(' ')[0] if a.partition(' ')[2] == b.partition(' ')[2] else a} – {b}"


# ------------------------------------------------------------------ what's on the screen
def wide_for(width, height):
    """How wide the picture is on a full screen of this shape. (Even, for the video.) A screen that stands up gets the usual one."""
    return max(W, min(MOST, round(H * width / max(1, height) / 2) * 2))


def _snowflakes():
    for _ in range(6):
        a = cairo.ImageSurface(cairo.FORMAT_A8, W // 2, H // 2)
        a.get_data()[:] = bytes(b * 3 // 4 for b in os.urandom(a.get_stride() * a.get_height()))
        a.mark_dirty()
        _noise.append(a)


def static(cr, k=0):
    """Nothing on: snow. k: which of a few pictures."""
    if not _noise:
        _snowflakes()
    cr.save()
    cr.set_source_rgb(0.03, 0.03, 0.035)
    cr.paint()
    cr.scale(2, 2)
    m = cairo.SurfacePattern(_noise[k % len(_noise)])
    m.set_filter(cairo.FILTER_NEAREST)
    m.set_extend(cairo.EXTEND_REPEAT)
    cr.set_source_rgb(0.86, 0.88, 0.92)
    cr.mask(m)
    cr.restore()


def calm(cr, text, w=W):
    """Between two channels, for who doesn't want it to flicker."""
    cr.set_source_rgb(0.07, 0.075, 0.09)
    cr.paint()
    font(cr, 24)
    write(cr, (w - cr.text_extents(text).x_advance) / 2, 250, text, (0.72, 0.76, 0.84))


def blue(cr, text, small="", w=W):
    cr.set_source_rgb(0.06, 0.09, 0.62)
    cr.paint()
    font(cr, 34)
    write(cr, (w - cr.text_extents(text).x_advance) / 2, 220, text, WHITE)
    font(cr, 17, SANS)
    y = 262
    for line in _lines(cr, small, w - 120):
        write(cr, (w - cr.text_extents(line).x_advance) / 2, y, line, WHITE, shadow=1)
        y += 25


def _lines(cr, text, room):
    out, line = [], ""
    for word in text.split():
        longer = f"{line} {word}".strip()
        if line and cr.text_extents(longer).x_advance > room:
            out.append(line)
            longer = word
        line = longer
    return out + [line] * bool(line)


def number(cr, n, name, w=W):
    """Top right, big and green."""
    font(cr, 52)
    write(cr, w - SAFE - 6, 74, n if isinstance(n, str) else f"{n:02}", right=True, shadow=3)
    font(cr, 24)
    write(cr, w - SAFE - 6, 106, fit(cr, name.upper(), w - 200), right=True)


def volume(cr, level, mute=False, w=W):
    if mute:
        font(cr, 30)
        return write(cr, SAFE + 8, H - 44, "MUTE", shadow=3)
    font(cr, 24)
    write(cr, SAFE + 8, H - 76, "VOLUME")
    write(cr, w - SAFE - 6, H - 76, str(level), right=True)
    many, x, wide = 28, SAFE + 8, w - 2 * SAFE - 14
    for i in range(many):
        on = i < round(level / 100 * many)
        for color, d in (((0, 0, 0), 2), (GREEN if on else (0.1, 0.32, 0.12), 0)):
            cr.set_source_rgb(*color)
            cr.rectangle(x + i * wide / many + d, H - 62 + d, wide / many - 6, 24)
            cr.fill()


def length(secs):
    """4:10, or 1:32:05."""
    secs = int(secs)
    return (f"{secs // 3600}:{secs // 60 % 60:02}" if secs >= 3600 else f"{secs // 60}") + f":{secs % 60:02}"


def position(cr, at, long, w=W):
    """How far in you are, where the volume goes."""
    font(cr, 24)
    write(cr, SAFE + 8, H - 76, length(at))
    if not long:
        return
    write(cr, w - SAFE - 6, H - 76, length(long), right=True)
    x, y, wide = SAFE + 8, H - 62, w - 2 * SAFE - 14
    for color, d, much in (((0, 0, 0), 2, 1), ((0.1, 0.32, 0.12), 0, 1), (GREEN, 0, min(1, at / long))):
        cr.set_source_rgb(*color)
        cr.rectangle(x + d, y + d, wide * much, 16)
        cr.fill()
    cr.set_source_rgb(*WHITE)
    cr.rectangle(x + wide * min(1, at / long) - 3, y - 4, 6, 24)
    cr.fill()


def winding(cr, way, gear, k=0, w=W, still=False):
    """The tape runs: arrows, more the faster it goes, and stripes over the picture like a VCR had. still: without those."""
    if not still:
        if not _noise:
            _snowflakes()
        for i, high in enumerate((16, 9, 22)):
            y = (i * 173 + k * way * -37) % (H + 40) - 20
            cr.save()
            cr.rectangle(0, y, w, high)
            cr.clip()
            cr.set_source_rgba(0.02, 0.02, 0.03, 0.55)
            cr.paint()
            cr.translate(k * 61 % 320, y)
            cr.scale(4, 2)
            m = cairo.SurfacePattern(_noise[(k + i) % len(_noise)])
            m.set_filter(cairo.FILTER_NEAREST)
            m.set_extend(cairo.EXTEND_REPEAT)
            cr.set_source_rgba(0.9, 0.92, 0.96, 0.85)
            cr.mask(m)
            cr.restore()
    font(cr, 30)
    write(cr, SAFE + 8, 66, ("▶" if way > 0 else "◀") * (gear + 1), shadow=3)


def still(cr, k, w=W):
    """A tape on pause: a torn strip near the bottom that won't sit still."""
    if not _noise:
        _snowflakes()
    y = H - 74 + (k * 7) % 13
    cr.save()
    cr.rectangle(0, y, w, 13)
    cr.clip()
    cr.translate(k * 97 % 320, y)
    cr.scale(5, 2)
    m = cairo.SurfacePattern(_noise[k % len(_noise)])
    m.set_filter(cairo.FILTER_NEAREST)
    m.set_extend(cairo.EXTEND_REPEAT)
    cr.set_source_rgba(0.92, 0.94, 0.98, 0.7)
    cr.mask(m)
    cr.restore()


def dim(cr):
    """It's been on pause for a while. So nothing burns in."""
    cr.set_source_rgba(0, 0, 0, 0.72)
    cr.paint()


def paused(cr):
    font(cr, 30)
    for d, color in ((3, (0, 0, 0)), (0, GREEN)):
        cr.set_source_rgb(*color)
        for x in (0, 11):
            cr.rectangle(SAFE + 9 + x + d, 45 + d, 6, 21)
        cr.fill()
    write(cr, SAFE + 40, 66, "PAUSE", shadow=3)


def badge(n, name, sharp=1):
    """The logo of a channel that has no picture: its number in a shape, and its name."""
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, math.ceil(BUG[0] * sharp), math.ceil(BUG[1] * sharp))
    cr = cairo.Context(s)
    cr.scale(sharp, sharp)
    font(cr, 12, SANS)
    text = fit(cr, name.upper(), BUG[0] - 4)
    wide, r = cr.text_extents(text).x_advance, 16
    cx, cy = BUG[0] - 2 - max(wide / 2, r + 3), r + 3  # (right up to its right side)
    for d, ink in ((1.2, (0, 0, 0, 0.55)), (0, (1, 1, 1, 1))):
        cr.set_source_rgba(*ink)
        cr.save()
        cr.translate(cx + d, cy + d)
        shape = n % 4
        cr.new_path()  # (or a line comes along from the end of the last letters)
        if shape == 0:
            round_box(cr, -r - 3, -r + 1, 2 * r + 6, 2 * r - 2, 6)
        elif shape == 1:
            cr.new_sub_path()
            cr.arc(0, 0, r, 0, 2 * math.pi)
        elif shape == 2:  # leaning
            for x, y in ((-r + 3, -r + 1), (r + 6, -r + 1), (r - 3, r - 1), (-r - 6, r - 1)):
                cr.line_to(x, y)
            cr.close_path()
        else:             # on its point
            for x, y in ((0, -r - 2), (r + 8, 0), (0, r + 2), (-r - 8, 0)):
                cr.line_to(x, y)
            cr.close_path()
        cr.set_line_width(2.6)
        cr.stroke()
        font(cr, 18, SANS)
        cr.move_to(-cr.text_extents(str(n)).x_advance / 2, 6.5)
        cr.show_text(str(n))
        cr.restore()
        font(cr, 12, SANS)
        cr.move_to(cx - wide / 2 + d, BUG[1] - 4 + d)
        cr.show_text(text)
    return s


def bug(cr, s, room, top=False, drift=0):
    """The channel's logo, see-through, in the corner of the picture. room: where that is. s: a surface, any size. drift: it moves a bit, so it
    doesn't burn in."""
    x, y, w, h = room
    k = min(BUG[0] / s.get_width(), BUG[1] / s.get_height())
    wide, high = s.get_width() * k, s.get_height() * k
    dx, dy = ((0, 0), (3, 0), (3, 3), (0, 3))[drift % 4]
    down = SAFE if h > H - 60 else 12  # (with black above and below, those edges aren't cut off)
    cr.save()
    cr.translate(x + w - SAFE - wide - dx, y + down + dy if top else y + h - down - high - dy)
    cr.scale(k, k)
    cr.set_source_surface(s, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_BILINEAR)
    cr.paint_with_alpha(0.5)
    cr.restore()


def message(cr, text, bar=0):
    """bar: how wide the screen is, if there's something under it to cover."""
    if bar:
        cr.set_source_rgb(*NAVY)
        cr.rectangle(SAFE - 4, SAFE - 4, bar - 2 * SAFE + 8, 62)
        cr.fill()
        cr.set_source_rgb(*YELLOW)
        cr.rectangle(SAFE - 4, SAFE - 4, bar - 2 * SAFE + 8, 3)
        cr.fill()
    font(cr, 24)
    write(cr, SAFE + 8, 62, text, shadow=3)


def banner(cr, n, name, title, about, when, after, w=W):
    """Along the bottom: what this is."""
    top = H - 138
    cr.set_source_rgba(*NAVY, 0.9)
    cr.rectangle(SAFE - 4, top, w - 2 * SAFE + 8, 116)
    cr.fill()
    cr.set_source_rgb(*YELLOW)
    cr.rectangle(SAFE - 4, top, w - 2 * SAFE + 8, 3)
    cr.fill()
    x, right = SAFE + 12, w - SAFE - 12
    font(cr, 16, SANS)
    wide = cr.text_extents(when).x_advance
    write(cr, right, top + 34, when, WHITE, right=True, shadow=1)
    font(cr, 24, SANS)
    write(cr, x, top + 36, fit(cr, title, right - x - wide - 20), YELLOW, shadow=1)
    font(cr, 17, SANS)
    write(cr, x, top + 64, fit(cr, about, right - x), WHITE, shadow=1)
    font(cr, 15, SANS)
    write(cr, x, top + 94, fit(cr, f"{n}  {name}" + (f"     NEXT: {after}" if after else ""), right - x), (0.7, 0.8, 1), shadow=1)


def _name(cr, text, room, high):
    """[(line, how far under the top)] and the size of the letters, for a block of the guide: on one line, or else smaller and on two."""
    font(cr, 14, SANS)
    if cr.text_extents(text).x_advance <= room or high < 26:
        return 14, [(fit(cr, text, room), high / 2 + 5)]
    font(cr, 12, SANS)
    first, *more = _lines(cr, text, room)
    if not more or cr.text_extents(first).x_advance > room:  # (not half a word on each line)
        return 12, [(fit(cr, first, room), high / 2 + 4)]
    return 12, [(fit(cr, first, room), high / 2 - 3), (fit(cr, " ".join(more), room), high / 2 + 11)]


def _keys(cr, x, y, keys, room, sizes=(13, 12, 11, 10)):
    """What the buttons do, on one line. [(button, what it does)]. Returns where each of them starts."""
    starts = []
    for size in sizes:  # (the names of the keys on a keyboard are longer than ✕ and ○)
        font(cr, size, SANS)
        if sum(cr.text_extents(text).x_advance + 8 for pair in keys for text in pair) - 11 <= room:
            break
    for button, does in keys:
        starts.append(x)
        for text, color in ((button, YELLOW), (does, (0.75, 0.82, 1))):
            write(cr, x, y, text, color, shadow=0)
            x += cr.text_extents(text).x_advance + (5 if text is button else 11)
    return starts


def _playing(cr, x, y, wide, on):
    """A strip with what you're watching, while you look around in the guide. on: ("NOW PLAYING",
    "PAUSED" or what else there is to say, the channel, title, about, when, how far: 0 to 1, or None)."""
    word, n, title, about, when, far = on
    high, sign = 27, {"NOW PLAYING": "play", "PAUSED": "pause"}.get(word, "")
    color, ink = (0.24, 0.86, 0.32) if sign == "play" else YELLOW, (0.02, 0.06, 0.05)
    cr.set_source_rgb(0.05, 0.08, 0.26)
    cr.rectangle(x, y, wide, high)
    cr.fill()
    font(cr, 11, SANS)
    chip = cr.text_extents(word).x_advance + (32 if sign else 20)
    cr.set_source_rgb(*color)
    cr.rectangle(x, y, chip, high)
    cr.fill()
    cr.set_source_rgb(*ink)
    cr.new_path()
    if sign == "play":
        for dx, dy in ((9, 8), (18, 13.5), (9, 19)):
            cr.line_to(x + dx, y + dy)
        cr.close_path()
    elif sign:
        cr.rectangle(x + 9, y + 8.5, 3, 10)
        cr.rectangle(x + 15, y + 8.5, 3, 10)
    cr.fill()
    write(cr, x + (23 if sign else 10), y + 17.5, word, ink, shadow=0)
    left, right = x + chip + 10, x + wide - 9
    font(cr, 16)
    write(cr, left, y + 18.5, f"{n}", WHITE, shadow=0)
    left += cr.text_extents(f"{n}").x_advance + 9
    font(cr, 13, SANS)
    write(cr, right, y + 18, when, WHITE, right=True, shadow=0)
    right -= (cr.text_extents(when).x_advance + 14) * bool(when)
    font(cr, 14, SANS)
    title = fit(cr, title, (right - left) * (0.68 if about else 1))
    write(cr, left, y + 18, title, YELLOW, shadow=0)
    left += cr.text_extents(title).x_advance + 10
    font(cr, 12, SANS, False)
    write(cr, left, y + 18, fit(cr, about, right - left), (0.78, 0.85, 1), shadow=0)
    if far is not None:  # and how far it is, along the bottom
        cr.set_source_rgb(0.2, 0.26, 0.52)
        cr.rectangle(x + chip, y + high - 3, wide - chip, 3)
        cr.fill()
        cr.set_source_rgb(*color)
        cr.rectangle(x + chip, y + high - 3, (wide - chip) * max(0.0, min(1.0, far)), 3)
        cr.fill()


def guide(cr, small, rows, at, start, now, info, keys, twelve=True, w=W, cell=None, on=None, more=None, kind=""):
    """The whole screen: channels down, half hours across. small(cr): draws the picture that's still on, w by 480. rows: [(number, name,
    [(from, to, title, a movie?, a reminder?, a word in a box in front of it, like NEW)])]. at: which row you're on, cell: when the show you're on in it starts. info: (title, about, when)
    of that one. kind: what that channel has at that time of the day ("Sci-fi cartoons"). more: what it's about ("" if nobody knows), or None if there's nothing like that in your library. on: what's playing, see _playing(). keys: [(button, what it does)]. Returns [((x, y, w, h), (row, when it starts, or None for the channel itself))], for the mouse."""
    edge, spots = SAFE if w == W else 14, []  # (a flat screen doesn't cut anything off)
    pic = 150 * w / H
    cr.set_source_rgb(0.02, 0.03, 0.13)
    cr.paint()
    # the picture goes on, small
    cr.save()
    cr.translate(edge, edge - 4)
    cr.set_source_rgb(0.55, 0.6, 0.8)
    cr.rectangle(-2, -2, pic + 4, 154)
    cr.fill()
    cr.rectangle(0, 0, pic, 150)
    cr.clip()
    cr.scale(pic / w, pic / w)
    small(cr)
    cr.restore()
    x, right = edge + pic + 18, w - edge
    font(cr, 20)
    write(cr, right, 40, clock(now, twelve), WHITE, right=True, shadow=0)
    room = right - x - cr.text_extents(clock(now, twelve)).x_advance - 14
    if rows:  # which channel this is about
        font(cr, 15, SANS)
        write(cr, x, 39, fit(cr, f"{rows[at][0]}  {kind or rows[at][1]}", room), (0.6, 0.72, 1), shadow=0)
    title, about, when = info
    font(cr, 22, SANS)
    y = 72
    for part in _lines(cr, title, right - x)[:2]:
        write(cr, x, y, fit(cr, part, right - x), YELLOW, shadow=0)
        y += 26
    font(cr, 15, SANS)
    for part in (about, when):
        write(cr, x, y, fit(cr, part, right - x), WHITE, shadow=0)
        y += 21
    _keys(cr, x, 142 + edge, keys, right - x)
    # the grid
    left, top, many = edge + (118 if w == W else 150), 160 + edge, ROWS
    if more is not None:  # (always there, or the channels would jump up and down)
        font(cr, 13, SANS, False)
        some = _lines(cr, more, right - edge)
        for i, part in enumerate(some[:1] + [fit(cr, " ".join(some[1:]), right - edge)] * (len(some) > 1)):
            write(cr, edge, top + 11 + 17 * i, part, (0.86, 0.9, 1), shadow=0)
        top, many = top + 40, ROWS - 1
    if on:
        _playing(cr, edge - 2, top - 6, right - edge + 4, on)
        top += 26
    high = min(50, (H - edge - top - 26) / max(1, min(many, len(rows))))
    col = (right - left) / 3
    font(cr, 15, SANS)
    for i in range(3):
        _box(cr, left + i * col, top, col, 26, (0.13, 0.18, 0.46))
        write(cr, left + i * col + 8, top + 19, clock(start + i * HALF, twelve), WHITE, shadow=0)
    _box(cr, edge, top, left - edge, 26, (0.13, 0.18, 0.46))
    first = max(0, min(at - many // 2, len(rows) - many))
    for r, (n, name, some) in enumerate(rows[first:first + many]):
        y, here = top + 26 + r * high, first + r == at
        _box(cr, edge, y, left - edge, high, YELLOW if here else (0.13, 0.18, 0.46))
        spots.append(((edge, y, left - edge, high), (first + r, None)))
        ink = (0.02, 0.02, 0.1) if here else WHITE
        font(cr, 17)
        write(cr, edge + 7, y + high / 2 + 6, f"{n}", ink, shadow=0)
        font(cr, 12, SANS)
        write(cr, edge + 33, y + high / 2 + 5, fit(cr, name, left - edge - 38), ink, shadow=0)
        cr.save()
        cr.rectangle(left, y, right - left, high)
        cr.clip()
        for a, b, what, movie, marked, *word in some:
            x0, x1 = (left + max(-6, (t - start) / HALF * col) for t in (a, b))
            on, live = here and a == cell, a <= now < b
            blue_ = (0.3, 0.13, 0.42) if movie else (0.08, 0.13, 0.42)
            _box(cr, x0, y, min(x1, w) - x0, high, YELLOW if on else tuple(v * 1.35 for v in blue_) if live else blue_)
            seen, ink = max(x0, left), (0.02, 0.02, 0.1) if on else WHITE
            spots.append(((seen, y, min(x1, right) - seen, high), (first + r, a)))
            room = min(x1, right) - seen - 12
            if marked and room > 26:
                _bell(cr, seen + 13, y + high / 2, ink if on else YELLOW)
                seen, room = seen + 17, room - 17
            word = next((w for w in word if w), "")
            if word and room > 60:
                font(cr, 10, SANS)
                wide = round(cr.text_extents(word).x_advance) + 5
                _box(cr, seen + 6, y + high / 2 - 7, wide, 14, ink if on else YELLOW)
                write(cr, seen + 8.5, y + high / 2 + 3.7, word, YELLOW if on else (0.02, 0.02, 0.1), shadow=0)
                seen, room = seen + wide + 4, room - wide - 4
            size, lines = _name(cr, what, room, high)
            font(cr, size, SANS)
            for text, down in lines:
                write(cr, seen + 7, y + down, text, ink, shadow=0)
        cr.restore()
    x = left + (now - start) / HALF * col  # where we are now. (Only up there: a line all the way down goes through the titles)
    if left <= x <= right:
        cr.set_source_rgb(1, 0.35, 0.3)
        cr.new_path()  # (or a line comes along from the end of the last letters)
        for dx, dy in ((-6, 18), (6, 18), (0, 26)):
            cr.line_to(x + dx, top + dy)
        cr.close_path()
        cr.fill()
    return spots


def _bell(cr, x, y, color):
    """You'll be reminded of it."""
    cr.set_source_rgb(*color)
    cr.new_path()
    cr.arc(x, y - 1.5, 4.2, math.pi, 0)
    cr.line_to(x + 5.6, y + 4)
    cr.line_to(x - 5.6, y + 4)
    cr.close_path()
    cr.fill()
    cr.arc(x, y + 5.4, 1.5, 0, 2 * math.pi)
    cr.fill()


def _arrows(cr, half, end, y):
    """◀ and ▶ on both sides of a value."""
    for px, d in ((half, -1), (end - 5, 1)):
        cr.move_to(px + d * 5, y)
        cr.line_to(px - d * 3, y - 5)
        cr.line_to(px - d * 3, y + 5)
        cr.close_path()
    cr.fill()


def menu(cr, title, about, rows, at, top, keys, w=W):
    """The TV's own menu, over the picture but above the subtitles, so you see what you change. rows: [(what, its value, or None if it has none,
    how far in: 0 to 2, is it unfolded, or None if it doesn't fold)], and top: the first one you see. keys: [(button, what it does, or None)].
    Returns [((x, y, w, h), (which row, which way))], for the mouse. Way 0: the row itself."""
    x, y, wide, high, spots = SAFE - 4, SAFE - 4, 400, 29, []
    seen, blue = rows[top:top + SEEN], (0.45, 0.55, 0.95)
    first = y + 78
    tall = 78 + high * len(seen) + 50
    cr.set_source_rgba(*NAVY, 0.94)
    cr.rectangle(x, y, wide, tall)
    cr.fill()
    cr.set_source_rgb(*blue)
    cr.set_line_width(2)
    cr.rectangle(x + 1, y + 1, wide - 2, tall - 2)
    cr.stroke()
    font(cr, 19, SANS)
    write(cr, x + 16, y + 29, fit(cr, title, wide - 32), YELLOW, shadow=1)
    font(cr, 13, SANS)
    said = _lines(cr, about, wide - 32)
    for i, line in enumerate(said[:1] + [fit(cr, " ".join(said[1:]), wide - 32)] * (len(said) > 1)):
        write(cr, x + 16, y + 49 + 17 * i, fit(cr, line, wide - 32), (0.75, 0.82, 1), shadow=0)

    def fold(cx, cy, open_, color):
        cr.new_path()  # (or a line comes along from the letters)
        cr.set_source_rgb(*color)
        cr.set_line_width(2.4)
        for k, (dx, dy) in enumerate(((-4.5, -2.2), (0, 2.3), (4.5, -2.2)) if open_ else ((-2.2, -4.5), (2.3, 0), (-2.2, 4.5))):
            (cr.line_to if k else cr.move_to)(cx + dx, cy + dy)
        cr.stroke()
    for k, (what, value, deep, folds) in enumerate(seen):
        i, row, here = top + k, (x + 8, first + k * high, wide - 16, high), top + k == at
        if deep:  # what's in a list is lighter, so you see where it ends
            cr.set_source_rgba(*blue, 0.13 * deep)
            cr.rectangle(*row)
            cr.fill()
        if here:
            cr.set_source_rgb(*YELLOW)
            cr.rectangle(*row[:3], high - 2)
            cr.fill()
        ink, line = (0.02, 0.02, 0.1) if here else WHITE, row[1] + 19
        start, end = x + 36 + 20 * deep, x + wide - 18
        if folds is not None:
            fold(start - 13, row[1] + 13.5, folds, ink if here else (0.55, 0.65, 1))
        font(cr, 15 if deep else 16, SANS)
        text = fit(cr, what, end - start - (0 if value is None else 90))
        write(cr, start, line, text, ink, shadow=0)
        if value is not None:
            said = fit(cr, value, end - start - cr.text_extents(text).x_advance - 42)
            write(cr, end - 17 * here, line, said, ink if here or deep else (0.75, 0.82, 1), right=True, shadow=0)
            if here:
                half = end - 17 - cr.text_extents(said).x_advance - 12
                cr.new_path()
                _arrows(cr, half, end, row[1] + 13.5)
                spots.append(((half - 12, row[1], 24, high), (i, -1)))
                if folds is not None:
                    spots.append(((end - 14, row[1], 22, high), (i, 1)))
        spots.append((row, (i, 0 if value is None or folds is not None else 1)))
    if len(rows) > SEEN:  # there's more, and where you are in it
        long = high * len(seen)
        for color, a, much in (((*blue, 0.35), 0, 1), ((0.75, 0.82, 1, 1), top / len(rows), SEEN / len(rows))):
            cr.set_source_rgba(*color)
            cr.rectangle(x + wide - 6, first + long * a, 3, long * much)
            cr.fill()
    # every button, always in the same place, and grey if it does nothing on this row
    each = (wide - 24) / 3
    for size in (13, 12, 11, 10):
        font(cr, size, SANS)
        if all(cr.text_extents(f"{b} {does or ''}").x_advance + 13 <= each for b, does in keys):
            break
    for k, (button, does) in enumerate(keys):
        a, b = x + 16 + each * (k % 3), first + high * len(seen) + 20 + 18 * (k // 3)
        write(cr, a, b, button, YELLOW if does else (0.36, 0.38, 0.55), shadow=0)
        if does:
            write(cr, a + cr.text_extents(button).x_advance + 5, b, does, (0.75, 0.82, 1), shadow=0)
    return spots


def slider(cr, what, value, far, middle, keys, w=W):
    """A slider you're moving, along the bottom, so you see the picture. far, middle: 0 to 1, where it is, and where it starts from.
    Returns [((x, y, w, h), -1 or 1)], for the mouse: left of where it is, and right of that."""
    x, y, wide, high = SAFE - 4, H - SAFE + 4 - 76, w - 2 * SAFE + 8, 76
    cr.set_source_rgba(*NAVY, 0.94)
    cr.rectangle(x, y, wide, high)
    cr.fill()
    cr.set_source_rgb(0.45, 0.55, 0.95)
    cr.set_line_width(2)
    cr.rectangle(x + 1, y + 1, wide - 2, high - 2)
    cr.stroke()
    font(cr, 19, SANS)
    write(cr, x + 16, y + 32, what, YELLOW, shadow=1)
    write(cr, x + wide - 16, y + 32, value, right=True, color=WHITE, shadow=0)
    cr.new_path()
    a, long, far = x + 150, wide - 150 - 76, max(0.0, min(1.0, far))
    knob, start = a + long * far, a + long * middle
    for color, at, much in (((0.2, 0.26, 0.55), a, long), (YELLOW, min(knob, start), abs(knob - start))):
        cr.set_source_rgb(*color)
        cr.rectangle(at, y + 21, much, 8)
        cr.fill()
    cr.set_source_rgb(*WHITE)
    if middle:
        cr.rectangle(start - 1, y + 17, 2, 16)
        cr.fill()
    cr.rectangle(knob - 4, y + 14, 8, 22)
    cr.fill()
    _keys(cr, x + 16, y + 61, keys, wide - 32)
    return [((x, y, knob - x, high), -1), ((knob, y, x + wide - knob, high), 1)]


def offer(cr, title, about, keys, w=W):
    """What you wanted to be reminded of starts now. keys: yes, and no. Returns [((x, y, w, h), "open" or "back")], for the mouse."""
    x, y, wide = SAFE - 4, SAFE - 4, min(w - 2 * SAFE + 8, 588)
    cr.set_source_rgba(*NAVY, 0.94)
    cr.rectangle(x, y, wide, 84)
    cr.fill()
    cr.set_source_rgb(*YELLOW)
    cr.rectangle(x, y, wide, 3)
    cr.fill()
    font(cr, 20, SANS)
    write(cr, x + 16, y + 31, fit(cr, title, wide - 32), YELLOW, shadow=1)
    font(cr, 14, SANS)
    write(cr, x + 16, y + 51, fit(cr, about, wide - 32), WHITE, shadow=0)
    half = _keys(cr, x + 16, y + 73, keys, wide - 32)[1] - 6
    return [((half, y + 56, x + wide - half, 28), "back"), ((x, y, wide, 84), "open")]


def controls(cr, keys, w=W, alpha=1.0):
    """Along the bottom: what the buttons do, for who doesn't know yet. [(button, what it does)]. On one line, or two if there's no room for that."""
    x, wide = SAFE - 4, w - 2 * SAFE + 8
    size = lambda s, some: sum(_pair(cr, s, *k) for k in some)  # noqa: E731
    half = (len(keys) + 1) // 2
    rows = [keys] if size(15, keys) + 22 * (len(keys) + 1) <= wide else [keys[:half], keys[half:]]
    high = 18 + 27 * len(rows)
    y = H - SAFE + 4 - high
    cr.push_group()
    cr.set_source_rgba(*NAVY, 0.86)
    cr.rectangle(x, y, wide, high)
    cr.fill()
    cr.set_source_rgb(*YELLOW)
    cr.rectangle(x, y, wide, 3)
    cr.fill()
    # on one line they're spread out, and on two they're under each other
    cols = [max(size(15, row[i:i + 1]) for row in rows) for i in range(len(rows[0]))]
    gap = (wide - sum(cols)) / (len(cols) + 1)
    for r, row in enumerate(rows):
        at = x + gap
        for (button, does), col in zip(row, cols):
            font(cr, 15, SANS)
            write(cr, at, y + 29 + 27 * r, button, YELLOW, shadow=1)
            write(cr, at + cr.text_extents(button).x_advance + 7, y + 29 + 27 * r, does, WHITE, shadow=1)
            at += col + gap
    cr.pop_group_to_source()
    cr.paint_with_alpha(max(0.0, min(1.0, alpha)))


def _pair(cr, size, button, does):
    font(cr, size, SANS)
    return cr.text_extents(button).x_advance + 7 + cr.text_extents(does).x_advance


def _box(cr, x, y, w, h, color):
    """A block with a light and a dark edge, like every guide had."""
    if w < 2:
        return
    for c, d in ((tuple(min(1, v * 1.7 + 0.08) for v in color), 0), (tuple(v * 0.45 for v in color), 1.5)):
        cr.set_source_rgb(*c)
        cr.rectangle(x + d, y + d, w - d, h - d)
        cr.fill()
    cr.set_source_rgb(*color)
    cr.rectangle(x + 1.5, y + 1.5, w - 3, h - 3)
    cr.fill()


def power(cr, k, w=W):
    """Going on (k from 0 to 1) or off (from 1 to 0), over the picture: a line that opens."""
    if k >= 1:
        return
    high = H * max(0.0, (k - 0.35) / 0.65) ** 1.6
    wide = w * min(1.0, k / 0.35) ** 1.5
    cr.set_source_rgb(0, 0, 0)
    for y, h in ((0, (H - high) / 2), ((H + high) / 2, (H - high) / 2)):
        cr.rectangle(0, y, w, h + 1)
    cr.fill()
    cr.set_source_rgba(0.93, 0.96, 1, 1 - k * 0.8)
    thick = max(3.0, high)
    cr.rectangle((w - wide) / 2, (H - thick) / 2, wide, thick)
    cr.fill()


def going_off(cr, video, k, w=W, where=None):
    """The picture (a surface of the whole screen) goes off, k from 0 to 1, where: (x, y, w, h) of the show, if that isn't all of it. It's squeezed into a line, that into a dot, and then the glass glows a bit longer."""
    cr.set_source_rgb(0, 0, 0)
    cr.paint()
    flat, short = min(1, k / (OUT * 0.55)), max(0, min(1, (k / OUT - 0.55) / 0.45))
    if k < OUT:
        cr.save()
        cr.translate(w / 2, H / 2)
        cr.scale(max(0.006, (1 - short) ** 1.6), max(3 / H, (1 - flat) ** 1.8))
        cr.translate(-w / 2, -H / 2)
        cr.rectangle(*(where or (0, 0, w, H)))
        cr.clip()
        cr.save()
        cr.scale(w / video.get_width(), H / video.get_height())
        cr.set_source_surface(video, 0, 0)
        cr.paint()
        cr.restore()
        cr.set_source_rgba(0.93, 0.96, 1, 0.75 * flat)
        cr.paint()
        cr.restore()
    a = 0.13 * min(1, k / OUT) * (1 - k) ** 1.5
    if a > 0.002:
        glow = cairo.RadialGradient(w / 2, H / 2, 10, w / 2, H / 2, w * 0.6)
        glow.add_color_stop_rgba(0, 0.7, 0.78, 0.85, a)
        glow.add_color_stop_rgba(1, 0.7, 0.78, 0.85, a * 0.25)
        cr.set_source(glow)
        cr.paint()


# ------------------------------------------------------------------ the light it gives
def light_of(px, stride, w, h):
    """The average color of the left and the right half of a picture, 0 to 1 each. px: its bytes, blue first. Looks at a few hundred spots."""
    out = []
    for a in (0, w // 2):
        sums, many = [0, 0, 0], 0
        for r in range(12):
            at = int((r + 0.5) * h / 12) * stride + a * 4
            row = px[at:at + w // 2 * 4]
            for c in range(3):
                sums[c] += sum(row[2 - c::40])
            many += len(row[2::40])
        out.append([v / many / 255 for v in sums])
    return out


def light_shapes(s):
    """Where the light of each half goes: [left, right], for room(). Once per size."""
    out, (x, y, w, h), (tx, ty, tw, th) = [], s.body, s.tube
    for side in (0, 1):
        m = cairo.ImageSurface(cairo.FORMAT_A8, math.ceil(s.w / FADED) + 1, math.ceil(s.h / FADED) + 1)
        cr = cairo.Context(m)
        cr.scale(1 / FADED, 1 / FADED)
        cx = x + w * (0.78 if side else 0.22)
        wall = cairo.RadialGradient(cx, y + h * 0.45, h * 0.15, cx, y + h * 0.45, h * 1.1)
        for at, a in ((0, WALL), (0.5, WALL * 0.55), (1, 0)):
            wall.add_color_stop_rgba(at, 0, 0, 0, a)
        cr.set_source(wall)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_DEST_OUT)  # behind the set, not on it
        cr.set_source_rgba(0, 0, 0, 1)
        round_box(cr, x - 6, y - 4, w + 12, h + 8, h * 0.05)
        cr.fill()
        round_box(cr, *s.box, h * 0.01)
        cr.fill()
        cr.set_operator(cairo.OPERATOR_OVER)
        cr.save()
        round_box(cr, x, y, w, h, h * 0.045)
        cr.clip()
        cr.push_group()                            # the plastic, most of all right next to the tube
        many = 26
        for i in range(many):
            d = h * 0.30 * (1 - i / many) ** 1.7
            cr.set_source_rgba(0, 0, 0, RIM / many * (0.6 + 0.8 * i / many))
            round_box(cr, tx - d, ty - d, tw + 2 * d, th + 2 * d, h * 0.045 + d)
            cr.fill()
        fade = cairo.LinearGradient(tx, 0, tx + tw, 0)  # the left light turns into the right one
        fade.add_color_stop_rgba(0, 0, 0, 0, 1 - side)
        fade.add_color_stop_rgba(1, 0, 0, 0, side)
        cr.pop_group_to_source()
        cr.mask(fade)
        cr.restore()
        out.append(m)
    return out


def room(cr, shapes, lit):
    """The light of the picture on the wall and the set. lit: [(r, g, b) of the left, and of the right]. Before the picture itself."""
    cr.save()
    cr.scale(FADED, FADED)
    cr.set_operator(cairo.OPERATOR_ADD)
    for color, m in zip(lit, shapes):
        cr.set_source_rgb(*color)
        p = cairo.SurfacePattern(m)
        p.set_filter(cairo.FILTER_BILINEAR)
        cr.mask(p)
    cr.restore()


def beside(cr, where, w, lit):
    """A full screen with an old show: its light next to it, where it's black. where: (x, y, w, h) of the show."""
    x, _y, wide, _h = where
    if x < 8:
        return
    for color, a, z in ((lit[0], x, 0), (lit[1], x + wide, w)):
        p = cairo.LinearGradient(a, 0, z, 0)
        for at, k in ((0, 0.26), (0.35, 0.13), (1, 0.02)):
            p.add_color_stop_rgb(at, *(v * k for v in color))
        cr.set_source(p)
        cr.rectangle(min(a, z), 0, abs(z - a), H)
        cr.fill()


def sleepy(cr, mins, w=W):
    """The sleep timer is almost over. Small: you may be asleep."""
    font(cr, 16)
    write(cr, w - SAFE - 6, H - 40, f"SLEEP {mins}", (0.2, 0.7, 0.24), right=True)


# ------------------------------------------------------------------ the set
def round_box(cr, x, y, w, h, r):
    cr.new_sub_path()
    for cx, cy, a in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)):
        cr.arc(cx, cy, r, math.radians(a), math.radians(a + 90))
    cr.close_path()


class Shape:
    """Where everything is, in a room of w by h. bare: only the tube, for a full screen."""

    def __init__(self, w, h, bare=False, lit=False):
        """lit: the picture lights the room."""
        self.w, self.h, self.bare, self.lit = w, h, bare, lit
        self.keys = {}  # {what it does: (x, y, w, h)}
        if bare:
            wide = wide_for(w, h) / H  # all of it, unless your screen has a very odd shape
            th = min(h, w / wide)
            self.tube = ((w - th * wide) / 2, (h - th) / 2, th * wide, th)
            if w - th * wide < 3 and h - th < 3:  # (only rounded off: no thin black line then)
                self.tube = 0, 0, w, h
            return
        # the set is 1.62 times as wide as it is high. In a narrow window the speakers get slim first, so the picture stays as big as it can.
        # It stands on a box that's a tenth of that
        across = max(SLIM, min(WIDE, w * 0.94 / (h * 0.86)))
        high = min(h * 0.86, w * 0.94 / across)
        wide = high * across
        x, y = (w - wide) / 2, max(4, (h - high * 1.115) / 2)
        self.body = (x, y, wide, high)
        th = high * 0.835
        self.tube = (x + (wide - th * 4 / 3) / 2, y + high * 0.052, th * 4 / 3, th)
        self.box = (x + wide / 2 - high * 0.42, y + high * 1.022, high * 0.84, high * 0.088)
        row, size = y + high * 0.939, high * 0.042
        right = x + wide * 0.93
        for i, k in enumerate(("up", "down", "louder", "softer", "power")):
            self.keys[k] = (right - (i + 1) * size * 2.1 - (i > 1) * size * 1.2 - (i > 3) * size * 1.2, row, size * 1.7, size)
        for k, at in (("subs", 0), ("menu", 3.6), ("guide", 6.3)):
            self.keys[k] = (x + wide * 0.07 + size * at, row, size * 1.7, size)
        a, b, bw, bh = self.box  # and on the box, left of the digits
        for i, k in enumerate(("before", "rewind", "pause", "ahead", "after")):
            self.keys[k] = (a + bw * (0.04 + i * 0.132), b + bh * 0.27, bw * 0.115, bh * 0.46)
        self.digits = (a + bw * 0.73, b + bh * 0.17, bw * 0.235, bh * 0.66)

    def key_at(self, x, y):
        """The button there, or "tube", or ""."""
        for k, (a, b, w, h) in self.keys.items():
            if a - 5 <= x <= a + w + 5 and b - 7 <= y <= b + h + 7:
                return k
        a, b, w, h = self.tube
        return "tube" if a <= x <= a + w and b <= y <= b + h else ""


def draw_set(cr, s):
    """All of it but the picture and the lights. Slow, so once per size."""
    if s.bare:
        cr.set_source_rgb(0, 0, 0)
        return cr.paint()
    cr.set_source_rgb(0.075, 0.052, 0.056)
    cr.paint()
    x, y, w, h = s.body
    glow = cairo.RadialGradient(x + w / 2, y + h * 0.5, h * 0.2, x + w / 2, y + h * 0.5, w * 0.78)
    for at, a in ((0, 0.42), (0.55, 0.22), (1, 0)) if not s.lit else ((0, 0.24), (0.55, 0.12), (1, 0)):  # (a lamp in the corner. Less of it if the TV gives light)
        glow.add_color_stop_rgba(at, 0.62, 0.12, 0.13, a)
    cr.set_source(glow)
    cr.paint()
    # what it stands on
    floor = cairo.LinearGradient(0, y + h * 1.1, 0, s.h)
    floor.add_color_stop_rgba(0, 0, 0, 0, 0.55)
    floor.add_color_stop_rgba(1, 0, 0, 0, 0.15)
    cr.set_source(floor)
    cr.rectangle(0, y + h * 1.11, s.w, s.h)
    cr.fill()
    # the plastic: charcoal, with a thin silver edge
    for d, a in ((14, 0.12), (8, 0.18), (3, 0.3)):
        cr.set_source_rgba(0, 0, 0, a)
        round_box(cr, x - d, y - d / 2, w + 2 * d, h + d * 1.2, h * 0.05)
        cr.fill()
    trim = cairo.LinearGradient(0, y, 0, y + h)
    for at, v in ((0, 0.74), (0.5, 0.42), (1, 0.3)):
        trim.add_color_stop_rgb(at, v, v, v * 1.03)
    cr.set_source(trim)
    round_box(cr, x, y, w, h, h * 0.045)
    cr.fill()
    skin = cairo.LinearGradient(0, y, 0, y + h)
    for at, v in ((0, 0.245), (0.06, 0.2), (0.85, 0.155), (1, 0.11)):
        skin.add_color_stop_rgb(at, v, v, v * 1.06)
    e = max(1.5, h * 0.0045)
    cr.set_source(skin)
    round_box(cr, x + e, y + e, w - 2 * e, h - 2 * e, h * 0.042)
    cr.fill()
    # speakers: cloth behind little holes
    tx, ty, tw, th = s.tube
    m = h * 0.03
    for a, b in ((x + w * 0.022, tx - m * 1.5), (tx + tw + m * 1.5, x + w * 0.978)):
        cr.save()
        round_box(cr, a, ty, b - a, th, h * 0.014)
        cr.set_source_rgb(0.085, 0.085, 0.092)
        cr.fill_preserve()
        cr.clip()
        step, r = max(4.0, h * 0.0115), max(0.8, h * 0.0024)
        cr.set_source_rgb(0.03, 0.03, 0.034)
        for j in range(int(th / step) + 1):
            for i in range(int((b - a) / step) + 2):
                cr.new_sub_path()
                cr.arc(a + (i + (j % 2) / 2) * step, ty + (j + 0.5) * step, r, 0, 7)
        cr.fill()
        cr.restore()
    # the rim around the tube goes in
    for d, v in ((m, 0.09), (m * 0.72, 0.045), (m * 0.3, 0.0)):
        cr.set_source_rgb(v, v, v)
        round_box(cr, tx - d, ty - d, tw + 2 * d, th + 2 * d, th * 0.05 + d * 0.6)
        cr.fill()
    # the cable box
    a, b, bw, bh = s.box
    cr.set_source_rgb(0.03, 0.03, 0.034)
    round_box(cr, a, b, bw, bh, bh * 0.09)
    cr.fill()
    front = cairo.LinearGradient(0, b, 0, b + bh)
    front.add_color_stop_rgb(0, 0.17, 0.17, 0.18)
    front.add_color_stop_rgb(1, 0.075, 0.075, 0.08)
    cr.set_source(front)
    round_box(cr, a + 1.5, b + 1.5, bw - 3, bh - 3, bh * 0.08)
    cr.fill()
    cr.set_source_rgb(0.01, 0.025, 0.015)
    round_box(cr, *s.digits, bh * 0.06)
    cr.fill()
    # buttons
    for k, (a, b, kw, kh) in s.keys.items():
        shade = cairo.LinearGradient(0, b, 0, b + kh)
        shade.add_color_stop_rgb(0, 0.33, 0.33, 0.35)
        shade.add_color_stop_rgb(1, 0.17, 0.17, 0.18)
        cr.set_source(shade)
        round_box(cr, a, b, kw, kh, kh * 0.3)
        cr.fill()
        cr.set_source_rgb(0.78, 0.78, 0.8)
        cx, cy, q = a + kw / 2, b + kh / 2, kh * 0.24
        cr.set_line_width(max(1.2, kh * 0.1))
        if k in ("up", "down"):
            d = -1 if k == "up" else 1
            cr.move_to(cx - q, cy - d * q * 0.7)
            cr.line_to(cx + q, cy - d * q * 0.7)
            cr.line_to(cx, cy + d * q * 0.8)
            cr.fill()
        elif k == "power":
            cr.new_sub_path()
            cr.arc(cx, cy, q, math.radians(-55), math.radians(235))
            cr.move_to(cx, cy - q * 1.35)
            cr.line_to(cx, cy)
            cr.stroke()
        elif k == "subs":  # two lines of words
            for dy, r in ((-0.55, 1.6), (0.55, 1.05)):
                cr.move_to(cx - q * r, cy + q * dy)
                cr.line_to(cx + q * r, cy + q * dy)
            cr.stroke()
        elif k == "guide":  # a little grid
            for dy in (-1, 0, 1):
                cr.move_to(cx - q * 1.7, cy + q * dy)
                cr.line_to(cx - q * 1.0, cy + q * dy)
                cr.move_to(cx - q * 0.4, cy + q * dy)
                cr.line_to(cx + q * 1.7, cy + q * dy)
            cr.stroke()
        elif k == "pause":  # on, or on pause: an arrow and two bars
            cr.move_to(cx - q * 1.5, cy - q)
            cr.line_to(cx - q * 0.1, cy)
            cr.line_to(cx - q * 1.5, cy + q)
            cr.close_path()
            for dx in (0.45, 1.2):
                cr.rectangle(cx + q * dx, cy - q, q * 0.42, 2 * q)
            cr.fill()
        elif k == "menu":  # two sliders
            for dy, dx in ((-0.55, -0.6), (0.55, 0.6)):
                cr.move_to(cx - q * 1.6, cy + q * dy)
                cr.line_to(cx + q * 1.6, cy + q * dy)
                cr.stroke()
                cr.new_sub_path()
                cr.arc(cx + q * dx, cy + q * dy, q * 0.42, 0, 7)
                cr.fill()
        elif k in ("before", "rewind", "ahead", "after"):  # two arrows, with a line behind them if it's to another show
            d = 1 if k in ("ahead", "after") else -1
            for dx in (-1.3, 0.1):
                cr.move_to(cx + d * q * dx, cy - q)
                cr.line_to(cx + d * q * (dx + 1.3), cy)
                cr.line_to(cx + d * q * dx, cy + q)
            cr.fill()
            if k in ("before", "after"):
                cr.move_to(cx + d * q * 1.75, cy - q)
                cr.line_to(cx + d * q * 1.75, cy + q)
                cr.stroke()
        else:
            cr.move_to(cx - q, cy)
            cr.line_to(cx + q, cy)
            if k == "louder":
                cr.move_to(cx, cy - q)
                cr.line_to(cx, cy + q)
            cr.stroke()
    font(cr, max(7, h * 0.0165), SANS, False)
    cr.set_source_rgb(0.5, 0.5, 0.53)
    for text, (a, b, kw, _kh), (a2, *_rest) in (("CHANNEL", s.keys["down"], s.keys["up"]), ("VOLUME", s.keys["softer"], s.keys["louder"]),
                                                       ("SUBTITLES", s.keys["subs"], s.keys["subs"]), ("MENU", s.keys["menu"], s.keys["menu"]),
                                                       ("GUIDE", s.keys["guide"], s.keys["guide"])):
        cr.move_to((a + a2 + kw) / 2 - cr.text_extents(text).x_advance / 2, b - h * 0.008)
        cr.show_text(text)


SEG = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg", "-": "g", " ": ""}


def lights(cr, s, on, text, subs=False):
    """The little red or green light, one for the subtitles, and the green digits on the box: the channel, or the time when it's off."""
    if s.bare:
        return
    x, y, kw, kh = s.keys["power"]
    c = (0.3, 1, 0.35) if on else (0.95, 0.16, 0.14)
    for r, a in ((kh * 0.5, 0.16), (kh * 0.3, 0.3), (kh * 0.14, 1)):
        cr.set_source_rgba(*c, a)
        cr.new_sub_path()
        cr.arc(x - kh * 0.8, y + kh / 2, r, 0, 7)
        cr.fill()
    if on and subs:
        x, y, kw, kh = s.keys["subs"]
        for r, a in ((kh * 0.4, 0.16), (kh * 0.24, 0.3), (kh * 0.12, 1)):
            cr.set_source_rgba(0.3, 1, 0.35, a)
            cr.new_sub_path()
            cr.arc(x + kw + kh * 0.7, y + kh / 2, r, 0, 7)
            cr.fill()
    a, _b, w, _h = s.digits
    b, h = s.box[1], s.box[3]
    high, wide = h * 0.4, h * 0.21
    gap = wide * 0.5
    text, _space, half = text.partition(" ")  # AM or PM, in small letters behind it
    total = sum(gap if ch == ":" else wide + gap for ch in text) - gap
    font(cr, h * 0.2, SANS)
    at, top = a + w / 2 - (total + (gap + cr.text_extents(half).x_advance if half else 0)) / 2, b + h * 0.3
    if half:
        cr.set_source_rgb(0.3, 1, 0.4)
        cr.move_to(at + total + gap, top + high)
        cr.show_text(half)
    cr.set_line_width(max(1.4, h * 0.05))
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    for ch in text:
        if ch == ":":
            cr.set_source_rgb(0.3, 1, 0.4)
            for k in (0.3, 0.7):
                cr.new_sub_path()
                cr.arc(at, top + high * k, max(1, h * 0.03), 0, 7)
            cr.fill()
            at += gap
            continue
        m = top + high / 2
        lines = {"a": (at, top, at + wide, top), "b": (at + wide, top, at + wide, m), "c": (at + wide, m, at + wide, top + high), "d": (at, top + high, at + wide, top + high),
                 "e": (at, m, at, top + high), "f": (at, top, at, m), "g": (at, m, at + wide, m)}
        for k, (x0, y0, x1, y1) in lines.items():
            cr.set_source_rgba(0.3, 1, 0.4, 1 if k in SEG.get(ch, "") else 0.07)
            cr.move_to(x0, y0)
            cr.line_to(x1, y1)
            cr.stroke()
        at += wide + gap


def draw_glass(cr, w, h, bare=False):
    """Over the picture: faint lines, darker corners, a bit of the room in the glass. Once per size. bare: a full screen, where it's a hint."""
    step = h / 240
    if step >= 2:
        cr.set_source_rgba(0, 0, 0, 0.07 if bare else 0.13)
        for i in range(240):
            cr.rectangle(0, i * step, w, step * 0.45)
        cr.fill()
    cr.save()
    cr.scale(w / (h * 4 / 3), 1)  # (the corners, not the whole left and right of a wide one)
    wide = h * 4 / 3
    dark = cairo.RadialGradient(wide / 2, h / 2, h * 0.42, wide / 2, h / 2, h * 0.88)
    dark.add_color_stop_rgba(0, 0, 0, 0, 0)
    dark.add_color_stop_rgba(1, 0, 0, 0, 0.16 if bare else 0.42)
    cr.set_source(dark)
    cr.paint()
    cr.restore()
    if bare:
        return
    shine = cairo.LinearGradient(0, 0, w * 0.5, h * 0.7)
    shine.add_color_stop_rgba(0, 1, 1, 1, 0.075)
    shine.add_color_stop_rgba(0.55, 1, 1, 1, 0.012)
    shine.add_color_stop_rgba(0.56, 1, 1, 1, 0)
    cr.set_source(shine)
    cr.paint()


def ring(cr, s):
    """You're on it, and it's off."""
    x, y, w, h = s.tube
    cr.set_source_rgba(1, 0.6, 0.62, 0.9)
    cr.set_line_width(2.5)
    round_box(cr, x - 5, y - 5, w + 10, h + 10, h * 0.055)
    cr.stroke()
