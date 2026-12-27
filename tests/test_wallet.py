"""python3 -m unittest discover tests   (key derivation and encrypted storage for the Wallet tab)"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import wallet  # noqa: E402

HAS = wallet.available()
GPG = shutil.which("gpg") or shutil.which("gpg2")
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
VECTOR = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"


@unittest.skipUnless(HAS, "bip_utils not installed")
class Keys(unittest.TestCase):
    def test_known_vector(self):
        d = wallet.derive(VECTOR, "bitcoin", count=1)
        self.assertEqual(d["addresses"][0], "1LqBGSKuX5yYUonjxT5qGfpUsXKYYWeabA")  # standard BIP44 m/44'/0'/0'/0/0
        self.assertTrue(d["xpub"].startswith("xpub"))

    def test_each_coin_derives_and_differs(self):
        seen = set()
        for cid, _n, _a in wallet.COINS:
            a = wallet.derive(VECTOR, cid, count=1)["addresses"][0]
            self.assertTrue(a)
            seen.add(a)
        self.assertGreaterEqual(len(seen), 4)  # coins give different addresses
        self.assertTrue(wallet.derive(VECTOR, "ethereum", 1)["addresses"][0].startswith("0x"))

    def test_generate_and_validate(self):
        for n in (12, 24):
            m = wallet.generate_mnemonic(n)
            self.assertEqual(len(m.split()), n)
            self.assertTrue(wallet.validate(m))
        self.assertFalse(wallet.validate("totally not a seed phrase"))
        self.assertFalse(wallet.validate(VECTOR.replace("about", "abandon")))  # bad checksum


@unittest.skipUnless(GPG, "needs gpg")
class RoundTrip(unittest.TestCase):
    def test_encrypt_at_rest_round_trip(self):
        d = tempfile.mkdtemp()
        gh = os.path.join(d, "gh")
        os.makedirs(gh, mode=0o700)
        os.environ["GNUPGHOME"] = gh
        old = wallet.WALLET_DIR
        wallet.WALLET_DIR = os.path.join(d, "wallets")
        try:
            ok, path = wallet.save_encrypted("My BTC", "bitcoin", VECTOR, passphrase="test-pass-123")
            self.assertTrue(ok, path)
            with open(path, encoding="utf-8") as f:
                self.assertIn("BEGIN PGP MESSAGE", f.read())  # it's encrypted, not plaintext
            self.assertNotIn(b"abandon", open(path, "rb").read())
            ok, data = wallet.open_encrypted(path, passphrase="test-pass-123")
            self.assertTrue(ok)
            self.assertEqual((data["mnemonic"], data["coin"]), (VECTOR, "bitcoin"))
            bad, _ = wallet.open_encrypted(path, passphrase="wrong")
            self.assertFalse(bad)
            self.assertEqual(wallet.list_wallets(), [path])
        finally:
            wallet.WALLET_DIR = old
            shutil.rmtree(d, ignore_errors=True)


@unittest.skipUnless(GPG, "needs gpg")
class NeverReplaced(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        gh = os.path.join(self.d, "gh")
        os.makedirs(gh, mode=0o700)
        for p in (mock.patch.dict(os.environ, GNUPGHOME=gh),
                  mock.patch.object(wallet, "WALLET_DIR", os.path.join(self.d, "wallets"))):
            p.start()
            self.addCleanup(p.stop)

    def save(self, label, phrase):
        ok, path = wallet.save_encrypted(label, "bitcoin", phrase, passphrase="p")
        self.assertTrue(ok, path)
        return path

    def phrase(self, path):
        ok, data = wallet.open_encrypted(path, passphrase="p")
        self.assertTrue(ok, data)
        return data["mnemonic"]

    def test_same_name_keeps_both(self):
        paths = [self.save("wallet", p) for p in ("one", "two", "three")]
        self.assertEqual([wallet.wallet_name(p) for p in paths], ["wallet", "wallet 2", "wallet 3"])
        self.assertEqual([self.phrase(p) for p in paths], ["one", "two", "three"])
        self.assertEqual(wallet.list_wallets(), paths)  # in order, and nothing half-saved next to them
        self.assertEqual(len(os.listdir(wallet.WALLET_DIR)), 3)
        self.assertEqual({os.stat(p).st_mode & 0o777 for p in paths}, {0o600})

    def test_names_that_end_up_the_same_keep_both(self):
        for a, b in (("BTC/old", "BTC.old"), ("x" * 40 + "a", "x" * 40 + "b")):
            first, second = self.save(a, "one"), self.save(b, "two")
            self.assertEqual((self.phrase(first), self.phrase(second)), ("one", "two"))

    def test_a_failed_save_touches_nothing(self):
        path = self.save("wallet", "one")

        def dies_halfway(cmd, **_kw):
            with open(cmd[cmd.index("--output") + 1], "w", encoding="utf-8") as f:
                f.write("half")
            return 2, "", "gpg: No space left on device"
        with mock.patch.object(wallet.su, "run", dies_halfway):
            self.assertEqual(wallet.save_encrypted("wallet", "bitcoin", "two"), (False, "gpg: No space left on device"))
        self.assertEqual(os.listdir(wallet.WALLET_DIR), ["wallet.gpg"])
        self.assertEqual(self.phrase(path), "one")

    def test_a_folder_it_cant_use_is_a_message(self):
        with open(wallet.WALLET_DIR, "w", encoding="utf-8"):
            pass
        ok, why = wallet.save_encrypted("wallet", "bitcoin", "one")
        self.assertFalse(ok)
        self.assertIn("wasn't saved", why)


class Uninstall(unittest.TestCase):
    """Runs the real uninstall.sh in a home folder of its own. Everything that reaches outside it (sudo, pkill) does nothing."""

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.conf = os.path.join(self.home, ".config", "jays-tech-station")
        self.bin = os.path.join(self.home, "bin")
        os.makedirs(self.bin)
        for name in ("sudo", "pkill"):
            with open(os.path.join(self.bin, name), "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\nexit 0\n")
            os.chmod(f.name, 0o755)

    def put(self, *parts):
        path = os.path.join(self.conf, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("x")
        return path

    def remove(self, *args):
        env = dict(os.environ, HOME=self.home, XDG_CONFIG_HOME=os.path.join(self.home, ".config"),
                   PATH=self.bin + os.pathsep + os.environ["PATH"])
        r = subprocess.run(["bash", os.path.join(ROOT, "uninstall.sh"), *args], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_all_keeps_wallets_and_says_so(self):
        self.put("config.json")
        self.put("mice", "mine.json")
        self.put(".hidden")
        kept = self.put("wallets", "My BTC.gpg")
        out = self.remove("--all")
        self.assertTrue(os.path.exists(kept))
        self.assertEqual(os.listdir(self.conf), ["wallets"])
        self.assertIn(os.path.dirname(kept), out)

    def test_all_without_wallets_leaves_nothing(self):
        self.put("config.json")
        os.makedirs(os.path.join(self.conf, "wallets"))
        self.assertNotIn("wallets", self.remove("--all"))
        self.assertFalse(os.path.exists(self.conf))

    def test_plain_uninstall_keeps_settings(self):
        kept = self.put("config.json"), self.put("wallets", "a.gpg")
        self.assertIn("still in", self.remove())
        self.assertTrue(all(map(os.path.exists, kept)))


if __name__ == "__main__":
    unittest.main()
