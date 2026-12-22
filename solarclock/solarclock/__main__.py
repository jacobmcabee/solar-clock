"""SolarClock: a 24-hour temporal-hours dial for the Inky Impression 4.0".

    python -m solarclock run                  # drive the e-ink panel (what the service runs)
    python -m solarclock run --png out.png    # same loop, but write PNGs instead
    python -m solarclock preview --at "2026-12-21 15:00" -o preview.png
    python -m solarclock info                 # today's sunrise, noon, sunset and hour lengths
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import subprocess
import sys
import time
from pathlib import Path

from . import config as config_mod
from .astro import Observer
from .clock import SolarClock, band_angles, mark_angles
from .moon import MoonClock
from .render import render

log = logging.getLogger("solarclock")
DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config.toml"


def clock_synced() -> bool:
    """True once systemd-timesyncd (or chrony via timedatectl) reports a network time sync.

    The Pi Zero has no real-time clock, so until this is true the time is
    only whatever was saved at the last shutdown.
    """
    if Path("/run/systemd/timesync/synchronized").exists():
        return True
    try:
        out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                             capture_output=True, text=True, timeout=5)
        answer = out.stdout.strip()
        if out.returncode != 0 or answer not in ("yes", "no"):
            return True  # can't tell (no systemd running): trust the clock
        return answer == "yes"
    except (OSError, subprocess.SubprocessError):
        return True  # no systemd tooling (e.g. a desktop test run): trust the clock


class Face:
    """Everything needed to draw one frame for the configured place."""

    def __init__(self, cfg: config_mod.Config):
        self.cfg = cfg
        obs = Observer(cfg.latitude, cfg.longitude, cfg.elevation_m)
        self.clock = SolarClock(obs)
        self.moon = MoonClock(obs) if cfg.moon else None

    def draw(self, phase, synced: bool = True):
        cfg = self.cfg
        marks = mark_angles(self.clock, phase.now, cfg.timezone, cfg.marks or [])
        bands = band_angles(self.clock, phase.now, cfg.timezone, cfg.bands or [])
        moon = self.moon.state(phase.now) if self.moon else None
        return render(phase, cfg.timezone, time_format=cfg.time_format, place=cfg.place,
                      synced=synced, rotate=cfg.rotate, theme=cfg.theme,
                      marks=marks, bands=bands, moon=moon, southern=cfg.latitude < 0)


def run(cfg: config_mod.Config, output, sync_wait: float) -> None:
    face = Face(cfg)
    clock = face.clock
    tz = cfg.timezone

    synced = clock_synced()
    if not synced:
        log.info("Waiting up to %ds for network time...", int(sync_wait))
        deadline = time.monotonic() + sync_wait
        while not synced and time.monotonic() < deadline:
            time.sleep(5)
            synced = clock_synced()
        if not synced:
            log.warning("Time still not synced; drawing anyway and marking the screen")

    last_key = None
    while True:
        now = time.time()
        if not synced:
            synced = clock_synced()
        phase = clock.phase(now)
        steps = cfg.steps_per_hour if phase.is_day else cfg.night_steps_per_hour
        key = (phase.is_day, phase.polar, round(phase.start), phase.step(steps),
               dt.datetime.fromtimestamp(now, tz).date(), synced)

        if key != last_key:
            try:
                t0 = time.monotonic()
                canvas = face.draw(phase, synced)
                t1 = time.monotonic()
                output.show(canvas.image)
                numeral, label = phase.unit_label()
                log.info("%s %s, hand at %.2f deg (render %.1fs, panel %.1fs)",
                         label, "of the day" if phase.is_day else "of the night",
                         phase.angle, t1 - t0, time.monotonic() - t1)
                last_key = key
            except Exception:
                log.exception("Display update failed; retrying in a minute")
                time.sleep(60)
                continue

        wake = phase.next_step_time(steps) + 0.5
        # Never sleep long, so a clock jump (e.g. the first NTP sync) is noticed quickly.
        time.sleep(min(max(wake - time.time(), 1.0), 60.0))


def cmd_preview(cfg, args) -> None:
    tz = cfg.timezone
    if args.at:
        when = dt.datetime.fromisoformat(args.at)
        if when.tzinfo is None:
            when = when.replace(tzinfo=tz)
        ts = when.timestamp()
    else:
        ts = time.time()
    face = Face(cfg)
    canvas = face.draw(face.clock.phase(ts))
    canvas.preview(realistic=not args.pure, scale=args.scale).save(args.output)
    print(f"Wrote {args.output}")


def cmd_info(cfg, args) -> None:
    tz = cfg.timezone
    obs = Observer(cfg.latitude, cfg.longitude, cfg.elevation_m)
    day = dt.date.fromisoformat(args.date) if args.date else dt.datetime.now(tz).date()
    t0 = dt.datetime(day.year, day.month, day.day, tzinfo=tz).timestamp()
    events = obs.events(t0, t0 + 86400)
    fmt = lambda ts: dt.datetime.fromtimestamp(ts, tz).strftime("%H:%M:%S %Z")
    print(f"{day.isoformat()}  {cfg.latitude:.4f}, {cfg.longitude:.4f}")
    rises = [t for t, k in events if k == "rise"]
    sets = [t for t, k in events if k == "set"]
    if rises:
        print(f"  Sunrise   {fmt(rises[0])}")
    print(f"  Noon      {fmt(obs.transit(t0 + 12 * 3600))}  (sun on the meridian)")
    if sets:
        print(f"  Sunset    {fmt(sets[-1])}")
    if rises and sets and sets[-1] > rises[0]:
        length = sets[-1] - rises[0]
        h = length / 12
        print(f"  Day       {length / 3600:.4f} h; each temporal hour {int(h // 60)} min {h % 60:.1f} s")
        later = obs.events(sets[-1] + 60, sets[-1] + 86400)
        nxt = [t for t, k in later if k == "rise"]
        if nxt:
            w = (nxt[0] - sets[-1]) / 4
            print(f"  Night     {(nxt[0] - sets[-1]) / 3600:.4f} h; each watch {int(w // 3600)} h "
                  f"{int(w % 3600 // 60)} min")


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="solarclock", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-c", "--config", default=str(DEFAULT_CONFIG), help="path to config.toml")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run the clock")
    r.add_argument("--png", help="write frames to this PNG instead of the e-ink panel")
    r.add_argument("--sync-wait", type=float, default=180,
                   help="seconds to wait for network time at start-up (default 180)")

    pv = sub.add_parser("preview", help="render one frame to a PNG")
    pv.add_argument("--at", help='local date and time, e.g. "2026-12-21 15:00" (default: now)')
    pv.add_argument("-o", "--output", default="preview.png")
    pv.add_argument("--pure", action="store_true", help="pure colours instead of the panel's real tones")
    pv.add_argument("--scale", type=int, default=1)

    inf = sub.add_parser("info", help="print sunrise, noon, sunset and hour lengths")
    inf.add_argument("--date", help="YYYY-MM-DD (default: today)")

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stdout)
    cfg = config_mod.load(args.config)

    if args.cmd == "run":
        if args.png:
            from .display import FileOutput
            output = FileOutput(args.png)
        else:
            from .display import InkyOutput
            output = InkyOutput()
        run(cfg, output, args.sync_wait)
    elif args.cmd == "preview":
        cmd_preview(cfg, args)
    elif args.cmd == "info":
        cmd_info(cfg, args)


if __name__ == "__main__":
    main()
