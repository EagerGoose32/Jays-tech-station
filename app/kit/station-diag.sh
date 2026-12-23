#!/bin/bash
# Repair kit diagnostics for a live Linux USB (Mint, SystemRescue…): bash station-diag.sh
# Read-only: it looks at the hardware and saves a report on this stick. Nothing on the PC changes.
#   bash station-diag.sh --checkup   also works the PC hard for 3 minutes: heat, speed, memory and processor errors
HERE="$(cd "$(dirname "$0")" && pwd)"
command -v smartctl >/dev/null || { command -v apt-get >/dev/null && sudo apt-get install -y smartmontools >/dev/null 2>&1; }
exec sudo python3 "$HERE/station-diag.py" "$@"
