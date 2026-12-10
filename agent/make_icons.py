"""Draw the PC Pocket home screen icons with Pillow.

The PNG files are not stored in the repository: install.ps1 runs this script on
the PC before it adds the scheduled task. The phone page itself uses
`agent/static/icon.svg`, which is in the repository.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ICON_DIR = Path(__file__).resolve().parent / "static" / "icons"

BACKGROUND = (11, 18, 32, 255)
ACCENT = (76, 201, 240, 255)
WHITE = (255, 255, 255, 255)

SIZES = {
    "icon-192.png": (192, 0.0),
    "icon-512.png": (512, 0.0),
    "icon-maskable-512.png": (512, 0.1),
}


def draw_icon(size: int, padding: float = 0.0) -> Image.Image:
    """A monitor with a cursor dot, drawn on a 64 unit grid.

    `padding` shrinks the drawing and keeps it inside the maskable safe area.
    """
    image = Image.new("RGBA", (size, size), BACKGROUND)
    draw = ImageDraw.Draw(image)

    scale = size * (1.0 - 2.0 * padding) / 64.0
    offset = size * padding

    def point(x: float, y: float) -> tuple[float, float]:
        return offset + x * scale, offset + y * scale

    def box(x0: float, y0: float, x1: float, y1: float) -> list[float]:
        left, top = point(x0, y0)
        right, bottom = point(x1, y1)
        return [left, top, right, bottom]

    line = max(2, int(round(3 * scale)))

    # Screen.
    draw.rounded_rectangle(box(6, 12, 58, 46), radius=int(round(6 * scale)),
                           outline=ACCENT, width=line)
    # Stand.
    draw.rectangle(box(25, 50, 39, 54), fill=ACCENT)
    # Cursor dot.
    draw.ellipse(box(29, 27, 35, 33), fill=WHITE)
    return image


def make_icons(target: Path | None = None) -> list[Path]:
    """Write the three PNG icons and return their paths."""
    directory = Path(target) if target else ICON_DIR
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, (size, padding) in SIZES.items():
        path = directory / name
        draw_icon(size, padding).save(path, format="PNG")
        written.append(path)
    return written


def main() -> int:
    for path in make_icons():
        print("Wrote %s" % path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
