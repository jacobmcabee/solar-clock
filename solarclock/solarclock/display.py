"""Output to the Inky Impression 4.0" (Spectra 6, PIM789), or to a PNG for testing."""

from __future__ import annotations

import logging
from pathlib import Path

from PIL import Image

log = logging.getLogger("solarclock")


class InkyOutput:
    def __init__(self) -> None:
        try:
            from inky.auto import auto
            self.inky = auto()
            log.info("Detected %s at %sx%s", type(self.inky).__module__,
                     *getattr(self.inky, "resolution", ("?", "?")))
        except Exception as exc:  # no EEPROM read: fall back to the 4.0" Spectra 6 driver
            log.warning("Inky auto-detect failed (%s); using the 4.0\" Spectra 6 driver", exc)
            from inky.inky_e640 import Inky
            self.inky = Inky()
        if tuple(self.inky.resolution) != (600, 400):
            raise RuntimeError(f"Expected a 600x400 panel, found {self.inky.resolution}")

    def show(self, image: Image.Image) -> None:
        # A "P" image whose palette holds exactly the six pure colours is
        # passed through by the driver with no dithering.
        self.inky.set_image(image)
        self.inky.show()


class FileOutput:
    """Writes each frame to a PNG instead of the panel (for testing anywhere)."""

    def __init__(self, path: str | Path, realistic: bool = True) -> None:
        self.path = Path(path)
        self.realistic = realistic
        self.last_canvas = None

    def show(self, image: Image.Image) -> None:
        from .render import PANEL_PALETTE, PURE_PALETTE
        img = image.copy()
        pal = PANEL_PALETTE if self.realistic else PURE_PALETTE
        img.putpalette([c for rgb in pal for c in rgb])
        img.convert("RGB").save(self.path)
        log.info("Wrote %s", self.path)
