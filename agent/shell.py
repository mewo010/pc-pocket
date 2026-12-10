"""Open URLs, .lnk shortcuts and .exe files on the PC."""

from __future__ import annotations

import os
import subprocess
import webbrowser
from pathlib import Path


def open_url(url: str) -> None:
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError("Only http:// and https:// URLs can be opened")
    webbrowser.open(url)


def launch_target(target: str, args: list | None = None) -> None:
    """Open a URL in the default browser, or start a program or shortcut."""
    target = (target or "").strip()
    if not target:
        raise ValueError("Empty target")
    args = [str(a) for a in (args or [])]
    lower = target.lower()

    if lower.startswith(("http://", "https://")):
        open_url(target)
        return

    path = Path(target)
    if lower.endswith(".lnk"):
        if not path.exists():
            raise FileNotFoundError(target)
        # startfile reads the shortcut target and arguments for us.
        if not hasattr(os, "startfile"):
            raise RuntimeError("Shortcuts can only be opened on Windows")
        os.startfile(str(path))
        return

    if not path.exists():
        raise FileNotFoundError(target)
    workdir = path.parent if path.parent.is_dir() else None
    subprocess.Popen([str(path), *args], cwd=str(workdir) if workdir else None)
