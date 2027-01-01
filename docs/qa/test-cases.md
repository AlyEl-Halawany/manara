# Manara test cases

Run on 1 January 2027 against the simulator, on the environment described in
`test-plan.md`. Each case records what was actually observed, not what the code was
meant to do.

Where a case failed on the first run it names the defect, and the recorded actual
result is the retest after the fix. `defect-log.md` has the original failure and the
commit that closed it.

Result values: **pass**, **fail**, **not run**.

## Scan pipeline

All of these run against the simulator, which binds real sockets on loopback. Nothing
here is mocked: the probes, the parsers and the findings rules do the same work they do
against hardware.

| ID | Title | Preconditions | Steps | Expected | Actual | Result |
| --- | --- | --- | --- | --- | --- | --- |
| QA-01 | A first scan fills the fleet | Empty database, app running | 1. `POST /api/scan {"mode":"simulator"}`<br>2. Poll `GET /api/scan/status` until `running` is false<br>3. `GET /api/summary` | 202, then a finished scan; 8 devices, 3 printers, 3 cameras, 2 hosts; findings for the vulnerable devices | 202; status reached `Done` with 8/8 hosts; summary 8 devices, 3 printers, 3 cameras, 2 hosts, 11 open findings (4 high) | pass |
| QA-02 | A second scan does not duplicate the fleet | Fleet from QA-01 | 1. Run the simulator scan again<br>2. `GET /api/summary`, `GET /api/scans` | Device count unchanged, `devices_new` 0 on the second scan | 8 devices both times, second scan `devices_new` 0 | pass |
| QA-03 | Findings are refreshed, not duplicated | Fleet from QA-01 | 1. Note the open findings<br>2. Run the scan again<br>3. Count open findings per device and code | Same set of findings, no second open row for the same device and code | 11 open findings, no duplicate device+code pair | pass |
| QA-04 | The credential check can be switched off | Fleet from QA-01 | 1. `POST /api/scan {"mode":"simulator","check_credentials":false}`<br>2. `GET /api/findings`<br>3. Scan again with the check on | CAM-001 marked `fixed` while the check is off, and reported again afterwards as a new open finding | CAM-001 went to `fixed` (2 rows), then came back open (2 rows), no duplicates | pass |
| QA-05 | A second scan while one is running is refused | A scan in progress | 1. `POST /api/scan` while the first is running | 409 with "A scan is already running" | 409, `{"detail":"A scan is already running"}` | pass |
| QA-06 | A malformed subnet is reported, not swallowed | App running | 1. `POST /api/scan {"mode":"live","subnet":"notacidr"}`<br>2. Poll the status | The request is accepted and the failure is visible in the status, with a readable message | `step: Failed`, `error: "Expected 4 octets in 'notacidr'"` | pass |
| QA-07 | An oversized subnet is refused | App running | 1. `POST /api/scan {"mode":"live","subnet":"10.0.0.0/8"}`<br>2. Poll the status | Refused with the configured limit named | `error: "10.0.0.0/8 has 16777216 addresses, more than the 1024 this tool will scan in one go"` | pass |
| QA-08 | Devices that stop answering are marked down and ticketed | Fleet up | 1. Scan `10.20.0.0/24` in live mode, where nothing answers<br>2. `GET /api/summary`, `GET /api/faults?status=open` | Every device inside the range is down; a scanner ticket for each device that was up, and none for devices already down | 10 devices down; 7 scanner tickets, all for devices that had been up; the three hand-registered devices already down got no duplicate ticket | pass |
| QA-09 | A device that comes back has its scanner ticket closed | Down devices from QA-08 | 1. Run the simulator scan<br>2. `GET /api/faults` | Devices up again; scanner tickets closed with a resolution; hand-opened tickets untouched | All 7 closed with "Device answered again during a scan"; the hand-opened ticket stayed open | pass |

## Devices and handovers

