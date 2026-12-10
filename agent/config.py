"""Configuration, bearer token, bind addresses and user settings for PC Pocket."""

from __future__ import annotations

import ipaddress
import json
import os
import secrets
import socket
import threading
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "PC Pocket"
VERSION = "1.1.0"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PORT = 8765

BIND_MODES = ("tailscale", "lan", "both")
REFUSED_HOSTS = {"0.0.0.0", "::", "::0", "*", ""}
TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")
LOOPBACK = {"127.0.0.1", "localhost"}

DEFAULT_SETTINGS = {
    "quality": 65,          # JPEG quality, 30..90
    "scale": 1.0,           # 0.25..1.0 of the monitor size
    "control_blocked": False,  # "Stop control" switch
    "allow_screen_lock": False,
    "allow_sleep": False,
    "allow_restart": False,
}


def default_data_dir() -> Path:
    env = os.environ.get("PC_POCKET_DATA")
    return Path(env) if env else PROJECT_ROOT / "data"


def ensure_token(data_dir: Path) -> str:
    """Use PC_POCKET_TOKEN, else data/token.txt, else make a new token."""
    env = os.environ.get("PC_POCKET_TOKEN", "").strip()
    if env:
        return env
    path = Path(data_dir) / "token.txt"
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = secrets.token_urlsafe(24)
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    path.write_text(token + "\n", encoding="utf-8")
    return token


def check_bind_host(host: str) -> str:
    """Return the host, or refuse it when it is open to everything."""
    host = (host or "").strip()
    if host in REFUSED_HOSTS:
        raise ValueError(
            "Refusing to bind to %r. Use the LAN address, the Tailscale address "
            "or 127.0.0.1." % host
        )
    return host


def load_file_config(data_dir: Path) -> dict:
    """Optional data/config.json written by install.ps1 (bind, port, host)."""
    path = Path(data_dir) / "config.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _is_tailscale(address: str) -> bool:
    try:
        return ipaddress.ip_address(address) in TAILSCALE_NET
    except ValueError:
        return False


def tailscale_address() -> str | None:
    """Find a 100.64.0.0/10 address on this PC, if there is one."""
    try:
        import psutil
    except Exception:
        return None
    try:
        for addrs in psutil.net_if_addrs().values():
            for addr in addrs:
                if addr.family == socket.AF_INET and _is_tailscale(addr.address):
                    return addr.address
    except Exception:
        return None
    return None


def lan_address() -> str | None:
    """IPv4 address of the interface with the default route (the home Wi-Fi/LAN)."""
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # A UDP connect sends no packet; it only asks Windows for a route.
            probe.connect(("1.1.1.1", 80))
            address = probe.getsockname()[0]
        finally:
            probe.close()
        if address and address not in LOOPBACK and address != "0.0.0.0":
            return address
    except OSError:
        pass

    # Fallback: first normal IPv4 address on an interface.
    try:
        import psutil

        for addrs in psutil.net_if_addrs().values():
            for addr in addrs:
                if addr.family != socket.AF_INET:
                    continue
                try:
                    ip = ipaddress.ip_address(addr.address)
                except ValueError:
                    continue
                if ip.is_loopback or ip.is_link_local or ip in TAILSCALE_NET:
                    continue
                return addr.address
    except Exception:
        return None
    return None


@dataclass
class Config:
    bind: str = "tailscale"
    host: str = ""          # explicit address; overrides bind (tests, one-off runs)
    port: int = DEFAULT_PORT
    token: str = ""
    name: str = ""
    data_dir: Path = field(default_factory=default_data_dir)

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if not self.token:
            self.token = ensure_token(self.data_dir)
        self.bind = (self.bind or "tailscale").strip().lower()
        if self.bind not in BIND_MODES:
            raise ValueError("bind must be one of: %s" % ", ".join(BIND_MODES))
        if self.host:
            self.host = check_bind_host(self.host)
        if not self.name:
            self.name = socket.gethostname()

    @classmethod
    def from_env(cls) -> "Config":
        data_dir = default_data_dir()
        file_config = load_file_config(data_dir)
        port_text = str(
            os.environ.get("PC_POCKET_PORT")
            or file_config.get("port")
            or DEFAULT_PORT
        )
        try:
            port = int(port_text)
        except ValueError:
            port = DEFAULT_PORT
        bind = os.environ.get("PC_POCKET_BIND") or str(file_config.get("bind") or "tailscale")
        host = os.environ.get("PC_POCKET_HOST") or str(file_config.get("host") or "")
        name = os.environ.get("PC_POCKET_NAME") or str(file_config.get("name") or "")
        return cls(
            bind=bind,
            host=host,
            port=port,
            token=os.environ.get("PC_POCKET_TOKEN", "").strip(),
            name=name,
            data_dir=data_dir,
        )

    def bind_addresses(self) -> list[str]:
        """Every address the server listens on. Loopback is always included."""
        addresses: list[str] = []
        if self.host:
            addresses.append(self.host)
        else:
            if self.bind in ("lan", "both"):
                lan = lan_address()
                if lan:
                    addresses.append(lan)
            if self.bind in ("tailscale", "both"):
                tailscale = tailscale_address()
                if tailscale:
                    addresses.append(tailscale)
        if not addresses:
            addresses.append("127.0.0.1")

        result: list[str] = []
        for address in addresses + ["127.0.0.1"]:
            address = check_bind_host(address)
            if address not in result:
                result.append(address)
        return result

    def advertise_addresses(self) -> list[str]:
        """Addresses to put in the mDNS record. A phone cannot use loopback."""
        return [a for a in self.bind_addresses() if a not in LOOPBACK] or ["127.0.0.1"]

    @property
    def lan_url(self) -> str:
        address = lan_address()
        if not address:
            address = self.host if self.host and self.host not in LOOPBACK else "127.0.0.1"
        return "http://%s:%d" % (address, self.port)

    @property
    def lan_url_with_token(self) -> str:
        return "%s/?token=%s" % (self.lan_url, self.token)

    @property
    def tailscale_url(self) -> str | None:
        address = tailscale_address()
        return "http://%s:%d" % (address, self.port) if address else None

    @property
    def base_url(self) -> str:
        return self.tailscale_url or self.lan_url

    @property
    def url_with_token(self) -> str:
        return "%s/?token=%s" % (self.base_url, self.token)


class Settings:
    """User settings kept in data/settings.json. Power flags can be edited there."""

    def __init__(self, data_dir: Path) -> None:
        self.path = Path(data_dir) / "settings.json"
        self._lock = threading.Lock()
        self._data = dict(DEFAULT_SETTINGS)
        self._load()
        self._save()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(stored, dict):
            return
        for key, default in DEFAULT_SETTINGS.items():
            if key in stored and isinstance(stored[key], type(default)):
                self._data[key] = stored[key]
        self._data["quality"] = max(30, min(90, int(self._data["quality"])))
        self._data["scale"] = max(0.25, min(1.0, float(self._data["scale"])))

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def get(self) -> dict:
        with self._lock:
            return dict(self._data)

    def screen(self) -> dict:
        with self._lock:
            return {"quality": self._data["quality"], "scale": self._data["scale"]}

    def update(self, changes: dict) -> dict:
        with self._lock:
            if "quality" in changes:
                self._data["quality"] = max(30, min(90, int(changes["quality"])))
            if "scale" in changes:
                self._data["scale"] = max(0.25, min(1.0, float(changes["scale"])))
            for flag in ("control_blocked", "allow_screen_lock", "allow_sleep", "allow_restart"):
                if flag in changes:
                    self._data[flag] = bool(changes[flag])
            self._save()
            return dict(self._data)
