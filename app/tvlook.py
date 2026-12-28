"""How the TV's picture looks and its shows sound, the way you like it: every choice there is, once, for the TV's own menu (tvmenu.py) and TV setup
(tvsetup.py). And what mpv gets for it. No GTK in here.

mpv has a brightness, contrast and saturation of its own. They do nothing here: it takes them, and says them back, but they belong to drawing on the
graphics card, and we get our pictures as pixels. So it's a filter, `eq`: about 1% of a core for 1080p, where others that do the same take 25% to 130%.
One filter that mpv doesn't understand and nothing plays any more, so what goes in there is only ever made of the numbers below, never of what's in a file."""
import sysutil as su
import tv

MOST = 10        # a slider goes from -10 to 10. 0 is what the look itself has
TONE = 4         # and these from -4 to 4
DB = 1.5         # decibels, for one step of those
LATE = 50        # milliseconds the sound moves at a time
LATEST = 1000    # and how far
SLIDERS = (("bright", "Brightness", "How light the dark parts are."), ("contrast", "Contrast", "How far light and dark are apart."),
           ("color", "Color", "All the way down is black and white."), ("warm", "Warmth", "Up is more like a lamp, down more like daylight."))
TONES = (("bass", "Bass"), ("treble", "Treble"))
# {its name in the settings: (what it's called, where its sliders start, one more filter)}
LOOKS = {"": ("Standard", {}, ""),
         "movie": ("Movie", {"contrast": -0.5, "color": -0.5, "warm": 2}, ""),
         "cartoon": ("Cartoon", {"contrast": 1.5, "color": 3}, ""),
         "night": ("Night", {"bright": -2, "contrast": -2.5, "color": -1, "warm": 4}, ""),
         "worn": ("Worn-out tube", {"bright": 1, "contrast": -2, "color": -2.5, "warm": 3}, "scale=480:360,gblur=sigma=2.2:sigmaV=0.1:planes=6")}  # (the colors run, like on a cable)
VOICES = {"": ("Normal", ""),
          "clear": ("Clear voices", "equalizer=f=2500:t=o:w=1.6:g=5,bass=g=-4:f=140,volume=-2dB"),         # (as loud as without)
          "night": ("Late night", "acompressor=threshold=-26dB:ratio=6:attack=5:release=300:makeup=2.5")}   # quiet and loud were 20 dB apart, and now 6
LIMIT = "alimiter=limit=0.9:level=0"  # (more bass and treble can be too much)


def number(v, most):
    """What's in the settings can be anything."""
    return max(-most, min(most, v)) if isinstance(v, (int, float)) and v == v else 0


# ------------------------------------------------------------------ the picture
def _all():
    some = su.conf_get("tv_picture", {})
    return some if isinstance(some, dict) else {}


def own(n):
    """Does that channel have a picture of its own? (n: the number you see. It's kept by ours, so it moves along)"""
    return isinstance(_all().get(str(tv.ours(n))), dict)


def _whose(n):
    return str(tv.ours(n)) if own(n) else "all"


def look(n):
    """Which one that channel has now."""
    mine = _all().get(_whose(n))
    is_ = mine.get("look", "") if isinstance(mine, dict) else ""
    return is_ if isinstance(is_, str) and is_ in LOOKS else ""


def moved(n):
    """{slider: how far you moved it} for the look it has. Every look has its own."""
    mine = _all().get(_whose(n))
    by = mine.get("by") if isinstance(mine, dict) else None
    some = by.get(look(n)) if isinstance(by, dict) else None
    return {k: round(number(some.get(k), MOST)) for k, *_x in SLIDERS} if isinstance(some, dict) else {k: 0 for k, *_x in SLIDERS}


def called(n):
    return LOOKS[look(n)][0] + ", adjusted" * any(moved(n).values())


def _change(n, look_, by=None):
    some, who = _all(), _whose(n)
    mine = some.get(who) if isinstance(some.get(who), dict) else {}
    its = dict(mine["by"]) if isinstance(mine.get("by"), dict) else {}
    if by is not None:
        its[look_] = {k: v for k, v in by.items() if v}
        if not its[look_]:
            del its[look_]
    some[who] = {"look": look_, "by": its}
    su.conf_set("tv_picture", some)


def want_look(n, which):
    _change(n, which if which in LOOKS else "")


def move(n, slider, to):
    _change(n, look(n), {**moved(n), slider: round(number(to, MOST))})


def back_to_normal(n):
    """The sliders of the look it has. The others keep theirs."""
    _change(n, look(n), {})


def only_here(n, on):
    """This channel gets a picture of its own, which starts as what it has now. Or it goes along with the rest again."""
    some, k = _all(), str(tv.ours(n))
    if on:
        some[k] = some.get("all", {"look": "", "by": {}})
    else:
        some.pop(k, None)
    su.conf_set("tv_picture", some)


def picture_chain(n):
    """mpv's `vf` for that channel. "" if there's nothing to do."""
    _name, start, more = LOOKS[look(n)]
    v = {k: start.get(k, 0) + to for k, to in moved(n).items()}
    if not any(v.values()) and not more:
        return ""
    v = {k: number(x, MOST * 1.5) for k, x in v.items()}
    eq = (f"eq=brightness={v['bright'] * 0.02:.3f}:contrast={1 + v['contrast'] * 0.05:.3f}:saturation={max(0, 1 + v['color'] * 0.1):.3f}"
          f":gamma_r={1 + v['warm'] * 0.025:.3f}:gamma_b={1 - v['warm'] * 0.025:.3f}")
    return f"lavfi=[{eq}{',' + more if more else ''}]"


# ------------------------------------------------------------------ the sound
def voices():
    is_ = su.conf_get("tv_voices", "")
    return is_ if isinstance(is_, str) and is_ in VOICES else ""


def tone(which):
    return round(number(su.conf_get(f"tv_{which}", 0), TONE))


def sound_chain():
    """What goes after the leveling, and before the TV's own speaker: a list, for `af`."""
    out = [VOICES[voices()][1]] if voices() else []
    low, high = tone("bass"), tone("treble")
    if low:
        out.append(f"bass=g={low * DB:g}:f=110")
    if high:
        out.append(f"treble=g={high * DB:g}:f=6000")
    return out + [LIMIT] * bool(low > 0 or high > 0)


def late(where):
    """Milliseconds the sound comes later than the picture, for these speakers or headphones. Less than 0: sooner."""
    some = su.conf_get("tv_lips", {})
    return round(number(some.get(where), LATEST)) if isinstance(some, dict) else 0


def want_late(where, ms):
    some = su.conf_get("tv_lips", {})
    some = {k: v for k, v in some.items() if k != where} if isinstance(some, dict) else {}
    ms = round(number(ms, LATEST))
    su.conf_set("tv_lips", {**some, where: ms} if ms else some)


def signed(v):
    """+2, 0 or −2"""
    return f"+{v}" if v > 0 else f"−{-v}" if v else "0"


def said_late(ms):
    return f"{abs(ms) / 1000:.2f} s {'later' if ms > 0 else 'sooner'}" if ms else "As it is"
