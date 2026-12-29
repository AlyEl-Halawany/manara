"""The two reports: an inventory a manager can open in Excel, and a technical
report a colleague can read before touching the network.

Both are generated from the database, so they always say the same thing the
dashboard says. Nothing here is a template with numbers pasted in: the tables
are built from the same rows the API serves.
"""

from __future__ import annotations

import csv
import html
import io
from datetime import datetime, timezone

from ..models import Device, Finding, Fault
from ..store import Store
from .faults import open_minutes

INVENTORY_COLUMNS = [
    "ip", "hostname", "kind", "model", "serial", "mac", "vendor", "location",
    "holder", "department", "warranty_until", "status", "uptime_pct",
    "open_faults", "open_findings", "last_seen",
]

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def inventory_rows(store: Store) -> list[dict]:
    rows = []
    for device in store.list_devices():
        detail = store.get_device(device.id)
        assert detail is not None
        rows.append(
            {
                "ip": device.ip,
                "hostname": device.hostname or "",
                "kind": device.kind,
                "model": device.model or "",
                "serial": device.serial or "",
                "mac": device.mac or "",
                "vendor": device.vendor or "",
                "location": device.location or "",
                "holder": device.holder or "",
                "department": device.department or "",
                "warranty_until": device.warranty_until or "",
                "status": "up" if device.is_up else "down",
                "uptime_pct": "" if detail.uptime_pct is None else detail.uptime_pct,
                "open_faults": sum(1 for fault in detail.faults if fault.status == "open"),
                "open_findings": sum(1 for f in detail.findings if f.status == "open"),
                "last_seen": device.last_seen,
            }
        )
    return rows


def inventory_csv(store: Store) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=INVENTORY_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in inventory_rows(store):
        writer.writerow(row)
    return buffer.getvalue()


def _table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |")
    return "\n".join(lines)


def _findings(store: Store) -> list[Finding]:
    findings = [f for f in store.list_findings(status="open")]
    return sorted(findings, key=lambda f: (SEVERITY_ORDER.get(f.severity, 3), f.code))


def technical_report(store: Store) -> str:
    """A plain Markdown report: what was scanned, what is there, what is wrong."""
    summary = store.summary()
    last = summary.last_scan
    generated = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    devices = store.list_devices()
    findings = _findings(store)
    open_faults = store.list_faults(status="open")

    parts: list[str] = []
    parts.append("# Network device report")
    parts.append("")
    parts.append(f"Generated {generated} by Manara.")
    parts.append("")
    parts.append("## Scope and method")
    parts.append("")
    if last:
        parts.append(
            f"Last scan: {last.started_at} to {last.finished_at or 'still running'}, "
            f"target `{last.target}`, mode `{last.mode}`. {last.hosts_seen} hosts answered."
        )
    else:
        parts.append("No scan has been run yet. Device records come from manual registration.")
    parts.append("")
    parts.append(
        "Each host was swept for TCP ports, then identified with IPP and SNMP on printers "
        "and ONVIF and RTSP on cameras. The checks are read-only: nothing was changed on any "
        "device. Default credentials were tried only against camera web interfaces, using the "
        "public factory-default list every vendor publishes."
    )
    parts.append("")
    parts.append("## Fleet")
    parts.append("")
    parts.append(
        f"{summary.devices} devices: {summary.printers} printers, {summary.cameras} cameras, "
        f"{summary.hosts} other hosts. {summary.down} not answering. "
        f"{summary.open_faults} open fault tickets, {summary.open_findings} open findings "
        f"({summary.high_findings} high severity)."
    )
    parts.append("")
    parts.append(
        _table(
            ["IP", "Host", "Type", "Model", "Location", "Holder", "Status", "Uptime"],
            [
                [
                    device.ip,
                    device.hostname or "-",
                    device.kind,
                    device.model or "-",
                    device.location or "-",
                    device.holder or "-",
                    "up" if device.is_up else "down",
                    f"{store.uptime_pct(device.id) or 0}%",
                ]
                for device in devices
            ],
        )
    )
    parts.append("")
    parts.append("## Security findings")
    parts.append("")
    if findings:
        parts.append(_table(
            ["Code", "Severity", "Device", "Finding", "Evidence"],
            [
                [f.code, f.severity, f.device_label or "-", f.title, f.evidence or ""]
                for f in findings
            ],
        ))
        parts.append("")
        for finding in findings:
            parts.append(f"**{finding.code} {finding.title}** ({finding.severity})")
            parts.append("")
            parts.append(f"- Evidence: {finding.evidence}")
            parts.append(f"- Fix: {finding.remediation}")
            parts.append("")
    else:
        parts.append("No open findings.")
        parts.append("")
    parts.append("## Availability and faults")
    parts.append("")
    if open_faults:
        parts.append(_table(
            ["Device", "Opened", "Severity", "Title", "Open for"],
            [
                [
                    fault.device_label or str(fault.device_id),
                    fault.opened_at,
                    fault.severity,
                    fault.title,
                    f"{open_minutes(fault)} min",
                ]
                for fault in open_faults
            ],
        ))
    else:
        parts.append("No open fault tickets.")
    parts.append("")
    parts.append("## What this report does not cover")
    parts.append("")
    parts.append(
        "- Only TCP ports in Manara's probe list were checked. UDP services other than SNMP and "
        "WS-Discovery are not scanned.\n"
        "- Only factory-default credentials were tried. A weak but changed password is not caught.\n"
        "- Devices behind a separate VLAN, or switched off during the scan, are invisible.\n"
        "- Firmware versions are read where a device reports them, but they are not checked "
        "against a vulnerability database."
    )
    parts.append("")
    return "\n".join(parts)


