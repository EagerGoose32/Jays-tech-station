"""Subtitles that come too early or too late: listens to the video for when people talk, and says how far to move them. Everything happens on
your PC and no file is changed. No GTK in here, and it takes a while.

How: ffmpeg makes a curve of how loud the middle of the sound is, only where voices are (music is mostly left and right). Then we slide the
subtitles along it, up to half a minute either way, and look where it gets louder just when they start and stays loud while they're there. Wrong
subtitles fit a bit everywhere. The right ones fit in one place, far better than anywhere else, and if they don't, we leave them alone."""
import array
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading

import subhunt
import sysutil as su

RATE = 50               # points of the curve per second
FAR = 30                # seconds we look, either way
ROUGH = 0.05            # seconds between two places we try at first
NEAR = 1.5              # seconds: so close to the best place is the same place
SURE = 2.2              # how much better the best place has to be than the next. (Wrong subtitles got to 1.9 at most, in 162 tries)
AGREE = 0.3             # seconds the first half and the second half can differ
FEW = 25                # with fewer lines than this there's no telling
LEAST = 0.15            # seconds: closer than this is right as it is
EDGE = 0.4              # seconds before and after somebody starts, that we compare
AROUND = 5              # seconds either way that count for what's loud here
STEEP = 12              # dB: louder than this is a door that slams, not somebody who talks more
LONG = 45 * 60          # of what takes longer than this, we listen to
PARTS, PART = (0.12, 0.42, 0.72), 600  # three parts of 10 minutes
KEPT = 3000             # videos we remember it of
PICTURES = ("hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle", "xsub")  # subtitles that are drawn, so there's nothing to read
_lock = threading.Lock()


# ------------------------------------------------------------------ what we know
def _file():
    return os.path.join(su.HOME, ".config/jays-tech-station/tv-timing.json")


def known():
    """{video: {"subs": which, "shift": seconds, or None if we couldn't tell, "stamp": what both files were like then}}"""
    try:
        with open(_file(), encoding="utf-8") as f:
            r = json.load(f)
        return {k: v for k, v in r.items() if isinstance(v, dict)} if isinstance(r, dict) else {}
    except (OSError, ValueError):
        return {}


def keep(video, what):
    """what: None forgets it."""
    with _lock:
        all_ = known()
        if all_.pop(video, None) is None and what is None:
            return
        if what is not None:
            all_[video] = what  # (the newest at the end)
        try:
            os.makedirs(os.path.dirname(_file()), exist_ok=True)
            su.write_private(_file(), json.dumps(dict(list(all_.items())[-KEPT:])))
        except OSError as e:  # (then we listen again next time)
            print("tv, timing:", e)


def stamp(video, subs):
    """Looks at the drive. Another stamp: something changed, so listen again."""
    out = []
    for f in (video, subs):
        if isinstance(f, str):
            s = os.stat(f)
            out += [s.st_size, int(s.st_mtime)]
    return out


# ------------------------------------------------------------------ when there's text
def spoken(text):
    """[(from, to, how many letters)] of an .srt, without songs and [DOOR CREAKS]."""
    out = []
    for part in re.split(r"\n[ \t]*\n", text.strip()):
        m = subhunt.SRT.search(part)
        words = re.sub(r"<[^>]*>|\{[^}]*\}", "", part[m.end():]) if m else ""
        if re.search("[♪♫]|^\\s*#", words):
            continue
        words = re.sub(r"\[[^\]]*\]|\([^)]*\)", "", words).strip()
        if re.search(r"\w", words):
            a, b = subhunt._secs(*m.groups()[:4]), subhunt._secs(*m.groups()[4:])
            out.append((a, max(a, b), len(words)))
    return out


def drawn(crcs):
    """The same for drawn ones, from ffmpeg's list of what's in the file (framecrc). An almost empty one only takes the last one away."""
    unit, all_ = 0.001, []
    for line in crcs.splitlines():
        m = re.match(r"#tb \d+: (\d+)/(\d+)", line)
        if m:
            unit = int(m[1]) / int(m[2])
        elif line[:1] not in ("#", ""):
            _n, _dts, pts, long, size = (int(x) for x in line.split(",")[:5])
            all_.append((pts * unit, long * unit, size))
    out = []
    for (at, long, size), after in zip(all_, [*all_[1:], (float("inf"), 0, 0)]):
        if size > 100:
            out.append((at, min(after[0], at + (long if 0 < long < 10 else 4)), 0))
    return out


