# Manara test plan

Manara is a tool one person runs on their own network. It reads the network, writes
records, and hands back reports that go to other people. That shape sets the risk: a
wrong number in an inventory that reaches an auditor is worse than a page that looks
plain, and a scan that quietly marks every device down is worse than one that refuses
to run.

This plan covers what was tested for version 1.0.0, how, and where the testing stops.

## Scope

In scope:

- The HTTP API in `manara/api.py`: every endpoint, its success path, and its answer to
  input a person can actually produce (a typo in an address, a blank field, an id that
  does not exist, two clicks on the same button).
- The scan pipeline in `manara/services/scan.py`, run end to end against the simulator's
  real sockets: host sweep, port probe, IPP, SNMP, ONVIF, RTSP, the credential check,
  findings, availability checks, and the ticket that is opened when a device stops
  answering.
- The three reports (`inventory.csv`, `faults.csv`, the technical report in Markdown and
  HTML), including what happens to the text a person typed into a device record.
- The dashboard as shipped: the built bundle served by the app, its routes, and the
  behaviour of the two interactions that changed the state of a scan.
- The command line: `demo`, `scan`, `report`, and the default `serve`.

Out of scope for this round:

- Real printers and cameras. No hardware was available, so every discovery result comes
  from the simulator. The simulator speaks the real protocols over real sockets, but it
  is still not hardware.
- The Windows and macOS branches of the ARP reader and the ICMP flags. The run was on
  Linux only.
- Browser rendering: layout, responsive behaviour, contrast, and anything that needs a
  person to look at a screen. The dashboard was checked through its routes, its API
  traffic, and its built bundle, not by eye at 1440x980.
- Load and concurrency beyond the two cases below (a second scan while one is running,
  and two requests to the same record).
- SQLite migration from an older database file, and recovery from a corrupt one.
- Docker, packaging and installation on a machine other than this one.

## Approach

Three layers, cheapest first:

1. **Reading the code for the paths that are hard to reach by hand** - error handlers,
   the shape of a request model, the SQL that decides what counts as open.
2. **Running the application and pushing on it.** A database was created fresh, the app
   started on `127.0.0.1:8099`, and the API was driven with real HTTP requests. The scan
   was exercised against the simulator, then a live scan of an address range where
   nothing answers was used to make devices go down on purpose, and a second scan to
   bring them back.
3. **Automated tests for the gaps the first two layers exposed.** Each defect fixed in
   this round has a regression test. The report cells and the security checks that no
   test reached before now have tests of their own: `tests/test_reports.py` and
   `tests/test_security.py`.

A defect is only written down here if it was reproduced. The areas where nothing broke
are listed in the test cases with what was covered, so "no defects" reads as "this was
tried", not "this was skipped".

## Environments

| Item | Value |
| --- | --- |
| Operating system | Linux (Ubuntu 24.04 base image), x86_64 |
| Python | 3.10.12, virtual environment from `requirements-dev.txt` |
| Node | 22.24.0 (dashboard build only) |
| Database | SQLite from the standard library, one file per run |
| Application | `python -m manara --db /tmp/qa.db --port 8099`, uvicorn, single process |
| Devices | The simulator's eight fake devices on loopback (`10.20.0.0/24`) |
| Browser | None available: the dashboard was exercised through HTTP and its built assets |

CI runs the same suite on Python 3.11 and 3.12 on every push, which is the check that
the tests are not tied to the interpreter used here.

## Entry criteria

- The repository builds and the existing suite passes (27 tests at the start of this
  round).
- `python -m manara demo` starts, scans the simulator, seeds the paperwork, and serves
  the dashboard.

## Exit criteria

- Every case in `test-cases.md` has a recorded result.
- Every defect in `defect-log.md` is either fixed and retested, or written down as open
  with the reason it was left.
- The suite passes, with a regression test for each fixed defect.
- No test case is left as "not run" without saying why.

## What was covered, at a glance

| Area | Cases | Result |
| --- | --- | --- |
| Scan pipeline against the simulator | 9 | all pass |
| Devices and handovers | 16 | 2 defects, fixed and retested |
| Fault tickets and downtime | 8 | 3 defects, fixed and retested |
| Findings | 4 | all pass |
| Reports | 8 | 2 defects, fixed and retested |
| Dashboard (routes, bundle, interactions) | 5 | 2 defects, fixed and retested |
| Command line | 2 | all pass |

## Risks this round did not remove

- **Hardware drift.** A real printer that serves IPP on another path, an ONVIF camera
  that authenticates `GetDeviceInformation`, or a slow SNMP agent will behave in ways
  the simulator never will. The parsers are the least tested part of the code base in
  the presence of real devices.
- **A large subnet.** A live scan of a /24 with no hosts takes about twenty seconds
  here. On a slow network with many dead addresses it will take longer, and the only
  feedback is the progress line.
- **Concurrent writers.** SQLite with a 15 second busy timeout is fine for one user. Two
  people running the dashboard against the same file would be untested ground.
- **The reports are the output that leaves the building.** They are generated from the
  same rows the dashboard shows, so a wrong row is wrong everywhere; there is no second
  opinion inside the tool.

## Severity scale used in the defect log

| Severity | Meaning |
| --- | --- |
| High | Wrong data, a crash, or a refusal to do the thing on a path a normal user takes. |
| Medium | Wrong or misleading data on a plausible path, or a hole a hostile value could walk through. |
| Low | Confusing, cosmetic, or only reachable by a client that ignores the documented shape. |
