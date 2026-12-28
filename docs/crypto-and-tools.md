# Encryption, Tools and Wallet

Two pages under **Security**, and the Tools tab in **Settings**.

## Encryption (PGP)

A friendly front end for **GnuPG** (`gpg`). If gpg isn't installed, the page says so and points you at Settings → Tools.

- **Encrypt / Decrypt** — type or paste a message, pick who it's for (you need their public key), and get a PGP block
  back. Decrypt does the reverse. Tick *sign it too* to prove it came from you.
- **Sign / Verify** — clear-sign a message (the text stays readable, with a signature wrapped around it), or paste a
  signed block and check it.
- **Keys** — list your keys, **make a new one** (modern ed25519 or RSA 4096), **import** a key (pasted or from a file),
  **export** a public or private key to the clipboard, and **delete**.

Tech Station never asks for, shows, or stores your passphrase. When gpg needs it — to decrypt, sign, or create a key —
**gpg's own pin dialog** asks you. Exporting a private key warns you first, because that key *is* the secret.

## Tools (Settings → Tools)

Every program from outside that Tech Station uses, plus the security tools, in one list. For each one you see what it's for, whether you
have it and which version, and you can:

- **Open** it, if it's something to open. Tools without a window open in a terminal.
- **Install**, **Update** or **Reinstall** it. From apt, or from Flathub if that's where yours came from.
- **Remove** it, if nothing in Tech Station needs it. If another program needs it, nothing happens and it says which one.

**Check for updates** asks your software sources, and Flathub, GitHub (Ventoy) and PyPI (the wallet's library) for what apt doesn't know about.
**Update all** takes everything that's behind, with one password. **Install what's missing** gets what Tech Station needs and can't find.

### Kali Linux tools

Over 240 tools from Kali, by category. Open one to see what's in it, or search by name or by what they do ("wifi", "forensics", "password").

- If your own software sources have it, there's an **Install** button. Those come first in each category.
- If not, like Maltego, Burp Suite or Ghidra, **Get it** opens the maker's site.
- The ones you have are under **Kali tools you have**. For one you got from its maker, Check for updates compares it with the version Kali has now.

Tech Station never adds Kali's own software source. Mixing it into Mint or Ubuntu [breaks them](https://wiki.debian.org/DontBreakDebian) sooner or later.

### What it won't install

The root helper has a fixed list of packages, and refuses anything else, whatever the app asks. Phishing kits, backdoors, exploit frameworks, login
guessers and jammers aren't on it. If you already have one, like Metasploit or Hydra, it shows up and can be updated or removed. Point all of these at
your own network and your own data.

## Wallet

Self-custody key management for a few cryptocurrencies, built on the well-tested **`bip_utils`** library (no
hand-rolled crypto). It is **offline and read/make-only**: it generates and imports keys and shows you the resulting
addresses, but it never connects to anything and **never sends or spends** — for spending, use a full wallet app.

- **New wallet** — generate a 12- or 24-word BIP39 recovery phrase, pick a coin (Bitcoin, Ethereum, Litecoin,
  Dogecoin), and see the first addresses and the account's watch-only key (xpub). Write the phrase down on paper.
- **Import** — paste a 12/24-word phrase; it's validated (checksum and wordlist) before anything is shown.
- **My wallets** — saved wallets, each **gpg-encrypted on disk**. Open one (gpg's pin dialog asks for its passphrase),
  copy the watch-only key, reveal the phrase (behind a confirm), back up the encrypted file, or delete. Saving never
  replaces a wallet: a name you already used gets a number. Removing Tech Station leaves them where they are.

A recovery phrase **is** the money: anyone who sees it can take everything, and nobody can recover a lost one. Tech
Station encrypts saved wallets and never handles your passphrase (gpg does), but it can't undo a phrase written down
wrong or shown to the wrong person — so the tab warns about this throughout.

If the `bip_utils` library isn't installed, the tab offers a one-click user-space install (`pip install --user
bip-utils`); the installer also sets it up.
