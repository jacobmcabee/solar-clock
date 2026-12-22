"""Temporal (unequal) hours.

The day, sunrise to sunset, is split into twelve equal hours; the night,
sunset to the next sunrise, into four equal watches of three night hours
each. On the dial the day always fills the top half and the night the
bottom half, so the hand moves faster or slower with the seasons:

    angle   0  = top    = middle of the day (solar noon)
    angle  90  = right  = sunset
    angle 180  = bottom = middle of the night (solar midnight)
    angle 270  = left   = sunrise

Angles are measured clockwise from the top, like a clock.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .astro import Observer

ORDINALS = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh",
            "Eighth", "Ninth", "Tenth", "Eleventh", "Twelfth"]
ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]

WINDOW = 1.6 * 86400.0  # search this far either side of "now" for events


@dataclass(frozen=True)
class Phase:
    """Where the sun is in its daily round at one instant."""
    now: float
    is_day: bool
    polar: bool            # True when the sun neither rises nor sets near `now`
    start: float           # sunrise (day) or sunset (night)
    end: float             # sunset (day) or next sunrise (night)
    middle: float          # true solar noon (day) or solar midnight (night)
    fraction: float        # 0..1 through the day or night
    angle: float           # hand angle, degrees clockwise from the top
    hour: int              # 1..12: hour of the day, or night hour
    hour_start: float
    hour_end: float
    watch: int             # 1..4 at night, 0 by day
    watch_start: float
    watch_end: float
    other_length: float    # length of the night (by day) or of the day (by night), seconds

    @property
    def length(self) -> float:
        return self.end - self.start

    @property
    def hour_length(self) -> float:
        return self.length / 12.0

    @property
    def watch_length(self) -> float:
        return self.length / 4.0

    def unit_label(self) -> tuple[str, str]:
        """('III', 'Third Hour of the Day') or ('II', 'Second Watch of the Night')."""
        if self.polar:
            return ("—", "Midnight Sun" if self.is_day else "Polar Night")
        if self.is_day:
            return ROMAN[self.hour - 1], f"{ORDINALS[self.hour - 1]} Hour"
        return ROMAN[self.watch - 1], f"{ORDINALS[self.watch - 1]} Watch"

    def step(self, steps_per_hour: int) -> int:
        """Index of the hand's current step, counted from sunrise.

        Each 15 degrees of dial (one day hour, or one night hour = a third of
        a watch) is split into `steps_per_hour` equal steps.
        """
        from_sunrise = (self.angle - 270.0) % 360.0
        return int(math.floor(from_sunrise / (15.0 / steps_per_hour) + 1e-9))

    def next_step_time(self, steps_per_hour: int) -> float:
        """Timestamp at which the hand reaches its next step."""
        if self.polar:
            return self.now + 600.0
        n = steps_per_hour * 12
        k = math.floor(self.fraction * n + 1e-9) + 1
        return self.start + self.length * k / n


def mark_angles(clock: "SolarClock", now: float, tz, marks) -> list[tuple[float, str]]:
    """Dial angles for clock times like "07:00", taking each at its occurrence
    nearest `now` (so within half a day either side), in local civil time."""
    import datetime as dt
    out = []
    today = dt.datetime.fromtimestamp(now, tz).date()
    for hhmm, colour in marks:
        h, m = (int(x) for x in hhmm.split(":"))
        best = None
        for off in (-1, 0, 1):
            d = today + dt.timedelta(days=off)
            ts = dt.datetime(d.year, d.month, d.day, h, m, tzinfo=tz).timestamp()
            if best is None or abs(ts - now) < abs(best - now):
                best = ts
        out.append((clock.phase(best).angle, colour))
    return out


def band_angles(clock: "SolarClock", now: float, tz, bands) -> list[tuple[float, float, str]]:
    """(start angle, end angle, colour) for clock-time spans like ("21:30", "05:00").
    The start is taken at its occurrence nearest `now`; the end follows it."""
    import datetime as dt
    out = []
    today = dt.datetime.fromtimestamp(now, tz).date()
    for start, end, colour in bands:
        h0, m0 = (int(x) for x in start.split(":"))
        h1, m1 = (int(x) for x in end.split(":"))
        best = None
        for off in (-1, 0, 1):
            d = today + dt.timedelta(days=off)
            t = dt.datetime(d.year, d.month, d.day, h0, m0, tzinfo=tz)
            if best is None or abs(t.timestamp() - now) < abs(best.timestamp() - now):
                best = t
        e = best.replace(hour=h1, minute=m1)
        if e <= best:
            nd = best.date() + dt.timedelta(days=1)
            e = dt.datetime(nd.year, nd.month, nd.day, h1, m1, tzinfo=tz)
        out.append((clock.phase(best.timestamp()).angle, clock.phase(e.timestamp()).angle, colour))
    return out


class SolarClock:
    """Computes Phase for any instant, caching the rise/set events."""

    def __init__(self, observer: Observer):
        self.observer = observer
        self._events: list[tuple[float, str]] = []
        self._lo = self._hi = 0.0

    def _ensure(self, now: float) -> None:
        if self._lo + 0.5 * 86400 <= now <= self._hi - 0.5 * 86400:
            return
        self._lo, self._hi = now - WINDOW, now + WINDOW
        self._events = self.observer.events(self._lo, self._hi)

    def phase(self, now: float) -> Phase:
        self._ensure(now)
        prev = next_ = None
        for ev in self._events:
            if ev[0] <= now:
                prev = ev
            elif next_ is None:
                next_ = ev
        if prev is None or next_ is None:
            return self._polar_phase(now)

        start, kind = prev
        end = next_[0]
        is_day = kind == "rise"
        length = end - start
        frac = (now - start) / length
        angle = ((-90.0 if is_day else 90.0) + 180.0 * frac) % 360.0

        hour = min(12, int(frac * 12) + 1)
        hour_start = start + (hour - 1) * length / 12
        watch = 0 if is_day else min(4, int(frac * 4) + 1)
        watch_start = start + (watch - 1) * length / 4 if watch else 0.0
        mid_guess = start + length / 2
        middle = (self.observer.transit(mid_guess) if is_day
                  else self.observer.antitransit(mid_guess))

        # Length of the neighbouring night (or day) for the info panel.
        other = 0.0
        if is_day:
            later = [t for t, k in self._events if t > end and k == "rise"]
            if later:
                other = later[0] - end
        else:
            earlier = [t for t, k in self._events if t < start and k == "rise"]
            if earlier:
                other = start - earlier[-1]

        return Phase(now, is_day, False, start, end, middle, frac, angle,
                     hour, hour_start, hour_start + length / 12,
                     watch, watch_start, watch_start + length / 4 if watch else 0.0,
                     other)

    def _polar_phase(self, now: float) -> Phase:
        """No sunrise or sunset nearby: run the hand on the sun's hour angle."""
        obs = self.observer
        up = obs.altitude(now) > obs.horizon(now)
        ha = obs.hour_angle(now)          # -180..180, 0 at noon
        angle = ha % 360.0
        noon = obs.transit(now - ha / 360.0 * 86400.0)
        start = noon - 12 * 3600.0           # the previous solar midnight
        frac = ((ha + 180.0) % 360.0) / 360.0
        return Phase(now, up, True, start, start + 86400.0, noon, frac, angle,
                     0, 0.0, 0.0, 0, 0.0, 0.0, 0.0)
