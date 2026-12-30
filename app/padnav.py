"""Tech Station with a game controller: a ring around where you are, and buttons to move it, open things and go back. Only
listens while one of our windows is in front, so it never clicks anything while you play."""
import os

from gi.repository import Gdk, GLib, Gtk

import gamepad as gp
import homeinfo as hi
import kodi
import layout
import sysutil as su
import ui
from pages import keys

AGAIN, FASTER = 380, 110  # ms: holding a direction repeats, first after a moment
PUSHED = 350              # ms: on the TV, a stick that's still pushed after this winds. Before that it was a flick
SQUEEZE = 70              # ms: L2 and R2 have to be down this long. They change the page, and a broken one twitches
CHECK = 1000              # ms: pads that come and go, and whether we're still in front
TICK, SPEED = 16, 22      # ms and pixels per tick for the right stick
MOVES = ("up", "down", "left", "right")
TABS = ("l2", "r2", "start")  # these do the same everywhere (but see _for_tv)
TEXT = (Gtk.Entry, Gtk.TextView)
CLICKS = (Gtk.Button, Gtk.Switch, Gtk.ComboBox, Gtk.Scale, Gtk.SpinButton, Gtk.TreeView, Gtk.ListBoxRow, Gtk.Expander, *TEXT)
WHOLE = (Gtk.ComboBox, Gtk.SpinButton, Gtk.TreeView, Gtk.Button, Gtk.Entry, Gtk.TextView)  # what's inside isn't its own stop


# ------------------------------------------------------------------ where to go. Rectangles are (x, y, wide, high)
def nearest(here, spots, way):
    """The key of the best place to go from here, or None. Straight ahead beats close by but off to the side."""
    side = way in ("left", "right")
    x, y, w, h = here if not side else (here[1], here[0], here[3], here[2])
    best = None
    for key, r in spots.items():
        rx, ry, rw, rh = r if not side else (r[1], r[0], r[3], r[2])
        ahead = ry + rh / 2 - (y + h / 2)
        gap = ry - (y + h) if way in ("down", "right") else y - (ry + rh)
        if way in ("up", "left"):
            ahead = -ahead
        if ahead <= 0 or gap < -min(h, rh) / 2:
            continue
        off = max(0, rx - (x + w), x - (rx + rw))
        level = min(x + w, rx + rw) - max(x, rx) > 0.3 * min(w, rw)
        score = (side and not level, max(0, gap) + 3 * off + 0.2 * abs(rx + rw / 2 - (x + w / 2)))
        if best is None or score < best[0]:
            best = score, key
    return best and best[1]


def is_text(w):
    """A box you type in. (A number box is one too, to GTK, but those have their own way.)"""
    return isinstance(w, TEXT) and not isinstance(w, Gtk.SpinButton)


def inside(w):
    """Everything in w that ✕ can do something with."""
    if not w.get_mapped() or not w.is_sensitive():
        return
    # (a dropdown hands the focus to the button inside it)
    if isinstance(w, CLICKS) and (w.get_can_focus() or isinstance(w, Gtk.ComboBox)) and w.get_allocated_width() > 1 and \
            not (is_text(w) and not w.get_editable()):
        yield w
    if isinstance(w, Gtk.Container) and not isinstance(w, WHOLE):
        kids = []
        w.forall(kids.append)
        for k in kids:
            yield from inside(k)


def scroller(w):
    return w.get_ancestor(Gtk.ScrolledWindow)


