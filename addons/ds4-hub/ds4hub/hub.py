#!/usr/bin/python3
"""DS4 Hub — the window. It edits config.json; hubd.py (the engine) notices and obeys."""
import copy, math, os, subprocess, sys, threading, time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango
try:
    gi.require_version("XApp", "1.0")      # Mint's own tray icons
    from gi.repository import XApp
except (ValueError, ImportError):
    XApp = None
import cairo
import amx
import hubcore as core

CSS = b"""
window, .page { background-color: #151012; color: #f4ebe6; }
headerbar { background: #1a1316; border-bottom: 1px solid #2a2024; box-shadow: none; min-height: 46px; }
headerbar .title { color: #f4ebe6; }
headerbar button, button { background: #2b2226; background-image: none; color: #f4ebe6; border: 1px solid #3f3238;
  border-radius: 7px; box-shadow: none; text-shadow: none; -gtk-icon-shadow: none; padding: 5px 12px; }
button:hover { background: #382b30; }
button:focus, entry:focus, switch:focus { outline: 2px solid #ff5a5f; outline-offset: 1px; }
button:checked { background: #c9252d; border-color: #e5484d; color: #ffffff; }
button:disabled { color: #857674; background: #1d1619; }
button.go { background: #c9252d; border-color: #e5484d; color: #ffffff; font-weight: bold; }
button.go:hover { background: #dd333b; }
button.go:disabled { background: #3a1d20; border-color: #4a2529; color: #a58a8c; }
button.flat { background: transparent; border-color: transparent; padding: 5px 8px; }
button.flat:hover { background: #382b30; }
stackswitcher button { border-radius: 0; padding: 5px 16px; }
stackswitcher button:first-child { border-radius: 7px 0 0 7px; }
stackswitcher button:last-child { border-radius: 0 7px 7px 0; }
.card { background: #1f181b; border: 1px solid #2b2226; border-radius: 10px; padding: 10px 12px; }
.card.off label { color: #8b848f; }
.h { font-weight: bold; font-size: 115%; }
.b { font-weight: bold; }
.dim { color: #b8a7a5; }
.foot { background: #1a1316; border-top: 1px solid #2a2024; padding: 6px 14px; color: #b8a7a5; font-size: 92%; }
.chip { font-weight: bold; padding: 0 6px; }
.warn { background: #3a1d20; color: #ffd9da; padding: 8px 14px; }
entry, spinbutton, textview text, textview { background: #181114; color: #f4ebe6; border-color: #3f3238;
  caret-color: #ff5a5f; box-shadow: none; }
entry { border: 1px solid #3f3238; border-radius: 7px; min-height: 30px; padding: 0 9px; }
spinbutton { border: 1px solid #3f3238; border-radius: 7px; }
spinbutton entry { border: none; }
spinbutton button { border: none; border-radius: 0; background: transparent; padding: 2px 6px; }
selection, entry selection, textview text selection { background: #c9252d; color: #ffffff; }
switch { background: #33282c; border: 1px solid #493a40; border-radius: 14px; }
switch:checked { background: #c9252d; border-color: #e5484d; }
switch slider { background: #f4ebe6; border: none; border-radius: 12px; min-width: 20px; min-height: 20px; }
scale trough { background: #33282c; border: none; border-radius: 4px; min-height: 6px; }
scale highlight { background: #e5484d; border: none; border-radius: 4px; }
scale slider { background: #f4ebe6; border: none; box-shadow: none; }
scale value { color: #b8a7a5; }
menu, popover, .background.csd menu { background: #241b1f; color: #f4ebe6; }
menu separator { background: #493a40; min-height: 1px; margin: 4px 0; }
menuitem:hover { background: #c9252d; color: #ffffff; }
dialog, messagedialog, dialog .dialog-vbox, messagedialog box { background: #151012; color: #f4ebe6; }
checkbutton check { background: #181114; border: 1px solid #675860; color: #ffffff; }
checkbutton check:checked { background: #c9252d; border-color: #e5484d; }
scrollbar, scrollbar trough { background: transparent; border: none; }
scrollbar slider { background: #574850; }
tooltip, tooltip.background { background: #241b1f; color: #f4ebe6; }
.drop { border: 2px dashed #ff5a5f; border-radius: 10px; }
"""

RED, DIM = (0.90, 0.28, 0.30), (0.655, 0.624, 0.671)


# ---------- tiny widget helpers ----------
def label(text, *classes, wrap=False, x=0.0):
    w = Gtk.Label(label=text, xalign=x)
    if wrap:
        w.set_line_wrap(True)
        w.set_max_width_chars(60)
    for c in classes:
        w.get_style_context().add_class(c)
    return w


def icon_button(icon, tip, fn):
    b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
    b.set_tooltip_text(tip)
    b.get_accessible().set_name(tip)
    b.get_style_context().add_class("flat")
    b.set_valign(Gtk.Align.CENTER)
    b.connect("clicked", lambda *_: fn())
    return b


def button(text, fn, go=False):
    b = Gtk.Button(label=text)
    b.set_valign(Gtk.Align.CENTER)
    if go:
        b.get_style_context().add_class("go")
    b.connect("clicked", lambda *_: fn())
    return b


def no_wheel(w):
    """Scrolling the page shouldn't change whatever the mouse happens to be over."""
    w.connect("scroll-event", lambda w, _e: w.stop_emission_by_name("scroll-event") or False)
    return w


def combo(options, active, fn=None):
    w = Gtk.ComboBoxText()
    for k, v in options:
        w.append(k, v)
    w.set_active_id(active)
    if w.get_active_id() is None:
        w.set_active(0)
    if fn:
        w.connect("changed", lambda c: fn(c.get_active_id()))
    w.set_valign(Gtk.Align.CENTER)
    return no_wheel(w)


def spin(value, lo, hi, step, fn, digits=0):
    w = Gtk.SpinButton.new_with_range(lo, hi, step)
    w.set_digits(digits)
    w.set_value(value)
    w.set_valign(Gtk.Align.CENTER)
    w.connect("value-changed", lambda s: fn(round(s.get_value(), digits) if digits else int(s.get_value())))
    return no_wheel(w)


def slider(value, lo, hi, step, fn):
    w = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
    w.set_value(value)
    w.set_value_pos(Gtk.PositionType.RIGHT)
    w.set_hexpand(True)
    w.connect("value-changed", lambda s: fn(int(s.get_value())))
    return no_wheel(w)


def row(*widgets, gap=8):
    b = Gtk.Box(spacing=gap)
    for w in widgets:
        b.pack_start(w, False, False, 0)
    return b


def color_button(hexcolor, fn):
    c = Gdk.RGBA()
    c.parse(hexcolor or "#000040")
    w = Gtk.ColorButton.new_with_rgba(c)
    w.set_title("Lightbar color")
    w.set_valign(Gtk.Align.CENTER)

    def changed(b):
        g = b.get_rgba()
        fn("#%02x%02x%02x" % tuple(round(v * 255) for v in (g.red, g.green, g.blue)))
    w.connect("color-set", changed)
    return w


def light_controls(a, trigger, changed=lambda: None):
    """Color + effect + how long, used by both the rule editor and the Lights tab."""
    color, effect, last, secs = core.light_parts(a)
    if last == "until" and trigger not in core.UNTIL:
        last = "secs"
    a.pop("mode", None)
    a.update(color=color, effect=effect, last=last, seconds=secs)

    def put(key):
        def fn(v):
            a[key] = v
            show()
            changed()
        return fn
    pick = color_button(color, put("color"))
    sec = spin(secs, 0.5, 60, 0.5, put("seconds"), 1)
    word = label("sec", "dim")

    def show():
        pick.set_sensitive(a["effect"] != "rainbow")
        for w in (sec, word):
            w.set_visible(a["last"] == "secs")
    for w in (sec, word):
        w.set_no_show_all(True)
    times = [("secs", "for")] + ([("until", core.UNTIL[trigger])] if trigger in core.UNTIL else []) + [("stay", "and keep it")]
    box = row(pick, combo(list(core.EFFECTS.items()), effect, put("effect")), combo(times, last, put("last")), sec, word)
    show()
    return box


def entry(a, key, hint):
    e = Gtk.Entry(text=a.get(key, ""), placeholder_text=hint, hexpand=True)
    e.connect("changed", lambda w: a.update({key: w.get_text()}))
    return e


