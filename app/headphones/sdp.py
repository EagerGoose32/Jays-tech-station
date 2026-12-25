"""Asks a Bluetooth device itself on which channels a service is (that's called SDP), instead of going through BlueZ. BlueZ says
"busy" while it's still connecting the sound, and only ever tries the first channel. No root needed."""
import socket
import struct

ASK, ANSWER = 6, 7
RFCOMM = (b"\0\3", b"\0\0\0\3")
CLASSES, PROTOCOLS = 0x0001, 0x0004  # what a service is, and how to reach it


def element(b, i=0):
    """One value from an answer: (value, where the next one starts). Lists become lists, IDs stay bytes."""
    kind, size = b[i] >> 3, b[i] & 7
    i += 1
    if size < 5:
        n = 1 << size if kind else 0
    else:
        w = 1 << (size - 5)
        n = int.from_bytes(b[i:i + w], "big")
        i += w
    raw = b[i:i + n]
    if len(raw) < n:
        raise ValueError("half an answer")
    if kind in (6, 7):
        items, j = [], 0
        while j < len(raw):
            v, j = element(raw, j)
            items.append(v)
        return items, i + n
    return (int.from_bytes(raw, "big") if kind in (1, 2, 5) else raw), i + n


def question(uuid, tid, more=b"\0"):
    """'Tell me everything about services with this ID.' more: where the last answer stopped."""
    body = b"\x35\x11\x1c" + uuid + b"\xff\xff" + b"\x35\x05\x0a\0\0\xff\xff" + more
    return struct.pack(">BHH", ASK, tid, len(body)) + body


def channels_in(blob, uuid):
    """The RFCOMM channels in an answer, in the order they were in."""
    out = []
    for service in element(blob)[0] if blob else []:
        d = dict(zip(service[::2], service[1::2]))
        if uuid not in d.get(CLASSES, []):
            continue
        for p in d.get(PROTOCOLS, []):
            if isinstance(p, list) and len(p) > 1 and p[0] in RFCOMM and p[1] not in out:
                out.append(p[1])
    return out


def channels(address, uuid, here, timeout=6):
    """[channel, …] of a service on the device with this address, asked over the radio with address `here`. [] = it says it
    has no such thing. OSError if it doesn't answer."""
    uuid = bytes.fromhex(uuid.replace("-", ""))
    with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP) as s:
        s.settimeout(timeout)
        s.bind((here, 0))
        s.connect((address, 1))
        blob, more = b"", b"\0"
        for tid in range(1, 65):  # (long answers come in pieces)
            s.send(question(uuid, tid, more))
            r = s.recv(65535)
            if len(r) < 8 or r[0] != ANSWER:
                raise OSError("The headphones didn't understand the question.")
            n = int.from_bytes(r[5:7], "big")
            blob, more = blob + r[7:7 + n], r[7 + n:]
            if more[:1] in (b"", b"\0"):
                break
    try:
        return channels_in(blob, uuid)
    except (ValueError, IndexError, TypeError) as e:
        raise OSError(f"The headphones gave an answer that makes no sense: {e}") from None
