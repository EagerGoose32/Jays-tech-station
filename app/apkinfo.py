"""Read an APK's package name and version without Android's build tools: a small reader
for the binary AndroidManifest.xml inside the zip."""
import struct
import zipfile


def _strings(buf, off):
    """Parse a ResStringPool chunk at off → list of str."""
    _t, hsize, _size, count, _styles, flags, s_start, _st_start = struct.unpack_from("<HHIIIIII", buf, off)
    utf8 = bool(flags & 0x100)
    offsets = struct.unpack_from(f"<{count}I", buf, off + hsize)
    base = off + s_start
    out = []
    for o in offsets:
        p = base + o
        if utf8:
            n = buf[p]
            p += 2 if n & 0x80 else 1           # utf-16 length (skipped)
            n = buf[p]
            if n & 0x80:
                n = ((n & 0x7F) << 8) | buf[p + 1]
                p += 2
            else:
                p += 1
            out.append(buf[p:p + n].decode("utf-8", "replace"))
        else:
            n = struct.unpack_from("<H", buf, p)[0]
            p += 2
            if n & 0x8000:
                n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", buf, p)[0]
                p += 2
            out.append(buf[p:p + n * 2].decode("utf-16-le", "replace"))
    return out


def manifest_attrs(path):
    """{'package': …, 'versionName': …, 'versionCode': …} from the <manifest> tag."""
    with zipfile.ZipFile(path) as z:
        buf = z.read("AndroidManifest.xml")
    off = 8  # file header
    strings = []
    while off + 8 <= len(buf):
        ctype, hsize, csize = struct.unpack_from("<HHI", buf, off)
        if csize < 8:
            break
        if ctype == 0x0001:
            strings = _strings(buf, off)
        elif ctype == 0x0102:  # start element
            name_i = struct.unpack_from("<I", buf, off + 20)[0]
            if strings and strings[name_i] == "manifest":
                attr_start, attr_size, attr_count = struct.unpack_from("<HHH", buf, off + 24)
                res = {}
                a = off + 16 + attr_start
                for i in range(attr_count):
                    _ns, nm, raw, _sz, _r0, dtype, data = struct.unpack_from("<IIIHBBI", buf, a + i * attr_size)
                    key = strings[nm] if nm < len(strings) else ""
                    if raw != 0xFFFFFFFF and raw < len(strings):
                        res[key] = strings[raw]
                    elif dtype in (0x10, 0x11):  # int
                        res[key] = str(data)
                return res
        off += csize
    return {}


def package_of(path):
    try:
        return manifest_attrs(path).get("package", "")
    except (OSError, zipfile.BadZipFile, KeyError, struct.error, IndexError):
        return ""