class PhoneTip(Gtk.Window):
    """The little note under a text box: type on your phone. Its own window, so it also fits when the question is small. It
    never takes the focus, or your typing would end up here."""

    def __init__(self, box):
        super().__init__(type=Gtk.WindowType.POPUP, type_hint=Gdk.WindowTypeHint.TOOLTIP, accept_focus=False,
                         transient_for=box.get_toplevel())
        self.box = box
        look = self.get_screen().get_rgba_visual()
        if look and self.get_screen().is_composited():
            self.set_visual(look)
        self.title, self.text = ui.label("", "b"), ui.label("", "dim", "small", wrap=True)
        self.text.set_width_chars(46)  # fixed, so it knows how tall it gets
        self.text.set_max_width_chars(46)
        self.add(ui.cls(ui.hbox(ui.Icon("smartphone", 26), ui.vbox(self.title, self.text, gap=2), gap=12), "phone-tip"))
        ui.cls(self, "phone-tip-window")
        self.update()
        self.get_child().show_all()
        self.connect("size-allocate", lambda _w, a: GLib.idle_add(self.place, a.width, a.height))
        self.show()
        self.src = GLib.timeout_add(1000, self.update)  # it notices when your phone connects

    def update(self):
        for label, words in zip((self.title, self.text), keys.where_to_type()):
            if label.get_text() != words:
                label.set_text(words)
        return True

    def place(self, wide, high):
        """Under the box, or above it when there's no room. With a question: under the whole question, so it hides no buttons."""
        top = self.box.get_toplevel()
        win, small = top.get_window(), isinstance(top, Gtk.Dialog)
        if win is None or not self.box.get_mapped():
            return False
        x0, y0 = win.get_origin()[1:]
        x, y = (0, 0) if small else self.box.translate_coordinates(top, 0, 0)
        tall = top.get_allocated_height() if small else min(self.box.get_allocated_height(), 160)
        area = self.get_display().get_monitor_at_window(win).get_workarea()
        x, y, end = x0 + x, y0 + y, area.y + area.height
        under, over = y + tall + 8, y - high - (40 if small else 8)  # (40: the question's title bar)
        self.move(max(area.x, min(x, area.x + area.width - wide)), under if under + high <= end else max(area.y, over))
        return False

    def close(self):
        GLib.source_remove(self.src)
        self.destroy()


