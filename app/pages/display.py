"""Display page: layout/resolution/refresh, brightness, night light, color, presets."""
import hashlib
import os
import re

from gi.repository import Gio, GLib, Gtk

import sysutil as su
import ui

COLOR = "org.cinnamon.settings-daemon.plugins.color"
BACKLIGHT = "/sys/class/backlight"
ROT = [("normal", "Normal"), ("left", "Rotated left"), ("right", "Rotated right"), ("inverted", "Upside down")]
REL = [("same-as", "Mirror the main screen"), ("right-of", "Right of the main screen"),
       ("left-of", "Left of the main screen"), ("above", "Above the main screen"),
       ("below", "Below the main screen"), ("off", "Off")]
FRIENDLY = {"eDP-1": "Laptop screen", "HDMI-1-0": "HDMI (NVIDIA)", "HDMI-0": "HDMI"}


def parse_xrandr():
    """[{name, connected, on, primary, w, h, x, y, rot, rate, modes: {"WxH": [rates]}, gamma, brightness}]"""
    rc, out, _ = su.run(["xrandr", "--verbose"], timeout=8)
    outs, cur = [], None
    for line in out.splitlines():
        m = re.match(r"^(\S+) (connected|disconnected)( primary)?(?: (\d+)x(\d+)\+(\d+)\+(\d+))?"
                     r"(?: \(0x[0-9a-f]+\))?(?: (normal|left|right|inverted))?", line)
        if m:
            cur = {"name": m.group(1), "connected": m.group(2) == "connected", "primary": bool(m.group(3)),
                   "on": m.group(4) is not None, "w": int(m.group(4) or 0), "h": int(m.group(5) or 0),
                   "x": int(m.group(6) or 0), "y": int(m.group(7) or 0), "rot": m.group(8) or "normal",
                   "modes": {}, "rate": None, "gamma": (1.0, 1.0, 1.0), "brightness": 1.0, "_mode": None}
            outs.append(cur)
            continue
        if not cur:
            continue
        g = re.match(r"^\s+Gamma:\s+([\d.]+):([\d.]+):([\d.]+)", line)
        if g:
            # --verbose prints the reciprocal of what --gamma takes
            cur["gamma"] = tuple(round(1 / float(v), 2) if float(v) else 1.0 for v in g.groups())
            continue
        b = re.match(r"^\s+Brightness:\s+([\d.]+)", line)
        if b:
            cur["brightness"] = float(b.group(1))
            continue
        mm = re.match(r"^\s+(\d+)x(\d+) \(0x[0-9a-f]+\)\s+[\d.]+MHz(.*)$", line)
        if mm:
            cur["_mode"] = (f"{mm.group(1)}x{mm.group(2)}", "*current" in mm.group(3), "DoubleScan" in mm.group(3))
            continue
        vc = re.match(r"^\s+v:.*clock\s+([\d.]+)Hz", line)
        if vc and cur["_mode"]:
            res, current, dbl = cur["_mode"]
            if not dbl:
                rate = round(float(vc.group(1)), 2)
                rates = cur["modes"].setdefault(res, [])
                if rate not in rates:
                    rates.append(rate)
                if current:
                    cur["rate"] = rate
            cur["_mode"] = None
    for o in outs:
        o.pop("_mode", None)
        for r in o["modes"].values():
            r.sort(reverse=True)
    return outs


def relation(o, primary):
    if not o["on"]:
        return "off"
    if (o["x"], o["y"]) == (primary["x"], primary["y"]):
        return "same-as"
    if o["x"] >= primary["x"] + primary["w"]:
        return "right-of"
    if o["x"] + o["w"] <= primary["x"]:
        return "left-of"
    if o["y"] + o["h"] <= primary["y"]:
        return "above"
    return "below"


def backlight():
    for d in su.listdir(BACKLIGHT):
        try:
            cur, mx = int(su.read(f"{BACKLIGHT}/{d}/brightness")), int(su.read(f"{BACKLIGHT}/{d}/max_brightness"))
            return d, cur, mx
        except ValueError:
            continue
    return None


