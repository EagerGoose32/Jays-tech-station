"""python3 -m unittest discover tests   (Settings: the ways into it and back, and its sections. Needs a screen; skipped without one)"""
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import test_fullscreen as F  # noqa: E402
import test_home_window as T  # noqa: E402

if T.SCREEN:
    from gi.repository import Gdk, Gtk

    import padnav
    import search
    import sysutil as su
    import techstation as ts
    import ui
    import updates
    from pages import settings as sp
    from pages.toolbox import ToolboxPage

# Everything you could set when it was one long page (3.89). Taking one away or giving it another name should be on purpose
ALL = """Check GitHub automatically|Text size|Strong contrast|Less movement and flicker|Subtitles on the TV|Start at login|Keep running in the tray|Open on
Don't ask for everyday settings|Your name|Different hellos|A line a day|Sharp instead of kind|Weather|Now playing|Media tab|TV tab|TV setup|TV channels of your own
Play this when…|Lab tab|Ask tab|Albums when it's quiet|Connected devices|The cover lights the room|Volume with the music|Volume and brightness|Screen moods
Movies and shows|Keep Kodi up to date|Posters play on|Movies fill the screen|Come back after a movie|Plugged-in drives|Phone Keys reminder|“What do you need?”
Page list beside pages|Compact page list|Control Tech Station with it|The ring glides|Accent color|Open full screen|Bigger on a full screen|Show notifications
Repair kit folder|Backups started / finished|Memory is almost full|New version of Tech Station"""
BUTTONS = """Check now|Send a test|Edit home…|Reset…|Save a copy…|Load a copy…|Reset all settings…|Read the README|Open settings folder|Run it…|Restart|Look now"""


@unittest.skipUnless(T.SCREEN, "needs a screen")
class WaysIn(unittest.TestCase):
    """The real window around some empty pages."""
    setUp, key = F.Full.setUp, F.Full.key

    def here(self):
        return self.win.stack.get_visible_child_name()

    def lit(self, b):
        return b.get_style_context().has_class("here")

    def comma(self):
        return self.key(Gdk.KEY_comma, Gdk.ModifierType.CONTROL_MASK)

    def test_the_gear_brings_you_back(self):
        w = self.win
        for start in ("drives", "media", "home"):
            w.show_page(start)
            self.assertFalse(self.lit(w.gear) or self.lit(w.side_set))
            self.assertEqual(w.gear.get_tooltip_text(), "Settings (Ctrl+,)")
            w.gear.clicked()
            self.assertEqual(self.here(), "settings")
            self.assertTrue(self.lit(w.gear) and self.lit(w.side_set))
            self.assertIn(f"Back to {start}", w.gear.get_tooltip_text())
            w.show_page("settings")  # asked for again: that's still not where you came from
            w.gear.clicked()
            self.assertEqual(self.here(), start)

    def test_the_keyboard(self):
        self.win.show_page("drives")
        self.assertFalse(self.key(Gdk.KEY_comma))  # you're just typing one
        self.assertTrue(self.comma())
        self.assertEqual(self.here(), "settings")
        self.assertTrue(self.comma())
        self.assertEqual(self.here(), "drives")

    def test_from_the_search_results(self):
        """The gear goes to Settings, also if that's the page behind what you're looking for."""
        w = self.win
        w.show_page("settings")
        w.find.set_text("drives")
        w._find_changed()
        self.assertEqual(w.view.get_visible_child_name(), "results")
        w.gear.clicked()
        self.assertEqual((self.here(), w.view.get_visible_child_name(), w.find.get_text()), ("settings", "pages", ""))

    def test_the_page_list_has_it(self):
        w = self.win
        w.show_page("drives")
        self.assertTrue(w.side_set.get_mapped())
        w.side_set.clicked()
        self.assertEqual(self.here(), "settings")
        w.show_list(False)
        self.assertFalse(w.side_set.get_mapped())  # the gear is still there

    def test_started_on_settings(self):
        """Nowhere to go back to: then it's Home."""
        self.win._before = None
        self.win.stack.set_visible_child_name("settings")
        self.win._before = None
        self.win.gear.clicked()
        self.assertEqual(self.here(), "home")