# ------------------------------------------------------------------ matching
class Curve:
    """How loud the voices are, from `at` seconds on. mean(a, b) is quick: we ask it a million times."""

    def __init__(self, squares, at=0.0):
        """squares: middle and sides in turn, RATE times a second, as ffmpeg gives them."""
        loud = [10 * math.log10(max(squares[i] - max(squares[i + 1], 0), squares[i] * 0.05, 1e-7)) for i in range(0, len(squares) - 1, 2)]
        self.at, self.n = at, len(loud)
        sums, around, out = self._sums(loud), AROUND * RATE, []
        for i, v in enumerate(loud):
            a, b = max(0, i - around), min(self.n, i + around + 1)
            out.append(max(-STEEP, min(STEEP, v - (sums[b] - sums[a]) / (b - a))))
        mean = sum(out) / max(1, self.n)
        self.sums = self._sums([v - mean for v in out])

    @staticmethod
    def _sums(values):
        out = [0.0]
        for v in values:
            out.append(out[-1] + v)
        return out


def _even(values):
    mid, wide = statistics.median(values), statistics.pstdev(values) or 1
    return [(v - mid) / wide for v in values]


def fit(curves, lines, places, edge=1.5):
    """How well the lines fit, moved by each of these seconds. edge: how much it counts that it gets louder where they start."""
    during, starts, w = [], [], round(EDGE * RATE)
    lines = [(a, min(b, a + 0.3 + n * 0.075) if n else b) for a, b, n in lines]  # (they often stay longer than somebody talks)
    for by in places:
        s = long = e = count = 0
        for c in curves:
            q, last, k = c.sums, c.n, (by - c.at) * RATE
            for a, b in lines:
                i, j = int(a * RATE + k), int(b * RATE + k)
                if i >= w and j <= last and i + w <= last:
                    s += q[j] - q[i]
                    long += j - i
                    e += q[i + w] - 2 * q[i] + q[i - w]
                    count += 1
        during.append(s / long if long else 0.0)
        starts.append(e / count if count else 0.0)
    return [a + edge * b for a, b in zip(_even(during), _even(starts))]


def _best(places, scores):
    return places[max(range(len(scores)), key=scores.__getitem__)]


def match(curves, lines):
    """How many seconds later these lines should come (less than 0: sooner), or None if we can't tell."""
    heard = [x for x in lines if any(c.at <= x[0] < c.at + c.n / RATE for c in curves)]
    if len(heard) < FEW:
        return None
    n = round(FAR / ROUGH)
    places = [i * ROUGH for i in range(-n, n + 1)]
    scores = _even(fit(curves, lines, places))
    about = _best(places, scores)
    if max(scores) - max(s for p, s in zip(places, scores) if abs(p - about) > NEAR) < SURE:
        return None
    close = [about + i / RATE for i in range(-RATE, RATE + 1)]
    exact, half = _best(close, fit(curves, lines, close, 2)), len(heard) // 2
    first, second = (_best(close, fit(curves, some, close, 2)) for some in (heard[:half], heard[half:]))
    if abs(first - second) > AGREE:  # they start right and then run away, or something was cut out: moving them doesn't help
        return None
    return round(exact, 1) if abs(exact) >= LEAST else 0