def set_backlight_pct(pct):
    """Through Cinnamon's power daemon (same as the brightness keys), else logind. No root needed."""
    pct = int(max(1, min(100, pct)))
    if su.FAKE:
        return True
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        bus.call_sync("org.cinnamon.SettingsDaemon.Power", "/org/cinnamon/SettingsDaemon/Power",
                      "org.cinnamon.SettingsDaemon.Power.Screen", "SetPercentage",
                      GLib.Variant("(u)", (pct,)), None, Gio.DBusCallFlags.NONE, 2000, None)
        return True
    except Exception:  # noqa: BLE001
        pass
    bl = backlight()
    if not bl:
        return False
    name, _cur, mx = bl
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        bus.call_sync("org.freedesktop.login1", "/org/freedesktop/login1/session/auto",
                      "org.freedesktop.login1.Session", "SetBrightness",
                      GLib.Variant("(ssu)", ("backlight", name, round(mx * pct / 100))),
                      None, Gio.DBusCallFlags.NONE, 2000, None)
        return True
    except Exception:  # noqa: BLE001
        return False


def build_args(cfg):
    """cfg: {name: {mode, rate, rot, rel, primary}} -> xrandr argv."""
    args = ["xrandr"]
    primary = next((n for n, c in cfg.items() if c.get("primary") and c.get("rel") != "off"), None)
    for name, c in cfg.items():
        args += ["--output", name]
        if c.get("rel") == "off":
            args.append("--off")
            continue
        args += ["--mode", c["mode"]]
        if c.get("rate"):
            args += ["--rate", f"{c['rate']:.2f}"]
        args += ["--rotate", c.get("rot", "normal")]
        if name == primary:
            args += ["--primary", "--pos", "0x0"]
        elif primary:
            args += [f"--{c['rel']}", primary]
    return args


def current_cfg(outs):
    prim = next((o for o in outs if o["primary"] and o["on"]), next((o for o in outs if o["on"]), None))
    cfg = {}
    for o in outs:
        if not o["connected"]:
            continue
        mode = f"{o['w']}x{o['h']}" if o["on"] else next(iter(o["modes"]), None)
        if o["rot"] in ("left", "right") and o["on"]:
            mode = f"{o['h']}x{o['w']}"
        cfg[o["name"]] = {"mode": mode, "rate": o["rate"], "rot": o["rot"],
                          "rel": "same-as" if o is prim else relation(o, prim) if prim else "same-as",
                          "primary": o is prim}
    return cfg


# ------------------------------------------------------------ remembering it
# xrandr changes are gone after a logout, so what you picked is kept in the settings file as you pick it:
# display_keep = {"layouts": {"HDMI-0+eDP-1": {"cfg": {...}, "cinnamon": "..."}}, "color": {"eDP-1": {"gamma": [r, g, b], "dim": 1.0}}}
# One layout per set of plugged-in screens, so unplugging the TV never brings back a "laptop screen off" setup.
CINNAMON_FILE = os.path.join(su.HOME, ".config", "cinnamon-monitors.xml")


def keep_on():
    return su.conf_get("display_keep_on", True)


def _kept():
    k = su.conf_get("display_keep") or {}
    return {"layouts": dict(k.get("layouts") or {}), "color": dict(k.get("color") or {})}


def _plugged(outs):
    return "+".join(sorted(o["name"] for o in outs if o["connected"]))


def _cinnamon_layout():
    """Fingerprint of the layout Cinnamon's own Display settings saved. If it changes, you've used that since."""
    return hashlib.sha256(su.read(CINNAMON_FILE).encode()).hexdigest()[:16]


def remember_layout(cfg, outs):
    if keep_on() and cfg:
        k = _kept()
        k["layouts"][_plugged(outs)] = {"cfg": {n: dict(c) for n, c in cfg.items()}, "cinnamon": _cinnamon_layout()}
        su.conf_set("display_keep", k)


