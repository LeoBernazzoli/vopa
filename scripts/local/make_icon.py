"""Draw the icon of VOPA.app: a serif V on the app's canvas colour.

Usage: python scripts/local/make_icon.py OUTPUT.png  (a 1024 x 1024 PNG)
"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZE = 1024
CANVAS = "#F7F7F6"  # --color-canvas-base in frontend/src/index.css
INK = "#111111"
SERIF_FONTS = (
    "/System/Library/Fonts/NewYork.ttf",
    "/System/Library/Fonts/Supplemental/Georgia.ttf",
    "/System/Library/Fonts/Times.ttc",
)


def draw_icon() -> Image.Image:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    # The rounded square of a macOS app icon, inside the standard margin.
    margin = 100
    draw.rounded_rectangle(
        (margin, margin, SIZE - margin, SIZE - margin),
        radius=185,
        fill=CANVAS,
        outline=(17, 17, 17, 40),
        width=4,
    )
    font_path = next((path for path in SERIF_FONTS if Path(path).exists()), None)
    font = ImageFont.truetype(font_path, 560) if font_path else ImageFont.load_default(size=560)
    draw.text((SIZE / 2, SIZE / 2 + 24), "V", font=font, fill=INK, anchor="mm")
    return image


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    draw_icon().save(sys.argv[1])
