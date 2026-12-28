"""python3 -m unittest discover tests   (no internet: comparing versions, and updating from a pretend GitHub with real git)"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "app"))
import sysutil as su  # noqa: E402
import updates as up  # noqa: E402


def read(*p):
    with open(os.path.join(ROOT, *p)) as f:
        return f.read()


class YourSettings(unittest.TestCase):
    """They're kept in memory between looks, so that must never show."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for k, v in (("CONF_DIR", t.name), ("CONF_PATH", t.name + "/config.json"), ("_conf_read", (None, {})),
                     ("_unsaved", {}), ("_conf_news", [])):
            p = mock.patch.object(su, k, v)
            p.start()
            self.addCleanup(p.stop)

    def test_you_always_get_the_latest(self):
        self.assertEqual(su.conf_get("a", 1), 1)
        for n in range(5):  # the same size, right after each other
            su.conf_set("a", n)
            self.assertEqual(su.conf_get("a"), n)
        with open(su.CONF_PATH, "w") as f:  # another program did it
            f.write('{"a": "other"}')
        self.assertEqual(su.conf_get("a"), "other")
        os.remove(su.CONF_PATH)
        self.assertIsNone(su.conf_get("a"))

    def test_what_you_get_is_yours(self):
        su.conf_set("list", [1, {"x": 2}])
        su.conf_get("list").append(3)
        su.load_conf()["list"][1]["x"] = 9
        self.assertEqual(su.conf_get("list"), [1, {"x": 2}])

    def broken(self, error=OSError(5, "Input/output error")):
        """The file is there, but reading it doesn't work."""
        real = open

        def fake(path, mode="r", *a, **kw):
            if path == su.CONF_PATH and "r" in mode:
                raise error
            return real(path, *([mode, *a]), **kw)
        return mock.patch("builtins.open", fake)

    def on_disk(self):
        with open(su.CONF_PATH) as f:
            return json.load(f)

    def kept(self, why="damaged"):
        return sorted(n for n in os.listdir(su.CONF_DIR) if f".{why}-" in n)

    def restarted(self):
        su._conf_read = None, {}

    def write(self, text):
        with open(su.CONF_PATH, "w") as f:
            f.write(text)

    def test_one_failed_read_wipes_nothing(self):
        self.write('{"names": {"tv": 1}, "theme": "red"}')
        self.assertEqual(su.conf_get("theme"), "red")
        self.write('{"names": {"tv": 1}, "theme": "blue"}')  # changed, so it's read again, and that goes wrong
        with self.broken():
            su.conf_set("names", {**su.conf_get("names", {}), "pc": 2})  # how the pages add to a list
            self.assertEqual(su.conf_get("names"), {"tv": 1, "pc": 2})
            self.assertEqual(self.on_disk_raw(), '{"names": {"tv": 1}, "theme": "blue"}')
            self.assertIn("can't be read", su.conf_check()[0])
            self.assertEqual(su.conf_check(), [])  # said once
        self.assertEqual(su.conf_check(), [])  # it works again: now it's saved
        self.assertEqual(self.on_disk(), {"names": {"tv": 1, "pc": 2}, "theme": "blue"})

    def on_disk_raw(self):
        fd = os.open(su.CONF_PATH, os.O_RDONLY)
        try:
            return os.read(fd, 9999).decode()
        finally:
            os.close(fd)

    def test_unreadable_from_the_start(self):
        self.write('{"names": {"tv": 1}}')
        with self.broken(PermissionError(13, "Permission denied")):
            su.conf_set("names", {**su.conf_get("names", {}), "pc": 2})  # it couldn't know about the tv
            su.conf_set("home_seen", True)
            self.assertTrue(su.conf_get("home_seen"))
            with self.assertRaises(OSError):
                su.save_conf({})
        su.conf_check()
        su.conf_set("a", 1)
        self.assertEqual(self.on_disk(), {"names": {"tv": 1}, "a": 1})

    def test_a_damaged_file_is_kept(self):
        for bad in ('{"names": {"tv"', "", "[1, 2]", "null"):
            with self.subTest(bad):
                self.restarted()
                before = self.kept()
                self.write(bad)
                su.conf_set("a", 1)
                self.assertEqual(self.on_disk(), {"a": 1})
                new = [n for n in self.kept() if n not in before]
                self.assertEqual(len(new), 1)
                with open(os.path.join(su.CONF_DIR, new[0])) as f:
                    self.assertEqual(f.read(), bad)
                self.assertIn(new[0], su.conf_check()[0])

    def test_damaged_while_running_loses_nothing(self):
        su.conf_set("theme", "red")
        self.write('{"theme": ')
        self.assertEqual(su.conf_get("theme"), "red")
        su.conf_set("a", 1)
        self.assertEqual(self.on_disk(), {"theme": "red", "a": 1})
        self.assertIn("still knew", su.conf_check()[0])

    def test_damaged_and_the_drive_is_full(self):
        self.write("{")
        for _ in range(2):
            with mock.patch.object(su, "write_private", side_effect=OSError(28, "No space left on device")), self.assertRaises(OSError):
                su.conf_set("a", 1)
        self.assertEqual(self.on_disk_raw(), "{")
        self.assertEqual(len(self.kept()), 1)

    def test_every_reset_keeps_its_own_copy(self):
        for n in range(2):
            su.save_conf({"n": n})
            su.keep_conf("before-reset")
            su.save_conf({})
        found = []
        for name in self.kept("before-reset"):
            with open(os.path.join(su.CONF_DIR, name)) as f:
                found.append(json.load(f)["n"])
        self.assertEqual(sorted(found), [0, 1])


