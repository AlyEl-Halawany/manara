"""Give the simulated fleet the paperwork a real one has.

Discovery can only see what is on the wire. Locations, holders, warranties and
the fault history come from people, so the simulator seeds them the way an IT
assistant would after a first walk-round: one row per device, and a few tickets
that are already closed.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..models import DeviceCreate, DevicePatch, FaultCreate, HandoverCreate
from ..store import Store

ASSETS: dict[str, dict] = {
    "10.20.0.11": {
        "location": "Reception desk", "holder": "Mona Adel", "department": "Administration",
        "warranty_until": "2027-04-30", "notes": "Main counter printer, duplex and scan to email.",
    },
    "10.20.0.12": {
        "location": "Finance office", "holder": "Hassan Zaki", "department": "Finance",
        "warranty_until": "2026-11-15", "notes": "Out of warranty. Colour, used for invoices.",
    },
    "10.20.0.13": {
        "location": "Warehouse floor", "holder": "Warehouse shift lead", "department": "Operations",
        "warranty_until": "2028-01-31", "notes": "Labels and dispatch notes only.",
    },
    "10.20.0.21": {
        "location": "Main entrance", "holder": "Facilities", "department": "Facilities",
        "warranty_until": "2027-08-20", "notes": "Covers the front door and the till area.",
    },
    "10.20.0.22": {
        "location": "Car park", "holder": "Facilities", "department": "Facilities",
        "warranty_until": "2026-06-01", "notes": "Pole mounted, PoE from the comms cabinet.",
    },
    "10.20.0.23": {
        "location": "Server room", "holder": "IT", "department": "IT",
        "warranty_until": "2027-02-28", "notes": "Rack camera, watches the door and the racks.",
    },
    "10.20.0.31": {
        "location": "Finance desk 2", "holder": "Hassan Zaki", "department": "Finance",
        "warranty_until": "", "notes": "Workstation, not a managed device.",
    },
    "10.20.0.41": {
        "location": "Comms cabinet", "holder": "IT", "department": "IT",
        "warranty_until": "2029-01-01", "notes": "Core switch, 24 port, PoE budget 370W.",
    },
}

HANDOVERS = [
    ("10.20.0.21", "IT", "Facilities", "Camera handed to facilities after the office move."),
    ("10.20.0.11", "IT", "Mona Adel", "Reception printer handed over with the new desk."),
    ("10.20.0.23", "Facilities", "IT", "Rack camera moved under IT with the server room key."),
]


def seed(store: Store) -> bool:
    """Fill in the paperwork once. Returns True when it wrote something."""
    if store.get_setting("sim_seeded") == "1":
        return False

    for ip, patch in ASSETS.items():
        device = store.find_device_by_ip(ip)
        if device is None:
            continue
        store.update_device(device.id, DevicePatch(**patch))

    for ip, from_holder, to_holder, note in HANDOVERS:
        device = store.find_device_by_ip(ip)
        if device is None:
            continue
        store.add_handover(HandoverCreate(device_id=device.id, to_holder=to_holder, note=note))

    _history(store)
    store.set_setting("sim_seeded", "1")
    return True


def _history(store: Store) -> None:
    """A few tickets that already happened, so downtime means something."""
    now = datetime.now(timezone.utc).replace(microsecond=0)

    # A printer that has been off since yesterday morning, still open.
    xerox = store.find_device_by_ip("10.20.0.51")
    if xerox is None:
        xerox = store.create_device(
            DeviceCreate(
                ip="10.20.0.51",
                kind="printer",
                hostname="STORE-VERSALINK",
                model="Xerox VersaLink C405",
                serial="XRC405-8830-114",
                location="Store room",
                holder="Operations",
                department="Operations",
                warranty_until="2027-09-30",
                notes="Registered by hand: it was switched off when the first scan ran.",
            )
        )
    opened = now - timedelta(hours=27, minutes=10)
    fault = store.open_fault(
        FaultCreate(
            device_id=xerox.id,
            title="Not answering after the power cut",
            detail="No link light on the switch port. Suspected PSU after the outage on Monday.",
            severity="high",
        )
    )
    # backdate the ticket, which is what a person would have done when logging it
    with store.db.session() as conn:
        conn.execute("UPDATE faults SET opened_at = ? WHERE id = ?", (opened.isoformat(), fault.id))

    # Two tickets that are already closed.
    epson = store.find_device_by_ip("10.20.0.12")
    if epson:
        closed = store.open_fault(
            FaultCreate(device_id=epson.id, title="Paper jam in tray 2",
                        detail="Jam cleared, tray 2 rollers cleaned.", severity="low"),
        )
        with store.db.session() as conn:
            conn.execute(
                "UPDATE faults SET status='closed', opened_at=?, closed_at=?, resolution=? WHERE id=?",
                ((now - timedelta(days=6, hours=3)).isoformat(),
                 (now - timedelta(days=6, hours=1, minutes=15)).isoformat(),
                 "Jam cleared, rollers cleaned and tested with 20 pages.", closed.id),
            )

    camera = store.find_device_by_ip("10.20.0.23")
    if camera:
        offline = store.open_fault(
            FaultCreate(device_id=camera.id, title="Camera offline overnight",
                        detail="PoE port flapped after a switch firmware update.", severity="medium"),
        )
        with store.db.session() as conn:
            conn.execute(
                "UPDATE faults SET status='closed', opened_at=?, closed_at=?, resolution=? WHERE id=?",
                ((now - timedelta(days=12, hours=9)).isoformat(),
                 (now - timedelta(days=12, hours=6, minutes=40)).isoformat(),
                 "PoE port re-enabled, camera stable since.", offline.id),
            )
