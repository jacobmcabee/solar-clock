#!/bin/bash
# Run by the solarclock service before each start: if card.sh put a newer copy
# on the boot partition, take it (settings and code; the Python environment stays).
APP_DIR="$(cd "$(dirname "$0")" && pwd)"
SRC=/boot/firmware/solarclock
[ -f "$SRC/.stamp" ] || exit 0
if [ ! -f "$APP_DIR/.boot-stamp" ] || ! cmp -s "$SRC/.stamp" "$APP_DIR/.boot-stamp"; then
  cp -r "$SRC/." "$APP_DIR/" && cp "$SRC/.stamp" "$APP_DIR/.boot-stamp"
  echo "Updated SolarClock from the SD card"
fi
exit 0
