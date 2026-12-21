"""Watch page: a Wear OS watch (Galaxy Watch, Pixel Watch…) over Wi-Fi debugging. Pair it, manage its files,
screen & battery, apps, faces & tiles, and connections."""
import datetime as dt
import os
import posixpath
import time

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

import adb
import sysutil as su
import ui
import watch as w
from pages.adbpage import AdbPage

TIMEOUTS = [("10000", "10 seconds"), ("15000", "15 seconds"), ("30000", "30 seconds"), ("60000", "1 minute"),
            ("300000", "5 minutes")]
FONTS = [("0.85", "Small"), ("1.0", "Default"), ("1.15", "Large"), ("1.3", "Huge")]
ANIMS = [("0", "Off (snappiest)"), ("0.5", "Fast"), ("1.0", "Normal")]


class WatchPage(AdbPage):
    id = "watch"
    title = "Watch"
    icon = "appointment-soon"
    kind = "watch"
    nice = "watch"
    poll_ms = 6000

    def __init__(self, app):
        super().__init__(app)
        self.build_top("Watch", "Your Wear OS watch over Wi-Fi: files, screen & battery, apps, faces and tiles, "
                                "connections. Nothing needs a cable.")
        self.serial = None
        self.cwd = w.HOME_DIR
        self.entries = []
        self.vals = {}
        self._loading = False
        self._last_auto = 0
        self._connect_card()
        c = self.controls
        self.tabs = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=90)
        self.tabs.set_vhomogeneous(False)
        sw = Gtk.StackSwitcher(stack=self.tabs)
        sw.set_halign(Gtk.Align.START)
        c.pack_start(sw, False, False, 0)
        c.pack_start(self.tabs, False, False, 0)
        self.tabs.add_titled(self._files_tab(), "files", "Files")
        self.tabs.add_titled(self._screen_tab(), "screen", "Screen & battery")
        self.tabs.add_titled(self._apps_tab(), "apps", "Apps")
        self.tabs.add_titled(self._faces_tab(), "faces", "Faces & tiles")
        self.tabs.add_titled(self._conn_tab(), "conn", "Connections")
        self.tabs.connect("notify::visible-child-name", lambda *_: self._tab_shown())

    # ================================================================ connecting
    def _connect_card(self):
        box, b = ui.card("Connect the watch", "One-time setup, about a minute. Both the watch and this PC have to be "
                                              "on the same Wi-Fi.")
        steps = ("1. On the watch: Settings → About watch → Software information → tap <b>Software version</b> "
                 "5 times until it says Developer mode is on.\n"
                 "2. Settings → Developer options → turn on <b>ADB debugging</b> and <b>Wireless debugging</b>.\n"
                 "3. Tap <b>Pair new device</b>. Type the IP address &amp; port and the 6-digit code it shows below.\n"
                 "After that, just keep Wireless debugging on: Tech Station reconnects by itself.")
        b.pack_start(ui.label(steps, wrap=True, markup=True), False, False, 0)
        g = Gtk.Grid(column_spacing=10, row_spacing=8)
        self.pair_addr = Gtk.Entry(placeholder_text="192.168.x.x:port (from 'Pair new device')", width_chars=26)
        self.pair_code = Gtk.Entry(placeholder_text="6-digit code", width_chars=10, max_length=6)
        self.pair_code.connect("activate", lambda *_: self.do_pair())
        g.attach(ui.label("Pairing address", "dim"), 0, 0, 1, 1)
        g.attach(self.pair_addr, 1, 0, 1, 1)
        g.attach(self.pair_code, 2, 0, 1, 1)
        g.attach(ui.button("Pair", self.do_pair, "go"), 3, 0, 1, 1)
        g.attach(ui.button("Find it", self.find_pairing, tip="Looks for the watch's pairing screen on the network"),
                 4, 0, 1, 1)
        self.conn_addr = Gtk.Entry(placeholder_text="IP address & port (Wireless debugging screen)", width_chars=26)
        g.attach(ui.label("Already paired", "dim"), 0, 1, 1, 1)
        g.attach(self.conn_addr, 1, 1, 1, 1)
        g.attach(ui.button("Connect", lambda: self.do_connect(self.conn_addr.get_text().strip() or None)), 3, 1, 1, 1)
        b.pack_start(g, False, False, 0)
        b.pack_start(ui.hbox(ui.label("On public Wi-Fi (hotels, dorms, cafés) the watch and PC usually can't see each "
                                      "other. Put the watch on your own hotspot instead.", "dim", "small", wrap=True),
                             ui.button("Hotspot", lambda: self.app.open_hotspot()), expand_first=True),
                     False, False, 0)
        self.connect_box = box
        self.body.pack_start(box, False, False, 0)
        self.body.reorder_child(box, 3)

    def find_pairing(self):
        self.status("Looking for the watch's pairing screen…")

        def done(res):
            if isinstance(res, Exception):
                return self.status(f"Couldn't look: {res}")
            pairs = [hp for _n, k, hp in res if k == "pairing"]
            if pairs:
                self.pair_addr.set_text(pairs[0])
                self.pair_code.grab_focus()
                self.status("Found it. Type the 6-digit code from the watch.")
            else:
                self.status("Not found on the network. Type the address from the watch's screen instead.")
        su.background(w.mdns_services, done)

    def do_pair(self):
        addr, code = self.pair_addr.get_text().strip(), self.pair_code.get_text().strip()
        self.status("Pairing…")

        def work():
            ok, msg = w.pair(addr, code)
            if not ok:
                return ok, msg
            time.sleep(1.5)
            return w.connect()

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self.status(msg)
            if ok:
                self.pair_code.set_text("")
                self.refresh()
        su.background(work, done)

    def do_connect(self, hp=None):
        self.status("Connecting to the watch…")
        su.background(lambda: w.connect(hp), lambda r: (self.status(r[1] if isinstance(r, tuple) else str(r)),
                                                         self.refresh()))

    # ================================================================ polling
    def refresh(self):
        def work():
            d = adb.find("watch")
            if not d and time.time() - self._last_auto > 30 and su.conf_get("watch_last"):
                self._last_auto = time.time()
                w.connect()  # quietly reconnect if Wireless debugging is on
                d = adb.find("watch")
            return d, adb.pending()
        su.background(work, self._got)

    def _got(self, res):
        super()._got(res)
        if isinstance(res, Exception):
            return
        d = res[0]
        self.connect_box.set_visible(not d)
        if d and d["serial"] != self.serial:
            self.serial = d["serial"]
            self._tab_shown(force=True)
        elif not d:
            self.serial = None
            self.state.set_text("No watch connected. Set it up below (once), or turn on Wireless debugging on the "
                                "watch if you already did.")

    def read_info(self, d):
        return w.info(d["serial"])

    def os_text(self, info):
        return " · ".join(x for x in (info.get("wear"), info.get("oneui")) if x)

    def extra_info(self, info):
        b = info["bat"]
        t = [f"{b['level']}%" if b.get("level") else "–", "charging" if b["charging"] else "on battery"]
        if b.get("temp"):
            t.append(f"{b['temp']:.0f}°C")
        if info.get("health"):
            t.append(f"health {info['health']}")
        self.bat_lbl.set_text(" · ".join(t))
        sk = info.get("skew")
        if sk is not None:
            self.clock_lbl.set_text("Watch clock matches this PC." if abs(sk) < 3 else
                                    f"Watch clock is {abs(sk)} s {'ahead' if sk > 0 else 'behind'} this PC.")

    def _tab_shown(self, force=False):
        if not self.serial:
            return
        name = self.tabs.get_visible_child_name()
        if name == "files" and (force or not self.entries):
            self.load_dir(self.cwd)
        elif name in ("screen", "conn"):
            self.load_settings()
        elif name == "apps" and (force or not self.apps_loaded):
            self.load_apps()
        elif name == "faces" and (force or not self.faces_loaded):
            self.load_faces()

    def _act(self, work, after=None, say=True):
        s = self.serial
        if not s:
            return self.status("Connect the watch first.")

        def done(res):
            if isinstance(res, Exception):
                self.status(f"Didn't work: {res}")
            elif say and isinstance(res, tuple) and len(res) == 2 and isinstance(res[1], str) and res[1]:
                self.status(res[1])
            if after:
                after(res)
        su.background(lambda: work(s), done)

    # ================================================================ files
    def _files_tab(self):
        box, b = ui.card()
        places = Gtk.Box(spacing=6)
        for name, path in w.PLACES:
            places.pack_start(ui.button(name, lambda p=path: self.load_dir(p)), False, False, 0)
        b.pack_start(places, False, False, 0)
        nav = Gtk.Box(spacing=8)
        nav.pack_start(ui.button("↑ Up", self.go_up), False, False, 0)
        self.path_lbl = ui.label(w.HOME_DIR, "b", "mono")
        nav.pack_start(self.path_lbl, True, True, 0)
        self.free_lbl = ui.label("", "dim", "small")
        nav.pack_end(self.free_lbl, False, False, 0)
        b.pack_start(nav, False, False, 0)

        self.store = Gtk.ListStore(str, str, str, str, bool)  # icon, name, size, date, is_dir
        tv = Gtk.TreeView(model=self.store, headers_visible=True)
        tv.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        col = Gtk.TreeViewColumn("Name")
        ic, tx = Gtk.CellRendererPixbuf(), Gtk.CellRendererText(ellipsize=3)
        col.pack_start(ic, False)
        col.pack_start(tx, True)
        col.add_attribute(ic, "icon-name", 0)
        col.add_attribute(tx, "text", 1)
        col.set_expand(True)
        tv.append_column(col)
        for i, t in ((2, "Size"), (3, "Changed")):
            tv.append_column(Gtk.TreeViewColumn(t, Gtk.CellRendererText(xalign=1 if i == 2 else 0), text=i))
        tv.connect("row-activated", self._row_open)
        # drag files in from the file manager
        tv.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        tv.drag_dest_add_uri_targets()
        tv.connect("drag-data-received", self._dropped)
        self.tv = tv
        sc = Gtk.ScrolledWindow(min_content_height=330)
        sc.add(tv)
        b.pack_start(sc, False, False, 0)

        acts = Gtk.Box(spacing=8)
        for text, fn, cl in (("Upload files…", self.upload, "go"), ("Download", self.download, ""),
                             ("New folder…", self.new_folder, ""), ("Rename…", self.rename, ""),
                             ("Delete…", self.delete, "danger"), ("Refresh", lambda: self.load_dir(self.cwd), "")):
            acts.pack_start(ui.button(text, fn, cl) if cl else ui.button(text, fn), False, False, 0)
        acts.pack_end(ui.button("Open downloads", lambda: (os.makedirs(w.PULLS, exist_ok=True),
                                                            su.run(["xdg-open", w.PULLS], timeout=3))), False, False, 0)
        b.pack_start(acts, False, False, 0)
        b.pack_start(ui.label("Drag files from your file manager onto the list to upload. Music goes in Music "
                              "(Samsung Music on the watch picks it up), ringtones in Ringtones, photos in Pictures. "
                              "Downloads land in Downloads/Watch.", "dim", "small", wrap=True), False, False, 0)
        return box

    def load_dir(self, path):
        if not self.serial:
            return

        def done(res):
            if isinstance(res, Exception):
                return self.status(str(res))
            self.cwd = path
            self.entries = res
            self.path_lbl.set_text(path)
            self.store.clear()
            for e in res:
                icon = "folder" if e["dir"] else _icon_for(e["name"])
                date = dt.datetime.fromtimestamp(e["mtime"]).strftime("%Y-%m-%d %H:%M") if e["mtime"] else ""
                self.store.append([icon, e["name"], "" if e["dir"] else su.human(e["size"]), date, e["dir"]])
            if not res:
                self.status(f"{path} is empty.")
        s = self.serial
        su.background(lambda: w.listdir(s, path), done)
        su.background(lambda: adb.storage(s), lambda st: isinstance(st, tuple) and self.free_lbl.set_text(
            f"{su.human(st[2])} free of {su.human(st[0])}"))

    def go_up(self):
        if self.cwd.rstrip("/") not in ("", w.HOME_DIR):
            self.load_dir(posixpath.dirname(self.cwd.rstrip("/")) or "/")

    def _row_open(self, tv, path, _col):
        row = self.store[path]
        target = posixpath.join(self.cwd, row[1])
        if row[4]:
            self.load_dir(target)
        else:
            self._pull([target], open_after=True)

    def _selected(self):
        model, paths = self.tv.get_selection().get_selected_rows()
        return [posixpath.join(self.cwd, model[p][1]) for p in paths]

    def upload(self):
        files = self.pick_files(f"Upload to {self.cwd} on the watch")
        if files:
            self._push(files)

    def _dropped(self, _w, _ctx, _x, _y, data, _info, _t):
        files = [GLib.filename_from_uri(u)[0] for u in data.get_uris() if u.startswith("file://")]
        files = [f for f in files if os.path.exists(f)]
        if files:
            self._push(files)

    def _push(self, files):
        total = sum(os.path.getsize(f) for f in files if os.path.isfile(f))
        self.status(f"Uploading {len(files)} item(s), {su.human(total)}… (Wi-Fi to a watch is slow, ~1–3 MB/s)")
        dest = self.cwd

        def after(res):
            if isinstance(res, tuple):
                ok, failed = res
                self.status(f"Uploaded {ok} item(s)." + (f" Failed: {', '.join(failed)}" if failed else ""))
            self.load_dir(dest)
        self._act(lambda s: w.upload(s, files, dest), after, say=False)

    def download(self):
        sel = self._selected()
        if not sel:
            return self.status("Pick something in the list first (Ctrl-click for several).")
        self._pull(sel)

    def _pull(self, paths, open_after=False):
        self.status(f"Downloading {len(paths)} item(s)…")

        def after(n):
            if isinstance(n, int):
                self.status(f"Downloaded {n} item(s) to Downloads/Watch.")
                if open_after and n:
                    su.run(["xdg-open", os.path.join(w.PULLS, posixpath.basename(paths[0]))], timeout=3)
        self._act(lambda s: w.download(s, paths, w.PULLS), after, say=False)

    def _ask(self, title, text, initial=""):
        dlg = Gtk.Dialog(title=title, transient_for=self.app.win, modal=True)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "OK", Gtk.ResponseType.OK)
        dlg.set_default_response(Gtk.ResponseType.OK)
        a = dlg.get_content_area()
        a.set_border_width(14)
        a.set_spacing(8)
        a.add(ui.label(text))
        e = Gtk.Entry(text=initial, activates_default=True)
        a.add(e)
        dlg.show_all()
        r = dlg.run()
        val = e.get_text().strip()
        dlg.destroy()
        return val if r == Gtk.ResponseType.OK else None

    def new_folder(self):
        name = self._ask("New folder", f"New folder in {self.cwd}:")
        if name:
            self._act(lambda s: w.mkdir(s, self.cwd, name), lambda _r: self.load_dir(self.cwd))

    def rename(self):
        sel = self._selected()
        if len(sel) != 1:
            return self.status("Pick one thing to rename.")
        new = self._ask("Rename", f"New name for {posixpath.basename(sel[0])}:", posixpath.basename(sel[0]))
        if new and new != posixpath.basename(sel[0]):
            self._act(lambda s: w.rename(s, sel[0], new), lambda _r: self.load_dir(self.cwd))

    def delete(self):
        sel = self._selected()
        if not sel:
            return self.status("Pick something in the list first.")
        names = ", ".join(posixpath.basename(p) for p in sel[:5]) + ("…" if len(sel) > 5 else "")
        dlg = Gtk.MessageDialog(transient_for=self.app.win, modal=True, message_type=Gtk.MessageType.WARNING,
                                buttons=Gtk.ButtonsType.NONE, text=f"Delete {len(sel)} item(s) from the watch?")
        dlg.format_secondary_text(f"{names}\n\nThe watch has no trash: this can't be undone.")
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Delete", Gtk.ResponseType.OK)
        r = dlg.run()
        dlg.destroy()
        if r == Gtk.ResponseType.OK:
            self._act(lambda s: w.delete(s, sel), lambda _r: self.load_dir(self.cwd))

    # ================================================================ screen & battery
    def _screen_tab(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        c, b = ui.card("Battery")
        self.bat_lbl = ui.label("–", "h")
        b.pack_start(self.bat_lbl, False, False, 0)
        self.w_saver = ui.switch(False, lambda v: self._set("saver", "1" if v else "0"))
        b.pack_start(self._row("saver", "Power saving", self.w_saver, "Dims the screen, slows background stuff, "
                                                                       "turns off always-on display."), False, False, 0)
        self.w_stay = ui.switch(False, lambda v: self._set("stay_on", "7" if v else "0"))
        b.pack_start(self._row("stay_on", "Stay awake on the charger", self.w_stay,
                               "Handy while you're moving files or testing an app."), False, False, 0)
        box.pack_start(c, False, False, 0)

        c, b = ui.card("Screen")
        self.w_bright = ui.slider(128, 1, 255, 1, lambda v: self._set("brightness", str(int(v))), on_release=True)
        b.pack_start(self._row("brightness", "Brightness", self.w_bright), False, False, 0)
        self.w_auto = ui.switch(False, lambda v: self._set("auto_bright", "1" if v else "0"))
        b.pack_start(self._row("auto_bright", "Auto brightness", self.w_auto), False, False, 0)
        self.w_timeout = ui.combo(TIMEOUTS, None, lambda v: self._set("timeout", v))
        b.pack_start(self._row("timeout", "Screen turns off after", self.w_timeout), False, False, 0)
        self.w_aod = ui.switch(False, self._set_aod)
        b.pack_start(self._row("aod", "Always-on display", self.w_aod), False, False, 0)
        self.w_tilt = ui.switch(False, lambda v: self._set("tilt", "1" if v else "0"))
        b.pack_start(self._row("tilt", "Raise wrist to wake", self.w_tilt), False, False, 0)
        self.w_theater = ui.switch(False, lambda v: self._set("theater", "1" if v else "0"))
        b.pack_start(self._row("theater", "Theater mode", self.w_theater, "Screen stays off until you press a "
                                                                          "button. Good for the movies."), False, False, 0)
        self.w_font = ui.combo(FONTS, None, lambda v: self._set("font", v))
        b.pack_start(self._row("font", "Text size", self.w_font), False, False, 0)
        self.w_anim = ui.combo(ANIMS, None, lambda v: self._set("anim", v))
        b.pack_start(self._row("anim", "Animations", self.w_anim, "Off makes the watch feel a lot quicker."),
                     False, False, 0)
        self.clock_lbl = ui.label("", "dim", "small")
        b.pack_start(ui.hbox(ui.button("Display settings on the watch",
                                       lambda: self._act(lambda s: w.open_on_watch(s, "android.settings.DISPLAY_SETTINGS"),
                                                         say=False)),
                             ui.button("Reload", self.load_settings)), False, False, 0)
        b.pack_start(ui.label("Settings the watch keeps in a place Tech Station can't reach are hidden; use the button "
                              "above for those.", "dim", "small", wrap=True), False, False, 0)
        box.pack_start(c, False, False, 0)
        return box

    def _row(self, key, title, widget, hint=None):
        r = ui.setting_row(title, widget, hint)
        r.key = key
        self.rows = getattr(self, "rows", {})
        self.rows.setdefault(key, []).append(r)
        return r

    def load_settings(self):
        def done(v):
            if isinstance(v, Exception) or not isinstance(v, dict):
                return
            self.vals = v
            self._loading = True
            try:
                aod = next((v[k] for k in ("aod_samsung", "aod_ambient", "aod_doze") if v.get(k) is not None), None)
                show = {"aod": aod is not None}
                for key in ("saver", "stay_on", "brightness", "auto_bright", "timeout", "tilt", "theater", "font",
                            "anim", "wifi", "bt", "airplane", "location", "auto_time", "auto_zone", "nfc"):
                    show[key] = v.get(key) is not None
                for key, rows in self.rows.items():
                    for r in rows:
                        r.set_visible(show.get(key, True))
                if v.get("brightness"):
                    self.w_bright.set_value(int(v["brightness"]))
                for k, sw in (("saver", self.w_saver), ("auto_bright", self.w_auto), ("tilt", self.w_tilt),
                              ("theater", self.w_theater)):
                    sw.set_active(v.get(k) == "1")
                self.w_stay.set_active((v.get("stay_on") or "0") != "0")
                self.w_aod.set_active(aod not in (None, "0"))
                _pick(self.w_timeout, v.get("timeout"), TIMEOUTS)
                _pick(self.w_font, v.get("font"), FONTS)
                _pick(self.w_anim, v.get("anim"), ANIMS)
                for k, sw in self.radios.items():
                    if k == "location":
                        sw.set_active((v.get("location") or "0") != "0")
                    else:
                        sw.set_active(v.get(k) == "1")
                self.w_autotime.set_active(v.get("auto_time") == "1")
                self.w_autozone.set_active(v.get("auto_zone") == "1")
                self.ssid_lbl.set_text(f"On Wi-Fi: {v['ssid']}" if v.get("ssid") else "Not on Wi-Fi")
            finally:
                self._loading = False
        s = self.serial
        if s:
            su.background(lambda: w.read_settings(s), done)

    def _set(self, name, value):
        if self._loading:
            return
        self._act(lambda s: w.put(s, name, value),
                  lambda r: self.status("Didn't stick: " + r[1]) if isinstance(r, tuple) and not r[0] else None,
                  say=False)

    def _set_aod(self, on):
        if self._loading:
            return
        for k in ("aod_samsung", "aod_ambient", "aod_doze"):
            if self.vals.get(k) is not None:
                return self._set(k, "1" if on else "0")

    # ================================================================ apps
    def _apps_tab(self):
        self.apps_loaded = False
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        c, b = ui.card("Install")
        b.pack_start(ui.hbox(ui.button("Install APK…", self.install_apk, "go"),
                             ui.label("Wear OS apps and watch faces (APK). Takes a while over Wi-Fi.", "dim", "small")),
                     False, False, 0)
        box.pack_start(c, False, False, 0)

        c, b = ui.card("Apps on the watch", "Turning an app off uses 'disable for user 0': it stops running and "
                                            "disappears, and Turn on brings it straight back. Core parts of the "
                                            "watch are locked.")
        top = Gtk.Box(spacing=8)
        self.app_search = Gtk.SearchEntry(placeholder_text="Search apps", hexpand=True)
        self.app_search.connect("search-changed", lambda *_: self._fill_apps())
        self.app_filter = ui.combo([("user", "Apps you installed"), ("samsung", "Samsung"), ("google", "Google"),
                                    ("off", "Turned off"), ("all", "Everything")], "samsung", lambda _v: self._fill_apps())
        top.pack_start(self.app_search, True, True, 0)
        top.pack_start(self.app_filter, False, False, 0)
        top.pack_start(ui.button("Reload", self.load_apps), False, False, 0)
        b.pack_start(top, False, False, 0)
        self.came_back = ui.label("", "warnc", wrap=True)
        self.reapply = ui.button("Turn them off again", self.reapply_list, "go")
        b.pack_start(ui.hideable(ui.hbox(self.came_back, self.reapply, expand_first=True)), False, False, 0)
        self.came_box = self.came_back.get_parent()
        self.app_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sc = Gtk.ScrolledWindow(min_content_height=360)
        sc.add(self.app_list)
        b.pack_start(sc, False, False, 0)
        box.pack_start(c, False, False, 0)
        self.apps = (set(), set(), set())
        return box

    def load_apps(self):
        def done(res):
            if isinstance(res, Exception):
                return self.status(f"Couldn't list apps: {res}")
            self.apps = res
            self.apps_loaded = True
            self._fill_apps()
        s = self.serial
        if s:
            su.background(lambda: w.app_lists(s), done)

    def _fill_apps(self):
        every, user, disabled = self.apps
        for ch in self.app_list.get_children():
            self.app_list.remove(ch)
        mine = set(w.load_list())
        back = sorted(p for p in mine if p in every and p not in disabled)
        self.came_back.set_text(f"{len(back)} app(s) you turned off are back on (an update did that): "
                                + ", ".join(back[:4]) + ("…" if len(back) > 4 else ""))
        self.came_box.set_visible(bool(back))
        f = self.app_filter.get_active_id()
        qtxt = self.app_search.get_text().strip().lower()
        pick = {"user": user, "off": disabled, "all": every,
                "samsung": {p for p in every if "samsung" in p or p.startswith("com.sec.")},
                "google": {p for p in every if p.startswith(("com.google.", "com.android."))}}[f]
        shown = sorted((p for p in pick if qtxt in p.lower() or qtxt in w.nice_name(p).lower()),
                       key=lambda p: w.nice_name(p).lower())
        for p in shown[:200]:
            off = p in disabled
            row = Gtk.Box(spacing=8)
            tag = "installed by you" if p in user else "built in"
            row.pack_start(ui.vbox(ui.label(w.nice_name(p), "b" if not off else "dim"),
                                   ui.label(f"{p} · {tag}" + (" · off" if off else ""), "dim", "small"), gap=0),
                           True, True, 0)
            if off:
                row.pack_start(ui.button("Turn on", lambda p=p: self.toggle_app(p, True), "go"), False, False, 0)
            elif w.CORE.search(p) and p not in user:
                row.pack_start(ui.label("core · locked", "dim", "small"), False, False, 0)
            else:
                row.pack_start(ui.button("Open", lambda p=p: self._act(
                    lambda s: adb.sh(s, "monkey", "-p", p, "-c", "android.intent.category.LAUNCHER", "1"),
                    say=False)), False, False, 0)
                row.pack_start(ui.button("Turn off", lambda p=p: self.toggle_app(p, False)), False, False, 0)
            if p in user:
                row.pack_start(ui.button("Uninstall", lambda p=p: self.uninstall_app(p), "danger"), False, False, 0)
            self.app_list.pack_start(row, False, False, 0)
        if len(shown) > 200:
            self.app_list.pack_start(ui.label(f"…and {len(shown) - 200} more. Search to narrow it down.", "dim"),
                                     False, False, 0)
        if not shown:
            self.app_list.pack_start(ui.label("Nothing here.", "dim"), False, False, 0)
        self.app_list.show_all()

    def toggle_app(self, pkg, on):
        def after(r):
            if isinstance(r, tuple) and r[0]:
                lst = set(w.load_list())
                (lst.discard(pkg) if on else lst.add(pkg))
                w.save_list(lst)
                self.status(f"{pkg} turned {'on' if on else 'off'}.")
            elif isinstance(r, tuple):
                self.status(r[1])
            self.load_apps()
        self._act(lambda s: w.set_enabled(s, pkg, on), after, say=False)

    def uninstall_app(self, pkg):
        dlg = Gtk.MessageDialog(transient_for=self.app.win, modal=True, message_type=Gtk.MessageType.QUESTION,
                                buttons=Gtk.ButtonsType.OK_CANCEL, text=f"Uninstall {pkg} from the watch?")
        r = dlg.run()
        dlg.destroy()
        if r == Gtk.ResponseType.OK:
            self._act(lambda s: w.uninstall(s, pkg), lambda _r: self.load_apps())

    def reapply_list(self):
        every, _u, disabled = self.apps
        todo = [p for p in w.load_list() if p in every and p not in disabled]

        def work(s):
            return sum(w.set_enabled(s, p, False)[0] for p in todo)
        self._act(work, lambda n: (self.status(f"Turned {n} app(s) off again."), self.load_apps()), say=False)

    # ================================================================ faces & tiles
    def _faces_tab(self):
        self.faces_loaded = False
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        c, b = ui.card("Look at the watch")
        self.shot = Gtk.Image()
        row = Gtk.Box(spacing=16)
        row.pack_start(self.shot, False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        col.pack_start(ui.button("Screenshot", self.screenshot, "go"), False, False, 0)
        col.pack_start(ui.button("Mirror on this PC", lambda: self._act(
            lambda s: adb.mirror(s, "Watch", ["--window-width", "450", "--window-height", "450"]))), False, False, 0)
        col.pack_start(ui.button("Screenshots folder", lambda: (os.makedirs(w.SHOTS, exist_ok=True),
                                                                su.run(["xdg-open", w.SHOTS], timeout=3))),
                       False, False, 0)
        col.pack_start(ui.label("Mirroring lets you tap the watch with the mouse.", "dim", "small", wrap=True),
                       False, False, 0)
        row.pack_start(col, False, False, 0)
        b.pack_start(row, False, False, 0)
        box.pack_start(c, False, False, 0)

        c, b = ui.card("Watch faces", "Install a face's APK from the Apps tab. 'Use it' asks Wear OS to switch; if "
                                      "Samsung's watch ignores it, long-press the face on the watch to pick it.")
        self.face_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        b.pack_start(self.face_list, False, False, 0)
        box.pack_start(c, False, False, 0)

        c, b = ui.card("Tiles", "Tiles your apps offer. 'Add' puts one at the front of the carousel (a Wear OS "
                                "developer hook: it may not work on every watch; if not, swipe to the end of the "
                                "tiles on the watch and tap +).")
        self.tile_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        b.pack_start(self.tile_list, False, False, 0)
        b.pack_start(ui.button("Reload", self.load_faces), False, False, 0)
        box.pack_start(c, False, False, 0)
        return box

    def screenshot(self):
        def after(path):
            if not path:
                return self.status("Screenshot didn't work (is the watch screen on?).")
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 220, 220, True)
                self.shot.set_from_pixbuf(pb)
            except GLib.Error:
                pass
            self.status(f"Saved {os.path.basename(path)} in Pictures/Watch.")
        self._act(w.screenshot, after, say=False)

    def load_faces(self):
        def done(res):
            if isinstance(res, Exception):
                return
            faces, tiles = res
            self.faces_loaded = True
            for box, items, fn, word in ((self.face_list, faces, self.use_face, "Use it"),
                                         (self.tile_list, [(t, t) for t in tiles], self.add_tile, "Add")):
                for ch in box.get_children():
                    box.remove(ch)
                for comp, pkg in items:
                    nice = w.nice_name(pkg).replace("Watch face: ", "")
                    box.pack_start(ui.hbox(ui.vbox(ui.label(nice, "b"), ui.label(pkg, "dim", "small"), gap=0),
                                           ui.button(word, lambda c=comp: fn(c)), expand_first=True), False, False, 0)
                if not items:
                    box.pack_start(ui.label("None found.", "dim"), False, False, 0)
                box.show_all()
        s = self.serial
        if s:
            su.background(lambda: (w.faces(s), w.tiles(s)), done)

    def use_face(self, comp):
        self._act(lambda s: w.set_face(s, comp), lambda _r: self.status(
            "Asked the watch to switch faces. If it didn't change, long-press the face on the watch."), say=False)

    def add_tile(self, comp):
        self._act(lambda s: w.add_tile(s, comp), lambda _r: self.status(
            "Asked the watch to add that tile. If it's not there, add it on the watch (end of the tiles → +)."),
            say=False)

    # ================================================================ connections
    def _conn_tab(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        c, b = ui.card("Radios")
        self.ssid_lbl = ui.label("", "dim")
        b.pack_start(self.ssid_lbl, False, False, 0)
        self.radios = {}
        for key, title, hint in (("wifi", "Wi-Fi", "Tech Station talks to the watch over Wi-Fi, so it won't switch this "
                                                    "off while connected that way."),
                                 ("bt", "Bluetooth", "Off disconnects the watch from your phone and earbuds."),
                                 ("nfc", "NFC", "Samsung Wallet / tap to pay."),
                                 ("location", "Location", "GPS for workouts and weather."),
                                 ("airplane", "Airplane mode", "Not from here: it would cut this connection.")):
            sw = ui.switch(False, lambda v, k=key: self._radio(k, v))
            if key == "airplane":
                sw.set_sensitive(False)
            self.radios[key] = sw
            b.pack_start(self._row(key, title, sw, hint), False, False, 0)
        b.pack_start(ui.hbox(ui.button("Connection settings on the watch", lambda: self._act(
            lambda s: w.open_on_watch(s, "android.settings.WIRELESS_SETTINGS"), say=False)),
            ui.button("Reload", self.load_settings)), False, False, 0)
        box.pack_start(c, False, False, 0)

        c, b = ui.card("Time")
        self.w_autotime = ui.switch(False, lambda v: self._set("auto_time", "1" if v else "0"))
        b.pack_start(self._row("auto_time", "Set time automatically", self.w_autotime), False, False, 0)
        self.w_autozone = ui.switch(False, lambda v: self._set("auto_zone", "1" if v else "0"))
        b.pack_start(self._row("auto_zone", "Set time zone automatically", self.w_autozone), False, False, 0)
        b.pack_start(self.clock_lbl, False, False, 0)
        box.pack_start(c, False, False, 0)

        c, b = ui.card("This connection")
        b.pack_start(ui.hbox(ui.button("Disconnect", lambda: self._act(w.disconnect, lambda _r: self.refresh(),
                                                                        say=False)),
                             ui.button("Forget this watch", self.forget)), False, False, 0)
        b.pack_start(ui.label("Turn Wireless debugging off on the watch when you're done for the day: it saves "
                              "battery and nobody else on the network can try pairing.", "dim", "small", wrap=True),
                     False, False, 0)
        box.pack_start(c, False, False, 0)
        return box

    def _radio(self, key, on):
        if self._loading:
            return
        if key == "wifi" and not on and self.dev and self.dev.get("wifi"):
            self._loading = True
            self.radios["wifi"].set_active(True)
            self._loading = False
            return self.status("Not switching Wi-Fi off: that's how Tech Station is talking to the watch.")
        self._act(lambda s: w.radio(s, key, on), lambda _r: GLib.timeout_add(1500, lambda: (self.load_settings(),
                                                                                            False)[1]), say=False)

    def forget(self):
        su.conf_set("watch_last", None)
        if self.serial:
            w.disconnect(self.serial)
        self.status("Forgot the watch. To fully unpair, on the watch: Developer options → Wireless debugging → "
                    "remove this PC.")
        self.refresh()


def _pick(combo, value, options):
    if value is None:
        return
    try:
        v = float(value)
    except ValueError:
        return
    best = min(options, key=lambda o: abs(float(o[0]) - v))[0]
    combo.set_active_id(best)


def _icon_for(name):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in ("mp3", "m4a", "aac", "flac", "ogg", "opus", "wav"):
        return "audio-x-generic"
    if ext in ("jpg", "jpeg", "png", "gif", "webp", "heic"):
        return "image-x-generic"
    if ext in ("mp4", "mkv", "webm", "3gp"):
        return "video-x-generic"
    if ext == "apk":
        return "application-x-addon"
    return "text-x-generic"
