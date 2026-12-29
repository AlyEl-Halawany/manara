"""ONVIF device discovery: one WS-Discovery Probe, unicast, on port 3702.

A real WS-Discovery probe is multicast to 239.255.255.250. Cameras also answer
the same Probe sent straight to their own address, which is what we do here: we
already know which host we are asking, so there is no reason to shout.
"""

from __future__ import annotations

import re
from typing import Optional

PROBE = """<?xml version="1.0" encoding="UTF-8"?>
<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
            xmlns:a="http://schemas.xmlsoap.org/ws/2004/08/addressing"
            xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery"
            xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
  <s:Header>
    <a:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</a:Action>
    <a:MessageID>uuid:6f2a1d20-1b4e-4c3a-9a1e-3f6b7c8d9e01</a:MessageID>
    <a:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</a:To>
  </s:Header>
  <s:Body>
    <d:Probe>
      <d:Types>dn:NetworkVideoTransmitter</d:Types>
    </d:Probe>
  </s:Body>
</s:Envelope>"""

SCOPE_KEYS = ("name", "hardware", "location", "type")


def parse_scopes(scopes: str) -> dict[str, str]:
    """ONVIF scopes look like onvif://www.onvif.org/name/Front Door."""
    found: dict[str, str] = {}
    for scope in scopes.split():
        match = re.match(r"onvif://www\.onvif\.org/(\w+)/(.+)$", scope)
        if match and match.group(1) in SCOPE_KEYS:
            found[match.group(1)] = match.group(2).replace("_", " ").strip()
    return found


def parse_response(xml: str) -> dict[str, str]:
    """Pull the device service address and the readable scopes out of a ProbeMatch."""
    result: dict[str, str] = {}
    addresses = re.search(r"<[\w]*:?XAddrs>\s*([^<]+?)\s*</[\w]*:?XAddrs>", xml)
    if addresses:
        result["xaddr"] = addresses.group(1).split()[0]
    scopes = re.search(r"<[\w]*:?Scopes>\s*([^<]+?)\s*</[\w]*:?Scopes>", xml)
    if scopes:
        result.update(parse_scopes(scopes.group(1)))
    if "hardware" in result:
        result["model"] = result["hardware"]
    return result


def probe(transport, host: str, timeout: float = 1.0) -> Optional[dict[str, str]]:
    """Send the Probe and parse the answer. None when the host is not a camera."""
    data = None
    for _ in range(2):  # UDP drops; one retry before calling it not a camera
        data = transport.udp_request(host, 3702, PROBE.encode(), timeout=timeout)
        if data:
            break
    if not data:
        return None
    text = data.decode("utf-8", "replace")
    if "ProbeMatch" not in text:
        return None
    return parse_response(text) or {"xaddr": ""}


DEVICE_INFO_BODY = """<?xml version="1.0" encoding="UTF-8"?>
<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">
  <s:Body><tds:GetDeviceInformation xmlns:tds="http://www.onvif.org/ver10/device/wsdl"/></s:Body>
</s:Envelope>"""


def device_information(transport, host: str, xaddr: Optional[str] = None,
                       timeout: float = 2.0) -> Optional[dict[str, str]]:
    """Ask the camera for its manufacturer, model, firmware and serial number.

    This is the ONVIF call that turns a camera from "something on 10.20.0.21"
    into an asset record with a serial number on it.
    """
    path = "/onvif/device_service"
    if xaddr:
        match = re.match(r"https?://[^/]+(/.*)?$", xaddr)
        path = (match.group(1) if match and match.group(1) else path)
    body = DEVICE_INFO_BODY.encode()
    head = (
        f"POST {path} HTTP/1.1\r\nHost: {host}\r\n"
        "Content-Type: application/soap+xml; charset=utf-8\r\n"
        f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
    ).encode()
    response = transport.tcp_request(host, 80, head + body, read=8192, timeout=timeout)
    if not response or b"GetDeviceInformationResponse" not in response:
        return None
    text = response.decode("utf-8", "replace")
    fields = {}
    for key in ("Manufacturer", "Model", "FirmwareVersion", "SerialNumber", "HardwareId"):
        match = re.search(rf"<[\w]*:?{key}>([^<]*)</", text)
        if match and match.group(1).strip():
            fields[key.lower()] = match.group(1).strip()
    return fields or None
