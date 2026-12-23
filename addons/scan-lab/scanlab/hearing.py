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
    return f"Hearing {heard(wifi, bt)}." + (f" {off[0]} is set to Off below." if off else "")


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
                   "or pick the other card above.")
    if silent:
        out.append(("It isn't hearing anything at all, so this is NOT an all-clear." if not wifi and not bt else
                    f"It isn't hearing any {silent[0]}, so it could be missing things."))
        if "Wi-Fi" in silent:
            out.append("Wi-Fi: turn off Monitor mode, some Linux versions break it on some cards." if monitor else
                       "Wi-Fi: it needs your password to scan properly. Press Stop, then Start, and type it in." if no_password else
                       "Wi-Fi: the card has been busy with another scan the whole time. Pick the other card above, or unplug "
                       "the adapter, plug it back in and press Look again." if busy else
                       "Wi-Fi: try the other card above, and check airplane mode is off.")
        if "Bluetooth" in silent:
            out.append("Bluetooth: check it's switched on (Bluetooth page), or try the other adapter above.")
    return "\n".join(out)
