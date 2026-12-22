#!/bin/bash
# Puts SolarClock on a Raspberry Pi SD card from your Mac, no SSH needed.
#
#   1. Flash the card with Raspberry Pi Imager (Raspberry Pi OS Lite 32-bit,
#      with your user, Wi-Fi and time zone set). Leave the card in the Mac.
#   2. From this folder:   bash card.sh
#   3. Eject is done for you. Put the card in the Pi and power it up.
#
# Fresh card: the Pi installs SolarClock on its first boot (20-30 minutes on a
# Zero, needs Wi-Fi) and reboots into the clock. Progress is logged to
# solarclock-install.log on the card, which you can read in the Mac later.
#
# Card already running the clock: shut the Pi down, put the card in the Mac,
# edit config.toml here, run this again. The Pi picks up the change at boot.
set -eu

BOOT="${1:-/Volumes/bootfs}"
APP_DIR="$(cd "$(dirname "$0")" && pwd)"

if [ ! -f "$BOOT/config.txt" ]; then
  echo "Can't find the Pi's boot partition at $BOOT."
  echo "Put the SD card in the Mac (it shows up as \"bootfs\"), or pass its path:"
  echo "  bash card.sh /Volumes/bootfs"
  exit 1
fi
if ! touch "$BOOT/.solarclock-write-test" 2>/dev/null; then
  echo "The card is read-only. Check the lock switch on the SD adapter, or run"
  echo "Disk Utility > First Aid on bootfs, then try again."
  exit 1
fi
rm -f "$BOOT/.solarclock-write-test"

echo "Copying SolarClock to the card..."
rm -rf "$BOOT/solarclock"
mkdir -p "$BOOT/solarclock"
(cd "$APP_DIR" && COPYFILE_DISABLE=1 tar -cf - --exclude .venv --exclude __pycache__ \
   --exclude '*.png' --exclude .git --exclude '._*' .) | (cd "$BOOT/solarclock" && tar -xf - 2>/dev/null)
find "$BOOT/solarclock" -name '._*' -delete 2>/dev/null || true
date +%s > "$BOOT/solarclock/.stamp"

# On a freshly flashed card, ask cloud-init (which applies the Imager settings)
# to run our installer at the end of first boot.
UD="$BOOT/user-data"
HOOK="[ bash, /boot/firmware/solarclock/firstboot.sh ]"
if [ -f "$UD" ] && ! grep -q "solarclock/firstboot.sh" "$UD"; then
  cp "$UD" "$BOOT/user-data.before-solarclock"
  if grep -q "^runcmd:" "$UD"; then
    # Append the hook as the last runcmd item, with the same indentation as the others.
    awk -v hook="$HOOK" '
      function flush() { if (inrun && !done) { print ind "- " hook; done = 1 } }
      /^runcmd:/ { inrun = 1; print; next }
      inrun && /^[ \t]*- / { match($0, /^[ \t]*/); ind = substr($0, 1, RLENGTH); print; next }
      inrun && /^[^ \t#]/ { flush(); inrun = 0 }
      { print }
      END { if (ind == "") ind = "  "; flush() }
    ' "$UD" > "$UD.new" && mv "$UD.new" "$UD"
  else
    printf '\nruncmd:\n  - %s\n' "$HOOK" >> "$UD"
  fi
  echo "Set the Pi to install SolarClock on its first boot."
elif [ ! -f "$UD" ]; then
  echo "(No user-data on the card: if this is a fresh card, flash it again with"
  echo " Imager's customisation settings filled in.)"
fi

sync
if [ "$BOOT" = /Volumes/bootfs ] && command -v diskutil >/dev/null; then
  diskutil eject /Volumes/bootfs >/dev/null && echo "Card ejected. Put it in the Pi and power it up."
else
  echo "Done. Eject the card, put it in the Pi and power it up."
fi
