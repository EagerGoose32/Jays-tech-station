#!/usr/bin/env bash
# Scan Lab: puts the add-on where Jay's Tech Station looks for it. Normally the main installer runs this:
#   bash install.sh --with scan-lab
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.local/share/scan-lab"
[[ $EUID -eq 0 ]] && { echo "Run this as yourself, not with sudo."; exit 1; }
rm -rf "$DEST/scanlab"
mkdir -p "$DEST"
cp -r "$SRC/scanlab" "$SRC/LICENSE" "$SRC/NOTICE.md" "$DEST/"
find "$DEST/scanlab" -name __pycache__ -prune -exec rm -rf {} +
echo "     ✔ Scan Lab installed (it shows up under Wireless the next time Tech Station starts)"