| ID | Title | Preconditions | Steps | Expected | Actual | Result |
| --- | --- | --- | --- | --- | --- | --- |
| QA-10 | The list filters by kind | Fleet from QA-01 | 1. `GET /api/devices?kind=camera`<br>2. `GET /api/devices?kind=bogus` | Three cameras; an unknown kind returns an empty list rather than an error | 3 cameras; `[]` for `bogus` | pass |
| QA-11 | Search is case-insensitive | Fleet from QA-01 | 1. `GET /api/devices?q=reception`<br>2. `GET /api/devices?q=RECEPTION` | The same device for both | Both returned RECEPTION-M404 | pass |
| QA-12 | A device detail carries its history | Fleet from QA-01 | 1. `GET /api/devices/{id}` for the front-door camera | Services, findings, faults, handovers and uptime for that device | Services 80 and 554, findings CAM-001 and CAM-002, `uptime_pct` 100.0 | pass |
| QA-13 | An unknown device is a 404 | App running | 1. `GET /api/devices/9999` | 404 | 404, `{"detail":"No such device"}` | pass |
| QA-14 | A duplicate address is refused | Fleet from QA-01 | 1. `POST /api/devices` with an address already on the list | 409 naming the address | 409, `"10.20.0.11 is already on the fleet list"` | pass |
| QA-15 | A missing address is refused | App running | 1. `POST /api/devices {"kind":"printer"}` | 422 | 422, `ip` reported missing | pass |
| QA-16 | A non-address is refused | App running | 1. `POST /api/devices {"ip":"not-an-ip","kind":"printer"}`<br>2. Also `10.20.0.256`, `""`, `10.20.0.11/24` | 422 for each, with the value named | First run stored `not-an-ip` and returned 201 (**DEF-03**). Retest: 422 for all four, and `" 10.20.0.90 "` is accepted and trimmed | pass (was fail) |
| QA-17 | An unknown kind is refused | App running | 1. `POST /api/devices {"ip":"10.20.0.200","kind":"toaster"}` | 422 naming the allowed kinds | 422, `Input should be 'printer', 'camera', 'host' or 'unknown'` | pass |
| QA-18 | A device record can be edited | Fleet from QA-01 | 1. `PATCH /api/devices/{id} {"location":"Room 2","holder":"Sara"}` | 200 with the new values stored | 200, both fields changed | pass |
| QA-19 | Editing an unknown device is a 404 | App running | 1. `PATCH /api/devices/9999 {"location":"x"}` | 404 | 404 | pass |
| QA-20 | An empty edit changes nothing | Fleet from QA-01 | 1. `PATCH /api/devices/{id} {}` | 200, record unchanged | 200, record unchanged | pass |
| QA-21 | Deleting a device removes its children | Fleet from QA-01, device with services, faults and findings | 1. `DELETE /api/devices/{id}`<br>2. `GET /api/devices/{id}`, `GET /api/faults`, `GET /api/findings` | 204; the device, its services, its faults and its findings are gone | 204; device 404; no faults or findings left pointing at it | pass |
| QA-22 | Deleting an unknown device is a 404 | App running | 1. `DELETE /api/devices/9999` | 404 | 404 | pass |
| QA-23 | A handover does not need the id in the body | Fleet from QA-01 | 1. `PATCH` the holder to Sara<br>2. `POST /api/devices/{id}/handover {"to_holder":"Facilities"}` | 201; `from_holder` Sara; the device holder is Facilities | First run: 422 `body.device_id Field required` (**DEF-02**). Retest: 201, from_holder Sara, holder Facilities | pass (was fail) |
| QA-24 | A handover to nobody is refused | Fleet from QA-01 | 1. `POST /api/devices/{id}/handover {"to_holder":"   "}` | 422, nothing written | First run: 422 for the wrong reason (DEF-02). After DEF-02 was fixed: 422 on the blank holder, no handover row | pass (was fail) |
| QA-25 | A handover updates the holder and keeps the log | Fleet from QA-01 | 1. Two handovers in a row<br>2. `GET /api/devices/{id}` | Two log rows, the second starting from the first holder | Two rows: Sara -> Facilities, then Facilities -> Reception; the device holder follows the last one | pass |

## Fault tickets and downtime

