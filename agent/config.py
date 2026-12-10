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
ANY_ADDRESS = "0.0.0.0"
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
    """Return the host to bind. Any address is allowed now.

    The bearer token and the Windows firewall rules guard the port, not the
    bind address. Binding 0.0.0.0 keeps the LAN socket open when the address
    of the adapter changes or the address guess was wrong.
    """
    return (host or "").strip()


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


def _usable_lan_ip(address: str) -> bool:
    """True for a normal IPv4 address: not loopback and not 169.254.x.x."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.version == 4 and not (ip.is_loopback or ip.is_link_local)


def _interface_name(address: str) -> str:
    """Name of the adapter that owns the address, for the log."""
    try:
        import psutil

        for name, addrs in psutil.net_if_addrs().items():
            for addr in addrs:
                if addr.family == socket.AF_INET and addr.address == address:
                    return name
    except Exception:
        return ""
    return ""


def lan_address_info() -> tuple[str | None, str]:
    """The address the phone should use, and its interface name.

    First choice: the address on the interface with the default route, which is
    the one the router gives out (the home Wi-Fi or the Ethernet cable). Second:
    the first IPv4 address that is up, not loopback and not 169.254.x.x.
    """
    address = ""
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # A UDP connect sends no packet; it only asks Windows for a route.
            probe.connect(("1.1.1.1", 80))
            address = probe.getsockname()[0]
        finally:
            probe.close()
    except OSError:
        address = ""
    if address and _usable_lan_ip(address):
        return address, _interface_name(address)

    try:
        import psutil

        stats = psutil.net_if_stats()
        for name, addrs in psutil.net_if_addrs().items():
            info = stats.get(name)
            if info is not None and not info.isup:
                continue
            for addr in addrs:
                if addr.family == socket.AF_INET and _usable_lan_ip(addr.address):
                    return addr.address, name
    except Exception:
        return None, ""
    return None, ""


def lan_address() -> str | None:
    """IPv4 address of the interface with the default route (the home Wi-Fi/LAN)."""
    return lan_address_info()[0]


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
        """Every host the servers listen on. 0.0.0.0 means every interface."""
        if self.host:
            addresses = [self.host]
        elif self.bind == "tailscale":
            addresses = [tailscale_address() or "127.0.0.1"]
        else:
            # lan and both: bind every interface, so a new DHCP lease or a
            # changed adapter cannot leave the LAN socket closed.
            addresses = [ANY_ADDRESS]

        # 0.0.0.0 includes loopback, so 127.0.0.1 is only added when it is not
        # there already: two listeners on the same port cannot share it.
        if ANY_ADDRESS not in addresses and "127.0.0.1" not in addresses:
            addresses.append("127.0.0.1")

        result: list[str] = []
        for address in addresses:
            address = check_bind_host(address)
            if address and address not in result:
                result.append(address)
        return result

    def advertise_addresses(self) -> list[str]:
        """Addresses to put in the mDNS record. A phone cannot use 0.0.0.0."""
        usable = [
            address
            for address in self.bind_addresses()
            if address != ANY_ADDRESS and address not in LOOPBACK
        ]
        if usable:
            return usable
        lan = lan_address()
        return [lan] if lan else ["127.0.0.1"]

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
