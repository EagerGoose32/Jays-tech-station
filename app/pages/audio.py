"""Audio page: outputs/inputs, per-app volume and routing, and your equalizer app (JamesDSP, Easy Effects, any other).
Works through pactl, which PipeWire answers on modern Linux."""
import glob
import json
import re

from gi.repository import GLib, Gtk, Pango

import audiocodec as ac
import eqapps
import sysutil as su
import ui

PICK = "pick"  # the "Another app…" line in the list
STATES = {"RUNNING": "Playing", "IDLE": "Ready", "SUSPENDED": "Ready"}


def pj(kind):
    rc, out, _ = su.run(["pactl", "-f", "json", "list", kind], timeout=5)
    try:
        return json.loads(out) if rc == 0 else []
    except ValueError:
        return []


def default(kind):
    rc, out, _ = su.run(["pactl", f"get-default-{kind}"], timeout=4)
    return out.strip()


def vol_pct(obj):
    v = obj.get("volume") or {}
    vals = []
    for ch in v.values():
        try:
            vals.append(int(str(ch.get("value_percent", "0")).rstrip("%")))
        except ValueError:
            pass
    return max(vals) if vals else 0


def nice(o):
    d = o.get("description") or o.get("name", "")
    n = o.get("name", "")
    if n.startswith("bluez_"):
        return d, "🎧"
    if "hdmi" in n and "pci-0000_01_00" in n:
        return "TV / monitor (HDMI)", "📺"
    if re.search(r"HDMI / DisplayPort \d", d):
        return d.replace("Comet Lake PCH cAVS ", "Intel "), "🖥"
    if n in eqapps.SINKS:
        return eqapps.SINKS[n].name.removesuffix(" Effects") + " effects", "✨"
    if n.endswith("sofhdadsp__sink") or "Speaker" in d:
        return "Laptop speakers / headphone jack", "🔊"
    if "source" in n and "sofhdadsp" in n:
        return ("Laptop microphone" if "_6__" in n else "Headset mic (jack)"), "🎙"
    return d.replace("Comet Lake PCH cAVS ", ""), "🔈"


def unused_port(s, dsink):
    """An HDMI/DisplayPort output with nothing on it (laptops list several)."""
    return bool(re.search(r"HDMI / DisplayPort \d", s.get("description", ""))
                and s.get("state") == "SUSPENDED" and s["name"] != dsink)


def one_line(text, *classes):
    """A label that ends in … instead of pushing the controls off the page. Hover for the full text."""
    l = ui.label(text, *classes)
    l.set_ellipsize(Pango.EllipsizeMode.END)
    l.set_width_chars(16)  # never squash below this
    l.set_tooltip_text(text)
    return l


