"""A self-custody key tool for the Wallet page: make a new recovery phrase, import one, and see the addresses and
watch-only key (xpub) it gives you — for several coins. It's built on the well-tested `bip_utils` library (we don't
hand-roll any of the crypto), it never touches the network, and it never sends or spends anything: it only makes and
reads keys. Saved wallets are encrypted at rest with GnuPG, and gpg's own pop-up handles the passphrase — Tech
Station never sees it."""
import json
import os
import shutil
import tempfile
import time

import sysutil as su

WALLET_DIR = os.path.join(su.CONF_DIR, "wallets")
# id -> (label, bip_utils coin attribute name). Only standard BIP39/BIP44 coins; Monero's scheme is different and
# is intentionally left out of this version.
COINS = [("bitcoin", "Bitcoin (BTC)", "BITCOIN"), ("ethereum", "Ethereum (ETH)", "ETHEREUM"),
         ("litecoin", "Litecoin (LTC)", "LITECOIN"), ("dogecoin", "Dogecoin (DOGE)", "DOGECOIN"),
         ("bitcoin-testnet", "Bitcoin — testnet", "BITCOIN_TESTNET")]
COIN_NAMES = {cid: name for cid, name, _a in COINS}
_HAS = None


def available():
    """Is the wallet library installed? (bip_utils does all the key math.)"""
    global _HAS
    if _HAS is None:
        import importlib.util
        _HAS = importlib.util.find_spec("bip_utils") is not None
    return _HAS


def generate_mnemonic(words=12):
    from bip_utils import Bip39MnemonicGenerator, Bip39WordsNum
    num = Bip39WordsNum.WORDS_NUM_24 if int(words) == 24 else Bip39WordsNum.WORDS_NUM_12
    return str(Bip39MnemonicGenerator().FromWordsNumber(num))


def validate(mnemonic):
    from bip_utils import Bip39MnemonicValidator
    try:
        return Bip39MnemonicValidator().IsValid(mnemonic.strip())
    except Exception:  # noqa: BLE001
        return False


def derive(mnemonic, coin_id, count=3):
    """From a recovery phrase: the first few receiving addresses, the account's watch-only key (xpub), and the
    derivation path. Public data only — no private keys leave this function."""
    from bip_utils import Bip39SeedGenerator, Bip44, Bip44Coins, Bip44Changes
    attr = next((a for cid, _n, a in COINS if cid == coin_id), "BITCOIN")
    coin = getattr(Bip44Coins, attr)
    seed = Bip39SeedGenerator(mnemonic.strip()).Generate()
    acct = Bip44.FromSeed(seed, coin).Purpose().Coin().Account(0)
    chain = acct.Change(Bip44Changes.CHAIN_EXT)
    addrs = [chain.AddressIndex(i).PublicKey().ToAddress() for i in range(max(1, min(count, 20)))]
    return {"coin": coin_id, "coin_name": COIN_NAMES.get(coin_id, coin_id),
            "path": f"m/44'/{acct.Bip32Object().Depth()}", "xpub": acct.PublicKey().ToExtended(), "addresses": addrs}


# ------------------------------------------------------------------ encrypted storage (gpg symmetric; pinentry asks)
def _slug(label):
    keep = "".join(c if c.isalnum() or c in " _-" else "_" for c in label).strip() or "wallet"
    return keep[:40].strip()


def _keep(tmp, name):
    """Give a finished wallet file its name, or "name 2", "name 3"… if that's taken. A link never replaces a file, not even one that
    turned up a moment ago."""
    n = 1
    while True:
        path = os.path.join(WALLET_DIR, (name if n == 1 else f"{name} {n}") + ".gpg")
        try:
            os.link(tmp, path)
            return path
        except FileExistsError:
            n += 1


def wallet_name(path):
    return os.path.splitext(os.path.basename(path))[0]


def save_encrypted(label, coin_id, mnemonic, passphrase=None):
    """Write the wallet (phrase + coin) as a gpg-encrypted file, always a new one: a saved wallet is never replaced. Returns
    (True, path) or (False, what went wrong). passphrase is for automated tests ONLY; the app leaves it None so gpg's own pin dialog
    asks (we never see it)."""
    blob = json.dumps({"label": label, "coin": coin_id, "mnemonic": mnemonic.strip(), "created": int(time.time())})
    part = None
    try:
        os.makedirs(WALLET_DIR, exist_ok=True)
        os.chmod(WALLET_DIR, 0o700)
        part = tempfile.mkdtemp(prefix=".saving-", dir=WALLET_DIR)
        tmp = os.path.join(part, "wallet")
        cmd = [_gpg(), "--armor", "--symmetric", "--cipher-algo", "AES256", "--output", tmp]
        cmd += ["--batch", "--pinentry-mode", "loopback", "--passphrase", passphrase] if passphrase else []
        rc, _out, err = su.run(cmd, input=blob, timeout=180)
        if rc != 0 or not os.path.exists(tmp):
            return False, (err.strip().splitlines()[-1] if err.strip() else "gpg wouldn't encrypt the wallet.")
        os.chmod(tmp, 0o600)
        return True, _keep(tmp, _slug(label))
    except OSError as e:
        return False, f"The wallet wasn't saved: {e.strerror or e}."
    finally:
        if part:
            shutil.rmtree(part, ignore_errors=True)


def open_encrypted(path, passphrase=None):
    cmd = [_gpg()] + (["--batch", "--pinentry-mode", "loopback", "--passphrase", passphrase] if passphrase else [])
    cmd += ["--decrypt", path]
    rc, out, err = su.run(cmd, timeout=180)
    if rc != 0:
        return False, (err.strip().splitlines()[-1] if err.strip() else "Couldn't decrypt (wrong passphrase?).")
    try:
        return True, json.loads(out)
    except ValueError:
        return False, "That file isn't a Tech Station wallet."


def list_wallets():
    try:
        return sorted((os.path.join(WALLET_DIR, f) for f in os.listdir(WALLET_DIR) if f.endswith(".gpg")), key=wallet_name)
    except OSError:
        return []


def delete_wallet(path):
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def _gpg():
    return "gpg" if su.have("gpg") else "gpg2"
