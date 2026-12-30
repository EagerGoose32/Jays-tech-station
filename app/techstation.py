#!/usr/bin/python3
"""Jay's Tech Station: one place for your Linux PC's hardware.

  jays-tech-station                 open the window
  jays-tech-station --tray          start in the tray (used at login)
  jays-tech-station --page mouse    open on a page (home, ask, health, drives, repairkit, network, bluetooth,
                           audio, display, graphics, power, mouse, keyboard, controller, keys,
                           phone, watch, quest, wardrive, capture, backups, boot, safety,
                           channels, androiddev, devlogs, devapp, devtools,
                           jobs, customers, repairkit, transfer, netwatch, sniffer, pentest, crypto, toolbox, wallet)
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

try:
    gi.require_version("XApp", "1.0")
    from gi.repository import XApp  # Mint's tray icons
except (ValueError, ImportError):
    XApp = None

import sysutil as su  # noqa: E402
import claudecode  # noqa: E402
import ui  # noqa: E402
import glide  # noqa: E402
import homeinfo  # noqa: E402
import longterm  # noqa: E402
import plainwords  # noqa: E402
import padnav  # noqa: E402
import shelf  # noqa: E402
import space  # noqa: E402
import tv  # noqa: E402
import updates  # noqa: E402
import vitals  # noqa: E402
import weather  # noqa: E402

VERSION = "3.90.0"
APP_ID = "io.github.eagergoose32.JaysTechStation"
import layout  # noqa: E402

FOOT = 7  # seconds that what we say stays at the bottom of a full screen
ORDER = [pid for g in layout.DEFAULT for pid in g["pages"]] + sorted(layout.OFF_SIDEBAR)  # the default order


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Jay's Tech Station")
        self.app = app
        self._full_css = None
        self.set_default_size(1180, 820)
        self.set_icon_name("applications-system")
        ui.repaint_when_still(self)
        import platform
        bar = Gtk.HeaderBar(show_close_button=True, title="Jay's Tech Station", subtitle=platform.node())
        # Cinnamon's own minimize/maximize/close layout, whatever it's set to
        settings = Gtk.Settings.get_default()
        deco = settings.get_property("gtk-decoration-layout") if settings else None
        if not deco or ":" not in deco or "maximize" not in deco:
            bar.set_decoration_layout("menu:minimize,maximize,close")
        gear = Gtk.Button.new_from_icon_name("emblem-system-symbolic", Gtk.IconSize.BUTTON)
        self.gear, self._before = ui.cls(gear, "gear"), None  # (the page you were on when you went to Settings)
        gear.connect("clicked", lambda *_: self.toggle_settings())
        bar.pack_end(gear)
        self.full_btn = Gtk.Button.new_from_icon_name("view-fullscreen-symbolic", Gtk.IconSize.BUTTON)
        self.full_btn.connect("clicked", lambda *_: self.toggle_full())
        bar.pack_end(self.full_btn)
        self.rooms, rooms = {}, ui.cls(Gtk.Box(valign=Gtk.Align.CENTER), "linked", "rooms")
        for i, (pid, name) in enumerate(zip(layout.ROOMS, ("Home", "Media", "TV", "Lab", "Ask")), 1):
            b = self.rooms[pid] = ui.hideable(ui.button(name, lambda pid=pid: self.show_page(pid), tip=f"{name} (Ctrl+{i})"))
            rooms.pack_start(b, False, False, 0)
        self.show_rooms()
        bar.pack_start(rooms)
        self.list_btn = ui.hideable(Gtk.Button.new_from_icon_name("view-list-symbolic", Gtk.IconSize.BUTTON))
        self.list_btn.set_tooltip_text("Show or hide the list of pages")
        self.list_btn.connect("clicked", lambda *_: self.show_list(not su.conf_get("side_shown", True)))
        bar.pack_start(self.list_btn)
        self.upd_btn = ui.hideable(ui.button("Update", lambda: app.open_page("settings:about"), "go", tip="See what's new"))
        bar.pack_start(self.upd_btn)
        self.pin_btn = ui.hideable(ui.button("☆ Pin", self._pin_here, tip="Keep this page at the top of Home"))
        bar.pack_end(self.pin_btn)
        self.set_titlebar(bar)
        bar.show_all()  # a custom titlebar replaces the desktop's, so it must be shown or there's none
        # GTK hides the title bar on a full screen, and the tabs and the search box with it. So then they move into this one
        self.bar, self.full, self._back, self._tick = bar, False, False, 0
        self.full_bar = ui.hideable(Gtk.HeaderBar(show_close_button=False))
        self.now = ui.hideable(ui.label("", "now"))  # the desktop's own clock is behind us
        self.in_bar = [("start", rooms), ("start", self.list_btn), ("start", self.upd_btn), ("end", self.now), ("end", gear),
                       ("end", self.full_btn), ("end", self.pin_btn)]
        self.connect("window-state-event", self._state)
        self._was = None  # the window's own size, for when it gets back from a full screen
        self.connect("size-allocate", self._sized)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=100)
        self.side = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.side.connect("row-activated", self._side_activated)
        nav = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        nav.add(self.side)
        ui.cls(self.side, "th-side")
        # Settings isn't in a category, so it has a place of its own under them. That one doesn't scroll away
        self.side_set = ui.cls(Gtk.Button(), "side-set")
        self.side_set.add(ui.hbox(ui.Icon("settings", 17), ui.label("Settings"), gap=11))
        self.side_set.connect("clicked", lambda *_: self.show_page("settings"))
        ui.describe(self.side_set, "Settings", "Tech Station's own")
        ours = ui.cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "th-side")
        ours.pack_start(nav, True, True, 0)
        ours.pack_start(self.side_set, False, False, 0)
        self.side_box = Gtk.Stack()  # or the list a page brings itself (own_list), like the sections of Settings
        self.side_box.set_size_request(ui.SIDE, -1)
        self.side_box.add_named(ours, "pages")
        # search: in the title bar, so it's there on every page. The results take over the window while you type
        self.find = Gtk.SearchEntry(placeholder_text="Search, or say what's wrong (Ctrl+K)", width_chars=38)
        self.find.connect("search-changed", self._find_changed)
        self.find.connect("activate", self._find_go_first)
        self.find.connect("stop-search", lambda *_: self.find.set_text(""))
        self.find.connect("key-press-event", self._find_keys)
        self.find.connect("focus-in-event", lambda *_: self._find_index(force=True) and False)
        bar.set_custom_title(self.find)
        self.find.show()
        self.results = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE)
        self.results.connect("row-activated", lambda _l, r: self._find_open(r))
        ui.cls(self.results, "found")
        res = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        res.add(self.results)
        self._index, self._index_t = [], 0
        self.connect("key-press-event", self._win_keys)
        # The line around a button is for finding your way with the keyboard. GTK shows it from the first key you press, and
        # never takes it away again when you go back to the mouse
        self._mouse = Gtk.GestureMultiPress(widget=self, button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self._mouse.connect("pressed", lambda *_: self.set_focus_visible(False))
        body = Gtk.Box()
        body.pack_start(self.side_box, False, False, 0)
        body.pack_start(self.stack, True, True, 0)
        self.view = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=80)
        self.view.add_named(body, "pages")
        self.view.add_named(res, "results")
        self.view.add_named(self._edit_panel(), "edit")
        self.foot = ui.label("", "foot")
        main = self.main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        main.pack_start(self.full_bar, False, False, 0)
        self.over = Gtk.Overlay()  # on a full screen the bar at the bottom floats, or it would cut off the room
        self.over.add(self.view)
        main.pack_start(self.over, True, True, 0)
        self.pad_hint = ui.hideable(ui.label("", "foot"))  # what the controller's buttons do, while you use one
        self.pad_hint.set_ellipsize(Pango.EllipsizeMode.END)  # (or a long one makes the window wider)
        bottom = Gtk.Box()
        bottom.pack_start(self.foot, True, True, 0)
        bottom.pack_end(self.pad_hint, False, False, 0)
        main.pack_start(bottom, False, False, 0)
        self.bottom, self._quiet = bottom, 0
        self.foot.connect("notify::label", lambda *_: self._foot_said())
        self.whole = Gtk.Overlay()  # the controller's ring glides above all of it
        self.whole.add(main)
        self.glide = glide.Glide(self.whole)
        self.add(self.whole)

        self.pages = {}
        self._toggled = set()  # categories you folded or unfolded by hand, until you go to a page in another one
        for p in app.pages:
            self.pages[p.id] = p
            self.stack.add_titled(p.widget, p.id, p.title)
            self.stack.child_set_property(p.widget, "icon-name", p.icon)
            if hasattr(p, "own_list"):
                self.side_box.add_named(p.own_list, p.id)
        self.dim = getattr(self.pages.get("media"), "dim", None)  # (it's a plain message if that page crashed)
        if self.dim:
            self.dim.attach(self)
        self._build_side()
        self.connect("delete-event", self._close)
        self.whole.show_all()
        self.stack.set_visible_child_name("home")
        self._current = "home"
        self.stack.connect("notify::visible-child-name", self._switched)  # not sooner: it would forget the page you were on last
        self._fit()
        self._say_full()

    # ------------------------------------------------------------ full screen
    def toggle_full(self):
        (self.unfullscreen if self.full else self.fullscreen)()

    def _state(self, _w, ev):
        """Our own button or F11, but the desktop's shortcut gets here too."""
        full = bool(ev.new_window_state & Gdk.WindowState.FULLSCREEN)
        if full != self.full and not (full and self.dim and self.dim.on):  # (with the lights dimmed there's nothing to move)
            self.full, self._back = full, not full
            self._dress()
        return False

    def _dress(self):
        """Move what's in the title bar to where you can see it, and make everything as big as the screen allows."""
        old, new = (self.bar, self.full_bar) if self.full else (self.full_bar, self.bar)
        had = self.get_focus()
        for _side, w in self.in_bar:
            if w.get_parent() is old:
                old.remove(w)
        old.set_custom_title(None)
        for side, w in self.in_bar:
            if w is not self.now:
                (new.pack_start if side == "start" else new.pack_end)(w)
            elif self.full:
                new.pack_end(w)
        new.set_custom_title(self.find)
        self.full_bar.set_visible(self.full)
        self._say_full()
        (self.main if self.full else self.over).remove(self.bottom)
        if self.full:
            self.bottom.set_valign(Gtk.Align.END)
            self.over.add_overlay(self.bottom)
            self.over.set_overlay_pass_through(self.bottom, True)
        else:
            self.bottom.set_valign(Gtk.Align.FILL)
            self.main.pack_start(self.bottom, False, False, 0)
        self.foot.set_halign(Gtk.Align.START if self.full else Gtk.Align.FILL)
        self._foot_said()
        ctx = self.get_style_context()
        (ctx.add_class if self.full else ctx.remove_class)("full")
        if self.full:
            self._clock()
            self._tick = self._tick or GLib.timeout_add_seconds(5, self._clock)
        elif self._tick:
            GLib.source_remove(self._tick)
            self._tick = 0
        self.fit_screen()
        if had is not None and had.get_mapped():
            had.grab_focus()

    def fit_screen(self):
        """As big as it can be on this screen, or the usual size in a window."""
        k, wide = 1.0, 0
        if self.full and self.get_window():
            area = self.get_display().get_monitor_at_window(self.get_window()).get_geometry()
            k, wide = ui.zoom_for(area.width, area.height) if su.conf_get("full_big", True) else 1.0, area.width
        ui.set_zoom(k)
        if wide:
            if self._full_css is None:
                self._full_css = Gtk.CssProvider()
                Gtk.StyleContext.add_provider_for_screen(self.get_screen(), self._full_css, Gtk.STYLE_PROVIDER_PRIORITY_USER)
            self._full_css.load_from_data(ui.full_css(wide))
        self.side_box.set_size_request(ui.px(ui.SIDE), -1)
        self._arrange_rooms()
        GLib.timeout_add(120, self._settle)  # and once more when GTK has measured the new letters

    def _sized(self, *_):
        at = self.get_window()
        if at is None or self.full or at.get_state() & (Gdk.WindowState.FULLSCREEN | Gdk.WindowState.MAXIMIZED):
            return
        area = self.get_display().get_monitor_at_window(at).get_geometry()
        if self.get_size() != (area.width, area.height):  # (or it's on its way to a full screen, and just doesn't say so yet)
            self._was = self._was if self._back else self.get_size()

    def _settle(self):
        self._arrange_rooms()
        nav = getattr(self.app, "nav", None)
        if nav:
            nav.follow()  # the ring too: what it was on may be in the other bar now
        if self._back:  # everything was still big when the window came back, so it came back too wide
            GLib.idle_add(self._as_it_was)
        return False

    def _as_it_was(self, tries=6):
        """Again until it worked: it can't get smaller before every page has heard that things are small again."""
        if self.full:
            return False
        if not self._was or self.is_maximized() or self.get_size() == self._was or not tries:
            self._back = False  # (not sooner: a size in between isn't one you picked)
            return False
        self.resize(*self._was)
        GLib.timeout_add(150, self._as_it_was, tries - 1)
        return False

    def _arrange_rooms(self):
        for pid in layout.ROOMS:
            p = self.pages.get(pid)
            for again in ("_rearrange", "rearrange"):
                if hasattr(p, again):
                    getattr(p, again)()
        return False

    def _foot_said(self):
        """On a full screen, what we say goes away again after a while."""
        if self._quiet:
            GLib.source_remove(self._quiet)
            self._quiet = 0
        self.foot.set_visible(not self.full or bool(self.foot.get_text()))
        if self.full and self.foot.get_text():
            self._quiet = GLib.timeout_add_seconds(FOOT, self._foot_done)

    def _foot_done(self):
        self._quiet = 0
        self.foot.hide()
        return False

    def _clock(self):
        text = time.strftime("%-I:%M %p" if weather.fahrenheit() else "%H:%M")
        if self.now.get_text() != text:
            self.now.set_text(text)
        self.now.set_visible(self.full)
        return True

    def _say_full(self):
        self.full_btn.get_image().set_from_icon_name("view-restore-symbolic" if self.full else "view-fullscreen-symbolic", Gtk.IconSize.BUTTON)
        self.full_btn.set_tooltip_text("Back to a window (F11 or Esc)" if self.full else "Full screen (F11)")

    def _esc_leaves(self):
        """Esc closes what's open first: a search, a list, what you're typing."""
        at = self.get_focus()
        return self.full and not self.editing and self.view.get_visible_child_name() == "pages" and \
            not isinstance(at, (Gtk.Entry, Gtk.TextView)) and not (at and at.get_ancestor(Gtk.Popover))

    # ------------------------------------------------------------ search
    def show_rooms(self):
        """The tabs in the title bar. Home always stays."""
        for pid, b in self.rooms.items():
            b.set_visible(pid == "home" or (claudecode.tab_on() if pid == "ask" else tv.tab_on() if pid == "tv" else su.conf_get("tab_" + pid, True)))

    def _win_keys(self, _w, ev):
        from gi.repository import Gdk
        if self.dim and self.dim.on:
            self.dim.key(ev)
            return True
        if ev.state & Gdk.ModifierType.CONTROL_MASK and ev.keyval == Gdk.KEY_comma:
            self.toggle_settings()
            return True
        set_ = self.pages.get("tv")
        if self.stack.get_visible_child_name() == "tv" and self.view.get_visible_child_name() == "pages" and hasattr(set_, "key") and \
                not isinstance(self.get_focus(), (Gtk.Entry, Gtk.TextView)) and (set_.on or self.get_focus() is set_.area) and set_.key(ev):
            return True
        if ev.keyval == Gdk.KEY_F11 and ev.state & Gdk.ModifierType.SHIFT_MASK:
            if self.dim and self.stack.get_visible_child_name() == "media" and self.view.get_visible_child_name() == "pages":
                self.dim.open()
            return True
        if ev.keyval == Gdk.KEY_F11 or ev.keyval == Gdk.KEY_Escape and self._esc_leaves():
            self.toggle_full()
            return True
        if ev.state & Gdk.ModifierType.CONTROL_MASK and Gdk.KEY_1 <= ev.keyval < Gdk.KEY_1 + len(layout.ROOMS) and not self.editing:
            pid = layout.ROOMS[ev.keyval - Gdk.KEY_1]
            if self.rooms[pid].get_visible():
                self.show_page(pid)
                return True
        if ev.state & Gdk.ModifierType.CONTROL_MASK and ev.keyval in (Gdk.KEY_k, Gdk.KEY_f, Gdk.KEY_K, Gdk.KEY_F):
            self.find.grab_focus()
            self.find.select_region(0, -1)
            return True
        if ev.state & Gdk.ModifierType.MOD1_MASK and ev.keyval == Gdk.KEY_Home:
            self.show_page("home")
            return True
        if ev.state & Gdk.ModifierType.MOD1_MASK and self.stack.get_visible_child_name() == "home" and not self.editing:
            doors, n = list(self.pages["home"].door.values()), ev.keyval - Gdk.KEY_1  # Alt+1 opens the first category, and so on
            if 0 <= n < len(doors):
                doors[n].clicked()
                doors[n].grab_focus()
                return True
        return False

    def _find_keys(self, _w, ev):
        from gi.repository import Gdk
        if ev.keyval == Gdk.KEY_Down and self.view.get_visible_child_name() == "results":
            first = self.results.get_row_at_index(0)
            if first:
                self.results.select_row(first)
                first.grab_focus()
            return True
        return False

    def _find_index(self, force=False):
        import time
        import search
        if force or time.time() - self._index_t > 8:
            self._index = search.crawl([p for p in self.app.pages if p.id not in layout.ROOMS])  # they only repeat the others
            self._index_t = time.time()
        return False

    def _find_changed(self, *_):
        import search
        q = self.find.get_text().strip()
        if not q:
            self.view.set_visible_child_name("edit" if self.editing else "pages")
            return
        self._find_index()
        hits = search.search(self._index, self.app.pages, q)
        for c in self.results.get_children():
            self.results.remove(c)
        # your apps too: first if you're typing one's name, or else after what's in here
        apps = shelf.find(q)
        first = [a for a in apps if len(q) > 2 and a.get_display_name().lower().startswith(q.lower())]
        for a in first:
            self.results.add(self._app_row(a, q))
        if not hits and not apps:
            row = Gtk.ListBoxRow(selectable=False, activatable=False)
            row.add(ui.label(plainwords.elsewhere(plainwords.words(q)) or f"Nothing called '{q}'. Try a simpler word.",
                             "dim", "small", wrap=True))
            self.results.add(row)
        for e in hits:
            row = Gtk.ListBoxRow()
            row.entry = e
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            t = ui.label("", wrap=True)
            t.set_markup(search.snippet(e["text"], q))
            box.pack_start(t, False, False, 0)
            about = homeinfo.ABOUT.get(e["tab"] or e["page"].id) if e["widget"] is None else None
            crumb = ui.label(about or e["crumb"], "dim", "small", wrap=True)
            box.pack_start(crumb, False, False, 0)
            row.add(box)
            self.results.add(row)
        for a in apps:
            if a not in first:
                self.results.add(self._app_row(a, q))
        self.results.show_all()
        self.view.set_visible_child_name("results")

    @staticmethod
    def _app_row(info, q):
        import search
        from pages.shelfbox import picture
        row = Gtk.ListBoxRow()
        row.app = info
        t = ui.label("")
        t.set_markup(search.snippet(info.get_display_name(), q))
        row.add(ui.hbox(picture(info, 28), ui.vbox(t, ui.label("Open this app", "dim", "small"), gap=1), gap=12))
        return row

    def _find_go_first(self, *_):
        row = self.results.get_row_at_index(0)
        if row is not None:
            self._find_open(row)

    def _find_leave(self):
        """Back from the search results (or the editor) to the page itself."""
        if self.find.get_text():
            self.find.set_text("")
        if self.find.has_focus():
            self.set_focus(None)  # so the box shows its hint again
        if self.editing:
            self.set_editing(False)
        self.view.set_visible_child_name("pages")

    def _find_open(self, row):
        import search
        if hasattr(row, "app"):
            self._find_leave()
            self.pages["home"].shelf.start(row.app)
        elif hasattr(row, "entry"):
            search.reveal(self, row.entry)
            self.app.say(f"Found: {row.entry['crumb']} › {row.entry['text'][:60]}" if row.entry["widget"] else
                     f"Opened {row.entry['text']}")

    # ------------------------------------------------------------ the page list (beside a page, never on Home)
    def _build_side(self):
        for ch in self.side.get_children():
            self.side.remove(ch)
        self.groups = layout.load(list(self.pages))
        self.hidden_pages = layout.hidden()
        self.side_rows = {}
        self.side_heads = {}
        for g in self.groups:
            if not g["pages"]:
                continue
            head = Gtk.ListBoxRow(selectable=False, activatable=True)
            head.group, head.pid = g["id"], None
            lab = ui.label("", "side-head")
            head.add(lab)
            head.get_style_context().add_class("head")
            head.show_all()
            head.set_no_show_all(True)
            self.side_heads[g["id"]] = (head, lab, g["name"])
            self.side.add(head)
            for pid in g["pages"]:
                row = Gtk.ListBoxRow()
                row.group, row.pid = g["id"], pid
                row.add(ui.label(self.pages[pid].title))
                row.show_all()
                row.set_no_show_all(True)  # folding / hiding decides whether it shows
                self.side.add(row)
                self.side_rows[pid] = row
        self._apply_collapse()
        cur = self.stack.get_visible_child_name()
        if cur in self.side_rows:
            self.side.select_row(self.side_rows[cur])

    def _apply_collapse(self):
        """Only the category you're in is open. Click another one's name to look inside it."""
        cur = self.stack.get_visible_child_name()
        here = layout.group_of(self.groups, cur)
        unfolded = {g["id"] for g in self.groups if (here is not None and g["id"] == here["id"]) != (g["id"] in self._toggled)}
        shown_in = {}
        for pid, row in self.side_rows.items():
            vis = (row.group in unfolded and pid not in self.hidden_pages) or pid == cur
            row.set_visible(vis)
            if pid not in self.hidden_pages or pid == cur:
                shown_in[row.group] = True
        for gid, (head, lab, name) in self.side_heads.items():
            shut = gid not in unfolded
            lab.set_text(("▸  " if shut else "▾  ") + name.upper())
            head.set_visible(gid in shown_in)

    def _fit(self):
        """The list and the pin button belong to pages, not to Home, Media, TV, Lab and Ask."""
        cur = self.stack.get_visible_child_name()
        page = cur not in layout.ROOMS and not self.editing
        for pid, b in self.rooms.items():
            ctx = b.get_style_context()
            (ctx.add_class if pid == cur and not self.editing else ctx.remove_class)("here")
        here = cur == "settings" and not self.editing
        for b in (self.gear, self.side_set):
            (b.get_style_context().add_class if here else b.get_style_context().remove_class)("here")
        back = self.pages.get(self._before)
        self.gear.set_tooltip_text(f"Back to {back.title if back else 'Home'} (Ctrl+,)" if here else "Settings (Ctrl+,)")
        own = getattr(self.pages.get(cur), "own_list", None)
        if own is not None:
            own.came_from(back.title if back else "Home")
        self.side_box.set_visible(page and (own is not None or su.conf_get("side_shown", True)))
        self.side_box.set_visible_child_name(cur if own is not None else "pages")
        self.list_btn.set_visible(page and own is None)
        self.pin_btn.set_visible(page and cur in self.side_rows)
        self.pin_btn.set_label("★ Pinned" if cur in homeinfo.pins() else "☆ Pin")

    def show_list(self, on):
        su.conf_set("side_shown", on)
        self._fit()

    def _pin_here(self):
        cur = self.stack.get_visible_child_name()
        on = homeinfo.pin(cur)
        self._fit()
        self.pages["home"].fill()
        self.app.say(f"{self.pages[cur].title} is {'at the top of Home now' if on else 'no longer pinned'}.")

    def layout_changed(self):
        """Pages were moved, renamed, hidden, pinned or reset: draw the list and Home again."""
        self._build_side()
        self._fit()
        self.pages["home"].fill()

    # ------------------------------------------------------------ Edit home (drag & drop)
    def _edit_panel(self):
        self.editing = False
        self._drop = None
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.set_halign(Gtk.Align.CENTER)
        box.set_size_request(620, -1)
        top = ui.vbox(ui.label("Edit home", "h1"),
                      ui.label("Drag ⠿ to move things. Click a category name to rename it. ☆ pins a page to the top, 👁 hides it. "
                               "Right-click for more.", "dim", "small", wrap=True), gap=4)
        top.set_margin_start(12)
        top.set_margin_top(18)
        top.set_margin_bottom(8)
        box.pack_start(top, False, False, 0)
        self.edit_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        ui.cls(self.edit_list, "th-side", "th-edit")
        self.edit_list.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.MOVE)
        self.edit_list.drag_dest_add_text_targets()
        self.edit_list.connect("drag-motion", self._drag_motion)
        self.edit_list.connect("drag-leave", lambda *_: self._mark_drop(None))
        self.edit_list.connect("drag-data-received", self._drag_received)
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.add(self.edit_list)
        self.edit_scroll = sc
        box.pack_start(sc, True, True, 0)
        btns = Gtk.Box(spacing=8)
        btns.set_margin_start(10)
        btns.set_margin_end(10)
        btns.set_margin_top(8)
        btns.set_margin_bottom(8)
        btns.pack_start(ui.button("+ New category", self._edit_new_group), False, False, 0)
        btns.pack_start(ui.button("Reset", self._edit_reset, tip="Back to the original categories"), False, False, 0)
        btns.pack_end(ui.button("Done", lambda: self.set_editing(False), "go"), False, False, 0)
        box.pack_start(btns, False, False, 0)
        return box

    def set_editing(self, on):
        if on == self.editing:
            return
        self.editing = on
        if on:
            self.find.set_text("")
            self._edit_groups = layout.load(list(self.pages))
            self._edit_hidden = set(layout.hidden())
            self._build_edit()
            self.view.set_visible_child_name("edit")
            self._fit()
            self.app.say("Drag ⠿ to move, click a name to rename, Done when you're happy.")
        else:
            self.view.set_visible_child_name("pages")
            self.layout_changed()
            self.app.say("Saved.")
            st = self.app.page("settings")
            if self.stack.get_visible_child_name() == "settings" and hasattr(st, "refresh"):
                st.refresh()

    def _edit_save(self):
        layout.save(self._edit_groups, self._edit_hidden)

    def _build_edit(self, focus_gid=None):
        adj = self.edit_scroll.get_vadjustment()
        keep = adj.get_value()
        for ch in self.edit_list.get_children():
            self.edit_list.remove(ch)
        focus = None
        for g in self._edit_groups:
            row = Gtk.ListBoxRow(activatable=False, selectable=False)
            row.kind, row.key = "group", g["id"]
            ui.cls(row, "edit-head")
            hb = Gtk.Box(spacing=4)
            hb.pack_start(self._handle(row, "⠿"), False, False, 0)
            e = Gtk.Entry(text=g["name"], max_length=layout.MAX_NAME, width_chars=12, hexpand=True)
            e.set_tooltip_text("Rename this category")
            e.connect("changed", lambda w, g=g: self._edit_rename(g, w.get_text()))
            e.connect("activate", lambda w: self.edit_list.grab_focus())
            hb.pack_start(e, True, True, 0)
            x = Gtk.Button(label="✕")
            x.set_relief(Gtk.ReliefStyle.NONE)
            x.set_tooltip_text("Delete this category (its pages move to the one above)")
            x.connect("clicked", lambda *_a, gid=g["id"]: self._edit_delete(gid))
            x.set_sensitive(len(self._edit_groups) > 1)
            hb.pack_start(x, False, False, 0)
            row.add(hb)
            row.connect("button-press-event", self._edit_menu)
            self.edit_list.add(row)
            if g["id"] == focus_gid:
                focus = e
            if not g["pages"]:
                ph = Gtk.ListBoxRow(activatable=False, selectable=False)
                ph.kind, ph.key = "group", g["id"]
                ph.add(ui.label("    drop pages here", "dim", "small"))
                self.edit_list.add(ph)
            for pid in g["pages"]:
                hid = pid in self._edit_hidden
                row = Gtk.ListBoxRow(activatable=False, selectable=False)
                row.kind, row.key = "page", pid
                pb = Gtk.Box(spacing=6)
                pb.pack_start(self._handle(row, "⠿   " + self.pages[pid].title, dim=hid), True, True, 0)
                star = Gtk.Button(label="★" if pid in homeinfo.pins() else "☆")
                star.set_relief(Gtk.ReliefStyle.NONE)
                star.set_tooltip_text("Unpin" if pid in homeinfo.pins() else "Pin to the top of Home")
                star.connect("clicked", lambda *_a, pid=pid: (homeinfo.pin(pid), self._build_edit()))
                pb.pack_start(star, False, False, 0)
                eye = Gtk.Button(label="🚫" if hid else "👁")
                eye.set_relief(Gtk.ReliefStyle.NONE)
                eye.set_tooltip_text("Show this page" if hid else "Hide this page (search still finds it)")
                eye.connect("clicked", lambda *_a, pid=pid: self._edit_toggle_hide(pid))
                pb.pack_start(eye, False, False, 0)
                row.add(pb)
                row.connect("button-press-event", self._edit_menu)
                self.edit_list.add(row)
        self.edit_list.show_all()
        GLib.idle_add(lambda: (adj.set_value(keep), False)[1])
        if focus is not None:
            focus.grab_focus()
            focus.select_region(0, -1)

    def _handle(self, row, text, dim=False):
        ev = Gtk.EventBox()
        lab = ui.label(text, *(("dim",) if dim else ()))
        ev.add(lab)
        ev.set_tooltip_text("Drag to move")
        ev.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, [], Gdk.DragAction.MOVE)
        ev.drag_source_add_text_targets()
        ev.connect("drag-begin", lambda w, ctx, r=row: self._drag_begin(r, ctx))
        ev.connect("drag-data-get", lambda w, ctx, data, info, t, r=row:
                   data.set_text(f"techstation:{r.kind}:{r.key}", -1))
        ev.connect("realize", lambda w: w.get_window().set_cursor(Gdk.Cursor.new_from_name(w.get_display(), "grab")))
        return ev

    def _drag_begin(self, row, ctx):
        import cairo
        a = row.get_allocation()
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, a.width), max(1, a.height))
        cr = cairo.Context(surf)
        cr.set_source_rgba(0.11, 0.10, 0.13, 0.95)
        cr.paint()
        row.draw(cr)
        Gtk.drag_set_icon_surface(ctx, surf)

    def _drop_at(self, y):
        row = self.edit_list.get_row_at_y(y)
        if row is None:
            rows = self.edit_list.get_children()
            if not rows:
                return None
            return rows[-1], True
        a = row.get_allocation()
        return row, y > a.y + a.height / 2

    def _mark_drop(self, target):
        for r in self.edit_list.get_children():
            sc = r.get_style_context()
            sc.remove_class("drop-above")
            sc.remove_class("drop-below")
        if target:
            target[0].get_style_context().add_class("drop-below" if target[1] else "drop-above")
        self._drop = target

    def _drag_motion(self, _w, ctx, x, y, t):
        self._mark_drop(self._drop_at(y))
        Gdk.drag_status(ctx, Gdk.DragAction.MOVE, t)
        return True

    def _drag_received(self, _w, ctx, x, y, data, info, t):
        txt = data.get_text() or ""
        target = self._drop_at(y)
        self._mark_drop(None)
        if not txt.startswith("techstation:") or not target:
            return
        _p, kind, key = txt.split(":", 2)
        row, after = target
        if layout.move(self._edit_groups, kind, key, row.kind, row.key, after):
            self._edit_save()
            self._build_edit()

    def _edit_menu(self, row, ev):
        if ev.button != 3:
            return False
        m = Gtk.Menu()

        def item(text, fn, ok=True):
            it = Gtk.MenuItem(label=text)
            it.set_sensitive(ok)
            it.connect("activate", lambda *_: fn())
            m.append(it)

        def apply(changed):
            if changed:
                self._edit_save()
                self._build_edit()
        item("Move up", lambda: apply(layout.step(self._edit_groups, row.kind, row.key, -1)))
        item("Move down", lambda: apply(layout.step(self._edit_groups, row.kind, row.key, +1)))
        if row.kind == "page":
            sub = Gtk.Menu()
            for g in self._edit_groups:
                it = Gtk.MenuItem(label=g["name"])
                it.connect("activate", lambda *_a, gid=g["id"]: apply(layout.to_group(self._edit_groups, row.key,
                                                                                      gid)))
                sub.append(it)
            mv = Gtk.MenuItem(label="Move to")
            mv.set_submenu(sub)
            m.append(mv)
            hid = row.key in self._edit_hidden
            item("Show page" if hid else "Hide page", lambda: self._edit_toggle_hide(row.key))
        else:
            item("Rename", lambda: self._build_edit(focus_gid=row.key))
            item("Delete category", lambda: self._edit_delete(row.key), len(self._edit_groups) > 1)
        m.show_all()
        m.popup_at_pointer(ev)
        return True

    def _edit_rename(self, g, text):
        g["name"] = text.strip()[:layout.MAX_NAME] or "Untitled"
        self._edit_save()

    def _edit_toggle_hide(self, pid):
        self._edit_hidden ^= {pid}
        self._edit_save()
        self._build_edit()

    def _edit_delete(self, gid):
        if layout.delete_group(self._edit_groups, gid):
            self._edit_save()
            self._build_edit()

    def _edit_new_group(self):
        g = layout.new_group(self._edit_groups)
        self._edit_save()
        self._build_edit(focus_gid=g["id"])
        GLib.idle_add(lambda: (self.edit_scroll.get_vadjustment().set_value(
            self.edit_scroll.get_vadjustment().get_upper()), False)[1])

    def _edit_reset(self):
        if ui.confirm(self, "Reset the categories?", "Puts every page back in its original category and order, "
                                                      "shows hidden pages and undoes renamed categories. Your pins stay.", "Reset"):
            layout.reset()
            self._edit_groups = layout.load(list(self.pages))
            self._edit_hidden = set()
            self._build_edit()

    def _side_activated(self, _lb, row):
        if row.pid is None:  # a category's name: fold / unfold it
            self._toggled ^= {row.group}
            self._apply_collapse()
        else:
            self.go(row.pid)

    def go(self, pid):
        """Open a page the way you left it. (show_page also picks the tab, for links that mean a particular one.)"""
        self._find_leave()
        if self.stack.get_visible_child_name() != pid:
            self.stack.set_visible_child_name(pid)

    def toggle_settings(self):
        """The gear, and Ctrl+comma: to Settings, and from there back to where you were."""
        if self.stack.get_visible_child_name() == "settings" and self.view.get_visible_child_name() == "pages":
            self.go(self._before if self._before in self.pages else "home")
        else:
            self.show_page("settings")

    def _switched(self, *_):
        name = self.stack.get_visible_child_name()
        if name == "settings" and self._current != name:
            self._before = self._current
        was, now = layout.group_of(self.groups, self._current), layout.group_of(self.groups, name)
        if was is not now:
            self._toggled = set()
        row = self.side_rows.get(name)
        if row is None:  # Home, or Settings from the gear button
            self.side.unselect_all()
        elif self.side.get_selected_row() is not row:
            self.side.select_row(row)
        self._apply_collapse()
        self._fit()
        if self._current and self._current in self.pages:
            self.pages[self._current].hidden()
        self._current = name
        if name in self.pages and self.get_visible():
            self.pages[name].shown()
            GLib.idle_add(lambda: (ui.name_all(self.pages[name].widget), False)[1], priority=GLib.PRIORITY_LOW)  # for a screen reader
        su.conf_set("last_page", getattr(self.pages.get(name), "here", name))

    def show_page(self, name=None):
        want, _, section = (name or su.conf_get("last_page", "home")).partition(":")  # settings:look goes straight to that section
        name = layout.INSIDE.get(want, want)  # pages that share a spot keep their own names
        if name not in self.pages:
            want = name = "home"
        self._find_leave()
        if self.dim:
            self.dim.close()
        if hasattr(self.pages[name], "open_tab"):
            self.pages[name].open_tab(want)
        if section and hasattr(self.pages[name], "open_section"):
            self.pages[name].open_section(section)
        was_open = self.get_visible()
        if not was_open and su.conf_get("start_full", False):
            self.fullscreen()
        if self.stack.get_visible_child_name() == name:
            self.pages[name].shown()
        else:
            self.stack.set_visible_child_name(name)
            if not was_open:  # _switched skips this while the window is hidden (first open, or back from the tray)
                self.pages[name].shown()
        self.present()
        if not was_open:
            GLib.idle_add(lambda: (ui.name_all(self), False)[1], priority=GLib.PRIORITY_LOW)
            self.set_focus(None)  # or GTK puts the cursor in the search box, which hides its hint

    def _close(self, *_):
        if not self.app.tray and not self.app.may_stop():  # without the tray, closing is quitting
            return True
        for p in self.pages.values():  # (Media turns the lights back on first)
            p.hidden()
        if self.app.tray:
            self.hide()
            return True
        self.app.leave()
        return True


