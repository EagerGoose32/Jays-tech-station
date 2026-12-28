"""The privacy dashboard's checks and score, and the door that doesn't ask for a password. No windows, changes nothing."""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "app"))
import audit  # noqa: E402
import netcheck  # noqa: E402
import sysutil as su  # noqa: E402


def script(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), os.path.join(ROOT, "root", name))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    sys.dont_write_bytecode, old = True, sys.dont_write_bytecode
    try:
        loader.exec_module(m)
    finally:
        sys.dont_write_bytecode = old
    return m


def says(answers):
    """su.run that knows these commands ({start of the command: output}) and fails for the rest."""
    def run(cmd, timeout=10, **_k):
        line = " ".join(cmd)
        best = max((k for k in answers if line.startswith(k)), key=len, default=None)
        return (0, answers[best], "") if best is not None else (1, "", "no")
    return mock.patch.object(su, "run", run)


class Score(unittest.TestCase):
    ALL_ON = {s.id: True for s in audit.SWITCHES}

    def test_everything_right_is_100_and_nothing_else_is(self):
        ok = [audit.row("vpn", "network", "ok", "", "", 10)]
        self.assertEqual(audit.tally(ok, self.ALL_ON)["score"], 100)
        for s in audit.SWITCHES:
            if s.weight:
                r = audit.tally(ok, {**self.ALL_ON, s.id: False})
                self.assertLess(r["score"], 100, s.id)
                self.assertGreater(r["points"][s.id], 0)

    def test_couldnt_check_is_neither_good_nor_bad(self):
        r = audit.tally([audit.row("disk", "people", "unknown", "", "", 12)], self.ALL_ON)
        self.assertEqual((r["score"], r["skipped"]), (100, 1))
        few = audit.tally([audit.row("disk", "people", "unknown", "", "", 12)], {"recent": True})
        self.assertIsNone(few["score"])
        self.assertIsNone(audit.tally([], {})["score"])

    def test_a_red_one_caps_it(self):
        r = audit.tally([audit.row("autologin", "people", "bad", "", "", 1)], self.ALL_ON)
        self.assertLessEqual(r["score"], 69)

    def test_a_check_that_trips_is_unknown_not_ok(self):
        def boom():
            raise RuntimeError("x")
        with mock.patch.object(audit, "LOOKS", [("Disk", "people", 12, boom)]), mock.patch.object(audit, "SWITCHES", []):
            self.assertEqual(audit.run_all()["rows"][0]["level"], "unknown")


