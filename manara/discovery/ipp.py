"""A minimal IPP client: one Get-Printer-Attributes request over HTTP.

IPP is a binary protocol carried in an HTTP POST (RFC 8011). We only need four
attributes to identify a printer, so this module encodes the request, pulls the
body out of the HTTP response, and walks the attribute groups. Anything it does
not recognise is skipped, which keeps it working against printers that return
more than we asked for.
"""

from __future__ import annotations

import struct
from typing import Optional

OPERATION_GET_PRINTER_ATTRIBUTES = 0x000B

# Value tags from RFC 8011 section 3.5.
TAG_CHARSET = 0x47
TAG_NATURAL_LANGUAGE = 0x48
TAG_URI = 0x45
TAG_TEXT_WITHOUT_LANGUAGE = 0x41
TAG_NAME_WITHOUT_LANGUAGE = 0x42
TAG_KEYWORD = 0x44
TAG_ENUM = 0x23
TAG_INTEGER = 0x21

WANTED = (
    "printer-name",
    "printer-info",
    "printer-make-and-model",
    "printer-device-id",
    "printer-serial-number",
    "printer-state",
    "printer-state-reasons",
    "printer-uptime",
)


def _attr(tag: int, name: str, value: bytes) -> bytes:
    return bytes([tag]) + struct.pack(">H", len(name)) + name.encode() + struct.pack(">H", len(value)) + value


def build_request(host: str, request_id: int = 1) -> bytes:
    body = struct.pack(">BBHI", 2, 0, OPERATION_GET_PRINTER_ATTRIBUTES, request_id)
    body += b"\x01"  # operation attributes group
    body += _attr(TAG_CHARSET, "attributes-charset", b"utf-8")
    body += _attr(TAG_NATURAL_LANGUAGE, "attributes-natural-language", b"en")
    body += _attr(TAG_URI, "printer-uri", f"ipp://{host}/ipp/print".encode())
    body += b"\x03"  # end of attributes
    return body


def build_http_post(host: str, request_id: int = 1, timeout: float = 2.0) -> bytes:
    body = build_request(host, request_id)
    head = (
        f"POST /ipp/print HTTP/1.1\r\n"
        f"Host: {host}\r\n"
        f"Content-Type: application/ipp\r\n"
        f"Content-Length: {len(body)}\r\n"
        f"Connection: close\r\n\r\n"
    ).encode()
    return head + body


def http_body(response: bytes) -> bytes:
    """Strip the HTTP head, and undo chunked encoding when the printer used it."""
    if b"\r\n\r\n" not in response:
        return b""
    head, _, body = response.partition(b"\r\n\r\n")
    if b"transfer-encoding: chunked" in head.lower():
        out = b""
        while body:
            line, _, rest = body.partition(b"\r\n")
            try:
                size = int(line.split(b";")[0], 16)
            except ValueError:
                break
            if size == 0:
                break
            out += rest[:size]
            body = rest[size + 2:]
        return out
    return body


def parse_response(body: bytes) -> dict[str, str]:
    """Return the attributes we asked for, as text."""
    if len(body) < 8:
        return {}
    # version(2) + status(2) + request-id(4), then attribute groups
    offset = 8
    attributes: dict[str, str] = {}
    while offset < len(body):
        tag = body[offset]
        offset += 1
        if tag == 0x03:  # end of attributes
            break
        if tag <= 0x0F:  # a delimiter tag, start of a group
            continue
        if offset + 2 > len(body):
            break
        name_length = struct.unpack(">H", body[offset:offset + 2])[0]
        offset += 2
        name = body[offset:offset + name_length].decode("utf-8", "replace")
        offset += name_length
        if offset + 2 > len(body):
            break
        value_length = struct.unpack(">H", body[offset:offset + 2])[0]
        offset += 2
        raw = body[offset:offset + value_length]
        offset += value_length
        if name not in attributes:
            if tag == TAG_ENUM or tag == TAG_INTEGER:
                attributes[name] = str(int.from_bytes(raw, "big"))
            else:
                attributes[name] = raw.decode("utf-8", "replace").strip()
    return {k: v for k, v in attributes.items() if k in WANTED}


def probe(transport, host: str, timeout: float = 2.0) -> Optional[dict[str, str]]:
    """Ask a printer who it is. None when it does not speak IPP."""
    response = transport.tcp_request(host, 631, build_http_post(host, timeout=timeout),
                                     read=8192, timeout=timeout)
    if not response or not response.startswith(b"HTTP/1."):
        return None
    if b" 200 " not in response.split(b"\r\n", 1)[0] + b" ":
        return None
    return parse_response(http_body(response)) or None
