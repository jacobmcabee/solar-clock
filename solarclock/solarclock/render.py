"""Draws the clock face as a 600x400 six-colour image for the Inky Impression 4.0".

Every element is drawn as its own 4x supersampled mask, shrunk and
thresholded, then laid down in one of the panel's six pure colours. That
gives smooth, accurate geometry with no dither speckle and no in-between
colours for the panel to guess at.
"""

from __future__ import annotations

import datetime as dt
import math
from contextlib import contextmanager
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .clock import ROMAN, Phase
from .moon import MoonState

WIDTH, HEIGHT = 600, 400
SS = 4  # supersampling factor

# Palette order the Inky Spectra 6 driver expects for "P" images.
BLACK, WHITE, YELLOW, RED, BLUE, GREEN = range(6)
PURE_PALETTE = [(0, 0, 0), (255, 255, 255), (255, 255, 0),
                (255, 0, 0), (0, 0, 255), (0, 255, 0)]
# Pimoroni's measured panel colours: what the glass actually looks like.
PANEL_PALETTE = [(0, 0, 0), (161, 164, 165), (208, 190, 71),
                 (156, 72, 75), (61, 59, 94), (58, 91, 70)]

FONT_DIR = Path(__file__).parent / "fonts"

# Which of the six colours plays each role. On black, only yellow, white and
# (for large shapes) red read strongly, so blue and green are used as fills
# and edged in white.
THEMES = {
    "dark": dict(bg=BLACK, ink=WHITE, label=YELLOW, edge=WHITE, horizon=GREEN,
                 numeral_day=YELLOW, numeral_night=YELLOW, sun=YELLOW, sun_rays=YELLOW,
                 sun_rim=YELLOW, hub=WHITE, hand_edge=WHITE, moon_lit=WHITE, moon_dark=BLUE, moon_rim=None),
    "light": dict(bg=WHITE, ink=BLACK, label=BLACK, edge=BLACK, horizon=BLACK,
                  numeral_day=RED, numeral_night=RED, sun=YELLOW, sun_rays=BLACK,
                  sun_rim=BLACK, hub=BLACK, hand_edge=BLACK, moon_lit=WHITE, moon_dark=BLUE, moon_rim=BLACK),
}

COLOUR_NAMES = {"black": BLACK, "white": WHITE, "yellow": YELLOW,
                "red": RED, "blue": BLUE, "green": GREEN}

# Layout (final pixels). Nothing is drawn within MARGIN of the screen edge.
MARGIN = 2
CX, CY = 200, 200
R_MARK = CY - MARGIN   # outer edge of the schedule bands and marks
BAND_W = 5             # width of a schedule band
R_OUT = R_MARK - 9     # outer edge of the sky ring
R_RING = R_OUT - 46    # inner edge of the sky ring
R_NUM = R_OUT - 23     # numerals sit on this radius
R_SUN = R_RING - 28    # the sun rides the hand at this radius
R_MOON = R_RING - 72   # the moon's track
PANEL_X0, PANEL_X1 = 2 * CX - 4, 600 - MARGIN


