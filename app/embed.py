"""Load Wi-Fi Hub and DS4 Hub from where they're installed and lift their windows'
contents into Tech Station pages. Their own files are untouched, so updating either app
updates its tab too. Both ship a module called `hubcore`, so each is loaded with the
other's out of the way."""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys

from gi.repository import Gtk

import sysutil as su
import ui
from pages.tabbed import Tabs

WIFI_DIR = os.path.join(su.HOME, ".local", "share", "wifi-hub")
DS4_DIR = os.path.join(su.HOME, ".local", "share", "ds4-hub", "app")
SCANLAB_DIR = os.path.join(su.HOME, ".local", "share", "scan-lab")


def _isolated(path, loader):
    saved = sys.modules.pop("hubcore", None)
    sys.path.insert(0, path)
    try:
        mod = loader()
        core = sys.modules.get("hubcore")
        return mod, core
    finally:
        sys.modules.pop("hubcore", None)
        if saved is not None:
            sys.modules["hubcore"] = saved


def load_wifi():
    f = os.path.join(WIFI_DIR, "wifi-hub")
    if not os.path.exists(f):
        return None, None
    argv = sys.argv
    sys.argv = [f]  # its top level reads CLI flags; give it none
    try:
        def ld():
            spec = importlib.util.spec_from_loader("wifihub_gui", importlib.machinery.SourceFileLoader("wifihub_gui", f))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            return m
        return _isolated(WIFI_DIR, ld)
    finally:
        sys.argv = argv


def load_ds4():
    if not os.path.exists(os.path.join(DS4_DIR, "hub.py")):
        return None, None

    def ld():
        spec = importlib.util.spec_from_file_location("ds4hub_gui", os.path.join(DS4_DIR, "hub.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    return _isolated(DS4_DIR, ld)


def missing_page(title, what, how):
    body = ui.page_box()
    body.pack_start(ui.label(title, "h1"), False, False, 0)
    body.pack_start(ui.label(f"{what} isn't installed (or failed to load).", "warn", wrap=True), False, False, 0)
    body.pack_start(ui.label(how, "dim", wrap=True, sel=True), False, False, 0)
    return ui.scrolled(body)


class Embedded(ui.Page):
    """A page whose content comes from another app's window."""

    def __init__(self, app, pid, title, icon, build):
        self.id, self.title, self.icon = pid, title, icon
        self.app = app
        self._poll_src = None
        self.widget = build()

    def refresh(self):
        pass


def wifi_installed():
    return os.path.exists(os.path.join(WIFI_DIR, "wifi-hub"))


def ds4_installed():
    return os.path.exists(os.path.join(DS4_DIR, "hub.py"))


def scanlab_installed():
    return os.path.exists(os.path.join(SCANLAB_DIR, "scanlab", "page.py"))


def scanlab_page(app):
    """Scan Lab is written as a normal Tech Station page; it just lives in its own folder (and licence)."""
    if SCANLAB_DIR not in sys.path:
        sys.path.append(SCANLAB_DIR)  # at the end, so it can never shadow one of our own modules
    from scanlab.page import ScanLabPage
    return ScanLabPage(app)


class WifiPage(Tabs, Embedded):
    """Wi-Fi Hub's window, the hotspot, and the channel planner (added once it's built)."""


def wifi_page(app):
    mod, core = load_wifi()
    app.embeds["wifi_core"] = core

    def hub_part():
        if not mod:
            return missing_page("Wi-Fi", "The Wi-Fi Hub add-on", "In the Tech Station folder:  bash install.sh --with wifi-hub")
        win = mod.HubWindow()
        app.embeds["wifi_win"] = win
        win.tell = app.say  # its own line for messages is at the very bottom of the page, where you'd miss it
        child = win.get_child()
        win.remove(child)
        return child

    def build():
        from pages.hotspot import HotspotPanel
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        top = Gtk.Box(spacing=8)
        top.set_margin_start(22)
        top.set_margin_end(22)
        top.set_margin_top(16)
        top.pack_start(ui.label("Wi-Fi", "h1"), False, False, 0)
        top.pack_start(ui.label("Built-in Wi-Fi ⇄ USB adapter, and your own hotspot", "dim"), False, False, 8)
        try:
            hub = hub_part()
        except Exception as e:  # noqa: BLE001
            hub = missing_page("Wi-Fi", "Wi-Fi Hub", f"Error: {e}")
        win = app.embeds.get("wifi_win")
        sp = getattr(win, "spinner", None)
        if sp and sp.get_parent():
            sp.get_parent().remove(sp)
            top.pack_end(sp, False, False, 0)
        box.pack_start(top, False, False, 0)
        tabs = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=90)
        sw = Gtk.StackSwitcher(stack=tabs)
        sw.set_halign(Gtk.Align.START)
        sw.set_margin_start(22)
        sw.set_margin_top(8)
        tabs.add_titled(hub, "hub", "Connection")
        app.hotspot_panel = HotspotPanel(app)
        tabs.add_titled(app.hotspot_panel.widget, "hotspot", "Hotspot")
        box.pack_start(sw, False, False, 0)
        box.pack_start(tabs, True, True, 0)
        box.show_all()
        made.append(tabs)
        return box
    made = []
    page = WifiPage(app, "network", "Wi-Fi", "network-wireless", build)
    page.use_tabs(made[0])
    return page


def ds4_page(app):
    mod, core = load_ds4()
    if not mod:
        return Embedded(app, "controller", "Controller", "input-gaming",
                        lambda: missing_page("Controller", "The DS4 Hub add-on", "In the Tech Station folder:  bash install.sh --with ds4-hub"))
    app.embeds["ds4_core"] = core

    def build():
        css = getattr(mod, "CSS", None)
        if css:  # its own sheet for the bits only DS4 Hub uses (pad drawing, chips, drop zone)
            from gi.repository import Gdk
            prov = Gtk.CssProvider()
            prov.load_from_data(css)
            Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                                     Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        hub = mod.Hub(app)
        app.embeds["ds4_win"] = hub
        outer = hub.get_child()
        hub.remove(outer)
        chip = getattr(hub, "chip", None)
        if chip and chip.get_parent():
            chip.get_parent().remove(chip)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        top = Gtk.Box(spacing=10)
        top.set_margin_start(22)
        top.set_margin_end(22)
        top.set_margin_top(16)
        top.set_margin_bottom(6)
        top.pack_start(ui.label("Controller", "h1"), False, False, 0)
        if chip:
            top.pack_start(chip, False, False, 6)
        top.pack_end(Gtk.StackSwitcher(stack=hub.stack), False, False, 0)
        box.pack_start(top, False, False, 0)
        box.pack_start(outer, True, True, 0)
        box.show_all()
        try:  # the engine is a user service; make sure it's up like DS4 Hub's own window does
            if not core.ask("status"):
                subprocess.Popen(["systemctl", "--user", "start", "ds4-hub"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:  # noqa: BLE001
            pass
        return box
    try:
        return Embedded(app, "controller", "Controller", "input-gaming", build)
    except Exception as e:  # noqa: BLE001
        err = str(e)
        return Embedded(app, "controller", "Controller", "input-gaming",
                        lambda: missing_page("Controller", "DS4 Hub", f"Error: {err}"))
