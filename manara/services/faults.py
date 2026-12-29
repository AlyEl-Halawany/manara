"""Fault arithmetic: how long a device was down, and what is still open."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from ..models import Fault
from ..store import Store


def open_minutes(fault: Fault, at: Optional[datetime] = None) -> int:
    """Minutes a ticket has been open, whether or not it is closed yet."""
    start = datetime.fromisoformat(fault.opened_at)
    end = datetime.fromisoformat(fault.closed_at) if fault.closed_at else (at or datetime.now(timezone.utc))
    return max(0, int((end - start).total_seconds() // 60))


def fleet_downtime(store: Store) -> dict:
    """Downtime per device and in total, from the ticket history."""
    devices = {device.id: device for device in store.list_devices()}
    per_device: dict[str, int] = {}
    total = 0
    for fault in store.list_faults():
        minutes = open_minutes(fault)
        total += minutes
        label = devices[fault.device_id].hostname or devices[fault.device_id].ip if fault.device_id in devices else "removed"
        per_device[label] = per_device.get(label, 0) + minutes
    return {"total_minutes": total, "per_device": per_device}


def open_faults_by_device(store: Store) -> dict[int, int]:
    counts: dict[int, int] = {}
    for fault in store.list_faults(status="open"):
        counts[fault.device_id] = counts.get(fault.device_id, 0) + 1
    return counts
