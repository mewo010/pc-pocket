"""Headless smoke test for PC Pocket.

Runs on Linux without a display. Windows-only parts (screen capture, mouse and
keyboard injection, the tray icon, Start Menu and registry scanning) are not
exercised: the agent imports them lazily, so the API and the page still run.
"""

from __future__ import annotations

import json
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.api import create_app  # noqa: E402
from agent.config import Config, lan_address  # noqa: E402
from agent.discovery import Advertiser  # noqa: E402
from agent.main import make_server  # noqa: E402
from agent.selfcheck import lan_self_check  # noqa: E402

TOKEN = "test-token-123"
AUTH = {"Authorization": "Bearer " + TOKEN}


@pytest.fixture(scope="session", autouse=True)
def icons():
    """The PNG icons are drawn on install, not stored in the repository."""
    from agent.make_icons import make_icons

    make_icons()


@pytest.fixture()
def client(tmp_path):
    config = Config(
        host="127.0.0.1",
        port=8765,
        token=TOKEN,
        name="TestPC",
        data_dir=tmp_path,
    )
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client


def test_page_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    body = response.text
    assert "PC Pocket" in body
    assert "/static/app.js" in body
    assert "manifest.webmanifest" in body


def test_pwa_files_are_served(client):
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert "fullscreen" in manifest.text

    worker = client.get("/sw.js")
    assert worker.status_code == 200
    assert "pc-pocket-v1" in worker.text

    icon = client.get("/static/icons/icon-192.png")
    assert icon.status_code == 200
    assert icon.headers["content-type"] == "image/png"


def test_ping_needs_no_token(client):
    response = client.get("/api/ping")
    assert response.status_code == 200
    payload = response.json()
    assert payload["app"] == "pc-pocket"
    assert payload["name"] == "TestPC"
    assert payload["port"] == 8765


def test_token_is_required(client):
    assert client.get("/api/apps").status_code == 401
    assert client.get("/api/shortcuts").status_code == 401
    assert client.get("/api/info", headers={"Authorization": "Bearer wrong"}).status_code == 401
    # The query form exists for <img> icons and the websocket.
    assert client.get("/api/info?token=" + TOKEN).status_code == 200


def test_apps_return_json_list(client):
    response = client.get("/api/apps", headers=AUTH)
    assert response.status_code == 200
    payload = response.json()
    assert isinstance(payload["apps"], list)
    # No Start Menu and no registry on Linux, so the list is empty but valid.
    assert payload["apps"] == []

    refresh = client.get("/api/apps?refresh=1", headers=AUTH)
    assert refresh.status_code == 200
    assert isinstance(refresh.json()["apps"], list)


def test_unknown_app_and_icon_are_404(client):
    assert client.post("/api/apps/nope/open", headers=AUTH).status_code == 404
    assert client.get("/api/apps/nope/icon?token=" + TOKEN).status_code == 404


