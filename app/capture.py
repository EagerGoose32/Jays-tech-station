"""HDMI capture card core: find the card (and tell it apart from the webcam), list what
video modes it offers, find its sound, pick the best video encoder, and run the
watch / record / replay-buffer pipelines with mpv + ffmpeg."""
import glob
import json
import os
import re
import socket
import subprocess
import time

import sysutil as su

VIDEOS = os.path.join(su.HOME, "Videos", "Capture")
SHOTS = os.path.join(su.HOME, "Pictures", "Capture")
REPLAY_DIR = os.path.join(su.HOME, ".cache", "jays-tech-station", "replay")
IPC = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "techstation-capture.sock")
FOURCC = {"MJPG": "mjpeg", "YUYV": "yuyv422", "NV12": "nv12", "H264": "h264", "YU12": "yuv420p"}
WEBCAM_HINTS = ("camera", "webcam", "truevision", "integrated", "facetime")


# ---------------------------------------------------------------- devices
def _usb_dir(video_sys):
    """Walk up from /sys/class/video4linux/videoN/device to the USB device folder."""
    p = os.path.realpath(os.path.join(video_sys, "device"))
    for _ in range(4):
        if os.path.exists(os.path.join(p, "idVendor")):
            return p
        p = os.path.dirname(p)
    return None


def devices():
    """[{node, name, vid, pid, speed, port, webcam}] capture nodes only (index 0)."""
    out = []
    for v in su.listdir("/sys/class/video4linux"):
        base = f"/sys/class/video4linux/{v}"
        if su.read(f"{base}/index", "0").strip() not in ("0", ""):
            continue  # metadata node
        name = su.read(f"{base}/name").strip()
        if su.FAKE:
            info = {k: su.read(f"/fake/video/{v}/{k}").strip() for k in ("vid", "pid", "speed", "port")}
        else:
            usb = _usb_dir(base)
            info = {"vid": su.read(f"{usb}/idVendor") if usb else "", "pid": su.read(f"{usb}/idProduct") if usb else "",
                    "speed": su.read(f"{usb}/speed") if usb else "", "port": os.path.basename(usb) if usb else ""}
        webcam = any(h in name.lower() for h in WEBCAM_HINTS) or info["vid"] == "30c9"
        out.append({"node": f"/dev/{v}", "name": name.split(":")[0].strip() or v, "webcam": webcam, **info})
    out.sort(key=lambda d: (d["webcam"], d["node"]))
    return out


def nice_name(d):
    n = d["name"]
    if n.lower().startswith(("usb3 video", "usb video", "ms2130", "ms2109")) or d["vid"] in ("345f", "534d"):
        n = "HDMI capture card"
    return n + (" (webcam)" if d["webcam"] else "")


def formats(node):
    """[(fourcc, w, h, fps)] best first."""
    rc, out, _ = su.run(["v4l2-ctl", "-d", node, "--list-formats-ext"], timeout=6)
    res, fourcc, size = [], None, None
    for line in out.splitlines():
        m = re.search(r"\[\d+\]: '(\w+)'", line)
        if m:
            fourcc = m.group(1)
            continue
        m = re.search(r"Size: Discrete (\d+)x(\d+)", line)
        if m:
            size = (int(m.group(1)), int(m.group(2)))
            continue
        m = re.search(r"\(([\d.]+) fps\)", line)
        if m and fourcc and size:
            fps = round(float(m.group(1)))
            if (fourcc, *size, fps) not in res:
                res.append((fourcc, size[0], size[1], fps))
    pref = {"MJPG": 0, "H264": 1, "NV12": 2, "YUYV": 3}
    res.sort(key=lambda f: (-(f[1] * f[2] * min(f[3], 60)), pref.get(f[0], 9)))
    return res


def best_format(fmts):
    """Sweet spot for a game console: 1080p60, MJPEG if offered."""
    for want in ((1920, 1080, 60), (1280, 720, 60), (1920, 1080, 30)):
        for f in sorted(fmts, key=lambda f: {"MJPG": 0}.get(f[0], 1)):
            if (f[1], f[2], f[3]) == want:
                return f
    return fmts[0] if fmts else None


