"""Start one HTTP server per bind address, check it, advertise on mDNS, then show the tray."""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import sys
import threading
import time

import uvicorn

from .api import create_app
from .config import APP_NAME, VERSION, Config, Settings, lan_address_info
from .discovery import Advertiser
from .logs import LOG_FILE, setup_logging
from .selfcheck import lan_self_check

log = logging.getLogger("pc-pocket")

BIND_TIMEOUT = 10.0


def say(text: str) -> None:
    """Print to the console when there is one. pythonw.exe has no stderr."""
    if sys.stderr is not None:
        print(text, file=sys.stderr)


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


def probe_bind(address: str, port: int) -> None:
    """Try the bind first, so a failure names the host and port in the log."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((address, port))
    finally:
        sock.close()


def wait_for_servers(servers, timeout: float = BIND_TIMEOUT) -> bool:
    if not servers:
        return False
    deadline = time.time() + timeout
    while time.time() < deadline:
        if all(server.started for server in servers):
            return True
        time.sleep(0.05)
    return all(server.started for server in servers)


def run_server(server: uvicorn.Server, address: str, port: int) -> None:
    try:
        server.run()
    except Exception:
        log.exception("Listener stopped with an error: host=%s port=%d", address, port)


def start_servers(addresses: list[str], port: int, app) -> tuple[list, list, list[str]]:
    """Start every listener. Return the servers, the threads and the failed hosts."""
    servers: list = []
    open_hosts: list[str] = []
    threads: list[threading.Thread] = []
    failed: list[str] = []

    for address in addresses:
        try:
            probe_bind(address, port)
        except OSError:
            log.exception("Bind failed: host=%s port=%d", address, port)
            failed.append(address)
            continue
        server = make_server(address, port, app)
        thread = threading.Thread(
            target=run_server,
            args=(server, address, port),
            name="pc-pocket-%s" % address,
            daemon=True,
        )
        servers.append(server)
        open_hosts.append(address)
        threads.append(thread)

    for thread in threads:
        thread.start()

    if servers:
        wait_for_servers(servers)

    listening: list[str] = []
    for server, address in zip(servers, open_hosts):
        if server.started:
            log.info("Listener open: host=%s port=%d", address, port)
            listening.append(address)
        else:
            log.error("Bind failed: host=%s port=%d: the socket did not open", address, port)
            failed.append(address)

    alive = [server for server in servers if server.started]
    return alive, threads, failed


def relaunch() -> None:
    """Start a fresh copy of this agent, then let the current one exit."""
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
            subprocess, "DETACHED_PROCESS", 0
        )
    subprocess.Popen([sys.executable, *sys.argv], close_fds=True, creationflags=flags)


def _run() -> int:
    config = Config.from_env()
    settings = Settings(config.data_dir)
    app = create_app(config, settings)

    addresses = config.bind_addresses()
    lan_ip, lan_if = lan_address_info()
    log.info("Bind mode %s, port %d, hosts: %s", config.bind, config.port, ", ".join(addresses))
    log.info(
        "LAN address: %s (interface %s)",
        lan_ip or "not found",
        lan_if or "not found",
    )

    servers, threads, failed = start_servers(addresses, config.port, app)
    if failed:
        log.error("PC Pocket could not open host(s): %s", ", ".join(failed))
        say(
            "PC Pocket could not listen on: %s. See %s"
            % (", ".join(failed), LOG_FILE)
        )
        for server in servers:
            server.should_exit = True
        return 1

    advertiser = Advertiser(config.name, config.port, config.advertise_addresses())
    advertiser.start()

    for address in addresses:
        log.info("%s is listening on http://%s:%d", APP_NAME, address, config.port)
    log.info("LAN URL: %s", config.lan_url_with_token)
    log.info("Token: %s", config.token)

    # Ask the LAN address from inside, the way the phone will.
    check_host = lan_ip or "127.0.0.1"
    result = lan_self_check(check_host, config.port)
    if result == "OK":
        log.info("LAN self-check: OK (%s:%d)", check_host, config.port)
    else:
        log.error("LAN self-check: %s (host=%s port=%d)", result, check_host, config.port)
        say("LAN self-check: %s" % result)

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
        except Exception:
            # No tray means nobody can pick Quit, so keep serving in this thread.
            tray_started = False
            log.exception("Tray icon failed. Running without it.")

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


def main() -> int:
    path = setup_logging()
    log.info("PC Pocket %s starting. Log file: %s", VERSION, path)
    try:
        return _run()
    except Exception:
        log.exception("PC Pocket stopped with an error")
        say("PC Pocket stopped with an error. See %s" % path)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
