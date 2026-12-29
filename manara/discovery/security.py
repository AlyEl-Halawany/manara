"""The checks an auditor would run, and the words they would write them up in.

Every check here answers one question about one device and returns a Finding,
or nothing. They are all read-only: nothing is changed on the device, and the
default-credential check logs in and immediately drops the session.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Optional

# A short, public list. Every vendor documents its own factory default, and a
# device still on one of these is a device anyone on the network can take over.
DEFAULT_CREDENTIALS = [
    ("admin", "admin"),
    ("admin", "12345"),
    ("admin", "password"),
    ("admin", ""),
    ("root", "root"),
    ("root", "pass"),
    ("service", "service"),
    ("admin", "Admin12345"),
]

# Paths a camera exposes, in the order worth trying.
CAMERA_PATHS = ["/", "/ISAPI/System/deviceInfo", "/cgi-bin/magicBox.cgi?action=getSystemInfo"]


@dataclass
class Finding:
    code: str
    title: str
    severity: str
    evidence: str
    remediation: str


def http_request(transport, host: str, port: int, path: str, headers: dict | None = None,
                 timeout: float = 2.0) -> Optional[tuple[int, dict[str, str], bytes]]:
    """A single GET, returning status, headers and body."""
    head = [f"GET {path} HTTP/1.1", f"Host: {host}", "Connection: close", "User-Agent: Manara/1.0"]
    for key, value in (headers or {}).items():
        head.append(f"{key}: {value}")
    raw = transport.tcp_request(host, port, ("\r\n".join(head) + "\r\n\r\n").encode(),
                                read=8192, timeout=timeout)
    if not raw or not raw.startswith(b"HTTP/"):
        return None
    head_bytes, _, body = raw.partition(b"\r\n\r\n")
    lines = head_bytes.decode("latin-1").split("\r\n")
    try:
        status = int(lines[0].split()[1])
    except (IndexError, ValueError):
        return None
    response_headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            response_headers[key.strip().lower()] = value.strip()
    return status, response_headers, body


def _md5(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()


def digest_authorization(challenge: str, username: str, password: str,
                         method: str, uri: str) -> Optional[str]:
    """Answer an HTTP Digest challenge (RFC 7616, qop=auth, MD5).

    Cameras overwhelmingly use digest rather than basic auth, so a credential
    check that only spoke basic would report every camera as clean.
    """
    fields = dict(re.findall(r'(\w+)="?([^",]+)"?', challenge))
    realm = fields.get("realm", "")
    nonce = fields.get("nonce", "")
    if not nonce:
        return None
    qop = "auth" if "auth" in fields.get("qop", "") else ""
    opaque = fields.get("opaque")
    algorithm = fields.get("algorithm", "MD5")
    if algorithm.upper() != "MD5":
        return None
    ha1 = _md5(f"{username}:{realm}:{password}")
    ha2 = _md5(f"{method}:{uri}")
    if qop:
        nc = "00000001"
        cnonce = "6d616e6172613031"
        response = _md5(f"{ha1}:{nonce}:{nc}:{cnonce}:{qop}:{ha2}")
        parts = [
            f'username="{username}"', f'realm="{realm}"', f'nonce="{nonce}"', f'uri="{uri}"',
            f'response="{response}"', f"qop={qop}", f"nc={nc}", f'cnonce="{cnonce}"',
        ]
    else:
        response = _md5(f"{ha1}:{nonce}:{ha2}")
        parts = [
            f'username="{username}"', f'realm="{realm}"', f'nonce="{nonce}"',
            f'uri="{uri}"', f'response="{response}"',
        ]
    if opaque:
        parts.append(f'opaque="{opaque}"')
    return "Digest " + ", ".join(parts)


def check_default_credentials(transport, host: str, port: int = 80) -> Optional[Finding]:
    """Try the factory defaults against the camera's own web interface."""
    unauthorised = http_request(transport, host, port, "/")
    if unauthorised is None:
        return None
    status, headers, _ = unauthorised
    if status == 200:
        return Finding(
            code="CAM-003",
            title="Camera web interface answers without authentication",
            severity="high",
            evidence=f"GET http://{host}:{port}/ returned 200 with no credentials sent",
            remediation="Enable authentication on the camera's web interface and set a unique password.",
        )
    challenge = headers.get("www-authenticate", "")
    if not challenge:
        return None
    for username, password in DEFAULT_CREDENTIALS:
        if challenge.lower().startswith("digest"):
            authorization = digest_authorization(challenge, username, password, "GET", "/")
            if not authorization:
                return None
        elif challenge.lower().startswith("basic"):
            import base64

            authorization = "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()
        else:
            return None
        attempt = http_request(transport, host, port, "/", {"Authorization": authorization})
        if attempt and attempt[0] == 200:
            shown = password if password else "(empty)"
            return Finding(
                code="CAM-001",
                title="Camera still on factory default credentials",
                severity="high",
                evidence=f"Signed in to http://{host}:{port}/ as {username} / {shown}",
                remediation=(
                    "Change the password now, and move the camera onto its own VLAN. "
                    "Factory defaults are published by every vendor."
                ),
            )
    return None


def check_rtsp_open(rtsp_result: Optional[dict]) -> Optional[Finding]:
    if not rtsp_result or not rtsp_result.get("unauthenticated"):
        return None
    return Finding(
        code="CAM-002",
        title="RTSP video stream reachable without authentication",
        severity="high",
        evidence=(
            f"DESCRIBE rtsp://{rtsp_result.get('host', '')}:{rtsp_result['port']}/ returned 200 "
            "with an SDP body and no credentials"
        ),
        remediation="Require authentication on the RTSP service, or block port 554 at the switch.",
    )


def check_raw_print(port_open: bool, host: str) -> Optional[Finding]:
    if not port_open:
        return None
    return Finding(
        code="PRN-001",
        title="Raw printing port 9100 accepts connections from any host",
        severity="medium",
        evidence=f"TCP {host}:9100 accepted a connection with no authentication",
        remediation=(
            "Restrict 9100 to the print server's address with a firewall rule, or move the "
            "printer to a print-only VLAN. Anyone who can reach the port can print anything."
        ),
    )


def check_snmp_public(community: Optional[str], host: str) -> Optional[Finding]:
    if not community:
        return None
    return Finding(
        code="NET-001",
        title=f"SNMP answers to the default community string '{community}'",
        severity="medium",
        evidence=f"SNMPv2c GET to {host}:161 with community '{community}' returned system information",
        remediation=(
            "Disable SNMPv2c and use SNMPv3 with authentication and privacy, or change the "
            "community string and restrict UDP 161 to the monitoring host."
        ),
    )


def check_plain_http_printer(host: str, http_open: bool, kind: str) -> Optional[Finding]:
    if kind != "printer" or not http_open:
        return None
    return Finding(
        code="PRN-002",
        title="Printer management interface served over plain HTTP",
        severity="low",
        evidence=f"http://{host}/ answered on port 80",
        remediation="Enable HTTPS on the printer's web interface and disable the HTTP listener.",
    )
