"""python3 -m unittest discover tests   (Settings → Tools: the list, reading apt and Flatpak, and what the root helper agrees to. Installs nothing)"""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path[:0] = [os.path.join(ROOT, "app"), HERE]
import gi  # noqa: E402

try:
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    SCREEN = Gtk.init_check(None)[0]
except (ValueError, ImportError):
    SCREEN = False
import privacy  # noqa: E402
import sysutil as su  # noqa: E402
import tools  # noqa: E402

_l = importlib.machinery.SourceFileLoader("ts_helper_tools", os.path.join(ROOT, "root", "jays-tech-station-helper"))
hp = importlib.util.module_from_spec(importlib.util.spec_from_loader("ts_helper_tools", _l))
_l.exec_module(hp)

WEB = "        500 http://archive.ubuntu.com/ubuntu noble/universe amd64 Packages\n"
DISK = "        100 /var/lib/dpkg/status\n"


def pol(name, have, new=None, web=True):
    """What apt-cache policy says about one package."""
    new = have if new is None else new
    t = f"{name}:\n  Installed: {have or '(none)'}\n  Candidate: {new or '(none)'}\n  Version table:\n"
    if new and new != have:
        t += f"     {new} 500\n{WEB}"
    if have:
        t += f" *** {have} 100\n" + (WEB if web and new == have else "") + DISK
    return t


