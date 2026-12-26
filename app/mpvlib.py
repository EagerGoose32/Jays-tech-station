"""mpv inside our own window: it plays the file and the sound, and hands us each picture as pixels. Talks to libmpv, which comes with a
package of its own (libmpv2). No GTK in here."""
import ctypes as C
import json
import locale
import os
import re
import threading

LIBS = ("libmpv.so.2", "libmpv.so.1")
STRING, SHUTDOWN, START_FILE, END_FILE, LOADED, PLAYING = 1, 1, 6, 7, 8, 21  # what mpv calls these numbers
EOF, ERROR = 0, 4
SIZE, FORMAT, STRIDE, PIXELS = 17, 18, 19, 20
ENGLISH = re.compile(r"(?<![a-z])(en|eng|english)(?![a-z])", re.I)
PARTS = re.compile(r"forced|\bsigns?\b|\bsongs?\b|commentary|karaoke", re.I)  # only a few lines of it, or somebody talking about the movie
DEAF = re.compile(r"(?<![a-z])(sdh|cc|hi)(?![a-z])|hearing", re.I)              # [DOOR CREAKS]
ASIDE = re.compile(r"commentary|audio descri|descriptive|\bAD\b|visually|karaoke|isolated", re.I)  # not the movie's own sound
# What you can pick: {code: (its name, the codes files use, what a track with no code may be called)}
LANGUAGES = {k: (name, {k, *codes.split()}, re.compile(rf"(?<![a-z])({'|'.join([*codes.split(), *names.split()])})(?![a-z])", re.I)) for k, name, codes, names in (
    ("en", "English", "eng", "en english"), ("es", "Spanish", "spa esp", "spanish español castellano latino"), ("fr", "French", "fre fra", "french français"),
    ("de", "German", "ger deu", "german deutsch"), ("it", "Italian", "ita", "italian italiano"), ("pt", "Portuguese", "por", "portuguese português"),
    ("nl", "Dutch", "dut nld", "dutch nederlands"), ("pl", "Polish", "pol", "polish polski"), ("sv", "Swedish", "swe", "swedish svenska"),
    ("ru", "Russian", "rus", "russian русский"), ("hi", "Hindi", "hin", "hindi"), ("ja", "Japanese", "jpn jap", "japanese 日本語"),
    ("ko", "Korean", "kor", "korean 한국어"), ("zh", "Chinese", "chi zho cmn yue", "chinese mandarin cantonese 中文"))}
_lib = None


def _tongue(t):
    """The language a track says it is in, or "" if it doesn't."""
    lang = (t.get("lang") or "").lower().replace("_", "-").split("-")[0]
    return "" if lang in ("", "und", "unk", "mis", "mul", "zxx") else lang


def _speaks(t, want):
    _name, codes, called = LANGUAGES[want]
    return _tongue(t) in codes if _tongue(t) else bool(called.search(t.get("title") or ""))


def audio(tracks, want):
    """(the number of the track to hear, is that another language than you want?). want: one of LANGUAGES, or "" for what the file says.
    mpv goes by what the file calls its default, and that can be any language."""
    some = [t for t in tracks if t.get("type") == "audio"]
    if not some or want not in LANGUAGES:
        return None, False

    def worse(i):
        t = some[i]
        aside = bool(t.get("visual-impaired") or ASIDE.search(t.get("title") or ""))
        return aside, 0 if _speaks(t, want) else 2 if _tongue(t) else 1, not t.get("default"), i  # (one that doesn't say may still be it)
    t = some[min(range(len(some)), key=worse)]
    return t["id"], bool(_tongue(t)) and not _speaks(t, want)


def heard_as(tracks):
    """[(number, what to call it)] of the sound tracks, for a list to pick from."""
    out = []
    for k, t in enumerate((t for t in tracks if t.get("type") == "audio"), 1):
        lang = _tongue(t)
        name = next((n for n, codes, _c in LANGUAGES.values() if lang in codes), lang.upper())
        out.append((t["id"], " · ".join(dict.fromkeys(x for x in (name or f"Track {k}", (t.get("title") or "").strip()) if x))))
    return out


def subtitles(tracks, path):
    """The number of the subtitles to show, or None. mpv's own choice skips those that don't say their language, and takes "forced" ones (only
    the lines in Klingon) over all of it. tracks: mpv's track-list."""
    stem, best = os.path.splitext(os.path.basename(path))[0], []
    for i, t in enumerate(t for t in tracks if t.get("type") == "sub"):
        name, lang = t.get("title") or "", (t.get("lang") or "").lower()
        if t.get("external"):  # a file next to it. Not the one of episode 10 for episode 1
            file = os.path.basename(t.get("external-filename") or "")
            if not file.startswith(stem + "."):
                continue
            name = file[len(stem):]
        known = lang not in ("", "und", "unk", "mis", "zxx")
        english = lang.split("-")[0] in ("en", "eng") or bool(ENGLISH.search(name))
        if known and not english:
            continue
        best.append((bool(t.get("forced") or PARTS.search(name)), not english, bool(t.get("hearing-impaired") or DEAF.search(name)), not t.get("default"), i, t["id"]))
    return min(best)[-1] if best else None


