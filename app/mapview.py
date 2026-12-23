"""A small slippy map for GTK3 (cairo): dark map tiles, network dots, your track and
your position. Drag to pan, scroll to zoom, click a dot to see what it is.

Tiles: CARTO's dark basemap by default (OpenStreetMap data), cached on disk so a
re-drawn area never downloads twice. Without internet the dots still draw on a grid.
"""
import math
import os
import queue
import threading
import urllib.request

import cairo
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

import privacy
import sysutil as su

TILE = 256
CACHE = os.path.join(su.HOME, ".cache", "jays-tech-station", "tiles")
OSM = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
# (url, subdomains, attribution, darken?) — both use OpenStreetMap's own tiles (no key, no account);
# "dark" is the same tiles turned grey, inverted and dimmed on this PC.
STYLES = {
    "dark": (OSM, "", "© OpenStreetMap contributors", True),
    "street": (OSM, "", "© OpenStreetMap contributors", False),
}
UA = "JaysTechStation/2.9 (personal wardriving map; Linux desktop app)"


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def project(lat, lon, z):
    """lat/lon → world pixel at zoom z (Web Mercator)."""
    lat = max(-85.05, min(85.05, lat))
    n = TILE * (2 ** z)
    x = (lon + 180.0) / 360.0 * n
    r = math.radians(lat)
    y = (1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * n
    return x, y


def wrap(lon):
    """The map repeats sideways, so a click can land on a copy of the world: -434 is really -74."""
    return (lon + 180.0) % 360.0 - 180.0


def unproject(x, y, z):
    n = TILE * (2 ** z)
    lon = wrap(x / n * 360.0 - 180.0)
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return lat, lon


class _Tiles:
    """Disk + memory tile cache with two download workers."""

    def __init__(self, style, on_ready):
        self.style = style
        self.on_ready = on_ready
        self.mem = {}
        self.order = []
        self.pending = set()
        self.failed = {}
        self.q = queue.Queue()
        self.offline = False
        self.blocked = ""   # why map pictures aren't being fetched, if you said not to
        for _ in range(2):
            threading.Thread(target=self._worker, daemon=True).start()

    def path(self, z, x, y):
        return os.path.join(CACHE, "osm", str(z), str(x), f"{y}.png")  # both styles share the download

    def get(self, z, x, y):
        key = (self.style, z, x, y)
        if key in self.mem:
            return self.mem[key]
        p = self.path(z, x, y)
        if os.path.exists(p):
            surf = self._load(p)
            if surf:
                self._keep(key, surf)
                return surf
        was, self.blocked = self.blocked, privacy.why_not("maps")
        if self.blocked:
            return None
        if was:
            self.failed.clear()
        if key not in self.pending and self.failed.get(key, 0) < 2:
            self.pending.add(key)
            self.q.put(key)
        return None

    def _load(self, p):
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file(p)
            src = Gdk.cairo_surface_create_from_pixbuf(pb, 1, None)
        except Exception:  # noqa: BLE001
            return None
        if not STYLES[self.style][3]:
            return src
        # dark mode: grey it out, flip light↔dark, dim it, and give it a faint red cast
        surf = cairo.ImageSurface(cairo.FORMAT_RGB24, TILE, TILE)
        cr = cairo.Context(surf)
        cr.set_source_surface(src, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_HSL_SATURATION)
        cr.set_source_rgb(0.5, 0.5, 0.5)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_DIFFERENCE)
        cr.set_source_rgb(1, 1, 1)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_MULTIPLY)
        cr.set_source_rgb(0.62, 0.58, 0.62)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        cr.set_source_rgba(0.9, 0.28, 0.3, 0.04)
        cr.paint()
        return surf

    def _keep(self, key, surf):
        self.mem[key] = surf
        self.order.append(key)
        if len(self.order) > 300:
            self.mem.pop(self.order.pop(0), None)

    def _worker(self):
        n = 0
        while True:
            key = self.q.get()
            style, z, x, y = key
            url, subs = STYLES[style][0], STYLES[style][1]
            n += 1
            url = url.format(s=subs[n % len(subs)] if subs else "", z=z, x=x, y=y)
            p = self.path(z, x, y)
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with privacy.urlopen(req, "maps", timeout=12) as r:
                    data = r.read()
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p + ".part", "wb") as f:
                    f.write(data)
                os.replace(p + ".part", p)
                self.offline = False
            except Exception:  # noqa: BLE001
                self.failed[key] = self.failed.get(key, 0) + 1
                self.offline = True
            self.pending.discard(key)
            GLib.idle_add(lambda: (self.on_ready(), False)[1])