def test_shortcuts_crud(client):
    response = client.get("/api/shortcuts", headers=AUTH)
    assert response.status_code == 200
    shortcuts = response.json()["shortcuts"]
    assert shortcuts and all("id" in item and "name" in item for item in shortcuts)

    created = client.post(
        "/api/shortcuts",
        headers=AUTH,
        json={"name": "Calc", "target": "calc.exe", "args": []},
    )
    assert created.status_code == 200
    new_id = created.json()["id"]

    updated = client.put(
        "/api/shortcuts/" + new_id,
        headers=AUTH,
        json={"name": "Calculator", "target": "calc.exe"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Calculator"

    assert client.delete("/api/shortcuts/" + new_id, headers=AUTH).status_code == 200
    assert client.delete("/api/shortcuts/" + new_id, headers=AUTH).status_code == 404

    bad = client.post("/api/shortcuts", headers=AUTH, json={"name": "", "target": ""})
    assert bad.status_code == 400


def test_sites_crud(client):
    listed = client.get("/api/sites", headers=AUTH)
    assert listed.status_code == 200
    assert isinstance(listed.json()["sites"], list)

    created = client.post(
        "/api/sites", headers=AUTH, json={"name": "Example", "url": "example.com"}
    )
    assert created.status_code == 200
    assert created.json()["url"] == "https://example.com"

    assert client.delete("/api/sites/" + created.json()["id"], headers=AUTH).status_code == 200
    assert client.post("/api/sites", headers=AUTH, json={"name": "Bad", "url": "nope"}).status_code == 400


def test_stop_control_blocks_input(client):
    blocked = client.post("/api/control/stop", headers=AUTH, json={"blocked": True})
    assert blocked.status_code == 200
    assert blocked.json()["control_blocked"] is True

    move = client.post("/api/control/move", headers=AUTH, json={"dx": 10, "dy": 5})
    assert move.status_code == 423
    click = client.post("/api/control/click", headers=AUTH, json={"button": "left"})
    assert click.status_code == 423

    allowed = client.post("/api/control/stop", headers=AUTH, json={"blocked": False})
    assert allowed.json()["control_blocked"] is False

    # On Linux the injection library is not available: 501, not a crash.
    assert client.post("/api/control/move", headers=AUTH, json={"dx": 3, "dy": 3}).status_code == 501


def test_key_combo_validation(client):
    bad = client.post("/api/control/key", headers=AUTH, json={"combo": "ctrl+notakey"})
    assert bad.status_code == 400
    assert client.post("/api/control/key", headers=AUTH, json={"combo": "alt+tab"}).status_code == 501


def test_settings_clamp_and_power_flags(client):
    response = client.put(
        "/api/settings", headers=AUTH, json={"quality": 500, "scale": 0.1}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["quality"] == 90
    assert data["scale"] == 0.25
    assert data["allow_restart"] is False

    # Power actions are off by default.
    assert client.post("/api/power/restart", headers=AUTH).status_code == 403
    assert client.post("/api/power/explode", headers=AUTH).status_code == 404


def test_config_bind_modes(tmp_path):
    for mode in ("tailscale", "lan", "both"):
        config = Config(
            bind=mode,
            port=8765,
            token=TOKEN,
            name="TestPC",
            data_dir=tmp_path / mode,
        )
        addresses = config.bind_addresses()
        assert addresses, mode
        assert "127.0.0.1" in addresses or "0.0.0.0" in addresses
        assert "0.0.0.0" not in config.advertise_addresses()
        assert config.advertise_addresses()

    # lan and both bind every interface. 0.0.0.0 is allowed now: the token and
    # the firewall rule guard the port.
    for mode in ("lan", "both"):
        config = Config(bind=mode, port=8765, token=TOKEN, data_dir=tmp_path / mode)
        assert config.bind_addresses() == ["0.0.0.0"]

    assert Config(host="0.0.0.0", token=TOKEN, data_dir=tmp_path).bind_addresses() == ["0.0.0.0"]

    with pytest.raises(ValueError):
        Config(bind="everywhere", token=TOKEN, data_dir=tmp_path)

    lan_url = Config(bind="lan", port=8765, token=TOKEN, data_dir=tmp_path).lan_url
    assert lan_url.startswith("http://") and lan_url.endswith(":8765")


def test_advertiser_registers_and_stops():
    advertiser = Advertiser("TestPC", 8765, ["127.0.0.1"])
    assert advertiser.service_type == "_pcpocket._tcp.local."
    assert advertiser.instance_name == "TestPC._pcpocket._tcp.local."
    assert advertiser.properties == {"name": "TestPC", "version": "1.1.0", "port": "8765"}
    # The token must never be advertised.
    assert all("token" not in key.lower() for key in advertiser.properties)

    advertiser.start()   # a failure is logged, never raised
    advertiser.stop()    # must not raise, also when it never started
    advertiser.stop()
    assert advertiser.running is False


def test_screen_socket_rejects_bad_token(client):
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect("/ws/screen?token=wrong"):
            pass
    assert error.value.code == 4401


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture()
def live_server(tmp_path):
    """A real uvicorn server on every interface, as the LAN mode does."""
    port = free_port()
    config = Config(
        host="0.0.0.0", port=port, token=TOKEN, name="TestPC", data_dir=tmp_path / "live"
    )
    server = make_server("0.0.0.0", port, create_app(config))
    thread = threading.Thread(target=server.run, name="test-lan-server", daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started, "the LAN listener did not start"
    try:
        yield port
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_lan_listener_accepts_a_connection(live_server):
    """The phone connects to the LAN address, not to loopback."""
    host = lan_address() or "127.0.0.1"
    with socket.create_connection((host, live_server), timeout=3) as sock:
        sock.sendall(
            ("GET /api/ping HTTP/1.1\r\nHost: %s:%d\r\nConnection: close\r\n\r\n"
             % (host, live_server)).encode("ascii")
        )
        chunks = []
        while True:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data)
    reply = b"".join(chunks).decode("utf-8", "replace")
    assert reply.startswith("HTTP/1.1 200"), reply
    body = reply.split("\r\n\r\n", 1)[1]
    assert json.loads(body)["app"] == "pc-pocket"


def test_self_check_reports_ok(live_server):
    assert lan_self_check("127.0.0.1", live_server) == "OK"
    assert lan_self_check(lan_address() or "127.0.0.1", live_server) == "OK"


def test_self_check_reports_a_closed_port():
    result = lan_self_check("127.0.0.1", free_port(), timeout=1.0)
    assert result.startswith("FAILED: "), result
