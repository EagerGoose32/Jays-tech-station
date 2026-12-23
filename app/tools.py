"""The Security tools page's catalog: well-known, dual-use security tools Tech Station can spot, launch, and keep up to
date. Everything here is the kind of thing that ships in the normal Linux repos and that you point at your own
network or your own data — scanners, analyzers, password-hash auditors. Attack frameworks whose job is to deceive
or break into other people (phishing kits, keystroke injectors, jammers) are deliberately not in this list.

No GTK here. Detection, version reading and the update check are small and testable; launching and installing live
in the page and the root helper."""
import re

import sysutil as su

# id, name, what it's for, apt package, command-line binaries, a GUI binary if there is one, category
CATALOG = [
    {"id": "nmap", "name": "Nmap", "what": "Scan a network for open ports and services", "pkg": "nmap",
     "bins": ["nmap"], "gui": "zenmap", "gui_pkg": "zenmap", "cat": "Recon"},
    {"id": "wireshark", "name": "Wireshark", "what": "Capture and dissect network traffic in depth", "pkg": "wireshark",
     "bins": ["wireshark", "tshark"], "gui": "wireshark", "gui_pkg": "wireshark", "cat": "Analysis"},
    {"id": "tcpdump", "name": "tcpdump", "what": "Capture packets from the command line", "pkg": "tcpdump",
     "bins": ["tcpdump"], "gui": "", "gui_pkg": "", "cat": "Analysis"},
    {"id": "aircrack", "name": "Aircrack-ng", "what": "Monitor-mode Wi-Fi capture and WPA handshake auditing",
     "pkg": "aircrack-ng", "bins": ["aircrack-ng", "airodump-ng"], "gui": "", "gui_pkg": "", "cat": "Wi-Fi"},
    {"id": "john", "name": "John the Ripper", "what": "Audit password-hash strength / recover your own hashes",
     "pkg": "john", "bins": ["john"], "gui": "johnny", "gui_pkg": "johnny", "cat": "Passwords"},
    {"id": "hashcat", "name": "Hashcat", "what": "GPU-accelerated password-hash auditing / recovery", "pkg": "hashcat",
     "bins": ["hashcat"], "gui": "", "gui_pkg": "", "cat": "Passwords"},
    {"id": "gnupg", "name": "GnuPG", "what": "The engine behind the Encryption page (PGP)", "pkg": "gnupg",
     "bins": ["gpg", "gpg2"], "gui": "", "gui_pkg": "", "cat": "Encryption"}]

# the only package names the root helper will install — nothing else, whatever the app asks
INSTALLABLE = sorted({t["pkg"] for t in CATALOG} | {t["gui_pkg"] for t in CATALOG if t["gui_pkg"]})


def installed(tool):
    """Which of a tool's binaries are on PATH. [] means it isn't installed."""
    return [b for b in tool["bins"] + ([tool["gui"]] if tool["gui"] else []) if su.have(b)]


def version(binary):
    rc, out, err = su.run([binary, "--version"], timeout=6)
    return parse_version((out + "\n" + err)) if rc in (0, 1) else ""


def parse_version(text):
    """Pull the first version-looking number out of a tool's --version blurb."""
    m = re.search(r"\b(\d+\.\d+(?:\.\d+)?(?:[-\w.]*)?)\b", text or "")
    return m.group(1) if m else ""


def update_state(pkg):
    """Read apt's view of a package: (installed_version, candidate_version). Read-only, no root."""
    rc, out, _ = su.run(["apt-cache", "policy", pkg], timeout=10)
    if rc != 0:
        return ("", "")
    return (_policy(out, "Installed"), _policy(out, "Candidate"))


def _policy(text, field):
    m = re.search(rf"^\s*{field}:\s*(.+)$", text, re.M)
    v = m.group(1).strip() if m else ""
    return "" if v in ("(none)", "") else v


def update_label(pkg):
    """A short word on whether an update is waiting. ('', '') when apt can't tell us."""
    ins, cand = update_state(pkg)
    if not ins:
        return "not installed", ""
    if cand and cand != ins:
        return "update available", f"{ins} → {cand}"
    return "up to date", ins
