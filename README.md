# SolarClock

A 24-hour true solar clock for a Raspberry Pi Zero W and a Pimoroni Inky
Impression 4.0" (Spectra 6, PIM789). It reckons time the old way: the day
from sunrise to sunset is twelve equal hours, the night from sunset to
sunrise is four equal watches, and a single hand carries the sun around the
dial once a day. Noon is always at the top, midnight at the bottom,
sunrise on the left and sunset on the right, so the hand runs faster or
slower with the seasons.

![Preview](preview.png)

## What you need

- Raspberry Pi Zero W (or Zero 2 W, or any Pi with the 40-pin header)
- Pimoroni Inky Impression 4.0" Spectra 6 (PIM789)
- A microSD card (8 GB or more) and a Mac (the helper scripts assume macOS;
  the manual route at the bottom of "Setting up the Pi" works from anything)

## The dial

The face is black with the colours on it (set `theme = "light"` in
`config.toml` for a white face instead).

- **Top half, yellow:** the twelve hours of the day, I to XII. The current
  hour's numeral turns red.
- **Bottom half, blue:** the four watches of the night, I to IV. Each watch
  is divided into three night hours by the short ticks. The current watch's
  numeral turns yellow.
- **Hand:** red with a white edge, with the sun on it. The sun is filled
  while it is up and hollow while it is below the horizon.
- **Face:** today's sunrise and sunset sit at the ends of the green horizon
  line, with true solar noon at the top (by day) or solar midnight at the
  bottom (by night).
- **Moon:** rides its own track inside the sun's on a thin blue hand, drawn
  in its current phase. It keeps the Moon's own schedule: moonrise at the
  left, its meridian crossing at the top, moonset at the right, so it's in
  the top half exactly when it's above the horizon.
- **Schedule bands:** slim coloured arcs just outside the dial covering
  spans of clock time (standard or daylight time, whichever is in force),
  such as work and sleep. Set under `[schedule]` in `config.toml`;
  single-time wedges (`marks`) are also available. Because the hours stretch
  with the seasons, the bands slide around the dial through the year.
- **Right panel:** the weekday and date, the current hour or watch with its
  start and end in clock time, and the moon's phase.

## How it computes

Everything is calculated on the Pi for the latitude and longitude in
`config.toml`; nothing is fetched from the internet. The sun's position
comes from a VSOP87 series with nutation, aberration and parallax (Meeus,
*Astronomical Algorithms*). Sunrise and sunset are the moments the sun's
upper limb touches a sea-level horizon with standard refraction, the
definition almanacs use. Checked against PyEphem over a full year, the
times agree to within a fraction of a second at mid-latitudes, and solar
noon to within 0.05 s. Moonrise and moonset agree to about 2 minutes.

Two honest caveats:

- Real sunrise varies by a minute or more with air temperature and pressure,
  so sub-second agreement with an almanac is the most any calculation can
  promise.
- With twelve exactly equal hours, the top of the dial is the midpoint of
  sunrise and sunset. That differs from the instant the sun crosses the
  meridian by under half a minute, less than a pixel on the dial. The
  panel's "noon" time is the true meridian crossing.

## Setting up the Pi

1. **Flash the card** with Raspberry Pi Imager:
   - Device: **Raspberry Pi Zero**
   - OS: Raspberry Pi OS (other) → **Raspberry Pi OS Lite (32-bit)**; the
     original Zero W can't run 64-bit.
   - Customisation: hostname **`solarclock`**, a username and password,
     your Wi-Fi, your time zone, and **SSH on**.
2. **Set your location**: open `config.toml` in a text editor and put in
   your latitude and longitude (and time zone, if not `"system"`).
3. **Install**, either way:

   **From the SD card (no SSH):** leave the freshly flashed card in the Mac
   and, in Terminal from this folder, run `bash card.sh`. It copies the
   clock onto the card and ejects it. Fit the Inky, put the card in the Pi
   and power it up. On first boot the Pi installs everything by itself
   (20-30 minutes on a Zero; it needs Wi-Fi), reboots and starts the clock.
   If nothing appears after about 40 minutes, put the card back in the Mac
   and read `solarclock-install.log` on it.

   **Over the network:** fit the Inky, boot the Pi, and from this folder run
   `bash deploy.sh` (or `bash deploy.sh you@solarclock.local`). It waits for
   the Pi to finish its first boot, copies everything over and runs the
   installer, 10-20 minutes on a Zero. The Pi then reboots into the clock.

After that the clock starts by itself at every power-up.

**To change settings later:** edit `config.toml` here, then either run
`bash deploy.sh` again (it copies the change and restarts the clock), or shut
the Pi down, put the card in the Mac, run `bash card.sh`, and boot the Pi.

