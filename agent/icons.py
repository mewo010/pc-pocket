"""Extract a PNG icon for an .exe with the Windows shell, and cache it."""

from __future__ import annotations

import ctypes
import hashlib
import sys
from io import BytesIO
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
ICON_SIZE = 32


def _extract(exe: str) -> bytes | None:
    import win32gui
    import win32ui
    from PIL import Image

    large, _small = win32gui.ExtractIconEx(exe, 0)
    if not large:
        return None
    hicon = large[0]
    screen_dc = win32gui.GetDC(0)
    source_dc = win32ui.CreateDCFromHandle(screen_dc)
    memory_dc = source_dc.CreateCompatibleDC()
    bitmap = win32ui.CreateBitmap()
    bitmap.CreateCompatibleBitmap(source_dc, ICON_SIZE, ICON_SIZE)
    memory_dc.SelectObject(bitmap)
    try:
        # DI_NORMAL draws the icon mask and the colours.
        ctypes.windll.user32.DrawIconEx(
            memory_dc.GetSafeHdc(), 0, 0, hicon, ICON_SIZE, ICON_SIZE, 0, None, 0x0003
        )
        bits = bitmap.GetBitmapBits(True)
        image = Image.frombuffer("RGBA", (ICON_SIZE, ICON_SIZE), bits, "raw", "BGRA", 0, 1)

        # Some icons come out fully transparent; use the dark background as a mask.
        if image.getchannel("A").getextrema() == (0, 0):
            rgb = image.convert("RGB")
            alpha = rgb.convert("L").point(lambda value: 0 if value < 12 else 255)
            rgb.putalpha(alpha)
            image = rgb

        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()
    finally:
        win32gui.DeleteObject(bitmap.GetHandle())
        memory_dc.DeleteDC()
        source_dc.DeleteDC()
        win32gui.ReleaseDC(0, screen_dc)
        for handle in large:
            win32gui.DestroyIcon(handle)


def icon_png(exe: str, cache_dir: Path) -> bytes | None:
    """Return PNG bytes for the app icon, or None when it cannot be read."""
    if not IS_WINDOWS or not exe:
        return None
    path = Path(exe)
    if not path.exists() or path.suffix.lower() not in {".exe", ".dll", ".ico"}:
        return None

    cache = Path(cache_dir) / (hashlib.sha1(str(path).lower().encode()).hexdigest() + ".png")
    try:
        if cache.exists():
            return cache.read_bytes()
        data = _extract(str(path))
        if not data:
            return None
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(data)
        return data
    except Exception:
        return None
