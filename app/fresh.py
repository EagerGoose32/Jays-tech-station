"""Keeps Kodi's library in step with your drive. Something new, renamed, deleted, or a description you changed (.nfo): this notices, and gets
Kodi to bring its library up to date. Home, Media and the TV guide read that library, so they follow. If Kodi isn't open, one you don't see does
it (kodi.Hidden). No GTK in here.

Kodi has a "refresh" for one title. Don't use it: it throws the title out first, and if the drive or a good description isn't there at that
moment, it stays out (Kodi 20.5). So we read the description ourselves, and only hand Kodi the new words."""
import ctypes
import errno
import json
import os
import re
import select
import sqlite3
import threading
import time
import xml.etree.ElementTree as ET
from contextlib import closing, contextmanager

import psutil

import kodi
import privacy
import sysutil as su
import tv
import watched
import weather

VIDEO = {"." + x for x in "mkv mp4 avi m4v mov mpg mpeg ts m2ts wmv flv webm ogm ogv divx vob ifo iso rmvb rm asf 3gp strm".split()}
EVERY = 30             # seconds between two looks if a drive came, or if we can go on. (Costs nothing: it doesn't read the drive)
QUIET = 20             # seconds without a change before we look: a copy is many of them
STILL = 10             # and nothing may have grown in so many seconds
TICK = 1               # seconds between two looks at whether we have to make room, while Kodi is busy
PATIENCE = 300         # seconds without a word from Kodi before we ask if it's still at it
TRIES = 8              # Kodi's scan can crash just after it started, and still say it's done (Kodi 20.5: about half the time)
CRASHED = b"Exception while scanning"
ROOM = 1.2 * 2**30     # so much memory has to be free for a Kodi you don't see
FEW, SHARE = 10, 0.25  # more than this gone at once, and more than this part of the drive: we don't believe it
CHANCES = 3            # so often Kodi gets to take a new video, or to finish. A sample or a trailer is never one it wants
AGAIN = 10 * 60        # seconds before the next one
SAME = 5               # seconds a video can be longer or shorter and still be as long as it was
MOSTLY = 0.5           # more than this part of your library is new: it's a new library
BIGGEST = 2 * 2**20    # a description isn't bigger than this
TAGS = {"movie": "movie", "episodedetails": "episode", "tvshow": "show"}
SET = {"movie": ("VideoLibrary.SetMovieDetails", "movieid"), "episode": ("VideoLibrary.SetEpisodeDetails", "episodeid"),
       "show": ("VideoLibrary.SetTVShowDetails", "tvshowid")}
REMOVE = {"movie": "VideoLibrary.RemoveMovie", "episode": "VideoLibrary.RemoveEpisode"}


class Later(Exception):
    """Not now. Why, in words you can show."""


class Drop(Exception):
    """We were told to stop."""


# ------------------------------------------------------------------ hearing that something changed
class Ears:
    """Linux says so when something changes in a folder (inotify). Nothing has to read the drive for it, so it can sleep, and be unplugged."""
    MASK = 0x40 | 0x80 | 0x100 | 0x200 | 0x8 | 0x01000000  # moved away, moved here, made, deleted, saved. Only folders

    def __init__(self):
        self.libc = ctypes.CDLL(None, use_errno=True)
        self.fd = self.libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        self.r, self.w = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        self.told = False

    def on(self, folder):
        """Doing it twice for the same folder is fine."""
        if self.fd >= 0 and self.libc.inotify_add_watch(self.fd, os.fsencode(folder), self.MASK) < 0 and ctypes.get_errno() == errno.ENOSPC and not self.told:
            self.told = True
            print("library: too many folders to listen to all of them. Those get looked at when Tech Station starts, or when you ask")

    def wait(self, secs):
        """Until something changes, somebody pokes us, or that many seconds. True if something changed."""
        try:
            some = select.select([x for x in (self.fd, self.r) if x >= 0], [], [], secs)[0]
        except InterruptedError:
            return False
        for fd in some:
            try:
                while os.read(fd, 65536):
                    pass
            except BlockingIOError:
                pass
        return self.fd in some

    def poke(self):
        try:
            os.write(self.w, b"x")
        except BlockingIOError:  # full of them already
            pass


