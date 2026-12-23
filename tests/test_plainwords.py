"""python3 -m unittest discover tests   (no GTK: searching in plain English)"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import layout  # noqa: E402
import plainwords as pw  # noqa: E402

PAGES = {p for g in layout.DEFAULT for p in g["pages"]} | set(layout.INSIDE) | layout.OFF_SIDEBAR


def asked(query):
    ws = pw.words(query)
    return {p for p in pw.ASKS if pw.asked(p, ws)}


class PlainWords(unittest.TestCase):
    def test_filler_goes(self):
        self.assertEqual(pw.words("Why is my Wi-Fi so slow?"), ["wifi", "slow"])

    def test_a_search_of_only_filler_is_kept(self):
        self.assertEqual(pw.words("is it on"), ["is", "it", "on"])
        self.assertEqual(pw.words("  ?! "), [])

    def test_real_questions_find_the_right_page(self):
        for query, page in {"my wifi is slow": "channels", "no sound": "audio", "my computer is slow": "health",
                            "sound is coming out of the wrong thing": "audio", "laptop keeps freezing": "health",
                            "check in a client laptop": "jobs", "someone stealing my wifi": "netwatch",
                            "battery dies fast": "power", "games are slow": "graphics", "hidden camera": "scanlab",
                            "is this hotel wifi safe": "safety", "move files to a new pc": "transfer"}.items():
            self.assertIn(page, asked(query), query)

    def test_every_page_named_exists(self):
        self.assertLessEqual(set(pw.ASKS), PAGES)

    def test_guess_puts_the_best_match_first_and_drops_weak_ones(self):
        spots = [("a", "audio", "sound volume"), ("d", "display", "screen brightness"), ("k", "keyboard", "keys color")]
        self.assertEqual(pw.guess(spots, ["screen", "purple"])[0], "d")
        self.assertEqual(pw.guess(spots, ["zebra"]), [])
        self.assertEqual(pw.guess(spots, []), [])

    def test_things_that_live_elsewhere(self):
        self.assertIn("Printers", pw.elsewhere(pw.words("my printer isn't working")))
        self.assertIsNone(pw.elsewhere(["wifi"]))


if __name__ == "__main__":
    unittest.main()
