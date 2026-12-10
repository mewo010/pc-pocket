"""Start one HTTP server per bind address, advertise on mDNS, then show the tray."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time

import uvicorn

from .api import create_app
from .config import APP_NAME, Config, Settings
from .discovery import Advertiser

log = logging.getLogger("pc-pocket")


def make_server(address: str, port: int, app) -> uvicorn.Server:
    return uvicorn.Server(
        uvicorn.Config(
            app,
            host=address,
            port=port,
            log_level="info",
            access_log=False,
        )
    )


def wait_for_servers(servers, threads, timeout: float = 10.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if all(server.started for server in servers):
            return True
        if all(not thread.is_alive() for thread in threads):
            break
        time.sleep(0.05)
    return any(server.started for server in servers)


def relaunch() -> None:
    """Start a fresh copy of this agent, then let the current one exit."""
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
            subprocess, "DETACHED_PROCESS", 0
        )
    subprocess.Popen([sys.executable, *sys.argv], close_fds=True, creationflags=flags)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config = Config.from_env()
    settings = Settings(config.data_dir)
    app = create_app(config, settings)

    addresses = config.bind_addresses()
    servers = [make_server(address, config.port, app) for address in addresses]
    threads = [
        threading.Thread(target=server.run, name="pc-pocket-%s" % address, daemon=True)
        for server, address in zip(servers, addresses)
    ]
    for thread in threads:
        thread.start()

    if not wait_for_servers(servers, threads):
        print(
            "PC Pocket could not start on port %d. Check that the addresses exist "
            "and that the port is free." % config.port,
            file=sys.stderr,
        )
        return 1

    advertiser = Advertiser(config.name, config.port, config.advertise_addresses())
    advertiser.start()

    for address in addresses:
        log.info("%s is listening on http://%s:%d", APP_NAME, address, config.port)
    log.info("LAN URL: %s", config.lan_url_with_token)
    log.info("Token: %s", config.token)

    try:
        from .qr import print_qr_text

        print_qr_text(config.lan_url_with_token)
    except Exception as exc:  # qrcode missing or no console
        log.debug("QR text not printed: %s", exc)

    restart_requested = {"value": False}

    def on_quit() -> None:
        for server in servers:
            server.should_exit = True

    def on_restart() -> None:
        restart_requested["value"] = True
        on_quit()

    tray_started = False
    if os.name == "nt":
        try:
            from .tray import run_tray

            tray_started = True
            run_tray(config, settings, on_quit, on_restart)
        except Exception as exc:
            # No tray means nobody can pick Quit, so keep serving in this thread.
            tray_started = False
            log.warning("Tray icon failed (%s). Running without it.", exc)

    if not tray_started:
        for thread in threads:
            thread.join()

    for server in servers:
        server.should_exit = True
    advertiser.stop()
    for thread in threads:
        thread.join(timeout=5)

    if restart_requested["value"]:
        relaunch()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
