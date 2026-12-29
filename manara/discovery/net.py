"""Working out where we are on the network, and which hosts are alive.

No raw sockets and no root: the sweep sends a UDP datagram to every address in
the subnet, which makes the kernel resolve each one with ARP, and then reads the
ARP table the way arp-scan does. That works on Windows, macOS and Linux as a
normal user. TCP probes then confirm which hosts are actually up.
"""

from __future__ import annotations

import ipaddress
import platform
import re
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from typing import Iterable, Optional

IS_WINDOWS = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"

# A port nobody listens on. Sending here is only a trick to fill the ARP cache.
ARP_TRIGGER_PORT = 40125


def local_ip() -> str:
    """The address this machine would use to reach the outside world.

    The socket is never connected to anything and no packet is sent; the kernel
    just picks the outgoing interface and tells us the source address.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 9))  # TEST-NET-1, reserved, never routed
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def guess_subnet(address: Optional[str] = None, prefix: int = 24) -> ipaddress.IPv4Network:
    """The /24 around our own address, unless the interface says otherwise."""
    address = address or local_ip()
    return ipaddress.IPv4Network(f"{address}/{prefix}", strict=False)


def interface_subnet() -> ipaddress.IPv4Network:
    """Best effort at the real interface netmask, falling back to /24."""
    address = local_ip()
    for net in _interface_networks():
        if address in net:
            return net
    return guess_subnet(address)


def _interface_networks() -> list[ipaddress.IPv4Network]:
    nets: list[ipaddress.IPv4Network] = []
    try:
        if IS_WINDOWS:
            out = subprocess.run(["ipconfig"], capture_output=True, text=True, timeout=10).stdout
            ip = mask = None
            for line in out.splitlines():
                line = line.strip()
                if "IPv4" in line and ":" in line:
                    ip = line.split(":")[-1].strip()
                elif "Subnet Mask" in line or "Subnet mask" in line:
                    mask = line.split(":")[-1].strip()
                    if ip and mask:
                        nets.append(ipaddress.IPv4Network(f"{ip}/{mask}", strict=False))
                        ip = mask = None
        else:
            out = subprocess.run(["ip", "-4", "-o", "addr"], capture_output=True, text=True, timeout=10).stdout
            for match in re.finditer(r"inet (\d+\.\d+\.\d+\.\d+/\d+)", out):
                nets.append(ipaddress.IPv4Network(match.group(1), strict=False))
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return nets


def arp_table() -> dict[str, str]:
    """ip -> MAC, straight from the operating system's own ARP cache."""
    table: dict[str, str] = {}
    try:
        if not IS_WINDOWS and not IS_MAC:
            with open("/proc/net/arp", encoding="utf-8") as handle:
                next(handle, None)
                for line in handle:
                    parts = line.split()
                    if len(parts) >= 4 and parts[3] != "00:00:00:00:00:00":
                        table[parts[0]] = parts[3].lower()
        else:
            out = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=10).stdout
            for match in re.finditer(
                r"(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F:-]{11,17})", out
            ):
                mac = match.group(2).replace("-", ":").lower()
                if mac != "ff:ff:ff:ff:ff:ff":
                    table[match.group(1)] = mac
    except (OSError, subprocess.SubprocessError):
        pass
    return table


def arp_trigger(hosts: Iterable[str], timeout: float = 0.05) -> None:
    """Nudge the kernel into resolving every host, so the ARP table fills up."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        for host in hosts:
            try:
                sock.sendto(b"", (host, ARP_TRIGGER_PORT))
            except OSError:
                continue
    finally:
        sock.close()


def ping(host: str, timeout: float = 1.0) -> Optional[float]:
    """ICMP through the system ping binary, which needs no privileges.

    Returns the round trip in milliseconds, or None when the host did not answer.
    """
    if IS_WINDOWS:
        cmd = ["ping", "-n", "1", "-w", str(int(timeout * 1000)), host]
    elif IS_MAC:
        cmd = ["ping", "-c", "1", "-W", str(int(timeout * 1000)), host]
    else:
        cmd = ["ping", "-c", "1", "-W", str(max(1, int(round(timeout)))), host]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 2)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    match = re.search(r"time[=<]([\d.]+)", result.stdout)
    return float(match.group(1)) if match else 0.0


def tcp_connect(host: str, port: int, timeout: float = 0.35) -> Optional[float]:
    """Time a TCP handshake, or return None when nothing accepted it."""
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


def reverse_dns(host: str) -> Optional[str]:
    try:
        return socket.gethostbyaddr(host)[0]
    except OSError:
        return None


def hosts_in(subnet: ipaddress.IPv4Network) -> list[str]:
    return [str(host) for host in subnet.hosts()]


def discover_hosts(
    subnet: ipaddress.IPv4Network,
    ports: Iterable[int],
    workers: int = 32,
    timeout: float = 0.35,
) -> dict[str, float]:
    """Return ip -> best latency for every host in the subnet that answers."""
    addresses = hosts_in(subnet)
    arp_trigger(addresses)
    probe_ports = list(ports)
    found: dict[str, float] = {}

    def check(host: str) -> tuple[str, Optional[float]]:
        for port in probe_ports:
            latency = tcp_connect(host, port, timeout)
            if latency is not None:
                return host, latency
        return host, ping(host, timeout)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for host, latency in pool.map(check, addresses):
            if latency is not None:
                found[host] = latency
    return found
