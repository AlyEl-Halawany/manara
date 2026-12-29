"""Settings and the constants the scanner uses."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "Manara"
APP_TAGLINE = "Device fleet, faults and reports for a small network"

PACKAGE_DIR = Path(__file__).resolve().parent
SCHEMA_PATH = PACKAGE_DIR / "schema.sql"
WEB_DIST = PACKAGE_DIR.parent / "web" / "dist"


@dataclass
class Settings:
    """Everything a run needs. Built from the environment, overridable by the CLI."""

    db_path: Path = field(default_factory=lambda: Path(os.environ.get("MANARA_DB", "manara.db")))
    # TCP connect timeout, in seconds, for a single probe.
    probe_timeout: float = 0.35
    # A scan refuses to walk more addresses than this, so a typo in the subnet
    # cannot turn into a scan of the whole internet.
    max_hosts: int = 1024
    # Parallel workers for the sweep. Small enough to stay polite on a home router.
    workers: int = 32
    # Run the default-credential check against cameras and printers.
    check_credentials: bool = True
    # HTTP port the dashboard is served on.
    port: int = 8099


# Ports we probe on every host that answers, and what an open one tells us.
TCP_PORTS: dict[int, str] = {
    21: "ftp",
    22: "ssh",
    23: "telnet",
    53: "dns",
    80: "http",
    139: "netbios",
    443: "https",
    445: "smb",
    515: "lpd",
    554: "rtsp",
    631: "ipp",
    1883: "mqtt",
    3306: "mysql",
    3389: "rdp",
    5060: "sip",
    8000: "http-alt",
    8080: "http-alt",
    8443: "https-alt",
    8554: "rtsp-alt",
    9100: "raw-print",
    3702: "ws-discovery",
}

# Ports that only a printer or a camera would have open. Used to decide which
# device to fingerprint with the heavier probes.
PRINTER_PORTS = {515, 631, 9100}
CAMERA_PORTS = {554, 8554, 3702, 8000, 8080}

# ONVIF WS-Discovery multicast group and port.
WS_DISCOVERY_GROUP = "239.255.255.250"
WS_DISCOVERY_PORT = 3702

# SNMP over UDP.
SNMP_PORT = 161
SNMP_COMMUNITIES = ("public", "private")

DEFAULT_DB = Path("manara.db")
