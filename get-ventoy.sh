#!/usr/bin/env bash
# Tech Station: put the official Ventoy release in /opt/ventoy (root-owned), checksum-verified.
#   bash get-ventoy.sh            install if missing
#   bash get-ventoy.sh --update   replace with the newest release
set -u
REPO="ventoy/Ventoy"
if [[ -f /opt/ventoy/Ventoy2Disk.sh && "${1:-}" != "--update" && "${UPDATE_VENTOY:-0}" != 1 ]]; then
  echo "     ✔ Ventoy already in /opt/ventoy ($(cat /opt/ventoy/ventoy/version 2>/dev/null || echo installed)). bash get-ventoy.sh --update to refresh."
  exit 0
fi
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
UA="TechStation-installer"

# 1) which version is newest? API first; if that's blocked or rate-limited (VPNs share IPs), follow the
#    website's 'latest' redirect instead.
TAG=""
if curl -fsSL -A "$UA" -o "$TMP/rel.json" "https://api.github.com/repos/$REPO/releases/latest" 2>/dev/null; then
  TAG="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["tag_name"])' "$TMP/rel.json" 2>/dev/null)"
fi
if [[ -z "$TAG" ]]; then
  LOC="$(curl -fsSI -A "$UA" "https://github.com/$REPO/releases/latest" | tr -d '\r' | awk 'tolower($1)=="location:"{print $2}' | tail -1)"
  TAG="${LOC##*/tag/}"
fi
if [[ ! "$TAG" =~ ^v[0-9]+(\.[0-9]+)+$ ]]; then
  echo "     ✗ Couldn't find out the latest Ventoy version (no internet to github.com?). Try again later: bash get-ventoy.sh"
  exit 1
fi
VER="${TAG#v}"
NAME="ventoy-$VER-linux.tar.gz"
BASE="https://github.com/$REPO/releases/download/$TAG"

# 2) the expected checksum: sha256.txt if the release has one, else the SHA-256 list in the release notes
WANT=""
if curl -fsSL -A "$UA" -o "$TMP/sha256.txt" "$BASE/sha256.txt" 2>/dev/null; then
  WANT="$(grep -E "^[0-9a-fA-F]{64}[[:space:]]+\*?$NAME\$" "$TMP/sha256.txt" | awk '{print $1}' | head -1)"
fi
if [[ -z "$WANT" && -s "$TMP/rel.json" ]]; then
  WANT="$(python3 - "$TMP/rel.json" "$NAME" <<'PY'
import json, re, sys
body = json.load(open(sys.argv[1])).get("body") or ""
m = re.search(r"\b([0-9a-fA-F]{64})\s+\*?" + re.escape(sys.argv[2]) + r"\b", body)
print(m.group(1) if m else "")
PY
)"
fi
if [[ -z "$WANT" ]]; then
  curl -fsSL -A "$UA" -o "$TMP/page.html" "https://github.com/$REPO/releases/tag/$TAG" 2>/dev/null
  WANT="$(grep -oE "[0-9a-fA-F]{64}[[:space:]]+$NAME" "$TMP/page.html" 2>/dev/null | awk '{print $1}' | head -1)"
fi
if [[ ! "$WANT" =~ ^[0-9a-fA-F]{64}$ ]]; then
  echo "     ✗ Ventoy $VER: couldn't find its official SHA-256, so it wasn't installed (Tech Station never runs an unverified copy as root)."
  exit 1
fi

# 3) download, verify, install root-owned
echo "     Downloading Ventoy $VER…"
if ! curl -fL --progress-bar -A "$UA" -o "$TMP/$NAME" "$BASE/$NAME"; then
  echo "     ✗ Download failed. Try again later: bash get-ventoy.sh"; exit 1
fi
GOT="$(sha256sum "$TMP/$NAME" | awk '{print $1}')"
if [[ "${GOT,,}" != "${WANT,,}" ]]; then
  echo "     ✗ Checksum didn't match (got $GOT, expected $WANT). Not installed."; exit 1
fi
mkdir -p "$TMP/x"
tar -xzf "$TMP/$NAME" -C "$TMP/x" || { echo "     ✗ Couldn't unpack it."; exit 1; }
# wherever the archive keeps it ('ventoy-X/', './ventoy-X/', …), the folder holding Ventoy2Disk.sh is Ventoy
SCRIPT="$(find "$TMP/x" -maxdepth 4 -type f -name Ventoy2Disk.sh | head -1)"
[[ -n "$SCRIPT" ]] || { echo "     ✗ The archive had no Ventoy2Disk.sh."; exit 1; }
SRC="$(dirname "$SCRIPT")"
sudo rm -rf /opt/ventoy-new
sudo cp -a "$SRC" /opt/ventoy-new || { echo "     ✗ Couldn't copy it into /opt."; exit 1; }
sudo chown -R root:root /opt/ventoy-new && sudo chmod -R go-w /opt/ventoy-new
sudo rm -rf /opt/ventoy && sudo mv /opt/ventoy-new /opt/ventoy
echo "     ✔ Ventoy $VER installed in /opt/ventoy (checksum verified)"
