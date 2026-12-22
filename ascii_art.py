"""Render grayscale samples as printable ASCII and fixed-size glyphs."""

import re

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DEFAULT_CHARS = " .:-=+*oO%#@"
CELL = (10, 20)


def grid_size(aspect: float, width: int, rows: int | None = None) -> tuple[int, int]:
    """Fit the display aspect ratio into cells twice as tall as they are wide."""
    if rows is not None:
        width = min(width, max(1, round(rows * 2 * aspect)))
    height = max(1, round(width / (2 * aspect)))
    if height > 500:
        raise ValueError("Output too tall. Try a smaller --width.")
    return width, min(height, rows) if rows else height


class Renderer:
    def __init__(self, chars: str, invert: bool):
        if len(chars) < 2 or not chars.isascii() or not chars.isprintable():
            raise ValueError("--chars needs at least two printable ASCII characters.")
        ramp = chars[::-1] if invert else chars
        self.ramp = np.frombuffer(ramp.encode("ascii"), dtype=np.uint8)
        self.invert = invert
        self.levels = None
        self.tiles = None
        # Dim sparse glyphs so midtones remain distinct even in a bold font.
        self.ink = {}
        for i, char in enumerate(chars):
            value = round(48 + 207 * (i / (len(chars) - 1)) ** 1.4)
            self.ink[char] = 255 - value if invert else value
        self.colors = {c: f"\x1b[38;2;{v};{v};{v}m" for c, v in self.ink.items()}

    def render(self, gray: Image.Image) -> np.ndarray:
        # Limit the stretch and smooth it over time to avoid flickering shadows.
        histogram = np.cumsum(gray.histogram())
        low, high = np.searchsorted(histogram, histogram[-1] * np.array([0.01, 0.99]))
        target = np.array([min(low, 56), max(high, 199)], dtype=float)
        if high - low < 16:
            target = np.array([0.0, 255.0])
        if self.levels is None:
            self.levels = target
        else:
            self.levels += (target - self.levels) * 0.12

        indices = np.interp(np.arange(256), self.levels, [0, len(self.ramp) - 1])
        lookup = self.ramp[indices.round().astype(int)]
        sharp = gray.filter(ImageFilter.UnsharpMask(radius=0.8, percent=95, threshold=4))
        return lookup[np.asarray(sharp)]

    def terminal(self, art: np.ndarray) -> str:
        background = 255 if self.invert else 0
        prefix = f"\x1b[48;2;{background};{background};{background}m"
        # One escape sequence per run, not per cell.
        shaded = re.sub(r"(\S)\1*", lambda m: self.colors[m[1]] + m[0], as_text(art))
        return prefix + shaded.rstrip("\n") + "\x1b[0m\n"

    def raster(self, art: np.ndarray) -> np.ndarray:
        """Draw each unique glyph once, then assemble entire frames by indexing."""
        width, height = CELL
        if self.tiles is None:
            for name in ("consolab.ttf", "DejaVuSansMono-Bold.ttf", "Menlo.ttc"):
                try:
                    font = ImageFont.truetype(name, 17)
                    break
                except OSError:
                    continue
            else:
                font = ImageFont.load_default(size=14)
            self.tiles = np.zeros((128, height, width), dtype=np.uint8)
            for char, ink in self.ink.items():
                tile = Image.new("L", CELL, 255 if self.invert else 0)
                ImageDraw.Draw(tile).text(
                    (width // 2, height // 2), char, fill=ink, font=font, anchor="mm"
                )
                self.tiles[ord(char)] = np.asarray(tile)
        rows, cols = art.shape
        return self.tiles[art].transpose(0, 2, 1, 3).reshape(rows * height, cols * width)


def as_text(art: np.ndarray) -> str:
    return b"\n".join(art).decode("ascii") + "\n"