# ------------------------------------------------------------------ listening
class Listen:
    """run(): how many seconds later (or sooner, less than 0) the subtitles should come, 0 if they're right, None if we can't tell. On a thread.
    video: its file. sound, subs: mpv's own descriptions of the tracks. long: seconds. stop(): never mind."""

    def __init__(self, video, sound, subs, long=0):
        self.video, self.sound, self.subs, self.long, self.stopped, self._p = video, sound, subs, long, False, None

    def stop(self):
        self.stopped = True
        p = self._p
        if p:
            p.kill()

    def _run(self, cmd, program=("ffmpeg", "-nostdin", "-v", "error", "-y")):
        """Behind everything else: what you watch comes from the same drive."""
        gentle = [x for x in (["nice", "-n", "15"], ["ionice", "-c", "3"]) if shutil.which(x[0])]
        self._p = p = subprocess.Popen([*sum(gentle, []), *program, *cmd], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        if self.stopped:
            p.kill()
        return p.communicate()[0]

    def _graph(self):
        n = self.sound.get("demux-channel-count") or 2
        voices = {1: "c0=c0|c1=0*c0"}.get(n, "c0=0.5*FL+0.5*FR|c1=0.5*FL-0.5*FR" if n == 2 else "c0=FC|c1=0*FC")  # (more than two: they have a speaker of their own)
        track = f"0:{self.sound['ff-index']}" if "ff-index" in self.sound else "0:a:0"
        layout = {1: "mono", 2: "stereo"}.get(n, "5.1")
        return (f"[{track}]aresample=8000:async=1:first_pts=0,aformat=channel_layouts={layout},pan=stereo|{voices},highpass=f=250,lowpass=f=3500,aformat=fltp,"
                f"asplit[a][b];[a][b]amultiply,aresample={RATE}[o]")

    def _apart(self, folder):
        """The lines of a subtitle file."""
        file = self.subs["external-filename"]
        with open(file, "rb") as f:
            text = subhunt.text_of(f.read(subhunt.BIG))
        if subhunt.kind_of(text) != ".srt":  # another kind: ffmpeg knows them all
            new = os.path.join(folder, "words.srt")
            self._run(["-i", file, "-map", "0:s:0", "-f", "srt", new])
            with open(new, encoding="utf-8", errors="replace") as f:
                text = f.read()
        return spoken(text)

    def run(self):
        with tempfile.TemporaryDirectory(prefix="tech-station-") as folder:
            try:
                return self._listen(folder)
            except (OSError, ValueError):  # it can't be read, or there's nothing in it
                return None

    def _listen(self, folder):
        apart = bool(self.subs.get("external"))
        lines, parts = self._apart(folder) if apart else [], []
        if apart and len(lines) < FEW:
            return None
        pictures = self.subs.get("codec") in PICTURES
        words = os.path.join(folder, "inside")
        # (without avoid_negative_ts, a line that starts just before a part makes ffmpeg put all of that part's lines later)
        for at, long in [(p * self.long, PART) for p in PARTS] if self.long > LONG else [(0, 0)]:
            inside = [] if apart else ["-map", f"0:{self.subs['ff-index']}", *(("-c", "copy", "-f", "framecrc") if pictures else ("-f", "srt")), "-avoid_negative_ts", "disabled", words]
            got = self._run([*(["-ss", f"{at:.3f}", "-t", str(long)] if long else []), "-i", self.video, "-filter_complex", self._graph(), "-map", "[o]", "-f", "f32le", "pipe:1", *inside])
            if self.stopped:
                return None
            if len(got) // 8 < RATE * 60:
                continue
            parts.append((os.path.join(folder, f"part{len(parts)}"), at))
            with open(parts[-1][0], "wb") as f:
                f.write(got[:len(got) // 8 * 8])
            if not apart:
                with open(words, encoding="utf-8", errors="replace") as f:
                    text = f.read()
                lines += [(a + at, b + at, n) for a, b, n in (drawn if pictures else spoken)(text) if a < (long or a + 1)]  # (ffmpeg gives some from after that part too)
        if not parts or self.stopped:
            return None
        # (in a Python of its own: in ours, the picture of what you watch stands still while it counts)
        with open(os.path.join(folder, "all"), "w", encoding="utf-8") as f:
            json.dump([parts, lines], f)
        got = self._run([os.path.join(folder, "all")], (sys.executable, os.path.abspath(__file__)))
        return None if self.stopped else json.loads(got)


def _alone(file):
    with open(file, encoding="utf-8") as f:
        parts, lines = json.load(f)
    curves = []
    for part, at in parts:
        squares = array.array("f")
        with open(part, "rb") as f:
            squares.frombytes(f.read())
        curves.append(Curve(squares, at))
    print(json.dumps(match(curves, lines)))


if __name__ == "__main__":
    _alone(sys.argv[1])
