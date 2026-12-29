"""The one seam between the probes and the wire.

A probe asks the transport to open a TCP port or to send a datagram and wait for
an answer. Against real hardware the transport opens real sockets. In simulator
mode it points the same request at a fake device listening on loopback, so the
probe, the parsers and the findings logic all run unchanged.
"""

from __future__ import annotations

import socket
from typing import Optional


class SocketTransport:
    """Real sockets, real devices."""

    name = "live"

    def tcp_connect(self, host: str, port: int, timeout: float = 0.35) -> Optional[float]:
        import time

        started = time.perf_counter()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            sock.connect((host, port))
            return round((time.perf_counter() - started) * 1000, 1)
        except OSError:
            return None
        finally:
            sock.close()

    def tcp_request(self, host: str, port: int, payload: bytes, read: int = 4096,
                    timeout: float = 1.5) -> Optional[bytes]:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            sock.connect((host, port))
            sock.sendall(payload)
            return sock.recv(read)
        except OSError:
            return None
        finally:
            sock.close()

    def udp_request(self, host: str, port: int, payload: bytes,
                    timeout: float = 1.5) -> Optional[bytes]:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(timeout)
        try:
            sock.sendto(payload, (host, port))
            data, _ = sock.recvfrom(8192)
            return data
        except OSError:
            return None
        finally:
            sock.close()


class LoopbackTransport:
    """Points each fake device's standard port at its loopback listener.

    A Windows machine can only bind one loopback address, so the simulator gives
    each fake device a block of ports instead of an address, and this class
    translates on the way out. Nothing else in the code base knows about it.
    """

    name = "simulator"

    def __init__(self, port_map) -> None:
        self.port_map = port_map
        self.inner = SocketTransport()

    def _addr(self, host: str, port: int) -> tuple[str, int]:
        return "127.0.0.1", self.port_map(host, port)

    def tcp_connect(self, host: str, port: int, timeout: float = 0.35) -> Optional[float]:
        return self.inner.tcp_connect(*self._addr(host, port), timeout=timeout)

    def tcp_request(self, host: str, port: int, payload: bytes, read: int = 4096,
                    timeout: float = 1.5) -> Optional[bytes]:
        return self.inner.tcp_request(*self._addr(host, port), payload=payload, read=read, timeout=timeout)

    def udp_request(self, host: str, port: int, payload: bytes,
                    timeout: float = 1.5) -> Optional[bytes]:
        return self.inner.udp_request(*self._addr(host, port), payload=payload, timeout=timeout)
