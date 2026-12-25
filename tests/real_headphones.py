"""Tries the settings line on your own headphones, a few times in a row. Only reads. With them connected over Bluetooth:
python3 tests/real_headphones.py     (not one of the automatic tests: those use a pretend pair)"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import btdev as bt  # noqa: E402
import headphones  # noqa: E402
from headphones import link as hl  # noqa: E402


def main():
    found = [(p, i[bt.DEV]) for p, i in bt.objects().items() if i.get(bt.DEV, {}).get("Connected")]
    found = [(p, d, headphones.driver_for(d)[0]) for p, d in found if headphones.driver_for(d)[0]]
    if not found:
        sys.exit("No headphones with a driver are connected over Bluetooth.")
    path, d, cls = found[0]
    print(f"{d.get('Alias')}, on {path.split('/')[3]}")
    bad = 0
    for i in range(1, 5):
        t = time.monotonic()

        def talk(link):
            drv = cls(link)
            link.start()
            return link, drv.glance()
        try:
            link, s = hl.Line(cls.uuid).open(path, talk)
            link.close()
            print(f"{i}. OK in {time.monotonic() - t:.1f} s on channel {hl._worked[(path, cls.uuid)]}: noise {s.get('noise')}, battery {s.get('battery')}")
        except hl.Trouble as e:
            bad += 1
            print(f"{i}. FAILED after {time.monotonic() - t:.1f} s: {e}")
        time.sleep(0.5)
    print("All good" if not bad else f"{bad} of 4 failed")


if __name__ == "__main__":
    main()
