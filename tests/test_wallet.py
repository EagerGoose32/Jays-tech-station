"""python3 -m unittest discover tests   (key derivation and encrypted storage for the Wallet tab)"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import wallet  # noqa: E402

HAS = wallet.available()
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


@unittest.skipUnless(HAS and (shutil.which("gpg") or shutil.which("gpg2")), "needs gpg")
class Storage(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
