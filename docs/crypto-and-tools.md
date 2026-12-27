# Encryption, Security tools and Wallet

Three pages under **Security** for working with encryption and the other security tools on your PC.

## Encryption (PGP)

A friendly front end for **GnuPG** (`gpg`). If gpg isn't installed, the page says so and points you at Security tools.

- **Encrypt / Decrypt** — type or paste a message, pick who it's for (you need their public key), and get a PGP block
  back. Decrypt does the reverse. Tick *sign it too* to prove it came from you.
- **Sign / Verify** — clear-sign a message (the text stays readable, with a signature wrapped around it), or paste a
  signed block and check it.
- **Keys** — list your keys, **make a new one** (modern ed25519 or RSA 4096), **import** a key (pasted or from a file),
  **export** a public or private key to the clipboard, and **delete**.

Tech Station never asks for, shows, or stores your passphrase. When gpg needs it — to decrypt, sign, or create a key —
**gpg's own pin dialog** asks you. Exporting a private key warns you first, because that key *is* the secret.

## Security tools

The standard, dual-use security tools this PC can run. For each one it shows whether it's installed and its version,
and lets you:

- **Launch** it — the graphical version if there is one (e.g. Wireshark, Zenmap, Johnny), otherwise it opens in a
  terminal.
- **Check for updates** — compares the installed version against what your package manager has.
- **Install / Update / Reinstall** — through apt, with a password prompt.

The tools: **Nmap**, **Wireshark**, **tcpdump**, **Aircrack-ng**, **John the Ripper**, **Hashcat**, and **GnuPG**.
These are things you point at your own network or your own data — scanning, analysis, and password-hash auditing.

The installer is deliberately narrow: the root helper will only ever install the exact packages on this page (a fixed
allowlist), nothing else, whatever the app asks it to. Attack frameworks whose purpose is to deceive or break into
other people are not offered here.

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
