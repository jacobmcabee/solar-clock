#!/bin/bash
# Teaches the Pi to join your phone's hotspot, so it can set its clock anywhere.
# Run it on the Pi while the hotspot is switched on nearby. From the Mac:
#
#   ssh -t you@solarclock.local 'bash ~/solarclock/add-hotspot.sh'
#
# On an iPhone first: Settings > Personal Hotspot > Allow Others to Join ON,
# and Maximize Compatibility ON (the Pi Zero W only has 2.4 GHz Wi-Fi).
# On Android, set the hotspot band to 2.4 GHz.
#
# The home Wi-Fi stays preferred when both are in range. Run again to change it.
set -euo pipefail

NAME="SolarClock hotspot"

if ! command -v nmcli >/dev/null; then
  echo "NetworkManager (nmcli) isn't installed; this needs Raspberry Pi OS Bookworm or later."
  exit 1
fi

echo "Scanning for Wi-Fi networks..."
sudo nmcli device wifi rescan >/dev/null 2>&1 || true
sleep 5
# -t output escapes ':' as '\:'; keep only named networks, strongest first, no repeats.
ssids=()
while IFS= read -r line; do
  [ -n "$line" ] && ssids+=("$line")
done < <(nmcli -t -f SSID device wifi list | sed 's/\\:/:/g' | awk 'NF && !seen[$0]++')

if [ "${#ssids[@]}" -eq 0 ]; then
  echo "No networks found. Is the hotspot on, and on 2.4 GHz?"
  exit 1
fi

echo
for i in "${!ssids[@]}"; do
  printf '  %2d) %s\n' "$((i + 1))" "${ssids[$i]}"
done
echo
read -r -p "Number of your phone's hotspot: " pick
if ! [[ "$pick" =~ ^[0-9]+$ ]] || [ "$pick" -lt 1 ] || [ "$pick" -gt "${#ssids[@]}" ]; then
  echo "That's not one of the numbers above."
  exit 1
fi
ssid="${ssids[$((pick - 1))]}"
read -r -s -p "Hotspot password: " psk
echo

sudo nmcli connection delete "$NAME" >/dev/null 2>&1 || true
sudo nmcli connection add type wifi con-name "$NAME" ifname wlan0 ssid "$ssid" \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$psk" \
  connection.autoconnect yes connection.autoconnect-priority -10 \
  connection.autoconnect-retries 0 >/dev/null

echo
echo "Saved \"$ssid\". The Pi will join it whenever it's in range and the home"
echo "Wi-Fi isn't. It stays on the home Wi-Fi for now, so this session won't drop."
