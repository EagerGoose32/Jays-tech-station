"""Keep the ISO library current: find newer versions of the tools you already have, download them from
the official site, and only keep a download whose SHA-256 matches the checksum the project publishes.

Families it can update by itself: Linux Mint, Ubuntu (LTS) and SystemRescue. Everything else on the
'Where to download tools' list opens its download page instead."""
import hashlib
import os
import re
import urllib.request

import privacy
import sysutil as su

UA = {"User-Agent": "JaysTechStation (ISO updater)"}


def _get(url, timeout=20):
    with privacy.urlopen(urllib.request.Request(url, headers=UA), "downloads", timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _ver(v):
    return tuple(int(x) for x in re.findall(r"\d+", v))


def _sha_from(text, filename):
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == filename and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            return parts[0].lower()
    return None


# ------------------------------------------------------------------ families
def _mint(edition):
    base = "https://mirrors.edge.kernel.org/linuxmint/stable/"
    vers = sorted(set(re.findall(r'href="(\d+(?:\.\d+)?)/"', _get(base))), key=_ver)
    if not vers:
        raise RuntimeError("couldn't read the Linux Mint mirror")
    v = vers[-1]
    name = f"linuxmint-{v}-{edition}-64bit.iso"
    sha = _sha_from(_get(f"{base}{v}/sha256sum.txt"), name)
    return v, name, f"{base}{v}/{name}", sha


def _ubuntu(_edition):
    base = "https://releases.ubuntu.com/"
    vers = [v for v in set(re.findall(r'href="(\d\d\.04(?:\.\d+)?)/"', _get(base))) if int(v[:2]) % 2 == 0]
    if not vers:
        raise RuntimeError("couldn't read releases.ubuntu.com")
    v = sorted(vers, key=_ver)[-1]
    sums = _get(f"{base}{v}/SHA256SUMS")
    name = next((p.lstrip("*") for line in sums.splitlines() for p in line.split()[1:]
                 if re.fullmatch(r"\*?ubuntu-[\d.]+-desktop-amd64\.iso", p)), None)
    if not name:
        raise RuntimeError("no desktop ISO in Ubuntu's checksum list")
    real_v = re.search(r"ubuntu-([\d.]+)-desktop", name).group(1)
    return real_v, name, f"{base}{v}/{name}", _sha_from(sums, name)


def _sysrescue(_edition):
    page = _get("https://www.system-rescue.org/Download/")
    vers = sorted(set(re.findall(r"systemrescue-(\d+\.\d+)-amd64\.iso", page)), key=_ver)
    if not vers:
        raise RuntimeError("couldn't read system-rescue.org")
    v = vers[-1]
    name = f"systemrescue-{v}-amd64.iso"
    sha = _sha_from(_get(f"https://www.system-rescue.org/releases/{v}/{name}.sha256"), name)
    return v, name, f"https://fastly-cdn.system-rescue.org/releases/{v}/{name}", sha


# (name, regex for your local file → (version, edition), latest(edition) function)
FAMILIES = [
    ("Linux Mint", re.compile(r"linuxmint-([\d.]+)-(cinnamon|mate|xfce)-64bit\.iso$"), _mint),
    ("Ubuntu", re.compile(r"ubuntu-([\d.]+)-(desktop)-amd64\.iso$"), _ubuntu),
    ("SystemRescue", re.compile(r"systemrescue-([\d.]+)-(amd64)\.iso$"), _sysrescue),
]


def check(folder):
    """[{family, have, have_file, latest, name, url, sha, newer, error}] for the tools in your library."""
    out = []
    files = [f for f in su.listdir(folder) if f.lower().endswith(".iso")]
    for fam, rx, fn in FAMILIES:
        mine = [(m.group(1), m.group(2), f) for f in files for m in [rx.search(f)] if m]
        if not mine:
            continue
        have, edition, have_file = sorted(mine, key=lambda x: _ver(x[0]))[-1]
        row = {"family": fam, "have": have, "have_file": have_file, "edition": edition}
        try:
            if su.FAKE:
                latest, name, url, sha = {"Linux Mint": ("22.2", f"linuxmint-22.2-{edition}-64bit.iso", "", "0" * 64)}.get(
                    fam, (have, have_file, "", "0" * 64))
            else:
                latest, name, url, sha = fn(edition)
            row.update(latest=latest, name=name, url=url, sha=sha, newer=_ver(latest) > _ver(have))
        except Exception as e:  # noqa: BLE001
            row.update(error=str(e), newer=False)
        out.append(row)
    return out


def download(row, folder, progress=None, cancel=lambda: False):
    """Download row['url'] into folder, checking SHA-256 on the way. Returns the new file's path.
    The file only gets its real name once the checksum matches."""
    if not row.get("sha"):
        raise RuntimeError(f"{row['family']} didn't publish a checksum I could read, so I won't download it blind.")
    dst = os.path.join(folder, row["name"])
    part = dst + ".part"
    h = hashlib.sha256()
    req = urllib.request.Request(row["url"], headers=UA)
    with privacy.urlopen(req, "downloads", timeout=60) as r, open(part, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            if cancel():
                f.close()
                os.remove(part)
                raise RuntimeError("Download stopped.")
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if h.hexdigest() != row["sha"]:
        os.remove(part)
        raise RuntimeError("The download didn't match the official checksum, so it was deleted. Try again later.")
    os.replace(part, dst)
    return dst