class _Param(C.Structure):
    _fields_ = [("type", C.c_int), ("data", C.c_void_p)]


class _Event(C.Structure):
    _fields_ = [("id", C.c_int), ("error", C.c_int), ("userdata", C.c_uint64), ("data", C.c_void_p)]


class _End(C.Structure):
    _fields_ = [("reason", C.c_int), ("error", C.c_int), ("entry", C.c_int64)]


_Update = C.CFUNCTYPE(None, C.c_void_p)


def lib():
    """libmpv, or None if it isn't installed."""
    global _lib
    if _lib is None:
        for name in LIBS:
            try:
                m = C.CDLL(name)
            except OSError:
                continue
            m.mpv_create.restype = C.c_void_p
            m.mpv_wait_event.restype = C.POINTER(_Event)
            m.mpv_wait_event.argtypes = [C.c_void_p, C.c_double]
            for f, args in (("mpv_initialize", [C.c_void_p]), ("mpv_set_option_string", [C.c_void_p, C.c_char_p, C.c_char_p]),
                            ("mpv_command_async", [C.c_void_p, C.c_uint64, C.POINTER(C.c_char_p)]), ("mpv_wakeup", [C.c_void_p]),
                            ("mpv_get_property_string", [C.c_void_p, C.c_char_p]), ("mpv_free", [C.c_void_p]),
                            ("mpv_set_property_async", [C.c_void_p, C.c_uint64, C.c_char_p, C.c_int, C.c_void_p]), ("mpv_terminate_destroy", [C.c_void_p]),
                            ("mpv_render_context_create", [C.POINTER(C.c_void_p), C.c_void_p, C.POINTER(_Param)]), ("mpv_render_context_free", [C.c_void_p]),
                            ("mpv_render_context_set_update_callback", [C.c_void_p, _Update, C.c_void_p]), ("mpv_render_context_update", [C.c_void_p]),
                            ("mpv_render_context_render", [C.c_void_p, C.POINTER(_Param)])):
                getattr(m, f).argtypes = args
            m.mpv_render_context_set_update_callback.restype = m.mpv_render_context_free.restype = m.mpv_terminate_destroy.restype = m.mpv_wakeup.restype = None
            m.mpv_render_context_update.restype = C.c_uint64
            m.mpv_get_property_string.restype, m.mpv_free.restype = C.c_void_p, None
            _lib = m
            break
    return _lib


