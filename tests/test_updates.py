"""python3 -m unittest discover tests   (no internet: comparing versions, and updating from a pretend GitHub with real git)"""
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
        for k, v in (("CONF_DIR", t.name), ("CONF_PATH", t.name + "/config.json"), ("_conf_read", (None, {}))):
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
