"""Logging for PC Pocket: a rotating file in logs/, and stderr when there is one.

The agent starts from a scheduled task with pythonw.exe, which has no console.
Without a file the reason for a failed start is lost.
"""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_FILE = LOG_DIR / "pc-pocket.log"
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 3


def log_file_path() -> Path:
    return LOG_FILE


def setup_logging(path: Path | str | None = None, level: int = logging.INFO) -> Path:
    """Add one rotating file handler and, if a console exists, one stream handler."""
    target = Path(path) if path else LOG_FILE
    target.parent.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(level)

    has_file = any(isinstance(handler, RotatingFileHandler) for handler in root.handlers)
    if not has_file:
        file_handler = RotatingFileHandler(
            target, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
        )
        file_handler.setFormatter(logging.Formatter(FORMAT))
        root.addHandler(file_handler)

    # pythonw.exe sets sys.stderr to None; a stream handler would then fail.
    has_stream = any(type(handler) is logging.StreamHandler for handler in root.handlers)
    if sys.stderr is not None and not has_stream:
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(logging.Formatter(FORMAT))
        root.addHandler(stream_handler)

    return target
