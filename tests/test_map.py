"""The map's sums, and the saved spot. No window needed."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
try:
    import gi
    gi.require_version("Gtk", "3.0")
    import mapview as mv
    import wardrive as wd
except (ImportError, ValueError) as e:
    raise unittest.SkipTest(f"needs GTK 3: {e}")


class Spot(unittest.TestCase):
    def test_a_click_on_a_copy_of_the_world_is_still_the_same_place(self):
        for z in (2, 5, 12):
            x, y = mv.project(40.69, -74.17, z)
            for copy in (-2, -1, 0, 1, 2):
                lat, lon = mv.unproject(x + copy * mv.TILE * 2 ** z, y, z)
                self.assertAlmostEqual(lat, 40.69, 6)
                self.assertAlmostEqual(lon, -74.17, 6)

    def test_saved_spot_is_put_right(self):
        def spot(v):
            with mock.patch.object(wd.su, "conf_get", return_value=v):
                return wd.my_spot()
        for lon in (-74.17, -434.17, 285.83):
            self.assertAlmostEqual(spot({"lat": 40.69, "lon": lon})["lon"], -74.17, 6)
        for bad in (None, {}, {"lat": "x", "lon": 1}, {"lat": 95, "lon": 1}, {"lat": 40, "lon": float("nan")}):
            self.assertIsNone(spot(bad))


if __name__ == "__main__":
    unittest.main()