def set_color(name, gamma=None, dim=None):
    """Set one screen's color balance and/or software dim, and remember it. True if xrandr took it."""
    k = _kept()
    old = k["color"].get(name) or {}
    gamma = [round(float(v), 2) for v in (gamma or old.get("gamma") or (1, 1, 1))]
    dim = round(float(dim if dim is not None else old.get("dim", 1)), 2)
    if not _xrandr_color(name, gamma, dim):
        return False
    if keep_on():
        if gamma == [1, 1, 1] and dim == 1:
            k["color"].pop(name, None)
        else:
            k["color"][name] = {"gamma": gamma, "dim": dim}
        su.conf_set("display_keep", k)
    return True


def _xrandr_color(name, gamma, dim):
    # always both: xrandr puts whichever one you leave out back to normal
    return su.run(["xrandr", "--output", name, "--gamma", ":".join(f"{v:.2f}" for v in gamma),
                   "--brightness", f"{dim:.2f}"])[0] == 0


def night_light():
    """Its settings, or None if this desktop has no night light."""
    cs = su.gsettings(COLOR)
    return cs if cs and cs.props.settings_schema.has_key("night-light-enabled") else None


def night_light_now():
    """Is night light tinting the screen right now? It uses the same knob as color tuning."""
    cs = su.gsettings(COLOR)
    if not cs or not cs.props.settings_schema.has_key("night-light-enabled") or not cs.get_boolean("night-light-enabled"):
        return False
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        r = bus.call_sync("org.cinnamon.SettingsDaemon.Color", "/org/cinnamon/SettingsDaemon/Color",
                          "org.freedesktop.DBus.Properties", "Get",
                          GLib.Variant("(ss)", ("org.cinnamon.SettingsDaemon.Color", "NightLightActive")),
                          None, Gio.DBusCallFlags.NONE, 2000, None)
        return bool(r.unpack()[0])
    except Exception:  # noqa: BLE001
        return True  # can't tell: leave the tint alone


def restore():
    """Put back the layout and colors you kept. Returns what it changed."""
    done = []
    if not keep_on():
        return done
    k = _kept()
    outs = parse_xrandr()
    lay = k["layouts"].get(_plugged(outs))
    if lay and lay.get("cinnamon") == _cinnamon_layout():
        cfg = lay["cfg"]
        modes = {o["name"]: o["modes"] for o in outs}
        fits = all(c.get("rel") == "off" or c.get("mode") in modes.get(n, {}) for n, c in cfg.items())
        shows = any(c.get("rel") != "off" for c in cfg.values())
        if fits and shows and build_args(cfg) != build_args(current_cfg(outs)) and su.run(build_args(cfg))[0] == 0:
            done.append("screens")
    if k["color"] and not night_light_now():
        on = {o["name"] for o in parse_xrandr() if o["connected"] and o["on"]}
        for n, c in k["color"].items():
            if n in on and _xrandr_color(n, c["gamma"], c["dim"]):
                done.append(f"color on {n}")
    return done


