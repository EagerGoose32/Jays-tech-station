"""Reads what the Audio page's Codecs area shows: the sound chip, the format each output is actually running at, and —
for Bluetooth headphones — which codec (SBC, AAC, aptX, LDAC…) is in use and which ones the device could use. Pure
parsing, no GTK, so it's easy to test; the page does the pactl/proc reading and hands the text in here."""
import re

# Bluetooth codec ids (as they appear in PipeWire/PulseAudio profile names) -> friendly names, worst to best-ish
CODECS = {"sbc": "SBC", "sbc_xq": "SBC-XQ", "aac": "AAC", "aptx": "aptX", "aptx_hd": "aptX HD", "aptx_ll": "aptX LL",
          "aptx_adaptive": "aptX Adaptive", "ldac": "LDAC", "faststream": "FastStream", "opus_05": "Opus",
          "lc3": "LC3", "samsung_hd": "Samsung HD", "samsung_sc": "Samsung Scalable",
          "msbc": "mSBC", "cvsd": "CVSD"}
QUALITY = {"SBC": "basic, works everywhere", "SBC-XQ": "better SBC", "AAC": "good (Apple-friendly)",
           "aptX": "good, low latency", "aptX HD": "high quality", "aptX LL": "lowest latency",
           "aptX Adaptive": "high quality, adjusts", "LDAC": "highest quality", "LC3": "modern, efficient"}


def parse_hda(text):
    """The sound chip name(s) from /proc/asound/card*/codec#* — e.g. ['Realtek ALC256']."""
    seen = []
    for m in re.finditer(r"^Codec:\s*(.+)$", text or "", re.M):
        name = m.group(1).strip()
        if name and name not in seen:
            seen.append(name)
    return seen


def pretty_format(spec):
    """pactl's 'sample_specification' (e.g. 's16le 2ch 48000Hz') -> '16-bit · 48.0 kHz · stereo'."""
    if not spec:
        return ""
    depth = re.search(r"\b([su])(\d{1,2})|\bfloat(\d{2})", spec)
    ch = re.search(r"(\d+)ch", spec)
    rate = re.search(r"(\d+)Hz", spec)
    parts = []
    if depth:
        parts.append(f"{depth.group(2) or depth.group(3)}-bit" + (" float" if depth.group(3) else ""))
    if rate:
        parts.append(f"{int(rate.group(1)) / 1000:g} kHz")
    if ch:
        parts.append({1: "mono", 2: "stereo"}.get(int(ch.group(1)), f"{ch.group(1)} channels"))
    return " · ".join(parts)


def _friendly(codec):
    """'aptx_hd' or 'aptX-HD' -> 'aptX HD'. Names we don't know are shown as they are."""
    return CODECS.get(re.sub(r"[\s-]+", "_", codec.strip().lower()), codec.strip())


def codec_name(profile, description="", codec_id=""):
    """A Bluetooth card profile ('a2dp-sink-aac', 'headset-head-unit-msbc') -> codec name, or ''.

    PipeWire gives the plain name 'a2dp-sink' to the BEST codec the headphones have, not to SBC, so the profile's
    description ('… (A2DP Sink, codec LDAC)') and the output's 'api.bluez5.codec' are trusted before the name."""
    p = (profile or "").lower()
    call = p.startswith(("headset", "handsfree", "hfp", "hsp"))
    m = re.search(r"\bcodec ([^()]+)\)", description or "")
    known = m.group(1) if m else codec_id
    if known and p != "off":
        return _friendly(known) + (" (call)" if call else "")
    if p.startswith(("a2dp-sink", "a2dp-source")):
        suf = re.sub(r"^a2dp-(sink|source)-?", "", p) or "sbc"
        return CODECS.get(suf, suf.replace("_", " ").upper())
    if call:
        return "mSBC (call)" if "msbc" in p else "SBC (call)"
    return ""


def active_codec(card, codec_id=""):
    """The codec a Bluetooth card (from 'pactl list cards') is using right now, or ''."""
    profile = card.get("active_profile") or ""
    info = (card.get("profiles") or {}).get(profile)
    return codec_name(profile, info.get("description", "") if isinstance(info, dict) else "", codec_id)


def available_codecs(profiles):
    """From a card's 'profiles' (name -> {available, ...}), the A2DP codecs the headphones offer."""
    out = []
    for name, info in (profiles or {}).items():
        if not name.lower().startswith("a2dp-sink"):
            continue
        info = info if isinstance(info, dict) else {}
        if str(info.get("available", "yes")).lower() in ("no", "false"):  # pactl's JSON says true/false
            continue
        c = codec_name(name, info.get("description", ""))
        if c and c not in out:
            out.append(c)
    return out


def quality_note(codec):
    return QUALITY.get(codec, "")
