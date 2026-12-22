"""The Moon: position, rise and set, and phase.

Position from the low-precision lunar series of the Astronomical Almanac
(good to about 0.3 deg), which puts moonrise and moonset within a couple of
minutes: plenty for a marker on a dial. Rise and set use the standard
definition (Meeus ch. 15): the centre of the Moon at
0.7275 x horizontal parallax - 34' of refraction.

The Moon runs on the dial by its own day, just as the Sun does by its own:
moonrise at the left, the Moon's meridian crossing at the top, moonset at
the right, with the time between spread evenly over each half. So the Moon
is in the top half exactly when it is above the horizon.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .astro import DEG, Observer, _illinois, _wrap180, julian_day, sun_position

WINDOW = 1.7 * 86400.0


def _gmst_deg(jd_ut: float) -> float:
    d = jd_ut - 2451545.0
    t = d / 36525.0
    return (280.46061837 + 360.98564736629 * d + 0.000387933 * t * t) % 360.0


@dataclass(frozen=True)
class MoonPosition:
    ra_deg: float
    dec_deg: float
    parallax_deg: float


def moon_position(ts: float) -> MoonPosition:
    t = (julian_day(ts) - 2451545.0) / 36525.0

    def s(a, b):
        return math.sin((a + b * t) * DEG)

    def c(a, b):
        return math.cos((a + b * t) * DEG)

    lam = (218.32 + 481267.881 * t
           + 6.29 * s(135.0, 477198.87) - 1.27 * s(259.3, -413335.36)
           + 0.66 * s(235.7, 890534.22) + 0.21 * s(269.9, 954397.74)
           - 0.19 * s(357.5, 35999.05) - 0.11 * s(186.5, 966404.03))
    beta = (5.13 * s(93.3, 483202.02) + 0.28 * s(228.2, 960400.89)
            - 0.28 * s(318.3, 6003.15) - 0.17 * s(217.6, -407332.21))
    par = (0.9508 + 0.0518 * c(135.0, 477198.87) + 0.0095 * c(259.3, -413335.36)
           + 0.0078 * c(235.7, 890534.22) + 0.0028 * c(269.9, 954397.74))

    eps = (23.439291 - 0.0130042 * t) * DEG
    lr, br = lam * DEG, beta * DEG
    ra = math.atan2(math.sin(lr) * math.cos(eps) - math.tan(br) * math.sin(eps), math.cos(lr))
    dec = math.asin(math.sin(br) * math.cos(eps) + math.cos(br) * math.sin(eps) * math.sin(lr))
    return MoonPosition(ra / DEG % 360.0, dec / DEG, par)


def _moon_f(obs: Observer, ts: float) -> float:
    """Geocentric altitude of the Moon's centre minus its rise/set altitude."""
    p = moon_position(ts)
    h = (_gmst_deg(julian_day(ts)) + obs.longitude - p.ra_deg) * DEG
    dec = p.dec_deg * DEG
    alt = math.asin(obs._sinlat * math.sin(dec) + obs._coslat * math.cos(dec) * math.cos(h))
    dip = 0.0347 * math.sqrt(obs.elevation_m)
    return alt / DEG - (0.7275 * p.parallax_deg - 34.0 / 60.0 - dip)


def moon_events(obs: Observer, start: float, end: float, step: float = 1200.0):
    out = []
    f = lambda x: _moon_f(obs, x)
    t0, f0 = start, f(start)
    while t0 < end:
        t1 = min(t0 + step, end)
        f1 = f(t1)
        if f0 == 0.0:
            f0 = 1e-12
        if (f0 < 0.0) != (f1 < 0.0):
            out.append((_illinois(f, t0, t1, f0, f1, tol=1.0), "rise" if f0 < 0.0 else "set"))
        t0, f0 = t1, f1
    return out


def illumination(ts: float) -> tuple[float, bool]:
    """(fraction of the disc lit 0..1, waxing?)"""
    sp, mp = sun_position(ts), moon_position(ts)
    a1, d1 = sp.ra_deg * DEG, sp.dec_deg * DEG
    a2, d2 = mp.ra_deg * DEG, mp.dec_deg * DEG
    cos_e = math.sin(d1) * math.sin(d2) + math.cos(d1) * math.cos(d2) * math.cos(a1 - a2)
    e = math.acos(max(-1.0, min(1.0, cos_e)))
    # Phase angle from elongation, allowing for the Moon's finite distance (Meeus 48.3).
    r_ratio = 0.00257  # mean Earth-Moon / Earth-Sun distance
    i = math.atan2(math.sin(e), r_ratio - math.cos(e))
    frac = (1.0 + math.cos(i)) / 2.0
    waxing = (mp.ra_deg - sp.ra_deg) % 360.0 < 180.0
    return frac, waxing


def phase_name(frac: float, waxing: bool) -> str:
    if frac < 0.02:
        return "New"
    if frac > 0.98:
        return "Full"
    if abs(frac - 0.5) < 0.03:
        return "First Quarter" if waxing else "Last Quarter"
    return f"{'Waxing' if waxing else 'Waning'} {'Crescent' if frac < 0.5 else 'Gibbous'}"


@dataclass(frozen=True)
class MoonState:
    angle: float        # degrees clockwise from the top, on the moon's own day/night
    up: bool
    fraction: float     # lit fraction of the disc
    waxing: bool

    @property
    def name(self) -> str:
        return phase_name(self.fraction, self.waxing)


class MoonClock:
    def __init__(self, observer: Observer):
        self.observer = observer
        self._events: list = []
        self._lo = self._hi = 0.0

    def state(self, now: float) -> MoonState:
        if not (self._lo + 0.6 * 86400 <= now <= self._hi - 0.6 * 86400):
            self._lo, self._hi = now - WINDOW, now + WINDOW
            self._events = moon_events(self.observer, self._lo, self._hi)
        prev = next_ = None
        for ev in self._events:
            if ev[0] <= now:
                prev = ev
            elif next_ is None:
                next_ = ev
        frac, waxing = illumination(now)
        if prev is None or next_ is None:   # circumpolar for now: run on hour angle
            p = moon_position(now)
            ha = _wrap180(_gmst_deg(julian_day(now)) + self.observer.longitude - p.ra_deg)
            return MoonState(ha % 360.0, _moon_f(self.observer, now) > 0, frac, waxing)
        up = prev[1] == "rise"
        f = (now - prev[0]) / (next_[0] - prev[0])
        angle = ((-90.0 if up else 90.0) + 180.0 * f) % 360.0
        return MoonState(angle, up, frac, waxing)
