"""Is there a newer Tech Station on GitHub? Reads one small public text file (CHANGELOG.md) and compares its newest version
with this one. Sends nothing about you or this PC. Only runs when you press Check now or switch on the daily check.
What changed in the versions you already have comes from the copy of that file on this PC, so that needs no internet.

No windows in here."""
import html
import os
import re
import shlex
import time
import urllib.error
import urllib.request

import privacy
import sysutil as su

REPO = "https://github.com/EagerGoose32/Jays-tech-station"
FEED = "https://raw.githubusercontent.com/EagerGoose32/Jays-tech-station/main/CHANGELOG.md"
EVERY = 24 * 3600   # seconds between automatic checks
HERE = os.path.dirname(os.path.abspath(__file__))
OURS = (os.path.join(HERE, "CHANGELOG.md"), os.path.join(HERE, "..", "CHANGELOG.md"))   # installed, or run from its folder


def number(v):
    """'3.10.0' → (3, 10, 0), so 3.10 counts as newer than 3.9."""
    return tuple(int(n) for n in re.findall(r"\d+", v)[:3])


def parse(text, most=300):
    """The changelog as [(version, [what changed, …])], in the file's order (newest first). Notes are cut at `most` letters
    (None: not at all)."""
    out = []
    for line in text.splitlines():
        head = re.match(r"##\s+v?(\d+\.\d+(?:\.\d+)?)\b", line)
        if head:
            out.append((head[1], []))
        elif out and line.startswith("- "):
            out[-1][1].append(line[2:].strip()[:most])
    return out


def newer(entries, mine):
    """Only the versions newer than yours, newest first."""
    return sorted((e for e in entries if number(e[0]) > number(mine)), key=lambda e: number(e[0]), reverse=True)


def past(mine, n=3):
    """The last n updates up to the version you have, newest first, in full. [] if the changelog isn't on this PC."""
    for path in OURS:
        try:
            with open(path, encoding="utf-8") as f:
                entries = parse(f.read(), None)
        except (OSError, ValueError):
            continue
        had = [e for e in entries if number(e[0]) <= number(mine)]
        return sorted(had, key=lambda e: number(e[0]), reverse=True)[:n]
    return []


def markup(notes):
    """Notes as a list for a label: the changelog's **bold** is bold, and anything else shows as it was written."""
    lines = (re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(n)).replace("**", "") for n in notes)
    return "\n".join(f"  • {line}" for line in lines)


def fetch():
    """What GitHub has. Raises if it can't be reached. Not on the GTK thread."""
    if su.FAKE:
        with open(os.path.join(su.FAKE, "changelog.md"), encoding="utf-8") as f:
            text = f.read()
    else:
        req = urllib.request.Request(FEED, headers={"User-Agent": "JaysTechStation"})
        with privacy.urlopen(req, "updates", timeout=12) as r:
            text = r.read(200_000).decode("utf-8", "replace")
    entries = parse(text)
    if not entries:
        raise ValueError("GitHub's answer didn't make sense")
    return entries


def explain(err):
    if isinstance(err, urllib.error.HTTPError):
        return f"GitHub answered with an error ({err.code}). Try again later."
    if isinstance(err, privacy.Blocked):
        return f"Didn't check. {err}."
    if isinstance(err, OSError):
        return "Couldn't reach GitHub. Are you online?"
    return f"Couldn't check: {err}"


# ------------------------------------------------------------------ what we remember between starts
def state():
    s = su.conf_get("update_state")
    return s if isinstance(s, dict) else {}


def remember(**kw):
    su.conf_set("update_state", {**state(), **kw})


def auto():
    return bool(su.conf_get("update_check", False))


def due(now=None):
    last = state().get("last") or 0
    return abs((now or time.time()) - last) >= EVERY   # abs: the clock may have been wrong last time


def waiting(mine):
    """Newer versions found by an earlier check: [(version, notes)]. Empty once you've updated."""
    return newer([(str(v), list(n)) for v, n in state().get("found") or []], mine)


# ------------------------------------------------------------------ updating
def source():
    """The folder Tech Station was installed from, or None if it's gone."""
    for d in (su.conf_get("source_dir"), os.path.join(su.HOME, "jays-tech-station"), os.path.join(su.HOME, "Jays-tech-station")):
        if d and os.path.isfile(os.path.join(d, "install.sh")):
            return d
    return None


def fresh_folder():
    for name in ("jays-tech-station", "jays-tech-station-git"):
        d = os.path.join(su.HOME, name)
        if not os.path.exists(d):
            return d
    return os.path.join(su.HOME, time.strftime("jays-tech-station-%Y%m%d-%H%M%S"))


def command():
    """The bash line that updates. A folder from `git clone` goes to the newest main, also when it's on another branch: a branch you
    once tried never gets anything new, so pulling that one would install the same version over and over. Changes of your own are
    never thrown away: git stops, and so do we. A folder from a zip can't pull, so that gets a fresh clone next to it."""
    src = source()
    git = "{ command -v git >/dev/null || sudo apt-get install -y git; }"
    if src and os.path.exists(os.path.join(src, ".git")):
        d = shlex.quote(src)
        main = "refs/remotes/origin/main"
        get = (f"{{ {{ git -C {d} fetch origin +main:{main} && "
               f"{{ git -C {d} show-ref -q --verify refs/heads/main || {{ git -C {d} branch --no-track main {main} && "
               f"git -C {d} config branch.main.remote origin && git -C {d} config branch.main.merge refs/heads/main; }}; }} && "
               f"git -C {d} checkout -q main && git -C {d} merge --ff-only {main}; }} || "
               "{ echo; echo 'Not updated: git could not bring this folder up to date (see above).'; "
               "echo 'If you changed files in it, that is usually why.'; false; }; }")
    else:
        d = shlex.quote(fresh_folder())
        get = f"git clone {REPO}.git {d}"
    return f"{git} && {get} && cd {d} && bash install.sh --yes"
