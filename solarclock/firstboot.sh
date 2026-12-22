#!/bin/bash
# Runs once, as root, at the end of the Pi's first boot (added to cloud-init by card.sh).
# Copies SolarClock from the boot partition into the user's home and installs it.
LOG=/boot/firmware/solarclock-install.log
exec >"$LOG" 2>&1
set -x
date

RUN_USER="$(getent passwd 1000 | cut -d: -f1)"
HOME_DIR="$(getent passwd 1000 | cut -d: -f6)"
if [ -z "$RUN_USER" ]; then
  echo "No user account found; set one in Raspberry Pi Imager."
  exit 1
fi

# Wait for the network (Wi-Fi from Imager) so apt and pip can download.
for i in $(seq 1 60); do
  getent hosts deb.debian.org >/dev/null && break
  sleep 10
done

mkdir -p "$HOME_DIR/solarclock"
cp -r /boot/firmware/solarclock/. "$HOME_DIR/solarclock/"
cp /boot/firmware/solarclock/.stamp "$HOME_DIR/solarclock/.boot-stamp" 2>/dev/null || true
chown -R "$RUN_USER:$RUN_USER" "$HOME_DIR/solarclock"

cd "$HOME_DIR/solarclock"
if sudo -u "$RUN_USER" -H env AUTO_REBOOT=1 bash install.sh </dev/null; then
  echo "SolarClock installed."
else
  echo "Install FAILED; see above. Fix, then run card.sh again or 'bash install.sh' on the Pi."
fi
date
