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

# A cell that starts with one of these is a formula to Excel and LibreOffice,
# so a device location of =HYPERLINK("http://...") would be executed by the
# reader of the report rather than shown to them. Prefixing a quote keeps the
# text visible and stops it being evaluated.
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(value):
    """Defuse a spreadsheet formula in a text cell."""
    if isinstance(value, str) and value.startswith(FORMULA_START):
        return "'" + value
    return value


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
        writer.writerow({key: csv_cell(value) for key, value in row.items()})
    return buffer.getvalue()


def _uptime(value) -> str:
    """A device with no availability samples has no uptime, which is not 0%."""
    return "-" if value is None else f"{value}%"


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
                    _uptime(store.uptime_pct(device.id)),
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

    def table(headers: list[str], rows: list[list[str]], klass: str = "", cell_class=None) -> str:
        head = "".join(f"<th>{escape(str(h))}</th>" for h in headers)
        body = "".join(
            "<tr>"
            + "".join(
                f'<td class="{cell_class(index, cell)}">{escape(str(cell))}</td>'
                if cell_class and cell_class(index, cell)
                else f"<td>{escape(str(cell))}</td>"
                for index, cell in enumerate(row)
            )
            + "</tr>"
            for row in rows
        )
        return f'<table class="{klass}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'

    def severity_class(index: int, cell) -> str:
        if index != 1:
            return ""
        return "sev " + str(cell).lower()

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
  :root {{
    --ink: #16181a; --ink-2: #4e5459; --ink-3: #767d84;
    --rule: #e3e4e6; --rule-soft: #eff0f1;
  }}
  body {{
    font-family: -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    margin: 0 auto; max-width: 900px; padding: 56px 40px 88px;
    color: var(--ink); font-size: 14px; line-height: 1.6;
    -webkit-font-smoothing: antialiased;
  }}
  .mark {{ font-size: 10.5px; letter-spacing: 0.16em; text-transform: uppercase; color: var(--ink-3); margin-bottom: 16px; }}
  h1 {{ font-size: 26px; font-weight: 600; letter-spacing: -0.018em; margin: 0 0 8px; }}
  .meta {{ color: var(--ink-3); font-size: 12.5px; margin: 0; }}
  h2 {{
    font-size: 10.5px; letter-spacing: 0.15em; text-transform: uppercase; color: var(--ink-3);
    font-weight: 600; border-bottom: 1px solid var(--rule); padding-bottom: 8px; margin: 44px 0 0;
  }}
  p {{ margin: 14px 0 0; color: var(--ink-2); }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 16px; font-size: 12.5px; }}
  th {{
    text-align: left; font-size: 10.5px; letter-spacing: 0.12em; text-transform: uppercase;
    color: var(--ink-3); font-weight: 600; padding: 0 14px 9px; border-bottom: 1px solid var(--rule);
  }}
  th:first-child {{ padding-left: 0; }}
  td {{ padding: 10px 14px; border-bottom: 1px solid var(--rule-soft); vertical-align: top; }}
  td:first-child {{ padding-left: 0; }}
  .mono {{ font-family: ui-monospace, "SFMono-Regular", "DejaVu Sans Mono", Menlo, Consolas, monospace; font-size: 11.5px; white-space: nowrap; }}
  td.sev {{ font-size: 10.5px; letter-spacing: 0.1em; text-transform: uppercase; white-space: nowrap; }}
  td.sev.high {{ color: #a0382c; }}
  td.sev.medium {{ color: #8a6320; }}
  td.sev.low {{ color: #39586f; }}
  ul {{ margin: 14px 0 0; padding-left: 18px; color: var(--ink-2); font-size: 13px; }}
  li {{ margin-bottom: 6px; }}
  @media print {{
    body {{ padding: 0; max-width: none; }}
    h2 {{ page-break-after: avoid; }}
    tr {{ page-break-inside: avoid; }}
  }}
</style></head><body>
<div class="mark">Manara</div>
<h1>Network device report</h1>
<p class="meta">Generated {generated}. {summary.devices} devices,
{summary.printers} printers, {summary.cameras} cameras, {summary.hosts} other hosts.</p>

<h2>Scope and method</h2>
<p>Hosts were swept for TCP ports, then identified with IPP and SNMP on printers and
ONVIF and RTSP on cameras. Every check is read-only. Default credentials were tried only
against camera web interfaces, from the public factory-default list.</p>

<h2>Fleet</h2>
{table(["IP", "Host", "Type", "Model", "Location", "Holder", "Status"], device_rows, cell_class=lambda i, c: "mono" if i == 0 else "")}

<h2>Security findings</h2>
{f'<p>No open findings.</p>' if not finding_rows else table(["Code", "Severity", "Device", "Finding", "Evidence"], finding_rows, cell_class=lambda i, c: "mono" if i == 0 else severity_class(i, c))}

<h2>Availability and faults</h2>
{f'<p>No open fault tickets.</p>' if not fault_rows else table(["Device", "Opened", "Severity", "Title", "Open for"], fault_rows, cell_class=lambda i, c: "mono" if i == 0 else "")}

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
            csv_cell(fault.id), csv_cell(fault.device_label or fault.device_id),
            csv_cell(fault.title), csv_cell(fault.severity), csv_cell(fault.status),
            csv_cell(fault.opened_at), csv_cell(fault.closed_at or ""),
            csv_cell(open_minutes(fault)), csv_cell(fault.resolution or ""),
            csv_cell(fault.opened_by),
        ])
    return buffer.getvalue()
