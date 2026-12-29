"""Just enough BER to send an SNMP GET and read the answer back.

SNMP is a BER-encoded protocol and a full ASN.1 library is a large dependency
for four TLV types, so this module writes and reads them by hand. It is the
smallest complete implementation I could defend line by line:

    SEQUENCE { INTEGER version, OCTET STRING community, GetRequest [0] { ... } }

Reference: ITU-T X.690, section 8, for the identifier and length octets.
"""

from __future__ import annotations

from typing import Iterator


def encode_length(length: int) -> bytes:
    """Short form under 128 bytes, long form (0x81/0x82 prefix) above it."""
    if length < 0x80:
        return bytes([length])
    if length < 0x100:
        return bytes([0x81, length])
    return bytes([0x82, length >> 8, length & 0xFF])


def tlv(tag: int, value: bytes) -> bytes:
    return bytes([tag]) + encode_length(len(value)) + value


def encode_int(value: int) -> bytes:
    """Two's complement, minimum number of bytes, as BER requires."""
    if value == 0:
        return tlv(0x02, b"\x00")
    if value > 0:
        raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
        if raw[0] & 0x80:  # would read as negative without a leading zero
            raw = b"\x00" + raw
    else:
        length = (value.bit_length() + 8) // 8
        raw = value.to_bytes(length, "big", signed=True)
    return tlv(0x02, raw)


def encode_oid(oid: str) -> bytes:
    """First two arcs pack into one byte, the rest are base-128 varints."""
    parts = [int(part) for part in oid.strip(".").split(".")]
    out = bytearray([parts[0] * 40 + parts[1]])
    for part in parts[2:]:
        chunk = [part & 0x7F]
        part >>= 7
        while part:
            chunk.append((part & 0x7F) | 0x80)
            part >>= 7
        out.extend(reversed(chunk))
    return tlv(0x06, bytes(out))


def decode_oid(raw: bytes) -> str:
    first = raw[0]
    parts = [str(first // 40), str(first % 40)]
    value = 0
    for byte in raw[1:]:
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            parts.append(str(value))
            value = 0
    return ".".join(parts)


def read_tlv(data: bytes, offset: int = 0) -> tuple[int, bytes, int]:
    """Return (tag, value, next offset) for the TLV starting at offset."""
    tag = data[offset]
    offset += 1
    length = data[offset]
    offset += 1
    if length & 0x80:
        count = length & 0x7F
        length = int.from_bytes(data[offset:offset + count], "big")
        offset += count
    return tag, data[offset:offset + length], offset + length


def walk(data: bytes, offset: int = 0) -> Iterator[tuple[int, bytes]]:
    """Yield every TLV in a sequence body, in order."""
    while offset < len(data):
        tag, value, offset = read_tlv(data, offset)
        yield tag, value


def decode_value(tag: int, raw: bytes) -> str:
    """Turn a varbind value into something a person can read."""
    if tag == 0x04:  # OCTET STRING
        return raw.decode("utf-8", "replace").strip("\x00").strip()
    if tag == 0x02:  # INTEGER
        return str(int.from_bytes(raw, "big", signed=True))
    if tag == 0x43:  # TimeTicks
        seconds = int.from_bytes(raw, "big") // 100
        return f"{seconds // 86400}d {(seconds % 86400) // 3600}h"
    if tag == 0x06:
        return decode_oid(raw)
    return raw.hex()