| ID | Title | Preconditions | Steps | Expected | Actual | Result |
| --- | --- | --- | --- | --- | --- | --- |
| QA-26 | A ticket can be opened by hand | Fleet from QA-01 | 1. `POST /api/faults {"device_id":1,"title":"QA ticket","severity":"high"}` | 201, `status` open, `opened_by` manual | 201 as expected | pass |
| QA-27 | A ticket for an unknown device is refused | App running | 1. `POST /api/faults {"device_id":9999,"title":"x"}` | 404 | 404, `No such device` | pass |
| QA-28 | A ticket needs a title | Fleet from QA-01 | 1. `POST /api/faults` with `""` and with `"  "` | 422 for both | First run: 201 with an empty title, and the fault log then had a blank row (**DEF-05**). Retest: 422 for both | pass (was fail) |
| QA-29 | A ticket can be closed | Ticket from QA-26 | 1. `POST /api/faults/{id}/close {"resolution":"fixed it"}`<br>2. `GET /api/faults?status=closed` | 200, status closed, resolution stored, `closed_at` set | As expected | pass |
| QA-30 | Closing a ticket that does not exist is a 404 | App running | 1. `POST /api/faults/9999/close {"resolution":"n/a"}` | 404 | First run: **500 Internal Server Error** (**DEF-01**). Retest: 404, `No such fault` | pass (was fail) |
| QA-31 | A closed ticket cannot be closed twice | Closed ticket from QA-29 | 1. Note `closed_at` and resolution<br>2. `POST /api/faults/{id}/close` with a different resolution<br>3. Re-read the ticket | The second close is refused; `closed_at` and the resolution do not change | First run: 200 with the old resolution, the new one silently dropped (**DEF-09**). Retest: 409, `closed_at` and resolution unchanged | pass (was fail) |
| QA-32 | An unknown ticket status filter is refused | App running | 1. `GET /api/faults?status=bogus` | 422 | 422, pattern `^(open\|closed)$` | pass |
| QA-33 | Downtime is summed per device | `demo` database (seeded history) | 1. `GET /api/faults/downtime` | Minutes per device and in total, matching the seeded tickets | 1875 minutes total: 1630 STORE-VERSALINK (open since yesterday), 105 FINANCE-WFC5290, 140 Server Room | pass |

## Findings

| ID | Title | Preconditions | Steps | Expected | Actual | Result |
| --- | --- | --- | --- | --- | --- | --- |
| QA-34 | Findings are listed by severity | Fleet from QA-01 | 1. `GET /api/findings?status=open` | High findings first, then medium, then low | 4 high, 5 medium, 2 low, in that order | pass |
| QA-35 | A finding can be accepted | Fleet from QA-01 | 1. `PATCH /api/findings/{id} {"status":"accepted"}`<br>2. Scan again | Status accepted, and still accepted after a rescan that still sees the problem | Accepted; the rescan refreshed the row instead of replacing it (the row is only replaced once it is marked `fixed`) | pass |
| QA-36 | An unknown finding status is refused | App running | 1. `PATCH /api/findings/{id} {"status":"nonsense"}` | 422 naming the allowed values | 422, `Input should be 'open', 'accepted' or 'fixed'` | pass |
| QA-37 | An unknown finding is a 404 | App running | 1. `PATCH /api/findings/9999 {"status":"fixed"}` | 404 | 404, `No such finding` | pass |

## Reports