class Player:
    """One mpv. picture(): there's a new one in `take()`. told(what, n): "playing", "over" or "bad", about the
    nth thing you asked play() for. Both come from threads of their own.
    Nothing here waits for mpv, so a drive that has to wake up can't hold up the window."""

    def __init__(self, width, height, picture, told, subs=False, speak="", mine=None, **options):
        self.m = lib()
        if self.m is None:
            raise OSError("libmpv isn't installed")
        locale.setlocale(locale.LC_NUMERIC, "C")  # mpv won't start without it: it reads and writes numbers with a point
        self.picture, self.told, self.closed, self.asked = picture, told, False, 0
        self.subs, self.sub, self._choice = subs, None, threading.Lock()  # do you want subtitles, and which ones does this file have
        self.speak, self.mine = speak, dict(mine or {})  # the language you want to hear, and {file: track} where you picked one yourself
        self.tracks, self.path, self.track, self.foreign = [], "", None, False  # foreign: this one isn't in your language, so it gets subtitles
        self.h = C.c_void_p(self.m.mpv_create())
        if not self.h:
            raise OSError("mpv didn't start")
        for k, v in {"vo": "libmpv", "config": "no", "terminal": "no", "input-default-bindings": "no", "osc": "no", "osd-level": "0", "idle": "yes",
                     "ytdl": "no", "load-scripts": "no", "hwdec": "auto-copy-safe", "sid": "no", "sub-auto": "fuzzy",
                     "audio-client-name": "Tech Station TV", **options}.items():
            self.m.mpv_set_option_string(self.h, k.replace("_", "-").encode(), str(v).encode())
        if self.m.mpv_initialize(self.h) < 0:
            self.m.mpv_terminate_destroy(self.h)
            raise OSError("mpv didn't start")
        self.width, self.height, self.stride = width, height, width * 4
        self._room = C.create_string_buffer(self.stride * height + 64)
        self._at = (C.addressof(self._room) + 63) & ~63  # (faster for mpv on a round address)
        self._lock, self._done = threading.Lock(), bytearray(self.stride * height)
        self._due = threading.Event()
        self._called = _Update(lambda _x: self._due.set())  # (kept: C has it too)
        self._size, self._format, self._row = (C.c_int * 2)(width, height), C.c_char_p(b"bgr0"), C.c_size_t(self.stride)
        self._params = (_Param * 5)(_Param(SIZE, C.cast(self._size, C.c_void_p)), _Param(FORMAT, C.cast(self._format, C.c_void_p)),
                                    _Param(STRIDE, C.cast(C.pointer(self._row), C.c_void_p)), _Param(PIXELS, self._at), _Param(0, None))
        self.r, kind = C.c_void_p(), C.c_char_p(b"sw")
        if self.m.mpv_render_context_create(C.byref(self.r), self.h, (_Param * 2)(_Param(1, C.cast(kind, C.c_void_p)), _Param(0, None))) < 0:
            self.m.mpv_terminate_destroy(self.h)
            raise OSError("this mpv can't draw in our window")
        self.m.mpv_render_context_set_update_callback(self.r, self._called, None)
        self._threads = [threading.Thread(target=f, daemon=True) for f in (self._draw, self._listen)]
        for t in self._threads:
            t.start()

    # ------------------------------------------------------------ threads
    def _draw(self):
        while True:
            self._due.wait()
            self._due.clear()
            if self.closed:
                return
            if self.m.mpv_render_context_update(self.r) & 1:
                self.m.mpv_render_context_render(self.r, self._params)  # (waits for the moment this picture is due)
                with self._lock:
                    C.memmove((C.c_char * len(self._done)).from_buffer(self._done), self._at, len(self._done))
                if not self.closed:
                    self.picture()

    def _listen(self):
        n = 0
        while not self.closed:
            e = self.m.mpv_wait_event(self.h, -1).contents
            if e.id == SHUTDOWN:
                return
            if self.closed:
                return
            if e.id == START_FILE:
                n = C.cast(e.data, C.POINTER(C.c_int64)).contents.value  # (mpv counts them too)
            elif e.id == LOADED:
                self._choose()
            elif e.id == PLAYING:
                self.told("playing", n)
            elif e.id == END_FILE:
                end = C.cast(e.data, C.POINTER(_End)).contents
                if end.reason in (EOF, ERROR):  # (or it made room for the next one)
                    self.told("over" if end.reason == EOF else "bad", end.entry)

    def _get(self, name):
        """Waits for mpv, so only on the thread that listens."""
        at = self.m.mpv_get_property_string(self.h, name.encode())
        if not at:
            return ""
        try:
            return C.string_at(at).decode(errors="replace")
        finally:
            self.m.mpv_free(at)

    def _choose(self):
        """Before its first picture: which sound, and which subtitles."""
        path = self._get("path")
        try:
            tracks = json.loads(self._get("track-list") or "[]")
            which = subtitles(tracks, path)
        except (ValueError, KeyError, TypeError) as e:  # (it plays without them)
            print("tv: tracks:", e)
            tracks, which = [], None
        with self._choice:
            self.tracks, self.path, self.sub = tracks, path, which
            self.track = next((t["id"] for t in tracks if t.get("type") == "audio" and t.get("selected")), None)
            self._pick_audio()
            self._show_subs()

    def _pick_audio(self):
        which, self.foreign = audio(self.tracks, self.speak)
        if self.mine.get(self.path) in [n for n, _name in heard_as(self.tracks)]:
            which, self.foreign = self.mine[self.path], False
        self.foreign = self.foreign and self.speak == "en"  # (the subtitles we look for are English)
        if which is not None and which != self.track:
            self.track = which
            self.put("aid", which)

    def _show_subs(self):
        self.put("sid", self.sub if (self.subs or self.foreign) and self.sub is not None else "no")

    # ------------------------------------------------------------ what you can ask
    def want_subs(self, on):
        """Now, and for whatever comes next."""
        with self._choice:
            self.subs, self.foreign = on, False
            self._show_subs()

    def want_audio(self, speak):
        """Another language, now and for whatever comes next."""
        with self._choice:
            self.speak = speak
            self._pick_audio()
            self._show_subs()

    def hear(self, track):
        """This track of what's on now, because you say so. Returns its file."""
        with self._choice:
            self.mine[self.path], self.track, self.foreign = track, track, False
            self.put("aid", track)
            self._show_subs()
            return self.path

    def take(self, into):
        """The newest picture, into a buffer of ours."""
        with self._lock:
            into[:] = self._done

    def do(self, *words):
        if not self.closed:
            self.m.mpv_command_async(self.h, 0, (C.c_char_p * (len(words) + 1))(*[str(w).encode(errors="surrogateescape") for w in words], None))

    def put(self, name, value):
        if not self.closed:
            self.m.mpv_set_property_async(self.h, 0, name.encode(), STRING, C.byref(C.c_char_p(str(value).encode())))

    def play(self, path, at=0.0):
        """at: how far in, 0 to 1. Returns its number, for told()."""
        self.put("start", f"{at * 100:.3f}%" if at > 0 else "none")
        self.put("pause", "no")
        self.put("aid", "auto")  # (or it looks for the number the last one had)
        self.do("loadfile", path)
        self.asked += 1
        return self.asked

    def close(self, wait=5):
        """Takes a moment: not on the GTK thread. In this order, or mpv takes us down with it."""
        if self.closed:
            return
        self.do("stop")      # quiet, whatever happens next
        self.closed = True
        self._due.set()
        self.m.mpv_wakeup(self.h)
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(wait)
        if any(t.is_alive() for t in self._threads):
            return print("tv: mpv is stuck, so we leave it")
        self.m.mpv_render_context_free(self.r)
        self.m.mpv_terminate_destroy(self.h)
