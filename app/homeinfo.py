"""What the Home page says: a line about every page, the common jobs, what needs a look, and how the cards are spread out.
No GTK in here, so tests can run it anywhere."""
import sysutil as su

# One plain line per page. Write it for someone who's used Linux for a week.
ABOUT = {
    "health": "Temperatures, memory and what went wrong lately",
    "drives": "Space, drive health, USB sticks, erasing",
    "backups": "Save copies of your files, get them back",
    "power": "Battery, sleep, speed, restart into Windows",
    "display": "Brightness, night light, screens, graphics card",
    "network": "Your connection, adapters, hotspot, best channel",
    "bluetooth": "Pair and manage headphones, controllers and more",
    "wardrive": "Map the Wi-Fi around you while you move",
    "scanlab": "Spot cameras, trackers, drones and planes",
    "netwatch": "Who's on my Wi-Fi? See them, pause them",
    "sniffer": "Which sites and devices this PC is talking to",
    "pentest": "Open ports and weak spots. Not a virus scan",
    "safety": "Is this Wi-Fi safe? For hotels and cafés",
    "crypto": "Lock files and messages with a key (PGP)",
    "toolbox": "Nmap, Wireshark and other testing tools",
    "wallet": "Make and keep crypto wallet keys, offline",
    "privacy": "How private this PC is, and what this app sends",
    "audio": "Speakers, mic, volume and headphones",
    "mouse": "Speed, buttons and lights",
    "keyboard": "Lights, key changes and shortcuts",
    "controller": "PlayStation controller: buttons, sounds, battery",
    "capture": "Record or play a console through a capture card",
    "phone": "Copy photos, mirror the screen, remove junk apps",
    "keys": "Use your phone as a keyboard and touchpad",
    "watch": "Smartwatch: apps, music, settings",
    "quest": "Set up and sideload a VR headset",
    "androiddev": "Build, install and debug Android apps",
    "jobs": "Check in a repair, quotes, bills and customers",
    "repairkit": "Make and update the repair USB stick",
    "transfer": "Move someone's files from an old PC to a new one",
    "settings": "Updates, startup, look, your data",
}

# On Home until you've pinned something: (what you'd say, the page or tab it opens)
COMMON = [("My Wi-Fi is slow", "channels"), ("Sound from the wrong place", "audio"), ("Who's on my Wi-Fi?", "netwatch"),
          ("PC is slow or hot", "health"), ("Back up my files", "backups")]
REPAIR = ["jobs", "repairkit", "transfer"]  # "I fix PCs for people" pins these

HOT = 90              # °C, and it has to stay there a while
HOT_NOTES = 3         # readings in a row (they're 10 seconds apart)
BACKUP_LATE = 14 * 86400


# ---------------------------------------------------------------- pins
def pins(available=None):
    """Pinned pages, in the order you pinned them. A page whose add-on is gone is skipped, not forgotten."""
    mine = [p for p in su.conf_get("home_pins", []) or [] if isinstance(p, str)]
    return mine if available is None else [p for p in mine if p in available]


def pin(pid, on=None):
    """Pin or unpin (on=None: the other way round). True if it's pinned now."""
    mine = pins()
    on = pid not in mine if on is None else on
    if on and pid not in mine:
        mine.append(pid)
    elif not on:
        mine = [p for p in mine if p != pid]
    su.conf_set("home_pins", mine)
    return on


# ---------------------------------------------------------------- what needs a look
def notices(now, notes, full=False, found=(), last_backup=None, space=()):
    """[(level, title, detail, page)], worst first. Empty means there's nothing to say, so Home shows nothing.
    notes: vitals' (when, readings). found: the Health page's findings you haven't cleared. space: what space.notices() says."""
    out = list(space)
    if full:
        out.append(("bad", "Memory is almost full", "Save your work and close something, or Linux will close an app for you.", "health"))
    temps = [v.get("cpu_t") for _t, v in list(notes)[-HOT_NOTES:]]
    if len(temps) == HOT_NOTES and all(t is not None and t >= HOT for t in temps):
        out.append(("warn", f"The processor is running hot ({temps[-1]:.0f}°C)", "Fine for a moment. If it stays there, check the "
                    "fans and vents.", "health"))
    real = sorted((f for f in found if f["level"] in ("bad", "warn")), key=lambda f: f["level"] != "bad")
    if real:
        names = [f["title"] for f in real]
        level = "bad" if any(f["level"] == "bad" for f in real) else "warn"
        out.append((level, names[0] if len(real) == 1 else f"{len(real)} things worth a look",
                    "From this PC's log, the last 7 days." if len(real) == 1 else
                    " · ".join(names[:3]) + (f" · and {len(names) - 3} more" if len(names) > 3 else ""), "health"))
    if last_backup and now - last_backup > BACKUP_LATE:
        out.append(("warn", f"Your last backup was {int((now - last_backup) // 86400)} days ago", "Plug in the backup drive when you "
                    "get a chance.", "backups"))
    return sorted(out, key=lambda n: n[0] != "bad")


def live(notes):
    """'CPU 54°C · graphics 47°C · memory 36%' from the newest reading, or ''."""
    if not notes:
        return ""
    v = notes[-1][1]
    return " · ".join(f"{name} {v[k]:.0f}{unit}" for k, name, unit in
                      (("cpu_t", "CPU", "°C"), ("gpu_t", "graphics", "°C"), ("ram", "memory", "%")) if v.get(k) is not None)


# ---------------------------------------------------------------- the cards
def spread(sizes, columns):
    """Which cards go in which column, so the columns end up about as long as each other. Biggest first, then back into
    your own order: [[0, 1], [2, 4], [3]]"""
    cols = [[0, []] for _ in range(max(1, min(columns, len(sizes))))]
    for i in sorted(range(len(sizes)), key=lambda i: -sizes[i]):
        c = min(cols, key=lambda c: c[0])
        c[0] += sizes[i] + 1.5  # the card's own title and edges
        c[1].append(i)
    return sorted(sorted(c[1]) for c in cols if c[1])
