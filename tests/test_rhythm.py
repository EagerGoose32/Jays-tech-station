"""python3 -m unittest discover tests   (when a picture of the TV goes on the screen)"""
import os
import random
import sys
import unittest

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")]
import rhythm  # noqa: E402

MOVIE, VIDEO = 24000 / 1001, 30000 / 1001


def play(fps, hz, wobble, secs=60, seed=1):
    """(for how many changes of the screen every picture stayed, how many never got on, the longest one had to wait)"""
    dice, beat = random.Random(seed), rhythm.Rhythm()
    come = [5 + i / fps + dice.gauss(0, wobble) for i in range(int(secs * fps))]
    on, lost, wait, i = [], 0, 0.0, 0
    for k in range(int(secs * hz)):
        now = 5 + k / hz
        while i < len(come) and come[i] <= now:
            lost += beat.waiting
            beat.came(come[i])
            i += 1
        if beat.due(now, 1 / hz):
            on.append(k)
            wait = max(wait, now - come[i - 1])
    return [b - a for a, b in zip(on, on[1:])], lost, wait


class Turns(unittest.TestCase):
    def test_a_movie_keeps_its_turns(self):
        for seed in range(5):
            stayed, lost, wait = play(MOVIE, 60, 0.002, seed=seed)
            self.assertEqual((set(stayed[10:]), lost), ({2, 3}, 0))
            self.assertLess(sum(a == b for a, b in zip(stayed[10:], stayed[11:])), 16)  # (it was over 150. 7 is what the numbers come to)
            self.assertLess(wait, 0.04)

    def test_other_speeds(self):
        for fps, hz in ((24, 60), (VIDEO, 60), (25, 60), (25, 50), (MOVIE, 144), (MOVIE, 60000 / 1001)):
            stayed, lost, _wait = play(fps, hz, 0.002)
            self.assertEqual(lost, 0, (fps, hz))
            self.assertLessEqual(max(stayed[10:]) - min(stayed[10:]), 2, (fps, hz))

    def test_no_time_to_wait(self):
        beat = rhythm.Rhythm()
        for i in range(30):
            beat.came(i / 60)
            self.assertTrue(beat.due(i / 60 + 0.001, 1 / 60))

    def test_a_pause_and_a_jump(self):
        beat = rhythm.Rhythm()
        self.assertFalse(beat.due(1, 1 / 60))   # nothing there
        for t in (1.0, 1.042, 1.083, 9.0, 3.0):  # (also if the clock went back)
            beat.came(t)
            self.assertTrue(any(beat.due(t + k / 60, 1 / 60) for k in range(4)), t)
            self.assertFalse(beat.due(t + 0.1, 1 / 60))


if __name__ == "__main__":
    unittest.main()
