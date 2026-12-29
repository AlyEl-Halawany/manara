"""RTSP on port 554: does the camera hand out its stream without a password?

Two requests. OPTIONS tells us the device speaks RTSP at all. DESCRIBE asks for
the session description; a 200 with an SDP body means the stream is open to
anyone who can reach the port, a 401 means it wants credentials.
"""

from __future__ import annotations

from typing import Optional


def build_request(method: str, url: str, cseq: int = 1, extra: str = "") -> bytes:
    lines = [
        f"{method} {url} RTSP/1.0",
        f"CSeq: {cseq}",
        "User-Agent: Manara/1.0",
    ]
    if extra:
        lines.append(extra)
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


def status_code(response: bytes) -> Optional[int]:
    """First line of an RTSP answer: RTSP/1.0 401 Unauthorized."""
    if not response:
        return None
    first = response.split(b"\r\n", 1)[0].decode("ascii", "replace")
    parts = first.split()
    if len(parts) < 2 or not parts[0].startswith("RTSP/"):
        return None
    try:
        return int(parts[1])
    except ValueError:
        return None


def probe(transport, host: str, port: int = 554, timeout: float = 1.5) -> Optional[dict]:
    """Return what the camera allows without credentials."""
    url = f"rtsp://{host}:{port}/"
    options = transport.tcp_request(host, port, build_request("OPTIONS", url, 1), timeout=timeout)
    code = status_code(options or b"")
    if code is None:
        return None
    result = {"port": port, "options_status": code, "describe_status": None,
              "unauthenticated": False, "server": None}
    head = (options or b"").decode("ascii", "replace")
    for line in head.split("\r\n"):
        if line.lower().startswith("server:"):
            result["server"] = line.split(":", 1)[1].strip()
    describe = transport.tcp_request(
        host, port,
        build_request("DESCRIBE", url, 2, "Accept: application/sdp"),
        read=4096, timeout=timeout,
    )
    describe_code = status_code(describe or b"")
    result["describe_status"] = describe_code
    if describe_code == 200 and b"m=video" in (describe or b""):
        result["unauthenticated"] = True
    return result
