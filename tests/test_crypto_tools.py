"""python3 -m unittest discover tests   (no gpg, no apt: parsing keys, identities, tool versions and update state)"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import pgp  # noqa: E402
import tools  # noqa: E402

COLONS = """tru::1:1700000000:0:3:1:5
pub:u:255:22:ABCD1234ABCD1234:1700000000:1800000000::u:::scESC::::::23::0:
fpr:::::::::1111222233334444555566667777888899990000:
uid:u::::1700000000::HASH::Jay <jay@example.com>::::::::::0:
uid:u::::1700000000::HASH2::Jay (work) <jay@work.test>::::::::::0:
sub:u:255:18:DEADBEEFDEADBEEF:1700000000:1800000000:::::e::::::23:
pub:-:2048:1:00AA00AA00AA00AA:1600000000:0::-:::sc::::::17::0:
fpr:::::::::AAAA0000AAAA0000AAAA0000AAAA0000AAAA0000:
uid:-::::1600000000::H::Someone Else <else@example.net>::::::::::0:
"""


class Keys(unittest.TestCase):
    def test_parse(self):
        ks = pgp.parse_keys(COLONS)
        self.assertEqual(len(ks), 2)
        k = ks[0]
        self.assertEqual((k["keyid"], k["algo"], k["kind"]), ("ABCD1234ABCD1234", "EdDSA (ed25519)", "public"))
        self.assertEqual(k["fpr"], "1111222233334444555566667777888899990000")
        self.assertEqual(k["uids"], ["Jay <jay@example.com>", "Jay (work) <jay@work.test>"])
        self.assertEqual(ks[1]["algo"], "RSA")  # algo 1
        self.assertEqual(pgp.parse_keys(""), [])

    def test_identity(self):
        self.assertEqual(pgp.valid_identity("Jay", "jay@example.com"), (True, ""))
        self.assertTrue(pgp.valid_identity("Jay", "")[0])            # email optional
        self.assertFalse(pgp.valid_identity("", "x@y.z")[0])         # name required
        self.assertFalse(pgp.valid_identity("Jay", "not-an-email")[0])
        self.assertEqual(pgp.userid("Jay", "jay@example.com"), "Jay <jay@example.com>")
        self.assertEqual(pgp.userid("Jay <x>", ""), "Jay x")        # strip stray brackets


class Tools(unittest.TestCase):
    def test_version_parse(self):
        self.assertEqual(tools.parse_version("Nmap version 7.94 ( https://nmap.org )"), "7.94")
        self.assertEqual(tools.parse_version("John the Ripper 1.9.0-jumbo-1"), "1.9.0-jumbo-1")
        self.assertEqual(tools.parse_version("no numbers here"), "")

    def test_apt_policy(self):
        pol = "john:\n  Installed: 1.9.0-2\n  Candidate: 1.9.0-3\n  Version table:\n"
        self.assertEqual(tools._policy(pol, "Installed"), "1.9.0-2")
        self.assertEqual(tools._policy(pol, "Candidate"), "1.9.0-3")
        self.assertEqual(tools._policy("x:\n  Installed: (none)\n", "Installed"), "")

    def test_update_label(self):
        orig = tools.update_state
        try:
            tools.update_state = lambda pkg: ("1.0", "1.1")
            self.assertEqual(tools.update_label("x"), ("update available", "1.0 → 1.1"))
            tools.update_state = lambda pkg: ("1.1", "1.1")
            self.assertEqual(tools.update_label("x")[0], "up to date")
            tools.update_state = lambda pkg: ("", "1.1")
            self.assertEqual(tools.update_label("x")[0], "not installed")
        finally:
            tools.update_state = orig

    def test_installable_has_no_surprises(self):
        self.assertIn("john", tools.INSTALLABLE)
        self.assertIn("nmap", tools.INSTALLABLE)
        for bad in ("set", "setoolkit", "metasploit-framework", "beef", "hydra"):
            self.assertNotIn(bad, tools.INSTALLABLE)


if __name__ == "__main__":
    unittest.main()