# ------------------------------------------------------------------ what's on the drive
def files(top, ears=None, blind=None):
    """{its path from top: [size, when it was saved]} of the videos and descriptions. OSError if anything can't be read: half a list would look
    as if the rest was deleted. blind: a list for the folders that aren't yours to read (lost+found)."""
    out, todo = {}, [top]
    while todo:
        folder = todo.pop()
        if ears:
            ears.on(folder)  # (before we read it, or something could slip in between)
        try:
            with os.scandir(folder) as some:
                for e in some:
                    if e.name.startswith("."):
                        continue
                    if e.is_dir():
                        if not e.is_symlink():
                            todo.append(e.path)
                    elif os.path.splitext(e.name)[1].lower() in VIDEO or e.name.lower().endswith(".nfo"):
                        try:
                            s = e.stat()
                        except FileNotFoundError:
                            if e.is_symlink():  # to a drive that isn't there now. The link is, so it isn't deleted
                                out[os.path.relpath(e.path, top)] = [0, 0]
                            continue
                        out[os.path.relpath(e.path, top)] = [s.st_size, int(s.st_mtime)]
        except FileNotFoundError:
            if folder == top:
                raise
        except PermissionError:
            if folder == top or blind is None:
                raise
            blind.append(os.path.relpath(folder, top))
    return out


def is_video(f):
    return not f.lower().endswith(".nfo")


def compare(was, now):
    """(new videos, videos that are gone, descriptions that are new or changed)"""
    videos = {f for f in now if is_video(f)}, {f for f in was if is_video(f)}
    return videos[0] - videos[1], videos[1] - videos[0], {f for f in now if not is_video(f) and now[f] != was.get(f)}


def replaced(was, now):
    """Videos with the same name that aren't the same file any more. By their size: a drive can give all of its files another date when the clock changes."""
    return {f for f in now if is_video(f) and now[f][0] and was.get(f, [0])[0] not in (0, now[f][0])}


def how_long(path):
    """In seconds. 0 if nobody can tell."""
    _rc, out, _err = su.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], timeout=30, errors="replace")
    try:
        return max(0.0, float(out.strip()))
    except ValueError:
        return 0.0


def missing(path, top):
    """Is it really gone? Not if we can't tell, or if the whole drive is."""
    try:
        os.lstat(path)
        return False
    except FileNotFoundError:
        pass
    except OSError:
        return False
    try:
        with os.scandir(top) as some:  # (an unplugged drive can leave an empty folder behind)
            return any(True for _ in some)
    except OSError:
        return False


# ------------------------------------------------------------------ descriptions next to the videos
def read_note(path):
    """What an .nfo file says: [(kind, {words for Kodi}, season, episode)]. Empty if it's another kind of file. ValueError if it's damaged, or
    somebody is still writing it."""
    with open(path, "rb") as f:
        text = f.read(BIGGEST).decode("utf-8-sig", "replace")
    if not re.search(r"<(movie|tvshow|episodedetails)\b", text):
        return []
    out = []
    for m in re.finditer(r"<(movie|tvshow|episodedetails)\b[^>]*>.*?</\1\s*>", text, re.S):  # (two episodes in one file: one after the other)
        try:
            top = ET.fromstring(m[0])
        except ET.ParseError as e:
            raise ValueError(str(e)) from None
        def say(tag, top=top):
            return " ".join((top.findtext(tag) or "").split())
        def all_of(tag, top=top):
            return [x for x in dict.fromkeys(p.strip() for e in top.findall(tag) for p in (e.text or "").split(" / ")) if x]
        kind = TAGS[m[1]]
        words = {"title": say("title"), "plot": (top.findtext("plot") or "").strip()}
        if kind != "episode":
            words["genre"] = all_of("genre")
        if kind == "movie":
            words["tagline"] = say("tagline")
        if kind == "show":
            words["studio"] = all_of("studio")
        def number(tag):
            return int(say(tag)) if say(tag).isdigit() else None
        out.append((kind, {k: v for k, v in words.items() if v}, number("season"), number("episode")))
    if not out:
        raise ValueError("it stops halfway")
    return out


