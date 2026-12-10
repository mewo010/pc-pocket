"""Screen capture with mss, JPEG encoding with Pillow, cursor overlay."""

from __future__ import annotations

import io

from . import inputs


class ScreenCapturer:
    """Grabs the primary monitor.

    mss keeps one handle per thread, so always call this from one worker thread.
    """

    def __init__(self) -> None:
        self._sct = None

    def _ensure(self):
        if self._sct is None:
            import mss

            self._sct = mss.mss()
        return self._sct

    def monitor(self) -> dict:
        sct = self._ensure()
        monitors = sct.monitors
        return monitors[1] if len(monitors) > 1 else monitors[0]

    def capture_jpeg(self, quality: int = 65, scale: float = 1.0) -> bytes:
        from PIL import Image, ImageDraw

        sct = self._ensure()
        monitor = self.monitor()
        shot = sct.grab(monitor)
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

        # Draw the PC cursor where the mouse really is, so the phone can aim it.
        position = inputs.cursor_xy()
        if position:
            x = position[0] - monitor["left"]
            y = position[1] - monitor["top"]
            if 0 <= x < image.width and 0 <= y < image.height:
                draw = ImageDraw.Draw(image)
                radius = max(4, image.width // 160)
                draw.ellipse(
                    [x - radius, y - radius, x + radius, y + radius],
                    outline=(255, 255, 255),
                    width=2,
                )
                draw.ellipse([x - 1, y - 1, x + 1, y + 1], fill=(255, 80, 80))

        scale = max(0.2, min(1.0, float(scale)))
        if scale < 0.99:
            image = image.resize(
                (max(1, int(image.width * scale)), max(1, int(image.height * scale))),
                Image.BILINEAR,
            )

        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=int(quality))
        return buffer.getvalue()