def _font(name: str, size: float, weight: int | None = None) -> ImageFont.FreeTypeFont:
    path = FONT_DIR / f"{name}.ttf"
    try:
        font = ImageFont.truetype(str(path), int(round(size * SS)))
        if weight is not None:
            try:
                font.set_variation_by_axes([weight])
            except Exception:  # older FreeType: fall back to the default weight
                pass
        return font
    except OSError:
        for fallback in ("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
                         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
            if Path(fallback).exists():
                return ImageFont.truetype(fallback, int(round(size * SS)))
        try:
            return ImageFont.load_default(size=int(round(size * SS)))
        except TypeError:  # Pillow < 10.1
            return ImageFont.load_default()


class Canvas:
    """A paletted image built up from supersampled single-colour layers."""

    def __init__(self, background: int = WHITE) -> None:
        self.image = Image.new("P", (WIDTH, HEIGHT), background)
        self.image.putpalette([c for rgb in PURE_PALETTE for c in rgb])

    @contextmanager
    def layer(self, colour: int):
        mask = Image.new("L", (WIDTH * SS, HEIGHT * SS), 0)
        draw = ImageDraw.Draw(mask)
        draw.mask_image = mask
        yield draw
        small = mask.reduce(SS).point(lambda v: 255 if v >= 128 else 0)
        self.image.paste(colour, (0, 0, WIDTH, HEIGHT), small)

    def preview(self, realistic: bool = False, scale: int = 1) -> Image.Image:
        img = self.image.copy()
        pal = PANEL_PALETTE if realistic else PURE_PALETTE
        img.putpalette([c for rgb in pal for c in rgb])
        img = img.convert("RGB")
        if scale != 1:
            img = img.resize((WIDTH * scale, HEIGHT * scale), Image.NEAREST)
        return img


# --- geometry helpers (all in supersampled pixels) -------------------------

def _pt(angle: float, r: float) -> tuple[float, float]:
    a = math.radians(angle)
    return ((CX + r * math.sin(a)) * SS, (CY - r * math.cos(a)) * SS)


def _circle(d: ImageDraw.ImageDraw, r: float, **kw) -> None:
    d.ellipse([(CX - r) * SS, (CY - r) * SS, (CX + r) * SS, (CY + r) * SS], **kw)


def _radial(d, angle, r0, r1, width):
    d.line([_pt(angle, r0), _pt(angle, r1)], fill=255, width=max(1, int(width * SS)))


def _text_centre(d, xy, text, font, anchor="mm"):
    d.text((xy[0] * SS, xy[1] * SS), text, font=font, fill=255, anchor=anchor)


def _rotated_text(mask_draw, angle, r, text, font):
    """Text centred on radius r, its baseline tangent to the circle.

    Top-half labels lean outward; bottom-half labels are turned so they
    still read right side up.
    """
    w = int(font.getlength(text)) + 8 * SS
    h = int(font.size * 1.6)
    tile = Image.new("L", (w, h), 0)
    ImageDraw.Draw(tile).text((w / 2, h / 2), text, font=font, fill=255, anchor="mm")
    rot = -angle if (angle % 360 <= 90 or angle % 360 >= 270) else 180 - angle
    tile = tile.rotate(rot, resample=Image.BICUBIC, expand=True)
    x, y = _pt(angle, r)
    mask_draw.mask_image.paste(255, (int(x - tile.width / 2), int(y - tile.height / 2)), tile)


# --- formatting ------------------------------------------------------------

def _fmt_time(ts: float, tz, fmt: str) -> str:
    t = dt.datetime.fromtimestamp(ts, tz)
    if fmt == "24h":
        return t.strftime("%H:%M")
    return t.strftime("%I:%M").lstrip("0") + (" AM" if t.hour < 12 else " PM")


# --- the face --------------------------------------------------------------

def render(phase: Phase, tz, *, time_format: str = "12h", place: str = "",
           synced: bool = True, rotate: int = 0, theme: str = "dark",
           marks: list[tuple[float, str]] | None = None,
           bands: list[tuple[float, float, str]] | None = None,
           moon: MoonState | None = None, southern: bool = False) -> Canvas:
    """marks: (dial angle, colour name) pairs drawn just outside the dial;
    bands: (start angle, end angle, colour name) arcs just outside it."""
    t = THEMES[theme]
    c = Canvas(t["bg"])
    numeral_font = _font("Cinzel", 17, 700)
    watch_font = _font("Cinzel", 22, 700)
    face_font = _font("CrimsonPro", 14, 600)
    angle_now = phase.angle

    # Sky ring: day above the horizon, night below.
    with c.layer(YELLOW) as d:
        d.pieslice([(CX - R_OUT) * SS, (CY - R_OUT) * SS, (CX + R_OUT) * SS, (CY + R_OUT) * SS],
                   180, 360, fill=255)
    with c.layer(BLUE) as d:
        d.pieslice([(CX - R_OUT) * SS, (CY - R_OUT) * SS, (CX + R_OUT) * SS, (CY + R_OUT) * SS],
                   0, 180, fill=255)
    with c.layer(t["bg"]) as d:
        _circle(d, R_RING, fill=255)

    # Ring edges, the horizon, and stubs marking sunrise, noon and sunset on the face.
    with c.layer(t["edge"]) as d:
        _circle(d, R_OUT, outline=255, width=int(2.2 * SS))
        _circle(d, R_RING, outline=255, width=int(1.6 * SS))
        for a in (270, 0, 90):
            _radial(d, a, R_RING - 7, R_RING, 3)
        _radial(d, 180, R_RING - 7, R_RING, 2.4)
    with c.layer(t["horizon"]) as d:
        d.line([((CX - R_RING + 8) * SS, CY * SS), ((CX + R_RING - 8) * SS, CY * SS)],
               fill=255, width=int((2.4 if theme == "dark" else 1.2) * SS))

    # Day: hour lines, quarter ticks, numerals.
    with c.layer(BLACK) as d:
        for i in range(13):
            a = 270 + i * 15
            heavy = i in (0, 6, 12)
            _radial(d, a, R_RING, R_OUT, 3 if heavy else 1.6)
            if i < 12:
                for q in (1, 2, 3):
                    _radial(d, a + q * 3.75, R_RING, R_RING + (8 if q == 2 else 5), 1.2)
        for i in range(12):
            if phase.is_day and not phase.polar and i + 1 == phase.hour:
                continue
            _rotated_text(d, 270 + i * 15 + 7.5, R_NUM, ROMAN[i], numeral_font)
    if phase.is_day and not phase.polar:
        with c.layer(RED) as d:
            _rotated_text(d, 270 + (phase.hour - 1) * 15 + 7.5, R_NUM, ROMAN[phase.hour - 1],
                          numeral_font)

    # Night: night-hour lines and the four watches.
    with c.layer(WHITE) as d:
        for i in range(1, 12):
            a = 90 + i * 15
            if i % 3 == 0:
                _radial(d, a, R_RING + 1, R_OUT - 1, 2.4)
            else:
                _radial(d, a, R_RING + 1, R_RING + 9, 1.4)
        for w in range(4):
            if not phase.is_day and not phase.polar and w + 1 == phase.watch:
                continue
            _rotated_text(d, 90 + w * 45 + 22.5, R_NUM, ROMAN[w], watch_font)
    if not phase.is_day and not phase.polar:
        with c.layer(YELLOW) as d:
            _rotated_text(d, 90 + (phase.watch - 1) * 45 + 22.5, R_NUM, ROMAN[phase.watch - 1],
                          watch_font)

    # Times of sunrise, noon, sunset and midnight on the face.
    if not phase.polar:
        if phase.is_day:
            rise, mid, sset = phase.start, phase.middle, phase.end
            night_mid = None
        else:
            sset, night_mid, rise = phase.start, phase.middle, phase.end
            mid = None

        def clear(a):  # skip a label while the sun is passing over it
            return abs((angle_now - a + 180) % 360 - 180) > 24

        with c.layer(t["ink"]) as d:
            if clear(270):
                _text_centre(d, (CX - R_RING + 30, CY - 12), _fmt_time(rise, tz, time_format), face_font)
            if clear(90):
                _text_centre(d, (CX + R_RING - 30, CY - 12), _fmt_time(sset, tz, time_format), face_font)
            if mid is not None and clear(0):
                _text_centre(d, (CX, CY - R_RING + 18), _fmt_time(mid, tz, time_format), face_font)
            if night_mid is not None and clear(180):
                _text_centre(d, (CX, CY + R_RING - 18), _fmt_time(night_mid, tz, time_format), face_font)

    _draw_bands(c, bands or [], t)
    _draw_marks(c, marks or [], t)
    if moon is not None:  # the moon's hand, under the sun's
        with c.layer(BLUE) as d:
            _radial(d, moon.angle, 0, R_MOON, 2.6)
    _draw_hand(c, angle_now, phase.is_day, t)
    if moon is not None:
        _draw_moon(c, moon, t, southern)
    _draw_hub(c, t)
    _draw_panel(c, phase, tz, time_format, place, synced, t, moon)

    if rotate == 180:
        c.image = c.image.rotate(180)
    return c


def _draw_hand(c: Canvas, angle: float, is_day: bool, t: dict) -> None:
    def hand(d, grow):
        # shaft, arrowhead touching the ring, short counterweight
        _radial(d, angle, 0, R_RING - 8, 4.6 + 2 * grow)
        tip = _pt(angle, R_RING - 1 + grow)
        spread = 4.6 + grow * 0.9
        back = R_RING - 22 - grow
        d.polygon([tip, _pt(angle - spread, back), _pt(angle + spread, back)], fill=255)
        _radial(d, angle + 180, 0, 24 + grow, 4.6 + 2 * grow)

    with c.layer(t["hand_edge"]) as d:   # a light border so the hand reads at a glance
        hand(d, 1.6)
    with c.layer(RED) as d:
        hand(d, 0)
    sx, sy = _pt(angle, R_SUN)
    r_disc, ray_len = 13, 6.0

    def sun(d, grow):
        # disc plus 12 short rays growing straight out of it; rays offset by
        # 15 deg so none lies along the hand
        h = r_disc + grow
        d.ellipse([sx - h * SS, sy - h * SS, sx + h * SS, sy + h * SS], fill=255)
        for k in range(12):
            a = math.radians(k * 30 + 15 + angle)
            r0, r1 = (r_disc - 1) * SS, (r_disc + ray_len + grow) * SS
            d.line([(sx + r0 * math.sin(a), sy - r0 * math.cos(a)),
                    (sx + r1 * math.sin(a), sy - r1 * math.cos(a))],
                   fill=255, width=int((2.6 + 2 * grow) * SS))

    with c.layer(BLACK) as d:          # black outline round the whole sun
        sun(d, 1.6)
    with c.layer(t["sun_rays"]) as d:
        sun(d, 0)
    # The rays grow from a yellow rim. Under the earth the sun is that rim alone;
    # by day a thin dark ring inside the rim sets off a filled core.
    with c.layer(BLACK) as d:
        rr = r_disc - 2.2
        d.ellipse([sx - rr * SS, sy - rr * SS, sx + rr * SS, sy + rr * SS], fill=255)
    if is_day:
        with c.layer(t["sun"]) as d:
            rr = r_disc - 3.6
            d.ellipse([sx - rr * SS, sy - rr * SS, sx + rr * SS, sy + rr * SS], fill=255)


def _draw_hub(c: Canvas, t: dict) -> None:
    with c.layer(t["hub"]) as d:
        _circle(d, 7, fill=255)
    with c.layer(RED) as d:
        _circle(d, 3, fill=255)


def _colour(name: str, t: dict) -> int:
    idx = COLOUR_NAMES.get(str(name).lower(), WHITE)
    if idx == t["bg"]:          # e.g. "white" on the light face
        idx = t["ink"]
    return idx


def _draw_bands(c: Canvas, bands, t: dict) -> None:
    """Slim arcs just outside the dial, drawn in order (later ones on top)."""
    r = R_MARK - BAND_W / 2
    box = [(CX - r) * SS, (CY - r) * SS, (CX + r) * SS, (CY + r) * SS]
    for a0, a1, name in bands:
        start, end = a0 - 90.0, a1 - 90.0   # PIL measures from 3 o'clock
        if end <= start:
            end += 360.0
        with c.layer(_colour(name, t)) as d:
            d.arc(box, start, end, fill=255, width=int(BAND_W * SS))


def _draw_marks(c: Canvas, marks, t: dict) -> None:
    """Small wedges in the margin, pointing in at the dial."""
    def wedge(angle, grow):
        half = 1.7 + grow * 0.5
        return [_pt(angle, R_OUT + 1.5 - grow), _pt(angle - half, R_MARK + grow * 0.3),
                _pt(angle + half, R_MARK + grow * 0.3)]
    dim = {BLUE, GREEN}  # dark on the black face: give them a light edge
    for angle, name in marks:
        col = _colour(name, t)
        if col in dim and t["bg"] == BLACK:
            with c.layer(t["ink"]) as d:
                d.polygon(wedge(angle, 1.6), fill=255)
        with c.layer(col) as d:
            d.polygon(wedge(angle, 0), fill=255)


def _draw_moon(c: Canvas, moon: MoonState, t: dict, southern: bool) -> None:
    mx, my = _pt(moon.angle, R_MOON)
    r = 11 * SS
    with c.layer(t["bg"]) as d:
        h = r + 2.5 * SS
        d.ellipse([mx - h, my - h, mx + h, my + h], fill=255)
    with c.layer(t["moon_dark"]) as d:
        d.ellipse([mx - r, my - r, mx + r, my + r], fill=255)
    # Lit part: between the bright limb and the terminator, an ellipse of
    # half-width cos(phase) * r. Waxing is lit on the right (northern sky).
    k = max(0.0, min(1.0, moon.fraction))
    cos_i = 2.0 * k - 1.0          # lit fraction k = (1 + cos i) / 2
    # Keep thin crescents (and thin dark slivers) at least ~3 px wide on the panel.
    if 0.02 < k < 0.98:
        cos_i = max(-0.62, min(0.62, cos_i))
    side = 1.0 if (moon.waxing != southern) else -1.0
    pts = []
    n = 40
    for j in range(n + 1):          # bright limb, top to bottom
        th = math.pi * j / n
        pts.append((mx + side * r * math.sin(th), my - r * math.cos(th)))
    for j in range(n, -1, -1):      # terminator, bottom to top
        th = math.pi * j / n
        pts.append((mx - side * cos_i * r * math.sin(th), my - r * math.cos(th)))
    if k > 0.02:
        with c.layer(t["moon_lit"]) as d:
            d.polygon(pts, fill=255)
    if t["moon_rim"] is not None:
        with c.layer(t["moon_rim"]) as d:
            d.ellipse([mx - r, my - r, mx + r, my + r], outline=255, width=int(1.6 * SS))


def _draw_panel(c: Canvas, phase: Phase, tz, time_format: str, place: str, synced: bool,
                t: dict, moon: MoonState | None = None) -> None:
    x0, x1 = PANEL_X0, PANEL_X1
    xm = (x0 + x1) / 2
    now = dt.datetime.fromtimestamp(phase.now, tz)

    weekday = _font("Cinzel", 21, 700)
    date_font = _font("CrimsonPro", 34, 600)
    big = _font("Cinzel", 64, 700)
    title = _font("CrimsonPro", 26, 600)
    italic = _font("CrimsonPro-Italic", 19, 500)
    body = _font("CrimsonPro", 18, 500)
    tiny = _font("CrimsonPro", 13, 500)

    numeral, label = phase.unit_label()
    sub = "" if phase.polar else ("of the Day" if phase.is_day else "of the Night")
    rule = lambda d, y: d.line([(x0 + 18) * SS, y * SS, (x1 - 18) * SS, y * SS],
                               fill=255, width=int(1.2 * SS))

    with c.layer(t["label"]) as d:
        _text_centre(d, (xm, 30), now.strftime("%A").upper(), weekday)
        if moon is not None:
            _text_centre(d, (xm, 326), moon.name, body)

    with c.layer(t["ink"]) as d:
        _text_centre(d, (xm, 66), f"{now.day} {now.strftime('%B')}", date_font)
        rule(d, 98)
        _text_centre(d, (xm, 212), label, title)
        if sub:
            _text_centre(d, (xm, 238), sub, italic)
        if not phase.polar:
            span = ((phase.hour_start, phase.hour_end) if phase.is_day
                    else (phase.watch_start, phase.watch_end))
            a, b = _fmt_time(span[0], tz, time_format), _fmt_time(span[1], tz, time_format)
            if time_format != "24h" and a[-2:] == b[-2:]:
                a = a[:-3]
            _text_centre(d, (xm, 266), f"{a} – {b}", body)
        rule(d, 296)
        if moon is not None:
            _text_centre(d, (xm, 348), f"Moon {round(moon.fraction * 100)}% lit", tiny)
        footer = f"Updated {_fmt_time(phase.now, tz, time_format)}"
        if place:
            footer = f"{place} · {footer}"
        _text_centre(d, (xm, 388), footer, tiny)

    with c.layer(t["numeral_day"] if phase.is_day else t["numeral_night"]) as d:
        _text_centre(d, (xm, 158), numeral, big)
    if not synced:
        with c.layer(RED) as d:
            _text_centre(d, (xm, 370), "clock not yet synced", tiny)
