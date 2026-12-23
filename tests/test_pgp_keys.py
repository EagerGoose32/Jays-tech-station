"""python3 -m unittest discover tests   (real gpg in a throwaway keyring, no terminal, a stand-in passphrase dialog)"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import pgp  # noqa: E402

DIALOG = """#!/bin/sh
echo "OK ready"
while read -r cmd rest; do
  case "$cmd" in
    GETPIN) %s ;;
    BYE) echo OK; exit 0 ;;
    *) echo OK ;;
  esac
done
"""
ANSWER, CANCEL = 'echo "D not-a-real-passphrase"; echo OK', 'echo "ERR 83886179 Operation cancelled"'


class Recipe(unittest.TestCase):
    def test_both_halves(self):
        r = pgp.rsa_recipe("Jay", "jay@example.com", "rsa4096", "0")
        self.assertIn("Key-Length: 4096", r)
        self.assertIn("Subkey-Usage: encrypt", r)
        self.assertNotIn("Name-Email", pgp.rsa_recipe("Jay", ""))

    def test_name_cant_add_instructions(self):
        self.assertNotIn("\n%no-protection", pgp.rsa_recipe("Jay\n%no-protection", ""))


@unittest.skipUnless(shutil.which("gpg") and shutil.which("gpgconf"), "needs gpg")
class RealKeys(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="ts")
        self.old = os.environ.get("GNUPGHOME")
        os.environ["GNUPGHOME"] = self.home
        self.dialog(ANSWER)
        real = pgp.su.run

        def no_terminal(cmd, timeout=10, env=None, input=None):  # like an app opened from the menu
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=input or "",
                               start_new_session=True)
            return p.returncode, p.stdout, p.stderr
        pgp.su.run = no_terminal
        self.addCleanup(setattr, pgp.su, "run", real)

    def dialog(self, answer):
        path = os.path.join(self.home, "dialog")
        with open(path, "w") as f:
            f.write(DIALOG % answer)
        os.chmod(path, 0o700)
        with open(os.path.join(self.home, "gpg-agent.conf"), "w") as f:
            f.write(f"pinentry-program {path}\n")

    def tearDown(self):
        subprocess.run(["gpgconf", "--kill", "gpg-agent"], capture_output=True)
        os.environ.pop("GNUPGHOME") if self.old is None else os.environ.update(GNUPGHOME=self.old)
        shutil.rmtree(self.home, ignore_errors=True)

    def round_trip(self, *args):
        ok, msg = pgp.generate(*args)
        self.assertTrue(ok, msg)
        key = pgp.list_keys(secret=True)[0]["fpr"]
        for signer in (None, key):
            ok, sealed = pgp.encrypt("hi", [key], signer)
            self.assertTrue(ok, sealed)
            self.assertEqual(pgp.decrypt(sealed), (True, "hi"))

    def test_modern(self):
        self.round_trip("Jay", "jay@example.com")
        self.assertEqual(pgp.generate("Jay", "jay@example.com"),
                         (False, "You already have a key with that name and email."))

    def test_rsa(self):
        self.round_trip("Zoë", "", "rsa4096", "0")

    def test_cancel(self):
        self.dialog(CANCEL)
        self.assertEqual(pgp.generate("Jay", ""), (False, "Cancelled, no key was made."))
        self.assertEqual(pgp.list_keys(), [])


if __name__ == "__main__":
    unittest.main()
