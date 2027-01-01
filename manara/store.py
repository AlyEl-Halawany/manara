"""All SQL lives here. The API, the scanner and the reports read the database
through this class, so there is one place to look when a query misbehaves."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from .db import Database
from .models import (
    Device,
    DeviceCreate,
    DeviceDetail,
    DevicePatch,
    Fault,
    FaultCreate,
    Finding,
    FindingPatch,
    Handover,
    HandoverCreate,
    Scan,
    Service,
    Summary,
)


def now_iso() -> str:
    """One timestamp format everywhere: UTC, seconds, sortable as text."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _row_to_device(row: sqlite3.Row) -> Device:
    data = dict(row)
    data["is_up"] = bool(data.get("is_up", 1))
    return Device(**data)


def _row_to_fault(row: sqlite3.Row) -> Fault:
    data = dict(row)
    label = data.pop("device_label", None)
    fault = Fault(**{k: v for k, v in data.items() if k in Fault.model_fields})
    fault.device_label = label
    return fault


class Store:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ devices

    def list_devices(
        self,
        kind: Optional[str] = None,
        query: Optional[str] = None,
        up: Optional[bool] = None,
    ) -> list[Device]:
        sql = "SELECT * FROM devices WHERE 1=1"
        params: list[Any] = []
        if kind:
            sql += " AND kind = ?"
            params.append(kind)
        if up is not None:
            sql += " AND is_up = ?"
            params.append(1 if up else 0)
        if query:
            like = f"%{query.lower()}%"
            sql += (
                " AND (lower(ip) LIKE ? OR lower(coalesce(hostname,'')) LIKE ?"
                " OR lower(coalesce(model,'')) LIKE ? OR lower(coalesce(holder,'')) LIKE ?"
                " OR lower(coalesce(location,'')) LIKE ? OR coalesce(serial,'') LIKE ?)"
            )
            params.extend([like] * 6)
        sql += " ORDER BY kind, ip"
        return [_row_to_device(r) for r in self.db.all(sql, tuple(params))]

    def get_device(self, device_id: int) -> Optional[DeviceDetail]:
        row = self.db.one("SELECT * FROM devices WHERE id = ?", (device_id,))
        if row is None:
            return None
        device = _row_to_device(row)
        detail = DeviceDetail(**device.model_dump())
        detail.services = [
            Service(**dict(r))
            for r in self.db.all(
                "SELECT port, proto, service, detail, first_seen, last_seen"
                " FROM services WHERE device_id = ? ORDER BY port",
                (device_id,),
            )
        ]
        detail.faults = self.list_faults(device_id=device_id)
        detail.handovers = [
            Handover(**dict(r))
            for r in self.db.all(
                "SELECT * FROM handovers WHERE device_id = ? ORDER BY at DESC", (device_id,)
            )
        ]
        detail.findings = self.list_findings(device_id=device_id)
        detail.uptime_pct = self.uptime_pct(device_id)
        detail.downtime_minutes = self.downtime_minutes(device_id)
        return detail

    def uptime_pct(self, device_id: int) -> Optional[float]:
        row = self.db.one(
            "SELECT count(*) AS n, coalesce(sum(up),0) AS up FROM checks WHERE device_id = ?",
            (device_id,),
        )
        if not row or not row["n"]:
            return None
        return round(100.0 * row["up"] / row["n"], 1)

    def downtime_minutes(self, device_id: int) -> int:
        """Total time in fault, summed over every ticket, closed or still open."""
        total = 0.0
        now = datetime.now(timezone.utc)
        for row in self.db.all("SELECT opened_at, closed_at FROM faults WHERE device_id = ?", (device_id,)):
            start = datetime.fromisoformat(row["opened_at"])
            end = datetime.fromisoformat(row["closed_at"]) if row["closed_at"] else now
            total += max(0.0, (end - start).total_seconds())
        return int(total // 60)

    def find_device_by_ip(self, ip: str) -> Optional[Device]:
        row = self.db.one("SELECT * FROM devices WHERE ip = ?", (ip,))
        return _row_to_device(row) if row else None

    def upsert_discovered(self, host: dict, at: str) -> tuple[int, bool]:
        """Insert a device the scanner just found, or refresh the one already there.

        Discovery only ever writes the fields it can observe. Location, holder,
        warranty and notes belong to a person and are never overwritten.
        """
        existing = self.find_device_by_ip(host["ip"])
        if existing is None:
            with self.db.session() as conn:
                cur = conn.execute(
                    "INSERT INTO devices (ip, mac, hostname, vendor, kind, model, serial,"
                    " firmware, source, first_seen, last_seen, is_up, latency_ms)"
                    " VALUES (?,?,?,?,?,?,?,?,'discovered',?,?,1,?)",
                    (
                        host["ip"],
                        host.get("mac"),
                        host.get("hostname"),
                        host.get("vendor"),
                        host.get("kind", "unknown"),
                        host.get("model"),
                        host.get("serial"),
                        host.get("firmware"),
                        at,
                        at,
                        host.get("latency_ms"),
                    ),
                )
                return int(cur.lastrowid), True
        with self.db.session() as conn:
            conn.execute(
                "UPDATE devices SET mac = coalesce(?, mac), hostname = coalesce(?, hostname),"
                " vendor = coalesce(?, vendor), model = coalesce(?, model),"
                " serial = coalesce(?, serial), firmware = coalesce(?, firmware),"
                " kind = CASE WHEN ? <> 'unknown' THEN ? ELSE kind END,"
                " last_seen = ?, is_up = 1, latency_ms = ? WHERE id = ?",
                (
                    host.get("mac"),
                    host.get("hostname"),
                    host.get("vendor"),
                    host.get("model"),
                    host.get("serial"),
                    host.get("firmware"),
                    host.get("kind", "unknown"),
                    host.get("kind", "unknown"),
                    at,
                    host.get("latency_ms"),
                    existing.id,
                ),
            )
        return existing.id, False

    def record_service(self, device_id: int, port: int, proto: str, service: Optional[str],
                       detail: Optional[str], at: str) -> None:
        with self.db.session() as conn:
            conn.execute(
                "INSERT INTO services (device_id, port, proto, service, detail, first_seen, last_seen)"
                " VALUES (?,?,?,?,?,?,?)"
                " ON CONFLICT(device_id, port, proto) DO UPDATE SET"
                " service = coalesce(excluded.service, services.service),"
                " detail = coalesce(excluded.detail, services.detail), last_seen = excluded.last_seen",
                (device_id, port, proto, service, detail, at, at),
            )

    def forget_services(self, device_id: int, keep: Iterable[int]) -> None:
        """Drop ports that stopped answering, so the page shows today's truth."""
        keep = list(keep)
        with self.db.session() as conn:
            if keep:
                marks = ",".join("?" * len(keep))
                conn.execute(
                    f"DELETE FROM services WHERE device_id = ? AND port NOT IN ({marks})",
                    (device_id, *keep),
                )
            else:
                conn.execute("DELETE FROM services WHERE device_id = ?", (device_id,))

    def record_check(self, device_id: int, scan_id: Optional[int], at: str, up: bool,
                     latency_ms: Optional[float]) -> None:
        with self.db.session() as conn:
            conn.execute(
                "INSERT INTO checks (device_id, scan_id, at, up, latency_ms) VALUES (?,?,?,?,?)",
                (device_id, scan_id, at, 1 if up else 0, latency_ms),
            )
            conn.execute(
                "UPDATE devices SET is_up = ?, last_seen = CASE WHEN ? THEN ? ELSE last_seen END,"
                " latency_ms = coalesce(?, latency_ms) WHERE id = ?",
                (1 if up else 0, 1 if up else 0, at, latency_ms, device_id),
            )

    def update_device(self, device_id: int, patch: DevicePatch) -> Optional[DeviceDetail]:
        fields = {k: v for k, v in patch.model_dump().items() if v is not None}
        if fields:
            sets = ", ".join(f"{k} = ?" for k in fields)
            with self.db.session() as conn:
                conn.execute(f"UPDATE devices SET {sets} WHERE id = ?", (*fields.values(), device_id))
        return self.get_device(device_id)

    def create_device(self, payload: DeviceCreate) -> DeviceDetail:
        at = now_iso()
        with self.db.session() as conn:
            cur = conn.execute(
                "INSERT INTO devices (ip, mac, hostname, kind, model, serial, location, holder,"
                " department, warranty_until, notes, source, first_seen, last_seen, is_up)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,'registered',?,?,0)",
                (
                    payload.ip, payload.mac, payload.hostname, payload.kind, payload.model,
                    payload.serial, payload.location, payload.holder, payload.department,
                    payload.warranty_until, payload.notes, at, at,
                ),
            )
            device_id = int(cur.lastrowid)
        detail = self.get_device(device_id)
        assert detail is not None
        return detail

    def delete_device(self, device_id: int) -> bool:
        with self.db.session() as conn:
            cur = conn.execute("DELETE FROM devices WHERE id = ?", (device_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------- faults

    def list_faults(self, status: Optional[str] = None, device_id: Optional[int] = None) -> list[Fault]:
        sql = (
            "SELECT f.*, coalesce(d.hostname || ' / ' || d.ip, d.ip) AS device_label FROM faults f"
            " JOIN devices d ON d.id = f.device_id WHERE 1=1"
        )
        params: list[Any] = []
        if status:
            sql += " AND f.status = ?"
            params.append(status)
        if device_id is not None:
            sql += " AND f.device_id = ?"
            params.append(device_id)
        sql += " ORDER BY f.status = 'closed', f.opened_at DESC"
        return [_row_to_fault(r) for r in self.db.all(sql, tuple(params))]

    def open_fault(self, payload: FaultCreate, opened_by: str = "manual") -> Fault:
        at = now_iso()
        with self.db.session() as conn:
            cur = conn.execute(
                "INSERT INTO faults (device_id, title, detail, severity, status, opened_at, opened_by)"
                " VALUES (?,?,?,?,'open',?,?)",
                (payload.device_id, payload.title, payload.detail, payload.severity, at, opened_by),
            )
            fault_id = int(cur.lastrowid)
        return self._fault(fault_id)

    def close_fault(self, fault_id: int, resolution: str) -> Optional[Fault]:
        """Close an open ticket. Returns None when there is no such ticket.

        The WHERE clause keeps a second close from moving closed_at, so the
        downtime of a ticket cannot change once it has been closed.
        """
        with self.db.session() as conn:
            conn.execute(
                "UPDATE faults SET status = 'closed', closed_at = ?, resolution = ?"
                " WHERE id = ? AND status = 'open'",
                (now_iso(), resolution, fault_id),
            )
        return self.get_fault(fault_id)

    def get_fault(self, fault_id: int) -> Optional[Fault]:
        row = self.db.one(
            "SELECT f.*, coalesce(d.hostname || ' / ' || d.ip, d.ip) AS device_label FROM faults f"
            " JOIN devices d ON d.id = f.device_id WHERE f.id = ?",
            (fault_id,),
        )
        return _row_to_fault(row) if row else None

    def auto_close_faults(self, device_id: int, resolution: str) -> int:
        with self.db.session() as conn:
            cur = conn.execute(
                "UPDATE faults SET status = 'closed', closed_at = ?, resolution = ?"
                " WHERE device_id = ? AND status = 'open' AND opened_by = 'scanner'",
                (now_iso(), resolution, device_id),
            )
            return cur.rowcount

    def _fault(self, fault_id: int) -> Fault:
        row = self.db.one(
            "SELECT f.*, coalesce(d.hostname || ' / ' || d.ip, d.ip) AS device_label FROM faults f"
            " JOIN devices d ON d.id = f.device_id WHERE f.id = ?",
            (fault_id,),
        )
        assert row is not None
        return _row_to_fault(row)

    # ---------------------------------------------------------------- handovers

    def add_handover(self, payload: HandoverCreate) -> Handover:
        at = now_iso()
        with self.db.session() as conn:
            device = conn.execute("SELECT holder FROM devices WHERE id = ?", (payload.device_id,)).fetchone()
            from_holder = device["holder"] if device else None
            cur = conn.execute(
                "INSERT INTO handovers (device_id, from_holder, to_holder, at, note) VALUES (?,?,?,?,?)",
                (payload.device_id, from_holder, payload.to_holder, at, payload.note),
            )
            conn.execute("UPDATE devices SET holder = ? WHERE id = ?", (payload.to_holder, payload.device_id))
            handover_id = int(cur.lastrowid)
        row = self.db.one("SELECT * FROM handovers WHERE id = ?", (handover_id,))
        assert row is not None
        return Handover(**dict(row))

    # ----------------------------------------------------------------- findings

    def record_finding(self, device_id: int, code: str, title: str, severity: str,
                       evidence: str, remediation: str, scan_id: Optional[int]) -> bool:
        """Insert a finding, or refresh the open one for the same device and code.

        Returns True when this is a new finding, so the scan can count it.
        """
        at = now_iso()
        existing = self.db.one(
            "SELECT id FROM findings WHERE device_id = ? AND code = ? AND status <> 'fixed'",
            (device_id, code),
        )
        if existing:
            with self.db.session() as conn:
                conn.execute(
                    "UPDATE findings SET last_seen = ?, evidence = ?, scan_id = ? WHERE id = ?",
                    (at, evidence, scan_id, existing["id"]),
                )
            return False
        with self.db.session() as conn:
            conn.execute(
                "INSERT INTO findings (device_id, scan_id, code, title, severity, evidence,"
                " remediation, status, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,'open',?,?)",
                (device_id, scan_id, code, title, severity, evidence, remediation, at, at),
            )
        return True

    def resolve_missing_findings(self, device_id: int, still_present: Iterable[str]) -> int:
        """Findings that were true last scan and are not true now become fixed."""
        present = list(still_present)
        with self.db.session() as conn:
            if present:
                marks = ",".join("?" * len(present))
                cur = conn.execute(
                    f"UPDATE findings SET status = 'fixed' WHERE device_id = ? AND status = 'open'"
                    f" AND code NOT IN ({marks})",
                    (device_id, *present),
                )
            else:
                cur = conn.execute(
                    "UPDATE findings SET status = 'fixed' WHERE device_id = ? AND status = 'open'",
                    (device_id,),
                )
            return cur.rowcount

    def list_findings(self, status: Optional[str] = None, device_id: Optional[int] = None) -> list[Finding]:
        sql = (
            "SELECT f.*, coalesce(d.hostname || ' / ' || d.ip, d.ip) AS device_label FROM findings f"
            " LEFT JOIN devices d ON d.id = f.device_id WHERE 1=1"
        )
        params: list[Any] = []
        if status:
            sql += " AND f.status = ?"
            params.append(status)
        if device_id is not None:
            sql += " AND f.device_id = ?"
            params.append(device_id)
        sql += " ORDER BY CASE f.severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, f.last_seen DESC"
        return [Finding(**dict(r)) for r in self.db.all(sql, tuple(params))]

    def set_finding_status(self, finding_id: int, patch: FindingPatch) -> Optional[Finding]:
        with self.db.session() as conn:
            conn.execute("UPDATE findings SET status = ? WHERE id = ?", (patch.status, finding_id))
        row = self.db.one(
            "SELECT f.*, coalesce(d.hostname || ' / ' || d.ip, d.ip) AS device_label FROM findings f"
            " LEFT JOIN devices d ON d.id = f.device_id WHERE f.id = ?",
            (finding_id,),
        )
        return Finding(**dict(row)) if row else None

    # -------------------------------------------------------------------- scans

    def start_scan(self, target: str, mode: str) -> int:
        with self.db.session() as conn:
            cur = conn.execute(
                "INSERT INTO scans (started_at, target, mode, status) VALUES (?,?,?,'running')",
                (now_iso(), target, mode),
            )
            return int(cur.lastrowid)

    def finish_scan(self, scan_id: int, hosts_seen: int, devices_new: int,
                    status: str = "done", error: Optional[str] = None) -> None:
        with self.db.session() as conn:
            conn.execute(
                "UPDATE scans SET finished_at = ?, hosts_seen = ?, devices_new = ?,"
                " status = ?, error = ? WHERE id = ?",
                (now_iso(), hosts_seen, devices_new, status, error, scan_id),
            )

    def list_scans(self, limit: int = 20) -> list[Scan]:
        return [Scan(**dict(r)) for r in self.db.all("SELECT * FROM scans ORDER BY id DESC LIMIT ?", (limit,))]

    def last_scan(self) -> Optional[Scan]:
        row = self.db.one("SELECT * FROM scans ORDER BY id DESC LIMIT 1")
        return Scan(**dict(row)) if row else None

    # ------------------------------------------------------------------ summary

    def summary(self) -> Summary:
        def count(sql: str, params: tuple = ()) -> int:
            row = self.db.one(sql, params)
            return int(row[0]) if row else 0

        return Summary(
            devices=count("SELECT count(*) FROM devices"),
            printers=count("SELECT count(*) FROM devices WHERE kind = 'printer'"),
            cameras=count("SELECT count(*) FROM devices WHERE kind = 'camera'"),
            hosts=count("SELECT count(*) FROM devices WHERE kind = 'host'"),
            down=count("SELECT count(*) FROM devices WHERE is_up = 0"),
            open_faults=count("SELECT count(*) FROM faults WHERE status = 'open'"),
            open_findings=count("SELECT count(*) FROM findings WHERE status = 'open'"),
            high_findings=count(
                "SELECT count(*) FROM findings WHERE status = 'open' AND severity = 'high'"
            ),
            last_scan=self.last_scan(),
        )

    # ----------------------------------------------------------------- settings

    def get_setting(self, key: str) -> Optional[str]:
        row = self.db.one("SELECT value FROM settings WHERE key = ?", (key,))
        return row["value"] if row else None

    def set_setting(self, key: str, value: str) -> None:
        with self.db.session() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?,?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