class Looks(unittest.TestCase):
    ROUTE = {"ip -j route get 1.1.1.1": '[{"dev":"proton0"}]',
             "ip -j addr": json.dumps([{"ifname": "wlp3s0", "addr_info": [{"local": "192.168.1.9"}]},
                                       {"ifname": "proton0", "addr_info": [{"local": "10.2.0.2"}]}])}

    def around(self, ss):
        with says({**self.ROUTE, "ss": ss}):
            return audit.around_vpn()

    def test_who_goes_around_the_vpn(self):
        lines = ('tcp ESTAB 0 0 10.2.0.2:5000 93.184.216.34:443 users:(("firefox",pid=1,fd=3))\n'
                 'tcp ESTAB 0 0 192.168.1.9:5001 93.184.216.34:443 users:(("qbittorrent",pid=2,fd=3))\n'
                 'tcp ESTAB 0 0 [::ffff:192.168.1.9]:5002 [::ffff:93.184.216.34]:443 users:(("qbittorrent",pid=2,fd=4))\n'
                 'tcp ESTAB 0 0 192.168.1.9%wlp3s0:5003 93.184.216.34:443\n'
                 'tcp ESTAB 0 0 192.168.1.9:5004 192.168.1.1:80 users:(("printer",pid=3,fd=3))\n'
                 'tcp LISTEN 0 0 192.168.1.9:22 0.0.0.0:*\n'
                 'udp ESTAB 0 0 192.168.1.9:5005 93.184.216.34:1194 users:(("openvpn",pid=4,fd=3))\n')
        self.assertEqual(self.around(lines), {"qbittorrent": 2, "a system program": 1})
        self.assertEqual(self.around(""), {})

    def test_no_vpn_means_no_answer(self):
        with says({"ip -j route get 1.1.1.1": '[{"dev":"wlp3s0"}]'}):
            self.assertIsNone(audit.look_around_vpn())

    def test_disk(self):
        for types, level in (("lvm\ncrypt\npart\ndisk\n", "ok"), ("part\ndisk\n", "warn")):
            with says({"findmnt -no FSTYPE": "ext4\n", "findmnt -no SOURCE": "/dev/sda2[/@home]\n", "lsblk": types}):
                self.assertEqual(audit.look_disk()["level"], level)
        with says({"findmnt -no FSTYPE": "zfs\n", "findmnt -no SOURCE": "rpool/home\n"}):
            self.assertRaises(OSError, audit.look_disk)

    def test_your_name_in_the_pcs_name(self):
        for host, level in (("jays-pc", "ok"), ("sam-laptop", "warn"), ("the-mothership", "ok"), ("Rivera-PC", "warn")):
            with says({"getent": "sam:x:1000:1000:Sam Rivera,,,:/home/sam:/bin/bash"}), \
                    mock.patch.object(audit.socket, "gethostname", return_value=host), \
                    mock.patch.object(audit.getpass, "getuser", return_value="sam"):
                self.assertEqual(audit.look_pc_name()["level"], level, host)

    def test_flatpaks(self):
        with says({"flatpak list": "org.a.One\norg.b.Two\n", "flatpak info --show-permissions org.a.One": "filesystems=xdg-music;home:ro;\n",
                   "flatpak info --show-permissions org.b.Two": "filesystems=xdg-download;\n"}), \
                mock.patch.object(audit.shutil, "which", return_value="/usr/bin/flatpak"):
            self.assertIn("1 of 2", audit.look_flatpaks()["title"])


