# Manara defect log

Every entry below was reproduced against the running application on 1 January 2027
before it was written down. Nothing here was found by reading the code and guessing: the
steps to reproduce are the steps that were actually run, and the actual result is what
the tool actually answered.

Environment: Linux, Python 3.10.12, SQLite, app on `127.0.0.1:8099`, simulator fleet on
`10.20.0.0/24`. Status values: **fixed** (fix merged to `main`, retest recorded),
**open** (still wrong, with the reason), **accepted** (not going to change, with the
reason).

## Summary

| ID | Title | Severity | Area | Status |
| --- | --- | --- | --- | --- |
| DEF-01 | Closing a ticket that does not exist returns 500 | High | Faults / API | fixed |
| DEF-02 | Handover rejects a body without `device_id`, although the path has it | Medium | Devices / API | fixed |
| DEF-03 | A device can be registered against a string that is not an address | Medium | Devices / API | fixed |
| DEF-04 | Report CSVs write spreadsheet formulas as formulas | Medium | Reports | fixed |
| DEF-05 | A fault ticket with an empty title is accepted | Low | Faults / API | fixed |
| DEF-06 | A device that was never checked is reported at 0% uptime | Low | Reports | fixed |
| DEF-07 | The device sheet renders "-%" when there is no uptime | Low | Dashboard | fixed |
| DEF-08 | Starting a scan that is already running fails silently | Low | Dashboard | fixed |
| DEF-09 | Closing a closed ticket returns 200 and drops the new resolution | Low | Faults / API | fixed |

No defects were found in the scan pipeline itself, in the finding lifecycle, in the
Markdown and HTML reports' escaping, or in the CLI. What was covered there is listed at
the end of this file.

## DEF-01 Closing a ticket that does not exist returns 500

- **Severity:** High. A normal client mistake produces a server error, and the log fills
  with tracebacks instead of a 404.
- **Area:** `POST /api/faults/{id}/close`
- **Steps to reproduce:**
  1. Start the app.
  2. `POST /api/faults/9999/close` with `{"resolution":"n/a"}`.
- **Expected:** 404, "No such fault".
- **Actual:** `500 Internal Server Error`, and an `AssertionError` in the traceback. The
  store's `close_fault` handed the id to a helper that asserts the row exists.
- **Fix:** the store looks the ticket up and returns nothing when it is not there; the
  endpoint answers 404. Regression test:
  `test_closing_a_ticket_that_does_not_exist_is_a_404`.
- **Retest:** `POST /api/faults/9999/close` returns 404 with `{"detail":"No such fault"}`.

## DEF-02 Handover rejects a body without `device_id`

- **Severity:** Medium. The endpoint takes the device from the path, then demanded the
  same id again in the body. Any client written against the route gets a 422.
- **Area:** `POST /api/devices/{id}/handover`
- **Steps to reproduce:**
  1. Pick a device, `POST /api/devices/{id}/handover` with `{"to_holder":"Facilities"}`.
- **Expected:** 201, handover recorded.
- **Actual:** `422`, `body.device_id Field required`. The dashboard escaped it only
  because it sends `device_id` in the body as well; the existing test did the same, which
  is why the suite never caught it.
- **Fix:** `HandoverCreate.device_id` is optional and the path is authoritative.
  Regression test: `test_handover_does_not_need_the_device_id_in_the_body`.
- **Retest:** 201, `from_holder` taken from the device, holder updated.

## DEF-03 A device can be registered against something that is not an address

- **Severity:** Medium. Discovery, downtime, the live scan's "missing device" pass and
  every report key off the address; a row that holds `not-an-ip` can never match anything
  and cannot be found by a scan.
- **Area:** `POST /api/devices`
- **Steps to reproduce:**
  1. `POST /api/devices` with `{"ip":"not-an-ip","kind":"printer"}`.
- **Expected:** 422 naming the field.
- **Actual:** 201, and the row was stored with the text as its address. `10.20.0.256` and
  `10.20.0.11/24` were accepted the same way.
- **Fix:** the request model checks the address as IPv4 and trims surrounding space.
  Regression test: `test_registering_a_device_needs_a_real_address`.
- **Retest:** all four bad values 422 with "is not an IPv4 address"; `" 10.20.0.90 "` is
  accepted and stored trimmed.

## DEF-04 Report CSVs write spreadsheet formulas as formulas

- **Severity:** Medium. The inventory is meant to be opened in Excel. A value a person
  typed into a device record, or that a device reported, that begins with `=`, `+`, `-`
  or `@` is evaluated by the reader instead of shown.
- **Area:** `GET /api/reports/inventory.csv`, `GET /api/reports/faults.csv`
- **Steps to reproduce:**
  1. Set a device location to `=HYPERLINK("http://evil","x")` and holder to `+SUM(1)`.
  2. `GET /api/reports/inventory.csv`.
- **Expected:** the cell is text.
- **Actual:** `=HYPERLINK("http://evil","x")` written verbatim, which Excel and
  LibreOffice treat as a formula. Any field a device can influence (hostname, model,
  vendor, serial, location, holder, notes) is a route into the spreadsheet of whoever
  opens the report.
- **Fix:** text cells that begin with `=`, `+`, `-`, `@`, a tab or a carriage return get a
  leading quote, in both CSVs. Tests: `test_a_formula_in_a_cell_is_not_left_for_the_spreadsheet_to_run`,
  `test_the_fault_log_escapes_titles_too`.
- **Retest:** the same row is written as `'=HYPERLINK(""http://evil"",""x"")` and
  `'+SUM(1)`; ordinary values are unchanged.