def key_picker(a):
    common = [("", "Common keys"), ("XF86AudioPlay", "Play / pause"), ("XF86AudioNext", "Next track"),
              ("XF86AudioPrev", "Previous track"), ("XF86AudioRaiseVolume", "Volume up"),
              ("XF86AudioLowerVolume", "Volume down"), ("XF86AudioMute", "Mute"), ("Print", "Screenshot"),
              ("super+l", "Super + L (lock)"), ("ctrl+alt+t", "Ctrl + Alt + T (terminal)"), ("alt+Tab", "Alt + Tab"),
              ("alt+F4", "Alt + F4 (close window)"), ("F11", "F11 (fullscreen)")]
    e = entry(a, "key", "e.g. ctrl+shift+m")
    rec = Gtk.ToggleButton(label="Type it")

    def grab(_w, ev):
        if not rec.get_active():
            return False
        name = Gdk.keyval_name(Gdk.keyval_to_lower(ev.keyval)) or ""
        if name.split("_")[0] in ("Control", "Shift", "Alt", "Super", "Meta", "ISO", "Hyper"):
            return True                           # wait for the real key
        st, mods = ev.state, []
        for mask, m in ((Gdk.ModifierType.CONTROL_MASK, "ctrl"), (Gdk.ModifierType.MOD1_MASK, "alt"),
                        (Gdk.ModifierType.SHIFT_MASK, "shift"), (Gdk.ModifierType.MOD4_MASK, "super")):
            if st & mask:
                mods.append(m)
        e.set_text("+".join(mods + [name]))
        rec.set_active(False)
        return True
    rec.connect("key-press-event", grab)
    rec.connect("toggled", lambda w: w.set_label("Press keys now…" if w.get_active() else "Type it"))
    c = combo(common, a.get("key"), lambda v: v and e.set_text(v))
    box = Gtk.Box(spacing=8)
    box.pack_start(e, True, True, 0)
    box.pack_start(rec, False, False, 0)
    box.pack_start(c, False, False, 0)
    return box


# ---------- the controller picture ----------
class PadView(Gtk.DrawingArea):
    """A drawing of the pad. Held buttons light up, bound ones get a red ring, click one to bind it."""
    W, H = 640, 330
    SPOTS = {  # centre x, centre y, half width, half height, shape
        "l2": (140, 22, 42, 12, "r"), "r2": (500, 22, 42, 12, "r"),
        "l1": (140, 52, 46, 10, "r"), "r1": (500, 52, 46, 10, "r"),
        "up": (140, 112, 13, 17, "r"), "down": (140, 168, 13, 17, "r"),
        "left": (112, 140, 17, 13, "r"), "right": (168, 140, 17, 13, "r"),
        "triangle": (500, 104, 18, 18, "c"), "cross": (500, 176, 18, 18, "c"),
        "square": (464, 140, 18, 18, "c"), "circle": (536, 140, 18, 18, "c"),
        "share": (212, 98, 9, 15, "r"), "options": (428, 98, 9, 15, "r"),
        "touchpad": (320, 124, 84, 40, "r"), "ps": (320, 216, 14, 14, "c"),
        "l3": (236, 216, 35, 35, "c"), "r3": (404, 216, 35, 35, "c"),
    }

    def __init__(self, on_pick):
        super().__init__()
        self.on_light = lambda: None
        self.on_pick, self.held, self.bound, self.hover = on_pick, set(), {}, None
        self.light, self.on = (0, 0, .25), False
        self.set_size_request(480, 290)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.set_has_tooltip(True)
        self.connect("draw", self.draw)
        self.connect("button-press-event", self.click)
        self.connect("motion-notify-event", self.move)
        self.connect("leave-notify-event", lambda *_: self.set_hover(None))
        self.connect("query-tooltip", self.tip)

    def frame(self):
        a = self.get_allocation()
        k = min(a.width / self.W, a.height / self.H)
        return k, (a.width - self.W * k) / 2, (a.height - self.H * k) / 2

    def at(self, x, y):
        k, ox, oy = self.frame()
        x, y = (x - ox) / k, (y - oy) / k
        if 254 <= x <= 386 and 62 <= y <= 81:
            return "light"
        for name, (cx, cy, w, h, kind) in self.SPOTS.items():
            inside = math.hypot(x - cx, y - cy) <= w + 2 if kind == "c" else abs(x - cx) <= w + 2 and abs(y - cy) <= h + 2
            if inside:
                return name

    def set_hover(self, name):
        if name != self.hover:
            self.hover = name
            win = self.get_window()
            if win:
                win.set_cursor(Gdk.Cursor.new_from_name(self.get_display(), "pointer") if name else None)
            self.queue_draw()

    def move(self, _w, e):
        self.set_hover(self.at(e.x, e.y))

    def click(self, _w, e):
        name = self.at(e.x, e.y)
        if name and e.button == 1 and e.type == Gdk.EventType.BUTTON_PRESS:
            if name == "light":
                self.on_light()
            else:
                self.on_pick(name)

    def tip(self, _w, x, y, _k, tooltip):
        name = self.at(x, y)
        if name == "light":
            tooltip.set_text("Lightbar\nClick to change its colors")
            return True
        if not name:
            return False
        uses = self.bound.get(name)
        tooltip.set_text(core.BUTTONS[name] + "\n" + ("\n".join(uses) if uses else "Click to give it something to do"))
        return True

    @staticmethod
    def rrect(c, x, y, w, h, r):
        c.new_sub_path()
        for cx, cy, a in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)):
            c.arc(cx, cy, r, math.radians(a), math.radians(a + 90))
        c.close_path()

    def draw(self, _w, c):
        k, ox, oy = self.frame()
        c.translate(ox, oy)
        c.scale(k, k)
        fade = 1.0 if self.on else 0.55
        # body: one half as a curve, the other half mirrored
        pts = [(320, 66), (220, 66), (200, 62), (130, 60), (72, 64), (56, 116), (34, 190), (18, 262), (40, 304),
               (62, 326), (98, 318), (118, 284), (136, 258), (160, 250), (200, 254), (230, 262), (270, 258), (320, 258)]
        c.move_to(*pts[0])
        c.line_to(*pts[1])
        c.curve_to(*pts[2], *pts[2], *pts[3])
        c.curve_to(94, 60, *pts[4], *pts[5])
        c.curve_to(*pts[6], *pts[6], *pts[7])
        c.curve_to(12, 296, *pts[8], *pts[9])
        c.curve_to(84, 334, *pts[10], *pts[11])
        c.curve_to(*pts[12], *pts[13], *pts[14])
        c.curve_to(*pts[15], *pts[16], *pts[17])
        c.curve_to(370, 258, 410, 262, 440, 254)
        c.curve_to(480, 250, 504, 258, 522, 284)
        c.curve_to(542, 318, 556, 334, 578, 326)
        c.curve_to(600, 304, 628, 296, 622, 262)
        c.curve_to(606, 190, 606, 190, 584, 116)
        c.curve_to(568, 64, 546, 60, 510, 60)
        c.curve_to(440, 62, 440, 62, 420, 66)
        c.close_path()
        g = cairo.LinearGradient(0, 60, 0, 326)
        g.add_color_stop_rgb(0, .165, .153, .180)
        g.add_color_stop_rgb(1, .102, .094, .114)
        c.set_source(g)
        c.fill_preserve()
        c.set_source_rgb(.26, .24, .285)
        c.set_line_width(1.5)
        c.stroke()
        # lightbar
        if self.on:
            glow = cairo.RadialGradient(320, 74, 4, 320, 74, 70)
            glow.add_color_stop_rgba(0, *self.light, .45)
            glow.add_color_stop_rgba(1, *self.light, 0)
            c.set_source(glow)
            c.rectangle(250, 4, 140, 140)
            c.fill()
        self.rrect(c, 258, 71, 124, 6, 3)
        c.set_source_rgb(*(self.light if self.on else (.2, .185, .22)))
        c.fill()
        for name, (x, y, w, h, kind) in self.SPOTS.items():
            held, uses = name in self.held, name in self.bound
            if kind == "c":
                c.new_sub_path()
                c.arc(x, y, w, 0, math.tau)
            else:
                self.rrect(c, x - w, y - h, 2 * w, 2 * h, 10 if name == "touchpad" else 5)
            c.set_source_rgb(*(RED if held else (.235, .216, .255) if name == self.hover else (.071, .067, .082)))
            c.fill_preserve()
            c.set_line_width(2.2 if uses else 1.2)
            c.set_source_rgb(*(RED if uses else (.33, .305, .36)))
            c.stroke()
            if name in ("l3", "r3"):
                c.new_sub_path()
                c.arc(x, y, 24, 0, math.tau)
                c.set_source_rgba(1, 1, 1, .07)
                c.fill()
            self.glyph(c, name, x, y, (1, 1, 1) if held or name == self.hover else tuple(v * fade + .1 for v in (.85, .82, .86)))

    def glyph(self, c, name, x, y, col):
        c.set_source_rgb(*col)
        c.set_line_width(2.2)
        r = 7.5
        if name == "cross":
            for s in (1, -1):
                c.move_to(x - r * .85, y - s * r * .85)
                c.line_to(x + r * .85, y + s * r * .85)
            c.stroke()
        elif name == "circle":
            c.new_sub_path()
            c.arc(x, y, r, 0, math.tau)
            c.stroke()
        elif name == "square":
            c.rectangle(x - r * .85, y - r * .85, r * 1.7, r * 1.7)
            c.stroke()
        elif name == "triangle":
            c.move_to(x, y - r * 1.05)
            c.line_to(x + r, y + r * .7)
            c.line_to(x - r, y + r * .7)
            c.close_path()
            c.stroke()
        elif name in ("up", "down", "left", "right"):
            a = {"up": 0, "right": 90, "down": 180, "left": 270}[name]
            c.save()
            c.translate(x, y)
            c.rotate(math.radians(a))
            c.move_to(0, -6)
            c.line_to(5, 3)
            c.line_to(-5, 3)
            c.close_path()
            c.fill()
            c.restore()
        elif name not in ("share", "options"):
            c.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            c.set_font_size(12)
            t = core.BUTTONS[name]
            e = c.text_extents(t)
            c.move_to(x - e.width / 2 - e.x_bearing, y - e.height / 2 - e.y_bearing)
            c.show_text(t)
        else:                                  # tiny words above the two pill buttons
            c.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            c.set_font_size(10)
            e = c.text_extents(core.BUTTONS[name])
            c.move_to(x - e.width / 2, y + 28)
            c.show_text(core.BUTTONS[name])