class Tray:
    # ---------------------------------------------------------------- hotspot submenu
    def _hotspot_menu(self):
        import hotspot as hs
        st = hs.status()
        c = hs.conf()
        rads = hs.radios()
        sub = Gtk.Menu()

        def add(menu, text, fn=None, sensitive=True):
            it = Gtk.MenuItem(label=text)
            it.set_sensitive(sensitive and fn is not None)
            if fn:
                it.connect("activate", lambda *_: fn())
            menu.append(it)
            return it

        def check(menu, text, active, fn):
            it = Gtk.CheckMenuItem(label=text)
            it.set_active(active)
            it.connect("toggled", lambda w: fn(w.get_active()))
            menu.append(it)

        def choice(title, options, cur, key):
            sm = Gtk.Menu()
            for val, name in options:
                add(sm, ("● " if val == cur else "    ") + name, lambda v=val: self._hs_set({key: v}))
            it = Gtk.MenuItem(label=title)
            it.set_submenu(sm)
            sub.append(it)

        if st["on"]:
            n = len(hs.clients(st["dev"]))
            band = "5 GHz" if (st.get("freq") or 0) > 4000 else "2.4 GHz"
            add(sub, f"● On: {st.get('ssid')}", None)
            add(sub, f"    {st.get('name')} card · ch {st.get('channel', '?')} ({band}) · {n} device"
                     f"{'s' if n != 1 else ''}", None)
        else:
            r = hs.pick_radio(c, rads)
            add(sub, "○ Off" + (f" (would use the {r['name']} card)" if r else " (no free card)"), None)
        sub.append(Gtk.SeparatorMenuItem())
        add(sub, "Stop hotspot" if st["on"] else "Start hotspot", self._hs_toggle)
        add(sub, "Show QR code to join…", self._hs_qr)
        if st["on"]:
            cl = hs.clients(st["dev"])
            if cl:
                sm = Gtk.Menu()
                for d in cl:
                    sig = f"  {d['signal']} dBm" if d.get("signal") is not None else ""
                    add(sm, f"{d.get('name') or 'Unnamed device'}  {d.get('ip') or ''}{sig}", self.app.open_hotspot)
                it = Gtk.MenuItem(label=f"Connected ({len(cl)})")
                it.set_submenu(sm)
                sub.append(it)
        sub.append(Gtk.SeparatorMenuItem())
        cards = [("auto", "Auto (the free one)")] + [
            (r["dev"], f"{r['name']} ({'has your internet' if r['internet'] else 'hosting it' if r['conn'] == hs.CON else 'free'})")
            for r in rads]
        choice("Card", cards, c["radio"], "radio")
        choice("Band", [("bg", "2.4 GHz (further)"), ("a", "5 GHz (faster)")], c["band"], "band")
        r = hs.pick_radio(dict(c), rads)
        chans = hs.CH24 if c["band"] == "bg" else (r["ch5"] if r else [])
        sm = Gtk.Menu()
        add(sm, ("● " if not c["channel"] else "    ") + "Auto", lambda: self._hs_set({"channel": 0}))
        add(sm, "    Quietest right now", self._hs_quietest)
        sm.append(Gtk.SeparatorMenuItem())
        for ch in chans:
            add(sm, ("● " if c["channel"] == ch else "    ") + f"Channel {ch}", lambda ch=ch: self._hs_set({"channel": ch}))
        if c["band"] == "a" and not chans:
            add(sm, "    5 GHz needs your region set (Wi-Fi → Hotspot)", None)
        it = Gtk.MenuItem(label="Channel")
        it.set_submenu(sm)
        sub.append(it)
        choice("Security", [("wpa2", "WPA2 (everything)"), ("wpa3", "WPA3 (newer devices)")], c["sec"], "sec")
        check(sub, "Hidden name", c["hidden"], lambda v: self._hs_set({"hidden": v}))
        check(sub, "Start with Tech Station", c["autostart"], lambda v: self._hs_set({"autostart": v}, restart=False))
        add(sub, "New password (kicks everyone)…", self._hs_newpw)
        sub.append(Gtk.SeparatorMenuItem())
        add(sub, "All hotspot settings…", self.app.open_hotspot)
        top = Gtk.MenuItem(label=f"Hotspot: {'on' if st['on'] else 'off'}")
        top.set_submenu(sub)
        return top

    def _hs_run(self, work, title):
        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self.app.say(msg)
            self.app.notify("jays-tech-station-hotspot", title if ok else "Hotspot problem", msg)
            panel = getattr(self.app, "hotspot_panel", None)
            if panel:
                panel.load_form()
        su.background(work, done)

    def _hs_toggle(self):
        import hotspot as hs
        from pages.hotspot import ensure_firewall
        if hs.status()["on"]:
            self._hs_run(hs.stop, "Hotspot stopped")
        else:
            self._hs_run(lambda: (ensure_firewall(), hs.start(hs.conf()))[1], "Hotspot on")

    def _hs_set(self, changes, restart=True):
        import hotspot as hs
        c = hs.conf()
        c.update(changes)
        if "band" in changes:
            c["channel"] = 0  # channels differ per band
        hs.save_conf(c)
        if restart and hs.status()["on"]:
            self._hs_run(lambda: hs.start(c), "Hotspot restarted with the new setting")
        else:
            panel = getattr(self.app, "hotspot_panel", None)
            if panel:
                panel.load_form()

    def _hs_quietest(self):
        import hotspot as hs
        from pages import channels
        c = hs.conf()

        def work():
            rads = hs.radios()
            dev = next((r["dev"] for r in rads if r["internet"]), None) or next(
                (r["dev"] for r in rads if not r["state"].startswith(("unmanaged", "unavailable"))), None)
            if not dev:
                return False, "Need a card that's on to scan with."
            nets = channels.scan(dev)
            best, why = channels.recommend(nets)["5" if c["band"] == "a" else "2.4"] if nets else (None, "")
            r = hs.pick_radio(c, rads)
            allowed = hs.CH24 if c["band"] == "bg" else (r["ch5"] if r else [])
            if not best or best not in allowed:
                return False, "Couldn't find a better channel this card can use."
            c["channel"] = best
            hs.save_conf(c)
            if hs.status()["on"]:
                ok, msg = hs.start(c)
                return ok, f"Moved to channel {best}. " + msg
            return True, f"Channel {best} saved. {why}"
        self._hs_run(work, "Hotspot channel")

    def _hs_newpw(self):
        import hotspot as hs
        dlg = Gtk.MessageDialog(modal=True, message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.NONE,
                                text="Make a new hotspot password?")
        dlg.format_secondary_text("Everything on the hotspot (phone, watch, Quest…) drops off until you rejoin "
                                  "with the new QR code.")
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "New password", Gtk.ResponseType.OK)
        dlg.set_keep_above(True)
        r = dlg.run()
        dlg.destroy()
        if r != Gtk.ResponseType.OK:
            return
        pw = hs.new_password()

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self.app.say(msg)
            if ok:
                self._hs_qr()
            panel = getattr(self.app, "hotspot_panel", None)
            if panel:
                panel.pw.set_text(hs.password() or pw)
                panel.load_form()
        su.background(lambda: hs.change_password(hs.conf(), pw), done)

    def _hs_qr(self):
        from pages.hotspot import qr_window
        qr_window()

    def __init__(self, app):
        self.app = app
        if XApp:
            self.icon = XApp.StatusIcon()
            self.icon.set_icon_name("applications-system")
            self.icon.set_tooltip_text("Tech Station")
            self.icon.connect("activate", lambda *_: app.toggle())
            self.icon.set_secondary_menu(self.menu())
            self.icon.set_primary_menu(None)
        else:
            self.icon = Gtk.StatusIcon.new_from_icon_name("applications-system")
            self.icon.connect("activate", lambda *_: app.toggle())
            self.icon.connect("popup-menu", lambda i, b, t: self.menu().popup(None, None, None, None, b, t))

    def menu(self):
        m = Gtk.Menu()
        m.connect("show", lambda *_: self._rebuild(m))
        self._rebuild(m)
        return m

    def _rebuild(self, m):
        for ch in m.get_children():
            m.remove(ch)

        def item(text, fn, sensitive=True):
            it = Gtk.MenuItem(label=text)
            it.set_sensitive(sensitive)
            it.connect("activate", lambda *_: fn())
            m.append(it)

        item("Open Tech Station", lambda: self.app.open_page())
        m.append(Gtk.SeparatorMenuItem())
        from pages.power import PROFILES, ppd_get
        cur = ppd_get()
        for pid, name, _d in PROFILES:
            item(("● " if pid == cur else "    ") + name, lambda pid=pid, name=name: self._power(pid, name))
        m.append(Gtk.SeparatorMenuItem())
        from pages.display import DisplayPage
        presets = dict(DisplayPage.BUILTIN)
        presets.update(su.conf_get("display_presets", {}) or {})
        sub = Gtk.Menu()
        for name in presets:
            it = Gtk.MenuItem(label=name)
            it.connect("activate", lambda *_a, name=name: self._preset(name))
            sub.append(it)
        pm = Gtk.MenuItem(label="Display preset")
        pm.set_submenu(sub)
        m.append(pm)
        core = self.app.embeds.get("wifi_core")
        if core and hasattr(core, "swap_to"):
            for role, name in (("usb", "Wi-Fi: use the USB adapter"), ("onboard", "Wi-Fi: use built-in")):
                item(name, lambda role=role: su.background(lambda: core.swap_to(role),
                                                            lambda r: self.app.tell("Wi-Fi", r[1] if isinstance(r, tuple)
                                                                                    else str(r))))
        m.append(self._hotspot_menu())
        from pages.graphics import prime_mode
        item(f"GPU mode: {prime_mode() or '?'}", lambda: self.app.open_page("graphics"))
        from pages.boot import CHOICES, restart_into
        sub = Gtk.Menu()
        for mode, _e, name, _d, _s in CHOICES:
            it = Gtk.MenuItem(label=name)
            it.connect("activate", lambda *_a, m=mode, n=name: restart_into(
                self.app.win, m, lambda text, n=n: self.app.tell(f"Restart into {n}", text)))
            sub.append(it)
        rm = Gtk.MenuItem(label="Restart into…")
        rm.set_submenu(sub)
        m.append(rm)
        wp = next((p for p in self.app.pages if getattr(p, "id", "") == "wardrive"), None)
        if wp is not None and hasattr(wp, "running"):
            m.append(Gtk.SeparatorMenuItem())
            item("Wardriving: stop and save" if wp.running() else "Wardriving: start a drive",
                 lambda: self._drive(wp))
        m.append(Gtk.SeparatorMenuItem())
        item("Settings…", lambda: self.app.open_page("settings"))
        item("Quit Tech Station", lambda: self.app.may_stop() and self.app.leave())
        m.show_all()

    # What you click here is answered with a notification: the window, and the line at the bottom of it, may be closed.
    def _power(self, pid, name):
        def done(r):
            rc, out, err = r if isinstance(r, tuple) else (1, "", str(r))
            if rc != 0:
                self.app.tell("Power", f"Couldn't switch to {name}: " + (err or out).strip()[:150])
        su.background(lambda: su.run(["powerprofilesctl", "set", pid]), done)

    def _preset(self, name):
        page = self.app.page("display")
        if not hasattr(page, "apply_preset"):  # it crashed while loading. Without it there's no "keep this?"
            return self.app.tell("Display preset", "The Display page didn't load, so presets don't work right now.")
        self.app.tell("Display preset", page.apply_preset(name))

    def _drive(self, wp):
        wp.toggle()
        self.app.tell("Wardriving", " ".join(x for x in (self.app.said, wp.running() and wp.bt_err) if x))


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.win = None
        self.tray = None
        self.pages = []
        self.embeds = {}
        self.vitals, self._noting = vitals.History(longterm.Diary()), False  # what the Health page remembers
        self.space = space.Watch()  # how full the drives Linux lives on are
        self._saved = self._warned = 0
        self.keeper = None  # keeps Kodi in step with your drive (fresh.py)
        self._opened = False  # has the window been up since this start?
        self.said, self._asking = "", False
        show = Gio.SimpleAction.new("page", GLib.VariantType("s"))  # clicking a notification can open a page
        show.connect("activate", lambda _a, v: self.win and self.open_page(v.get_string()))
        self.add_action(show)

    def build(self):
        ui.install_css(0)
        import embed
        from pages.ask import AskPage
        from pages.bluetooth import BluetoothPage
        from pages.display import DisplayPage
        from pages.graphics import GraphicsPage
        from pages.health import HealthPage
        from pages.home import HomePage
        from pages.keys import KeysPage
        from pages.lab import LabPage
        from pages.media import MediaPage
        from pages.mouse import MousePage
        from pages.keyboard import KeyboardPage
        from pages.power import PowerPage
        from pages.drives import DrivesPage
        from pages.repairkit import RepairKitPage
        from pages.tvset import TvPage
        from pages.jobs import JobsPage
        from pages.customers import CustomersPage
        from pages.transfer import TransferPage
        from pages.audio import AudioPage
        from pages.headphones import HeadphonesPage
        from pages.phone import PhonePage
        from pages.watch import WatchPage
        from pages.flipper import FlipperPage
        from pages.quest import QuestPage
        from pages.wardrive import WardrivePage
        from pages.capture import CapturePage
        from pages.backups import BackupsPage
        from pages.boot import BootPage
        from pages.safety import SafetyPage
        from pages.privacy import PrivacyPage
        from pages.online import OnlinePage
        from pages.androiddev import AndroidDevPage
        from pages.devlogs import DevLogsPage
        from pages.devapp import DevAppPage
        from pages.devtools import DevToolsPage
        from pages.channels import ChannelsPage
        from pages.settings import SettingsPage
        from pages.netwatch import NetWatchPage
        from pages.sniffer import SnifferPage
        from pages.pentest import PentestPage
        from pages.crypto import CryptoPage
        from pages.toolbox import ToolboxPage
        from pages.wallet import WalletPage
        made = {"home": lambda: HomePage(self),
                "media": lambda: MediaPage(self),
                "tv": lambda: TvPage(self),
                "lab": lambda: LabPage(self),
                "ask": lambda: AskPage(self),
                "health": lambda: HealthPage(self),
                "network": lambda: embed.wifi_page(self),
                "bluetooth": lambda: BluetoothPage(self),
                "controller": lambda: embed.ds4_page(self),
                "mouse": lambda: MousePage(self),
                "keyboard": lambda: KeyboardPage(self),
                "graphics": lambda: GraphicsPage(self),
                "power": lambda: PowerPage(self),
                "display": lambda: DisplayPage(self),
                "keys": lambda: KeysPage(self),
                "drives": lambda: DrivesPage(self),
                "repairkit": lambda: RepairKitPage(self),
                "jobs": lambda: JobsPage(self),
                "customers": lambda: CustomersPage(self),
                "transfer": lambda: TransferPage(self),
                "audio": lambda: AudioPage(self),
                "headphones": lambda: HeadphonesPage(self),
                "phone": lambda: PhonePage(self),
                "watch": lambda: WatchPage(self),
                "quest": lambda: QuestPage(self),
                "flipper": lambda: FlipperPage(self),
                "wardrive": lambda: WardrivePage(self),
                "capture": lambda: CapturePage(self),
                "backups": lambda: BackupsPage(self),
                "boot": lambda: BootPage(self),
                "safety": lambda: SafetyPage(self),
                "privacy": lambda: PrivacyPage(self),
                "online": lambda: OnlinePage(self),
                "androiddev": lambda: AndroidDevPage(self),
                "devlogs": lambda: DevLogsPage(self),
                "devapp": lambda: DevAppPage(self),
                "devtools": lambda: DevToolsPage(self),
                "channels": lambda: ChannelsPage(self),
                "netwatch": lambda: NetWatchPage(self),
                "sniffer": lambda: SnifferPage(self),
                "pentest": lambda: PentestPage(self),
                "crypto": lambda: CryptoPage(self),
                "toolbox": lambda: ToolboxPage(self),
                "wallet": lambda: WalletPage(self),
                "scanlab": lambda: embed.scanlab_page(self),
                "settings": lambda: SettingsPage(self)}
        # add-ons you haven't installed don't get a page (Settings → Tools & add-ons lists them)
        from pages.keys import installed as keys_installed
        if not embed.ds4_installed() and not su.FAKE:
            made.pop("controller")
        if not keys_installed():
            made.pop("keys")
        if not embed.scanlab_installed():
            made.pop("scanlab")
        # network first: Bluetooth reuses Wi-Fi Hub's controller switching
        built = {}
        for pid in ["network"] + [p for p in made if p != "network"]:
            try:
                built[pid] = made[pid]()
            except Exception as e:  # noqa: BLE001
                import traceback
                traceback.print_exc()
                built[pid] = embed.Embedded(self, pid, pid.title(), "dialog-error",
                                            lambda e=e, pid=pid: embed.missing_page(pid.title(), "This page",
                                                                                     f"It crashed while loading: {e}"))
        from pages.tabbed import TabbedPage
        for spot, (title, parts) in layout.TABS.items():
            built[spot] = TabbedPage(self, title, [(built[p], label) for p, label in parts])
        if hasattr(built["network"], "add_part"):
            built["network"].add_part(built["channels"], "Channels")
        if hasattr(built["settings"], "take_tools"):
            built["settings"].take_tools(built["toolbox"])
        self.pages = [built[p] for p in ORDER if p in built]
        ui.install_css(1)  # ours last, so the embedded apps match
        self.win = Window(self)
        self.win.pages["home"].fill()
        self.nav = padnav.Nav(self)
        self.nav.attach(self.win)
        import usbaudio
        self.arrivals = usbaudio.Arrivals(self.tell)  # headphones on a cable that want the sound when you plug them in
        self.arrivals.settle()
        self.show_update()

    def do_command_line(self, cl):
        args = cl.get_arguments()[1:]
        first = self.win is None
        if first:
            self.build()
        tray_mode = "--tray" in args
        page = args[args.index("--page") + 1] if "--page" in args and args.index("--page") + 1 < len(args) else None
        if first:
            GLib.timeout_add_seconds(60, self._auto_backup)
            GLib.timeout_add_seconds(10, self._hotspot_autostart)
            GLib.timeout_add_seconds(30, self._update_tick)
            GLib.timeout_add_seconds(10, self._check_settings)
            self._note_vitals()
            GLib.timeout_add_seconds(vitals.EVERY, self._note_vitals)
            GLib.timeout_add_seconds(15, self._keep_library)
            GLib.timeout_add_seconds(25, lambda: (self.look_at_today(), False)[1])
            GLib.timeout_add_seconds(1800, self.look_at_today)
        if first and (tray_mode or su.conf_get("tray", True)):
            self.tray = Tray(self)
            self.hold()
        if first and tray_mode:
            GLib.timeout_add_seconds(6, self._login_tasks)
            return 0
        if first:  # started by hand: if it didn't start at login, your screens still need putting back
            self._restore_display()
        self.open_page(page)
        return 0

    def _first_page(self):
        """What a fresh start opens on: Home, unless you picked something else in Settings. None: the page you were on last."""
        want = su.conf_get("start_page")
        if not su.conf_get("home_seen"):  # new here, or just updated from a version with a sidebar: show it once
            if su.conf_get("last_page") is None and want is None:  # really new: say hello, and leave the backup talk for later
                su.conf_set("home_since", int(time.time()))
                su.conf_set("home_new", True)
            su.conf_set("home_seen", True)
            if want == "last":  # what every version before this one saved by itself
                su.conf_set("start_page", "home")
            return "home"
        return None if want == "last" else want or "home"

    def _check_settings(self):
        """Say so when the settings file was damaged or can't be read, and save what couldn't be saved before."""
        for text in su.conf_check():
            print("settings:", text)
            self.notify("jays-tech-station-settings", "Your settings", text, page="settings:data")
        return True

    def _hotspot_autostart(self):
        from pages.hotspot import autostart
        if not su.FAKE:
            su.background(lambda: autostart(self))
        return False

    def _note_vitals(self):
        """Every few seconds, tray or not: temperatures, CPU and memory for the Health page's graphs."""
        if self._noting:
            return True
        self._noting = True

        def work():
            changed = self.space.check()
            self.vitals.take()
            if time.time() - self._saved > 600:
                self._saved = time.time()
                self.vitals.diary.save()
            return changed

        def done(r):
            self._noting = False
            if isinstance(r, Exception):
                print("vitals:", r)
            elif self.vitals.full and time.time() - self._warned > 900:
                self._warned = time.time()
                self._memory_warning()
            for d in self.space.news():
                self._space_warning(d)
            if r is True:
                self._show_space()
        su.background(work, done)
        return True

    def _keep_library(self):
        """Tray or not: what's new on your drive gets into Kodi's library, and from there to Home, Media and the TV."""
        import fresh
        from pages.watchbox import WatchBox

        def changed(said, ids, placed, moves):
            for pid in ("home", "media"):
                box = getattr(self.page(pid), "watch", None)
                if box:
                    box.look()
            tv_page = self.page("tv")
            if tv_page:
                tv_page.library_changed(ids, placed, moves)
            self.win.show_rooms()  # (the TV tab comes with your first shows)
            if said:
                self.say(said)
            return False
        if not su.FAKE and self.keeper is None:
            self.keeper = fresh.Keeper(lambda *a: GLib.idle_add(changed, *a), lambda: WatchBox.playing)
            self.keeper.start()
        return False

    def look_at_today(self, now=False):
        """What goes with today gets on TV: holidays, and what's in the news if you want that. now: also if it looked at the news just before."""
        import kodi
        import tv
        import tvtoday

        def work():
            lib = kodi.read()
            return tv.today(lib, tvtoday.news(now)) if lib else ([], {})

        def done(r):
            if isinstance(r, Exception):
                return print("tv, today:", r)
            page = self.page("tv")
            if page and r[0]:
                page.today_changed(*r)
        if not su.FAKE:
            su.background(work, done)
        return True

    def _memory_warning(self):
        """Before Linux starts closing things: say who's holding the memory while there's still time to save."""
        self.notify("jays-tech-station-memory", "Memory is almost full", homeinfo.memory(self.biggest()), page="health")

    def biggest(self, n=3):
        """[(app, bytes)] with the most memory, from the newest reading."""
        import apps
        return apps.top(self.vitals.apps[-1][1], 1, n) if self.vitals.apps else []

    def _space_warning(self, d):
        """A drive just got low: find out what's filling it, then say so. If it's nearly gone, don't wait for that."""
        def tell():
            cur = next((x for x in self.space.low() if x["mount"] == d["mount"]), None)
            if cur is not None:  # (looking takes minutes: you may have made room by now)
                self.notify("jays-tech-station-space", space.title(cur), space.detail(cur, self.space.rows(d["mount"])), page="drives")
        if d["level"] == "bad":
            tell()  # (the second one takes this one's place)
        self.look_at_space(d["mount"], tell)

    def look_at_space(self, mount, then=None):
        """Go through a drive's folders in the background. Home and Drives show it when it's done."""
        d = next((x for x in self.space.drives if x["mount"] == mount), None)
        if d is None or not self.space.start(d):
            return

        def done(res):
            self.space.finish(d, res)
            if then:
                then()
            self._show_space()
        su.background(lambda: space.look(d), done)
        self._show_space()

    def _show_space(self):
        for pid in ("home", "drives"):
            p = self.page(pid)
            if p is not None:
                p.refresh()

    # ------------------------------------------------------------ new versions
    def _update_tick(self):
        """Every hour: if the daily check is switched on and due, look for a new version."""
        if updates.auto() and updates.due():
            self.check_updates()
        GLib.timeout_add_seconds(3600, self._update_tick)
        return False

    def check_updates(self, done=None):
        """Ask GitHub. done(problem or None) runs when it's finished."""
        def got(r):
            if isinstance(r, Exception):
                print("update check:", r)
            else:
                new = updates.newer(r, VERSION)
                told = updates.state().get("told")
                updates.remember(last=int(time.time()), found=new, **({"told": new[0][0]} if new else {}))
                if new and new[0][0] != told and not done:  # once per version, and not when you're already looking
                    self.notify("jays-tech-station-update", f"Tech Station {new[0][0]} is out",
                                "See what's new and update in Settings.", page="settings:about")
            self.show_update()
            if done:
                done(updates.explain(r) if isinstance(r, Exception) else None)
        su.background(updates.fetch, got)

    def show_update(self):
        """The button in the title bar, and the Updates card if Settings is open."""
        new = updates.waiting(VERSION)
        if new:
            self.win.upd_btn.set_label(f"Update to {new[0][0]}")
        self.win.upd_btn.set_visible(bool(new))
        st = self.page("settings")
        if hasattr(st, "fill_updates"):
            st.fill_updates()

    def _auto_backup(self):
        """Every minute: if the backup drive is plugged in and a backup is due, start one."""
        bp = next((p for p in self.pages if getattr(p, "id", "") == "backups"), None)
        try:
            return bp.auto_tick() if bp and hasattr(bp, "auto_tick") else False
        except Exception as e:  # noqa: BLE001
            print("auto backup:", e)
            return True

    def _restore_display(self):
        try:
            from pages import display
            if not su.FAKE and display.restore_once():
                self.page("display").reload()
        except Exception as e:  # noqa: BLE001
            print("display restore:", e)

    def _login_tasks(self):
        """At login: reapply things that don't survive a logout."""
        try:
            import keyboards
            keyboards.restore_at_login()  # lighting + the Scroll Lock trick (runs in its own thread)
        except Exception as e:  # noqa: BLE001
            print("login tasks (keyboard):", e)
        self._restore_display()  # before the login preset, which goes on top
        try:
            from pages.graphics import reapply_at_login
            reapply_at_login()
            name = su.conf_get("login_preset")
            if name:
                from pages.display import DisplayPage, apply_preset_data
                p = dict(DisplayPage.BUILTIN)
                p.update(su.conf_get("display_presets", {}) or {})
                if name in p:
                    apply_preset_data(p[name], keep=False)
        except Exception as e:  # noqa: BLE001
            print("login tasks:", e)
        return False

    def page(self, pid):
        """A page by name, also when it's a tab inside another one. None if it isn't there."""
        for p in self.pages:
            if pid in getattr(p, "parts", {}):
                return p.parts[pid]
        return next((p for p in self.pages if p.id == pid), None)

    def open_page(self, page=None):
        if page is None and not self._opened:
            page = self._first_page()
        self._opened = True
        self.win.show_page(page)

    def toggle(self):
        if self.win.get_visible() and self.win.is_active():
            self.win._close()
        else:
            self.open_page()

    def say(self, text):
        self.said = text
        if self.win:
            self.win.foot.set_text(text)

    def tell(self, title, text, kind="tray"):
        """say(), and a notification if you can't be looking at the window."""
        if not text:
            return
        self.say(text)
        if not (self.win and self.win.get_visible() and self.win.is_active()):
            self.notify("jays-tech-station-" + kind, title, text)

    def doing(self):
        """What quitting would cut short: [(what, what happens to it)]"""
        out = []
        for _pid, got in self.running():
            if got not in out:
                out.append(got)
        return out

    def running(self):
        """[(the page it's on, (what, what quitting does to it))]"""
        out = []
        for p in self.pages:
            for part in (getattr(p, "parts", None) or {"": p}).values():
                try:
                    got = part.doing() if hasattr(part, "doing") else None
                except Exception as e:  # noqa: BLE001  (never let a broken page keep you from quitting)
                    print("doing", getattr(part, "id", "?"), e)
                    got = None
                if got:
                    out.append((getattr(part, "id", "home"), got))
        return out

    def may_stop(self, title="Quit Tech Station?", ok="Quit anyway"):
        """Is it fine to stop now? Only asks if something is running."""
        now = self.doing()
        if not now:
            return True
        if self._asking:
            return False
        self._asking = True
        try:
            return ui.confirm(self.win, title, "Still running:\n\n" + "\n\n".join(f"• {what}\n{then}" for what, then in now),
                              ok=ok, danger=True, cancel="Keep running")
        finally:
            self._asking = False

    def notify(self, nid, title, body, page=None):
        """A desktop notification (shows even when the window is hidden in the tray)."""
        n_conf = su.conf_get("notify", {}) or {}
        kind = nid.replace("jays-tech-station-", "")
        if n_conf.get("all") is False or n_conf.get(kind) is False:
            return
        try:
            n = Gio.Notification.new(title)
            n.set_body(body)
            if page:
                n.set_default_action_and_target("app.page", GLib.Variant("s", page))
            self.send_notification(nid, n)
        except Exception as e:  # noqa: BLE001
            print("notify:", e)

    def set_tray(self, on):
        """Turn the tray icon on/off right now (closing the window then hides it or quits)."""
        su.conf_set("tray", on)
        if on and not self.tray:
            self.tray = Tray(self)
            self.hold()
        elif not on and self.tray:
            try:
                self.tray.icon.set_visible(False)
            except Exception:  # noqa: BLE001
                pass
            self.tray = None
            self.release()

    def restart(self):
        """Start a fresh Tech Station a moment after this one quits."""
        import shlex
        import subprocess
        me = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0].endswith(".py") else \
            os.path.join(su.HOME, ".local", "share", "jays-tech-station", "app", "techstation.py")
        subprocess.Popen(["sh", "-c", f"sleep 1.5; exec {shlex.quote(sys.executable)} {shlex.quote(me)}"],
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.leave()

    def open_hotspot(self):
        self.open_page("network")
        panel = getattr(self, "hotspot_panel", None)
        if panel and panel.widget.get_parent():
            panel.widget.get_parent().set_visible_child_name("hotspot")

    def leave(self):
        self.nav.stop()
        if self.keeper:
            self.keeper.stop()
        for p in self.pages:  # finish a running drive / recording / backup cleanly
            if hasattr(p, "shutdown"):
                try:
                    p.shutdown()
                except Exception as e:  # noqa: BLE001
                    print("shutdown", getattr(p, "id", "?"), e)
        try:
            self.vitals.diary.save()
        except OSError as e:
            print("health history:", e)
        ds4 = self.embeds.get("ds4_win")
        if ds4 and hasattr(ds4, "flush"):
            ds4.flush()
        self.quit()


def main():
    return App().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
