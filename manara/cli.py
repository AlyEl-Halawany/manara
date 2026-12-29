"""Command line entry points.

    python -m manara              serve the dashboard on http://127.0.0.1:8099
    python -m manara demo         seed the simulated fleet, scan it, then serve
    python -m manara scan         one scan, no dashboard
    python -m manara report       write the reports to a directory
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import APP_NAME, APP_TAGLINE, Settings
from .db import Database
from .services import reports
from .services.scan import run_scan
from .store import Store


def _store(settings: Settings) -> Store:
    return Store(Database(settings.db_path))


def command_demo(args: argparse.Namespace, settings: Settings) -> int:
    from .sim.seed import seed

    store = _store(settings)
    scan = run_scan(store, settings, mode="simulator")
    seed(store)
    print(f"Simulated fleet scanned: {scan.hosts_seen} hosts, {scan.devices_new} new devices.")
    print(f"Fleet now: {store.summary().devices} devices. Rescan from the dashboard any time.")
    return serve(settings, open_browser=True)


def command_scan(args: argparse.Namespace, settings: Settings) -> int:
    store = _store(settings)
    if args.simulator:
        scan = run_scan(store, settings, mode="simulator", subnet=args.subnet)
    else:
        scan = run_scan(store, settings, subnet=args.subnet, mode="live")
    print(f"Scan {scan.id}: {scan.hosts_seen} hosts, {scan.devices_new} new, target {scan.target}")
    summary = store.summary()
    print(
        f"{summary.devices} devices, {summary.open_faults} open faults, "
        f"{summary.open_findings} open findings ({summary.high_findings} high)."
    )
    return 0


def command_report(args: argparse.Namespace, settings: Settings) -> int:
    store = _store(settings)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "inventory.csv").write_text(reports.inventory_csv(store), encoding="utf-8")
    (out / "technical-report.md").write_text(reports.technical_report(store), encoding="utf-8")
    (out / "technical-report.html").write_text(reports.technical_html(store), encoding="utf-8")
    (out / "faults.csv").write_text(reports.fault_log_csv(store), encoding="utf-8")
    print(f"Wrote four reports to {out.resolve()}")
    return 0


def serve(settings: Settings, open_browser: bool = False) -> int:
    import uvicorn

    from .api import create_app

    url = f"http://127.0.0.1:{settings.port}"
    print(f"{APP_NAME}: {APP_TAGLINE}")
    print(f"Dashboard: {url}")
    if open_browser:
        import threading
        import webbrowser

        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(settings), host="127.0.0.1", port=settings.port, log_level="warning")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="manara", description=APP_TAGLINE)
    parser.add_argument("--db", help="path to the SQLite file (default manara.db)")
    parser.add_argument("--port", type=int, help="dashboard port (default 8099)")
    sub = parser.add_subparsers(dest="command")

    demo = sub.add_parser("demo", help="start the simulated fleet, scan it, open the dashboard")
    demo.set_defaults(func=command_demo)

    scan = sub.add_parser("scan", help="run one scan")
    scan.add_argument("--subnet", help="CIDR to scan, for example 192.168.1.0/24")
    scan.add_argument("--simulator", action="store_true", help="scan the simulated devices instead")
    scan.set_defaults(func=command_scan)

    report = sub.add_parser("report", help="write the reports to a directory")
    report.add_argument("--out", default="reports", help="output directory (default reports/)")
    report.set_defaults(func=command_report)

    args = parser.parse_args(argv)
    settings = Settings()
    if args.db:
        settings.db_path = Path(args.db)
    if args.port:
        settings.port = args.port

    if not getattr(args, "func", None):
        return serve(settings, open_browser=True)
    return args.func(args, settings)


if __name__ == "__main__":
    sys.exit(main())
