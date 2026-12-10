"""Lock, sleep and restart. Each one is gated by a settings flag."""

from __future__ import annotations

import ctypes
import subprocess
import sys

IS_WINDOWS = sys.platform == "win32"


def lock_screen() -> None:
    if not IS_WINDOWS:
        raise RuntimeError("Screen lock needs Windows")
    if not ctypes.windll.user32.LockWorkStation():
        raise RuntimeError("Windows refused the lock request")


def sleep() -> None:
    if not IS_WINDOWS:
        raise RuntimeError("Sleep needs Windows")
    # The second argument (hibernate) stays 0, so this suspends and not hibernates.
    subprocess.run(
        ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def restart() -> None:
    if not IS_WINDOWS:
        raise RuntimeError("Restart needs Windows")
    subprocess.run(
        ["shutdown", "/r", "/t", "0"],
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


ACTIONS = {"lock": lock_screen, "sleep": sleep, "restart": restart}
FLAGS = {"lock": "allow_screen_lock", "sleep": "allow_sleep", "restart": "allow_restart"}


def perform(action: str) -> None:
    if action not in ACTIONS:
        raise ValueError("Unknown power action: %s" % action)
    ACTIONS[action]()
