# Manara

Device fleet, faults and reports for a small network: finds the printers, cameras and
hosts on a subnet, keeps the asset record for each one, tracks faults until they are
closed, and writes the inventory and technical report an auditor would ask for.

![Fleet overview](docs/screenshots/overview.png)

## What it is for

A small office has a dozen devices and no inventory. Printers get bought, moved and
thrown away; cameras get installed by whoever came that week; nobody knows which serial
number belongs to which room, or which devices are still on the password they shipped
with. The information exists, but it lives in three spreadsheets and one person's memory.

Manara walks the network, identifies what is actually there, and turns it into records
you can act on:

- **Discovery**: ARP and ICMP sweep of a subnet, TCP port probes, then real protocol
  fingerprints: IPP and SNMP for printers, ONVIF and RTSP for cameras.
- **Asset records**: type, model, serial, MAC, firmware, IP, location, warranty, and who
  holds it, with a handover log every time it changes hands.
- **Faults**: tickets opened by hand or by the scanner when a device stops answering,
  tracked to closed, with downtime counted per device.
- **Reports**: an inventory CSV for Excel, a fault log, and a technical report in
  Markdown and printable HTML.
- **Security findings**: the four things that actually bite on this kind of network,
  written up with the evidence and the fix.

## Screenshots

The inventory is the page an IT assistant lives on: one row per device, what it is,
where it is, who has it, whether it is answering.

![Devices](docs/screenshots/devices.png)

Findings are grouped by severity, and each one says what was observed rather than what
might be wrong. "Signed in to http://10.20.0.21:80/ as admin / 12345" is evidence.
"Camera may have weak credentials" is not.

![Findings](docs/screenshots/findings.png)

The technical report is generated from the same rows the dashboard shows, so the two can
never disagree.

![Report](docs/screenshots/report.png)

## Quick start

Needs Python 3.10 or newer. No Docker, no database server, no build step unless you want
to change the dashboard.

```bash
git clone https://github.com/AlyEl-Halawany/manara.git
cd manara
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux and macOS
pip install -r requirements.txt
python -m manara demo
```

`demo` starts eight fake devices on loopback, scans them with the real scanner, seeds the
paperwork a first walk-round would produce, and opens the dashboard at
<http://127.0.0.1:8099>.

To scan your own network instead:

```bash
python -m manara                 # dashboard only
python -m manara scan            # one scan of the subnet this machine is on
python -m manara scan --subnet 192.168.1.0/24
python -m manara report --out reports/
```

Only scan a network you are responsible for.

## What it checks

| Code | Check | Severity |
| --- | --- | --- |
| CAM-001 | Camera still accepts a factory default username and password | high |
| CAM-002 | RTSP stream answers `DESCRIBE` without authentication | high |
| CAM-003 | Camera web interface answers with no authentication at all | high |
| PRN-001 | Raw printing port 9100 accepts connections from any host | medium |
| PRN-002 | Printer management interface served over plain HTTP | low |
| NET-001 | SNMP answers to the default community string | medium |

Every check is read-only. The credential check logs in, records what worked and drops the
session; nothing is written to any device. Findings that stop being true are marked fixed
on the next scan, and the history stays.

## How it works

```mermaid
flowchart LR
    subgraph scan["One scan"]
        A[Subnet] --> B["ARP trigger + TCP sweep<br/>who is there"]
        B --> C["Port probe<br/>19 ports per host"]
        C --> D{"What answered?"}
        D -->|631 / 9100 / 515| E["IPP + SNMP<br/>model, serial, location"]
        D -->|554 / 3702| F["ONVIF + RTSP<br/>model, serial, stream auth"]
        E --> G["Security checks"]
        F --> G
    end
    G --> H[(SQLite)]
    H --> I[Dashboard]
    H --> J[Inventory CSV]
    H --> K[Technical report]
```

The scanner is deliberately boring: no raw sockets, no root, no dependencies beyond
FastAPI. Each step is a small module with one job.

**Finding hosts.** Sending a UDP datagram to every address in the subnet makes the kernel
resolve each one with ARP, and then the ARP table is read the way `arp-scan` does it. TCP
probes confirm which hosts are actually up, with ICMP through the system `ping` as a
fallback. This works as a normal user on Windows, macOS and Linux.

**Identifying printers.** IPP is a binary protocol inside an HTTP POST (RFC 8011), so
`manara/discovery/ipp.py` encodes one `Get-Printer-Attributes` request and walks the
attribute groups in the answer. SNMPv2c is BER over UDP (RFC 3416), and `ber.py` is a
hand-written encoder and decoder for the four types SNMP needs: about 120 lines, no
`pysnmp`. Between the two, a printer yields its name, make and model, serial number and
location.

