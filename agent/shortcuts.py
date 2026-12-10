"""Named shortcuts and favourite sites, stored as JSON lists the user can edit."""

from __future__ import annotations

import json
import secrets
import threading
from pathlib import Path

DEFAULT_SHORTCUTS = [
    {"id": "files", "name": "Files", "target": "explorer.exe", "args": []},
    {"id": "notepad", "name": "Notepad", "target": "notepad.exe", "args": []},
    {"id": "terminal", "name": "Terminal", "target": "wt.exe", "args": []},
    {"id": "github", "name": "GitHub", "target": "https://github.com", "args": []},
]

DEFAULT_SITES = [
    {"id": "youtube", "name": "YouTube", "url": "https://www.youtube.com"},
    {"id": "gmail", "name": "Gmail", "url": "https://mail.google.com"},
    {"id": "github", "name": "GitHub", "url": "https://github.com"},
]


class JsonStore:
    """A tiny JSON list with ids. One process only, protected by a lock."""

    def __init__(self, path: Path, defaults: list[dict]) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        if not self.path.exists():
            self._write([dict(item) for item in defaults])

    def _read(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return [item for item in data if isinstance(item, dict) and item.get("id")]

    def _write(self, items: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def all(self) -> list[dict]:
        with self._lock:
            return self._read()

    def get(self, item_id: str) -> dict | None:
        with self._lock:
            for item in self._read():
                if item["id"] == item_id:
                    return item
        return None

    def add(self, record: dict) -> dict:
        record = dict(record)
        record["id"] = secrets.token_hex(4)
        with self._lock:
            items = self._read()
            items.append(record)
            self._write(items)
        return record

    def update(self, item_id: str, changes: dict) -> dict | None:
        with self._lock:
            items = self._read()
            for item in items:
                if item["id"] == item_id:
                    item.update({k: v for k, v in changes.items() if k != "id"})
                    self._write(items)
                    return item
        return None

    def delete(self, item_id: str) -> bool:
        with self._lock:
            items = self._read()
            keep = [item for item in items if item["id"] != item_id]
            if len(keep) == len(items):
                return False
            self._write(keep)
            return True