class Nav:
    def __init__(self, app):
        self.app, self.win = app, None
        self.pads, self.watches = {}, {}
        self.on = False           # are you using the pad right now? (the ring and the hints show)
        self.aside = ""           # why we leave the pad alone, if we do
        self.ringed = self.held = self.picker = self.tip = None
        self.last = None          # (window, spot, page) of the ring, in case that button is gone
        self.way, self._again, self._tick, self._check = None, 0, 0, 0
        self.seen = None          # the last dialog we put the ring in
        self.glide = None         # the ring that floats above the window (glide.py), if it has one
        self._hold = None         # (its timer, which one): □, △, L1, R1 or a stick is down on the TV
        self._kept = None         # (which one, the TV): it's down for so long that it does the other thing, until you let go
        self._squeezed = {}       # {(controller, L2 or R2): the timer until it counts}
        self.away = 0             # how many checks in a row nothing of ours was in front

    def attach(self, win):
        self.win, self.glide = win, getattr(win, "glide", None)
        if self.glide:
            self.glide.woken = lambda clicked: clicked and self.sleep()
            win.stack.connect("notify::visible-child", lambda *_: self.glide.hold())
        win.connect("notify::is-active", lambda *_: GLib.timeout_add(150, self._front_changed))
        for sig in ("button-press-event", "key-press-event"):
            win.connect(sig, lambda _w, ev: (self._by_hand(ev), False)[1])
        self._click = Gtk.GestureMultiPress(widget=win, button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self._click.connect("pressed", lambda *_: self.on and self.sleep())  # (a button keeps its clicks to itself, so the above misses those)
        self._front_changed()

    def _by_hand(self, ev):
        """The mouse or the keyboard. But what you type into a text box may well come from your phone."""
        if self.on and not (is_text(self.held) and ev.type == Gdk.EventType.KEY_PRESS):
            self.sleep()

    # ------------------------------------------------------------ listening
    def front(self):
        """Our window you're looking at, if any."""
        return next((w for w in Gtk.Window.list_toplevels() if w.is_active() and w.get_mapped()), None)

    def _front_changed(self):
        if not su.conf_get("pad_nav", True):
            self.stop()
        elif self.front() is not None and not self._check:
            self._look()
            self._check = GLib.timeout_add(CHECK, self._look)
        return False  # (went to another program? _look() notices)

    def changed(self):
        """The switch in Settings."""
        self._front_changed()

    def _look(self):
        """Who's there? Also stops listening once you go to another program."""
        self.away = self.away + 1 if self.front() is None else 0
        # between a question and the window behind it, nothing is in front for a moment. That isn't leaving
        if self.away > 1 or not su.conf_get("pad_nav", True):
            self._check = 0
            self.stop()
            return False
        there = gp.nodes()
        for node in [n for n in self.pads if n not in there]:
            self.lose(node)
        self.aside = "AntiMicroX is moving the mouse with the controller" if there and gp.mapper_open() else ""
        for node in there:
            if node not in self.pads and not self.aside:
                try:
                    pad = gp.open_pad(node)
                except OSError as e:
                    print("controller:", e)
                    continue
                if pad:
                    self.add(pad)
        if self.aside:
            for node in list(self.pads):
                self.lose(node)
        if self.on and self.last and self.last[0] is not self.front():
            self._show()  # a question popped up, or went away
        if is_text(self.held) and not (self.held.get_mapped() and self.held.is_focus()):  # you typed Tab, or Enter closed it
            self._let_go()
            self._show()
        return True

    def add(self, pad):
        self.pads[pad.node] = pad
        self.watches[pad.node] = GLib.io_add_watch(pad.fd, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP |
                                                   GLib.IOCondition.ERR, lambda _f, cond: self._read(pad, cond))
        self._note()

    def _read(self, pad, cond):
        data = b""
        if cond & GLib.IOCondition.IN:
            try:
                data = os.read(pad.fd, 1024)
            except BlockingIOError:
                return True
            except OSError:
                pass
        if not data:  # unplugged
            self.watches.pop(pad.node, None)
            self.lose(pad.node)
            return False
        tv = self._tv()
        pad.winds = tv.winds() if tv else ""
        for key, down in pad.feed(data):
            (self._squeeze if key in gp.SQUEEZES else self.press)(key, down, pad)
        if pad.scroll and not self._tick:
            self._tick = GLib.timeout_add(TICK, self._scroll, pad)
        return True

    def lose(self, node):
        pad = self.pads.pop(node, None)
        src = self.watches.pop(node, None)
        if src:
            GLib.source_remove(src)
        if pad:
            os.close(pad.fd)
            pad.scroll = 0.0
            for at in [a for a in self._squeezed if a[0] == node]:
                GLib.source_remove(self._squeezed.pop(at))
            self._let_wind()
        self._note()
        if not self.pads:
            self._stop_moving()
            self.sleep()

    def stop(self):
        if self._check:
            GLib.source_remove(self._check)
            self._check = 0
        for node in list(self.pads):
            self.lose(node)

    def _note(self):
        """Tells DS4 Hub that we have the pad, so its mouse mode stands aside while we're in front."""
        path = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "", "jays-tech-station-pad")
        if not os.path.isabs(path) or su.FAKE:
            return
        try:
            if self.pads:
                with open(path, "w") as f:
                    f.write(str(os.getpid()))
            elif os.path.exists(path):
                os.remove(path)
        except OSError as e:
            print("controller note:", e)

    # ------------------------------------------------------------ the buttons
    def _squeeze(self, key, down, pad):
        """L2 and R2 count once they've been down for a moment, and not at all if they press themselves or you switched them off."""
        at = pad.node, key
        src = self._squeezed.pop(at, None)
        if src:
            GLib.source_remove(src)
        if down:
            if not pad.worn(key) and su.conf_get("pad_rooms", True):
                # (idle: if we were busy, what it did in the meantime is read first)
                self._squeezed[at] = GLib.timeout_add(SQUEEZE, self._squeezed_enough, at, pad, priority=GLib.PRIORITY_DEFAULT_IDLE)
            return
        if src and pad.lasted.get(key, 0) >= SQUEEZE:  # you did mean it, we were just slow
            self.press(key, True, pad)
        self.press(key, False, pad)
        if pad.worn(key) and key not in pad.told:
            pad.told.add(key)
            if self.app:
                self.app.say(f"{key.upper()} on this controller keeps pressing itself, so it's ignored until you connect it again.")
            self.hint()

    def _squeezed_enough(self, at, pad):
        self._squeezed.pop(at, None)
        self.press(at[1], True, pad)
        return False

    def _rooms_by_pad(self):
        """L2 and R2 as the hint writes them, or "" if they do nothing."""
        return " ".join(k.upper() for k in gp.SQUEEZES if not self.pad.worn(k)) if su.conf_get("pad_rooms", True) else ""

    def press(self, key, down, pad):
        if not down:
            if key == self.way:
                self._stop_moving()
            elif self._kept and key == self._kept[0]:
                self._let_wind()
            elif self._hold and key == self._hold[1]:
                GLib.source_remove(self._hold[0])
                self._hold = None
                if self._tv():
                    self._tv().remote(key)
                    self.hint()
            return
        if self.front() is None:  # another program's turn
            return
        self._put_mouse_away()
        tv = self._tv()
        if key in gp.WINDS and (not tv or self.way in ("up", "down")):
            return
        if key in ("up", "down") and (self._hold and self._hold[1] in gp.WINDS or self._kept and self._kept[0] in gp.WINDS):
            return  # (a thumb that isn't quite level shouldn't change the channel)
        if tv and self._for_tv(key):  # it's on: the pad is the remote, from the first press
            self.on, self.pad = True, pad
            if key in tv.HELD:  # a tap or a hold
                self._hold = self._hold or (GLib.timeout_add(PUSHED if key in gp.WINDS else tv.HOLD, self._held_down), key)
                return
        if not self.on:  # the first press only shows you where you are
            self.on, self.pad = True, pad
            return self._later(self._show)
        self.pad = pad
        if key in MOVES:
            self._stop_moving()
            self.way = key
            self._again = GLib.timeout_add(AGAIN, self._repeat)
        # never from in here: a click can open a dialog, and that one must hear the pad too
        self._soon(lambda: self.do(key))

    def _put_mouse_away(self):
        if self.glide:
            self.glide.pointer(False)

    @staticmethod
    def _later(fn):
        GLib.idle_add(lambda: (fn(), False)[1])

    @staticmethod
    def _soon(fn):
        """The same, but before the next picture is drawn. What you press comes first."""
        GLib.idle_add(lambda: (fn(), False)[1], priority=GLib.PRIORITY_HIGH_IDLE)

    def _held_down(self):
        key, self._hold, tv = self._hold[1], None, self._tv()
        if tv:
            self._kept = key, tv
            tv.remote(key, held=True)
            self.hint()
        return False

    def _let_wind(self):
        """You let go of it, or the controller is gone."""
        kept, self._kept = self._kept, None
        if kept:
            kept[1].let_go()

    def _repeat(self):
        if self.way:
            self._again = GLib.timeout_add(FASTER, self._repeat)
            way = self.way
            self._soon(lambda: self.do(way))
        return False

    def _stop_moving(self):
        if self._again:
            GLib.source_remove(self._again)
        self.way, self._again = None, 0

    def do(self, key):
        top = self.front()
        if top is None or not self.on:
            return
        tv = self._tv()
        if tv and self._for_tv(key):
            tv.remote(key)
            return self._show()
        dim = getattr(self.win, "dim", None)
        if dim and dim.on:  # △ is for the music. Anything else brings the lights back
            if key == "north":
                return self._music()
            dim.close()
            if self.glide:  # (that gave the pointer back)
                self.glide.pointer(True)
                self.glide.pointer(False)
            return self.follow()
        # The page may have changed after this. Set now, because a click that asks something only returns once you've answered
        GLib.timeout_add(180, lambda: (self._show(), False)[1])
        if key in MOVES:
            if not (self.held and self._turn(key)):
                self._move(top, key)
        elif key == "open":
            self._open(top)
        elif key == "back":
            self._back(top)
        elif key in ("l1", "r1") and hasattr(top, "flip") and not self.picker and not self.held:  # a window with tabs
            top.flip(1 if key == "r1" else -1)
        elif top is self.win and not self.picker and not self.held:
            {"l1": lambda: self._tab(-1), "r1": lambda: self._tab(1), "west": self._pin, "north": self._music,
             "l2": lambda: self._room(-1), "r2": lambda: self._room(1), "start": self.win.toggle_full}[key]()
        if self.front() is not top:  # that question is gone again
            self._show()

    # ------------------------------------------------------------ the ring
    def spots(self, top):
        """{widget: its rectangle} for everything you can go to now."""
        root = self.picker or top
        out = {}
        for w in inside(root):
            at = w.translate_coordinates(top, 0, 0)
            if at:
                out[w] = (at[0], at[1], w.get_allocated_width(), w.get_allocated_height())
        return out

    def _within_reach(self, top, spots, here):
        """Leaves out what's scrolled out of sight, unless it's on the page you're scrolling yourself."""
        mine, out = scroller(here) if here else None, {}
        for w, r in spots.items():
            sc = scroller(w)
            if sc is not None and sc is not mine:
                at = sc.translate_coordinates(top, 0, 0)
                if at:  # only the part you can see counts
                    y, end = max(r[1], at[1]), min(r[1] + r[3], at[1] + sc.get_allocated_height())
                    if end <= y:
                        continue
                    r = (r[0], y, r[2], end - y)
            out[w] = r
        return out

    def here(self, top, spots):
        w = top.get_focus()
        while w is not None and w not in spots:
            w = w.get_parent()
        return w

    def _start(self, top, spots):
        """Where the ring goes when it isn't anywhere yet."""
        if isinstance(top, Gtk.Dialog) and top is not self.seen:
            self.seen = top
            box = next((w for w in spots if is_text(w) and not getattr(w, "aside", False)), None)
            if box is not None:  # it wants you to type something
                self._later(lambda: top.get_mapped() and self.here(top, (box,)) and self._type(box))
                return box
            if getattr(top, "start_at", None) in spots:  # (it has nothing to erase, and more to do than close it)
                return top.start_at
            no = top.get_widget_for_response(Gtk.ResponseType.CANCEL)
            if no in spots:  # a stray ✕ must never erase anything
                return no
        if self.last and self.last[0] is top and self.last[2] == self._page():  # (a new page starts at its top)
            near = min(spots, key=lambda w: abs(spots[w][0] - self.last[1][0]) + abs(spots[w][1] - self.last[1][1]), default=None)
            if near is not None:
                return near
        page = {w: r for w, r in spots.items() if top is not self.win or w.is_ancestor(self.win.stack)} or spots
        return min(page, key=lambda w: (page[w][1], page[w][0]), default=None)

    def _show(self, tries=8):
        """Put the ring where you are."""
        top = self.front()
        if top is None or not self.on:
            return
        if self._tv():  # no ring over the picture
            if self.ringed is not None:
                self._unring()
                self.ringed = None
            if self.glide:
                self.glide.clear()
            return self.hint()
        spots = self.spots(top)
        new = isinstance(top, Gtk.Dialog) and top is not self.seen
        w = None if new else self.here(top, spots)
        w = w or self._start(top, self._within_reach(top, spots, None))
        if w is None and tries:  # not drawn yet
            GLib.timeout_add(120, lambda: (self._show(tries - 1), False)[1])
        self.ring(top, w)

    def follow(self):
        """Something else moved the focus on purpose: the ring goes along."""
        if self.on:
            self._later(self._show)

    def ring(self, top, w):
        if self.ringed is not None and self.ringed is not w:
            self._unring()
        self.ringed = w
        # in a question, a list that popped up or the title bar of a window, it's drawn on the button itself
        glide = self.glide if self.glide and top is self.win and not self.picker and self.glide.can(w) else None
        if w is not None:
            if self.here(top, (w,)) is None:
                sc = scroller(w)
                adj = sc.get_vadjustment() if glide and sc else None
                was = adj.get_value() if adj else 0
                w.grab_focus_without_selecting() if isinstance(w, Gtk.Entry) else w.grab_focus()
                if adj:  # GTK scrolls to it in its own way. We do that, or the two would pull at each other
                    adj.set_value(was)
            w.get_style_context().add_class("pad-here")
            ctx = w.get_style_context()  # (the same button can move from the title bar to the full screen and back)
            (ctx.add_class if glide else ctx.remove_class)("pad-glide")
            at = w.translate_coordinates(top, 0, 0)
            self.last = (top, at, self._page()) if at else self.last
            self._into_view(w, glide)
        if glide:
            glide.go(w)
        elif self.glide:
            self.glide.clear()
        self.hint()

    def _unring(self):
        for name in ("pad-here", "pad-glide"):
            self.ringed.get_style_context().remove_class(name)

    @staticmethod
    def _into_view(w, glide=None):
        sc = scroller(w)
        if sc is None or not isinstance(sc.get_child(), Gtk.Viewport):
            return
        at, adj = w.translate_coordinates(sc.get_child().get_child(), 0, 0), sc.get_vadjustment()
        if at:
            under = ui.px(52) if getattr(w.get_toplevel(), "full", False) else 40  # clear of the hints, which float there
            top, bottom, room = at[1] - 40, at[1] + w.get_allocated_height() + under, adj.get_page_size()
            now = glide.heading(adj) if glide else adj.get_value()
            to = max(0, top) if top < now else min(top, bottom - room) if bottom > now + room else None
            if to is not None:
                glide.slide(adj, to) if glide else adj.set_value(to)

    def sleep(self):
        """You're back at the mouse or the keyboard."""
        self.on = False
        self._let_go()
        self._close_picker()
        if self.ringed is not None:
            self._unring()
            self.ringed = None
        if self.glide:
            self.glide.clear()
            self.glide.pointer(True)
        self.hint()

    def hint(self):
        label = getattr(self.win, "pad_hint", None)
        if label is None:
            return
        if self.on and self.pads and self._tv():
            label.set_text(self._tv().hint(self.pad.labels(), gp.START[self.pad.brand]))
            label.show()
        elif self.on and self.pads:
            yes, no, west, north = self.pad.labels()
            w, home, watch = self.ringed, self._page() == "home", self._watch()
            bits = [f"{yes} " + ("Done" if self.held else "Type" if is_text(w) else
                                "Adjust" if isinstance(w, (Gtk.Scale, Gtk.SpinButton)) else "Open")]
            bits.append(f"{no} " + ("" if is_text(self.held) else "Let go" if self.held else "Close" if self.picker or home and self._open_door() or watch and watch.inside(w) else
                                    "" if home else "Home"))
            title = self._title_here()
            if title and (kodi.far(title) or "on" in getattr(w, "t", {})):
                bits.append(f"{west} " + ("From the start" if "on" in getattr(w, "t", {}) else "Start over"))
            bits += [f"{west} Pin"] * bool(home and self._page_here()) + [f"{north} Play / pause"] * bool(self._song())
            if watch and watch.jumps(w):
                bits.append(f"L1 R1 {watch.jumps(w)}")
            elif self._page() in layout.ROOMS:
                if self._rooms_by_pad():
                    bits.append(self._rooms_by_pad() + " Home, Media, Lab…")
                bits.append(f"{gp.START[self.pad.brand]} " + ("Window" if getattr(self.win, "full", False) else "Full screen"))
            elif self._tabs():
                bits.append("L1 R1 Tabs")
            label.set_text("     ".join(b for b in bits if b.split()[1:]))
        label.set_visible(self.on and bool(self.pads))

    # ------------------------------------------------------------ moving
    def _move(self, top, way):
        spots = self.spots(top)
        here = self.here(top, spots)
        if here is None:
            return self._show()
        reach = self._within_reach(top, spots, here)
        at = reach.pop(here)
        mine = scroller(here)
        watch = self._watch()
        if way in ("left", "right") and watch and here.is_ancestor(watch.widget):  # a row of posters ends where it ends
            reach = {w: r for w, r in reach.items() if w.is_ancestor(watch.widget) and min(at[1] + at[3], r[1] + r[3]) - max(at[1], r[1]) > 0.3 * min(at[3], r[3])}
        same = {w: r for w, r in reach.items() if scroller(w) is mine}
        to = way in ("up", "down") and nearest(at, same, way) or nearest(at, reach, way)
        if to is not None:
            self.ring(top, to)
        elif self.glide and top is self.win:
            self.glide.bump(way)

    def _scroll(self, pad):
        top = self.front()
        if not pad.scroll or top is None:
            self._tick = 0
            return False
        if not self.on:
            self.on, self.pad = True, pad
            self._later(self._show)
        sc = scroller(self.ringed) if self.ringed is not None else None
        if sc is None and top is self.win:
            sc = next((s for s in self._stops(self.win.stack.get_visible_child(), Gtk.ScrolledWindow)), None)
        if sc is not None:
            adj = sc.get_vadjustment()
            adj.set_value(adj.get_value() + pad.scroll * abs(pad.scroll) * SPEED)
        return True

    def _stops(self, w, kind):
        """The outermost things of one kind inside w."""
        if w is None or not w.get_mapped():
            return
        if isinstance(w, kind):
            yield w
        elif isinstance(w, Gtk.Container):
            for c in w.get_children():
                yield from self._stops(c, kind)

    # ------------------------------------------------------------ ✕
    def _open(self, top):
        w = self.here(top, self.spots(top))
        if w is None:
            return self._show()
        if self.held:
            return self._let_go(done=True)
        if self.glide and top is self.win:
            self.glide.tap()
        if is_text(w):
            self._type(w)
        elif isinstance(w, (Gtk.Scale, Gtk.SpinButton, Gtk.TreeView)):
            self.held = w
            w.get_style_context().add_class("pad-held")
            if isinstance(w, Gtk.TreeView) and not w.get_cursor()[0] and w.get_model() and len(w.get_model()):
                w.set_cursor(Gtk.TreePath.new_first())
        elif isinstance(w, Gtk.ComboBox):
            self._pick_combo(w)
        elif isinstance(w, Gtk.MenuButton) and w.get_popup():
            self._pick_menu(w, w.get_popup())
        elif isinstance(w, Gtk.Switch):
            w.set_active(not w.get_active())
        elif isinstance(w, Gtk.ListBoxRow):
            w.get_parent().emit("row-activated", w)
        elif isinstance(w, Gtk.Expander):
            w.set_expanded(not w.get_expanded())
        else:
            w.clicked()

    def _type(self, w):
        """The cursor goes in, and a note says to type on your phone."""
        if self.held is w:
            return
        self.held = w
        w.get_style_context().add_class("pad-held")
        if isinstance(w, Gtk.Entry):
            w.set_position(-1)
        self.tip = PhoneTip(w)
        self.hint()

    def _turn(self, way):
        """A direction, while you hold on to a slider, a number or a list."""
        w, more = self.held, way in ("right", "up")
        if not w.get_mapped():
            self._let_go()
            return False
        if is_text(w):
            step = Gtk.MovementStep.VISUAL_POSITIONS if way in ("left", "right") else Gtk.MovementStep.DISPLAY_LINES
            if step == Gtk.MovementStep.VISUAL_POSITIONS or isinstance(w, Gtk.TextView):
                w.emit("move-cursor", step, 1 if way in ("right", "down") else -1, False)
        elif isinstance(w, Gtk.TreeView):
            path, model = w.get_cursor()[0], w.get_model()
            if path is not None and way in ("up", "down"):
                n = path.get_indices()[0] + (1 if way == "down" else -1)
                if 0 <= n < len(model):
                    w.set_cursor(Gtk.TreePath(n))
        elif isinstance(w, Gtk.SpinButton):
            w.spin(Gtk.SpinType.STEP_FORWARD if more else Gtk.SpinType.STEP_BACKWARD, w.get_increments()[0])
        else:
            adj = w.get_adjustment()
            step = max(adj.get_step_increment(), (adj.get_upper() - adj.get_lower()) / 50)
            w.set_value(w.get_value() + (step if more else -step))
        return True

    def _let_go(self, done=False):
        w, self.held = self.held, None
        if w is None:
            return
        w.get_style_context().remove_class("pad-held")
        if self.tip:
            self.tip.close()
            self.tip = None
        if isinstance(w, Gtk.Scale):  # some only do their thing once you let go of the key or the mouse
            ev = Gdk.Event.new(Gdk.EventType.KEY_RELEASE)
            ev.window = w.get_window()
            ev.set_device(w.get_display().get_default_seat().get_keyboard())
            w.emit("key-release-event", ev)
        elif done and isinstance(w, Gtk.TreeView) and w.get_cursor()[0]:
            w.row_activated(w.get_cursor()[0], w.get_column(0))

    # ------------------------------------------------------------ choosing from a list
    def _pick_combo(self, combo):
        model, col = combo.get_model(), combo.get_entry_text_column() if combo.get_has_entry() else 0
        col = next((c for c in [col, *range(model.get_n_columns())] if c >= 0 and model.get_column_type(c).name == "gchararray"), None)
        if col is not None:
            self._pick(combo, [(row[col], lambda i=i: combo.set_active(i), i == combo.get_active()) for i, row in enumerate(model)])

    def _pick_menu(self, button, menu):
        def rows(m):
            for it in m.get_children():
                if it.get_visible() and it.get_label() and getattr(it, "heading", False):
                    yield it.get_label(), None, False
                elif it.get_visible() and it.is_sensitive() and it.get_label():
                    if it.get_submenu():
                        yield from rows(it.get_submenu())
                    else:
                        yield it.get_label(), it.activate, isinstance(it, Gtk.CheckMenuItem) and it.get_active()
        self._pick(button, list(rows(menu)))

    def _pick(self, w, choices):
        """Our own list, big enough for the ring: [(text, what it does, is it the one you have now)]"""
        if not choices:
            return
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=8)
        now = None
        for text, fn, current in choices:
            if fn is None:  # what the next ones are about
                box.pack_start(ui.label(text, "dim", "small"), False, False, 2)
                continue
            b = ui.button(("● " if current else "") + str(text), lambda fn=fn: (self._close_picker(), fn()), "quiet")
            b.get_child().set_xalign(0)
            box.pack_start(b, False, False, 0)
            now = b if current or now is None else now
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=420)
        sc.add(box)
        self.picker = pop = Gtk.Popover(relative_to=w, transitions_enabled=False)  # there at once: you may press again right away
        pop.back_to = w
        pop.add(sc)
        pop.connect("closed", lambda p: self.picker is p and self._close_picker())
        sc.show_all()
        pop.popup()
        top = self.front()
        self._later(lambda: self.picker is pop and self.ring(top, now))

    def _close_picker(self):
        pop, self.picker = self.picker, None
        if pop is not None:
            pop.popdown()
            if self.on and pop.back_to.get_mapped():
                pop.back_to.grab_focus()
            GLib.timeout_add(300, lambda: (pop.destroy(), False)[1])

    # ------------------------------------------------------------ ○, L1 and R1, □ and △
    def _back(self, top):
        if self.held:
            self._let_go()
        elif self.picker:
            self._close_picker()
        elif isinstance(top, Gtk.Dialog):
            top.response(Gtk.ResponseType.CANCEL)
        elif top is not self.win:
            top.close()
        elif self._watch() and self._watch().inside(self.ringed):
            self._watch().back()
        elif self._page() != "home":
            self.last = None
            self.win.go("home")
        elif self._open_door():
            self._open_door().set_active(False)

    def _page(self):
        return self.win.stack.get_visible_child_name()

    def _home(self):
        return self.win.pages.get("home")

    def _tv(self):
        """The TV, if it's on and in front of you."""
        page = getattr(self.win, "pages", {}).get("tv") if self.win else None
        there = page is not None and (getattr(page, "on", False) or getattr(page, "night", False)) and page.visible and self.front() is self.win and not self.picker and not self.held
        return page if there and self.win.view.get_visible_child_name() == "pages" else None

    def _for_tv(self, key):
        """While the TV is on, is this button for its remote? L2 and R2 too on a full screen: they'd leave the tab, and that switches it off."""
        return key not in TABS or key != "start" and getattr(self.win, "full", False)

    def _watch(self):
        """The movies and shows on this page. Only Home and Media have them."""
        return getattr(self.win.pages.get(self._page()), "watch", None) if self._page() in ("home", "media") else None

    def _open_door(self):
        return next((d for d in getattr(self._home(), "door", {}).values() if d.get_active()), None)

    def _tabs(self):
        """The tabs on this page: the outermost ones."""
        return next((s for s in self._stops(self.win.stack.get_visible_child(), Gtk.Stack)
                     if len([c for c in s.get_children() if c.get_visible()]) > 1), None)

    def _tab(self, by):
        watch = self._watch()
        if watch and watch.jumps(self.ringed):
            return self.ring(self.win, watch.jump(self.ringed, by))
        if self._page() == "home":
            doors = list(self._home().door.values())
            now = self._open_door()
            if doors:
                self._to(doors[(doors.index(now) + by) % len(doors) if now else 0 if by > 0 else -1])
            return
        s = self._tabs()
        if s:
            kids = [c for c in s.get_children() if c.get_visible()]
            s.set_visible_child(kids[(kids.index(s.get_visible_child()) + by) % len(kids)])

    def _to(self, door):
        door.set_active(True)
        self.ring(self.win, door)

    def _page_here(self):
        """The page of the Home button you're on."""
        keyed = getattr(self._home(), "keyed", {})
        return next((k.split(":", 1)[1] for k, w in keyed.items() if w is self.ringed and k.startswith(("pin:", "page:"))), None)

    def _title_here(self):
        """The movie or episode the button you're on is about."""
        return self._watch().title_at(self.ringed) if self._watch() and self.ringed is not None else None

    def _pin(self):
        if self._title_here():
            self._watch().play(self._title_here(), over=True)
        elif self._page() != "home":
            if self.win.pin_btn.get_visible():
                self.win.pin_btn.clicked()
        elif self._page_here():
            hi.pin(self._page_here())
            self._home().fill()

    def _player(self):
        """The music card on this page, if it has one."""
        return getattr(self.win.pages.get(self._page()), "music", None)

    def _song(self):
        return getattr(self._player(), "now", None)

    def _music(self):
        if self._song():
            self._player().play.clicked()

    def _room(self, by):
        """Home, Media, Lab and round again. From any other page: back to the first or the last one."""
        there = [p for p, b in self.win.rooms.items() if b.get_visible()]
        now = self._page()
        self.last = None
        self.win.go(there[(there.index(now) + by) % len(there)] if now in there else there[0 if by > 0 else -1])
