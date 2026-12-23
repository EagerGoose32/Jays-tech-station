# Crypto and Toolbox

Two tabs under **Wireless** for working with encryption and the other security tools on your PC.

## Crypto (PGP)

A friendly front end for **GnuPG** (`gpg`). If gpg isn't installed, the tab says so and points you at the Toolbox.

- **Encrypt / Decrypt** — type or paste a message, pick who it's for (you need their public key), and get a PGP block
  back. Decrypt does the reverse. Tick *sign it too* to prove it came from you.
- **Sign / Verify** — clear-sign a message (the text stays readable, with a signature wrapped around it), or paste a
  signed block and check it.
- **Keys** — list your keys, **make a new one** (modern ed25519 or RSA 4096), **import** a key (pasted or from a file),
  **export** a public or private key to the clipboard, and **delete**.

Tech Station never asks for, shows, or stores your passphrase. When gpg needs it — to decrypt, sign, or create a key —
**gpg's own pin dialog** asks you. Exporting a private key warns you first, because that key *is* the secret.

## Toolbox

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
