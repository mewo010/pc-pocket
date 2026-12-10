"""List installed apps from the Start Menu and the uninstall registry, then open them."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from . import shell

IS_WINDOWS = sys.platform == "win32"
CACHE_MAX_AGE = 6 * 60 * 60  # rebuild the list every six hours at most
MAX_APPS = 500

SKIP_NAME = re.compile(
    r"\b(uninstall|readme|help|documentation|licen[cs]e|release notes|website|"
    r"update|repair)\b",
    re.IGNORECASE,
)
SKIP_REGISTRY = re.compile(
    r"^(update for |security update|hotfix|kb\d+|microsoft visual c\+\+|"
    r"microsoft \.net|windows sdk)",
    re.IGNORECASE,
)

_lock = threading.Lock()
_shell_link = None


def _make_id(name: str, target: str) -> str:
    return hashlib.sha1(("%s|%s" % (name, target)).encode("utf-8", "replace")).hexdigest()[:12]


def start_menu_dirs() -> list[Path]:
    dirs = []
    for env_name in ("ProgramData", "APPDATA"):
        base = os.environ.get(env_name)
        if not base:
            continue
        path = Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        if path.is_dir():
            dirs.append(path)
    return dirs


def _wscript_shell():
    """One COM shell object for all shortcut lookups (Dispatch is slow)."""
    global _shell_link
    if _shell_link is None:
        import win32com.client

        _shell_link = win32com.client.Dispatch("WScript.Shell")
    return _shell_link


def resolve_lnk(path: Path) -> tuple[str, list[str]]:
    """Read target and arguments from a .lnk. Returns ('', []) if that is not possible."""
    if not IS_WINDOWS:
        return "", []
    try:
        shortcut = _wscript_shell().CreateShortcut(str(path))
        target = (shortcut.TargetPath or "").strip()
        args_text = (shortcut.Arguments or "").strip()
        return target, args_text.split() if args_text else []
    except Exception:
        return "", []


def scan_start_menu() -> list[dict]:
    found: list[dict] = []
    seen: set[str] = set()
    for base in start_menu_dirs():
        try:
            links = sorted(base.rglob("*.lnk"))
        except OSError:
            continue
        for link in links:
            name = link.stem.strip()
            if not name or SKIP_NAME.search(name) or name.casefold() in seen:
                continue
            seen.add(name.casefold())
            target, args = resolve_lnk(link)
            found.append(
                {
                    "name": name,
                    "target": str(link),
                    "args": args,
                    "exe": target,
                    "source": "start menu",
                }
            )
    return found


def _clean_icon_path(value: str) -> str:
    value = (value or "").strip().strip('"')
    if "," in value:
        value = value.rsplit(",", 1)[0].strip().strip('"')
    return value


def _first_exe(folder: str) -> str:
    try:
        files = sorted(Path(folder).glob("*.exe"))
    except OSError:
        return ""
    for file in files:
        if not SKIP_NAME.search(file.stem):
            return str(file)
    return ""


def scan_registry() -> list[dict]:
    if not IS_WINDOWS:
        return []
    import winreg

    roots = [
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
        (winreg.HKEY_CURRENT_USER, 0),
    ]
    subkey = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    found: list[dict] = []
    seen: set[str] = set()

    for root, flags in roots:
        try:
            parent = winreg.OpenKey(root, subkey, 0, winreg.KEY_READ | flags)
        except OSError:
            continue
        with parent:
            try:
                count = winreg.QueryInfoKey(parent)[0]
            except OSError:
                continue
            for index in range(count):
                try:
                    name_key = winreg.EnumKey(parent, index)
                except OSError:
                    continue
                try:
                    with winreg.OpenKey(parent, name_key) as entry:
                        values = {}
                        for value_name in (
                            "DisplayName",
                            "DisplayIcon",
                            "InstallLocation",
                            "SystemComponent",
                        ):
                            try:
                                values[value_name] = winreg.QueryValueEx(entry, value_name)[0]
                            except OSError:
                                values[value_name] = None
                except OSError:
                    continue

                name = (values.get("DisplayName") or "").strip()
                if not name or SKIP_REGISTRY.search(name):
                    continue
                if str(values.get("SystemComponent") or "0") == "1":
                    continue
                if name.casefold() in seen:
                    continue

                icon = _clean_icon_path(str(values.get("DisplayIcon") or ""))
                exe = icon if icon.lower().endswith(".exe") else ""
                if not exe:
                    folder = str(values.get("InstallLocation") or "")
                    if folder and Path(folder).is_dir():
                        exe = _first_exe(folder)
                if not exe or not Path(exe).exists():
                    continue

                seen.add(name.casefold())
                found.append(
                    {
                        "name": name,
                        "target": exe,
                        "args": [],
                        "exe": exe,
                        "source": "registry",
                    }
                )
    return found


def _build() -> list[dict]:
    apps: dict[str, dict] = {}
    for entry in scan_start_menu() + scan_registry():
        if len(apps) >= MAX_APPS:
            break
        name = entry["name"].strip()
        app_id = _make_id(name, entry["target"])
        entry["id"] = app_id
        entry["name"] = name
        entry["exe"] = (entry.get("exe") or "").strip()
        apps.setdefault(name.casefold(), entry)
    return sorted(apps.values(), key=lambda item: item["name"].casefold())


def _cache_path(data_dir: Path) -> Path:
    return Path(data_dir) / "apps_cache.json"


def list_apps(data_dir: Path, force: bool = False) -> list[dict]:
    """Cached app list. Scanning the registry and Start Menu is slow, so cache it."""
    path = _cache_path(data_dir)
    with _lock:
        cached: list[dict] | None = None
        if path.exists() and not force:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(payload, dict) and time.time() - float(payload.get("built", 0)) < CACHE_MAX_AGE:
                    cached = payload.get("apps") or []
            except (OSError, ValueError, TypeError):
                cached = None
        if cached is not None:
            return cached

        built = _build()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps({"built": time.time(), "apps": built}, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass
        return built


def open_app(data_dir: Path, app_id: str) -> dict:
    for app in list_apps(data_dir):
        if app["id"] == app_id:
            shell.launch_target(app["target"], app.get("args") or [])
            return app
    raise KeyError(app_id)


def running_exes() -> set[str]:
    """Lower-case process file names that are running now."""
    try:
        import psutil

        names = set()
        for process in psutil.process_iter(["name"]):
            name = (process.info.get("name") or "").casefold()
            if name:
                names.add(name)
        return names
    except Exception:
        return set()


def mark_running(apps: list[dict]) -> list[dict]:
    running = running_exes()
    result = []
    for app in apps:
        exe_name = Path(app.get("exe") or "").name.casefold()
        result.append(
            {
                "id": app["id"],
                "name": app["name"],
                "exe": app.get("exe") or "",
                "source": app.get("source", ""),
                "running": bool(exe_name and exe_name in running),
            }
        )
    return result