# ---------- editing one rule ----------
class RuleDialog(Gtk.Dialog):
    def __init__(self, app, rule):
        is_btn = rule["trigger"]["type"] == "button"
        super().__init__(title="Button" if is_btn else "Event", transient_for=app, modal=True, use_header_bar=True)
        self.app, self.rule, self.is_btn = app, rule, is_btn
        self.set_default_size(600, 560)
        self.rec_id = None
        self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.save = self.add_button("Save", Gtk.ResponseType.OK)
        self.save.get_style_context().add_class("go")
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=18)
        sc.add(body)
        self.get_content_area().pack_start(sc, True, True, 0)
        body.pack_start(label("When", "h"), False, False, 0)
        self.when = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.when.get_style_context().add_class("card")
        body.pack_start(self.when, False, False, 0)
        body.pack_start(label("Do this", "h"), False, False, 0)
        self.acts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.pack_start(self.acts, False, False, 0)
        body.pack_start(row(button("Add another action", self.add_action),
                            button("Try it now", lambda: app.do(self.rule["actions"]))), False, False, 0)
        self.build_when()
        self.build_acts()
        self.connect("response", lambda *_: self.stop_record(True))
        self.show_all()

    def check(self):
        self.save.set_sensitive(bool(self.rule["actions"]) and (not self.is_btn or bool(self.rule["trigger"].get("buttons"))))

    def clear(self, box):
        for w in box.get_children():
            box.remove(w)
            w.destroy()

    # --- the "when" half ---
    def build_when(self):
        self.clear(self.when)
        t = self.rule["trigger"]
        put = lambda w: self.when.pack_start(w, False, False, 0)
        if self.is_btn:
            self.combo_label = label(core.combo_text(t.get("buttons", [])), "h")
            self.rec_btn = button("Press it on the controller", self.start_record, go=True)
            top = Gtk.Box(spacing=8)
            top.pack_start(self.combo_label, True, True, 0)
            top.pack_start(self.rec_btn, False, False, 0)
            put(top)
            put(label("Or pick them here. Choose several for a combo.", "dim"))
            flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=9, min_children_per_line=6,
                               row_spacing=4, column_spacing=4, homogeneous=True)
            self.toggles = {}
            for b in core.ORDER:
                w = Gtk.ToggleButton(label=core.BUTTONS[b])
                w.set_active(b in t.get("buttons", []))
                w.connect("toggled", self.toggled, b)
                self.toggles[b] = w
                flow.add(w)
            put(flow)
            hold = spin(t.get("hold", 1), 0.3, 10, 0.1, lambda v: t.update(hold=v), 1)
            secs = label("seconds", "dim")
            for w in (hold, secs):
                w.set_no_show_all(True)
                w.set_visible(t.get("mode") == "hold")

            def mode(m):
                t["mode"] = m
                t.setdefault("hold", 1)
                hold.set_visible(m == "hold")
                secs.set_visible(m == "hold")
            put(row(combo([("press", "Just press it"), ("hold", "Hold it for")], t.get("mode", "press"), mode), hold, secs))
        else:
            def kind(k):
                t.clear()
                t["type"] = k
                t.update({"battery": {"limit": 20}, "timer": {"minutes": 30}, "idle": {"minutes": 15}}.get(k, {}))
                self.build_when()
                self.build_acts()            # "until unplugged" etc. depend on the event
            put(combo(list(core.EVENTS.items()), t["type"], kind))
            k = t["type"]
            if k == "battery":
                put(row(label("Below"), spin(t["limit"], 10, 90, 10, lambda v: t.update(limit=v)), label("%")))
                put(label("The pad only reports its battery in steps of 10. This goes off once per drain, "
                          "and charging resets it.", "dim", wrap=True))
            elif k == "timer":
                put(row(label("Every"), spin(t["minutes"], 1, 600, 1, lambda v: t.update(minutes=v)),
                        label("minutes while the pad is on")))
            elif k == "idle":
                put(row(label("For"), spin(t["minutes"], 1, 240, 1, lambda v: t.update(minutes=v)), label("minutes")))
            elif k in ("wall", "wall_off"):
                put(label("A phone charger, a power bank: anything that isn't this PC. The controller has to be on and connected, or it "
                          "can't tell. “Cable plugged in” and “Cable unplugged” go off too.", "dim", wrap=True))
            elif k == "disconnect":
                put(label("The pad is already gone by then, so sounds play on the PC.", "dim", wrap=True))
        self.when.show_all()
        self.check()

    def toggled(self, w, b):
        got = set(self.rule["trigger"].get("buttons", []))
        (got.add if w.get_active() else got.discard)(b)
        self.rule["trigger"]["buttons"] = [x for x in core.ORDER if x in got]
        self.combo_label.set_text(core.combo_text(got))
        self.check()

    def start_record(self):
        if self.rec_id:
            return self.stop_record(True)
        st = core.ask("record")
        if not st or not self.app.status.get("connected"):
            core.ask("record_cancel")
            self.combo_label.set_text("Turn the controller on first")
            return
        self.rec_btn.set_label("Listening… click to cancel")
        self.rec_id = GLib.timeout_add(60, self.poll_record)

    def poll_record(self):
        r = core.ask("recorded")
        if not r or r["done"]:
            self.stop_record(False)
            if r and r["buttons"]:
                for b, w in self.toggles.items():
                    w.set_active(b in r["buttons"])
            return False
        return True

    def stop_record(self, cancel):
        if self.rec_id:
            if cancel:
                GLib.source_remove(self.rec_id)
                core.ask("record_cancel")
            self.rec_id = None
            self.rec_btn.set_label("Press it on the controller")

    # --- the "do this" half ---
    def add_action(self):
        self.rule["actions"].append(self.fresh("sound"))
        self.build_acts()

    def fresh(self, kind):
        first = next(iter(self.app.cfg["sounds"]), "random")
        return dict({"type": kind}, **{
            "sound": {"sound": first, "where": "pad"}, "say": {"text": "", "random": False, "where": "pad"},
            "light": {"color": "#ff0000", "effect": "flash", "last": "secs", "seconds": 3}, "rumble": {"strength": 70, "seconds": 0.5},
            "key": {"key": ""}, "app": {"app": "", "name": ""}, "command": {"command": ""}, "notify": {"text": ""},
            "desk": {"mode": "toggle"}, "amx": {"mode": "close"},
        }.get(kind, {}))

    def build_acts(self):
        self.clear(self.acts)
        for i, a in enumerate(self.rule["actions"]):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            card.get_style_context().add_class("card")
            top = Gtk.Box(spacing=8)

            def kind(k, i=i):
                self.rule["actions"][i] = self.fresh(k)
                self.build_acts()
            top.pack_start(combo(list(core.ACTIONS.items()), a["type"], kind), False, False, 0)

            def drop(i=i):
                del self.rule["actions"][i]
                self.build_acts()
            top.pack_end(icon_button("user-trash-symbolic", "Remove this action", drop), False, False, 0)
            card.pack_start(top, False, False, 0)
            w = self.params(a)
            if w:
                card.pack_start(w, False, False, 0)
            self.acts.pack_start(card, False, False, 0)
        self.acts.show_all()
        self.check()

    def params(self, a):
        k = a["type"]
        where = lambda: combo([("pad", "on the controller"), ("pc", "on the PC")], a.get("where", "pad"),
                              lambda v: a.update(where=v))
        if k == "sound":
            opts = [(s, v["name"]) for s, v in self.app.cfg["sounds"].items()] + [("random", "Surprise me (random)")]
            if a.get("sound") not in dict(opts):
                opts.insert(0, (a.get("sound") or "", "(missing sound)"))
            return row(combo(opts, a.get("sound"), lambda v: a.update(sound=v)), where())
        if k == "say":
            e = entry(a, "text", "What should it say? {battery} becomes the battery level")
            e.set_sensitive(not a.get("random"))

            def pick(v):
                a["random"] = v == "random"
                e.set_sensitive(not a["random"])
            b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            b.pack_start(row(combo([("text", "These words"), ("random", "A random ghost line")],
                                   "random" if a.get("random") else "text", pick), where()), False, False, 0)
            b.pack_start(e, False, False, 0)
            return b
        if k == "light":
            return light_controls(a, self.rule["trigger"]["type"])
        if k == "rumble":
            return row(label("Strength"), self.wide(slider(a["strength"], 10, 100, 5, lambda v: a.update(strength=v))),
                       spin(a["seconds"], 0.1, 10, 0.1, lambda v: a.update(seconds=v), 1), label("seconds", "dim"))
        if k == "key":
            return key_picker(a)
        if k == "app":
            apps = sorted(((x.get_id()[:-8], x.get_display_name()) for x in Gio.AppInfo.get_all()
                           if x.should_show() and (x.get_id() or "").endswith(".desktop")), key=lambda p: p[1].lower())
            names = dict(apps)
            w = combo([("", "Pick an app")] + apps, a.get("app"), lambda v: a.update(app=v, name=names.get(v, "")))
            return row(w)
        if k == "command":
            b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            b.pack_start(entry(a, "command", "e.g. xdg-open https://example.com"), False, False, 0)
            b.pack_start(label("Same as typing it in a terminal.", "dim"), False, False, 0)
            return b
        if k == "notify":
            return entry(a, "text", "Popup text. {battery} becomes the battery level")
        if k == "desk":
            return row(combo(list(core.DESK_MODES.items()), a.get("mode"), lambda v: a.update(mode=v)),
                       label("until the pad reconnects", "dim"))
        if k == "amx":
            return combo(list(core.AMX_MODES.items()), a.get("mode"), lambda v: a.update(mode=v))
        if k == "off":
            return label("Waits for any sound to finish first. Tap PS to wake it up again.", "dim", wrap=True)

    def wide(self, w):
        w.set_size_request(200, -1)
        return w