**Identifying cameras.** A unicast WS-Discovery probe on UDP 3702 gets a `ProbeMatch` with
the ONVIF scopes, then a `GetDeviceInformation` call returns manufacturer, model, firmware
and serial. RTSP gets an `OPTIONS` and a `DESCRIBE` with no credentials, which tells you
whether the stream is open to anyone on the network.

**The credential check** speaks both HTTP Basic and HTTP Digest, because cameras
overwhelmingly use digest and a check that only spoke basic would call every camera clean.

## The simulator

`python -m manara demo` starts eight fake devices that bind **real TCP and UDP sockets** on
loopback and answer the real protocols: an IPP printer with a serial number, an SNMP agent
that only answers the community it is configured for, a camera that challenges with Digest
and accepts exactly one password, a camera whose RTSP stream needs authentication, a
printer with nothing but a raw port open.

That is the point of it: the scanner, the parsers, the findings rules and the reports all
run unchanged. What is simulated is the hardware, not the software. Each fake device gets
a block of loopback ports (`20000 + index * 100 + slot`) because a Windows machine can only
bind `127.0.0.1`, and `LoopbackTransport` translates addresses on the way out. Nothing
else in the code base knows the simulator exists.

## What has been tested, and against what

Being precise about this matters more than the feature list.

**Tested, and how:**

- The full scan pipeline, end to end, against the simulator's real sockets: 8 devices,
  fingerprints, findings, faults, availability, reports. `pytest` covers this.
- The API, through HTTP: scans, device edits, handovers, fault lifecycle, findings,
  report endpoints.
- The SNMP encoder and decoder, against known-good byte sequences.
- The dashboard, rendered in Chrome at 1440x980, checked visually.

**Not tested yet: no physical printer or camera was available.** The simulator speaks the
same protocols, but a simulator is not hardware, and this README will not pretend
otherwise. In particular these are unverified against real devices:

- Printers that only serve IPP on a path other than `/ipp/print`.
- ONVIF cameras that require authentication for `GetDeviceInformation`.
- The Windows and macOS branches of the ARP table reader and the ICMP flags (developed on
  Linux).
- Printers whose SNMP agent is slow enough to need a longer timeout than 0.8 s.

### Getting real-device screenshots at home

This is the whole procedure, and it takes about five minutes:

1. `python -m manara` on the machine connected to your router, and open
   <http://127.0.0.1:8099>.
2. Set **Mode** to *This network*. The target box shows the subnet it detected; change it
   if you want a different one.
3. Press **Start scan**. A /24 with a dozen devices takes a few seconds. Devices that do
   not answer a probe are still listed once their IP is known from ARP.
4. Open **Devices** and fill in location, holder and warranty for anything you recognise.
   That is the part discovery cannot do for you.
5. Screenshot the overview, the device list and a report. Those are real numbers.

If your router is a mesh system that hands out addresses on several subnets, scan each one:
`python -m manara scan --subnet 192.168.1.0/24`.

## Quality assurance

The testing record for this version is kept with the code:

- [Test plan](docs/qa/test-plan.md): scope, approach, environment, entry and exit
  criteria, risks, and what was deliberately left untested.
- [Test cases](docs/qa/test-cases.md): 52 cases, each with the steps and the result it
  actually produced.
- [Defect log](docs/qa/defect-log.md): nine defects found by running the application,
  with the fix, the regression test and the retest.

Nine defects were found and fixed in that round. Each fix has a test that fails without
it, and the areas where nothing broke are listed with what was covered.

## Layout

```
manara/
  discovery/     the wire: net, ipp, snmp, ber, onvif, rtsp, probe, security
  services/      scan, faults, reports
  sim/           fake devices, port map, seed data
  api.py         HTTP API and the dashboard
  store.py       every SQL statement
  schema.sql     the tables
web/             React dashboard (Vite, TypeScript)
tests/           pytest: BER, store, discovery against the simulator, API
```

## Known limits

- Only the TCP ports in `config.py` are probed. UDP services other than SNMP and
  WS-Discovery are not scanned.
- Only factory defaults are tried. A weak but changed password is not caught.
- Devices on another VLAN, or switched off during the scan, are invisible until they
  answer again.
- Firmware is read where a device reports it, but it is not matched against a
  vulnerability database.
- One subnet per scan, no scheduling, no users or roles: this is a tool for one IT
  assistant, not a fleet platform.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

CI runs the suite on Python 3.11 and 3.12 and builds the dashboard on every push.

## License

MIT. See [LICENSE](LICENSE).