def about_whom(path, movies, shows):
    """The titles that file could be about: [(kind, title)]"""
    folder, name = os.path.split(path)
    stem = os.path.splitext(name)[0]
    if name.lower() == "tvshow.nfo":
        some = [s for s in shows if any(e["file"].startswith(folder + "/") for e in s["episodes"])]
        return some if len(some) == 1 else []  # (one that's about all of them isn't)
    if name.lower() == "movie.nfo":
        some = [m for m in movies if os.path.dirname(m["file"]) == folder and not m["extra"]]
        return some if len(some) == 1 else []
    return [t for t in movies + [e for s in shows for e in s["episodes"]] if os.path.dirname(t["file"]) == folder and
            os.path.splitext(os.path.basename(t["file"]))[0] == stem]


def differs(t, words):
    """Would Kodi learn something from it?"""
    return words.get("title", t["title"]) != t["title"] or "plot" in words and " ".join(words["plot"].split()) != t["about"] or \
        "genre" in words and "genres" in t and {g.lower() for g in words["genre"]} != t["genres"]


# ------------------------------------------------------------------ what we say about it
def news(new, shows, words=0, gone=0, kept=0, other=0):
    """'New in your library: Hill S1 E3 and Alien. 2 descriptions updated.' "" if there's nothing to say."""
    titles, by_show = {s["id"]: s["title"] for s in shows}, {}
    for t in new:
        if t["kind"] == "episode":
            by_show.setdefault(t["show"], []).append(t)
    some = [f"{titles.get(s, '')} {kodi.number(e[0])}".strip() if len(e) == 1 else f"{len(e)} episodes of {titles.get(s, 'a show')}" for s, e in by_show.items()]
    some += [t["title"] for t in new if t["kind"] == "movie"]
    if len(some) > 4:
        some = some[:3] + [f"{len(some) - 3} more"]
    out = ["New in your library: " + " and ".join(x for x in (", ".join(some[:-1]), some[-1]) if x)] if some else []
    if words:
        out.append(f"{words} description{'s' * (words > 1)} updated")
    if gone:
        out.append(f"{gone} deleted one{'s' * (gone > 1)} taken off")
    if other:
        out.append(f"{other} video{'s' * (other > 1)} replaced")
    if kept:
        out.append(f"{kept} files are gone at once, so they're still in Kodi's list to be safe. Kodi can clean that up itself: Settings → Media → Library")
    return ". ".join(out) + "." * bool(out)


def puzzled(paths, tries):
    """About the new videos Kodi did nothing with. tries: those that get another chance. "" if there are none."""
    def some(which):
        names = sorted(os.path.basename(p) for p in which)
        return names[0] + f" and {len(names) - 1} more" * (len(names) > 1)
    more, no = [p for p in paths if p in tries], [p for p in paths if p not in tries]
    out = []
    if more:
        out.append(f"Kodi doesn't know yet what to do with {some(more)}. It tries again in {AGAIN // 60} minutes.")
    if no:
        out.append(f"Kodi couldn't tell what this is: {some(no)}. A name like Show S01E03 or Movie (1999) helps.")
    return " ".join(out)


def _place():
    return os.path.join(su.HOME, ".cache/jays-tech-station/library.json")