# ---------- the main window ----------
class Hub(Gtk.ApplicationWindow):
    def __init__(self, application):
        super().__init__(application=application, title="DS4 Hub")
        self.set_default_size(860, 760)
        self.set_icon_name("input-gaming")
        self.cfg = core.load_config()
        self.status, self.dead, self.save_id = {}, 0, None

        bar = Gtk.HeaderBar(show_close_button=True)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=90)
        bar.set_custom_title(Gtk.StackSwitcher(stack=self.stack))
        self.chip = label("", "chip")
        bar.pack_start(self.chip)
        self.set_titlebar(bar)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(outer)
        self.warn = Gtk.Box(spacing=12, no_show_all=True)
        self.warn.get_style_context().add_class("warn")
        self.warn_text = label("The hub engine isn't running, so nothing will happen on the pad.", wrap=True)
        self.warn.pack_start(self.warn_text, True, True, 0)
        self.warn.pack_start(button("Start it", self.start_engine, go=True), False, False, 0)
        for w in self.warn.get_children():
            w.show()
        outer.pack_start(self.warn, False, False, 0)
        self.pause_bar = Gtk.Box(spacing=12, no_show_all=True)
        self.pause_bar.get_style_context().add_class("warn")
        self.pause_bar.pack_start(label("Paused. No sounds, keybinds, events or desktop controls until you resume."), True, True, 0)
        self.pause_bar.pack_start(button("Resume", lambda: self.set_paused(False), go=True), False, False, 0)
        for w in self.pause_bar.get_children():
            w.show()
        self.pause_bar.set_visible(self.cfg["paused"])
        outer.pack_start(self.pause_bar, False, False, 0)
        outer.pack_start(self.stack, True, True, 0)
        self.foot = label("", "foot")
        self.foot.set_ellipsize(Pango.EllipsizeMode.END)
        outer.pack_start(self.foot, False, False, 0)

        self.stack.add_titled(self.page_buttons(), "buttons", "Buttons")
        self.stack.add_titled(self.page_desk(), "desk", "Desktop")
        self.stack.add_titled(self.page_events(), "events", "Events")
        self.stack.add_titled(self.page_lights(), "lights", "Lights")
        self.stack.add_titled(self.page_sounds(), "sounds", "Sounds")
        self.stack.add_titled(self.page_ghost(), "ghost", "Ghost")
        self.refresh()
        outer.show_all()                 # the window itself stays hidden until someone asks for it
        bar.show_all()
        self.polled = 0
        self.connect("delete-event", self.tuck_away)
        # colors can be edited in two places, so redraw the lists when you switch tabs
        self.stack.connect("notify::visible-child", lambda *_: GLib.idle_add(self.refresh) and None)
        self.poll()
        GLib.timeout_add(80, self.poll)

    # ----- plumbing -----
    def save(self):
        core.save_json(core.CONFIG, self.cfg)

    def save_soon(self):                 # sliders: don't write the file 60 times a second
        if self.save_id:
            GLib.source_remove(self.save_id)

        def go():
            self.save_id = None
            self.save()
            return False
        self.save_id = GLib.timeout_add(250, go)

    def do(self, actions):
        self.flush()
        if core.ask("do", actions=actions) is None:
            self.foot.set_text("The engine isn't running")

    def start_engine(self):
        p = subprocess.run(["systemctl", "--user", "restart", "ds4-hub"], capture_output=True, text=True)
        if p.returncode:
            self.warn_text.set_text("Couldn't start it: " + (p.stderr.strip() or "unknown error"))

    def tuck_away(self, *_):
        """The X button hides the window. The tray icon keeps it one click away."""
        self.hide()
        if not self.cfg.get("tray_told"):
            self.cfg["tray_told"] = True
            self.save()
            try:
                subprocess.Popen(["notify-send", "-i", "input-gaming", "DS4 Hub", "Still running in the tray. Right-click the icon to quit."])
            except OSError:
                pass
        return True

    def flush(self):
        """Write anything that was about to be saved."""
        if self.save_id:
            GLib.source_remove(self.save_id)
            self.save_id = None
            self.save()

    def set_paused(self, on):
        self.cfg["paused"] = on
        self.save()
        self.pause_bar.set_visible(on)
        if on:
            core.ask("stop")

    def status_text(self):
        st = self.status
        if not st:
            return "Engine off"
        if not st.get("connected"):
            return "Controller off"
        b = st.get("battery")
        power = "" if not st["charging"] else "  ⚡ full" if st.get("full") else "  ⚡ on a USB charger" if st.get("wall") else "  ⚡ charging"
        return ("Bluetooth" if st["bt"] else "USB") + ("" if b is None else f"  {b}%") + power

    def poll(self):
        seen = self.get_visible()
        if not seen and time.monotonic() - self.polled < 2:
            return True                  # hidden: just enough to keep the tray up to date
        self.polled = time.monotonic()
        st = core.ask("status", timeout=0.3, phones=seen)
        self.dead = 0 if st else self.dead + 1
        self.warn.set_visible(self.dead > 12)
        st = st or {}
        if st != self.status:
            self.status = st
            on = st.get("connected", False)
            self.chip.set_text(self.status_text())
            self.pad.on, self.pad.held = on, set(st.get("held", []))
            who = ", ".join(x.capitalize() for x in st.get("rivals") or [])
            self.rival.set_text(f"{who} also has the pad open, so it can flash its own color. The hub puts yours right back.")
            self.rival.set_visible(bool(who))
            self.saver_now.set_text(st.get("saver", "The engine isn't running"))
            self.desk_now.set_text(st.get("desk", "The engine isn't running"))
            self.phones_now.set_text("Connected now: " + (st.get("phones") or "none"))
            c = st.get("light", "#000040")
            rgb = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            top = max(rgb) or 1          # show the hue bright, LEDs look brighter than their numbers
            self.pad.light = tuple(v / top * max(.75, top) for v in rgb)
            self.pad.queue_draw()
            self.strip.queue_draw()
            notes = st.get("notes") or []
            if notes:
                self.foot.set_text("  ".join(notes[-1]))
                self.foot.set_tooltip_text("\n".join("  ".join(n) for n in notes))
        return True

    def scroller(self, child):
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        child.get_style_context().add_class("page")
        sc.add(child)
        return sc

    def column(self):
        return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=18)

    def head(self, title, hint, *buttons):
        b = Gtk.Box(spacing=12, margin_bottom=4)
        t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        t.pack_start(label(title, "h"), False, False, 0)
        t.pack_start(label(hint, "dim", wrap=True), False, False, 0)
        b.pack_start(t, True, True, 0)
        for w in buttons:
            b.pack_start(w, False, False, 0)
        return b

    # ----- Buttons and Events -----
    def page_buttons(self):
        col = self.column()
        self.pad = PadView(lambda b: self.new_rule({"type": "button", "buttons": [b], "mode": "press"}))
        self.pad.on_light = lambda: self.stack.set_visible_child_name("lights")
        col.pack_start(self.pad, False, False, 0)
        col.pack_start(self.head("Keybinds", "Click a button on the picture, or press a combo on the pad. The lightbar is clickable too. "
                                 "These win over the Desktop tab, and combos with PS clash the least.",
                                 button("Add keybind", lambda: self.new_rule({"type": "button", "buttons": [], "mode": "press"}), go=True)),
                       False, False, 0)
        self.btn_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        col.pack_start(self.btn_list, False, False, 0)
        return self.scroller(col)

    def page_desk(self):
        """The pad as a mouse and keyboard."""
        d = self.cfg["desk"]
        col = self.column()
        sw = self.desk_sw = Gtk.Switch(active=d["on"], valign=Gtk.Align.CENTER, tooltip_text="On / off")

        def flip(w, _p):
            d["on"] = w.get_active()
            self.save()
        sw.connect("notify::active", flip)
        col.pack_start(self.head("Desktop controls", "Use the pad as a mouse and keyboard, no AntiMicroX needed.", sw), False, False, 0)
        self.desk_now = label("", "dim", wrap=True)
        col.pack_start(self.desk_now, False, False, 0)

        def put(key):
            def fn(v):
                d[key] = v
                self.save_soon()
            return fn
        g = Gtk.Grid(row_spacing=4, column_spacing=14)
        g.get_style_context().add_class("card")
        g.attach(label("Cursor speed (left stick)"), 0, 0, 1, 1)
        g.attach(slider(d["mouse"], 10, 150, 5, put("mouse")), 1, 0, 1, 1)
        g.attach(label("Scroll speed (right stick)"), 0, 1, 1, 1)
        g.attach(slider(d["scroll"], 2, 40, 1, put("scroll")), 1, 1, 1, 1)
        g.attach(label("Same numbers as in AntiMicroX.", "dim"), 1, 2, 1, 1)
        col.pack_start(g, False, False, 0)
        kodi = Gtk.CheckButton(label="Stand aside while Kodi is in front, so it can read the pad itself", active=d["kodi_aside"])

        def kodi_flip(w):
            d["kodi_aside"] = w.get_active()
            self.save()
        kodi.connect("toggled", kodi_flip)
        col.pack_start(kodi, False, False, 0)
        col.pack_start(self.head("What the buttons do", "Hold PS for the second column. Let go and you're back to normal.",
                                 button("Reset buttons", self.reset_desk)), False, False, 8)
        self.desk_grid = Gtk.Grid(row_spacing=6, column_spacing=14)
        self.desk_grid.get_style_context().add_class("card")
        col.pack_start(self.desk_grid, False, False, 0)
        self.fill_desk()
        return self.scroller(col)

    def fill_desk(self):
        g = self.desk_grid
        for w in g.get_children():
            w.destroy()
        for x, text in enumerate(("", "Normally", "Holding PS")):
            g.attach(label(text, "dim"), x, 0, 1, 1)
        for y, b in enumerate(core.DESK_ORDER, 1):
            name = label(core.BUTTONS[b], "b")
            name.set_size_request(80, -1)
            g.attach(name, 0, y, 1, 1)
            for x, layer in enumerate(("map", "hold"), 1):
                g.attach(self.desk_pick(layer, b), x, y, 1, 1)
        g.show_all()

    def desk_pick(self, layer, b):
        now = self.cfg["desk"][layer].get(b, "")
        opts = list(core.DESK_DO.items())
        if now not in core.DESK_DO:
            opts.append((now, now.partition(":")[2]))

        def pick(v):
            if v == "other":
                return GLib.idle_add(self.desk_other, layer, b)
            self.cfg["desk"][layer][b] = v
            self.save()
        w = combo(opts + [("other", "Another key…")], now, pick)
        w.set_hexpand(True)
        return w

    def desk_other(self, layer, b):
        a = {"key": ""}
        d = Gtk.Dialog(title="Another key for " + core.BUTTONS[b], transient_for=self, modal=True, use_header_bar=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        d.add_button("Save", Gtk.ResponseType.OK).get_style_context().add_class("go")
        box = key_picker(a)
        box.set_property("margin", 18)
        d.get_content_area().add(box)
        d.show_all()

        def done(_d, resp):
            if resp == Gtk.ResponseType.OK and a["key"].strip():
                self.cfg["desk"][layer][b] = "key:" + a["key"].strip()
                self.save()
            d.destroy()
            self.fill_desk()
        d.connect("response", done)
        return False

    def reset_desk(self):
        if self.confirm("Reset the buttons?", "Both columns go back to the starting layout.", "Reset"):
            fresh = copy.deepcopy(core.DESK)
            self.cfg["desk"].update(map=fresh["map"], hold=fresh["hold"])
            self.save()
            self.fill_desk()

    def page_events(self):
        col = self.column()
        col.pack_start(self.head("Events", "Things the pad does by itself when something happens.",
                                 button("Add event", lambda: self.new_rule({"type": "plugged"}), go=True)), False, False, 0)
        self.evt_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        col.pack_start(self.ready_card(), False, False, 0)
        col.pack_start(self.evt_list, False, False, 0)
        src = Gio.SettingsSchemaSource.get_default()
        if src and src.lookup("org.cinnamon.sounds", True):
            col.pack_start(self.mint_card(), False, False, 0)
        return self.scroller(col)

    def ready_card(self):
        """The usual wishes for while it charges, one switch each."""
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class("card")
        card.pack_start(label("While it charges", "b"), False, False, 0)
        self.ready = {}
        for rid, (name, about, _when, _what) in core.READY.items():
            line = Gtk.Box(spacing=8)
            t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0, valign=Gtk.Align.CENTER)
            t.pack_start(label(name), False, False, 0)
            t.pack_start(label(about, "dim"), False, False, 0)
            line.pack_start(t, True, True, 0)
            sw = self.ready[rid] = Gtk.Switch(valign=Gtk.Align.CENTER, active=core.is_ready(self.cfg, rid))
            sw.get_accessible().set_name(name)
            sw.connect("notify::active", lambda w, _p, rid=rid: self.set_ready(rid, w.get_active()))
            line.pack_start(sw, False, False, 4)
            card.pack_start(line, False, False, 0)
        return card

    def set_ready(self, rid, on):
        """(Tech Station's Home calls this too.)"""
        if core.is_ready(self.cfg, rid) != on:
            core.set_ready(self.cfg, rid, on)
            self.save()
            GLib.idle_add(self.refresh)

    def new_charge_event(self):
        """Tech Station's Home: "Something else…" """
        self.stack.set_visible_child_name("events")
        self.new_rule({"type": "wall"})

    def mint_card(self):
        """Mint's own "Inserting a device" sound. This flips the real Mint setting, so both stay in sync."""
        mint = self.mint = Gio.Settings.new("org.cinnamon.sounds")
        card = Gtk.Box(spacing=8)
        card.get_style_context().add_class("card")
        t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        t.pack_start(label("Mint's plug-in sound", "b"), False, False, 0)
        what = label("", "dim")
        what.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        t.pack_start(what, False, False, 0)
        card.pack_start(t, True, True, 0)

        def choose():
            d = Gtk.FileChooserNative.new("Pick a sound", self, Gtk.FileChooserAction.OPEN, "Use it", "Cancel")
            if d.run() == Gtk.ResponseType.ACCEPT:
                mint.set_string("plug-file", d.get_filename())
                mint.set_boolean("plug-enabled", True)
            d.destroy()
        pick = button("Pick a sound", choose)
        pick.set_no_show_all(True)
        card.pack_start(pick, False, False, 0)
        sw = Gtk.Switch(valign=Gtk.Align.CENTER, tooltip_text="On / off")
        mint.bind("plug-enabled", sw, "active", Gio.SettingsBindFlags.DEFAULT)
        card.pack_start(sw, False, False, 4)

        def show(*_):
            path = mint.get_string("plug-file")
            there = bool(path) and os.path.exists(path)
            what.set_text(f"Play {os.path.basename(path)} when a device is plugged into the PC" if there else
                          "Its sound file is missing" if path else "No sound picked yet")
            what.set_tooltip_text(path)
            pick.set_visible(not there)
        mint.connect("changed", show)
        show()
        return card

    def refresh(self):
        for box, want, empty in ((self.btn_list, True, "No keybinds yet."), (self.evt_list, False, "No events yet.")):
            for w in box.get_children():
                w.destroy()
            rules = [r for r in self.cfg["rules"] if (r["trigger"]["type"] == "button") == want]
            for r in rules:
                box.pack_start(self.rule_card(r), False, False, 0)
            if not rules:
                box.pack_start(label(empty, "dim"), False, False, 0)
            box.show_all()
        bound = {}
        for r in self.cfg["rules"]:
            if r["trigger"]["type"] == "button" and r.get("enabled", True):
                for b in r["trigger"]["buttons"]:
                    bound.setdefault(b, []).append(core.trigger_text(r["trigger"]) + " → " + core.rule_text(r, self.cfg))
        for rid, sw in self.ready.items():
            sw.set_active(core.is_ready(self.cfg, rid))
        self.pad.bound = bound
        self.pad.queue_draw()
        self.fill_lights()
        self.fill_plug()

    def rule_card(self, r):
        card = Gtk.Box(spacing=8)
        sty = card.get_style_context()
        sty.add_class("card")
        if not r.get("enabled", True):
            sty.add_class("off")
        t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        t.pack_start(label(core.trigger_text(r["trigger"]), "b"), False, False, 0)
        d = label(core.rule_text(r, self.cfg), "dim")
        d.set_ellipsize(Pango.EllipsizeMode.END)
        d.set_tooltip_text(d.get_text())
        t.pack_start(d, False, False, 0)
        card.pack_start(t, True, True, 0)
        sw = Gtk.Switch(active=r.get("enabled", True), valign=Gtk.Align.CENTER, tooltip_text="On / off")

        def flip(w, _p):
            r["enabled"] = w.get_active()
            self.save()
            GLib.idle_add(self.refresh)
        sw.connect("notify::active", flip)
        card.pack_start(icon_button("media-playback-start-symbolic", "Try it now", lambda: self.do(r["actions"])), False, False, 0)
        card.pack_start(icon_button("document-edit-symbolic", "Edit", lambda: self.edit(r)), False, False, 0)
        card.pack_start(icon_button("user-trash-symbolic", "Delete", lambda: self.delete_rule(r)), False, False, 0)
        card.pack_start(sw, False, False, 4)
        return card

    def new_rule(self, trigger, light=False):
        r = {"id": core.new_id(), "enabled": True, "trigger": trigger, "actions": []}
        first = next(iter(self.cfg["sounds"]), None)
        if light:
            r["actions"].append({"type": "light", "color": "#ff0000", "effect": "solid", "last": "until", "seconds": 3})
        else:
            r["actions"].append({"type": "sound", "sound": first or "random", "where": "pad"})
        self.edit(r, new=True)

    def edit(self, rule, new=False):
        work = copy.deepcopy(rule)
        dlg = RuleDialog(self, work)

        def done(d, resp):
            d.destroy()
            if resp == Gtk.ResponseType.OK:
                if new:
                    self.cfg["rules"].append(work)
                else:
                    self.cfg["rules"][[r["id"] for r in self.cfg["rules"]].index(rule["id"])] = work
                self.save()
                self.refresh()
        dlg.connect("response", done)
        return dlg

    def delete_rule(self, r):
        if self.confirm("Delete this?", core.trigger_text(r["trigger"]) + " → " + core.rule_text(r, self.cfg)):
            self.cfg["rules"] = [x for x in self.cfg["rules"] if x["id"] != r["id"]]
            self.save()
            self.refresh()

    def confirm(self, title, text, yes="Delete"):
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION, text=title)
        d.format_secondary_text(text)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        d.add_button(yes, Gtk.ResponseType.OK).get_style_context().add_class("go")
        ok = d.run() == Gtk.ResponseType.OK
        d.destroy()
        return ok

    # ----- Lights -----
    def page_lights(self):
        col = self.column()
        self.strip = Gtk.DrawingArea(margin_bottom=4)
        self.strip.set_size_request(-1, 64)
        self.strip.connect("draw", self.draw_strip)
        col.pack_start(self.strip, False, False, 0)
        lit, sv = self.cfg["light"], self.cfg["saver"]

        def keep(box, key):
            def fn(v):
                box[key] = int(v)
                self.save_soon()
            return fn
        col.pack_start(label("Brightness and battery", "h"), False, False, 0)
        g = Gtk.Grid(row_spacing=8, column_spacing=14)
        g.get_style_context().add_class("card")
        g.attach(label("Brightness"), 0, 0, 1, 1)
        g.attach(slider(lit["bright"], 0, 100, 5, keep(lit, "bright")), 1, 0, 1, 1)
        g.attach(label("0 turns the light off completely.", "dim"), 1, 1, 1, 1)
        sw = Gtk.Switch(active=sv["on"], halign=Gtk.Align.START, valign=Gtk.Align.CENTER, tooltip_text="On / off")
        g.attach(label("Battery saver"), 0, 2, 1, 1)
        self.saver_now = label("", "dim")
        g.attach(row(sw, self.saver_now, gap=12), 1, 2, 1, 1)

        def pick(key, options):
            opts = dict(options)
            opts.setdefault(sv[key], str(sv[key]))       # a number typed into the settings file by hand
            return combo([(str(k), v) for k, v in opts.items()], str(sv[key]), keep(sv, key))
        never = {0: "Never"}
        knobs = [
            ("Light off", row(pick("sleep", {**never, 30: "after 30 seconds", 60: "after 1 minute", 120: "after 2 minutes", 300: "after 5 minutes"}),
                              label("untouched", "dim"))),
            ("Dim to", row(pick("dim", {0: "off", 10: "10%", 20: "20%", 40: "40%"}), label("when the battery is below", "dim"),
                           pick("below", {**never, 20: "20%", 30: "30%", 50: "50%"}))),
            ("Controller off", row(pick("off", {**never, 10: "after 10 minutes", 15: "after 15 minutes", 30: "after 30 minutes", 60: "after 1 hour"}),
                                   label("untouched. Saves the most, tap PS to wake it.", "dim"))),
        ]
        for y, (name, w) in enumerate(knobs, 3):
            g.attach(label(name), 0, y, 1, 1)
            g.attach(w, 1, y, 1, 1)
            w.set_sensitive(sv["on"])

        def flip(w, _p):
            sv["on"] = w.get_active()
            self.save()
            for _, k in knobs:
                k.set_sensitive(sv["on"])
        sw.connect("notify::active", flip)
        col.pack_start(g, False, False, 0)
        self.rival = label("", "dim", wrap=True)
        self.rival.set_no_show_all(True)
        col.pack_start(self.rival, False, False, 0)
        col.pack_start(self.head("Everyday light", "What it looks like when nothing special is going on."), False, False, 0)
        self.every = Gtk.Grid(row_spacing=8, column_spacing=14)
        self.every.get_style_context().add_class("card")
        col.pack_start(self.every, False, False, 0)
        self.fill_every()
        col.pack_start(self.head("Color events", "Colors that take over when something happens, then hand the light back.",
                                 button("Button color", lambda: self.new_rule({"type": "button", "buttons": [], "mode": "press"}, light=True)),
                                 button("Add color event", lambda: self.new_rule({"type": "plugged"}, light=True), go=True)), False, False, 6)
        self.light_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        col.pack_start(self.light_list, False, False, 0)
        return self.scroller(col)

    def draw_strip(self, w, c):
        """The lightbar, live and big, so you can see an effect without looking at the pad."""
        a = w.get_allocation()
        on, mid = self.pad.on, a.width / 2
        col = self.pad.light if on else (.2, .185, .22)
        if on:
            c.save()
            c.translate(mid, 32)
            c.scale(a.width / 64, 1)
            g = cairo.RadialGradient(0, 0, 0, 0, 0, 32)
            g.add_color_stop_rgba(0, *col, .5)
            g.add_color_stop_rgba(1, *col, 0)
            c.set_source(g)
            c.rectangle(-32, -32, 64, 64)
            c.fill()
            c.restore()
        PadView.rrect(c, mid - 150, 26, 300, 12, 6)
        c.set_source_rgb(*col)
        c.fill()

    def fill_every(self):
        for w in self.every.get_children():
            w.destroy()
        lit = self.cfg["light"]

        def put(key, redo=False):
            def fn(v):
                lit[key] = v
                self.save_soon()
                if redo:
                    GLib.idle_add(self.fill_every)
            return fn
        mode = combo(list(core.EVERYDAY.items()), lit["mode"], put("mode", True))
        pick = [mode] + ([color_button(lit["color"], put("color"))] if lit["mode"] in ("solid", "pulse") else [])
        self.every.attach(label("Style"), 0, 0, 1, 1)
        self.every.attach(row(*pick), 1, 0, 1, 1)
        if lit["mode"] in ("pulse", "rainbow"):
            self.every.attach(label("Speed"), 0, 1, 1, 1)
            self.every.attach(slider(lit["speed"], 1, 10, 1, put("speed")), 1, 1, 1, 1)
        if lit["mode"] == "battery":
            self.every.attach(label("Green when full, yellow halfway, red when dying.", "dim", wrap=True), 1, 1, 1, 1)
        self.every.show_all()
        return False

    def fill_lights(self):
        for w in self.light_list.get_children():
            w.destroy()
        for r in self.cfg["rules"]:
            mine = [a for a in r["actions"] if a["type"] == "light"]
            if mine:
                self.light_list.pack_start(self.light_card(r, mine[0]), False, False, 0)
        if not self.light_list.get_children():
            self.light_list.pack_start(label("No color events yet. Try one for when it's plugged in.", "dim"), False, False, 0)
        self.light_list.show_all()

    def light_card(self, r, a):
        card = Gtk.Box(spacing=6)
        sty = card.get_style_context()
        sty.add_class("card")
        if not r.get("enabled", True):
            sty.add_class("off")
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        others = len(r["actions"]) - 1
        top = row(label(core.trigger_text(r["trigger"]), "b"), label(f"+{others} more" if others else "", "dim"))
        body.pack_start(top, False, False, 0)
        body.pack_start(light_controls(a, r["trigger"]["type"], self.save_soon), False, False, 0)
        card.pack_start(body, True, True, 0)
        sw = Gtk.Switch(active=r.get("enabled", True), valign=Gtk.Align.CENTER, tooltip_text="On / off")

        def flip(w, _p):
            r["enabled"] = w.get_active()
            self.save()
            GLib.idle_add(self.refresh)
        sw.connect("notify::active", flip)
        card.pack_start(icon_button("media-playback-start-symbolic", "Try the color", lambda: self.do([a])), False, False, 0)
        card.pack_start(icon_button("document-edit-symbolic", "Edit", lambda: self.edit(r)), False, False, 0)
        card.pack_start(icon_button("user-trash-symbolic", "Delete color", lambda: self.delete_light(r)), False, False, 0)
        card.pack_start(sw, False, False, 4)
        return card

    def delete_light(self, r):
        rest = [a for a in r["actions"] if a["type"] != "light"]
        text = core.trigger_text(r["trigger"]) + ("\n\nOnly the color goes. The rest of it stays." if rest else "")
        if self.confirm("Delete this color?", text):
            if rest:
                r["actions"] = rest
            else:
                self.cfg["rules"] = [x for x in self.cfg["rules"] if x["id"] != r["id"]]
            self.save()
            self.refresh()

    # ----- Sounds -----
    def page_sounds(self):
        col = self.column()
        self.snd_col = col
        self.add_btn = button("Add sounds", self.pick_files, go=True)
        col.pack_start(self.head("Sounds", "Drop any audio or video file here, or click Add.",
                                 button("Stop", lambda: core.ask("stop")), self.add_btn), False, False, 0)
        self.trim = Gtk.CheckButton(label="Cut silence off the start and end of new sounds", active=True)
        col.pack_start(self.trim, False, False, 0)
        self.snd_msg = label("", "dim", wrap=True)
        col.pack_start(self.snd_msg, False, False, 0)
        self.snd_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        col.pack_start(self.snd_list, False, False, 0)
        col.pack_start(self.head("Plugging in", "Played when you connect or pull the controller's cable. Lights and the rest are in Events."), False, False, 8)
        self.plug_grid = Gtk.Grid(row_spacing=8, column_spacing=14)
        self.plug_grid.get_style_context().add_class("card")
        col.pack_start(self.plug_grid, False, False, 0)
        col.pack_start(label("Headphones", "h"), False, False, 8)
        h = Gtk.Grid(row_spacing=6, column_spacing=14)
        h.get_style_context().add_class("card")
        sw = self.phones_sw = Gtk.Switch(active=self.cfg["use_phones"], halign=Gtk.Align.END, valign=Gtk.Align.CENTER)

        def flip(w, _p):
            self.cfg["use_phones"] = w.get_active()
            self.save()

        def phones_vol(v):
            self.cfg["phones_volume"] = v
            self.save_soon()
        sw.connect("notify::active", flip)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        words.pack_start(label("Use my Bluetooth headphones when they're connected", "b"), False, False, 0)
        words.pack_start(label("Everything the pad would play goes to them instead. "
                               "Not connected? Back to the pad's own speaker.", "dim", wrap=True), False, False, 0)
        self.phones_now = label("", "dim")
        self.phones_now.set_ellipsize(Pango.EllipsizeMode.END)
        words.pack_start(self.phones_now, False, False, 0)
        h.attach(words, 0, 0, 2, 1)
        h.attach(sw, 2, 0, 1, 1)
        h.attach(label("Headphone volume"), 0, 1, 1, 1)
        h.attach(slider(self.cfg["phones_volume"], 0, 100, 5, phones_vol), 1, 1, 2, 1)
        col.pack_start(h, False, False, 0)
        col.pack_start(label("Controller speaker", "h"), False, False, 8)
        g = Gtk.Grid(row_spacing=4, column_spacing=14)
        g.get_style_context().add_class("card")

        def vol(v):
            self.cfg["volume"] = v
            self.save_soon()

        def wake(v):
            self.cfg["wake_ms"] = v
            self.save_soon()
        g.attach(label("Volume"), 0, 0, 1, 1)
        g.attach(slider(self.cfg["volume"], 0, 100, 5, vol), 1, 0, 1, 1)
        g.attach(label("Wake-up gap (ms)"), 0, 1, 1, 1)
        g.attach(slider(self.cfg["wake_ms"], 0, 1500, 50, wake), 1, 1, 1, 1)
        g.attach(label("The speaker naps, and needs a moment before it makes noise. First word cut off? Go up. "
                       "Buttons feel slow? Go down.", "dim", wrap=True), 1, 2, 1, 1)
        col.pack_start(g, False, False, 0)
        col.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        col.drag_dest_add_uri_targets()
        col.connect("drag-data-received", self.dropped)
        col.connect("drag-motion", lambda *_: col.get_style_context().add_class("drop"))
        col.connect("drag-leave", lambda *_: col.get_style_context().remove_class("drop"))
        self.fill_sounds()
        return self.scroller(col)

    def fill_plug(self):
        for w in self.plug_grid.get_children():
            w.destroy()
        sounds = [(sid, s["name"]) for sid, s in self.cfg["sounds"].items()]
        for y, (event, text) in enumerate((("plugged", "Plugged in"), ("unplugged", "Unplugged"))):
            now = core.event_sound(self.cfg, event)
            opts = [("", "Nothing")] + sounds + [("random", "Surprise me (random)")]
            if now not in dict(opts):
                opts.append((now, "(missing sound)"))

            def pick(sid, event=event):
                core.set_event_sound(self.cfg, event, sid)
                self.save()
                GLib.idle_add(self.refresh)
            w = combo(opts, now, pick)
            w.set_hexpand(True)

            def play(event=event):
                sid = core.event_sound(self.cfg, event)
                if sid:
                    self.do([{"type": "sound", "sound": sid, "where": "pad"}])
            self.plug_grid.attach(label(text), 0, y, 1, 1)
            self.plug_grid.attach(w, 1, y, 1, 1)
            self.plug_grid.attach(icon_button("media-playback-start-symbolic", "Hear it", play), 2, y, 1, 1)
        self.plug_grid.show_all()

    def fill_sounds(self):
        self.fill_plug()
        for w in self.snd_list.get_children():
            w.destroy()
        for sid, s in self.cfg["sounds"].items():
            card = Gtk.Box(spacing=8)
            card.get_style_context().add_class("card")
            name = Gtk.Entry(text=s["name"], hexpand=True, tooltip_text="Click to rename")

            def rename(w, _e=None, s=s):
                new = w.get_text().strip()
                if new and new != s["name"]:
                    s["name"] = new
                    self.save()
                    self.refresh()
                return False
            name.connect("focus-out-event", rename)
            name.connect("activate", rename)
            card.pack_start(name, True, True, 0)
            card.pack_start(label(f"{s.get('secs', 0):g}s", "dim"), False, False, 4)
            play = lambda where, sid=sid: self.do([{"type": "sound", "sound": sid, "where": where}])
            card.pack_start(button("Play on pad", lambda p=play: p("pad")), False, False, 0)
            card.pack_start(button("Play on PC", lambda p=play: p("pc")), False, False, 0)
            card.pack_start(icon_button("user-trash-symbolic", "Delete sound", lambda sid=sid: self.delete_sound(sid)), False, False, 0)
            self.snd_list.pack_start(card, False, False, 0)
        if not self.cfg["sounds"]:
            self.snd_list.pack_start(label("Nothing here yet. Feed it something stupid.", "dim"), False, False, 0)
        self.snd_list.show_all()

    def pick_files(self):
        d = Gtk.FileChooserNative.new("Add sounds", self, Gtk.FileChooserAction.OPEN, "Add", "Cancel")
        d.set_select_multiple(True)
        f = Gtk.FileFilter()
        f.set_name("Audio and video")
        for m in ("audio/*", "video/*"):
            f.add_mime_type(m)
        d.add_filter(f)
        if d.run() == Gtk.ResponseType.ACCEPT:
            self.add_files(d.get_filenames())
        d.destroy()

    def dropped(self, w, ctx, x, y, data, info, time):
        paths = [Gio.File.new_for_uri(u).get_path() for u in data.get_uris() or []]
        self.add_files([p for p in paths if p])

    def add_files(self, paths):
        if not paths:
            return
        trim = self.trim.get_active()
        self.add_btn.set_sensitive(False)
        self.snd_msg.set_text("Converting…")

        def work():
            good, bad = [], []
            for p in paths:
                try:
                    good.append(core.import_sound(p, trim))
                except Exception as e:
                    bad.append(f"{os.path.basename(p)}: {e}")
            GLib.idle_add(finish, good, bad)

        def finish(good, bad):
            self.cfg["sounds"].update(dict(good))
            self.save()
            self.fill_sounds()
            self.add_btn.set_sensitive(True)
            self.snd_msg.set_text("Couldn't add " + "; ".join(bad) if bad else f"Added {len(good)}.")
        threading.Thread(target=work, daemon=True).start()

    def delete_sound(self, sid):
        used = sum(a.get("sound") == sid for r in self.cfg["rules"] for a in r["actions"])
        text = self.cfg["sounds"][sid]["name"]
        if used:
            text += f"\n\n{used} of your keybinds or events use it. They'll stay, but go quiet."
        if self.confirm("Delete this sound?", text):
            del self.cfg["sounds"][sid]
            self.save()
            core.delete_sound_files(sid)
            self.fill_sounds()
            self.refresh()

    # ----- Ghost -----
    def page_ghost(self):
        col = self.column()
        v = self.cfg["voice"]
        col.pack_start(self.head("Voice", "Used every time the pad speaks."), False, False, 0)
        g = Gtk.Grid(row_spacing=4, column_spacing=14)
        g.get_style_context().add_class("card")

        def put(key):
            def fn(val):
                v[key] = val
                self.save_soon()
            return fn
        g.attach(label("Style"), 0, 0, 1, 1)
        c = combo(list(core.VOICES.items()), v["style"], put("style"))
        c.set_halign(Gtk.Align.START)
        g.attach(c, 1, 0, 1, 1)
        for i, (k, name, lo, hi, st) in enumerate((("speed", "Speed", 80, 260, 5), ("pitch", "Pitch", -900, 900, 50),
                                                   ("reverb", "Echo", 0, 100, 5)), 1):
            g.attach(label(name), 0, i, 1, 1)
            g.attach(slider(v[k], lo, hi, st, put(k)), 1, i, 1, 1)
        col.pack_start(g, False, False, 0)
        test = Gtk.Entry(text="I live in the controller now", hexpand=True)
        say = lambda: self.do([{"type": "say", "text": test.get_text(), "where": "pad"}])
        test.connect("activate", lambda *_: say())
        b = Gtk.Box(spacing=8)
        b.pack_start(test, True, True, 0)
        b.pack_start(button("Say it", say, go=True), False, False, 0)
        col.pack_start(b, False, False, 4)

        self.lines_msg = label("", "dim")
        col.pack_start(self.head("Ghost lines", "One per line. The ghost picks at random.", self.lines_msg), False, False, 4)
        buf = Gtk.TextBuffer()
        try:
            with open(core.LINES, encoding="utf-8") as f:
                buf.set_text(f.read())
        except OSError:
            pass
        wait = [None]

        def write():
            wait[0] = None
            with open(core.LINES, "w", encoding="utf-8") as f:
                f.write(buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).rstrip("\n") + "\n")
            self.lines_msg.set_text(f"Saved, {len(core.read_lines())} lines")
            return False

        def typed(_b):
            if wait[0]:
                GLib.source_remove(wait[0])
            self.lines_msg.set_text("")
            wait[0] = GLib.timeout_add(600, write)
        buf.connect("changed", typed)
        self.connect("destroy", lambda *_: wait[0] and write())
        tv = Gtk.TextView(buffer=buf, wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=10, right_margin=10,
                          top_margin=8, bottom_margin=8, pixels_below_lines=4)
        sc = Gtk.ScrolledWindow(vexpand=True, min_content_height=240)
        sc.add(tv)
        col.pack_start(sc, True, True, 0)
        return self.scroller(col)


