#!/usr/bin/env bash
# SolarClock installer for a Raspberry Pi Zero W + Inky Impression 4.0" (PIM789).
# Run from inside the solarclock folder as your normal user:  bash install.sh
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$APP_DIR/.venv"
SERVICE_FILE=/etc/systemd/system/solarclock.service
RUN_USER="$(id -un)"
NEED_REBOOT=0
cd "$APP_DIR"

say() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }

if [ "$(id -u)" -eq 0 ]; then
  echo "Run this as your normal user, not with sudo. It will ask for sudo when it needs it."
  exit 1
fi

say "Installing system packages (slow on a Pi Zero; 10-20 minutes is normal)"
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip python3-dev build-essential \
  python3-numpy python3-pil
# Prebuilt where available; pip fetches these itself if apt doesn't have them.
for pkg in python3-spidev python3-smbus2 i2c-tools; do
  sudo apt-get install -y "$pkg" || echo "($pkg not available from apt; pip will handle it)"
done

say "Enabling SPI and I2C"
sudo raspi-config nonint do_spi 0
sudo raspi-config nonint do_i2c 0

CONFIG_TXT=/boot/firmware/config.txt
[ -f "$CONFIG_TXT" ] || CONFIG_TXT=/boot/config.txt
# The Inky driver works the SPI chip-select line itself, so the kernel must let go of it.
if ! grep -q '^dtoverlay=spi0-0cs' "$CONFIG_TXT"; then
  sudo cp "$CONFIG_TXT" "$CONFIG_TXT.before-solarclock"
  echo "dtoverlay=spi0-0cs" | sudo tee -a "$CONFIG_TXT" >/dev/null
  echo "Added dtoverlay=spi0-0cs to $CONFIG_TXT (backup saved alongside)"
  NEED_REBOOT=1
fi

for grp in spi i2c gpio; do
  if getent group "$grp" >/dev/null && ! id -nG "$RUN_USER" | grep -qw "$grp"; then
    sudo usermod -aG "$grp" "$RUN_USER"
    NEED_REBOOT=1
  fi
done

# The Zero W's Wi-Fi power saving makes it slow to answer SSH; switch it off.
if command -v nmcli >/dev/null; then
  sudo mkdir -p /etc/NetworkManager/conf.d
  printf '[connection]\nwifi.powersave = 2\n' | sudo tee /etc/NetworkManager/conf.d/solarclock-wifi.conf >/dev/null
fi

say "Creating the Python environment in $VENV"
python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install --upgrade pip
# numpy, Pillow, spidev and smbus2 come from apt above; pip adds Pimoroni's driver
# (4.0" Spectra 6 support arrived in inky 2.3) and its gpiod helpers.
"$VENV/bin/pip" install "inky>=2.3"
if ! "$VENV/bin/python" -c 'import tomllib' 2>/dev/null; then
  "$VENV/bin/pip" install tomli
fi

say "Checking the clock maths"
"$VENV/bin/python" -m solarclock -c "$APP_DIR/config.toml" info

say "Installing the start-at-boot service"
sudo tee "$SERVICE_FILE" >/dev/null <<EOF
[Unit]
Description=SolarClock temporal-hours e-ink clock
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=$RUN_USER
WorkingDirectory=$APP_DIR
ExecStartPre=-/bin/bash $APP_DIR/sync-from-card.sh
ExecStart=$VENV/bin/python -m solarclock -c $APP_DIR/config.toml run
Environment=PYTHONUNBUFFERED=1
Restart=always
RestartSec=30
Nice=5

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable solarclock.service

if [ "$NEED_REBOOT" -eq 1 ]; then
  if [ "${AUTO_REBOOT:-0}" = 1 ]; then
    say "Done. Rebooting in a few seconds to switch on SPI/I2C; the clock starts by itself."
    sudo systemd-run --quiet --on-active=5 /usr/bin/systemctl reboot
  else
    say "Done. Reboot to switch on SPI/I2C; the clock will start by itself:  sudo reboot"
  fi
else
  sudo systemctl restart solarclock.service
  say "Done. The clock is running. Follow it with:  journalctl -u solarclock -f"
fi