class Switches(unittest.TestCase):
    def by_id(self, sid):
        return next(s for s in audit.SWITCHES if s.id == sid)

    def test_desktop_settings_go_both_ways(self):
        store = {("org.cinnamon.desktop.privacy", "remember-recent-files"): "true",
                 ("org.cinnamon.desktop.session", "idle-delay"): "uint32 1800"}

        def run(cmd, timeout=10, **_k):
            key = (cmd[2], cmd[3])
            if cmd[1] == "set":
                store[key] = cmd[4]
            return (0, store[key] + "\n", "") if key in store else (1, "", "No such schema")
        conf = {}
        with mock.patch.object(su, "run", run), mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "X-Cinnamon"}), \
                mock.patch.object(su, "conf_get", lambda k, d=None: conf.get(k, d)), mock.patch.object(su, "conf_set", conf.__setitem__):
            recent, idle = self.by_id("recent"), self.by_id("idle")
            self.assertEqual((recent.get(), idle.get(), self.by_id("lock").get()), (False, False, None))
            recent.set(True), idle.set(True)
            self.assertEqual((recent.get(), idle.get()), (True, True))
            recent.set(False), idle.set(False)
            self.assertEqual(store[("org.cinnamon.desktop.privacy", "remember-recent-files")], "true")
            self.assertEqual(store[("org.cinnamon.desktop.session", "idle-delay")], "1800")

    def test_home_folder(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(su, "HOME", d):
            os.chmod(d, 0o755)
            s = self.by_id("home")
            self.assertFalse(s.get())
            s.set(True)
            self.assertTrue(s.get())
            self.assertEqual(os.stat(d).st_mode & 0o777, 0o750)

    def test_every_admin_switch_is_a_helper_action(self):
        with open(os.path.join(ROOT, "root", "jays-tech-station-helper"), encoding="utf-8") as f:
            text = f.read()
        for s in audit.SWITCHES:
            if s.admin:
                self.assertIn(f'verb == "{s.id}"', text)

    def test_safety_page_knows_about_the_made_up_address(self):
        with says({"nmcli": "\n"}), mock.patch.object(su, "exists", return_value=True):
            self.assertEqual(netcheck.check_mac({"con": "Cafe"})["level"], "ok")


class NoPassword(unittest.TestCase):
    NEVER = ("write-iso", "ventoy", "format", "wipe", "rescue", "f3probe", "net-sniff", "net-read", "net-capture", "net-watch", "net-set",
             "wifi-monitor", "key-scan", "key-remap", "mouse-access", "flipper-access", "hid-access", "tool-install", "tool-remove", "tool-refresh", "timeshift-create", "boot-windows",
             "windows-safeboot-clear", "restore", "everyday", "wifi-listen-only")

    def test_the_app_and_the_door_agree(self):
        self.assertEqual(script("jays-tech-station-everyday").EVERYDAY, su.EVERYDAY)

    def test_what_must_always_ask(self):
        door = script("jays-tech-station-everyday")
        with mock.patch.object(door.os, "execv") as go, mock.patch("builtins.print"):
            for verb in self.NEVER:
                self.assertNotIn(verb, door.EVERYDAY)
                self.assertEqual(door.main([verb, "on"]), 1)
            for bad in ([], ["firewall", "off"], ["firewall"], ["firewall", "on", "x"], ["wifi-address", "off"], ["--help"]):
                self.assertEqual(door.main(bad), 1)
            go.assert_not_called()
            door.main(["firewall", "on"])
            go.assert_called_once_with(door.HELPER, [door.HELPER, "firewall", "on"])

    def test_every_helper_action_is_sorted(self):
        """A new helper action has to be put in one list or the other on purpose."""
        import re
        with open(os.path.join(ROOT, "root", "jays-tech-station-helper"), encoding="utf-8") as f:
            text = f.read()
        verbs = set(re.findall(r'verb == "([a-z0-9-]+)"', text))
        for group in re.findall(r"verb in \(([^)]*)\)", text):
            verbs |= set(re.findall(r'"([a-z0-9-]+)"', group))
        self.assertEqual(verbs, set(su.EVERYDAY) | set(self.NEVER))

    def test_the_app_only_uses_it_when_you_said_so(self):
        for on in (False, True):
            with mock.patch.object(su, "everyday_on", return_value=on):
                self.assertEqual(su.as_root("firewall", "on")[1], su.EVERYDAY_HELPER if on else su.HELPER)
                self.assertEqual(su.as_root("firewall", "off")[1], su.HELPER)
                self.assertEqual(su.as_root("wipe", "/dev/sdb")[1], su.HELPER)

    def test_the_rule_names_one_person_and_one_action(self):
        h = script("jays-tech-station-helper")
        with tempfile.TemporaryDirectory() as d:
            h.EVERYDAY_RULE, h.EVERYDAY_OLD = os.path.join(d, "x.rules"), os.path.join(d, "none", "x.pkla")
            h.SAVE_DIR, h.EVERYDAY_FOR = d, os.path.join(d, "everyday")
            import pwd

            def user(name):
                return mock.patch.object(pwd, "getpwuid", return_value=mock.Mock(pw_name=name))
            with mock.patch("builtins.print"):
                for uid, name in (("0", "root"), ("", "sam"), ("1000", 'x"||true||"')):
                    with mock.patch.dict(os.environ, {"PKEXEC_UID": uid}), user(name):
                        self.assertRaises(SystemExit, h.everyday, True)
                        self.assertFalse(os.path.exists(h.EVERYDAY_RULE))
                with mock.patch.dict(os.environ, {"PKEXEC_UID": "1000"}), user("sam"):
                    h.everyday(True)
                with open(h.EVERYDAY_RULE) as f:
                    text = f.read()
                self.assertIn('subject.user == "sam"', text)
                self.assertIn("jaystechstation.everyday", text)
                self.assertNotIn("jaystechstation.helper", text)
                self.assertEqual(su.read(h.EVERYDAY_FOR), "sam")
                h.everyday(False)
            self.assertEqual(os.listdir(d), [])


if __name__ == "__main__":
    unittest.main()