class Installing(unittest.TestCase):
    """The part of install.sh that writes your settings, run for real in an empty home folder."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home, self.conf = t.name, os.path.join(t.name, ".config", "jays-tech-station", "config.json")
        os.makedirs(os.path.dirname(self.conf))
        self.code = next(c for c in re.findall(r"<<'PY'[^\n]*\n(.*?)\nPY\n", read("install.sh"), re.S) if "source_dir" in c)
        self.args = re.search(r"^/usr/bin/python3 - (.*personal-settings.*) <<'PY'", read("install.sh"), re.M)[1]

    def go(self, extra="", before=""):
        where = {"CONF": os.path.dirname(self.conf), "HERE": os.path.abspath(ROOT), "IMPORT": extra}
        return subprocess.run(["bash", "-c", f"{before}\n{sys.executable} - {self.args}"], input=self.code, text=True, capture_output=True,
                              env={**os.environ, "HOME": self.home, "PYTHONDONTWRITEBYTECODE": "1", **where})

    def write(self, text):
        with open(self.conf, "w") as f:
            f.write(text)

    def now(self):
        with open(self.conf) as f:
            return json.load(f)

    def test_first_time_and_updating(self):
        extra = os.path.join(self.home, "mine.json")
        with open(extra, "w") as f:
            json.dump({"theme": "blue", "notify": {"all": True, "tray": False}, "_note": "x"}, f)
        self.assertEqual(self.go().returncode, 0)
        self.assertEqual(self.now(), {"source_dir": os.path.abspath(ROOT)})
        self.assertEqual(os.stat(self.conf).st_mode & 0o777, 0o600)  # it can hold a token
        self.write('{"theme": "red", "notify": {"all": false}}')
        self.assertEqual(self.go(extra).returncode, 0)
        self.assertEqual(self.now(), {"theme": "red", "notify": {"all": False, "tray": False}, "source_dir": os.path.abspath(ROOT)})

    def test_damaged_settings_are_kept(self):
        self.write('{"theme": "re')
        r = self.go()
        self.assertEqual(r.returncode, 0, r.stderr)
        kept = [n for n in os.listdir(os.path.dirname(self.conf)) if ".damaged-" in n]
        self.assertEqual(len(kept), 1)
        self.assertIn(kept[0], r.stdout)

    def test_unreadable_settings_are_left_alone(self):
        os.mkdir(self.conf)  # can't be read, also not by root
        r = self.go()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("left as they are", r.stderr)
        self.assertTrue(os.path.isdir(self.conf))

    def test_a_full_drive_leaves_them_alone(self):
        self.write(json.dumps({"names": ["x" * 50] * 60}))
        before = self.now()
        self.go(before="ulimit -f 1; trap '' XFSZ")  # nothing over 1 KB can be written
        self.assertEqual(self.now(), before)


class Versions(unittest.TestCase):
    def test_changelog_matches_this_version(self):
        mine = re.search(r'^VERSION = "(.+)"', read("app", "techstation.py"), re.M)[1]
        entries = up.parse(read("CHANGELOG.md"))
        self.assertEqual(entries[0][0], mine, "add this version to the top of CHANGELOG.md")
        self.assertTrue(entries[0][1])
        self.assertEqual(up.newer(entries, mine), [])

    def test_newer(self):
        e = up.parse("# hi\n- not this\n## 3.10.0\n- ten\n## v3.9.1 (today)\n- nine\n- more\n\n## 3.9.0\n- old\n")
        self.assertEqual(up.newer(e, "3.9.0"), [("3.10.0", ["ten"]), ("3.9.1", ["nine", "more"])])  # 10 is more than 9
        self.assertEqual(up.newer(e, "4.0.0"), [])

    def test_the_last_three_you_got(self):
        with tempfile.TemporaryDirectory() as t:
            long = "x" * 900
            with open(t + "/CHANGELOG.md", "w") as f:
                f.write(f"# hi\n## 3.11.0\n- not yet\n## 3.10.0\n- {long}\n## 3.9.1\n- b\n- c\n## 3.9.0\n- d\n## 3.8.0\n- e\n")
            with mock.patch.object(up, "OURS", (t + "/nope", t + "/CHANGELOG.md")):
                self.assertEqual(up.past("3.10.0"), [("3.10.0", [long]), ("3.9.1", ["b", "c"]), ("3.9.0", ["d"])])
                self.assertEqual(up.past("3.8.0"), [("3.8.0", ["e"])])
            with mock.patch.object(up, "OURS", (t + "/nope",)):
                self.assertEqual(up.past("3.10.0"), [])
        mine = re.search(r'^VERSION = "(.+)"', read("app", "techstation.py"), re.M)[1]
        self.assertEqual([len(up.past(mine)), up.past(mine)[0][0]], [3, mine])  # the real one, from this folder
        self.assertIn('cp "$HERE/CHANGELOG.md" "$APP/"', read("install.sh"))  # and once it's installed

    def test_bold_and_odd_letters(self):
        self.assertEqual(up.markup(["**Big** & <small> **too**", "cut **off"]),
                         "  • <b>Big</b> &amp; &lt;small&gt; <b>too</b>\n  • cut off")

    def test_errors(self):
        self.assertIn("online", up.explain(urllib.error.URLError("no route")))
        self.assertIn("404", up.explain(urllib.error.HTTPError("u", 404, "x", {}, None)))


class Home(unittest.TestCase):
    """Each test gets its own empty home folder."""
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = t.name
        for k, v in (("HOME", t.name), ("CONF_DIR", t.name + "/c"), ("CONF_PATH", t.name + "/c/config.json"), ("FAKE", None)):
            p = mock.patch.object(su, k, v)
            p.start()
            self.addCleanup(p.stop)

    def sh(self, cmd):
        env = {**os.environ, "HOME": self.home, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        r = subprocess.run(["bash", "-c", cmd], env=env, cwd=self.home, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr


class Remembering(Home):
    def test_off_until_switched_on(self):
        self.assertFalse(up.auto())

    def test_once_a_day(self):
        self.assertTrue(up.due())
        up.remember(last=int(time.time()))
        self.assertFalse(up.due())
        self.assertTrue(up.due(time.time() + up.EVERY + 1))
        up.remember(last=int(time.time()) + 10 * up.EVERY)   # the clock was wrong back then
        self.assertTrue(up.due())

    def test_waiting_ends_once_updated(self):
        up.remember(found=[("3.9.1", ["x"])])
        self.assertEqual(up.waiting("3.9.0"), [("3.9.1", ["x"])])
        self.assertEqual(up.waiting("3.9.1"), [])


class Updating(Home):
    """A pretend GitHub, whose install.sh just writes down which version it installed and how it was called."""
    def setUp(self):
        super().setUp()
        code, out = self.sh("""set -e; git init -q -b main work; cd work; echo 'echo "v1 $*" > ~/installed' > install.sh; echo a > app
            git add .; git commit -qm 1; cd ..; git clone -q --bare work hub.git; git clone -q hub.git "my folder"
            cd work; echo 'echo "v2 $*" > ~/installed' > install.sh; echo b > app; git commit -qam 2; git push -q ../hub.git main""")
        self.assertEqual(code, 0, out)
        p = mock.patch.object(up, "REPO", self.home + "/hub")
        p.start()
        self.addCleanup(p.stop)

    def installed(self):
        p = os.path.join(self.home, "installed")
        if not os.path.exists(p):
            return None
        with open(p) as f:
            return f.read().strip()

    def test_cloned_folder_pulls(self):
        su.conf_set("source_dir", self.home + "/my folder")
        code, out = self.sh(up.command())
        self.assertEqual((code, self.installed()), (0, "v2 --yes"), out)

    def test_a_branch_you_tried_goes_back_to_main(self):
        """Pulling that branch says "Already up to date", installs the same version, and offers the update again. Forever."""
        for name, how in (("whole", ""), ("only that branch", "--single-branch"), ("shallow", "--depth 1")):
            with self.subTest(name):
                self.sh("""rm -f installed; cd work; git branch -f try HEAD~1; git push -qf ../hub.git try""")
                code, out = self.sh(f"rm -rf tried; git clone -q {how} -b try file://$PWD/hub.git tried")
                self.assertEqual(code, 0, out)
                su.conf_set("source_dir", self.home + "/tried")
                code, out = self.sh(up.command())
                self.assertEqual((code, self.installed()), (0, "v2 --yes"), out)
                self.assertEqual(self.sh("cd tried; git branch --show-current; cat app")[1], "main\nb\n")
                # and from then on it's like any other folder, by hand too
                self.assertEqual(self.sh("cd tried && git pull -q --ff-only")[0], 0)

    def test_a_branch_thats_gone_from_github(self):
        self.sh("cd work; git push -q ../hub.git HEAD~1:refs/heads/try; cd ..; git clone -q -b try hub.git tried; git -C hub.git branch -D try")
        su.conf_set("source_dir", self.home + "/tried")
        code, out = self.sh(up.command())
        self.assertEqual((code, self.installed()), (0, "v2 --yes"), out)

    def test_your_own_commits_are_kept(self):
        su.conf_set("source_dir", self.home + "/my folder")
        self.sh("cd 'my folder'; echo mine > app; git commit -qam mine")
        code, out = self.sh(up.command())
        self.assertNotEqual(code, 0)
        self.assertIsNone(self.installed())
        self.assertEqual(self.sh("cd 'my folder'; git log -1 --format=%s")[1], "mine\n")

    def test_zip_folder_gets_a_clone_beside_it(self):
        self.sh("mkdir jays-tech-station; cp work/install.sh jays-tech-station/; echo mine > jays-tech-station/note")
        self.assertEqual(up.source(), self.home + "/jays-tech-station")
        code, out = self.sh(up.command())
        self.assertEqual((code, self.installed()), (0, "v2 --yes"), out)
        self.assertTrue(os.path.exists(self.home + "/jays-tech-station-git/.git"))
        self.assertTrue(os.path.exists(self.home + "/jays-tech-station/note"))

    def test_folder_gone(self):
        su.conf_set("source_dir", self.home + "/deleted")
        self.assertIsNone(up.source())
        code, out = self.sh(up.command())
        self.assertEqual((code, self.installed()), (0, "v2 --yes"), out)

    def test_your_own_edits_are_kept_and_nothing_is_installed(self):
        su.conf_set("source_dir", self.home + "/my folder")
        self.sh("echo mine > 'my folder/app'")
        code, out = self.sh(up.command())
        self.assertNotEqual(code, 0)
        self.assertIn("Not updated", out)
        self.assertIsNone(self.installed())
        self.assertEqual(self.sh("cat 'my folder/app'")[1], "mine\n")


if __name__ == "__main__":
    unittest.main()