class AudioPage(ui.Page):
    id = "audio"
    title = "Audio"
    icon = "audio-speakers"
    poll_ms = 3000

    def __init__(self, app):
        super().__init__(app)
        self.header("Audio", "Where sound goes, how loud each app is, and your equalizer.")
        self.show_all_ports = False
        self._sig = None
        self._csig = None
        self._dragging = False

        c, self.out_box = ui.card("Output")
        self.body.pack_start(c, False, False, 0)
        c, self.codec_box = ui.card("Codecs", "How sound is sent to each output, and the quality it's running at.")
        self.body.pack_start(c, False, False, 0)
        c, self.app_box = ui.card("Apps playing")
        self.body.pack_start(c, False, False, 0)
        c, self.in_box = ui.card("Microphone")
        self.body.pack_start(c, False, False, 0)
        c, self.fx = ui.card("Equalizer & effects")
        self.body.pack_start(c, False, False, 0)
        self.eq = None          # the eqapps.EqApp in use
        self._eq_here = []      # the ones installed
        self._eq_sig = None

    def shown(self):
        self._eq_here = eqapps.installed()  # looked up once per visit, so a new one turns up
        super().shown()

    # ------------------------------------------------------------ live
    def refresh(self):
        if self._dragging:
            return
        sinks, sources, inputs = pj("sinks"), pj("sources"), pj("sink-inputs")
        dsink, dsrc = default("sink"), default("source")
        self._refresh_eq([s["name"] for s in sinks])
        cards = pj("cards")
        shown = [s for s in sinks if s["name"] not in eqapps.SINKS and (self.show_all_ports or not unused_port(s, dsink))]
        csig = json.dumps([[(s["name"], s.get("sample_specification"),
                             (s.get("properties") or {}).get("api.bluez5.codec")) for s in shown],
                           [(c.get("name"), c.get("active_profile"), c.get("profiles")) for c in cards]])
        if csig != self._csig:
            self._csig = csig
            self._fill_codecs(shown, cards)
        sig = json.dumps([[(s["name"], vol_pct(s), s.get("mute"), s.get("state")) for s in sinks],
                          [(i["index"], vol_pct(i), i.get("mute"), i.get("sink")) for i in inputs],
                          [(s["name"], vol_pct(s), s.get("mute")) for s in sources], dsink, dsrc, self.show_all_ports])
        if sig == self._sig:
            return
        self._sig = sig
        self._fill_outputs(sinks, dsink)
        self._fill_apps(inputs, sinks, dsink)
        self._fill_inputs(sources, dsrc)

    def _clear(self, box, keep=1):
        for ch in box.get_children()[keep:]:
            box.remove(ch)

    def _vol(self, cmd, target, pct):
        su.run(["pactl", cmd, str(target), f"{int(pct)}%"])

    def _slider(self, val, on_set):
        s = ui.slider(val, 0, 150, 1, None, width=240)
        s.add_mark(100, Gtk.PositionType.BOTTOM, None)
        s.connect("button-press-event", lambda *_: (setattr(self, "_dragging", True), False)[1])

        def release(*_):
            self._dragging = False
            on_set(s.get_value())
            return False
        s.connect("button-release-event", release)
        s.connect("value-changed", lambda w: self._dragging and on_set(w.get_value()))
        return s

    def _mute(self, obj, cmd, target, icons="🔇🔈"):
        m = Gtk.ToggleButton(label=icons[0] if obj.get("mute") else icons[1])
        m.set_active(bool(obj.get("mute")))
        m.set_size_request(46, -1)  # emoji widths differ; this keeps the sliders lined up
        m.set_tooltip_text("Unmute" if obj.get("mute") else "Mute")
        m.connect("toggled", lambda _w: su.run(["pactl", cmd, str(target), "toggle"]))
        return m

    def _icon(self, emoji):
        l = ui.label(emoji, "h", x=0.5)
        l.set_size_request(26, -1)
        return l

    def _device_row(self, s, current, group, on_pick, kind, note=""):
        """One output or microphone: pick it, its name, volume, mute. Returns (row, radio group)."""
        n = s["name"]
        name, icon = nice(s)
        rb = Gtk.RadioButton.new_from_widget(group)
        rb.set_active(n == current)
        rb.connect("toggled", lambda w: w.get_active() and on_pick(n))
        text = [one_line(name, "b")] + ([ui.label(note, "dim", "small")] if note else [])
        names = ui.vbox(*text, gap=0)
        names.set_valign(Gtk.Align.CENTER)
        row = Gtk.Box(spacing=10)
        row.pack_start(rb, False, False, 0)
        row.pack_start(self._icon(icon), False, False, 0)
        row.pack_start(names, True, True, 0)
        row.pack_end(self._mute(s, f"set-{kind}-mute", n, "🔇🔈" if kind == "sink" else "🚫🎙"), False, False, 0)
        row.pack_end(self._slider(vol_pct(s), lambda v: self._vol(f"set-{kind}-volume", n, v)), False, False, 0)
        return row, group or rb

    def _fill_outputs(self, sinks, dsink):
        b = self.out_box
        self._clear(b)
        real = [s for s in sinks if s["name"] not in eqapps.SINKS]
        hidden = [s for s in real if unused_port(s, dsink)]
        group = None
        for s in real:
            if s in hidden and not self.show_all_ports:
                continue
            row, group = self._device_row(s, dsink, group, self.set_default_sink, "sink", STATES.get(s.get("state"), ""))
            b.pack_start(row, False, False, 0)
        if hidden:
            t = Gtk.CheckButton(label=f"Show {len(hidden)} unused HDMI/DisplayPort outputs")
            t.set_active(self.show_all_ports)
            t.connect("toggled", lambda w: (setattr(self, "show_all_ports", w.get_active()),
                                           setattr(self, "_sig", None), self.refresh()))
            b.pack_start(t, False, False, 0)
        for a in eqapps.running([s["name"] for s in sinks]):
            b.pack_start(ui.label(f"{a.name} is on: apps play through it, and it sends the result to the output "
                                  "picked above.", "dim", "small", wrap=True), False, False, 0)
        b.show_all()

    def set_default_sink(self, name):
        su.run(["pactl", "set-default-sink", name])
        # move apps that were on a real device; leave ones going through an effects app alone
        for i in pj("sink-inputs"):
            sinks = {s["index"]: s["name"] for s in pj("sinks")}
            if sinks.get(i.get("sink")) not in eqapps.SINKS:
                su.run(["pactl", "move-sink-input", str(i["index"]), name])
        self.status(f"Sound now goes to {nice({'name': name, 'description': name})[0]}.")
        self._sig = None
        self.refresh()

    def _fill_apps(self, inputs, sinks, dsink):
        b = self.app_box
        self._clear(b)
        if not inputs:
            b.pack_start(ui.label("Nothing is playing right now.", "dim"), False, False, 0)
        opts = [(str(s["index"]), nice(s)[0]) for s in sinks if not unused_port(s, dsink)]
        for i in inputs:
            p = i.get("properties") or {}
            name = p.get("application.name") or p.get("media.name") or "App"
            media = p.get("media.name", "")
            row = Gtk.Box(spacing=10)
            icon = p.get("application.icon_name")
            row.pack_start(Gtk.Image.new_from_icon_name(icon or "audio-x-generic", Gtk.IconSize.LARGE_TOOLBAR),
                           False, False, 0)
            row.pack_start(ui.vbox(one_line(name, "b"), one_line(media, "dim", "small"), gap=0), True, True, 0)
            where = ui.combo(opts, str(i.get("sink")),
                             lambda v, idx=i["index"]: su.run(["pactl", "move-sink-input", str(idx), v]))
            row.pack_end(where, False, False, 0)
            row.pack_end(self._mute(i, "set-sink-input-mute", i["index"]), False, False, 0)
            row.pack_end(self._slider(vol_pct(i), lambda v, idx=i["index"]: self._vol("set-sink-input-volume", idx, v)),
                         False, False, 0)
            b.pack_start(row, False, False, 0)
        b.show_all()

    def _fill_inputs(self, sources, dsrc):
        b = self.in_box
        self._clear(b)
        group = None
        for s in sources:
            if s["name"].endswith(".monitor") or s.get("monitor_source"):
                continue
            row, group = self._device_row(s, dsrc, group, lambda n: su.run(["pactl", "set-default-source", n]), "source")
            b.pack_start(row, False, False, 0)
        b.show_all()

    # ------------------------------------------------------------ codecs
    def _read_hda(self):
        if su.FAKE:
            return su.read("/proc/asound/hda-codecs", "")
        out = []
        for path in glob.glob("/proc/asound/card*/codec#*"):
            try:
                with open(path) as f:
                    out.append(f.read())
            except OSError:
                pass
        return "\n".join(out)

    def _fill_codecs(self, sinks, cards):
        b = self.codec_box
        self._clear(b, 2)  # keep the title and the line under it
        bt = {(c.get("properties") or {}).get("api.bluez5.address"): c
              for c in cards if str(c.get("name", "")).startswith("bluez_card.")}
        if sinks:
            grid = Gtk.Grid(column_spacing=48, row_spacing=8, halign=Gtk.Align.START)  # stay together on wide screens
            for col, head in enumerate(("Output", "Codec", "Format")):
                grid.attach(ui.label(head, "dim", "small"), col, 0, 1, 1)
            for n, s in enumerate(sinks, 1):
                self._codec_row(grid, n, s, bt)
            b.pack_start(grid, False, False, 0)
        else:
            b.pack_start(ui.label("No outputs detected.", "dim"), False, False, 0)
        if any(s["name"].startswith("bluez_") for s in sinks):
            b.pack_start(ui.label("Your headphones and the connection pick the Bluetooth codec. To force one, change the "
                                  "device's profile in your Bluetooth/PipeWire settings.", "dim", "small", wrap=True),
                         False, False, 0)
        chips = ac.parse_hda(self._read_hda())
        if chips:
            b.pack_start(ui.label(("Sound chips: " if len(chips) > 1 else "Sound chip: ") + ", ".join(chips),
                                  "dim", "small", wrap=True), False, False, 0)
        b.show_all()

    def _codec_row(self, grid, n, s, bt):
        name, icon = nice(s)
        props = s.get("properties") or {}
        codec, note, others = "—", "", []
        if s["name"].startswith("bluez_"):
            card = bt.get(props.get("api.bluez5.address")) or (next(iter(bt.values())) if len(bt) == 1 else {})
            codec = ac.active_codec(card, props.get("api.bluez5.codec", "")) or "Unknown"
            note = ac.quality_note(codec)
            others = [c for c in ac.available_codecs(card.get("profiles")) if c != codec]
        elif s["name"].startswith("alsa_"):
            codec = "Not needed (wired)"
        title = Gtk.Box(spacing=8)
        title.pack_start(self._icon(icon), False, False, 0)
        names = [one_line(name, "b")]
        if others:
            names.append(ui.label("Also supports " + ", ".join(others), "dim", "small", wrap=True))
        title.pack_start(ui.vbox(*names, gap=0), True, True, 0)
        cell = ui.vbox(ui.label(codec, "b" if s["name"].startswith("bluez_") else "dim"), gap=0)
        if note:
            cell.pack_start(ui.label(note, "dim", "small"), False, False, 0)
        fmt = ui.label(ac.pretty_format(s.get("sample_specification", "")) or "Unknown")
        for col, w in enumerate((title, cell, fmt)):
            w.set_valign(Gtk.Align.START)
            grid.attach(w, col, n, 1, 1)

    # ------------------------------------------------------------ equalizer app
    def _refresh_eq(self, sinks):
        """Rebuild the card when the app in use changes, or one is opened or closed."""
        on = eqapps.running(sinks)
        eq = eqapps.current(sinks, self._eq_here)
        sig = (eqapps.choice(), eq and eq.id, [a.id for a in on], [a.id for a in self._eq_here])
        if sig != self._eq_sig:
            self._eq_sig, self.eq = sig, eq
            self._build_eq(on)

    def _build_eq(self, on):
        b, eq = self.fx, self.eq
        self._clear(b)
        b.pack_start(ui.setting_row("Equalizer app", self._eq_picker(eq), "Automatic uses whichever one is open, or else "
                                    "the one you have installed."), False, False, 0)
        if len(on) > 1:
            b.pack_start(ui.label(f"{' and '.join(a.name for a in on)} are both on, so your sound can go through both. "
                                  "Close the one you don't want.", "note", wrap=True), False, False, 0)
        if eq:
            self._build_controls(eq, eq in on)
        elif eqapps.choice() == eqapps.AUTO:
            b.pack_start(ui.label("No equalizer app found. Easy Effects and JamesDSP are both free. Install one and it "
                                  "shows up here, or pick any app you like from the list above.", "dim", wrap=True),
                         False, False, 0)
        elif eqapps.choice() != eqapps.NONE:
            b.pack_start(ui.label("The app you picked isn't installed any more. Pick another one above.", "dim", wrap=True),
                         False, False, 0)
        b.show_all()

    def _eq_picker(self, eq):
        c = eqapps.choice()
        opts = [(eqapps.AUTO, f"Automatic ({eq.name})" if c == eqapps.AUTO and eq else "Automatic")]
        opts += [(a.id, a.name) for a in self._eq_here]
        if c not in (eqapps.NONE, *(i for i, _n in opts)):  # picked from the full list, or uninstalled since
            opts.append((c, eq.name if eq else "Not installed any more"))
        opts += [(PICK, "Another app…"), (eqapps.NONE, "None")]
        return ui.combo(opts, c, self._pick_eq)

    def _pick_eq(self, value):
        if value == PICK:
            value = self._ask_app()
        if value:
            eqapps.choose(value)
        self._eq_sig = None  # also puts the list back if you cancelled
        GLib.idle_add(lambda: (self.refresh(), False)[1])  # not now: this rebuilds the list that's calling us

    def _ask_app(self):
        """Any app in the menu. Returns what to save, or None."""
        d = Gtk.Dialog(title="Pick your equalizer app", transient_for=self.app.win, modal=True)
        d.set_default_size(420, 480)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        use = ui.cls(d.add_button("Use this one", Gtk.ResponseType.OK), "go")
        find, lst = Gtk.SearchEntry(placeholder_text="Search your apps"), Gtk.ListBox()
        for a in eqapps.menu_apps():
            row = Gtk.ListBoxRow()
            row.desktop, row.words = a.get_id(), a.get_display_name().lower()
            icon = a.get_icon()
            row.add(ui.hbox(Gtk.Image.new_from_gicon(icon, Gtk.IconSize.LARGE_TOOLBAR) if icon else Gtk.Image(),
                            ui.label(a.get_display_name()), gap=10))
            lst.add(row)
        lst.set_filter_func(lambda r: find.get_text().strip().lower() in r.words)
        use.set_sensitive(False)

        def typed(*_):
            lst.unselect_all()  # so a hidden app can't stay picked
            lst.invalidate_filter()
        find.connect("search-changed", typed)
        lst.connect("row-selected", lambda _l, r: use.set_sensitive(r is not None))
        lst.set_activate_on_single_click(False)
        lst.connect("row-activated", lambda *_: d.response(Gtk.ResponseType.OK))
        sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        sw.add(lst)
        area = d.get_content_area()
        area.set_border_width(12)
        area.set_spacing(8)
        area.pack_start(find, False, False, 0)
        area.pack_start(sw, True, True, 0)
        d.show_all()
        r, row = d.run(), lst.get_selected_row()
        picked = eqapps.from_desktop(row.desktop) if r == Gtk.ResponseType.OK and row else None
        d.destroy()
        return picked.id if picked else None

    def _build_controls(self, eq, on):
        b = self.fx
        known = bool(eq.sinks)
        state = ui.label(("● Running" if on else "○ Not running") if known else eq.name, "b")
        top = Gtk.Box(spacing=8)
        top.pack_start(state, False, False, 0)
        top.pack_end(ui.button(f"Open {eq.name}", self._open_eq), False, False, 0)
        b.pack_start(top, False, False, 0)
        if not eq.can_presets:
            b.pack_start(ui.label(f"Tech Station can open {eq.name}, but its presets and settings are changed in "
                                  f"{eq.name} itself.", "dim", "small", wrap=True), False, False, 0)
            return
        if not on:
            b.pack_start(ui.label(f"Open {eq.name} to switch presets from here.", "dim", "small", wrap=True), False, False, 0)
            return
        self.presets = ui.combo([], None)
        load = ui.button("Load", self.load_preset, "go")
        row = ui.hbox(ui.label("Preset"), self.presets, load)
        if eq.can_save:
            row.pack_start(ui.button("Save current as…", self.save_preset), False, False, 0)
        b.pack_start(row, False, False, 0)
        b.pack_start(ui.label(f"Make presets in {eq.name}{' (or save the current sound here)' if eq.can_save else ''}, then "
                              "switch between them in one click, e.g. one for your headphones, one for movies on the TV.",
                              "dim", "small", wrap=True), False, False, 0)
        self._read_eq(eq, load, with_switch=eq.can_switch)

    def _read_eq(self, eq, load, with_switch=False, again=True):
        """Fill in the presets (and add the on/off switch), which the app has to be asked for."""
        presets = self.presets

        def done(res):
            if presets is not self.presets or eq is not self.eq:
                return  # another app was picked while this one was answering
            if isinstance(res, Exception):
                return self.status(f"Couldn't reach {eq.name}: {res}")
            names, effects = res
            if again and with_switch and not names and effects is None:  # it only just opened, and isn't answering yet
                return GLib.timeout_add(2500, lambda: (presets is self.presets and
                                                       self._read_eq(eq, load, with_switch, False), False)[1])
            presets.remove_all()
            for n in names:
                presets.append(n, n)
            if not names:
                presets.append("", "No presets saved yet")
            presets.set_active(0)
            load.set_sensitive(bool(names))
            if with_switch and effects is not None:
                sw = ui.switch(effects, lambda v: su.background(lambda: eq.set_effects(v)))
                self.fx.pack_start(ui.setting_row("Effects on", sw, "Off = hear the raw sound for comparison."),
                                   False, False, 0)
                self.fx.show_all()
        load.set_sensitive(False)
        su.background(lambda: (eq.presets(), eq.effects_on() if with_switch else None), done)

    def _open_eq(self):
        err = self.eq.open()
        self.status(f"Couldn't open {self.eq.name}: {err}" if err else f"Opening {self.eq.name}…")

    def load_preset(self):
        n, eq = self.presets.get_active_id(), self.eq
        if n:
            su.background(lambda: eq.load(n), lambda err: self.status(f"Couldn't load '{n}': {err}" if err else
                                                                      f"{eq.name} preset '{n}' loaded."))

    def save_preset(self):
        eq = self.eq
        d = Gtk.Dialog(title=f"Save {eq.name} preset", transient_for=self.app.win, modal=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ui.cls(d.add_button("Save", Gtk.ResponseType.OK), "go")
        e = Gtk.Entry(placeholder_text="e.g. Headphone bass, Movie night")
        e.set_activates_default(True)
        d.set_default_response(Gtk.ResponseType.OK)
        d.get_content_area().set_border_width(12)
        d.get_content_area().add(e)
        d.show_all()
        r, name = d.run(), e.get_text().strip()
        d.destroy()
        if r == Gtk.ResponseType.OK and name:
            def done(err):
                self.status(f"Couldn't save '{name}': {err}" if err else f"Saved '{name}'.")
                self._eq_sig = None  # read the presets again
                self.refresh()
            su.background(lambda: eq.save(name), done)
