#!/bin/sh
# Make ~/.hammerspoon/init.lua load Tandem from this repo. Safe to run again. Never removes content.
set -eu
REPO="$(cd "$(dirname "$0")/.." && pwd)"
INIT="$HOME/.hammerspoon/init.lua"
LINE="tandem = dofile('$REPO/hammerspoon/tandem.lua') -- Tandem"
mkdir -p "$HOME/.hammerspoon"
touch "$INIT"
grep -qF -- "-- Tandem" "$INIT" || printf '\n%s\n' "$LINE" >> "$INIT"
echo "Tandem is wired into $INIT."
echo "Manual step 1: start Hammerspoon, then grant it Accessibility and Microphone in System Settings > Privacy & Security."
echo "Manual step 2: turn off other shortcuts that use alt+space (for example the Claude app), then reload the Hammerspoon config."