class TheList(unittest.TestCase):
    def test_the_helper_agrees_with_it(self):
        self.assertEqual(sorted(hp.TOOL_PKGS), tools.INSTALLABLE)
        self.assertEqual(sorted(hp.TOOL_REMOVE | hp.TOOL_UPGRADE), tools.REMOVABLE)
        self.assertEqual(sorted(hp.TOOL_UPGRADE), tools.UPDATABLE)
        self.assertFalse(hp.TOOL_UPGRADE & hp.TOOL_PKGS)

    def test_no_surprises(self):
        self.assertIn("john", tools.INSTALLABLE)
        self.assertIn("maltego", tools.INSTALLABLE)
        for bad in ("set", "setoolkit", "metasploit-framework", "beef", "beef-xss", "hydra", "medusa", "gophish", "evilginx2", "mdk4", "wifiphisher", "weevely"):
            self.assertNotIn(bad, tools.INSTALLABLE)
        for ours in ("python3-gi", "network-manager", "pkexec", "git", "gnupg", "kodi", "tcpdump", "earlyoom"):
            self.assertNotIn(ours, tools.REMOVABLE)
        self.assertTrue(all(re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", p) for p in tools.INSTALLABLE))  # never something apt takes for an option

    def test_everything_the_installer_gets_is_on_it(self):
        with open(os.path.join(ROOT, "install.sh"), encoding="utf-8") as f:
            text = f.read()
        want = {p for some in re.findall(r"NEED\+=\(([^)]+)\)", text) for p in some.split()} | {"libmpv2", "libmpv1", "kodi"}
        self.assertGreater(len(want), 25)
        need = {p for t in tools.CATALOG if t["need"] for p in tools.packages(t)}
        self.assertEqual(want - need, set())

    def test_whats_in_it(self):
        self.assertEqual(len(tools.ALL), len(tools.CATALOG) + len(tools.KALI))  # no two the same
        self.assertEqual({t["group"] for t in tools.ALL.values()}, {g for g, _n in tools.GROUPS})
        self.assertGreater(len(tools.KALI), 200)
        for t in tools.KALI:
            self.assertTrue(t["home"].startswith("http") or t["kali"], t["name"])
        names = {p for t in tools.KALI for p in t["pkgs"]}
        self.assertEqual((set(tools.CALLED) | tools.WINDOWS) - names, set())

    def test_search(self):
        def first(q):
            return [t["name"] for t in tools.search(q)]
        self.assertEqual(first("maltego"), ["Maltego"])
        self.assertIn("Maltego", first("open source intelligence"))
        self.assertEqual(first("wifi"), first("Wi-Fi"))
        self.assertGreater(len(first("wifi")), 5)
        self.assertEqual(first("nik")[0], "Nikto")
        self.assertEqual((first(""), first("   "), first("no such thing")), ([], [], []))
        self.assertEqual(first("nmap")[0], "Nmap")  # one of ours, and Kali's too

    def test_by_kind(self):
        def s(have=False, can=""):
            return {"have": have, "can": can}
        states = {t["id"]: s() for t in tools.OFFERED} | {"nmap": s(have=True), "kali:masscan": s(can="apt"), "kali:nikto": s(can="apt"), "kali:hydra": s(can="apt")}
        got = {kind: ([t["id"] for t in here], [t["id"] for t in far]) for kind, here, far in tools.by_kind(states)}
        self.assertEqual(list(got), tools.KINDS)
        self.assertNotIn("Left out", got)
        self.assertEqual((got["Network"][0], got["Websites"][0]), (["kali:masscan", "nmap"], ["kali:nikto"]))
        self.assertIn("kali:burpsuite", got["Websites"][1])
        self.assertFalse(any(i in here + far for here, far in got.values() for i in ("johnny", "kali:hydra")))  # nowhere to get it; left out
        self.assertEqual(sum(len(here) + len(far) for here, far in got.values()), len([t for t in tools.OFFERED if t["group"] == "kali"]) + 1)
        self.assertEqual([(kind, len(here), len(far)) for kind, here, far in tools.by_kind(states, "nikto")], [("Websites", 1, 0)])
        self.assertEqual((tools.by_kind({}), tools.by_kind(states, "no such thing")), ([], []))


class Looking(unittest.TestCase):
    def setUp(self):
        self.store, self.said, self.bins = {}, {}, {}
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        for obj, name, new in ((su, "conf_get", lambda k, d=None: self.store.get(k, d)), (su, "conf_set", self.store.__setitem__), (su, "HOME", home.name),
                               (su, "run", self.run_), (tools, "find", lambda n: self.bins.get(n))):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.home = home.name

    def run_(self, cmd, timeout=10, env=None, **_k):
        if cmd[:2] == ["apt-cache", "policy"]:
            self.assertEqual(env["LC_ALL"], "C")
            return 0, self.said.get("apt", ""), ""
        return self.said.get(" ".join(cmd[:2]), (127, "", ""))

    def test_policy(self):
        got = tools.parse_policy(pol("john", "1.9.0-2", "1.9.0-3") + pol("nmap", "7.94") + pol("maltego", "4.11.1", web=False) + pol("hashcat", "", "6.2.6") + pol("johnny", ""))
        self.assertEqual(got, {"john": ("1.9.0-2", "1.9.0-3", True), "nmap": ("7.94", "7.94", True), "maltego": ("4.11.1", "4.11.1", False),
                               "hashcat": ("", "6.2.6", True), "johnny": ("", "", False)})

    def test_how_each_one_is_doing(self):
        self.said["apt"] = pol("john", "1.9.0-2", "1.9.0-3") + pol("nmap", "7.94") + pol("maltego", "4.11.1", web=False) + pol("hashcat", "", "6.2.6") + \
            pol("xvfb", "2:21.1") + pol("xauth", "", "1:1.1") + pol("policykit-1", "0.105") + pol("pkexec", "")
        self.bins = {"scrcpy": "/usr/local/bin/scrcpy", "flatpak": "/usr/bin/flatpak"}
        self.said["flatpak list"] = 0, "tv.kodi.Kodi\t21.2\tsystem\tflathub\norg.fooyin.fooyin\t0.9\tuser\tflathub\n", ""
        s = tools.scan()
        self.assertEqual([(s[i]["have"], s[i]["how"], s[i]["new"], s[i]["can"]) for i in ("john", "nmap", "hashcat", "johnny", "scrcpy", "kodi", "kali:maltego")],
                         [(True, "apt", "1.9.0-3", ""), (True, "apt", "", ""), (False, "", "", "apt"), (False, "", "", ""), (True, "hand", "", ""), (True, "flatpak", "", ""),
                          (True, "hand", "", "")])
        self.assertTrue(s["pkexec"]["have"])  # by its older name
        self.assertEqual((s["xvfb"]["have"], s["xvfb"]["part"], s["xvfb"]["can"]), (False, True, "apt"))
        self.assertEqual(s["openrgb"]["can"], "flatpak")
        self.assertNotIn("espeak", s)  # no DS4 Hub here
        os.makedirs(self.home + "/.local/share/ds4-hub/app")
        open(self.home + "/.local/share/ds4-hub/app/hub.py", "w").close()
        self.assertIn("espeak", tools.scan())
        # and what would run
        go = lambda i, do: tools.step(tools.ALL[i], s[i], do)  # noqa: E731
        self.assertEqual(go("john", "update"), ("helper", ["tool-install", "john", "upgrade"]))
        self.assertEqual(go("pkexec", "reinstall"), ("helper", ["tool-install", "policykit-1", "reinstall"]))
        self.assertEqual(go("xvfb", "install"), ("helper", ["tool-install", "xvfb", "xauth"]))
        self.assertEqual(go("john", "remove"), ("helper", ["tool-remove", "john"]))
        self.assertIsNone(go("pkexec", "remove"))
        self.assertEqual(go("kodi", "update")[1], ["flatpak", "update", "-y", "--noninteractive", "tv.kodi.Kodi"])
        self.assertIn("--user", go("fooyin", "remove")[1])
        self.assertIsNone(go("scrcpy", "update"))  # not ours to touch
        self.assertFalse(tools.removable(tools.ALL["kodi"], s["kodi"]))
        steps, ids = tools.all_updates(s)
        self.assertEqual((steps, ids), ([("helper", ["tool-install", "john", "upgrade"])], ["john"]))
        steps, ids = tools.all_missing(s)
        self.assertEqual((steps[0][1][0], steps[0][1].count("xauth"), "hashcat" in steps[0][1], "johnny" in ids), ("tool-install", 1, False, False))

    def test_newer_ones_from_the_makers(self):
        self.said["apt"] = pol("maltego", "4.11.1", web=False)
        asked = []

        def ask(url, most=0):
            asked.append(url)
            return url, "<h2>maltego</h2><p><strong>version</strong>: 4.13.0 <span>arch: all</span>"
        with mock.patch.object(tools, "_ask", ask), mock.patch.object(privacy, "why_not", lambda s=None: ""):
            self.assertEqual(tools.look_online({k: v for k, v in tools.scan().items() if k == "kali:maltego"}), [])
        self.assertEqual(asked, ["https://www.kali.org/tools/maltego/"])
        s = tools.scan()["kali:maltego"]
        self.assertEqual((s["how"], s["new"]), ("hand", "4.13.0"))
        self.assertEqual(tools.all_updates({"kali:maltego": s}), ([], []))  # that one you get yourself
        self.said["apt"] = pol("maltego", "4.13.0", web=False)
        self.assertEqual(tools.scan()["kali:maltego"]["new"], "")  # you got it
        tools.forget("kali:maltego")
        self.assertEqual(self.store["tools_checked"]["new"], {})

    def test_left_out_unless_you_have_it(self):
        self.said["apt"] = pol("hydra", "", "9.5") + pol("metasploit-framework", "6.4.1", "6.4.9") + pol("medusa", "2.2")
        s = tools.scan()
        self.assertEqual([(s[i]["have"], s[i]["can"], s[i]["new"], s[i]["again"]) for i in ("kali:hydra", "kali:metasploit-framework", "kali:medusa")],
                         [(False, "", "", False), (True, "", "6.4.9", False), (True, "", "", False)])
        self.assertEqual(tools.all_updates(s)[0], [("helper", ["tool-install", "metasploit-framework", "upgrade"])])
        self.assertTrue(tools.removable(tools.ALL["kali:medusa"], s["kali:medusa"]))
        self.assertEqual(tools.search("hydra"), [])

    def test_offline_means_offline(self):
        self.store["net_mode"] = "off"
        with self.assertRaises(privacy.Blocked):
            tools.look_online({})

    def test_versions(self):
        self.assertEqual([tools.short(v) for v in ("7:6.1.1-3ubuntu5", "1:1.7-5", "7.94+git2023-3", "v1.1.07", "")], ["6.1.1", "1.7", "7.94", "1.1.07", ""])
        self.assertEqual(tools.change("1:1.7-5", "1:1.8-1"), "1.7 → 1.8")
        self.assertEqual(tools.change("1:1.7-5", "1:1.7-6"), "1:1.7-5 → 1:1.7-6")
        self.assertTrue(tools.newer("1.1.10", "1.1.07"))
        self.assertFalse(tools.newer("4.13.0", "4.13.0-1") or tools.newer("4.9", "4.13.0") or tools.newer("2.0", "2") or tools.newer("", "1") or tools.newer("1", ""))
        self.assertEqual(tools.parse_version("Nmap version 7.94 ( https://nmap.org )"), "7.94")
        self.assertEqual(tools.parse_version("no numbers here"), "")


class TheHelper(unittest.TestCase):
    """The part that runs as administrator, with a pretend apt."""

    def go(self, *args, sim="", rc=0, says=""):
        ran, out = [], io.StringIO()

        class P:
            def __init__(self, cmd, **_k):
                ran.append([a for a in cmd[len(hp.APT):]])
                self.stdout = io.StringIO(says)

            def wait(self):
                return rc
        with mock.patch.object(hp.subprocess, "Popen", P), mock.patch.object(hp.os, "geteuid", lambda: 0), mock.patch.object(sys, "stdout", out), \
                mock.patch.object(hp, "run", lambda *a, **k: mock.Mock(returncode=0, stdout=sim, stderr="")), contextlib.suppress(SystemExit):
            hp.main(list(args))
        return ran, out.getvalue().strip().splitlines()[-1]

    def test_install(self):
        self.assertEqual(self.go("tool-install", "nmap")[0], [["install", "--no-remove", "nmap"]])
        self.assertEqual(self.go("tool-install", "nmap", "john", "upgrade")[0], [["install", "--no-remove", "--only-upgrade", "nmap", "john"]])
        self.assertEqual(self.go("tool-install", "nmap", "reinstall")[0], [["install", "--no-remove", "--reinstall", "nmap"]])

    def test_only_whats_on_the_list(self):
        for args in (["hydra"], ["nmap", "hydra"], ["nmap", "hydra", "john"], ["-o", "x"], ["nmap", "--allow-downgrades", "john"], ["reinstall"], ["nmap", "reinstall", "john"], []):
            self.assertEqual(self.go("tool-install", *args)[0], [], args)
        for args in (["network-manager"], ["nmap", "python3-gi"], ["nmap", "upgrade"], []):
            self.assertEqual(self.go("tool-remove", *args)[0], [], args)
        self.assertEqual(self.go("tool-refresh", "x")[0], [])

    def test_left_out_ones_only_update(self):
        self.assertEqual(self.go("tool-install", "metasploit-framework", "nmap", "upgrade")[0], [["install", "--no-remove", "--only-upgrade", "metasploit-framework", "nmap"]])
        for args in (["metasploit-framework"], ["metasploit-framework", "reinstall"], ["nmap", "metasploit-framework"], ["nmap", "hydra", "reinstall"]):
            self.assertEqual(self.go("tool-install", *args)[0], [], args)
        self.assertEqual(self.go("tool-remove", "hydra", sim="Remv hydra [9]\n")[0], [["remove", "hydra"]])

    def test_removing_never_takes_others_along(self):
        ran, said = self.go("tool-remove", "nmap", sim="Remv zenmap [7.94]\nRemv nmap [7.94]\n")
        self.assertEqual((ran, said), ([], "Nothing was removed, because these need it: zenmap."))
        self.assertEqual(self.go("tool-remove", "nmap", sim="Remv nmap [7.94]\n")[0], [["remove", "nmap"]])

    def test_it_says_why(self):
        self.assertIn("other programs", self.go("tool-install", "nmap", rc=100, says="E: Packages need to be removed but remove is disabled.\n")[1])
        self.assertIn("Check for updates", self.go("tool-install", "nmap", rc=100, says="E: Failed to fetch http://x  404  Not Found\n")[1])
        self.assertIn("E: Odd", self.go("tool-install", "nmap", rc=100, says="Reading\nE: Odd\nmore\n")[1])
        self.assertIn("didn't answer", self.go("tool-refresh", says="Err:1 http://x noble\nW: Failed to fetch http://x\n")[1])


@unittest.skipUnless(SCREEN, "needs a screen")
class ThePage(Looking):
    """What you see and press."""

    def setUp(self):
        super().setUp()
        from pages import toolbox
        self.tb, self.asked, self.steps = toolbox, [], []
        self.said["apt"] = pol("john", "1.9.0-2", "1.9.0-3") + pol("nmap", "7.94") + pol("maltego", "4.11.1", web=False) + pol("hashcat", "", "6.2.6") + pol("nikto", "", "2.5")
        for obj, name, new in ((su, "background", lambda work, done=None: done(work()) if done else work()), (privacy, "why_not", lambda s=None: ""),
                               (su, "helper_stream", lambda a, line, done: (self.steps.append(a), line("all good"), done(self.rc))),
                               (toolbox.ui, "confirm", lambda *a, **k: self.asked.append(a[1]) or True), (tools, "look_online", lambda s: [])):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.rc, self.app = 0, mock.Mock()
        self.page = toolbox.ToolboxPage(self.app)
        self.page.refresh()

    test_policy = test_how_each_one_is_doing = test_newer_ones_from_the_makers = test_offline_means_offline = test_versions = test_left_out_unless_you_have_it = None

    def buttons(self, row):
        return [b.get_label() for b in row.buttons.get_children()]

    def test_buttons(self):
        r = self.page.rows
        self.assertEqual([self.buttons(r[i]) for i in ("john", "nmap", "hashcat", "johnny", "kali:maltego", "earlyoom")],
                         [["Open", "Update", "Remove"], ["Open", "Reinstall", "Remove"], ["Install"], [], ["Open", "Its site"], ["Set it up"]])
        self.assertIn("1.9.0-2 → 1.9.0-3", r["john"].state.get_text())

    def test_update(self):
        self.page.act(tools.ALL["john"], "update")
        self.assertEqual((self.asked, self.steps), (["Update John the Ripper?"], [["tool-install", "john", "upgrade"]]))
        self.assertIsNone(self.page.job)
        self.assertIn("all good", self.app.tell.call_args[0][1])

    def test_no_password_stops_it(self):
        self.rc = 126
        self.page.act(tools.ALL["hashcat"], "install")
        self.assertEqual(len(self.steps), 1)
        self.assertIn("Cancelled", self.app.tell.call_args[0][1])

    def test_check(self):
        self.page.check()
        self.assertEqual(self.steps, [["tool-refresh"]])
        self.assertIn("Checked", self.app.tell.call_args[0][1])

    def listed(self):
        return {r.tool["id"]: self.buttons(r) for k in self.page.kinds for r in k.rows}

    def test_kali_by_kind(self):
        kinds = {k.name: k for k in self.page.kinds}
        self.assertEqual(list(kinds), tools.KINDS)
        self.assertEqual(self.listed(), {})  # all folded up
        self.assertEqual(kinds["Websites"].said, f"1 to install · {len(kinds['Websites'].far)} from their maker")
        self.assertIn("1 you have", kinds["Network"].said)
        kinds["Websites"].widget.set_expanded(True)
        got = self.listed()
        self.assertEqual((got["kali:nikto"], got["kali:burpsuite"], next(iter(got))), (["Install"], ["Get it"], "kali:nikto"))
        # installing it leaves the list, and your place in it, as it is
        was = kinds["Websites"].widget
        self.said["apt"] = self.said["apt"].replace(pol("nikto", "", "2.5"), pol("nikto", "2.5"))
        self.page.act(tools.ALL["kali:nikto"], "install")
        self.assertEqual(self.steps, [["tool-install", "nikto"]])
        self.assertEqual(self.listed()["kali:nikto"], ["Open", "Reinstall", "Remove"])
        self.assertIn(was, self.page.hits.get_children())
        self.assertIn("1 you have", kinds["Websites"].said)
        # looking for something and back: the same ones are open
        self.find("ghidra")
        self.assertEqual(self.listed(), {"kali:ghidra": ["Get it"]})
        self.find("")
        self.assertEqual([k.name for k in self.page.kinds if k.widget.get_expanded()], ["Websites"])

    def test_yours_by_category(self):
        g = self.page.groups
        self.assertFalse(any(f.widget.get_expanded() for f in g.values()))
        self.assertEqual(g["security"].said, "2 of 10 installed · 2 missing · 1 update")
        self.assertEqual(g["kali"].said, "1 installed")
        self.assertFalse(g["addons"].widget.get_visible())  # no add-ons here
        g["net"].widget.set_expanded(True)
        self.page.show.set_active_id("new")
        self.assertEqual([i for i, f in g.items() if f.widget.get_visible() and f.widget.get_expanded()], ["security"])
        g["security"].widget.set_expanded(False)
        self.page.refresh()
        self.assertFalse(g["security"].widget.get_expanded())  # looking again doesn't open what you closed
        self.page.show.set_active_id("all")
        self.assertEqual([i for i, f in g.items() if f.widget.get_expanded()], ["net"])

    def find(self, text):
        self.page.find.set_text(text)
        self.page._list()

    def test_finding_and_filtering(self):
        self.find("nikto")
        self.assertEqual(self.listed(), {"kali:nikto": ["Install"]})
        self.find("e")  # too many to fold out
        self.assertEqual(self.listed(), {})
        self.assertGreater(len(self.page.kinds), 5)
        self.find("hydra")
        self.assertIn("can't be installed", self.page.none.get_text())
        self.find("kodi")
        self.assertIn("further down", self.page.none.get_text())
        self.page.show.set_active_id("new")
        self.assertEqual([i for i, r in self.page.rows.items() if r.widget.get_visible()], ["john"])


if __name__ == "__main__":
    unittest.main()
