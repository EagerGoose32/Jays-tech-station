"""The lighting controls on the Keyboard page: effect, colours, speed, brightness, direction, and a
paint-your-keys editor. Works the same for OpenRGB keyboards, drivers and laptop backlights.
Changes go to the keyboard as you make them."""
import colorsys
import math

from gi.repository import Gdk, GLib, Gtk

import keyboards
import sysutil as su
import ui

SWATCHES = [(255, 0, 0), (255, 120, 0), (255, 220, 0), (0, 220, 60), (0, 200, 255), (40, 80, 255),
            (150, 60, 255), (255, 0, 160), (255, 255, 255), (0, 0, 0)]
UNIT = 34


def rgba(c):
    return Gdk.RGBA(c[0] / 255, c[1] / 255, c[2] / 255, 1)


def from_rgba(r):
    return tuple(int(round(x * 255)) for x in (r.red, r.green, r.blue))


class LightingPanel:
    def __init__(self, page, light):
        self.page, self.light = page, light
        self.info = light.info()
        self.effects = {e["id"]: e for e in self.info["effects"]}
        self.state = {}
        self._loading = False
        self._timer = None
        self._busy = False
        self._again = False
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.msg = ui.label("Reading the keyboard…", "dim", "small", wrap=True)
        self.body.pack_start(self.msg, False, False, 0)
        if len(self.effects) > 1:
            self.effect = ui.combo([(e["id"], e["name"]) for e in self.info["effects"]], None, self._pick_effect)
            self.body.pack_start(ui.setting_row("Effect", self.effect), False, False, 0)
        else:
            self.effect = None
        self.controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.body.pack_start(self.controls, False, False, 0)
        self.body.pack_start(self._looks_row(), False, False, 0)

    # ------------------------------------------------------------ reading
    def refresh(self):
        def done(res):
            if isinstance(res, Exception):
                self.msg.set_text(f"Couldn't read the lights: {res}")
                return
            self.state = res or {}
            self.state.setdefault("effect", self.info["effects"][0]["id"] if self.info["effects"] else 0)
            self._loading = True
            if self.effect:
                self.effect.set_active_id(str(self.state["effect"]))
            self._loading = False
            self._build_controls()
            self.msg.set_text("Changes show up on the keyboard right away.")
        su.background(self.light.read, done)

    # ------------------------------------------------------------ controls for the chosen effect
    def _pick_effect(self, eid):
        if self._loading:
            return
        self.state["effect"] = int(eid)
        self._build_controls()
        self._changed()

    def _build_controls(self):
        for ch in self.controls.get_children():
            self.controls.remove(ch)
        e = self.effects.get(int(self.state.get("effect", 0)))
        if not e:
            return
        self._loading = True
        if e["colors"]:
            row = Gtk.Box(spacing=6)
            cols = list(self.state.get("colors") or [])
            while len(cols) < e["colors"]:
                cols.append(SWATCHES[(len(cols) * 4) % 8])
            self.state["colors"] = cols[:e["colors"]]
            self.color_btns = []
            for i in range(e["colors"]):
                b = Gtk.ColorButton.new_with_rgba(rgba(self.state["colors"][i]))
                b.set_use_alpha(False)
                b.connect("color-set", lambda w, i=i: self._set_color(i, from_rgba(w.get_rgba())))
                self.color_btns.append(b)
                row.pack_start(b, False, False, 0)
            for sw in SWATCHES[:9]:
                row.pack_start(self._swatch(sw, lambda c: self._set_color(0, c)), False, False, 0)
            self.controls.pack_start(ui.setting_row("Colour" + ("s" if e["colors"] > 1 else ""), row),
                                     False, False, 0)
            if e["random"]:
                self.controls.pack_start(ui.setting_row(
                    "Random colours", ui.switch(self.state.get("random"), lambda v: self._set("random", v))),
                    False, False, 0)
        if e["speed"]:
            lo, hi = e["speed"]
            s = ui.slider(self.state.get("speed", (lo + hi) // 2), min(lo, hi), max(lo, hi), 1,
                          lambda v: self._set("speed", int(v)), on_release=True)
            if lo > hi:  # some keyboards count down (0 = fastest)
                s.set_inverted(True)
            self.controls.pack_start(ui.setting_row("Speed", s), False, False, 0)
        if e["brightness"]:
            lo, hi = e["brightness"]
            s = ui.slider(self.state.get("brightness", hi), lo, hi, 1, lambda v: self._set("brightness", int(v)),
                          on_release=True)
            self.controls.pack_start(ui.setting_row("Brightness", s), False, False, 0)
        if e["directions"]:
            d = ui.combo(e["directions"], self.state.get("direction", e["directions"][0][0]),
                         lambda v: self._set("direction", int(v)))
            self.controls.pack_start(ui.setting_row("Direction", d), False, False, 0)
        if e["per_key"] and self.info["layout"]:
            self.controls.pack_start(self._painter(), False, False, 0)
        elif e["per_key"]:
            self.controls.pack_start(ui.label("This effect is per-key, but the keyboard didn't say where its keys "
                                              "are, so there's nothing to paint on.", "dim", "small", wrap=True),
                                     False, False, 0)
        if e["saveable"]:
            self.controls.pack_start(ui.hbox(ui.button(
                "Save to the keyboard", self.save_to_keyboard,
                tip="Stores this effect in the keyboard itself, so it shows even with Tech Station closed "
                    "(and on Windows)")), False, False, 0)
        self.controls.show_all()
        self._loading = False

    def _swatch(self, c, fn):
        b = Gtk.Button()
        b.set_size_request(22, 22)
        da = Gtk.DrawingArea()
        da.set_size_request(16, 16)
        da.connect("draw", lambda w, cr: (cr.set_source_rgb(*(x / 255 for x in c)), cr.paint()))
        b.add(da)
        b.set_tooltip_text("#%02x%02x%02x" % c)
        b.connect("clicked", lambda *_: fn(c))
        return b

    def _set_color(self, i, c):
        if self._loading:
            return
        cols = self.state.setdefault("colors", [c])
        if i < len(cols):
            cols[i] = c
        if i < len(getattr(self, "color_btns", [])):
            self.color_btns[i].set_rgba(rgba(c))
        self.state["random"] = False
        self._changed()

    def _set(self, k, v):
        if not self._loading:
            self.state[k] = v
            self._changed()

    # ------------------------------------------------------------ paint your keys
    def _painter(self):
        lay = self.info["layout"]
        keys = self.state.setdefault("keys", {})
        for k in lay:
            keys.setdefault(k["led"], (255, 255, 255))
        self.brush = (150, 60, 255)
        w = int((max(k["x"] + k["w"] for k in lay)) * UNIT) + 4
        h = int((max(k["y"] for k in lay) + 1) * UNIT) + 4
        self.canvas = Gtk.DrawingArea()
        self.canvas.set_size_request(w, h)
        self.canvas.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_MOTION_MASK)
        self.canvas.connect("draw", self._draw)
        self.canvas.connect("button-press-event", self._press)
        self.canvas.connect("motion-notify-event", self._press)
        self.canvas.set_tooltip_text("Click or drag over keys to paint them. Right-click a key to pick up its colour.")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        tools = Gtk.Box(spacing=6)
        self.brush_btn = Gtk.ColorButton.new_with_rgba(rgba(self.brush))
        self.brush_btn.set_use_alpha(False)
        self.brush_btn.connect("color-set", lambda w: setattr(self, "brush", from_rgba(w.get_rgba())))
        tools.pack_start(ui.label("Brush"), False, False, 0)
        tools.pack_start(self.brush_btn, False, False, 0)
        for sw in SWATCHES:
            tools.pack_start(self._swatch(sw, self._set_brush), False, False, 0)
        box.pack_start(tools, False, False, 0)
        acts = Gtk.Box(spacing=6)
        acts.pack_start(ui.button("Fill all with brush", lambda: self._fill(lambda k: self.brush)), False, False, 0)
        acts.pack_start(ui.button("Rainbow", lambda: self._fill(self._rainbow)), False, False, 0)
        acts.pack_start(ui.button("Gamer WASD", self._wasd,
                                  tip="Everything dim, WASD + arrows in the brush colour"), False, False, 0)
        acts.pack_start(ui.button("All off", lambda: self._fill(lambda k: (0, 0, 0))), False, False, 0)
        box.pack_start(acts, False, False, 0)
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        sc.set_min_content_height(h + 6)
        sc.add(self.canvas)
        box.pack_start(sc, False, False, 0)
        return box

    def _set_brush(self, c):
        self.brush = c
        self.brush_btn.set_rgba(rgba(c))

    def _draw(self, w, cr):
        keys = self.state.get("keys", {})
        for k in self.info["layout"]:
            x, y, ww = 2 + k["x"] * UNIT, 2 + k["y"] * UNIT, k["w"] * UNIT - 4
            c = keys.get(k["led"], (0, 0, 0))
            r = 5
            cr.new_sub_path()
            cr.arc(x + ww - r, y + r, r, -math.pi / 2, 0)
            cr.arc(x + ww - r, y + UNIT - 4 - r, r, 0, math.pi / 2)
            cr.arc(x + r, y + UNIT - 4 - r, r, math.pi / 2, math.pi)
            cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()
            cr.set_source_rgb(*(v / 255 for v in c))
            cr.fill_preserve()
            cr.set_source_rgba(0.5, 0.5, 0.5, 0.6)
            cr.set_line_width(1)
            cr.stroke()
            lum = 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]
            cr.set_source_rgb(*((0.05,) * 3 if lum > 140 else (0.95,) * 3))
            cr.select_font_face("Sans")
            text = k["label"]
            text = text[:8]
            size = 10 if len(text) <= 3 else 8 if len(text) <= 5 else 7
            cr.set_font_size(size)
            ext = cr.text_extents(text)
            while ext.width > ww - 3 and size > 5:  # shrink long names to fit the key
                size -= 0.5
                cr.set_font_size(size)
                ext = cr.text_extents(text)
            cr.move_to(x + (ww - ext.width) / 2 - ext.x_bearing, y + (UNIT - 4 + ext.height) / 2)
            cr.show_text(text)

    def _key_at(self, ex, ey):
        for k in self.info["layout"]:
            x, y = 2 + k["x"] * UNIT, 2 + k["y"] * UNIT
            if x <= ex < x + k["w"] * UNIT - 4 and y <= ey < y + UNIT - 4:
                return k
        return None

    def _press(self, w, ev):
        k = self._key_at(ev.x, ev.y)
        if not k:
            return True
        right = (getattr(ev, "button", 0) == 3) or bool(ev.state & Gdk.ModifierType.BUTTON3_MASK)
        keys = self.state.setdefault("keys", {})
        if right:
            self._set_brush(keys.get(k["led"], (0, 0, 0)))
            return True
        if keys.get(k["led"]) != self.brush:
            keys[k["led"]] = self.brush
            self.canvas.queue_draw()
            self._changed(fast=True)
        return True

    def _fill(self, fn):
        keys = self.state.setdefault("keys", {})
        for k in self.info["layout"]:
            keys[k["led"]] = fn(k)
        self.canvas.queue_draw()
        self._changed(fast=True)

    def _rainbow(self, k):
        span = max(x["x"] + x["w"] for x in self.info["layout"]) or 1
        r, g, b = colorsys.hsv_to_rgb(k["x"] / span, 1, 1)
        return int(r * 255), int(g * 255), int(b * 255)

    def _wasd(self):
        hot = {"W", "A", "S", "D", "Up", "Down", "Left", "Right", "↑", "↓", "←", "→", "Space", "L Shift",
               "L Ctrl", "Esc"}
        dim = tuple(int(v * 0.12) for v in self.brush)
        self._fill(lambda k: self.brush if k["label"] in hot else dim)

    # ------------------------------------------------------------ sending to the keyboard
    def _changed(self, fast=False):
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(90 if fast else 250, self._push)

    def _push(self, save=False):
        self._timer = None
        if self._busy:  # one write at a time; catch up afterwards
            self._again = True
            return False
        self._busy = True
        st = dict(self.state)
        st["keys"] = dict(st.get("keys", {}))

        def done(res):
            self._busy = False
            if isinstance(res, Exception):
                self.msg.set_text(f"The keyboard didn't take it: {res}")
            else:
                keyboards.remember(self.light, st)
                if save:
                    self.page.status("Saved in the keyboard.")
            if self._again:
                self._again = False
                self._push()
        su.background(lambda: self.light.apply(st, save=save), done)
        return False

    def save_to_keyboard(self):
        self._push(save=True)

    # ------------------------------------------------------------ saved looks
    def _looks_row(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        row = Gtk.Box(spacing=8)
        self.looks = Gtk.ComboBoxText()
        ui.no_wheel(self.looks)
        row.pack_start(ui.label("Saved looks"), False, False, 0)
        row.pack_start(self.looks, False, False, 0)
        row.pack_start(ui.button("Use", self._use_look), False, False, 0)
        row.pack_start(ui.button("Save current as…", self._save_look), False, False, 0)
        row.pack_start(ui.button("Delete", self._del_look), False, False, 0)
        box.pack_start(row, False, False, 0)
        box.pack_start(ui.setting_row(
            "Bring my lights back at login", ui.switch(su.conf_get("kb_restore", True),
                                                       lambda v: su.conf_set("kb_restore", v)),
            "Most keyboards forget software lighting when the PC restarts; this puts it back."), False, False, 0)
        self._fill_looks()
        return box

    def _all_looks(self):
        return su.conf_get("kb_looks", {}) or {}

    def _fill_looks(self):
        self.looks.remove_all()
        for name, per in sorted(self._all_looks().items()):
            if self.light.key in per:
                self.looks.append(name, name)
        self.looks.set_active(0)

    def _use_look(self):
        name = self.looks.get_active_id()
        st = self._all_looks().get(name, {}).get(self.light.key)
        if not st:
            return
        self.state = keyboards.from_json(st)
        self._loading = True
        if self.effect:
            self.effect.set_active_id(str(self.state.get("effect", 0)))
        self._loading = False
        self._build_controls()
        self._changed()
        self.page.status(f"Look '{name}' on.")

    def _save_look(self):
        d = Gtk.Dialog(title="Save this look", transient_for=self.page.app.win, modal=True)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
        e = Gtk.Entry(text=self.looks.get_active_id() or "My look", activates_default=True)
        d.set_default_response(Gtk.ResponseType.OK)
        d.get_content_area().set_border_width(12)
        d.get_content_area().pack_start(e, False, False, 0)
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK
        name = e.get_text().strip()[:40]
        d.destroy()
        if not ok or not name:
            return
        looks = self._all_looks()
        from keyboards import _jsonable
        looks.setdefault(name, {})[self.light.key] = _jsonable(self.state)
        su.conf_set("kb_looks", looks)
        self._fill_looks()
        self.looks.set_active_id(name)
        self.page.status(f"Saved '{name}'.")

    def _del_look(self):
        name = self.looks.get_active_id()
        if not name:
            return
        looks = self._all_looks()
        looks.get(name, {}).pop(self.light.key, None)
        if not looks.get(name):
            looks.pop(name, None)
        su.conf_set("kb_looks", looks)
        self._fill_looks()
