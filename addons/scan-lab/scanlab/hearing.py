"""Is it actually hearing anything? "Nothing flagged" and "the radio is deaf" used to look the same.
No GTK in here, so it's easy to test."""

WARMUP = 25  # seconds before silence means something (a restarted scan first waits for the card to be let go)


def plural(n, one, many):
    return f"{n:,} {one if n == 1 else many}"


def heard(wifi, bt):
    return f"{plural(wifi, 'Wi-Fi network', 'Wi-Fi networks')} and {plural(bt, 'Bluetooth device', 'Bluetooth devices')}"


def deaf(wifi, bt, wifi_on, bt_on, secs):
    """The radios that are switched on but silent: [] when all's well (or it's too early to say)."""
    if secs < WARMUP:
        return []
    return [name for name, on, n in (("Wi-Fi", wifi_on, wifi), ("Bluetooth", bt_on, bt)) if on and not n]


def listening(wifi, bt, wifi_on, bt_on, secs):
    """The line next to the Stop button."""
    if not wifi and not bt:
        return "Listening. The first results take a few seconds." if secs < WARMUP else "Not hearing anything."
    off = [name for name, on in (("Wi-Fi", wifi_on), ("Bluetooth", bt_on)) if not on]
    return f"Hearing {heard(wifi, bt)}." + (f" {off[0]} is set to Off in Settings." if off else "")


def empty(wifi, bt, wifi_on, bt_on, secs, hidden=0, monitor=False, no_password=False, busy=False, channel=None):
    """What the Flagged tab says when its list is empty. hidden = weak guesses that aren't being shown.
    channel = the only Wi-Fi channel anything was heard on, if there's just one."""
    silent = deaf(wifi, bt, wifi_on, bt_on, secs)
    if not wifi and not bt and not silent:
        return "Listening. The first results take a few seconds."
    out = []
    waiting = [n for n, on, c in (("Wi-Fi", wifi_on, wifi), ("Bluetooth", bt_on, bt)) if on and not c and n not in silent]
    if waiting:
        out.append(f"Heard {heard(wifi, bt)} so far. Still waiting for the first {waiting[0]} results.")
    elif wifi or bt:
        out.append(f"Heard {heard(wifi, bt)}. " + (
            f"Nothing it's sure about, but {plural(hidden, 'weak guess is', 'weak guesses are')} hidden: tick 'Show weak "
            "guesses too' to see " + ("it." if hidden == 1 else "them.") if hidden else
            "None of them are on the watch list, so there's nothing to flag. (See 'What it can't see'.)"))
    if channel and wifi and secs >= WARMUP and not monitor:
        out.append(f"All that Wi-Fi is on one channel ({channel}). Unless you're somewhere remote, the card isn't really "
                   "scanning, only hearing the router you're on. Unplug the adapter, plug it back in and press Look again, "
                   "or pick the other card in Settings above.")
    if silent:
        out.append(("It isn't hearing anything at all, so this is NOT an all-clear." if not wifi and not bt else
                    f"It isn't hearing any {silent[0]}, so it could be missing things."))
        if "Wi-Fi" in silent:
            out.append("Wi-Fi: turn off Monitor mode, some Linux versions break it on some cards." if monitor else
                       "Wi-Fi: it needs your password to scan properly. Press Stop, then Start, and type it in." if no_password else
                       "Wi-Fi: the card has been busy with another scan the whole time. Pick the other card in Settings above, or unplug "
                       "the adapter, plug it back in and press Look again." if busy else
                       "Wi-Fi: try the other card in Settings above, and check airplane mode is off.")
        if "Bluetooth" in silent:
            out.append("Bluetooth: check it's switched on (Bluetooth page), or try the other adapter in Settings above.")
    return "\n".join(out)


FRESH = 45  # seconds a device stays in the "Around you" list after it was last heard


def around(live, flagged, q="", now=0):
    """Everything heard lately, flagged things first and then strongest first: [(device, its flag or None)].
    live = the scanner's devices. flagged = {address: flagged device}. Some flags (an attack, a camera that's only
    calling out) aren't networks or gadgets of their own, so those are added from the flagged side."""
    out, used, q = [], set(), q.strip().lower()
    for n in live:
        if now - n["seen"] <= FRESH:
            f = flagged.get(n["mac"])
            used.add(n["mac"] if f else "")
            out.append((n, f))
    out += [({"mac": f["addr"], "type": f["type"], "ssid": f["name"], "rssi": f["rssi"], "seen": f["last"]}, f)
            for k, f in flagged.items() if k not in used]
    if q:
        out = [(n, f) for n, f in out if q in " ".join(
            (n.get("called") or "", n.get("ssid") or "", n["mac"], n.get("maker") or "", (n.get("gadget") or {}).get("model") or "", f["hits"][0].label if f else "")).lower()]
    return sorted(out, key=lambda r: (-(r[1]["hits"][0].score if r[1] else 0), -(r[0].get("rssi") or -100), r[0]["mac"]))


def stuck_text(channel, others, listening, told):
    """The scanning card only hears one channel while another card hears several: it's stuck on the last network it joined
    (the MediaTek MT7921 driver does that). → (what to say, show the fix button?)"""
    if not channel or others < 2:
        return "", False
    say = f"This Wi-Fi card is stuck on channel {channel}. Your other card hears {others} channels right now. "
    if listening:
        return say + ("Now unplug it, wait 5 seconds and plug it back in. It'll carry on by itself." if told else
                      "Unplug it, wait 5 seconds and plug it back in."), False
    return say + "It gets stuck like this after joining a network, so keep it for listening only.", True


def planes_line(on, answered, flying, lost, err, wait, age, blocked=""):
    """The small print under "Planes nearby". A feed that isn't answering mustn't look like it's still loading."""
    if not on:
        return "Off"
    if blocked:
        return blocked
    if err:
        again = f"Trying again in {wait} s." if wait > 0 else "Trying again…"
        return (f"Last answer was {age}. " if answered else "The plane sites aren't answering. ") + again
    if answered:
        return f"{flying} in the air"
    return "Needs to know where you are" if lost else "Looking…"