def sound_sources():
    """[(name, description, bus_path)] microphones/inputs (no monitors)."""
    rc, out, _ = su.run(["pactl", "-f", "json", "list", "sources"], timeout=5)
    try:
        srcs = json.loads(out)
    except ValueError:
        return []
    res = []
    for s in srcs:
        if s.get("name", "").endswith(".monitor") or (s.get("properties") or {}).get("device.class") == "monitor":
            continue
        p = s.get("properties") or {}
        res.append((s["name"], s.get("description") or s["name"], p.get("device.bus_path", "")))
    return res


def guess_sound(dev, sources):
    """The capture card's own audio input: same USB port, else a matching name."""
    port = dev.get("port", "")
    path = port.split("-", 1)[1] if "-" in port else ""
    for name, desc, bus in sources:
        if path and re.search(r"usb-\d+:" + re.escape(path) + r":", bus):
            return name
    words = [w for w in re.split(r"\W+", dev.get("name", "").lower()) if len(w) > 2]
    for name, desc, bus in sources:
        if "usb" in name.lower() and words and all(w in (desc + name).lower() for w in words):
            return name
    for name, desc, bus in sources:
        if any(k in (desc + name).lower() for k in ("ms2130", "ms2109", "macrosilicon", "usb3 video", "capture")):
            return name
    return None


# ---------------------------------------------------------------- encoders
_enc = None


def encoder():
    """('nvenc'|'vaapi'|'x264', nice text). Tries each for real once."""
    global _enc
    if _enc:
        return _enc
    tests = [("nvenc", "NVIDIA encoder (NVENC)", ["-c:v", "h264_nvenc"]),
             ("vaapi", "Intel Quick Sync (VA-API)", ["-vaapi_device", "/dev/dri/renderD128", "-vf",
                                                    "format=nv12,hwupload", "-c:v", "h264_vaapi"])]
    for key, text, args in tests:
        if key == "vaapi" and not su.exists("/dev/dri/renderD128"):
            continue
        pre, post = (args[:2], args[2:]) if key == "vaapi" else ([], args)
        rc, _, _ = su.run(["ffmpeg", "-hide_banner", "-loglevel", "error", *pre, "-f", "lavfi", "-i",
                           "testsrc=size=640x360:rate=30:duration=0.3", *post, "-f", "null", "-"], timeout=20)
        if rc == 0:
            _enc = (key, text)
            return _enc
    _enc = ("x264", "CPU (x264)")
    return _enc


QUALITY = {"high": ("High (≈20 Mbit/s, big files)", 20), "medium": ("Medium (≈10 Mbit/s)", 23),
           "small": ("Small (≈5 Mbit/s)", 27)}


def venc_args(kind, q):
    """Video encoder args for quality q (a CRF/CQ-ish number)."""
    if kind == "nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-tune", "ll", "-rc", "vbr", "-cq", str(q), "-b:v", "0",
                "-pix_fmt", "yuv420p"]
    if kind == "vaapi":
        return ["-vf", "format=nv12,hwupload", "-c:v", "h264_vaapi", "-qp", str(q)]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(q), "-pix_fmt", "yuv420p"]


# ---------------------------------------------------------------- pipelines
def _input(node, fmt):
    fourcc, w, h, fps = fmt
    return ["-thread_queue_size", "1024", "-f", "v4l2", "-input_format", FOURCC.get(fourcc, "mjpeg"),
            "-video_size", f"{w}x{h}", "-framerate", str(fps), "-i", node]


def mpv_cmd(title, fullscreen, source="-", node=None, fmt=None):
    cmd = ["mpv", "--profile=low-latency", "--untimed", "--no-cache", "--no-osc", "--osd-level=1",
           "--hwdec=auto-safe", f"--title={title}", f"--input-ipc-server={IPC}", "--keep-open=no",
           f"--screenshot-directory={SHOTS}", "--screenshot-template=Capture_%tY-%tm-%td_%tH-%tM-%tS",
           "--screenshot-format=png", "--force-window=yes", "--demuxer-lavf-analyzeduration=0.1",
           "--demuxer-lavf-probesize=32768"]
    if fullscreen:
        cmd.append("--fs")
    if node:
        fourcc, w, h, fps = fmt
        cmd += [f"--demuxer-lavf-o=input_format={FOURCC.get(fourcc, 'mjpeg')},video_size={w}x{h},framerate={fps}",
                f"av://v4l2:{node}"]
    else:
        cmd.append(source)
    return cmd


