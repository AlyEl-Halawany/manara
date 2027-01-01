"""The API is what the dashboard talks to, so it gets tested through HTTP."""

import time

import pytest
from fastapi.testclient import TestClient

from manara.api import create_app
from manara.sim.seed import seed


@pytest.fixture()
def client(settings):
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def scan(client, mode="simulator"):
    response = client.post("/api/scan", json={"mode": mode})
    assert response.status_code == 202
    for _ in range(300):
        time.sleep(0.05)
        status = client.get("/api/scan/status").json()
        if not status["running"]:
            assert status["error"] is None, status["error"]
            return status
    raise AssertionError("scan did not finish")


def test_summary_starts_empty(client):
    body = client.get("/api/summary").json()
    assert body["devices"] == 0
    assert body["last_scan"] is None


def test_simulator_scan_fills_the_fleet(client):
    status = scan(client)
    assert status["step"] == "Done"
    summary = client.get("/api/summary").json()
    assert summary["devices"] == 8
    assert summary["printers"] == 3
    assert summary["cameras"] == 3
    assert summary["high_findings"] >= 4


def test_scan_finds_the_devices_and_their_findings(client):
    scan(client)
    devices = client.get("/api/devices").json()
    camera = next(d for d in devices if d["ip"] == "10.20.0.21")
    detail = client.get(f"/api/devices/{camera['id']}").json()
    codes = {finding["code"] for finding in detail["findings"]}
    assert codes == {"CAM-001", "CAM-002"}
    assert detail["model"] == "Hikvision DS-2CD2143G2-I"
    assert detail["serial"]


def test_a_device_can_be_edited_and_handed_over(client):
    scan(client)
    device = client.get("/api/devices").json()[0]
    response = client.patch(f"/api/devices/{device['id']}", json={"location": "Room 2", "holder": "Sara"})
    assert response.status_code == 200
    assert response.json()["location"] == "Room 2"

    handover = client.post(
        f"/api/devices/{device['id']}/handover",
        json={"device_id": device["id"], "to_holder": "Facilities", "note": "moved"},
    )
    assert handover.status_code == 201
    assert handover.json()["from_holder"] == "Sara"
    assert client.get(f"/api/devices/{device['id']}").json()["holder"] == "Facilities"


def test_registering_a_device_by_hand(client):
    response = client.post(
        "/api/devices",
        json={"ip": "10.0.0.77", "kind": "printer", "hostname": "STORE-2", "location": "Store room"},
    )
    assert response.status_code == 201
    duplicate = client.post("/api/devices", json={"ip": "10.0.0.77"})
    assert duplicate.status_code == 409


def test_fault_ticket_lifecycle(client):
    scan(client)
    device = client.get("/api/devices").json()[0]
    opened = client.post("/api/faults", json={"device_id": device["id"], "title": "No paper", "severity": "low"})
    assert opened.status_code == 201
    fault_id = opened.json()["id"]
    closed = client.post(f"/api/faults/{fault_id}/close", json={"resolution": "Refilled"})
    assert closed.json()["status"] == "closed"
    assert client.get("/api/faults", params={"status": "open"}).json() == []


def test_a_finding_can_be_accepted(client):
    scan(client)
    finding = client.get("/api/findings").json()[0]
    response = client.patch(f"/api/findings/{finding['id']}", json={"status": "accepted"})
    assert response.json()["status"] == "accepted"


def test_inventory_csv_has_a_row_per_device(client):
    scan(client)
    response = client.get("/api/reports/inventory.csv")
    assert response.status_code == 200
    lines = response.text.strip().splitlines()
    assert lines[0].startswith("ip,hostname,kind,model,serial")
    assert len(lines) == 9  # header plus eight devices
    assert "attachment" in response.headers["content-disposition"]


def test_technical_report_names_the_findings(client):
    scan(client)
    markdown = client.get("/api/reports/technical.md").text
    assert "# Network device report" in markdown
    assert "CAM-001" in markdown
    assert "What this report does not cover" in markdown
    page = client.get("/api/reports/technical.html").text
    assert "<table" in page and "Security findings" in page


def test_seed_adds_paperwork_and_history(client):
    from manara.store import Store

    scan(client)
    store = Store(client.app.state.store.db)
    assert seed(store) is True
    assert seed(store) is False  # idempotent
    detail = store.get_device(store.find_device_by_ip("10.20.0.11").id)
    assert detail.holder == "Mona Adel"
    assert detail.handovers
    xerox = store.find_device_by_ip("10.20.0.51")
    assert xerox is not None and xerox.is_up is False
    assert store.downtime_minutes(xerox.id) > 60


def test_network_endpoint_reports_something_scanable(client):
    body = client.get("/api/network").json()
    assert "/" in body["subnet"]
    assert body["simulator_subnet"] == "10.20.0.0/24"


def test_closing_a_ticket_that_does_not_exist_is_a_404(client):
    response = client.post("/api/faults/9999/close", json={"resolution": "gone"})
    assert response.status_code == 404
    assert response.json()["detail"] == "No such fault"


def test_a_closed_ticket_cannot_be_closed_again(client):
    scan(client)
    device = client.get("/api/devices").json()[0]
    fault = client.post("/api/faults", json={"device_id": device["id"], "title": "Toner"}).json()
    first = client.post(f"/api/faults/{fault['id']}/close", json={"resolution": "Replaced"})
    assert first.status_code == 200
    closed_at = first.json()["closed_at"]

    again = client.post(f"/api/faults/{fault['id']}/close", json={"resolution": "Something else"})
    assert again.status_code == 409
    detail = client.get(f"/api/devices/{device['id']}").json()
    stored = next(f for f in detail["faults"] if f["id"] == fault["id"])
    assert stored["closed_at"] == closed_at
    assert stored["resolution"] == "Replaced"


def test_handover_does_not_need_the_device_id_in_the_body(client):
    scan(client)
    device = client.get("/api/devices").json()[0]
    client.patch(f"/api/devices/{device['id']}", json={"holder": "Sara"})
    response = client.post(f"/api/devices/{device['id']}/handover", json={"to_holder": "Facilities"})
    assert response.status_code == 201
    assert response.json()["from_holder"] == "Sara"
    assert client.get(f"/api/devices/{device['id']}").json()["holder"] == "Facilities"


def test_handover_to_nobody_is_rejected(client):
    scan(client)
    device = client.get("/api/devices").json()[0]
    response = client.post(f"/api/devices/{device['id']}/handover", json={"to_holder": "   "})
    assert response.status_code == 422


def test_registering_a_device_needs_a_real_address(client):
    for bad in ("not-an-ip", "10.20.0.256", "", "10.20.0.11/24"):
        response = client.post("/api/devices", json={"ip": bad, "kind": "printer"})
        assert response.status_code == 422, bad
    assert client.post("/api/devices", json={"ip": " 10.20.0.90 "}).status_code == 201


def test_a_ticket_needs_a_title(client):
    scan(client)
    device = client.get("/api/devices").json()[0]
    assert client.post("/api/faults", json={"device_id": device["id"], "title": ""}).status_code == 422
    assert client.post("/api/faults", json={"device_id": device["id"], "title": "  "}).status_code == 422
