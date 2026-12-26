"""Copy the ISO library to the Ventoy stick, and only if asked, delete what isn't in the library any more.

Deleting is the part that can hurt, so: a library that can't be found or is empty never deletes anything (its drive
is probably unplugged), new files are copied before old ones go, and everything is checked again right before that."""
import os
import shutil
from collections import namedtuple

import drives as dv
import sysutil as su

# copy: [(name, size)] · delete: [(name, size, mtime)] · dev: which file system the stick was
Plan = namedtuple("Plan", "folder stick dev copy delete")


class CantSync(Exception):
    """Said to the user as it is."""


def _names(folder):
    """What's in the folder by name, also what can't be opened right now. The stick doesn't tell Mint.iso from mint.iso."""
    return {f.lower() for f in os.listdir(folder)}


def _stick_dev(stick):
    try:
        if os.path.ismount(stick):
            return os.stat(stick).st_dev
    except OSError:
        pass
    raise CantSync("The stick isn't there any more. Plug it in and try again.")


def plan(folder, stick, prune=False):
    """What a sync would do. Changes nothing. Raises CantSync if it had better not."""
    dev = _stick_dev(stick)
    try:
        names = _names(folder)
        on_stick = _names(stick)
    except OSError as e:
        where = "the stick" if e.filename == stick else f"your ISO folder ({folder})"
        raise CantSync(f"Can't read {where}, so nothing was changed. Is its drive plugged in?") from e
    lib = dv.list_isos(folder)
    if not lib:
        raise CantSync(f"There are no ISOs in {folder}, so nothing was changed on the stick. "
                       "If they're on another drive, plug it in first.")
    copy = [(f, s) for f, s, _t in lib if f.lower() not in on_stick]
    delete = [i for i in dv.list_isos(stick) if i[0].lower() not in names] if prune else []
    need, free = sum(s for _f, s in copy), shutil.disk_usage(stick).free
    if need > free:
        raise CantSync(f"Not enough room on the stick: need {su.human(need)}, have {su.human(free)}.")
    return Plan(folder, stick, dev, copy, delete)


def _copy(src, dst, step):
    """Copy under another name first, so a copy that stops halfway never looks like a whole ISO."""
    part = dst + ".part"
    try:
        with open(src, "rb") as a, open(part, "wb") as b:
            while True:
                chunk = a.read(8 * 1024 * 1024)
                if not chunk:
                    break
                b.write(chunk)
                step(len(chunk))
            b.flush()
            os.fsync(b.fileno())
        os.replace(part, dst)
    except OSError:
        try:
            os.remove(part)
        except OSError:
            pass
        raise


def run(p, progress=lambda name, done, total: None):
    """Do what the plan says. Returns (copied, deleted). If a copy fails, nothing is deleted."""
    if _stick_dev(p.stick) != p.dev:
        raise CantSync("That's a different stick now, so nothing was changed. Press 'Sync to stick' again.")
    total, done = sum(s for _f, s in p.copy) or 1, 0
    for name, _size in p.copy:
        def step(n, name=name):
            nonlocal done
            done += n
            progress(name, done, total)
        _copy(os.path.join(p.folder, name), os.path.join(p.stick, name), step)
    if not p.delete:
        return len(p.copy), 0
    # Copying takes minutes: look again, and only delete what was agreed to and is still the same file
    now = plan(p.folder, p.stick, prune=True)
    if now.dev != p.dev:
        raise CantSync("The stick was swapped, so nothing was deleted.")
    gone = [i for i in p.delete if i in now.delete]
    for name, _size, _mtime in gone:
        os.remove(os.path.join(p.stick, name))
    return len(p.copy), len(gone)
