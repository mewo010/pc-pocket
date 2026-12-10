"""Mouse and keyboard injection.

pydirectinput sends DirectInput events, so it works in normal apps and in games.
Windows-only: every function raises RuntimeError on other systems.
"""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes

IS_WINDOWS = sys.platform == "win32"

# Only these names may be sent from the phone. A combo is these names joined by "+".
MODIFIERS = {"ctrl", "alt", "shift", "win"}
NAMED_KEYS = {
    "enter", "esc", "escape", "backspace", "tab", "space", "delete", "insert",
    "home", "end", "pageup", "pagedown", "up", "down", "left", "right",
    "printscreen",
}
NAMED_KEYS |= {"f%d" % i for i in range(1, 13)}
NAMED_KEYS |= set("abcdefghijklmnopqrstuvwxyz0123456789")


def _pdi():
    if not IS_WINDOWS:
        raise RuntimeError("Mouse and keyboard control needs Windows")
    import pydirectinput

    pydirectinput.PAUSE = 0
    pydirectinput.FAILSAFE = False
    return pydirectinput


def cursor_xy() -> tuple[int, int] | None:
    """Current cursor position in screen pixels."""
    if not IS_WINDOWS:
        return None
    try:
        point = wintypes.POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(point)):
            return int(point.x), int(point.y)
    except Exception:
        return None
    return None


def move_rel(dx: int, dy: int) -> None:
    pdi = _pdi()
    pdi.moveRel(int(dx), int(dy))


def click(button: str = "left", double: bool = False) -> None:
    if button not in {"left", "right", "middle"}:
        raise ValueError("button must be left, right or middle")
    pdi = _pdi()
    pdi.click(button=button, clicks=2 if double else 1)


def scroll(dy: int) -> None:
    """Positive dy scrolls up, like a mouse wheel.

    pydirectinput 1.0.4 has no scroll function, so send the wheel event here.
    """
    _pdi()  # checks that we are on Windows
    steps = max(-15, min(15, int(dy)))
    ctypes.windll.user32.mouse_event(0x0800, 0, 0, steps * 120, 0)  # MOUSEEVENTF_WHEEL


def parse_combo(combo: str) -> list[str]:
    """Validate 'ctrl+alt+delete'-style text and return the key names."""
    parts = [p.strip().lower() for p in (combo or "").split("+") if p.strip()]
    if not parts or len(parts) > 4:
        raise ValueError("Bad key combo")
    for part in parts:
        if part not in MODIFIERS and part not in NAMED_KEYS:
            raise ValueError("Key not allowed: %s" % part)
    if any(p in MODIFIERS for p in parts) and parts[-1] in MODIFIERS:
        raise ValueError("A combo must end with a normal key")
    return parts


def press_combo(combo: str) -> None:
    """Press modifiers, then the key, then release in reverse order."""
    parts = parse_combo(combo)
    pdi = _pdi()
    held: list[str] = []
    try:
        for part in parts[:-1]:
            pdi.keyDown(part)
            held.append(part)
            time.sleep(0.02)
        pdi.keyDown(parts[-1])
        time.sleep(0.02)
        pdi.keyUp(parts[-1])
    finally:
        for part in reversed(held):
            pdi.keyUp(part)


# --- Unicode text -----------------------------------------------------------
# pydirectinput.write covers plain ASCII only. For other characters we send
# WM_CHAR-style unicode key events, which also work for emoji and CJK text.

KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1

if IS_WINDOWS:

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", ctypes.c_ulong),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("u", _INPUTUNION)]


def _send_unicode_char(char: str) -> None:
    user32 = ctypes.windll.user32
    units = char.encode("utf-16-le")
    for i in range(0, len(units), 2):
        code = int.from_bytes(units[i:i + 2], "little")
        for flags in (KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP):
            event = _INPUT(
                type=INPUT_KEYBOARD,
                u=_INPUTUNION(
                    ki=_KEYBDINPUT(wVk=0, wScan=code, dwFlags=flags, time=0, dwExtraInfo=0)
                ),
            )
            user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_INPUT))
        time.sleep(0.002)


def type_text(text: str) -> None:
    """Type text exactly as given, including capitals, symbols and emoji.

    pydirectinput.write() cannot send capitals or shifted characters, so every
    character goes through a unicode key event instead.
    """
    if not text:
        return
    if not IS_WINDOWS:
        raise RuntimeError("Typing needs Windows")
    for char in text:
        if char == "\n":
            press_combo("enter")
        elif char == "\t":
            press_combo("tab")
        else:
            _send_unicode_char(char)
