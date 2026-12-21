"""Talking to USB gadgets through /dev/hidraw: shared by mouse and keyboard drivers."""
import fcntl
import glob
import os
import re


class HidDevice:
    def __init__(self, node):
        self.node = node      # /dev/hidrawN
        self.fd = None

    def __enter__(self):
        self.fd = os.open(self.node, os.O_RDWR)
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def send_feature(self, data):
        """HIDIOCSFEATURE: data[0] is the report ID."""
        buf = bytearray(data)
        fcntl.ioctl(self.fd, _ioc(0x06, len(buf)), buf)

    def get_feature(self, report_id, size):
        """HIDIOCGFEATURE: returns `size` bytes starting with the report ID."""
        buf = bytearray(size)
        buf[0] = report_id
        fcntl.ioctl(self.fd, _ioc(0x07, size), buf)
        return bytes(buf)

    def write(self, data):
        """An output report (plain write)."""
        os.write(self.fd, bytes(data))

    def read_report(self, size=64):
        return os.read(self.fd, size)


def _ioc(nr, size):
    return (3 << 30) | (size << 16) | (ord("H") << 8) | nr


def hidraw_devices():
    """[{node, vid, pid, interface, name}] for every hidraw device plugged in."""
    out = []
    for d in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        try:
            with open(os.path.join(d, "device", "uevent")) as f:
                ue = f.read()
        except OSError:
            continue
        m = re.search(r"HID_ID=\w+:([0-9A-Fa-f]{8}):([0-9A-Fa-f]{8})", ue)
        if not m:
            continue
        name = re.search(r"HID_NAME=(.*)", ue)
        real = os.path.realpath(os.path.join(d, "device"))
        iface = re.findall(r":\d+\.(\d+)/", real + "/")
        out.append({"node": "/dev/" + os.path.basename(d), "vid": int(m.group(1), 16), "pid": int(m.group(2), 16),
                    "interface": int(iface[-1]) if iface else None, "name": name.group(1).strip() if name else ""})
    return out
