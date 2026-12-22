"""Solar position and rise/set/transit times.

Pure Python, no dependencies, so it runs happily on a Raspberry Pi Zero.

Method
------
Apparent geocentric position of the Sun following Jean Meeus, *Astronomical
Algorithms* (2nd ed.), chapters 12, 22, 25 and 32: the Earth's position from
a truncated VSOP87D series (132 terms, good to a fraction of an arcsecond
over this century), then the FK5 correction, nutation, aberration, true
obliquity and apparent sidereal time. Checked against PyEphem's full
VSOP87 to a fraction of a second at sunrise, noon and sunset.

Rise and set are found by root-finding on the Sun's topocentric altitude
(parallax applied) against the standard almanac definition: the upper limb
on a sea-level horizon with 34' of refraction. The Sun's real semidiameter
for that day is used rather than a fixed 16'. An optional observer
elevation adds the dip of the horizon.

All times are Unix timestamps (seconds, UTC) so the caller can convert to
whatever civil time zone it likes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .vsop87_earth import EARTH_L, EARTH_R

DEG = math.pi / 180.0
UNIX_EPOCH_JD = 2440587.5
REFRACTION_DEG = 34.0 / 60.0          # standard horizontal refraction
SOLAR_RADIUS_ARCSEC_AT_1AU = 959.63   # Meeus, ch. 55
SOLAR_PARALLAX_ARCSEC_AT_1AU = 8.794


def _delta_t_seconds(year: float) -> float:
    """TT - UT. Observed values flattened out near 69 s in the 2020s."""
    if year < 2005:
        return 64.7
    if year < 2035:
        return 69.2 + 0.02 * (year - 2025)
    t = year - 2000
    return 62.92 + 0.32217 * t + 0.005589 * t * t  # Espenak & Meeus extrapolation


def julian_day(ts: float) -> float:
    return ts / 86400.0 + UNIX_EPOCH_JD


def _vsop(series, tau: float) -> float:
    total, tpow = 0.0, 1.0
    for terms in series:
        s = 0.0
        for a, b, c in terms:
            s += a * math.cos(b + c * tau)
        total += s * tpow
        tpow *= tau
    return total * 1e-8


@dataclass(frozen=True)
class SunPosition:
    ra_deg: float          # apparent right ascension
    dec_deg: float         # apparent declination
    distance_au: float     # Earth-Sun distance
    gast_deg: float        # Greenwich apparent sidereal time


def sun_position(ts: float) -> SunPosition:
    jd_ut = julian_day(ts)
    year = 2000.0 + (jd_ut - 2451545.0) / 365.25
    jde = jd_ut + _delta_t_seconds(year) / 86400.0
    t = (jde - 2451545.0) / 36525.0

    # Earth's heliocentric longitude and distance from VSOP87D (Meeus ch. 32),
    # turned around to give the Sun's geocentric true longitude, then the
    # small FK5 frame correction (Meeus 25.9).
    tau = t / 10.0
    earth_l = _vsop(EARTH_L, tau)
    r = _vsop(EARTH_R, tau)
    true_long = math.degrees(earth_l) + 180.0 - 0.09033 / 3600.0

    # Nutation, Meeus ch. 22 (accurate to ~0.5")
    omega = (125.04452 - 1934.136261 * t + 0.0020708 * t * t + t ** 3 / 450000.0) * DEG
    l_sun = (280.4665 + 36000.7698 * t) * DEG
    l_moon = (218.3165 + 481267.8813 * t) * DEG
    dpsi = (-17.20 * math.sin(omega) - 1.32 * math.sin(2 * l_sun)
            - 0.23 * math.sin(2 * l_moon) + 0.21 * math.sin(2 * omega)) / 3600.0
    deps = (9.20 * math.cos(omega) + 0.57 * math.cos(2 * l_sun)
            + 0.10 * math.cos(2 * l_moon) - 0.09 * math.cos(2 * omega)) / 3600.0

    # Apparent longitude: nutation + aberration (-20.4898"/R)
    lam = (true_long + dpsi - 20.4898 / 3600.0 / r) * DEG

    eps0 = (23.0 + 26.0 / 60.0 + 21.448 / 3600.0
            - (46.8150 * t + 0.00059 * t * t - 0.001813 * t ** 3) / 3600.0)
    eps = (eps0 + deps) * DEG

    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    dec = math.asin(math.sin(eps) * math.sin(lam))

    # Sidereal time (Meeus 12.4) uses UT, then the equation of the equinoxes.
    tu = (jd_ut - 2451545.0) / 36525.0
    gmst = (280.46061837 + 360.98564736629 * (jd_ut - 2451545.0)
            + 0.000387933 * tu * tu - tu ** 3 / 38710000.0)
    gast = gmst + dpsi * math.cos(eps)

    return SunPosition(ra / DEG % 360.0, dec / DEG, r, gast % 360.0)


def _wrap180(x: float) -> float:
    return (x + 180.0) % 360.0 - 180.0


class Observer:
    """A place on Earth. Longitude is east-positive (west is negative)."""

    def __init__(self, latitude: float, longitude: float, elevation_m: float = 0.0):
        if not -90.0 <= latitude <= 90.0:
            raise ValueError("latitude must be between -90 and 90")
        if not -180.0 <= longitude <= 180.0:
            raise ValueError("longitude must be between -180 and 180")
        self.latitude = latitude
        self.longitude = longitude
        self.elevation_m = max(0.0, elevation_m)
        self._sinlat = math.sin(latitude * DEG)
        self._coslat = math.cos(latitude * DEG)

    def hour_angle(self, ts: float, pos: SunPosition | None = None) -> float:
        pos = pos or sun_position(ts)
        return _wrap180(pos.gast_deg + self.longitude - pos.ra_deg)

    def altitude(self, ts: float) -> float:
        """Topocentric altitude of the Sun's centre, no refraction, degrees."""
        pos = sun_position(ts)
        h = self.hour_angle(ts, pos) * DEG
        dec = pos.dec_deg * DEG
        sin_alt = self._sinlat * math.sin(dec) + self._coslat * math.cos(dec) * math.cos(h)
        alt = math.asin(max(-1.0, min(1.0, sin_alt)))
        parallax = SOLAR_PARALLAX_ARCSEC_AT_1AU / pos.distance_au / 3600.0 * math.cos(alt)
        return alt / DEG - parallax

    def horizon(self, ts: float) -> float:
        """Altitude of the Sun's centre at the instant of rise or set."""
        r = sun_position(ts).distance_au
        semidiameter = SOLAR_RADIUS_ARCSEC_AT_1AU / r / 3600.0
        dip = 0.0347 * math.sqrt(self.elevation_m)  # 2.08' * sqrt(metres), refraction included
        return -(REFRACTION_DEG + semidiameter + dip)

    def _f(self, ts: float) -> float:
        return self.altitude(ts) - self.horizon(ts)

    def events(self, start: float, end: float, step: float = 1200.0) -> list[tuple[float, str]]:
        """All sunrises ('rise') and sunsets ('set') between two timestamps, sorted.

        Scans in `step`-second slices and refines every sign change with
        bisection-secant (Illinois) to well under 0.1 s.
        """
        out: list[tuple[float, str]] = []
        t0, f0 = start, self._f(start)
        while t0 < end:
            t1 = min(t0 + step, end)
            f1 = self._f(t1)
            if f0 == 0.0:
                f0 = 1e-12
            if (f0 < 0.0) != (f1 < 0.0):
                root = _illinois(self._f, t0, t1, f0, f1)
                out.append((root, "rise" if f0 < 0.0 else "set"))
            t0, f0 = t1, f1
        return out

    def transit(self, near: float) -> float:
        """Upper transit (local apparent noon) closest to `near`."""
        t = near
        for _ in range(6):
            dt = -self.hour_angle(t) / 360.98564736629 * 86400.0
            t += dt
            if abs(dt) < 0.01:
                break
        return t

    def antitransit(self, near: float) -> float:
        """Lower transit (local apparent midnight) closest to `near`."""
        t = near
        for _ in range(6):
            dt = -_wrap180(self.hour_angle(t) - 180.0) / 360.98564736629 * 86400.0
            t += dt
            if abs(dt) < 0.01:
                break
        return t


def _illinois(f, a: float, b: float, fa: float, fb: float, tol: float = 0.01) -> float:
    side = 0
    c = a
    for _ in range(80):
        c = (a * fb - b * fa) / (fb - fa)
        if abs(b - a) < tol:
            break
        fc = f(c)
        if abs(fc) < 1e-7:  # ~1e-7 deg of altitude is far below a millisecond
            return c
        if (fc < 0.0) == (fb < 0.0):
            b, fb = c, fc
            if side == -1:
                fa *= 0.5
            side = -1
        else:
            a, fa = c, fc
            if side == 1:
                fb *= 0.5
            side = 1
        if abs(b - a) < tol:
            break
    return c