def technical_html(store: Store) -> str:
    """The same report as a printable page, for people who do not read Markdown."""
    summary = store.summary()
    devices = store.list_devices()
    findings = _findings(store)
    open_faults = store.list_faults(status="open")
    escape = html.escape
    generated = datetime.now(timezone.utc).replace(microsecond=0).strftime("%d %b %Y, %H:%M UTC")

    def table(headers: list[str], rows: list[list[str]], klass: str = "") -> str:
        head = "".join(f"<th>{escape(str(h))}</th>" for h in headers)
        body = "".join(
            "<tr>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in row) + "</tr>"
            for row in rows
        )
        return f'<table class="{klass}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'

    device_rows = [
        [
            d.ip, d.hostname or "-", d.kind, d.model or "-", d.location or "-",
            d.holder or "-", "up" if d.is_up else "down",
        ]
        for d in devices
    ]
    finding_rows = [
        [f.code, f.severity.upper(), f.device_label or "-", f.title, f.evidence or ""]
        for f in findings
    ]
    fault_rows = [
        [f.device_label or str(f.device_id), f.opened_at, f.severity, f.title, f"{open_minutes(f)} min"]
        for f in open_faults
    ]

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Network device report</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif;
         margin: 40px auto; max-width: 960px; color: #1a1d21; line-height: 1.5; }}
  h1 {{ font-size: 26px; margin-bottom: 4px; }}
  h2 {{ font-size: 17px; margin-top: 32px; border-bottom: 1px solid #d8dde3; padding-bottom: 6px; }}
  .meta {{ color: #667085; font-size: 13px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 13px; }}
  th {{ text-align: left; background: #f2f4f7; font-weight: 600; }}
  th, td {{ border: 1px solid #dfe3e8; padding: 6px 8px; vertical-align: top; }}
  td:first-child {{ white-space: nowrap; }}
  .high {{ color: #b42318; font-weight: 600; }}
  ul {{ padding-left: 20px; }}
  @media print {{ body {{ margin: 0; }} h2 {{ page-break-after: avoid; }} }}
</style></head><body>
<h1>Network device report</h1>
<p class="meta">Generated {generated} by Manara. {summary.devices} devices,
{summary.printers} printers, {summary.cameras} cameras, {summary.hosts} other hosts.</p>

<h2>Scope and method</h2>
<p>Hosts were swept for TCP ports, then identified with IPP and SNMP on printers and
ONVIF and RTSP on cameras. Every check is read-only. Default credentials were tried only
against camera web interfaces, from the public factory-default list.</p>

<h2>Fleet</h2>
{table(["IP", "Host", "Type", "Model", "Location", "Holder", "Status"], device_rows)}

<h2>Security findings</h2>
{f'<p>No open findings.</p>' if not finding_rows else table(["Code", "Severity", "Device", "Finding", "Evidence"], finding_rows)}

<h2>Availability and faults</h2>
{f'<p>No open fault tickets.</p>' if not fault_rows else table(["Device", "Opened", "Severity", "Title", "Open for"], fault_rows)}

<h2>What this report does not cover</h2>
<ul>
  <li>Only the TCP ports in Manara's probe list were checked; UDP services other than SNMP and WS-Discovery are not scanned.</li>
  <li>Only factory-default credentials were tried. A weak but changed password is not caught.</li>
  <li>Devices on another VLAN, or switched off during the scan, are invisible.</li>
  <li>Firmware is read where a device reports it, but it is not checked against a vulnerability database.</li>
</ul>
</body></html>"""


def fault_log_csv(store: Store) -> str:
    """The ticket history, for anyone who wants it in a spreadsheet."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["id", "device", "title", "severity", "status", "opened_at", "closed_at",
                     "open_minutes", "resolution", "opened_by"])
    for fault in store.list_faults():
        writer.writerow([
            fault.id, fault.device_label or fault.device_id, fault.title, fault.severity,
            fault.status, fault.opened_at, fault.closed_at or "", open_minutes(fault),
            fault.resolution or "", fault.opened_by,
        ])
    return buffer.getvalue()
