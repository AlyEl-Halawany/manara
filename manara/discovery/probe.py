"""Fingerprinting one host: what it is, what it runs, and what is wrong with it.

The scan service walks a list of addresses and calls probe_host for each one.
Everything that needs to know about a single device lives here, which is why the
simulator can exercise the whole pipeline: it only has to answer on the wire.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Optional

from ..config import CAMERA_PORTS, PRINTER_PORTS, TCP_PORTS
from . import ipp, onvif, rtsp, snmp
from .oui import vendor_for
from .security import (
    Finding,
    check_default_credentials,
    check_plain_http_printer,
    check_raw_print,
    check_rtsp_open,
    check_snmp_public,
)


@dataclass
class ServiceHit:
    port: int
    proto: str
    service: str
    detail: Optional[str] = None


@dataclass
class ProbeResult:
    ip: str
    latency_ms: Optional[float] = None
    mac: Optional[str] = None
    vendor: Optional[str] = None
    hostname: Optional[str] = None
    kind: str = "unknown"
    model: Optional[str] = None
    serial: Optional[str] = None
    firmware: Optional[str] = None
    services: list[ServiceHit] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)


def parse_device_id(device_id: str) -> dict[str, str]:
    """IPP's printer-device-id is a semicolon list: MFG:HP;MDL:LaserJet;DES:..."""
    parts: dict[str, str] = {}
    for chunk in device_id.split(";"):
        if ":" in chunk:
            key, value = chunk.split(":", 1)
            parts[key.strip().upper()] = value.strip()
    return parts


def scan_ports(transport, host: str, ports: dict[int, str], timeout: float,
               workers: int = 16) -> dict[int, float]:
    """Which of the standard ports answer, and how fast."""
    def check(port: int) -> tuple[int, Optional[float]]:
        return port, transport.tcp_connect(host, port, timeout=timeout)

    open_ports: dict[int, float] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for port, latency in pool.map(check, ports):
            if latency is not None:
                open_ports[port] = latency
    return open_ports


def probe_host(
    transport,
    host: str,
    *,
    mac: Optional[str] = None,
    check_credentials: bool = True,
    timeout: float = 0.35,
    ports: Optional[dict[int, str]] = None,
    resolve_name: bool = False,
) -> ProbeResult:
    ports = ports or TCP_PORTS
    result = ProbeResult(ip=host, mac=mac, vendor=vendor_for(mac))
    if resolve_name:
        from .net import reverse_dns

        result.hostname = reverse_dns(host)

    open_ports = scan_ports(transport, host, ports, timeout)
    if open_ports:
        result.latency_ms = min(open_ports.values())

    for port in sorted(open_ports):
        result.services.append(ServiceHit(port=port, proto="tcp", service=ports[port]))

    printerish = any(port in open_ports for port in PRINTER_PORTS)
    cameraish = any(port in open_ports for port in CAMERA_PORTS)

    # ---- printers: IPP and SNMP both identify the machine
    if 631 in open_ports:
        attributes = ipp.probe(transport, host)
        if attributes:
            model = attributes.get("printer-make-and-model") or attributes.get("printer-info")
            result.model = model or result.model
            result.serial = attributes.get("printer-serial-number") or result.serial
            device_id = parse_device_id(attributes.get("printer-device-id", ""))
            result.model = result.model or device_id.get("MDL")
            result.serial = result.serial or device_id.get("DES") or device_id.get("SER")
            name = attributes.get("printer-name")
            if name:
                result.hostname = result.hostname or name
            _set_detail(result, 631, f"IPP: {name or model or 'printer'}")

    snmp_values = snmp.probe(transport, host, timeout=min(0.8, max(0.3, timeout * 3))) if printerish else None
    if snmp_values:
        description = snmp_values.get("1.3.6.1.2.1.1.1.0")
        if description and not result.model:
            result.model = description.split(",")[0][:60]
        result.serial = result.serial or snmp_values.get(snmp.PRT_SERIAL)
        result.firmware = result.firmware or _firmware_from(description)
        location = snmp_values.get("1.3.6.1.2.1.1.6.0")
        if location and location not in {"", " "}:
            result.hostname = result.hostname or None
            _set_detail(result, 161, f"SNMP: {location}", proto="udp")
        else:
            _set_detail(result, 161, "SNMP: answers", proto="udp")
        _add(result, check_snmp_public(snmp_values.get("_community"), host))

    # ---- cameras: ONVIF identity, then RTSP, then the login check
    onvif_info = onvif.probe(transport, host) if cameraish else None
    if onvif_info:
        info = onvif.device_information(transport, host, onvif_info.get("xaddr"))
        if info:
            result.model = info.get("model") or result.model
            result.serial = info.get("serialnumber") or result.serial
            result.firmware = info.get("firmwareversion") or result.firmware
        result.model = result.model or onvif_info.get("model")
        if onvif_info.get("name"):
            result.hostname = result.hostname or onvif_info["name"]
        _set_detail(result, 3702, f"ONVIF: {onvif_info.get('name') or onvif_info.get('model') or 'camera'}",
                    proto="udp")

    for port in (554, 8554):
        if port in open_ports:
            info = rtsp.probe(transport, host, port)
            if info:
                _set_detail(result, port, f"RTSP: {info.get('server') or 'stream'}")
                info["host"] = host
                _add(result, check_rtsp_open(info))

    # ---- web interface, used for the credential check and the HTTP finding
    web_port = next((port for port in (80, 8000, 8080) if port in open_ports), None)
    if web_port and (cameraish or onvif_info) and check_credentials:
        _add(result, check_default_credentials(transport, host, web_port))

    # ---- decide what the thing is
    if onvif_info or (cameraish and 554 in open_ports):
        result.kind = "camera"
    elif printerish or snmp_values or 631 in open_ports:
        result.kind = "printer"
    elif open_ports:
        result.kind = "host"

    if result.kind == "printer":
        _add(result, check_raw_print(9100 in open_ports, host))
        _add(result, check_plain_http_printer(host, 80 in open_ports, result.kind))
    if result.kind == "printer" and not result.serial:
        result.serial = None
    return result


def _add(result: ProbeResult, finding: Optional[Finding]) -> None:
    """Findings that came back empty are simply not findings."""
    if finding is not None:
        result.findings.append(finding)


def _set_detail(result: ProbeResult, port: int, detail: str, proto: str = "tcp") -> None:
    for service in result.services:
        if service.port == port and service.proto == proto:
            service.detail = detail
            return
    result.services.append(
        ServiceHit(port=port, proto=proto, service="snmp" if proto == "udp" else "unknown", detail=detail)
    )


def _firmware_from(description: Optional[str]) -> Optional[str]:
    """sysDescr often ends with the firmware: 'HP LaserJet M404, firmware 202A'."""
    if not description:
        return None
    lowered = description.lower()
    for marker in ("firmware", "version", "fw"):
        index = lowered.find(marker)
        if index != -1:
            tail = description[index + len(marker):].strip(" :,;")
            return tail.split()[0] if tail else None
    return None
