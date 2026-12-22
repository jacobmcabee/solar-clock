"""Loads config.toml."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib  # type: ignore

try:
    from zoneinfo import ZoneInfo
except ModuleNotFoundError:  # pragma: no cover
    ZoneInfo = None  # type: ignore


@dataclass
class Config:
    latitude: float
    longitude: float
    elevation_m: float
    place: str
    timezone: object
    time_format: str
    steps_per_hour: int
    night_steps_per_hour: int
    rotate: int
    theme: str
    moon: bool = True
    marks: list = None  # [("HH:MM", "colour"), ...]
    bands: list = None  # [("HH:MM", "HH:MM", "colour"), ...]


def load(path: str | Path) -> Config:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    loc = raw.get("location", {})
    tim = raw.get("time", {})
    disp = raw.get("display", {})

    if "latitude" not in loc or "longitude" not in loc:
        raise ValueError(f"{path}: [location] needs latitude and longitude")

    tzname = str(tim.get("timezone", "system"))
    if tzname.lower() == "system":
        tz = dt.datetime.now().astimezone().tzinfo
    else:
        tz = ZoneInfo(tzname)

    fmt = str(tim.get("format", "12h")).lower()
    if fmt not in ("12h", "24h"):
        raise ValueError(f"{path}: [time] format must be \"12h\" or \"24h\"")

    def steps(key, default):
        v = int(disp.get(key, default))
        if not 1 <= v <= 60:
            raise ValueError(f"{path}: [display] {key} must be between 1 and 60")
        return v

    rotate = int(disp.get("rotate", 0))
    if rotate not in (0, 180):
        raise ValueError(f"{path}: [display] rotate must be 0 or 180")

    theme = str(disp.get("theme", "dark")).lower()
    if theme not in ("dark", "light"):
        raise ValueError(f"{path}: [display] theme must be \"dark\" or \"light\"")

    marks = []
    for i, mk in enumerate(raw.get("schedule", {}).get("marks", [])):
        try:
            h, m = (int(x) for x in str(mk["time"]).split(":"))
            assert 0 <= h < 24 and 0 <= m < 60
        except Exception:
            raise ValueError(f"{path}: [schedule] mark {i + 1} needs time = \"HH:MM\" (24-hour)")
        colour = str(mk.get("colour", mk.get("color", "white"))).lower()
        if colour not in ("white", "yellow", "red", "blue", "green", "black"):
            raise ValueError(f"{path}: [schedule] mark {i + 1}: unknown colour {colour!r}")
        marks.append((f"{h:02d}:{m:02d}", colour))

    def hhmm(v, what):
        try:
            h, m = (int(x) for x in str(v).split(":"))
            assert 0 <= h < 24 and 0 <= m < 60
            return f"{h:02d}:{m:02d}"
        except Exception:
            raise ValueError(f"{path}: [schedule] {what} needs a 24-hour time like \"07:30\"")

    bands = []
    for i, b in enumerate(raw.get("schedule", {}).get("bands", [])):
        colour = str(b.get("colour", b.get("color", "white"))).lower()
        if colour not in ("white", "yellow", "red", "blue", "green", "black"):
            raise ValueError(f"{path}: [schedule] band {i + 1}: unknown colour {colour!r}")
        bands.append((hhmm(b.get("from"), f"band {i + 1} 'from'"),
                      hhmm(b.get("to"), f"band {i + 1} 'to'"), colour))

    return Config(
        latitude=float(loc["latitude"]),
        longitude=float(loc["longitude"]),
        elevation_m=float(loc.get("elevation_m", 0)),
        place=str(loc.get("name", "")),
        timezone=tz,
        time_format=fmt,
        steps_per_hour=steps("steps_per_hour", 8),
        night_steps_per_hour=steps("night_steps_per_hour", 4),
        rotate=rotate,
        theme=theme,
        moon=bool(disp.get("moon", True)),
        marks=marks,
        bands=bands,
    )
