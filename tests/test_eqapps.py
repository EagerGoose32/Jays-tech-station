"""python3 -m unittest discover tests   (which equalizer app the Audio page uses, and how it talks to it)"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import eqapps  # noqa: E402
import sysutil as su  # noqa: E402

JDSP, EE, PE = eqapps.KNOWN


class Info:
    """A menu entry."""

    def __init__(self, desktop, name, categories=""):
        self.desktop, self.name, self.categories = desktop, name, categories
        self.launched = False

    def get_id(self):
        return self.desktop

    def get_display_name(self):
        return self.name

    def get_categories(self):
        return self.categories

    def should_show(self):
        return True

    def launch(self, _files, _ctx):
        self.launched = True


class Base(unittest.TestCase):
    def setUp(self):
        self.keep = (su.conf_get, su.conf_set, su.have, su.run, su.HOME, eqapps.FLATPAK_DIRS, eqapps.Gio)
        self.conf, self.bins, self.ran, self.answers, self.menu = {}, set(), [], {}, []
        self.tmp = tempfile.TemporaryDirectory()
        su.conf_get = lambda k, d=None: self.conf.get(k, d)
        su.conf_set = self.conf.__setitem__
        su.have = lambda b: b in self.bins
        su.HOME = self.tmp.name
        eqapps.FLATPAK_DIRS = (os.path.join(self.tmp.name, "flatpak"),)
        eqapps.Gio = type("Gio", (), {"AppInfo": type("AppInfo", (), {"get_all": lambda: self.menu})})

        def run(cmd, timeout=10):
            self.ran.append(cmd)
            return self.answers.get(" ".join(cmd), (0, "", ""))
        su.run = run

    def tearDown(self):
        su.conf_get, su.conf_set, su.have, su.run, su.HOME, eqapps.FLATPAK_DIRS, eqapps.Gio = self.keep
        self.tmp.cleanup()

    def flatpak(self, app):
        os.makedirs(os.path.join(self.tmp.name, "flatpak", app.flatpak))

    def preset(self, folder, name):
        d = os.path.join(self.tmp.name, folder, "easyeffects", "output")
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, name), "w").close()


class Choosing(Base):
    def test_automatic(self):
        self.assertIsNone(eqapps.current([], eqapps.installed()))
        self.bins = {"jamesdsp", "easyeffects"}
        here = eqapps.installed()
        self.assertIs(eqapps.current(["alsa_output.pci"], here), JDSP)                    # nothing open: first installed
        self.assertIs(eqapps.current(["alsa_output.pci", "easyeffects_sink"], here), EE)  # the open one wins

    def test_a_pick_sticks(self):
        self.bins = {"jamesdsp", "easyeffects"}
        eqapps.choose("easyeffects")
        self.assertIs(eqapps.current(["jamesdsp_sink"], eqapps.installed()), EE)
        self.bins = {"jamesdsp"}
        self.assertIsNone(eqapps.current([], eqapps.installed()))  # uninstalled since: say so, don't switch by itself
        eqapps.choose(eqapps.NONE)
        self.assertIsNone(eqapps.current(["jamesdsp_sink"], eqapps.installed()))

    def test_any_app(self):
        qp, game = Info("qpaeq.desktop", "Old Equalizer", "AudioVideo;Equalizer;"), Info("game.desktop", "A Game", "Game;")
        self.menu = [qp, game]
        self.assertEqual([a.name for a in eqapps.installed()], ["Old Equalizer"])  # it says it's one; the game doesn't
        picked = eqapps.from_desktop("game.desktop")                               # but you can still pick anything
        eqapps.choose(picked.id)
        now = eqapps.current([], eqapps.installed())
        self.assertEqual((now.name, now.can_presets, now.open()), ("A Game", False, ""))
        self.assertTrue(game.launched)
        self.menu = []
        self.assertIsNone(eqapps.current([], eqapps.installed()))                  # uninstalled since

    def test_picking_a_known_app_from_the_full_list(self):
        self.menu = [Info("com.github.wwmm.easyeffects.desktop", "Easy Effects", "Audio;Equalizer;")]
        self.bins = {"easyeffects"}
        self.assertIs(eqapps.from_desktop("com.github.wwmm.easyeffects.desktop"), EE)
        self.assertEqual(eqapps.installed(), [EE])  # not listed twice

    def test_flatpak(self):
        self.assertIsNone(EE.command())
        self.flatpak(EE)
        self.assertEqual(EE.command(), ["flatpak", "run", "com.github.wwmm.easyeffects"])

    def test_broken_setting(self):
        self.conf["eq_app"] = 7
        self.assertEqual(eqapps.choice(), eqapps.AUTO)


class Talking(Base):
    def test_jamesdsp(self):
        self.bins = {"jamesdsp"}
        self.answers = {"jamesdsp --silent --list-presets": (0, "[info] hi\nBass\n Movie night \n", ""),
                        "jamesdsp --silent --get master_enable": (0, "true\n", ""),
                        "jamesdsp --silent --load-preset Gone": (1, "", "No such preset\n")}
        self.assertEqual(JDSP.presets(), ["Bass", "Movie night"])
        self.assertIs(JDSP.effects_on(), True)
        self.assertEqual((JDSP.load("Bass"), JDSP.load("Gone")), ("", "No such preset"))
        JDSP.set_effects(False)
        self.assertEqual(self.ran[-1], ["jamesdsp", "--silent", "--set", "master_enable=false"])

    def test_easy_effects_presets(self):
        self.bins = {"easyeffects"}
        self.preset(".config", "Seven.json")
        self.preset(".local/share", "eight.json")
        self.preset(".local/share", "notes.txt")
        self.preset(".var/app/com.github.wwmm.easyeffects/data", "Boxed.json")
        self.assertEqual(EE.presets(), ["eight", "Seven"])
        self.bins = set()
        self.flatpak(EE)
        self.assertEqual(EE.presets(), ["Boxed"])  # the Flathub one keeps its own
        self.assertEqual(self.ran, [])             # and never started the app to find out

    def test_easy_effects_on_off(self):
        self.bins = {"easyeffects"}
        for said, on in (("1", False), ("0", True), ("2", True), ("", None)):
            self.answers["easyeffects --bypass 3"] = (0, said + "\n", "")
            self.assertIs(EE.effects_on(), on)
        EE.set_effects(True)
        self.assertEqual(self.ran[-1], ["easyeffects", "--bypass", "2"])
        EE.set_effects(False)
        self.assertEqual(self.ran[-1], ["easyeffects", "--bypass", "1"])


if __name__ == "__main__":
    unittest.main()