@unittest.skipUnless(T.SCREEN, "needs a screen")
class Sections(unittest.TestCase):
    """The real Settings and Tools, in the real window, with settings and folders that aren't yours."""

    def setUp(self):
        self.store, self.said, home = {"tray": True}, [], tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        for obj, name, new in ((su, "conf_get", lambda k, d=None: self.store.get(k, d)), (su, "conf_set", self.store.__setitem__),
                               (su, "repair_dir", lambda *a: os.path.join(home.name, *a)), (sp, "data_places", lambda: [("Settings", home.name)]),
                               (sp, "autostart_on", lambda: True), (sp, "set_autostart", self.said.append), (su, "everyday_on", lambda: True),
                               (su, "helper", lambda *a: self.said.append(a)), (ToolboxPage, "refresh", lambda _s: None), (updates, "past", lambda _v: [("3.1.0", "- One thing")])):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        app = self.app = Gtk.Application()
        app.say, app.keeper, app.win, app.set_tray = lambda text: None, None, None, self.said.append
        app.restart = app.notify = lambda *_: None
        app.pages = []
        for pid in ("home", "media", "drives"):
            p = ui.Page(app)
            p.id, p.title, p.door, p.fill = pid, pid, {}, lambda: None
            app.pages.append(p)
        self.page = sp.SettingsPage(app)
        self.tools = ToolboxPage(app)
        self.page.take_tools(self.tools)
        app.pages.append(self.page)
        app.page = lambda pid: next((p for p in app.pages if p.id == pid), None)
        ui.install_css()
        app.win = self.win = ts.Window(app)
        app.open_page = self.win.show_page
        self.addCleanup(self.win.destroy)
        self.addCleanup(self.page.hidden)
        self.win.show_page("drives")

    def here(self):
        return self.page.tabs.get_visible_child_name()

    def test_every_section_is_in_the_list_and_on_the_page(self):
        keys = [k for k, *_ in sp.SECTIONS]
        self.assertEqual([self.page.tabs.child_get_property(c, "name") for c in sorted(self.page.tabs.get_children(), key=lambda c: self.page.tabs.child_get_property(
            c, "position"))], keys)
        self.assertEqual(list(self.page.own_list.rows), keys)
        for _k, icon, *_ in sp.SECTIONS:
            self.assertTrue(os.path.exists(os.path.join(ui.ICON_DIR, icon + ".svg")), icon)

    def test_nothing_got_lost(self):
        found = {e["text"] for e in search.crawl([self.page])}
        self.assertEqual([x for x in "|".join((ALL.replace("\n", "|"), BUTTONS)).split("|") if x not in found], [])

    def test_looking_changes_nothing(self):
        self.win.show_page("settings")
        for k, *_ in sp.SECTIONS:
            self.page.open_section(k)
            T.until(lambda: False, 0.05)
        self.assertEqual({k: v for k, v in self.store.items() if k != "last_page"}, {"tray": True})
        self.assertEqual(self.said, [])

    def test_a_switch_is_kept(self):
        self.page.sw_calm.set_active(True)
        self.assertIs(self.store["calm"], True)
        self.page.sw_calm.set_active(False)
        self.assertIs(self.store["calm"], False)
        self.page.sw_login.set_active(False)
        self.assertEqual(self.said, [False])

    def test_the_list_beside_it(self):
        w = self.win
        w.show_list(False)
        self.assertFalse(w.side_box.get_visible())
        w.gear.clicked()
        self.assertTrue(self.page.own_list.get_mapped())  # always there, or you couldn't get to the other sections
        self.assertFalse(w.list_btn.get_visible())
        self.assertEqual(self.page.own_list.back_l.get_text(), "Back to drives")
        self.page.own_list.list.emit("row-activated", self.page.own_list.rows["pad"])
        self.assertEqual(self.here(), "pad")
        self.page.own_list.back.clicked()
        self.assertEqual(w.stack.get_visible_child_name(), "drives")
        self.assertFalse(w.side_box.get_visible() or self.page.own_list.get_mapped())
        w.show_list(True)
        self.assertEqual(w.side_box.get_visible_child_name(), "pages")

    def test_links(self):
        w = self.win
        for link, there, kept in (("settings:about", "about", "settings"), ("toolbox", "toolbox", "toolbox"), ("settings", "look", "settings"),
                                  ("settings:gone", "look", "settings"), ("settings:data", "data", "settings"), ("drives:x", "data", "drives")):
            w.show_page(link)
            self.assertEqual((self.here(), self.store["last_page"]), (there, kept), link)
            self.assertIs(self.page.own_list.list.get_selected_row(), self.page.own_list.rows[there])
        w.show_page("settings")  # the section you left it on
        self.assertEqual(self.here(), "data")

    def test_search_opens_the_section(self):
        for text, there in (("Accent color", "look"), ("Repair kit folder", "data"), ("Add-ons", "toolbox")):
            hit = next(e for e in search.crawl([self.page]) if e["text"] == text)
            self.assertTrue(hit["crumb"].startswith("Settings › "), hit["crumb"])
            search.reveal(self.win, hit)
            self.assertEqual((self.win.stack.get_visible_child_name(), self.here()), ("settings", there))

    def test_the_controller_goes_through_them(self):
        nav = padnav.Nav(self.app)
        nav.win = self.win
        self.win.show_page("settings")
        nav._tab(1)
        self.assertEqual(self.here(), "home")
        nav._tab(-1)
        nav._tab(-1)
        self.assertEqual(self.here(), "about")

    def test_a_new_version_shows_in_the_list(self):
        for new in ([("99.0", "- Hi")], []):
            with mock.patch.object(updates, "waiting", lambda _v, new=new: new):
                self.page.fill_updates()
            self.assertEqual(self.page.own_list.badge.get_visible(), bool(new))

    def test_without_the_tools_page(self):
        """It crashed, and is a plain message now. The rest of Settings still works."""
        page, broken = sp.SettingsPage(self.app), ui.Page(self.app)
        broken.id, broken.body = "toolbox", None
        page.take_tools(broken)
        page.open_section("toolbox")
        page.refresh()
        self.assertEqual(page.tabs.get_visible_child_name(), "toolbox")


if __name__ == "__main__":
    unittest.main()
