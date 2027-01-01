"""The reports leave the tool: they are opened in Excel and in a browser.

These tests are about the cells themselves, not the layout: what a spreadsheet
does with a value that looks like a formula, and what the report says about a
device it has never checked.
"""

import csv
import io

from manara.models import DeviceCreate, FaultCreate
from manara.services import reports


def _inventory(store) -> dict[str, dict]:
    rows = list(csv.DictReader(io.StringIO(reports.inventory_csv(store))))
    return {row["ip"]: row for row in rows}


def test_a_formula_in_a_cell_is_not_left_for_the_spreadsheet_to_run(store):
    store.create_device(
        DeviceCreate(
            ip="10.0.0.5",
            kind="printer",
            location='=HYPERLINK("http://example.invalid/x","click")',
            holder="+SUM(1)",
        )
    )
    row = _inventory(store)["10.0.0.5"]
    assert row["location"] == '\'=HYPERLINK("http://example.invalid/x","click")'
    assert row["holder"] == "'+SUM(1)"


def test_ordinary_values_are_written_untouched(store):
    store.create_device(
        DeviceCreate(ip="10.0.0.6", kind="camera", location="Server room", holder="IT")
    )
    row = _inventory(store)["10.0.0.6"]
    assert row["location"] == "Server room"
    assert row["holder"] == "IT"


def test_the_fault_log_escapes_titles_too(store):
    device = store.create_device(DeviceCreate(ip="10.0.0.7", kind="printer"))
    store.open_fault(FaultCreate(device_id=device.id, title="=1+1"))
    rows = list(csv.DictReader(io.StringIO(reports.fault_log_csv(store))))
    assert rows[0]["title"] == "'=1+1"


def test_a_device_that_was_never_checked_has_no_uptime(store):
    store.create_device(DeviceCreate(ip="10.0.0.8", kind="printer"))
    markdown = reports.technical_report(store)
    row = next(line for line in markdown.splitlines() if line.startswith("| 10.0.0.8 |"))
    assert row.split("|")[-2].strip() == "-"
