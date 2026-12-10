"""QR code of the phone URL: in a small Tk window and as text in the console."""

from __future__ import annotations

import logging

from .config import Config

log = logging.getLogger("pc-pocket")


def qr_image(text: str, box_size: int = 6, border: int = 2):
    import qrcode

    code = qrcode.QRCode(box_size=box_size, border=border)
    code.add_data(text)
    code.make(fit=True)
    return code.make_image(fill_color="black", back_color="white").get_image()


def print_qr_text(text: str) -> None:
    """Draw the QR code in the console with block characters."""
    import qrcode

    code = qrcode.QRCode(border=1)
    code.add_data(text)
    code.make(fit=True)
    code.print_ascii(invert=True)


def show_qr_window(config: Config) -> None:
    """Small always-on-top window with the LAN URL and token.

    Tk runs in its own thread, because the tray owns the main thread.
    """
    import tkinter as tk

    from PIL import ImageTk

    url = config.lan_url_with_token
    root = tk.Tk()
    root.title("PC Pocket - scan to open")
    root.configure(bg="#111a2b")
    root.attributes("-topmost", True)

    photo = ImageTk.PhotoImage(qr_image(url))
    root.qr_photo = photo  # keep a reference or Tk drops the image

    tk.Label(root, image=photo, bg="#111a2b").pack(padx=16, pady=(16, 8))
    tk.Label(
        root,
        text="Scan this with the phone camera",
        fg="#e7eefc",
        bg="#111a2b",
        font=("Segoe UI", 11, "bold"),
    ).pack()
    tk.Label(
        root, text=url, fg="#8ea3c2", bg="#111a2b", wraplength=320, justify="center"
    ).pack(padx=16, pady=(6, 2))
    tk.Label(
        root, text="Token: " + config.token, fg="#8ea3c2", bg="#111a2b", wraplength=320
    ).pack(padx=16, pady=(0, 10))
    tk.Button(root, text="Close", command=root.destroy).pack(pady=(0, 16))

    root.mainloop()
