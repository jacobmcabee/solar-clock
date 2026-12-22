#!/usr/bin/env bash
# Stops SolarClock and removes its boot service. Leaves SPI/I2C settings and this folder alone.
set -euo pipefail
sudo systemctl disable --now solarclock.service 2>/dev/null || true
sudo rm -f /etc/systemd/system/solarclock.service
sudo systemctl daemon-reload
echo "SolarClock service removed. Delete this folder to remove the rest."
