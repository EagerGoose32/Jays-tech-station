#!/usr/bin/env bash
# Removes Scan Lab. Spreadsheets you saved in Documents/Scan Lab are kept.
rm -rf "$HOME/.local/share/scan-lab"
echo "Scan Lab removed. Restart Tech Station to drop its page."
