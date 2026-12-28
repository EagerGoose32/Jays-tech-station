"""python3 -m unittest discover tests   (subtitles that line up with the voices. The voices are made up: noise that comes and goes)"""
import array
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "app"), HERE]
import subsync  # noqa: E402
import sysutil as su  # noqa: E402

LONG = 300


def talk(seed):
    """[(from, to)]: somebody says something now and then."""
    dice, at, out = random.Random(seed), 4.0, []
    while at < LONG - 6:
        long = dice.uniform(0.8, 3)
        out.append((at, at + long))
        at += long + dice.uniform(0.4, 4)
    return out


def curve(said, seed=9):
    """What ffmpeg would make of it, with some noise behind it."""
    dice, loud = random.Random(seed), array.array("f")
    for i in range(LONG * subsync.RATE):
        t = i / subsync.RATE
        loud.extend((dice.uniform(0.2, 1) * (0.05 if any(a <= t < b for a, b in said) else 0.004), 0.0))
    return subsync.Curve(loud)


def srt(lines):
    def at(t):
        return f"{int(t // 3600):02}:{int(t // 60 % 60):02}:{int(t % 60):02},{int(t * 1000 % 1000):03}"
    return "\n".join(f"{i + 1}\n{at(a)} --> {at(b)}\nSomething like {round((b - a) * 14) * 'x'}\n" for i, (a, b) in enumerate(lines))


class Matching(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.said = talk(1)
        cls.heard = [curve(cls.said)]

    def lines(self, said, by=lambda t: t):
        return [(by(a), by(b), round((b - a) * 14)) for a, b in said]

    def test_finds_how_far(self):
        for late in (-14.2, -0.6, 0.3, 1, 21):
            self.assertAlmostEqual(subsync.match(self.heard, self.lines(self.said, lambda t: t + late)), -late, delta=0.11, msg=late)
        self.assertEqual(subsync.match(self.heard, self.lines(self.said)), 0)
        self.assertEqual(subsync.match(self.heard, self.lines(self.said, lambda t: t + 0.08)), 0)  # that's on time

    def test_rather_nothing_than_a_guess(self):
        for seed in range(2, 8):
            self.assertIsNone(subsync.match(self.heard, self.lines(talk(seed))), seed)  # another episode
        self.assertIsNone(subsync.match(self.heard, self.lines(self.said, lambda t: t * 25 / 23.976)))
        self.assertIsNone(subsync.match(self.heard, self.lines(self.said, lambda t: t + 5 * (t > LONG / 2))))  # something was cut out
        self.assertIsNone(subsync.match(self.heard, self.lines(self.said[:20])))
        self.assertIsNone(subsync.match([subsync.Curve(array.array("f", [0.0] * 2 * LONG * subsync.RATE))], self.lines(self.said)))  # silence

    def test_what_counts(self):
        text = "1\n00:00:01,000 --> 00:00:02,500\n<i>Hello</i> (sighs)\n\n2\n00:00:03,000 --> 00:00:04,000\n[DOOR CREAKS]\n\n3\n00:00:05,000 --> 00:00:06,000\n♪ la la ♪\n"
        self.assertEqual(subsync.spoken(text), [(1.0, 2.5, 5)])
        crcs = "#tb 0: 1/1000\n0,  1000,  1000,  0,  5000, 0x1\n0,  3500,  3500,  0,  30, 0x2\n0,  9000,  9000,  2000,  4000, 0x3\n"
        self.assertEqual(subsync.drawn(crcs), [(1.0, 3.5, 0), (9.0, 11.0, 0)])


class Files(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top)
        m = mock.patch.object(su, "HOME", self.top)
        m.start()
        self.addCleanup(m.stop)

    def test_remembers(self):
        self.assertEqual(subsync.known(), {})
        subsync.keep("/a", {"subs": 1, "shift": 0.3, "stamp": []})
        subsync.keep("/b", {"subs": 1, "shift": None, "stamp": []})
        subsync.keep("/a", None)
        self.assertEqual(list(subsync.known()), ["/b"])
        with open(subsync._file(), "w") as f:
            f.write("[oops")
        self.assertEqual(subsync.known(), {})

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_real_files(self):
        """Its real way through ffmpeg: a file next to it, a track inside, .ass, mono, and only parts of a long one."""
        said, dice = talk(3), random.Random(4)
        noise = [dice.uniform(-1, 1) for _ in range(16000)]
        sound = array.array("h", bytes(2 * 8000 * LONG))
        for i in range(len(sound)):
            sound[i] = int(150 * noise[i % 15013])
        for a, b in said:
            for i in range(int(a * 8000), int(b * 8000)):
                sound[i] = int(7000 * noise[i % 15013] * math.sin(i / 8000 * 2 * math.pi * 2) ** 2) + int(2500 * noise[i % 15013])
        wav, file, film = (os.path.join(self.top, x) for x in ("a.wav", "a.srt", "a.mkv"))
        with wave.open(wav, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(sound.tobytes())
        with open(file, "w") as f:
            f.write(srt([(a + 0.5, b + 0.5) for a, b in said]))
        subprocess.run(["ffmpeg", "-v", "error", "-i", wav, "-i", file, "-f", "lavfi", "-i", "color=size=32x32:rate=24", "-map", "0", "-map", "1", "-map", "1", "-map", "2", "-shortest", "-ac", "2", "-c:a", "ac3", "-ar", "48000", "-c:s:0", "srt", "-c:s:1", "ass", film], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-i", file, file[:-3] + "ass"], check=True)
        stereo, mono = {"ff-index": 0, "demux-channel-count": 2}, {"ff-index": 0, "demux-channel-count": 1}
        for video, how, subs in ((film, stereo, {"ff-index": 1}), (film, stereo, {"ff-index": 2}), (film, stereo, {"external": True, "external-filename": file}),
                                 (wav, mono, {"external": True, "external-filename": file[:-3] + "ass"})):
            self.assertAlmostEqual(subsync.Listen(video, how, subs, LONG).run(), -0.5, delta=0.11, msg=subs)
        with mock.patch.object(subsync, "LONG", 200), mock.patch.object(subsync, "PART", 70):
            self.assertAlmostEqual(subsync.Listen(film, stereo, {"ff-index": 1}, LONG).run(), -0.5, delta=0.11)
        self.assertIsNone(subsync.Listen(film, stereo, {"external": True, "external-filename": "/nowhere.srt"}).run())
        self.assertIsNone(subsync.Listen("/nowhere.mkv", stereo, {"external": True, "external-filename": file}).run())
        job = subsync.Listen(film, stereo, {"ff-index": 1})
        job.stop()
        self.assertIsNone(job.run())


if __name__ == "__main__":
    unittest.main()
