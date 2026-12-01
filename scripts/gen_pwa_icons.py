"""Regenerate the browser and install icons from the site's Star Gaze mark.

Install Pillow and PyMuPDF, then run python scripts/gen_pwa_icons.py.
"""

from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image

PUBLIC = Path(__file__).resolve().parents[1] / "frontend" / "public"


def main() -> None:
    with pymupdf.open(PUBLIC / "star-gaze.svg") as document:
        page = document[0]
        scale = 1024 / page.rect.width
        pixels = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True)
        mark = Image.open(BytesIO(pixels.tobytes("png"))).convert("RGBA")

    mark.save(PUBLIC / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    for name, size, inset in [
        ("star-gaze-192.png", 192, 0.05),
        ("star-gaze-512.png", 512, 0.05),
        # Leave room for launcher masks that crop to a circle.
        ("star-gaze-maskable-512.png", 512, 0.14),
    ]:
        pad = round(size * inset)
        edge = size - 2 * pad
        glyph = mark.resize((edge, edge), Image.Resampling.LANCZOS)
        tile = Image.new("RGB", (size, size), "#080510")
        tile.paste(glyph, (pad, pad), glyph)
        tile.save(PUBLIC / name, optimize=True)


if __name__ == "__main__":
    main()
