"""The store is where a wrong write would hurt, so it is tested directly."""

from manara.models import DeviceCreate, DevicePatch, FaultCreate, FindingPatch


def test_discovery_never_overwrites_what_a_person_typed(store):
    device_id, created = store.upsert_discovered(
        {"ip": "10.0.0.5", "kind": "printer", "hostname": "OLD-NAME"}, at="2026-01-01T00:00:00+00:00"
    )
    assert created
    store.update_device(device_id, DevicePatch(location="Reception", holder="Mona", warranty_until="2027-01-01"))

    store.upsert_discovered(
        {"ip": "10.0.0.5", "kind": "printer", "hostname": "NEW-NAME", "model": "HP M404"},
        at="2026-01-02T00:00:00+00:00",
    )
    device = store.get_device(device_id)
    assert device.hostname == "NEW-NAME"   # observed: discovery owns it
    assert device.location == "Reception"  # typed by a person: untouched
    assert device.holder == "Mona"
    assert device.warranty_until == "2027-01-01"


def test_handover_updates_the_holder_and_keeps_the_log(store):
    device = store.create_device(DeviceCreate(ip="10.0.0.9", kind="camera", holder="IT"))
    store.add_handover(__import__("manara.models", fromlist=["HandoverCreate"]).HandoverCreate(
        device_id=device.id, to_holder="Facilities", note="moved with the office"))
    detail = store.get_device(device.id)
    assert detail.holder == "Facilities"
    assert detail.handovers[0].to_holder == "Facilities"
    assert detail.handovers[0].from_holder == "IT"


def test_fault_lifecycle_and_downtime(store):
    device = store.create_device(DeviceCreate(ip="10.0.0.10", kind="printer"))
    fault = store.open_fault(FaultCreate(device_id=device.id, title="Paper jam", severity="low"))
    assert fault.status == "open"
    closed = store.close_fault(fault.id, "cleared")
    assert closed.status == "closed"
    assert closed.resolution == "cleared"
    assert store.get_device(device.id).downtime_minutes == 0


def test_findings_are_deduplicated_while_open_and_fixed_when_they_go_away(store):
    device = store.create_device(DeviceCreate(ip="10.0.0.11", kind="camera"))
    assert store.record_finding(device.id, "CAM-001", "Default creds", "high", "e", "r", None)
    assert not store.record_finding(device.id, "CAM-001", "Default creds", "high", "e", "r", None)
    assert len([f for f in store.list_findings(device_id=device.id) if f.status == "open"]) == 1

    store.resolve_missing_findings(device.id, [])
    assert [f.status for f in store.list_findings(device_id=device.id)] == ["fixed"]

    # a fixed finding is a new row next time, so the history stays
    assert store.record_finding(device.id, "CAM-001", "Default creds", "high", "e", "r", None)
    assert len(store.list_findings(device_id=device.id)) == 2


def test_finding_status_can_be_accepted(store):
    device = store.create_device(DeviceCreate(ip="10.0.0.12", kind="printer"))
    store.record_finding(device.id, "PRN-001", "Raw port", "medium", "e", "r", None)
    finding = store.list_findings(device_id=device.id)[0]
    updated = store.set_finding_status(finding.id, FindingPatch(status="accepted"))
    assert updated.status == "accepted"
