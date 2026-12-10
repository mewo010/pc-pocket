"""System tray icon and its menu: Open, Copy address, Copy token, Restart, Quit."""

from __future__ import annotations

import ctypes
import logging
import os
import threading
import webbrowser
from typing import Callable

from .config import Config, Settings

log = logging.getLogger("pc-pocket")


def copy_text(text: str) -> None:
    """Put text on the Windows clipboard."""
    if os.name != "nt":
        log.info("Clipboard is Windows-only; text: %s", text)
        return
    kernel32 = ctypes.windll.kernel32
    user32 = ctypes.windll.user32
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]

    if not user32.OpenClipboard(None):
        return
    try:
        user32.EmptyClipboard()
        size = (len(text) + 1) * ctypes.sizeof(ctypes.c_wchar)
        handle = kernel32.GlobalAlloc(0x0002, size)  # GMEM_MOVEABLE
        if not handle:
            return
        pointer = kernel32.GlobalLock(handle)
        ctypes.memmove(pointer, ctypes.create_unicode_buffer(text), size)
        kernel32.GlobalUnlock(handle)
        user32.SetClipboardData(13, handle)  # CF_UNICODETEXT
    finally:
        user32.CloseClipboard()


def _icon_image():
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (64, 64), (11, 18, 32, 255))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([6, 12, 58, 46], radius=6, outline=(90, 200, 250, 255), width=3)
    draw.rectangle([25, 50, 39, 54], fill=(90, 200, 250, 255))
    draw.ellipse([29, 27, 35, 33], fill=(255, 255, 255, 255))
    return image


def run_tray(
    config: Config,
    settings: Settings,
    on_quit: Callable[[], None],
    on_restart: Callable[[], None],
) -> None:
    """Show the tray icon. Blocks until the user picks Quit or Restart."""
    import pystray

    def open_browser(icon, item) -> None:
        webbrowser.open(config.url_with_token)

    def copy_address(icon, item) -> None:
        copy_text(config.url_with_token)

    def copy_token(icon, item) -> None:
        copy_text(config.token)

    def show_qr(icon, item) -> None:
        # Tk needs its own thread; the tray icon owns the main thread.
        from .qr import show_qr_window

        threading.Thread(
            target=show_qr_window, args=(config,), name="pc-pocket-qr", daemon=True
        ).start()

    def open_log(icon, item) -> None:
        from .logs import log_file_path

        path = log_file_path()
        if not path.exists():
            copy_text("No log file yet: %s" % path)
            return
        if os.name == "nt":
            os.startfile(str(path))  # noqa: S606 - opens the default editor
        else:
            webbrowser.open(path.as_uri())

    def restart(icon, item) -> None:
        icon.stop()
        on_restart()

    def quit_app(icon, item) -> None:
        icon.stop()
        on_quit()

    menu = pystray.Menu(
        pystray.MenuItem("Open in browser", open_browser, default=True),
        pystray.MenuItem("Copy address", copy_address),
        pystray.MenuItem("Copy token", copy_token),
        pystray.MenuItem("Show QR code", show_qr),
        pystray.MenuItem("Open log", open_log),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Restart", restart),
        pystray.MenuItem("Quit", quit_app),
    )
    tooltip = "PC Pocket - %s\n%s" % (config.name, config.base_url)
    icon = pystray.Icon("pc-pocket", _icon_image(), tooltip, menu)
    log.info("Tray icon ready. URL: %s", config.url_with_token)
    icon.run()