# ------------------------------------------------------------------ all of it together
class Keeper:
    """On a thread of its own, as long as Tech Station runs. tell(news, {(kind, id): (kind, its new id)}, *tv.welcome()): the
    library may have changed (news can be empty). busy(): is a movie on
    or starting? Both are called from that thread."""

    def __init__(self, tell, busy=lambda: False):
        self.tell, self.busy = tell, busy
        self.ears = Ears()
        self.over = self.asked = False
        self.at, self.wrong, self.doing = 0, "", False  # when it was up to date last, why it isn't now, and are we at it
        self.found = ""                                 # what came out of the last look
        self._seen, self._tops, self._stamp = {}, [], None
        self._again_at = None                           # when Kodi gets another chance with what it didn't take
        self._fails = 0                                 # so often Kodi went away halfway
        self._ours = self._port = None                  # the hidden Kodi and where it listens, while there is one
        self._blind, self._sour = {}, ""                # {folder: what isn't ours to read in it}, and what couldn't be read at all
        self._waits = self._online = False              # there's something to do, but not now. And does that need the internet
        self._thread = threading.Thread(target=self._run, daemon=True)

    @staticmethod
    def on():
        return bool(su.conf_get("lib_fresh", True))

    def start(self):
        self._thread.start()

    def look(self):
        """Now, please."""
        self.asked = True
        self.ears.poke()

    def looking(self):
        """Is it at it, or about to be?"""
        return self.asked or self.doing

    def stop(self):
        """Tech Station closes. The hidden Kodi goes too."""
        self.over = True
        self.ears.poke()
        if kodi.Hidden.now:
            kodi.Hidden.now.leave = True
        if self._thread.is_alive():
            self._thread.join(25 if kodi.Hidden.now else 2)

    def status(self):
        if not kodi.installed():
            return "Kodi isn't installed."
        if self.looking():
            return "Looking at your drive…"
        if self.wrong:
            return self.wrong
        at = time.strftime("%-I:%M %p" if weather.fahrenheit() else "%H:%M", time.localtime(self.at))
        return f"Up to date, {at}. {self.found or 'Nothing new.'}" if self.at else "Off" if not self.on() else "Waiting for a drive with your movies and shows."

    # -------------------------------------------------------- when
    def _run(self):
        with kodi.GATE:
            kodi.mend()  # (in case the PC went off while our Kodi was at it)
        want, moved_at, here = False, None, None
        while not self.over:
            try:
                if self.ears.wait(2 if moved_at else 0 if self.asked else EVERY if here is not None else 0):
                    moved_at = time.monotonic()
                asked = self.doing = self.asked  # (in this order, or it looks done for a moment)
                self.asked = False
                if not self.on() and not asked:
                    want, moved_at, here = False, None, {}
                    self._waits, self.wrong = False, ""
                    continue
                now = self._drives()
                want, here = want or asked or any(here is None or now[d] != here.get(d) for d in now), now
                if moved_at and time.monotonic() - moved_at >= QUIET:
                    want, moved_at = True, None
                if self._again_at and time.monotonic() >= self._again_at:
                    want, self._again_at = True, None
                if want and now and (asked or not moved_at):
                    want = not self._go(list(now))
                elif asked:
                    self.wrong = "The drive with your movies and shows isn't plugged in." if self._tops else "Kodi has no folders with movies or shows yet."
            except Drop:
                return
            except Exception as e:  # noqa: BLE001 (tomorrow is another day: this thread goes on)
                print("library:", repr(e))
                want, here = False, here or {}
                self.wrong = "Something went wrong. It tries again when something changes."
            finally:
                self.doing = False

    def _drives(self):
        """{folder: which drive that is} of Kodi's folders that are there now. Another number: it was unplugged in the meantime."""
        stamp = kodi.stamp()
        if stamp != self._stamp or not self._tops:
            self._tops, self._stamp = kodi.folders(), stamp
        out = {}
        for top in self._tops:
            try:
                s = os.stat(top)
                out[top] = s.st_dev, s.st_ino
            except OSError:
                pass
        return out

    def _go(self, tops):
        """True if that was it, False if it has to wait."""
        self.doing = True
        try:
            if self._waits:
                self._ready(self._online)  # (before we go through the whole drive again)
            self._update(tops)
            self._waits, self.wrong, self.at, self._fails = False, self._sour, time.time(), 0
            return True
        except Later as e:
            self._waits, self.wrong = True, str(e)
            return False
        except (sqlite3.OperationalError, sqlite3.DatabaseError):  # Kodi is writing in it
            self.wrong = "Kodi is busy. Trying again in a moment."
            return False
        except kodi.Trouble as e:
            self._waits, self.wrong = False, str(e)
            print("library:", e)
            return True  # (or it would start Kodi again and again)
        except OSError as e:
            print("library:", e)
            self._fails += 1
            if self._fails < CHANCES and all(os.path.isdir(top) for top in tops):  # so it was Kodi
                self._waits, self.wrong = True, "Kodi closed halfway. Trying again in a moment."
                return False
            self._waits, self.wrong, self._fails = False, "The drive went away, or Kodi did. It tries again when something changes, or when you ask.", 0
            return True
        finally:
            self.doing = False

    def _still(self, tops):
        """What's on there, once nothing grows any more."""
        was = None
        while True:
            now, self._sour = {}, ""
            for top in tops:
                try:
                    self._blind[top] = []
                    now[top] = files(top, self.ears, self._blind[top])
                except OSError as e:
                    print("library:", e)
                    if os.path.isdir(top):
                        self._sour = f"Can't read everything in {top} ({e.strerror}: {os.path.basename(e.filename or '')}), so nothing changes for that folder."
            if now == was:
                return now
            was, end = now, time.monotonic() + STILL
            while time.monotonic() < end:
                if self.over:
                    raise Drop
                self.ears.wait(max(0.01, end - time.monotonic()))

    # -------------------------------------------------------- may we
    def _ready(self, online=False):
        """Later if this isn't the moment."""
        if self.over:
            raise Drop
        why = privacy.why_not() if online else ""
        if why:
            raise Later(f"Kodi has to look up the new ones online. {why}.")
        if self.busy():
            raise Later("Waiting until your movie is over.")
        if kodi.running():
            if not kodi.awake():
                raise Later("Kodi is open, but it doesn't listen. In Kodi: Settings → Services → Control → “Allow remote control from applications on this system”.")
            if kodi.ask("Player.GetActivePlayers"):
                raise Later("Waiting until Kodi is done playing.")
        elif psutil.virtual_memory().available < ROOM:
            raise Later("Waiting until there's more memory free.")

    @contextmanager
    def _kodi(self, online):
        """The one that's open, or one you don't see."""
        with kodi.GATE:
            self._ready(online)
            ours = None if kodi.running() else kodi.Hidden()
        self._ours, self._port = ours, ours and ours.port
        try:
            yield
        except (OSError, kodi.Trouble):
            if ours and ours.closed:  # you want to watch something, so it had to go
                raise Later("Waiting until your movie is over.") from None
            raise
        finally:
            if ours:
                with kodi.GATE:  # (or somebody who wants a movie finds it half closed)
                    ours.close()

    def _ask(self, method, wait=20, **params):
        return kodi.ask(method, wait, self._port, **params)

    def _room(self):
        """Do we have to make room?"""
        if self.over:
            raise Drop
        if self._ours and kodi.running(self._ours.kodi.pid if self._ours.kodi else None):
            raise Later("You opened Kodi. It goes on in there in a moment.")

    # -------------------------------------------------------- the work
    def _update(self, tops):
        (seen, tries), drives, now = self._load(), self._drives(), self._still(tops)
        first, new, gone, notes, pairs, others = set(), {}, {}, [], {}, {}
        for top, some in now.items():
            was = seen.get(top)
            if was is None:
                first.add(top)
            elif any(map(is_video, was)) and not any(map(is_video, some)):  # everything gone at once is a drive that isn't there
                continue
            for f in self._blind.get(top, ()):  # what we can't see there didn't go anywhere
                some.update({k: v for k, v in (was or {}).items() if k.startswith(f + "/")})
            a, b, c = compare(was or {}, some)
            new.update({os.path.join(top, f): top for f in a})
            gone.update({os.path.join(top, f): top for f in b})
            pairs.update({os.path.join(top, f): was[f] for f in b})
            others.update({os.path.join(top, f): (top, was[f]) for f in replaced(was or {}, some)})
            notes += [(top, f) for f in sorted(c)]
            seen[top] = some
        tries = {path: n for path, n in tries.items() if path in new or not any(path.startswith(top + "/") for top in now)}  # (not of what's gone)
        before = kodi.everything()
        scan = bool(first or new or gone)
        if first:  # what Kodi says already is fine. Only what it has nothing about
            notes = [(top, f) for top, f in notes if top not in first or any(not t["about"] for t in about_whom(os.path.join(top, f), *before))]
        said, ids, fresh, told, odd, after = "", {}, [], (0, 0, 0), "", before
        if scan or self._to_tell(notes, before, seen):
            self._online = bool(first or new)
            with self._kodi(self._online):
                if scan:
                    self._nudge({os.path.dirname(path) for path in new if tries.get(path)})
                    privacy.note("library", "through Kodi")
                    self._scan()
                    left = {os.path.dirname(path) for path in new.keys() - {t["file"] for t in self._all(kodi.everything())} if new[path] not in first and path not in tries}
                    if left:
                        self._nudge(left)
                        self._scan()
                    if {top: self._drives().get(top) for top in now} != {top: drives.get(top) for top in now}:
                        raise OSError("the drive went away while Kodi was looking")  # (it says it's done then too)
                after = kodi.everything()
                known = {t["file"] for t in self._all(after)}
                again = self._not_taken(new, known, first, seen, tries)
                self._again_at = time.monotonic() + AGAIN if again else None
                odd = puzzled([path for path, top in new.items() if path not in known and top not in first], tries)
                taken, kept = self._settle(gone, after, seen, ids, pairs, known, again)
                words = self._describe(notes, after, first, seen)
            had = {(t["kind"], t["id"]) for t in self._all(before)}
            fresh = [t for t in self._all(after) if (t["kind"], t["id"]) not in ids.values() and
                     ((t["kind"], t["id"]) not in had or t["file"] in new and new[t["file"]] not in first)]  # (or Kodi was quicker than we were)
            told = words, taken, kept
        same, other = self._lengths(others, gone, after, seen)
        said = news(fresh, after[1], *told, other)
        self.found = " ".join(x for x in (news(fresh, after[1], *told, other + same), odd) if x)
        self._save(seen, tries)
        if scan or said:
            if ids:
                tv.swap(ids)
            self.tell(said, ids, *self._on_tv({(t["kind"], t["id"]) for t in fresh}))

    def _lengths(self, others, gone, lib, seen):
        """You replaced a video with another copy, under the same name. What Kodi says about it still goes, but it can be longer or shorter now, and the TV goes
        by that. (Kodi has no way to be told: it keeps what it measured until it plays it.) others: {path: (its folder, what it was)}. Returns how many are
        as long as they were, and how many aren't."""
        was, titles, same, other = kodi.lengths(), {t["file"]: t for t in self._all(lib)}, 0, 0
        now = {path: secs for path, secs in was.items() if path not in gone}
        for path, (top, old) in others.items():
            if self.over:
                raise Drop
            t = titles.get(path)
            if t is None:
                continue
            secs = how_long(path)
            if not secs:
                if not os.path.exists(path):  # the drive went away. Next time again
                    seen[top][os.path.relpath(path, top)] = old
                continue
            if abs(secs - (was.get(path) or t["long"])) > SAME:
                other += 1
            else:
                same += 1
            now[path] = round(secs, 1)
        if now != was:
            kodi.keep_lengths(now)
        return same, other

    @staticmethod
    def _on_tv(new):
        """The new ones get on TV today. (Not a whole new library: then everything is new.)"""
        lib = kodi.read() if new else None
        if not lib:
            return [], {}
        if len(new) > MOSTLY * len(tv.titles(lib)):
            return tv.welcome(lib, set())  # (only the channels it makes)
        tv.note_new(new)
        return tv.welcome(lib, new)

    @staticmethod
    def _all(lib):
        return lib[0] + [e for s in lib[1] for e in s["episodes"]]

    def _scan(self):
        """Kodi looks for new videos, and looks up what they're about. Returns once it really did."""
        log = os.path.join(os.path.dirname(kodi.where()[0]), "temp", "kodi.log")

        def crashes():
            try:
                with open(log, "rb") as f:
                    return f.read().count(CRASHED)
            except OSError:
                return 0
        for n in range(TRIES):
            before = crashes()
            self._scan_once()
            time.sleep(0.3)  # (it may still be writing that down)
            if crashes() <= before:
                return
            self._room()
            time.sleep(n / 2)
        raise kodi.Trouble("Kodi stumbles when it looks for new videos. It tries again when something changes, or when you ask.")

    @staticmethod
    def _nudge(folders):
        """Kodi goes by the date of a folder, and skips one it was interrupted in: it thinks it has all of that. So the folder gets a new date."""
        for f in folders:
            try:
                os.utime(f)
            except OSError as e:  # you can only read that drive
                print("library:", e)

    def _not_taken(self, new, known, first, seen, tries):
        """New videos Kodi didn't put in its library: it couldn't find out what they are, or it got interrupted. They count as new again next time,
        a few times. Returns the folders that have some."""
        out = set()
        for path, top in new.items():
            if path in known or top in first:
                tries.pop(path, None)
                continue
            tries[path] = tries.get(path, 0) + 1
            if tries[path] < CHANCES:
                seen[top].pop(os.path.relpath(path, top), None)
                out.add(top)
            else:
                del tries[path]
        return out

    def _scanning(self):
        end = time.monotonic() + kodi.START_UP
        while time.monotonic() < end:  # (right after it started, or after an update of Kodi, it can answer with nothing at all for a while)
            self._room()
            some = self._ask("XBMC.GetInfoBooleans", booleans=["Library.IsScanningVideo"])
            if some:
                return some.get("Library.IsScanningVideo")
            time.sleep(0.3)
        raise kodi.Trouble("Kodi doesn't say if it's ready. It tries again when something changes, or when you ask.")

    def _scan_once(self):
        if self._scanning():  # asking for a scan stops the one that's going
            raise Later("Kodi is looking for new videos itself. It goes on after that.")
        with closing(kodi._dial(port=self._port)) as s:
            s.settimeout(TICK)
            s.sendall(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "VideoLibrary.Scan", "params": {"showdialogs": False}}).encode())
            line, heard, looked = kodi.Line(s), time.monotonic(), time.monotonic()
            while True:
                try:
                    some = line.hear()
                except TimeoutError:
                    some = []
                if some is None:
                    raise OSError("Kodi closed")
                for msg in some:
                    if msg.get("method") == "VideoLibrary.OnScanFinished":
                        return
                    if msg.get("id") == 1 and "error" in msg:
                        raise kodi.Trouble("Kodi didn't want to look for new videos.")
                t = time.monotonic()
                heard = t if some else heard
                if t - looked > TICK:
                    looked = t
                    self._room()
                if t - heard > PATIENCE:
                    if not self._scanning():
                        return
                    heard = t

    def _settle(self, gone, after, seen, ids, pairs, known, again):
        """Kodi keeps what you deleted, and takes a video with another name for a new one. So: your place goes along to the new one, and the old one
        comes off the list. Only what we saw on that drive ourselves before, and not if it may be there under a name Kodi doesn't know.
        pairs: {the old path: [size, when saved]}, known: what Kodi has now, again: see _not_taken. Returns (how many deleted ones, how many we
        didn't dare to)."""
        def same(t):
            return ("movie", t["same"]) if t["kind"] == "movie" else ("episode", names[t["show"]], t["season"], t["episode"])
        names = {s["id"]: kodi.sort_name(s["title"]) for s in after[1]}
        some = self._all(after)
        old = [t for t in some if t["file"] in gone and missing(t["file"], gone[t["file"]])]
        still = {}
        for t in some:
            if t["file"] not in gone:
                still.setdefault(same(t), t)
        lost = [t for t in old if same(t) not in still]
        strange = {(top, *v) for top, some in seen.items() for f, v in some.items() if is_video(f) and os.path.join(top, f) not in known}
        hold = set()
        for t in lost:
            top = gone[t["file"]]
            if top in again:  # Kodi may still find out what those are
                seen[top][os.path.relpath(t["file"], top)] = pairs[t["file"]]
                hold.add(t["file"])
            elif (top, *pairs[t["file"]]) in strange:  # the same size and date: that's this one, with a name Kodi can't do anything with
                hold.add(t["file"])
        lost = [t for t in lost if t["file"] not in hold]
        many = {}
        for t in lost:
            many[gone[t["file"]]] = many.get(gone[t["file"]], 0) + 1
        unsure = {top for top, n in many.items() if n > FEW and n > SHARE * (n + sum(map(is_video, seen[top])))}
        for t in old:
            self._room()
            twin = still.get(same(t))
            if twin is None and (gone[t["file"]] in unsure or t["file"] in hold):
                continue
            if twin:
                ids[t["kind"], t["id"]] = twin["kind"], twin["id"]
                watched.moved(t["file"], twin["file"])
                if t["last"] > twin["last"] or t["plays"] > twin["plays"]:  # the newest place, and the most plays
                    late = t if t["last"] > twin["last"] else twin
                    twin.update(plays=max(t["plays"], twin["plays"]), last=late["last"], at=late["at"], of=late["of"])
                    method, key = SET[t["kind"]]
                    self._ask(method, **{key: twin["id"]}, playcount=twin["plays"], lastplayed=twin["last"], resume={"position": twin["at"], "total": twin["of"]})
            self._ask(REMOVE[t["kind"]], **{SET[t["kind"]][1]: t["id"]})
        return sum(gone[t["file"]] not in unsure for t in lost), sum(gone[t["file"]] in unsure for t in lost)

    @staticmethod
    def _match(path, lib):
        """[(the title, its words)] in that file. ValueError if it's damaged."""
        out, some = [], about_whom(path, *lib)
        for kind, words, season, episode in read_note(path) if some else ():
            for t in some:
                if t["kind"] == kind and (kind != "episode" or episode is None or (season, episode) == (t["season"], t["episode"]) or season is None and episode == t["episode"]):
                    out.append((t, words))
        return out

    def _to_tell(self, notes, lib, seen):
        """Is there anything in those files that Kodi doesn't know yet? (No reason to start it otherwise.)"""
        for top, f in notes:
            try:
                if any(differs(t, words) for t, words in self._match(os.path.join(top, f), lib)):
                    return True
            except (OSError, ValueError):
                seen[top].pop(f, None)  # next time again
        return False

    def _describe(self, notes, lib, first, seen):
        """Hand Kodi the new words. Returns how many titles have them."""
        done = set()
        for top, f in notes:
            self._room()
            try:
                some = self._match(os.path.join(top, f), lib)
            except (OSError, ValueError) as e:
                print("library:", f, e)
                seen[top].pop(f, None)  # next time again
                continue
            for t, words in some:
                if differs(t, words) and not (top in first and t["about"]):
                    method, key = SET[t["kind"]]
                    self._ask(method, **{key: t["id"]}, **words)
                    done.add((t["kind"], t["id"]))
        return len(done)

    # -------------------------------------------------------- what we saw last time
    @staticmethod
    def _load():
        try:
            with open(_place(), encoding="utf-8") as f:
                r = json.load(f)
            if r["kodi"] == kodi.where()[2]:
                return {top: dict(some) for top, some in r["tops"].items()}, dict(r["tries"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        return {}, {}

    @staticmethod
    def _save(seen, tries):
        os.makedirs(os.path.dirname(_place()), exist_ok=True)
        su.write_private(_place(), json.dumps({"kodi": kodi.where()[2], "tops": seen, "tries": tries}))