def restore_once():
    """restore(), but only the first time Tech Station starts after you log in. Reopening it leaves your screens alone."""
    d = os.environ.get("XDG_RUNTIME_DIR")
    if d:
        mark = os.path.join(d, f"jays-tech-station-display-{os.environ.get('XDG_SESSION_ID', '0')}")
        try:
            os.close(os.open(mark, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            return []
        except OSError:
            pass
    return restore()


class DisplayPage(ui.Page):
    id = "display"
    title = "Display"
    icon = "preferences-desktop-display"

    def __init__(self, app):
        super().__init__(app)
        self.header("Display", "Screens, brightness, night light, color and one-click presets.")
        self.outs = []
        self.cfg = {}
        self._quiet = False

        c, b = ui.card("Presets", "One tap sets screens, night light, brightness and the power profile.")
        self.preset_row = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=6,
                                      column_spacing=8, row_spacing=8)
        b.pack_start(self.preset_row, False, False, 0)
        save = ui.button("Save current setup as a preset…", self.save_preset)
        b.pack_start(ui.hbox(save), False, False, 0)
        self.body.pack_start(c, False, False, 0)

        c, self.screens = ui.card("Screens")
        self.body.pack_start(c, False, False, 0)

        c, b = ui.card("Brightness")
        bl = backlight()
        pct = round(bl[1] / bl[2] * 100) if bl else 50
        self.bright = ui.slider(pct, 1, 100, 1, lambda v: set_backlight_pct(v), width=280, on_release=True)
        b.pack_start(ui.setting_row("Laptop screen", self.bright), False, False, 0)
        self.soft = {}
        self.soft_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        b.pack_start(self.soft_box, False, False, 0)
        self.body.pack_start(c, False, False, 0)

        c, b = ui.card("Night light", "Warmer colors in the evening.")
        cs = su.gsettings(COLOR)
        if cs and not cs.props.settings_schema.has_key("night-light-enabled"):
            cs = None
            b.pack_start(ui.label("This Cinnamon version has no night light settings.", "dim"), False, False, 0)
        if cs:
            self.nl = ui.switch(cs.get_boolean("night-light-enabled"),
                                lambda v: cs.set_boolean("night-light-enabled", v))
            b.pack_start(ui.setting_row("On", self.nl), False, False, 0)
            kind, rng = su.key_range(cs, "night-light-temperature")
            lo, hi = rng if kind == "range" else (1700, 6500)
            self.nl_temp = ui.slider(cs.get_uint("night-light-temperature"), lo, hi, 100,
                                     lambda v: cs.set_uint("night-light-temperature", int(v)), width=280)
            b.pack_start(ui.setting_row("Warmth (K)", self.nl_temp, "Lower = warmer."),
                         False, False, 0)
            mode = cs.get_string("night-light-schedule-mode")
            kind, vals = su.key_range(cs, "night-light-schedule-mode")
            names = {"auto": "Sunset to sunrise", "manual": "Custom hours", "always": "Always on"}
            opts = [(v, names.get(v, v)) for v in (vals if kind == "enum" else ["auto", "manual"])]
            sched = ui.combo(opts, mode, lambda v: (cs.set_string("night-light-schedule-mode", v), self._sched_vis(v)))
            b.pack_start(ui.setting_row("When", sched), False, False, 0)
            self.hours = Gtk.Box(spacing=8)
            fr = ui.spin(cs.get_double("night-light-schedule-from"), 0, 23.75, 0.25,
                         lambda v: cs.set_double("night-light-schedule-from", v), digits=2)
            to = ui.spin(cs.get_double("night-light-schedule-to"), 0, 23.75, 0.25,
                         lambda v: cs.set_double("night-light-schedule-to", v), digits=2)
            for w in (ui.label("from"), fr, ui.label("to"), to, ui.label("(24 h, .5 = :30)", "dim", "small")):
                self.hours.pack_start(w, False, False, 0)
            b.pack_start(self.hours, False, False, 0)
            self._sched_vis(mode)
        self.body.pack_start(c, False, False, 0)

        c, self.color_box = ui.card("Color tuning", "Red/green/blue balance per screen. Night light "
                                    "controls the same thing, so turn it off while you tune.")
        self.body.pack_start(c, False, False, 0)
        self.reload()
        self._fill_presets()

    def _sched_vis(self, mode):
        self.hours.set_visible(mode == "manual")

    # ------------------------------------------------------------ screens
    def reload(self):
        self.outs = parse_xrandr()
        self.cfg = current_cfg(self.outs)
        self._fill_screens()
        self._fill_soft()
        self._fill_color()

    def _fill_screens(self):
        b = self.screens
        for ch in b.get_children()[1:]:
            b.remove(ch)
        conn = [o for o in self.outs if o["connected"]]
        for o in conn:
            n = o["name"]
            c = self.cfg[n]
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            ui.cls(box, "card")
            box.pack_start(ui.label(f"{FRIENDLY.get(n, n)}  ·  {n}", "b"), False, False, 0)
            grid = Gtk.Grid(column_spacing=12, row_spacing=6)
            res = sorted(o["modes"], key=lambda r: [-int(x) for x in r.split("x")])
            rc = ui.combo([(r, r) for r in res], c["mode"])
            rate = Gtk.ComboBoxText()
            ui.no_wheel(rate)

            def fill_rates(_w=None, o=o, rc=rc, rate=rate, n=n):
                rate.remove_all()
                for r in o["modes"].get(rc.get_active_id(), []):
                    rate.append(f"{r:.2f}", f"{r:.0f} Hz" if abs(r - round(r)) < 0.05 else f"{r:.2f} Hz")
                want = self.cfg[n].get("rate")
                if not (want and rate.set_active_id(f"{want:.2f}")):
                    rate.set_active(0)
            fill_rates()
            rc.connect("changed", lambda w, n=n, f=fill_rates: (self._set(n, "mode", w.get_active_id()), f()))
            rate.connect("changed", lambda w, n=n: w.get_active_id() and self._set(n, "rate", float(w.get_active_id())))
            rot = ui.combo(ROT, c["rot"], lambda v, n=n: self._set(n, "rot", v))
            grid.attach(ui.label("Resolution", "dim"), 0, 0, 1, 1)
            grid.attach(rc, 1, 0, 1, 1)
            grid.attach(ui.label("Refresh", "dim"), 2, 0, 1, 1)
            grid.attach(rate, 3, 0, 1, 1)
            grid.attach(ui.label("Rotation", "dim"), 0, 1, 1, 1)
            grid.attach(rot, 1, 1, 1, 1)
            if len(conn) > 1:
                prim = Gtk.RadioButton.new_with_label_from_widget(getattr(self, "_prim_group", None)
                                                                  if o is not conn[0] else None, "Main screen")
                if o is conn[0]:
                    self._prim_group = prim
                prim.set_active(c["primary"])
                prim.connect("toggled", lambda w, n=n: w.get_active() and self._set_primary(n))
                grid.attach(prim, 2, 1, 1, 1)
                if not c["primary"]:
                    grid.attach(ui.combo(REL, c["rel"], lambda v, n=n: self._set(n, "rel", v)), 3, 1, 1, 1)
            box.pack_start(grid, False, False, 0)
            b.pack_start(box, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_end(ui.button("Apply", self.apply_screens, "go"), False, False, 0)
        row.pack_end(ui.button("Reload", self.reload), False, False, 0)
        row.pack_start(ui.label("You get 15 seconds to keep it, otherwise it goes back.",
                                "dim", "small", wrap=True), True, True, 0)
        b.pack_start(row, False, False, 0)
        star = su.conf_get("login_preset")
        b.pack_start(ui.setting_row("Remember my screens", ui.switch(keep_on(), self._set_keep),
                                    "Brings back resolution, refresh rate, layout, dimming and color tuning after you log out "
                                    "or restart. Works when Tech Station starts, so leave \"Start at login\" on in Settings." +
                                    (f" Your login preset, {star}, still goes on top." if star else "")), False, False, 0)
        b.show_all()

    def _set_keep(self, on):
        su.conf_set("display_keep_on", on)
        if on:  # start from what's on screen now, not from something you kept long ago
            su.conf_set("display_keep", {})
            outs = parse_xrandr()
            remember_layout(current_cfg(outs), outs)
        self.status("Your screens come back like this after you log out or restart." if on else
                    "Screen changes last until you log out.")

    def _set(self, n, k, v):
        self.cfg[n][k] = v

    def _set_primary(self, n):
        for name, c in self.cfg.items():
            c["primary"] = name == n
            if name == n:
                c["rel"] = "same-as"
        self._fill_screens()

    def apply_screens(self, cfg=None, ask=True):
        outs = parse_xrandr()
        before = build_args(current_cfg(outs))
        cfg = cfg or self.cfg
        args = build_args(cfg)
        rc, _o, err = su.run(args)
        if rc != 0:
            self.status(f"xrandr refused: {err.strip() or rc}")
            return False
        if ask and args != before and not ui.keep_changes(self.app.win):
            su.run(before)
            self.status("Went back to the previous setup.")
            self.reload()
            return False
        remember_layout(cfg, outs)
        self.status("Display updated, and saved for next time." if keep_on() else "Display updated.")
        GLib.timeout_add(500, lambda: (self.reload(), False)[1])
        return True

    # ------------------------------------------------------------ soft brightness + color
    def _fill_soft(self):
        for ch in self.soft_box.get_children():
            self.soft_box.remove(ch)
        for o in self.outs:
            if o["connected"] and o["on"] and not o["name"].startswith("eDP"):
                s = ui.slider(round(o["brightness"] * 100), 20, 100, 1,
                              lambda v, n=o["name"]: set_color(n, dim=v / 100), width=280, on_release=True)
                self.soft_box.pack_start(ui.setting_row(
                    f"{FRIENDLY.get(o['name'], o['name'])} (software dim)", s,
                    "Dims the picture, not the backlight. Use the TV/monitor's own buttons for real brightness."),
                    False, False, 0)
        self.soft_box.show_all()

    def _fill_color(self):
        b = self.color_box
        for ch in b.get_children()[2:]:
            b.remove(ch)
        for o in self.outs:
            if not (o["connected"] and o["on"]):
                continue
            n = o["name"]
            row = Gtk.Box(spacing=8)
            row.pack_start(ui.label(FRIENDLY.get(n, n), "b"), False, False, 0)
            vals = list(o["gamma"])
            sl = []
            for i, ch in enumerate("RGB"):
                s = ui.slider(vals[i], 0.5, 1.5, 0.01, None, digits=2, width=150)
                row.pack_start(ui.label(ch, "dim"), False, False, 0)
                row.pack_start(s, False, False, 0)
                sl.append(s)

            def apply(_w=None, n=n, sl=sl):
                set_color(n, gamma=[s.get_value() for s in sl])
            for s in sl:
                s.connect("button-release-event", lambda *_a, f=apply: (f(), False)[1])
            reset = ui.button("Reset", lambda sl=sl, f=apply: ([s.set_value(1.0) for s in sl], f()))
            row.pack_end(reset, False, False, 0)
            b.pack_start(row, False, False, 0)
        b.pack_start(ui.label("NVIDIA digital vibrance (saturation) is on the Graphics tab; it needs NVIDIA mode.",
                              "dim", "small"), False, False, 0)
        b.show_all()

    # ------------------------------------------------------------ presets
    BUILTIN = {
        "Night": {"night_light": True, "night_temp": 3400, "brightness": 35, "profile": "balanced"},
        "Gaming": {"night_light": False, "brightness": 100, "profile": "performance", "max_refresh": True},
        "Movie": {"night_light": False, "brightness": 80, "profile": "balanced", "awake": True},  # (awake: only from Home)
        "Quiet": {"profile": "power-saver", "brightness": 60},
    }

    def presets(self):
        p = dict(self.BUILTIN)
        p.update(su.conf_get("display_presets", {}) or {})
        return p

    def _fill_presets(self):
        for ch in self.preset_row.get_children():
            self.preset_row.remove(ch)
        user = su.conf_get("display_presets", {}) or {}
        login = su.conf_get("login_preset")
        for name in self.presets():
            box = Gtk.Box(spacing=0)
            b = ui.button(("★ " if name == login else "") + name, lambda name=name: self.apply_preset(name))
            box.pack_start(b, False, False, 0)
            menu = Gtk.MenuButton()
            menu.set_image(Gtk.Image.new_from_icon_name("pan-down-symbolic", Gtk.IconSize.MENU))
            m = Gtk.Menu()
            it = Gtk.MenuItem(label="Stop applying at login" if name == login else "Apply this at login")
            it.connect("activate", lambda _i, name=name: self._login_preset(name))
            m.append(it)
            if name in user:
                d = Gtk.MenuItem(label="Delete preset")
                d.connect("activate", lambda _i, name=name: self._del_preset(name))
                m.append(d)
            m.show_all()
            menu.set_popup(m)
            box.pack_start(menu, False, False, 0)
            self.preset_row.add(box)
        self.preset_row.show_all()

    def _login_preset(self, name):
        su.conf_set("login_preset", None if su.conf_get("login_preset") == name else name)
        self._fill_presets()
        self._fill_screens()  # its "goes on top" note

    def _del_preset(self, name):
        user = su.conf_get("display_presets", {}) or {}
        user.pop(name, None)
        su.conf_set("display_presets", user)
        if su.conf_get("login_preset") == name and name not in self.BUILTIN:
            su.conf_set("login_preset", None)
            self._fill_screens()
        self._fill_presets()

    def save_preset(self):
        d = Gtk.Dialog(title="Save preset", transient_for=self.app.win, modal=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ui.cls(d.add_button("Save", Gtk.ResponseType.OK), "go")
        e = Gtk.Entry(placeholder_text="Name, e.g. Kodi on the TV")
        e.set_activates_default(True)
        d.set_default_response(Gtk.ResponseType.OK)
        area = d.get_content_area()
        area.set_spacing(8)
        area.set_border_width(12)
        area.add(ui.label("Saves the current screens, night light, brightness and power profile.", "dim", wrap=True))
        area.add(e)
        d.show_all()
        r, name = d.run(), e.get_text().strip()
        d.destroy()
        if r != Gtk.ResponseType.OK or not name:
            return
        preset = self.snapshot()
        user = su.conf_get("display_presets", {}) or {}
        user[name] = preset
        su.conf_set("display_presets", user)
        self._fill_presets()
        self.status(f"Saved preset '{name}'.")

    def snapshot(self, of=None):
        """How the screen is set right now, as a preset. of: only what this preset would change."""
        cs = night_light()
        bl = backlight()
        from pages.power import ppd_get
        now = {"screens": lambda: current_cfg(parse_xrandr()),
               "night_light": lambda: cs.get_boolean("night-light-enabled") if cs else None,
               "night_temp": lambda: cs.get_uint("night-light-temperature") if cs else None,
               "brightness": lambda: round(bl[1] / bl[2] * 100) if bl else None,
               "profile": ppd_get}
        return {k: get() for k, get in now.items() if of is None or of.get(k) is not None or (k == "screens" and of.get("max_refresh"))}

    def put_back(self, before):
        """Undo a preset. These settings worked a moment ago, so no question."""
        said = apply_preset_data(before, self, ask=False)
        self.reload()
        return said

    def apply_preset(self, name, ask=True):
        p = self.presets().get(name)
        if not p:
            return
        msg = f"{name}: {apply_preset_data(p, self, ask)}"
        self.status(msg)
        self.reload()
        return msg


def apply_preset_data(p, page=None, ask=False, keep=True):
    """keep=False: don't remember its screens (the login preset is already applied at every login)."""
    done = []
    cs = su.gsettings(COLOR)
    if cs and not cs.props.settings_schema.has_key("night-light-enabled"):
        cs = None
    if cs and p.get("night_light") is not None:
        cs.set_boolean("night-light-enabled", bool(p["night_light"]))
        done.append("night light " + ("on" if p["night_light"] else "off"))
    if cs and p.get("night_temp"):
        cs.set_uint("night-light-temperature", int(p["night_temp"]))
    if p.get("brightness"):
        set_backlight_pct(p["brightness"])
        done.append(f"brightness {p['brightness']}%")
    if p.get("profile"):
        su.run(["powerprofilesctl", "set", p["profile"]])
        done.append(p["profile"])
    screens = p.get("screens")
    if p.get("max_refresh"):
        outs = parse_xrandr()
        screens = current_cfg(outs)
        for o in outs:
            if o["name"] in screens and screens[o["name"]]["mode"] in o["modes"]:
                screens[o["name"]]["rate"] = max(o["modes"][screens[o["name"]]["mode"]])
    if screens:
        now = parse_xrandr()
        live = {o["name"] for o in now if o["connected"]}
        screens = {n: c for n, c in screens.items() if n in live}
        if screens:
            if page:
                ok = page.apply_screens(screens, ask=ask)
            else:
                ok = su.run(build_args(screens))[0] == 0
                if ok and keep:
                    remember_layout(screens, now)
            done.append("screens" if ok else "screens stay as they were")
    return ", ".join(done) or "nothing to change"
