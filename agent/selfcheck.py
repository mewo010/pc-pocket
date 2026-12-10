"""Ask the agent over the network, the same way the phone does.

A failed bind looks healthy from inside the process, so the agent calls
lan_self_check() after its servers start. install.ps1 calls it too:

    .venv\\Scripts\\python -m agent.selfcheck --host 192.168.1.20 --port 8765
"""

from __future__ import annotations

import argparse
import json
import urllib.request

TIMEOUT = 3.0


def ping_url(host: str, port: int) -> str:
    return "http://%s:%d/api/ping" % (host, port)


def lan_self_check(host: str, port: int, timeout: float = TIMEOUT) -> str:
    """Return "OK", or "FAILED: <error>" when the address does not answer."""
    url = ping_url(host, port)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # refused, timed out, no route, bad JSON
        return "FAILED: %s" % (exc,)
    if not isinstance(payload, dict) or payload.get("app") != "pc-pocket":
        return "FAILED: the reply on %s is not from PC Pocket" % url
    return "OK"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check that PC Pocket answers on an address.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--timeout", type=float, default=TIMEOUT)
    args = parser.parse_args(argv)

    result = lan_self_check(args.host, args.port, args.timeout)
    print("LAN self-check: %s (%s:%d)" % (result, args.host, args.port))
    return 0 if result == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