**Manually, from any computer:** copy this folder to the Pi
(`scp -r solarclock you@solarclock.local:~/`), then on the Pi run
`cd ~/solarclock && bash install.sh && sudo reboot`.

The installer pulls packages, turns on SPI and I2C, adds
`dtoverlay=spi0-0cs` to `/boot/firmware/config.txt` (the Inky driver needs
the chip-select pin), builds a Python environment in `.venv`, and installs a
systemd service that starts the clock at every boot. On start the clock
waits up to three minutes for network time, then draws. If it never gets
network time it draws anyway and shows "clock not yet synced" in red.

## Setting the time away from home (phone hotspot)

The Pi has no clock battery, so each time it's plugged in it needs a network
for a minute to set its clock. To let it use your phone's hotspot instead of
an untrusted network:

1. On the phone: turn the hotspot on. On an iPhone also turn on **Maximize
   Compatibility**; on Android pick the 2.4 GHz band. The Pi Zero W only
   has 2.4 GHz Wi-Fi.
2. While still at home, with the hotspot on, from the Mac:
   ```
   ssh -t you@solarclock.local 'bash ~/solarclock/add-hotspot.sh'
   ```
   Pick the hotspot from the list and enter its password.

From then on, when you plug the clock in somewhere new, turn the hotspot on.
Within a minute or two the Pi joins, sets its clock and redraws; then you can
turn the hotspot off. Home Wi-Fi is still preferred when both are in range.

## Everyday use (on the Pi, in `~/solarclock`)

| To | Run |
| --- | --- |
| Watch the log | `journalctl -u solarclock -f` |
| Restart after editing `config.toml` | `sudo systemctl restart solarclock` |
| Stop / start | `sudo systemctl stop solarclock` / `start` |
| Print today's sunrise, noon, sunset | `.venv/bin/python -m solarclock info` |
| Any other date | `.venv/bin/python -m solarclock info --date 2027-06-21` |
| Render a frame to a PNG | `.venv/bin/python -m solarclock preview --at "2027-06-21 15:00" -o test.png` |
| Remove the service | `bash uninstall.sh` |

You can also try it on a computer without the screen: with Python 3.9+ and
Pillow installed, `python3 -m solarclock preview -o preview.png` renders a
frame for your configured place.

### Refreshes

The panel takes about 20-30 seconds to redraw and flashes while it does;
that is how Spectra 6 colour e-ink works. The hand steps forward
`steps_per_hour` times per hour by day (default 8, so every 5-10 minutes) and
`night_steps_per_hour` times per night hour (default 4). The screen holds its
image with no power, so if the Pi is unplugged the last frame stays up.

## Troubleshooting

- **SSH says "Connection refused" after flashing:** the Pi is still on its
  first boot, which takes 10-15 minutes on a Zero. If it's still refused
  after that, put the card in the Mac, run `touch /Volumes/bootfs/ssh`,
  eject, and boot again.
- **deploy.sh can't find the Pi:** check the hostname matches what you set
  in Imager, that the Pi and Mac are on the same network, and (macOS 15 and
  later) that Terminal is allowed under System Settings → Privacy &
  Security → Local Network. You can also pass the address yourself:
  `bash deploy.sh you@192.168.1.50`.
- **"new SSH key" warning after re-flashing:** run
  `ssh-keygen -R solarclock.local` and try again.
- **The connection dropped during install:** run `bash deploy.sh` again; the
  installer picks up where it left off.
- **"Woah there, some pins we need are in use!"**: `dtoverlay=spi0-0cs`
  is missing from `/boot/firmware/config.txt`, or you haven't rebooted since
  the install.
- **"Inky auto-detect failed"** in the log: the board's ID chip wasn't read
  (I2C off, or the HAT not fully seated). The clock falls back to the 4.0"
  Spectra 6 driver and should still work.
- **Times look an hour off:** check `timezone` in `config.toml` (or set it
  to `"system"` and fix the Pi's own zone with `sudo raspi-config`).

## Files

- `config.toml` your location and display settings
- `card.sh` puts the clock on the SD card from a Mac; `firstboot.sh` and
  `sync-from-card.sh` pick it up on the Pi
- `deploy.sh` installs or updates the clock over SSH from a Mac
- `install.sh` / `uninstall.sh` run on the Pi
- `add-hotspot.sh` saves a phone hotspot on the Pi
- `solarclock/astro.py` sun position, sunrise, sunset, transit
- `solarclock/vsop87_earth.py` truncated VSOP87D Earth series
- `solarclock/clock.py` temporal hours, watches, hand angle, schedule bands
- `solarclock/moon.py` moon position, rise and set, and phase
- `solarclock/render.py` the 600×400 six-colour face
- `solarclock/display.py` the Inky driver hookup
- `solarclock/__main__.py` the service loop and command line
- `solarclock/fonts/` Cinzel and Crimson Pro (SIL Open Font License)
