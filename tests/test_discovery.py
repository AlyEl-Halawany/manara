"""Discovery is exercised against the simulator's real sockets.

Nothing here is mocked: the probes open TCP connections and send UDP datagrams
to listeners that answer the way the hardware does. What is simulated is the
device, not the code under test.
"""

import pytest

from manara.discovery.probe import probe_host
from manara.discovery.transport import LoopbackTransport
from manara.sim.server import DEVICES, Simulator, device_for_ip, port_map


@pytest.fixture(scope="module")
def simulator():
    sim = Simulator().start()
    yield sim
    sim.stop()


@pytest.fixture()
def transport():
    return LoopbackTransport(port_map)


def test_printer_is_identified_over_ipp_and_snmp(simulator, transport):
    device = device_for_ip("10.20.0.11")
    result = probe_host(transport, device.ip, timeout=0.2)
    assert result.kind == "printer"
    assert result.model == device.model
    assert result.serial == device.serial
    assert result.hostname == device.name
    ports = {service.port for service in result.services}
    assert {631, 9100} <= ports


def test_printer_with_only_a_raw_port_is_still_recognised(simulator, transport):
    result = probe_host(transport, "10.20.0.13", timeout=0.2)
    assert result.kind == "printer"
    assert result.model is None  # nothing spoke IPP or SNMP: an honest unknown


def test_camera_findings(simulator, transport):
    result = probe_host(transport, "10.20.0.21", timeout=0.2)
    assert result.kind == "camera"
    codes = {finding.code for finding in result.findings}
    assert "CAM-001" in codes  # factory default password accepted
    assert "CAM-002" in codes  # RTSP open


def test_camera_with_changed_password_is_clean(simulator, transport):
    result = probe_host(transport, "10.20.0.22", timeout=0.2)
    codes = {finding.code for finding in result.findings}
    assert "CAM-001" not in codes
    assert "CAM-002" not in codes


def test_credential_check_can_be_switched_off(simulator, transport):
    result = probe_host(transport, "10.20.0.21", timeout=0.2, check_credentials=False)
    assert "CAM-001" not in {finding.code for finding in result.findings}


def test_snmp_public_is_reported(simulator, transport):
    result = probe_host(transport, "10.20.0.11", timeout=0.2)
    assert "NET-001" in {finding.code for finding in result.findings}


def test_mac_vendor_lookup():
    from manara.discovery.oui import vendor_for

    assert vendor_for("44:19:b6:71:0d:3a") == "Hangzhou Hikvision"
    assert vendor_for("00:00:00:00:00:00") is None
    assert vendor_for(None) is None