def ffmpeg_cmd(node, fmt, sound, outputs):
    """outputs: list of arg lists (each a full output: maps, codecs, target)."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-stats", "-y"]
    kind = encoder()[0]
    if kind == "vaapi":
        cmd += ["-vaapi_device", "/dev/dri/renderD128"]
    cmd += _input(node, fmt)
    if sound:
        cmd += ["-thread_queue_size", "1024", "-f", "pulse", "-i", sound]
    for o in outputs:
        cmd += o
    return cmd


def record_output(path, sound, q):
    o = ["-map", "0:v"] + (["-map", "1:a", "-c:a", "aac", "-b:a", "192k"] if sound else []) + \
        venc_args(encoder()[0], q)
    return o + ["-f", "matroska", path]


def clear_replay():
    """Throw the replay buffer away. The replays you saved are somewhere else (VIDEOS) and stay."""
    for f in glob.glob(os.path.join(REPLAY_DIR, "seg*.ts")) + [os.path.join(REPLAY_DIR, "list.txt")]:
        try:
            os.remove(f)
        except OSError:
            pass


def replay_output(sound, q, seconds):
    os.makedirs(REPLAY_DIR, exist_ok=True)
    clear_replay()
    wrap = seconds // 2 + 3
    o = ["-map", "0:v"] + (["-map", "1:a", "-c:a", "aac", "-b:a", "160k"] if sound else []) + \
        venc_args(encoder()[0], q) + ["-g", "60"]
    return o + ["-f", "segment", "-segment_time", "2", "-segment_wrap", str(wrap), "-reset_timestamps", "1",
                "-segment_format", "mpegts", os.path.join(REPLAY_DIR, "seg%03d.ts")]


def preview_output():
    return ["-map", "0:v", "-c:v", "copy", "-f", "nut", "pipe:1"]


def save_replay(seconds):
    """Join the newest segments into ~/Videos/Capture/Replay_*.mp4. Returns (ok, path_or_msg)."""
    segs = sorted(glob.glob(os.path.join(REPLAY_DIR, "seg*.ts")), key=os.path.getmtime)
    if len(segs) < 2:
        return False, "Nothing buffered yet: give it a few seconds."
    segs = segs[:-1][-(seconds // 2 + 1):]  # skip the one still being written
    os.makedirs(VIDEOS, exist_ok=True)
    lst = os.path.join(REPLAY_DIR, "list.txt")
    with open(lst, "w") as f:
        for s in segs:
            f.write("file '" + s.replace("'", "'\\''") + "'\n")
    out = os.path.join(VIDEOS, time.strftime("Replay_%Y-%m-%d_%H-%M-%S.mp4"))
    rc, _, err = su.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                         "-c", "copy", "-movflags", "+faststart", out], timeout=120)
    return (rc == 0, out if rc == 0 else (err.strip().splitlines() or ["ffmpeg failed"])[-1])


def mpv_command(*args):
    """Send a command to the open mpv window."""
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(1)
        s.connect(IPC)
        s.sendall((json.dumps({"command": list(args)}) + "\n").encode())
        s.close()
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- hearing it
def loopback_on(source):
    rc, out, _ = su.run(["pactl", "load-module", "module-loopback", f"source={source}", "latency_msec=30",
                         "source_dont_move=true"], timeout=5)
    idx = out.strip()
    if rc == 0 and idx.isdigit():
        su.conf_set("cap_loopback", int(idx))
        return int(idx)
    return None


def loopback_off():
    idx = su.conf_get("cap_loopback")
    if idx is not None:
        rc, out, _ = su.run(["pactl", "list", "modules", "short"], timeout=5)
        if any(line.split("\t")[:2] == [str(idx), "module-loopback"] for line in out.splitlines()):
            su.run(["pactl", "unload-module", str(idx)], timeout=5)
        su.conf_set("cap_loopback", None)


def recent(n=6):
    files = []
    for d, pats in ((VIDEOS, ("*.mkv", "*.mp4")), (SHOTS, ("*.png",))):
        for p in pats:
            files += glob.glob(os.path.join(d, p))
    files.sort(key=os.path.getmtime, reverse=True)
    return files[:n]


def popen(cmd, **kw):
    return subprocess.Popen(cmd, start_new_session=True, **kw)
