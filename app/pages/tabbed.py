"""Several pages sharing one spot in the sidebar, as tabs. Each stays a normal page with its own name, so
`tech-station --page graphics`, notifications and search still land on the right tab."""
from gi.repository import Gtk

import sysutil as su
import ui


class Tabs:
    """Mix-in for a page with other pages in its tabs. Only the tab you're looking at keeps itself up to date."""

    def use_tabs(self, stack):
        self.tabs, self.parts = stack, {}
        self._on, self._live = False, None
        stack.connect("notify::visible-child-name", lambda *_: self._changed())

    def add_part(self, page, label):
        self.parts[page.id] = page
        _hide_title(page.widget)
        page.widget.show_all()
        self.tabs.add_titled(page.widget, page.id, label)

    @property
    def here(self):
        """The name that brings you back to the tab you're on."""
        name = self.tabs.get_visible_child_name()
        return name if name in self.parts else self.id

    def open_tab(self, pid):
        if pid in self.parts:
            self.tabs.set_visible_child_name(pid)
        elif self.here != self.id:
            self.tabs.set_visible_child(self.tabs.get_children()[0])

    def shown(self):
        super().shown()
        self._on = True
        self._follow()

    def hidden(self):
        super().hidden()
        self._on = False
        self._follow()

    def shutdown(self):
        for p in self.parts.values():
            if hasattr(p, "shutdown"):
                p.shutdown()

    def _changed(self):
        if self._on:
            self._follow()
            su.conf_set("last_page", self.here)

    def _follow(self):
        now = self.parts.get(self.tabs.get_visible_child_name()) if self._on else None
        if self._live is not None and self._live is not now:
            self._live.hidden()
        self._live = now
        if now is not None:
            now.shown()


class TabbedPage(Tabs, ui.Page):
    """parts: [(page, tab label)]. It takes the first one's id, so it sits where that page was in your sidebar."""

    def __init__(self, app, title, parts):
        super().__init__(app)
        self.id, self.title, self.icon = parts[0][0].id, title, parts[0][0].icon
        stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=90)
        self.use_tabs(stack)
        for page, label in parts:
            self.add_part(page, label)
        sw = Gtk.StackSwitcher(stack=stack)
        sw.set_halign(Gtk.Align.START)
        top = ui.vbox(ui.label(title, "h1"), sw, gap=12)
        top.set_margin_start(22)
        top.set_margin_end(22)
        top.set_margin_top(18)
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.widget.pack_start(top, False, False, 0)
        self.widget.pack_start(stack, True, True, 0)


def _hide_title(w):
    """The tab already says the page's name, so its own big title goes. True once found."""
    if isinstance(w, Gtk.Label) and w.get_style_context().has_class("h1"):
        w.set_no_show_all(True)
        w.hide()
        return True
    return isinstance(w, Gtk.Container) and any(_hide_title(c) for c in w.get_children())