## DEF-05 A fault ticket with an empty title is accepted

- **Severity:** Low. A blank row in the fault log and on the device page.
- **Area:** `POST /api/faults`
- **Steps to reproduce:**
  1. `POST /api/faults` with `{"device_id":1,"title":""}` (and again with `"   "`).
- **Expected:** 422.
- **Actual:** 201, and the ticket appears in `faults.csv` with an empty title. The same
  shape existed on a handover, which accepted `to_holder: "   "` and blanked the holder.
- **Fix:** the title and the handover holder are trimmed and refused when empty.
  Regression tests: `test_a_ticket_needs_a_title`, `test_handover_to_nobody_is_rejected`.
- **Retest:** 422 for `""` and for `"   "` on both endpoints.

## DEF-06 A device that was never checked is reported at 0% uptime

- **Severity:** Low. Reads as a device that never answered, rather than one nobody has
  checked yet.
- **Area:** `GET /api/reports/technical.md`
- **Steps to reproduce:**
  1. Register a device by hand (it has no availability samples).
  2. `GET /api/reports/technical.md`.
- **Expected:** no uptime claimed, as the CSV already does (empty cell).
- **Actual:** `0%`. The expression `store.uptime_pct(id) or 0` turned "no samples" into
  zero.
- **Fix:** a device with no samples prints `-`. Test:
  `test_a_device_that_was_never_checked_has_no_uptime`.
- **Retest:** the row for a hand-registered device ends in `| - |`, and a device with
  samples still prints its percentage.

## DEF-07 The device sheet renders "-%" when there is no uptime

- **Severity:** Low. Cosmetic, but it is the first figure in the sheet.
- **Area:** dashboard, device sheet
- **Steps to reproduce:**
  1. Open a device with no availability samples.
  2. Read the Uptime figure.
- **Expected:** `-`.
- **Actual:** `-%`. The placeholder was concatenated with the percent sign
  (`{device.uptime_pct ?? "-"}%`).
- **Fix:** the percent sign is part of the value, not appended to the placeholder.
- **Retest:** the rebuilt bundle renders `-`; the string `-%` no longer exists in it.

## DEF-08 Starting a scan that is already running fails silently

- **Severity:** Low. The user presses the button, nothing happens, and there is no way to
  tell whether the press registered.
- **Area:** dashboard, overview
- **Steps to reproduce:**
  1. Start a scan.
  2. Press Start scan again before it finishes (or open the page while a scan started
     elsewhere is running, then press it).
- **Expected:** a message saying a scan is already running, and its progress.
- **Actual:** the 409 rejected the promise, nothing was shown, and because the page had
  no scan state on load the button was still enabled.
- **Fix:** the overview reports the 409 in plain words, follows the running scan, and on
  load adopts a scan that is already in progress.
- **Retest:** the rebuilt bundle contains the message path; the API side of it is QA-05.

## DEF-09 Closing a closed ticket returns 200 and drops the new resolution

- **Severity:** Low. Reachable from a stale page or a second tab; the caller is told the
  close worked while nothing was written.
- **Area:** `POST /api/faults/{id}/close`
- **Steps to reproduce:**
  1. Close a ticket with `{"resolution":"Replaced cartridge"}`.
  2. Close it again with `{"resolution":"Something else"}`.
- **Expected:** the second close is refused.
- **Actual:** `200`, the response carried the *old* resolution, and the new one was
  silently discarded by the `WHERE status = 'open'` clause. `closed_at` did not move,
  which is the one part that was right.
- **Fix:** the endpoint reads the ticket first and answers 409 when it is already closed;
  the store no longer returns a row it did not write. Regression test:
  `test_a_closed_ticket_cannot_be_closed_again`.
- **Retest:** 409 `{"detail":"This ticket is already closed"}`, `closed_at` and the
  resolution unchanged.

## Where nothing was found

Recorded so that "no defects" reads as "this was tried":

- **The scan pipeline against the simulator.** First scan, rescan without duplicates,
  findings refreshed rather than duplicated, the credential check switched off and back
  on, the whole down-and-recover cycle with scanner tickets opened and auto-closed.
- **Findings.** Status changes, invalid status, unknown finding, and that an accepted
  finding survives a rescan instead of being replaced.
- **The security checks themselves.** The simulator cannot reach every branch: no fake
  camera answers without authentication, so CAM-003 was only covered by reading the code
  until this round. It now has canned-response tests, along with the digest path, the
  basic path and the "no challenge" case (`tests/test_security.py`).
- **Report escaping outside the CSV.** A hostname of `<script>alert(1)</script>` is
  escaped in the HTML report, and a pipe inside a value does not break the Markdown
  table.
- **The API's ordinary error paths.** Unknown device, unknown finding, duplicate address,
  missing field, bad enum, bad query pattern: all answered with the right 4xx.
- **Cascade delete.** Deleting a device removes its services, tickets and findings with
  no orphans left behind.
- **The CLI.** `demo` and `report` both worked from an empty database.

## Observations that are not defects

- `GET /favicon.ico` answers with the single-page app's HTML and status 200, because
  every unknown path falls through to the app. A browser asks once and moves on.
- Deleting a device deletes its ticket history with it. That is the schema's cascade and
  the right default for a mis-typed row, but it means the fault log loses that device's
  past. Worth a confirmation dialog if the tool ever grows one.
- `PATCH /api/devices/{id}` ignores a field sent as `null`, so a record cannot be cleared
  back to empty through the API, only overwritten. Not changed: partial updates that
  ignore absent values are what the dashboard needs.
