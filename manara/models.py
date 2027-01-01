"""Request and response shapes for the API. Kept next to the schema on purpose."""

from __future__ import annotations

import ipaddress
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

DeviceKind = Literal["printer", "camera", "host", "unknown"]
Severity = Literal["low", "medium", "high"]
FaultStatus = Literal["open", "closed"]
FindingStatus = Literal["open", "accepted", "fixed"]


class Service(BaseModel):
    port: int
    proto: str = "tcp"
    service: Optional[str] = None
    detail: Optional[str] = None
    first_seen: Optional[str] = None
    last_seen: Optional[str] = None


class Device(BaseModel):
    id: int
    ip: str
    mac: Optional[str] = None
    hostname: Optional[str] = None
    vendor: Optional[str] = None
    kind: DeviceKind = "unknown"
    model: Optional[str] = None
    serial: Optional[str] = None
    firmware: Optional[str] = None
    location: Optional[str] = None
    holder: Optional[str] = None
    department: Optional[str] = None
    warranty_until: Optional[str] = None
    notes: Optional[str] = None
    source: str = "discovered"
    first_seen: str
    last_seen: str
    is_up: bool = True
    latency_ms: Optional[float] = None


class Fault(BaseModel):
    id: int
    device_id: int
    title: str
    detail: Optional[str] = None
    severity: Severity = "medium"
    status: FaultStatus = "open"
    opened_at: str
    closed_at: Optional[str] = None
    resolution: Optional[str] = None
    opened_by: str = "manual"
    device_label: Optional[str] = None


class Handover(BaseModel):
    id: int
    device_id: int
    from_holder: Optional[str] = None
    to_holder: str
    at: str
    note: Optional[str] = None


class Finding(BaseModel):
    id: int
    device_id: Optional[int] = None
    code: str
    title: str
    severity: Severity
    evidence: Optional[str] = None
    remediation: Optional[str] = None
    status: FindingStatus = "open"
    first_seen: str
    last_seen: str
    device_label: Optional[str] = None


class DeviceDetail(Device):
    services: list[Service] = Field(default_factory=list)
    faults: list[Fault] = Field(default_factory=list)
    handovers: list[Handover] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    uptime_pct: Optional[float] = None
    downtime_minutes: Optional[int] = None


class DevicePatch(BaseModel):
    """What a person can set on a device. Discovery never touches these fields."""

    location: Optional[str] = None
    holder: Optional[str] = None
    department: Optional[str] = None
    warranty_until: Optional[str] = None
    serial: Optional[str] = None
    model: Optional[str] = None
    kind: Optional[DeviceKind] = None
    notes: Optional[str] = None


class DeviceCreate(BaseModel):
    """Register a device by hand, for hardware that is not on the network."""

    ip: str
    kind: DeviceKind = "unknown"
    hostname: Optional[str] = None
    mac: Optional[str] = None
    model: Optional[str] = None
    serial: Optional[str] = None
    location: Optional[str] = None
    holder: Optional[str] = None
    department: Optional[str] = None
    warranty_until: Optional[str] = None
    notes: Optional[str] = None

    @field_validator("ip")
    @classmethod
    def _an_address_we_can_scan(cls, value: str) -> str:
        """Discovery, downtime and the reports all key off the address, so a
        typo here would leave a row nothing can ever match."""
        value = value.strip()
        try:
            ipaddress.IPv4Address(value)
        except ValueError:
            raise ValueError(f"{value!r} is not an IPv4 address") from None
        return value


class FaultCreate(BaseModel):
    device_id: int
    title: str
    detail: Optional[str] = None
    severity: Severity = "medium"

    @field_validator("title")
    @classmethod
    def _a_ticket_needs_a_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("a ticket needs a title")
        return value


class FaultClose(BaseModel):
    resolution: str


class HandoverCreate(BaseModel):
    """A handover. The device comes from the path; device_id is accepted so a
    client that sends it anyway is not rejected."""

    device_id: Optional[int] = None
    to_holder: str
    note: Optional[str] = None

    @field_validator("to_holder")
    @classmethod
    def _a_handover_needs_a_holder(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("a handover needs a holder")
        return value


class FindingPatch(BaseModel):
    status: FindingStatus


class ScanRequest(BaseModel):
    subnet: Optional[str] = None
    mode: Literal["live", "simulator"] = "live"
    check_credentials: Optional[bool] = None


class Scan(BaseModel):
    id: int
    started_at: str
    finished_at: Optional[str] = None
    target: str
    mode: str
    status: str
    hosts_seen: int = 0
    devices_new: int = 0
    error: Optional[str] = None


class Summary(BaseModel):
    devices: int
    printers: int
    cameras: int
    hosts: int
    down: int
    open_faults: int
    open_findings: int
    high_findings: int
    last_scan: Optional[Scan] = None
