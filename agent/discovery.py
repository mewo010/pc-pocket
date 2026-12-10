"""mDNS advertisement with zeroconf: _pcpocket._tcp.local.

The token is never put in the TXT record. A failure here (no multicast, no
zeroconf) only logs a warning: the agent still works by address.
"""

from __future__ import annotations

import logging
import socket

from .config import VERSION

log = logging.getLogger("pc-pocket")

SERVICE_TYPE = "_pcpocket._tcp.local."


class Advertiser:
    """Advertise PC Pocket on the local network until stop() is called."""

    def __init__(self, name: str, port: int, addresses: list[str]) -> None:
        self.name = name
        self.port = int(port)
        self.addresses = list(addresses) or ["127.0.0.1"]
        self._zeroconf = None
        self._info = None

    @property
    def service_type(self) -> str:
        return SERVICE_TYPE

    @property
    def instance_name(self) -> str:
        return "%s.%s" % (self.name, SERVICE_TYPE)

    @property
    def properties(self) -> dict:
        """TXT records. Name, version and port only: no token."""
        return {"name": self.name, "version": VERSION, "port": str(self.port)}

    @property
    def running(self) -> bool:
        return self._zeroconf is not None

    def start(self) -> None:
        if self._zeroconf is not None:
            return
        try:
            from zeroconf import ServiceInfo, Zeroconf

            info = ServiceInfo(
                SERVICE_TYPE,
                self.instance_name,
                addresses=[socket.inet_aton(address) for address in self.addresses],
                port=self.port,
                properties=self.properties,
                server="%s.local." % self.name.replace(" ", "-"),
            )
            zeroconf = Zeroconf()
            zeroconf.register_service(info)
            self._zeroconf = zeroconf
            self._info = info
            log.info("mDNS: advertising %s as %s", self.name, SERVICE_TYPE)
        except Exception as exc:
            log.warning("mDNS advertisement failed: %s", exc)
            self.stop()

    def stop(self) -> None:
        zeroconf, info = self._zeroconf, self._info
        self._zeroconf = None
        self._info = None
        if zeroconf is None:
            return
        try:
            if info is not None:
                zeroconf.unregister_service(info)
        except Exception as exc:
            log.warning("mDNS unregister failed: %s", exc)
        finally:
            try:
                zeroconf.close()
            except Exception:
                pass
