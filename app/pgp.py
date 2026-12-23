"""A friendly face on GnuPG for the Encryption page: list your keys, make a new one, import/export, and encrypt, decrypt,
sign or verify text. The parsing here (gpg's colon output) is pure and tested; the actual gpg calls go through
sysutil.run. Tech Station never handles your passphrase — when gpg needs it, gpg's own pin dialog asks you."""
import re

import sysutil as su

ALGO = {"1": "RSA", "17": "DSA", "18": "ECC", "19": "ECC", "22": "EdDSA (ed25519)", "16": "ElGamal"}


def have_gpg():
    return su.have("gpg") or su.have("gpg2")


def _gpg():
    return "gpg" if su.have("gpg") else "gpg2"


def parse_keys(text):
    """gpg --list-keys/--list-secret-keys --with-colons  ->  [{kind, keyid, fpr, created, expires, length, algo,
    caps, uids:[...]}]. Pure: hand it the colon text, get records back."""
    keys, cur = [], None
    for line in text.splitlines():
        f = line.split(":")
        t = f[0]
        if t in ("pub", "sec"):
            cur = {"kind": "secret" if t == "sec" else "public", "keyid": _at(f, 4), "length": _at(f, 2),
                   "algo": ALGO.get(_at(f, 3), _at(f, 3)), "created": _at(f, 5), "expires": _at(f, 6),
                   "caps": _at(f, 11), "fpr": "", "uids": []}
            keys.append(cur)
        elif t == "fpr" and cur and not cur["fpr"]:
            cur["fpr"] = _at(f, 9)
        elif t == "uid" and cur:
            uid = _at(f, 9)
            if uid:
                cur["uids"].append(uid)
    return keys


def _at(f, i):
    return f[i] if len(f) > i else ""


_NAME = re.compile(r"^(?P<name>[^<>]{1,60}?)\s*(?:<(?P<email>[^<>@\s]+@[^<>@\s]+)>)?$")


def valid_identity(name, email):
    """A real name (any non-empty text) and, if given, an email that looks like one. Returns (ok, message)."""
    if not name.strip():
        return False, "Give the key a name."
    if email.strip() and not re.fullmatch(r"[^<>@\s]+@[^<>@\s]+\.[^<>@\s]+", email.strip()):
        return False, "That email doesn't look right."
    return True, ""


def userid(name, email):
    name = name.strip().replace("<", "").replace(">", "")
    return f"{name} <{email.strip()}>" if email.strip() else name


# ------------------------------------------------------------------ reading keys
def list_keys(secret=False):
    if not have_gpg():
        return []
    which = "--list-secret-keys" if secret else "--list-keys"
    rc, out, _ = su.run([_gpg(), "--with-colons", "--fixed-list-mode", which], timeout=15)
    return parse_keys(out) if rc == 0 else []


def fingerprints_with_secret():
    return {k["fpr"] for k in list_keys(secret=True)}


# ------------------------------------------------------------------ text crypto (passphrase handled by gpg's own dialog)
def encrypt(text, recipients, sign_as=None):
    cmd = [_gpg(), "--armor", "--batch", "--yes", "--trust-model", "always", "--encrypt"]
    for r in recipients:
        cmd += ["--recipient", r]
    if sign_as:
        cmd = cmd[:-1] + ["--local-user", sign_as, "--sign", "--encrypt"]
    return _io(cmd, text)


def decrypt(text):
    return _io([_gpg(), "--decrypt"], text)


def sign(text, key=None, clear=True):
    cmd = [_gpg(), "--armor", "--local-user", key] if key else [_gpg(), "--armor"]
    cmd += ["--clearsign" if clear else "--detach-sign"]
    return _io(cmd, text)


def verify(text):
    """Returns (ok, message). gpg writes the verdict to stderr."""
    rc, out, err = su.run([_gpg(), "--verify"], input=text, timeout=30)
    return rc == 0, (err or out).strip()


def _io(cmd, text):
    """Run a gpg command that reads stdin and writes stdout. Returns (ok, output_or_error)."""
    if not have_gpg():
        return False, "GnuPG isn't installed. Install it from Security tools, or: sudo apt install gnupg"
    rc, out, err = su.run(cmd, input=text, timeout=120)
    if rc == 0 and out.strip():
        return True, out
    return False, (err.strip() or "gpg couldn't do that.").splitlines()[-1]


# ------------------------------------------------------------------ making / moving keys
def generate(name, email, kind="default", expire="2y"):
    """Make a new key pair. No --batch, so gpg's own dialog asks for the passphrase — we never see it."""
    uid = userid(name, email)
    rc, out, err = su.run([_gpg(), "--quick-generate-key", uid, kind, "default", expire], timeout=600)
    return rc == 0, (err or out).strip().splitlines()[-1] if (err or out).strip() else ("Key created." if rc == 0 else "Failed.")


def export_public(keyid):
    rc, out, _ = su.run([_gpg(), "--armor", "--export", keyid], timeout=20)
    return out if rc == 0 else ""


def export_secret(keyid):
    rc, out, _ = su.run([_gpg(), "--armor", "--export-secret-keys", keyid], timeout=60)
    return out if rc == 0 else ""


def import_key(text):
    rc, out, err = su.run([_gpg(), "--import"], input=text, timeout=30)
    return rc == 0, (err or out).strip()


def delete_key(fpr, secret=False):
    cmd = [_gpg(), "--batch", "--yes"]
    cmd += ["--delete-secret-and-public-key", fpr] if secret else ["--delete-keys", fpr]
    rc, out, err = su.run(cmd, timeout=30)
    return rc == 0, (err or out).strip()
