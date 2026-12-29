"""One scan, start to finish: find hosts, fingerprint them, write down the truth.

The scan is the only part of Manara that changes the world (the database), and
it does so in a fixed order: devices, then their open ports, then findings, then
availability. A device that used to answer and does not any more gets a fault
ticket opened for it, and gets it closed again when it comes back.
"""

from __future__ import annotations

import threading
from typing import Callable, Optional

import ipaddress

from ..config import PRINTER_PORTS, TCP_PORTS, Settings
from ..discovery.net import arp_table, discover_hosts, interface_subnet
from ..discovery.probe import ProbeResult, probe_host
from ..discovery.transport import LoopbackTransport, SocketTransport
from ..models import Scan
from ..store import Store, now_iso

# The ports the sweep tries before falling back to ICMP. Cheap and common.
SWEEP_PORTS = (80, 443, 445, 554, 631, 9100, 22, 3389)

# Ports worth probing on every host: the device ports plus the usual services.
PROBE_PORTS = dict(TCP_PORTS)


def run_scan(
    store: Store,
    settings: Settings,
    *,
    subnet: Optional[str] = None,
    mode: str = "live",
    check_credentials: Optional[bool] = None,
    progress: Optional[Callable[[str, int, int], None]] = None,
) -> Scan:
    """Run a full scan and return the finished scan row."""
    if check_credentials is None:
        check_credentials = settings.check_credentials

    simulator = None
    if mode == "simulator":
        from ..sim.server import Simulator, device_ips, port_map

        # The fake devices only need to exist for the length of the scan, and the
        # scan owns them so a scan started from the dashboard works on its own.
        simulator = Simulator().start()
        transport = LoopbackTransport(port_map)
        hosts = device_ips()
        target = "simulator 10.20.0.0/24"
        macs = _sim_macs()
    else:
        transport = SocketTransport()
        network = ipaddress.IPv4Network(subnet, strict=False) if subnet else interface_subnet()
        if network.num_addresses > settings.max_hosts:
            raise ValueError(
                f"{network} has {network.num_addresses} addresses, more than the "
                f"{settings.max_hosts} this tool will scan in one go"
            )
        hosts = []
        found = discover_hosts(network, SWEEP_PORTS, settings.workers, settings.probe_timeout)
        hosts = list(found)
        target = str(network)
        macs = arp_table()

    scan_id = store.start_scan(target, mode)
    total = len(hosts)
    try:
        return _scan_hosts(store, settings, transport, hosts, macs, target, mode,
                           scan_id, check_credentials, progress)
    finally:
        if simulator is not None:
            simulator.stop()


def _scan_hosts(store, settings, transport, hosts, macs, target, mode, scan_id,
                check_credentials, progress) -> Scan:
    total = len(hosts)
    new_devices = 0
    seen: set[str] = set()

    for index, host in enumerate(hosts, start=1):
        if progress:
            progress(f"Fingerprinting {host}", index, total)
        result = probe_host(
            transport,
            host,
            mac=macs.get(host),
            check_credentials=check_credentials,
            timeout=settings.probe_timeout,
            ports=PROBE_PORTS,
            resolve_name=(mode == "live"),
        )
        device_id, created = store.upsert_discovered(_host_dict(result), now_iso())
        new_devices += 1 if created else 0
        seen.add(host)
        _write_result(store, device_id, result, scan_id)

    # Anything known that did not answer this time is down, and gets a ticket.
    if mode == "simulator":
        missing = [d for d in store.list_devices() if d.source == "discovered" and d.ip not in seen]
    else:
        network = ipaddress.IPv4Network(target, strict=False)
        missing = [
            d for d in store.list_devices()
            if d.ip not in seen and _inside(d.ip, network)
        ]
    for device in missing:
        was_up = device.is_up
        store.record_check(device.id, scan_id, now_iso(), up=False, latency_ms=None)
        if was_up:
            from ..models import FaultCreate

            store.open_fault(
                FaultCreate(
                    device_id=device.id,
                    title="Device stopped answering",
                    detail=f"No response to the sweep or to any probed port during the scan of {target}.",
                    severity="high",
                ),
                opened_by="scanner",
            )

    if progress:
        progress("Finishing", total, total)
    store.finish_scan(scan_id, hosts_seen=total, devices_new=new_devices)
    scan = store.last_scan()
    assert scan is not None
    return scan


def _write_result(store: Store, device_id: int, result: ProbeResult, scan_id: int) -> None:
    """Persist one host: ports, findings, availability."""
    at = now_iso()
    store.forget_services(device_id, [s.port for s in result.services if s.proto == "tcp"])
    for service in result.services:
        store.record_service(device_id, service.port, service.proto, service.service,
                             service.detail, at)
    store.record_check(device_id, scan_id, at, up=True, latency_ms=result.latency_ms)
    store.auto_close_faults(device_id, "Device answered again during a scan")
    codes = []
    for finding in result.findings:
        store.record_finding(
            device_id, finding.code, finding.title, finding.severity,
            finding.evidence, finding.remediation, scan_id,
        )
        codes.append(finding.code)
    store.resolve_missing_findings(device_id, codes)


def _host_dict(result: ProbeResult) -> dict:
    return {
        "ip": result.ip,
        "mac": result.mac,
        "hostname": result.hostname,
        "vendor": result.vendor,
        "kind": result.kind,
        "model": result.model,
        "serial": result.serial,
        "firmware": result.firmware,
        "latency_ms": result.latency_ms,
    }


def _inside(ip: str, network: ipaddress.IPv4Network) -> bool:
    try:
        return ipaddress.IPv4Address(ip) in network
    except ValueError:
        return False


def _sim_macs() -> dict[str, str]:
    from ..sim.server import DEVICES

    return {device.ip: device.mac for device in DEVICES}


class ScanRunner:
    """Runs a scan in a background thread and reports where it has got to.

    The dashboard polls /api/scan/status while this is working; a scan of a home
    network takes seconds, so there is no queue, no worker pool and no scheduler.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.running = False
        self.step = "idle"
        self.done = 0
        self.total = 0
        self.error: Optional[str] = None
        self.scan_id: Optional[int] = None

    def status(self) -> dict:
        with self._lock:
            return {
                "running": self.running,
                "step": self.step,
                "done": self.done,
                "total": self.total,
                "error": self.error,
                "scan_id": self.scan_id,
            }

    def _progress(self, step: str, done: int, total: int) -> None:
        with self._lock:
            self.step, self.done, self.total = step, done, total

    def start(self, store: Store, settings: Settings, *, subnet: Optional[str] = None,
              mode: str = "live", check_credentials: Optional[bool] = None) -> bool:
        with self._lock:
            if self.running:
                return False
            self.running = True
            self.step = "Starting"
            self.done = self.total = 0
            self.error = None

        def work() -> None:
            try:
                scan = run_scan(
                    store, settings, subnet=subnet, mode=mode,
                    check_credentials=check_credentials, progress=self._progress,
                )
                with self._lock:
                    self.scan_id = scan.id
                    self.step = "Done"
            except Exception as error:  # a failed scan must not wedge the UI
                with self._lock:
                    self.error = str(error)
                    self.step = "Failed"
            finally:
                with self._lock:
                    self.running = False

        threading.Thread(target=work, daemon=True).start()
        return True