class Tray:
    """The icon by the clock. Left click: show or hide the window. Right click: the menu."""
    def __init__(self, app, win):
        self.app, self.win, self.busy = app, win, False
        self.menu = Gtk.Menu()
        self.state = self.item("", None)
        self.state.set_sensitive(False)
        self.item("Open DS4 Hub", self.open)
        self.menu.append(Gtk.SeparatorMenuItem())
        self.sounds = self.item("Play a sound", None)
        self.item("Stop the sound", lambda: core.ask("stop"))
        self.phones = self.check("Use Bluetooth headphones", win.phones_sw.set_active)
        self.desk = self.check("Desktop controls", self.flip_desk)
        self.paused = self.check("Pause everything", win.set_paused)
        self.menu.append(Gtk.SeparatorMenuItem())
        self.off = self.item("Turn the controller off", lambda: win.do([{"type": "off"}]))
        self.item("Quit", app.leave)
        self.menu.connect("show", self.fill)
        self.fill()
        self.menu.show_all()
        if XApp:
            self.icon = XApp.StatusIcon()
            self.icon.set_name("ds4-hub")
            self.icon.set_secondary_menu(self.menu)
            self.icon.connect("activate", lambda _i, b, _t: b == 1 and self.flip())
        else:
            self.icon = Gtk.StatusIcon()
            self.icon.connect("activate", lambda *_: self.flip())
            self.icon.connect("popup-menu", lambda i, b, t: self.menu.popup(None, None, Gtk.StatusIcon.position_menu, i, b, t))
        self.icon.set_visible(True)
        self.tip()
        GLib.timeout_add(1000, self.tip)

    def item(self, text, fn):
        w = Gtk.MenuItem(label=text)
        if fn:
            w.connect("activate", lambda *_: fn())
        self.menu.append(w)
        return w

    def check(self, text, fn):
        w = Gtk.CheckMenuItem(label=text)
        w.connect("toggled", lambda c: self.busy or fn(c.get_active()))
        self.menu.append(w)
        return w

    def flip_desk(self, on):
        """The saved switch can already say this if the pad was what turned it off, so tell the engine too."""
        self.win.desk_sw.set_active(on)
        self.win.do([{"type": "desk", "mode": "on" if on else "off"}])

    def fill(self, *_):
        """Freshen the menu right before it opens."""
        win, self.busy = self.win, True
        self.state.set_label(win.status_text())
        self.phones.set_active(win.cfg["use_phones"])
        self.desk.set_active(win.status.get("desk_on", win.cfg["desk"]["on"]))
        self.paused.set_active(win.cfg["paused"])
        self.off.set_sensitive(bool(win.status.get("connected") and win.status.get("bt")))
        sub = Gtk.Menu()
        for sid, s in win.cfg["sounds"].items():
            w = Gtk.MenuItem(label=s["name"])
            w.connect("activate", lambda _w, sid=sid: win.do([{"type": "sound", "sound": sid, "where": "pad"}]))
            sub.append(w)
        sub.show_all()
        self.sounds.set_submenu(sub)
        self.sounds.set_sensitive(bool(win.cfg["sounds"]))
        self.busy = False

    def tip(self):
        paused = self.win.cfg["paused"]
        if XApp:
            self.icon.set_icon_name("input-gaming-symbolic")
        else:
            self.icon.set_from_icon_name("input-gaming-symbolic")
        self.icon.set_tooltip_text("DS4 Hub: " + self.win.status_text() + (" (paused)" if paused else ""))
        return True

    def open(self):
        self.win.present()

    def flip(self):
        if self.win.get_visible() and self.win.is_active():
            self.win.tuck_away()
        else:
            self.open()


class App(Gtk.Application):
    def __init__(self, hidden=False):
        super().__init__(application_id="io.github.eagergoose32.DS4Hub")
        self.win, self.hidden = None, hidden

    def do_activate(self):
        if not self.win:
            Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
            css = Gtk.CssProvider()
            css.load_from_data(CSS)
            Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            self.win = Hub(self)
            self.tray = Tray(self, self.win)
            if not core.ask("status"):         # you quit it earlier, or it's still waking up after login
                self.service("start")
            if self.hidden:
                return
        self.win.present()

    def service(self, what):
        try:
            return subprocess.Popen(["systemctl", "--user", what, "ds4-hub"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            return None

    def leave(self):
        """Quit means quit: the engine stops too. Opening the hub again starts it back up."""
        self.win.flush()
        core.ask("stop")
        p = self.service("stop")
        if p:
            p.wait()
        self.win.destroy()
        amx.act("back")                      # nothing else is driving the pad now
        self.quit()


if __name__ == "__main__":
    sys.exit(App(hidden="--tray" in sys.argv).run(sys.argv[:1]))
