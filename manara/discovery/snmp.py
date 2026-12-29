"""SNMPv2c GET over UDP, hand-rolled on top of the BER helpers.

Two jobs: read the identity of a printer (sysDescr, and the Printer MIB serial
number) and check whether the box still answers to the "public" community, which
is a finding in its own right.
"""

from __future__ import annotations

import os
from typing import Optional

from .ber import decode_value, encode_int, encode_oid, read_tlv, tlv, walk

# Standard MIB-II system group.
SYS_DESCR = "1.3.6.1.2.1.1.1.0"
SYS_NAME = "1.3.6.1.2.1.1.5.0"
SYS_LOCATION = "1.3.6.1.2.1.1.6.0"
SYS_UPTIME = "1.3.6.1.2.1.1.3.0"
# Printer MIB: general printer serial number and device description.
PRT_SERIAL = "1.3.6.1.2.1.43.5.1.1.17.1"
HR_DEVICE_DESCR = "1.3.6.1.2.1.25.3.2.1.3.1"


def build_get(oids: list[str], community: str = "public", request_id: Optional[int] = None) -> bytes:
    """A complete SNMPv2c GetRequest message."""
    request_id = request_id if request_id is not None else os.urandom(2)[0] + 1
    varbinds = b"".join(
        tlv(0x30, encode_oid(oid) + tlv(0x05, b"")) for oid in oids
    )
    pdu_body = (
        encode_int(request_id)
        + encode_int(0)  # error-status
        + encode_int(0)  # error-index
        + tlv(0x30, varbinds)
    )
    pdu = tlv(0xA0, pdu_body)  # context-specific [0] constructed: GetRequest
    message = encode_int(1) + tlv(0x04, community.encode()) + pdu  # version 1 == SNMPv2c
    return tlv(0x30, message)


def parse_response(data: bytes) -> dict[str, str]:
    """Pull oid -> value out of a GetResponse."""
    _, message, _ = read_tlv(data, 0)
    parts = list(walk(message))
    if len(parts) < 3:
        return {}
    pdu_tag, pdu_body = parts[2]
    if pdu_tag != 0xA2:  # not a GetResponse
        return {}
    pdu_fields = list(walk(pdu_body))
    if not pdu_fields:
        return {}
    varbind_list = pdu_fields[-1][1]
    results: dict[str, str] = {}
    for tag, varbind in walk(varbind_list):
        if tag != 0x30:
            continue
        inner = list(walk(varbind))
        if len(inner) != 2:
            continue
        oid_tag, oid_raw = inner[0]
        value_tag, value_raw = inner[1]
        from .ber import decode_oid

        results[decode_oid(oid_raw)] = decode_value(value_tag, value_raw)
    return results


def get(transport, host: str, oids: list[str], community: str = "public",
        timeout: float = 0.8) -> Optional[dict[str, str]]:
    """One GET. Returns None when nothing answered."""
    payload = build_get(oids, community)
    data = None
    for _ in range(2):  # UDP drops; one retry is what every SNMP tool does
        data = transport.udp_request(host, 161, payload, timeout=timeout)
        if data:
            break
    if not data:
        return None
    parsed = parse_response(data)
    return parsed or None


def probe(transport, host: str, timeout: float = 0.8) -> Optional[dict[str, str]]:
    """Read identity over SNMP, and report which community answered.

    "public" is tried first because it is the one that turns up. "private" is
    only worth the extra second when the device is talking to us at all.
    """
    oids = [SYS_DESCR, SYS_NAME, SYS_LOCATION, SYS_UPTIME, PRT_SERIAL, HR_DEVICE_DESCR]
    for community in ("public", "private"):
        values = get(transport, host, oids, community, timeout)
        if values:
            values["_community"] = community
            return values
    return None
