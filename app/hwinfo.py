"""What this computer is: CPU, GPU and drive names, read from the system (cached)."""
import functools
import platform
import re

import sysutil as su


@functools.lru_cache(None)
def cpu_name():
    m = re.search(r"^model name\s*:\s*(.+)$", su.read("/proc/cpuinfo"), re.M)
    name = m.group(1) if m else platform.processor() or "CPU"
    for junk in ("(R)", "(TM)", "(tm)", " CPU", "11th Gen ", "12th Gen ", "13th Gen ", " with Radeon Graphics"):
        name = name.replace(junk, "")
    name = re.sub(r"\s*@.*$", "", name)
    return re.sub(r"\s+", " ", name).strip()


@functools.lru_cache(None)
def nvidia_name():
    """'GeForce RTX 3060 Laptop GPU' or '' when there's no NVIDIA card / driver."""
    rc, out, _ = su.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], timeout=5)
    name = out.strip().splitlines()[0].split(",")[0].strip() if rc == 0 and out.strip() else ""
    return name.replace("NVIDIA ", "")


@functools.lru_cache(None)
def gpus():
    """Every graphics chip lspci lists, shortened: ['Intel UHD Graphics', 'GeForce RTX 3060 Mobile']."""
    rc, out, _ = su.run(["lspci"], timeout=5)
    res = []
    for line in out.splitlines():
        if re.search(r"VGA compatible|3D controller|Display controller", line):
            d = line.split(": ", 1)[-1]
            d = re.sub(r"\(rev \w+\)", "", d)
            d = re.sub(r"Corporation |Integrated Graphics Controller|Advanced Micro Devices, Inc\. ", "", d)
            br = re.findall(r"\[([^\]]+)\]", d)
            res.append((br[-1] if br else d).strip())
    return res


def gpu_name():
    return nvidia_name() or (gpus()[-1] if gpus() else "Graphics")


@functools.lru_cache(None)
def system_drive():
    """Model of the first NVMe (or SATA) drive."""
    for dev in ("nvme0n1", "sda"):
        m = su.read(f"/sys/block/{dev}/device/model").strip()
        if m:
            return m
    return ""


def machine():
    vendor = su.read("/sys/class/dmi/id/sys_vendor").strip()
    model = su.read("/sys/class/dmi/id/product_name").strip()
    if model.lower().startswith(vendor.lower().split(" ")[0]):
        return model
    return f"{vendor} {model}".strip() or platform.node()
