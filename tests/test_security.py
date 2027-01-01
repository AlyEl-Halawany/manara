"""The security checks, driven with canned HTTP answers.

The simulator has no camera that answers without authentication, so the branch
that reports CAM-003 had never been run by any test. These cases speak to a
transport that returns a fixed response instead, which is the only way to reach
the answers a real device gives without owning that device.
"""

from manara.discovery.security import (
    check_default_credentials,
    check_plain_http_printer,
    check_raw_print,
    check_rtsp_open,
    check_snmp_public,
)


class FakeTransport:
    """Answers each request with the next response in the list."""

    def __init__(self, responses: list[bytes]) -> None:
        self.responses = responses
        self.requests: list[bytes] = []

    def tcp_request(self, host, port, payload, read=4096, timeout=1.5):
        self.requests.append(payload)
        if not self.responses:
            return None
        return self.responses.pop(0)


def response(status: int, headers: dict[str, str] | None = None, body: bytes = b"") -> bytes:
    lines = [f"HTTP/1.1 {status} X"]
    for key, value in (headers or {}).items():
        lines.append(f"{key}: {value}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode() + body


def test_a_camera_that_asks_for_nothing_is_reported():
    transport = FakeTransport([response(200, body=b"<html>camera</html>")])
    finding = check_default_credentials(transport, "10.20.0.99")
    assert finding is not None
    assert finding.code == "CAM-003"
    assert finding.severity == "high"
    assert "no credentials sent" in finding.evidence


def test_a_digest_challenge_answered_by_a_default_is_reported():
    challenge = 'Digest realm="IP Camera", nonce="abc123", qop="auth"'
    transport = FakeTransport([
        response(401, {"WWW-Authenticate": challenge}),
        response(200, body=b"<html>in</html>"),
    ])
    finding = check_default_credentials(transport, "10.20.0.98")
    assert finding is not None
    assert finding.code == "CAM-001"
    assert "as admin / admin" in finding.evidence
    assert b"Authorization: Digest" in transport.requests[1]


def test_a_digest_challenge_that_rejects_every_default_is_clean():
    challenge = 'Digest realm="IP Camera", nonce="abc123", qop="auth"'
    transport = FakeTransport(
        [response(401, {"WWW-Authenticate": challenge})]
        + [response(401, {"WWW-Authenticate": challenge}) for _ in range(10)]
    )
    assert check_default_credentials(transport, "10.20.0.97") is None


def test_a_basic_challenge_is_spoken_too():
    transport = FakeTransport([
        response(401, {"WWW-Authenticate": 'Basic realm="printer"'}),
        response(200),
    ])
    finding = check_default_credentials(transport, "10.20.0.96")
    assert finding is not None and finding.code == "CAM-001"
    assert transport.requests[1].startswith(b"GET / HTTP/1.1")


def test_a_device_that_says_nothing_is_not_a_finding():
    transport = FakeTransport([None])
    assert check_default_credentials(transport, "10.20.0.95") is None


def test_a_200_without_a_challenge_header_is_left_alone():
    transport = FakeTransport([response(401)])
    assert check_default_credentials(transport, "10.20.0.94") is None


def test_the_remaining_checks_fire_only_when_their_condition_holds():
    assert check_rtsp_open({"unauthenticated": True, "host": "10.20.0.21", "port": 554}) is not None
    assert check_rtsp_open({"unauthenticated": False}) is None
    assert check_rtsp_open(None) is None

    assert check_raw_print(True, "10.20.0.13").code == "PRN-001"
    assert check_raw_print(False, "10.20.0.13") is None

    assert check_snmp_public("public", "10.20.0.11").code == "NET-001"
    assert check_snmp_public(None, "10.20.0.11") is None

    assert check_plain_http_printer("10.20.0.11", True, "printer").code == "PRN-002"
    assert check_plain_http_printer("10.20.0.21", True, "camera") is None
    assert check_plain_http_printer("10.20.0.11", False, "printer") is None