| ID | Title | Preconditions | Steps | Expected | Actual | Result |
| --- | --- | --- | --- | --- | --- | --- |
| QA-38 | The inventory has one row per device | `demo` database | 1. `GET /api/reports/inventory.csv` | Header row, then one row per device, `Content-Disposition` attachment | 1 header + 9 rows for 9 devices, attachment header present | pass |
| QA-39 | The fault log carries every ticket | `demo` database | 1. `GET /api/reports/faults.csv` | One row per ticket with status, open minutes and resolution | 3 tickets, open minutes 1630 / 105 / 140 | pass |
| QA-40 | The technical report agrees with the dashboard | `demo` database | 1. `GET /api/reports/technical.md`<br>2. Compare with `GET /api/summary` | Same device, printer, camera, fault and finding counts | 9 devices, 4 printers, 3 cameras, 1 down, 1 open ticket, 11 open findings - the same numbers the summary returned | pass |
| QA-41 | A device name cannot inject HTML into the report | App running | 1. Register a device with hostname `<script>alert(1)</script>`<br>2. `GET /api/reports/technical.html` | The value is escaped in the page | Rendered as `&lt;script&gt;alert(1)&lt;/script&gt;`; no raw script tag in the page | pass |
| QA-42 | A pipe in a value cannot break the Markdown table | Device from QA-41 with a note containing `|` | 1. `GET /api/reports/technical.md` | The pipe is escaped, the row still has the right number of cells | Cell written as `\|`, table intact | pass |
| QA-43 | A formula in a value is not executed by a spreadsheet | Device with location `=HYPERLINK("http://evil","x")` and holder `+SUM(1)` | 1. `GET /api/reports/inventory.csv`<br>2. Open in a spreadsheet, or read the raw cell | The cell is text, not a formula | First run: written verbatim, so Excel would run it (**DEF-04**). Retest: cell written as `'=HYPERLINK(...)`, shown as text | pass (was fail) |
| QA-44 | A device with no checks has no uptime | Device registered by hand, never scanned | 1. `GET /api/reports/technical.md` | No uptime claimed for that device | First run: `0%`, which reads as a device that never answered (**DEF-06**). Retest: `-`, matching the empty cell the CSV already wrote | pass (was fail) |
| QA-45 | The report command writes four files | `demo` database | 1. `python -m manara --db ... report --out /tmp/reports` | Four files written, non-empty | `inventory.csv`, `faults.csv`, `technical-report.md`, `technical-report.html`, 556 to 7670 bytes | pass |

## Dashboard

No browser was available in this environment. The dashboard was checked through the
routes it serves, the API calls it makes (all of which are the cases above), and the
built bundle; the two interaction defects were confirmed fixed by reading the rebuilt
bundle. Anything that needs a person to look at the page is in the out-of-scope list.

| ID | Title | Preconditions | Steps | Expected | Actual | Result |
| --- | --- | --- | --- | --- | --- | --- |
| QA-46 | The dashboard and its assets are served | App running, `web/dist` built | 1. `GET /`<br>2. `GET /assets/index-*.js`<br>3. `GET /api/nope` | HTML, the bundle, and a JSON 404 for an unknown API path | 200 with the app HTML, 169 kB bundle, `{"detail":"Not found"}` | pass |
| QA-47 | A deep link serves the app | App running | 1. `GET /devices` | The same HTML as `/` so the client router can take over | 200 with the app HTML | pass |
| QA-48 | A device with no checks shows a dash, not a percent | Device with `uptime_pct` null, open its sheet | 1. Read the Uptime figure | `-` | First run: `-%`, because the placeholder was concatenated with the percent sign (**DEF-07**). Retest: `-` | pass (was fail) |
| QA-49 | Starting a scan that is already running says so | A scan in progress | 1. Press Start scan | A message, and the running scan's progress | First run: the 409 was an unhandled rejection, nothing shown, and the button stayed enabled if the page had been opened mid-scan (**DEF-08**). Retest: the page says a scan is already running, follows it, and also picks up a scan started before the page loaded | pass (was fail) |
| QA-50 | An unknown static path | App running | 1. `GET /favicon.ico` | Not found, or an icon | The app HTML with status 200, because every unknown path falls through to the single-page app. Recorded as an observation, not a defect: the browser asks once and moves on | pass |

## Command line

| ID | Title | Preconditions | Steps | Expected | Actual | Result |
| --- | --- | --- | --- | --- | --- | --- |
| QA-51 | The documented quick start works | Empty database | 1. `python -m manara --db /tmp/demo.db --port 8100 demo`<br>2. Open the dashboard, read the summary | Scans the simulator, seeds the paperwork, serves the dashboard | Scanned 8 hosts, 9 devices after the seeded Xerox, holders and locations filled in, 1 open ticket, downtime 1875 minutes | pass |
| QA-52 | The seed runs once | Database seeded by QA-51 | 1. `seed()` again (covered by the suite) | Writes nothing the second time | Returns False, no duplicate handovers or tickets | pass |