class MapView(Gtk.DrawingArea):
    def __init__(self, style="dark", on_pick=None, on_menu=None):
        super().__init__()
        self.set_size_request(400, 360)
        self.z = 4
        self.cx, self.cy = project(39.5, -98.35, self.z)  # middle of the US until there's data
        self.points = []      # (lat, lon, rgb, payload)
        self.track = []       # [(lat, lon)]
        self.me = None        # (lat, lon, acc)
        self.picked = None
        self.on_pick = on_pick
        self.on_menu = on_menu  # right-click: on_menu(lat, lon, event)
        self.ask = None         # while set, the next click gives its place to ask(lat, lon) instead of picking a dot
        self.banner = None      # (big line, small line) across the top of the map
        self.style = style
        self.tiles = _Tiles(style, self.queue_draw)
        self._drag = None
        self._proj_cache = (None, [])
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.SCROLL_MASK |
                        Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self.connect("draw", self._draw)
        self.connect("button-press-event", self._press)
        self.connect("button-release-event", self._release)
        self.connect("motion-notify-event", self._motion)
        self.connect("scroll-event", self._scroll)

    # ------------------------------------------------------------ data in
    def set_style(self, style):
        if style in STYLES and style != self.style:
            self.style = style
            self.tiles.style = style  # same two download workers (OSM asks apps to stay at two)
            self.tiles.mem.clear()
            self.tiles.order.clear()
            self.queue_draw()

    def set_points(self, pts):
        self.points = pts
        self._proj_cache = (None, [])
        self.queue_draw()

    def set_track(self, track):
        self.track = track or []
        self.queue_draw()

    def set_me(self, lat, lon, acc=None, follow=False):
        self.me = (lat, lon, acc) if lat is not None else None
        if follow and self.me:
            self.center_on(lat, lon)
        self.queue_draw()

    def ask_place(self, fn):
        """The next click gives its place to fn(lat, lon). It says so on the map itself. None = never mind."""
        self.ask = fn
        self.say("Click where you are", "Search your town, scroll to zoom, drag to move") if fn else self.say(None)
        win = self.get_window()
        if win:
            win.set_cursor(Gdk.Cursor.new_from_name(self.get_display(), "crosshair") if fn else None)

    def say(self, big, small="", secs=0):
        """A message on the map, for some seconds or until the next one."""
        b = self.banner = (big, small) if big else None
        self.queue_draw()
        if secs:
            GLib.timeout_add_seconds(secs, lambda: (self.banner is b and self.say(None), False)[1])

    def center_on(self, lat, lon, z=None):
        if z is not None:
            self.z = max(2, min(19, z))
        self.cx, self.cy = project(lat, lon, self.z)
        self._proj_cache = (None, [])
        self.queue_draw()

    def fit(self):
        self._fit([(p[0], p[1]) for p in self.points] + list(self.track))

    def show_box(self, lat, lon, box=None):
        """Goes to a place, zoomed so all of it (south, west, north, east) shows."""
        if box and box[0] < box[2] and box[1] < box[3]:
            self._fit([box[:2], box[2:]])
            self.center_on(*unproject(self.cx, self.cy, self.z), min(self.z, 17))
        else:
            self.center_on(lat, lon, 13)

    def _fit(self, pts):
        if not pts:
            return
        lats, lons = [p[0] for p in pts], [p[1] for p in pts]
        w, h = max(200, self.get_allocated_width()), max(200, self.get_allocated_height())
        for z in range(18, 2, -1):
            x0, y0 = project(max(lats), min(lons), z)
            x1, y1 = project(min(lats), max(lons), z)
            if x1 - x0 < w * 0.85 and y1 - y0 < h * 0.85:
                break
        self.z = z
        self.cx, self.cy = (x0 + x1) / 2, (y0 + y1) / 2
        self._proj_cache = (None, [])
        self.queue_draw()

    # ------------------------------------------------------------ drawing
    def _projected(self):
        if self._proj_cache[0] == self.z:
            return self._proj_cache[1]
        pr = []
        for p in self.points:
            x, y = project(p[0], p[1], self.z)
            pr.append((x, y, p))
        self._proj_cache = (self.z, pr)
        return pr

    def _draw(self, _w, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        self.cx %= TILE * 2 ** self.z  # dragged onto a copy of the world? Back to the real one, where the dots are
        ox, oy = self.cx - w / 2, self.cy - h / 2
        cr.set_source_rgb(0.055, 0.055, 0.065)
        cr.paint()
        # tiles
        n = 2 ** self.z
        missing = 0
        for tx in range(int(ox // TILE), int((ox + w) // TILE) + 1):
            for ty in range(int(oy // TILE), int((oy + h) // TILE) + 1):
                if ty < 0 or ty >= n:
                    continue
                surf = self.tiles.get(self.z, tx % n, ty)
                px, py = tx * TILE - ox, ty * TILE - oy
                if surf:
                    cr.set_source_surface(surf, px, py)
                    cr.paint()
                else:
                    missing += 1
                    cr.set_source_rgb(0.09, 0.085, 0.10)
                    cr.rectangle(px + 0.5, py + 0.5, TILE - 1, TILE - 1)
                    cr.set_line_width(1)
                    cr.stroke()
        # track
        if len(self.track) > 1:
            cr.set_source_rgba(0.9, 0.28, 0.30, 0.85)
            cr.set_line_width(3)
            cr.set_line_join(cairo.LINE_JOIN_ROUND)
            for i, (la, lo) in enumerate(self.track):
                x, y = project(la, lo, self.z)
                (cr.move_to if i == 0 else cr.line_to)(x - ox, y - oy)
            cr.stroke()
        # dots (biggest zoom → bigger dots)
        r = 2.2 if self.z < 14 else (3.2 if self.z < 16 else 4.5)
        by_col = {}
        for x, y, p in self._projected():
            sx, sy = x - ox, y - oy
            if -6 < sx < w + 6 and -6 < sy < h + 6:
                by_col.setdefault(p[2], []).append((sx, sy))
        for rgb, xy in by_col.items():
            cr.set_source_rgba(*rgb, 0.9)
            for sx, sy in xy:
                if r < 3:
                    cr.rectangle(sx - r, sy - r, r * 2, r * 2)
                else:
                    cr.new_sub_path()
                    cr.arc(sx, sy, r, 0, 2 * math.pi)
            cr.fill()
        # picked
        if self.picked:
            x, y = project(self.picked[0], self.picked[1], self.z)
            cr.set_source_rgb(1, 1, 1)
            cr.set_line_width(2)
            cr.arc(x - ox, y - oy, r + 5, 0, 2 * math.pi)
            cr.stroke()
        # me
        if self.me:
            x, y = project(self.me[0], self.me[1], self.z)
            x, y = x - ox, y - oy
            if self.me[2]:
                mpp = 156543.03 * math.cos(math.radians(self.me[0])) / (2 ** self.z)
                cr.set_source_rgba(0.35, 0.65, 1, 0.18)
                cr.arc(x, y, max(8, self.me[2] / mpp), 0, 2 * math.pi)
                cr.fill()
            cr.set_source_rgb(1, 1, 1)
            cr.arc(x, y, 8, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgb(0.35, 0.65, 1)
            cr.arc(x, y, 5.5, 0, 2 * math.pi)
            cr.fill()
        # attribution + offline note
        txt = STYLES[self.style][2]
        if missing and (self.tiles.blocked or self.tiles.offline):
            txt = f"{self.tiles.blocked or 'Map tiles need internet'} (dots still work) · " + txt
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(10.5)
        ext = cr.text_extents(txt)
        cr.set_source_rgba(0, 0, 0, 0.6)
        cr.rectangle(w - ext.width - 14, h - 18, ext.width + 14, 18)
        cr.fill()
        cr.set_source_rgba(0.85, 0.82, 0.86, 0.9)
        cr.move_to(w - ext.width - 7, h - 5)
        cr.show_text(txt)
        # zoom hint
        cr.set_source_rgba(0, 0, 0, 0.55)
        cr.rectangle(8, 8, 46, 20)
        cr.fill()
        cr.set_source_rgba(0.85, 0.82, 0.86, 0.9)
        cr.move_to(14, 22)
        cr.show_text(f"z {self.z}")
        if self.banner:
            self._draw_banner(cr, w)
        return False

    def _draw_banner(self, cr, w):
        lines = [(t, size, y) for t, size, y in zip(self.banner, (17, 12), (27, 46)) if t]
        high = 58 if len(lines) > 1 else 40
        cr.set_source_rgba(0.78, 0.13, 0.17, 0.95)
        wide = 0
        for t, size, _y in lines:
            cr.set_font_size(size)
            wide = max(wide, cr.text_extents(t).x_advance)
        cr.rectangle((w - wide) / 2 - 22, 10, wide + 44, high)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        for t, size, y in lines:
            cr.set_font_size(size)
            cr.move_to((w - cr.text_extents(t).x_advance) / 2, 10 + y)
            cr.show_text(t)

    # ------------------------------------------------------------ input
    def _at(self, ev):
        """The (lat, lon) under the pointer."""
        w, h = self.get_allocated_width(), self.get_allocated_height()
        return unproject(self.cx - w / 2 + ev.x, self.cy - h / 2 + ev.y, self.z)

    def _press(self, _w, ev):
        if ev.button == 3 and self.on_menu:
            self.on_menu(*self._at(ev), ev)
            return True
        if ev.button == 1:
            self._drag = (ev.x, ev.y, self.cx, self.cy, False)
        return True

    def _motion(self, _w, ev):
        if self._drag:
            x0, y0, cx, cy, moved = self._drag
            dx, dy = ev.x - x0, ev.y - y0
            if moved or abs(dx) + abs(dy) > (12 if self.ask else 4):  # a wobbly click still counts when you're marking a place
                self._drag = (x0, y0, cx, cy, True)
                self.cx, self.cy = cx - dx, cy - dy
                self.queue_draw()
        return True

    def _release(self, _w, ev):
        if self._drag and not self._drag[4]:
            if self.ask:
                ask, where = self.ask, self._at(ev)
                self.ask_place(None)
                ask(*where)
            else:
                self._pick(ev.x, ev.y)
        self._drag = None
        return True

    def _pick(self, x, y):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        ox, oy = self.cx - w / 2, self.cy - h / 2
        best, bd = None, 12 ** 2
        for px, py, p in self._projected():
            d = (px - ox - x) ** 2 + (py - oy - y) ** 2
            if d < bd:
                best, bd = p, d
        self.picked = best
        self.queue_draw()
        if self.on_pick:
            self.on_pick(best[3] if best else None)

    def _scroll(self, _w, ev):
        d = 0
        if ev.direction == Gdk.ScrollDirection.UP:
            d = 1
        elif ev.direction == Gdk.ScrollDirection.DOWN:
            d = -1
        elif ev.direction == Gdk.ScrollDirection.SMOOTH:
            ok, _dx, dy = ev.get_scroll_deltas()
            d = -1 if dy > 0.3 else (1 if dy < -0.3 else 0)
        nz = max(2, min(19, self.z + d))
        if nz != self.z:
            w, h = self.get_allocated_width(), self.get_allocated_height()
            mx, my = self.cx - w / 2 + ev.x, self.cy - h / 2 + ev.y
            lat, lon = unproject(mx, my, self.z)
            self.z = nz
            nx, ny = project(lat, lon, nz)
            self.cx, self.cy = nx - ev.x + w / 2, ny - ev.y + h / 2
            self._proj_cache = (None, [])
            self.queue_draw()
        return True
