"""The HTTP surface: a JSON API for the dashboard, and the reports as files."""

from __future__ import annotations

import ipaddress
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from .config import APP_NAME, APP_TAGLINE, Settings, WEB_DIST
from .db import Database
from .discovery.net import interface_subnet, local_ip
from .models import (
    DeviceCreate,
    DeviceDetail,
    DevicePatch,
    Fault,
    FaultClose,
    FaultCreate,
    Finding,
    FindingPatch,
    Handover,
    HandoverCreate,
    Scan,
    ScanRequest,
    Summary,
)
from .services import reports
from .services.faults import fleet_downtime
from .services.scan import ScanRunner
from .store import Store


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or Settings()
    database = Database(settings.db_path)
    store = Store(database)
    runner = ScanRunner()

    app = FastAPI(title=APP_NAME, description=APP_TAGLINE, version="1.0.0")
    app.state.settings = settings
    app.state.store = store
    app.state.runner = runner

    # ------------------------------------------------------------------ summary

    @app.get("/api/summary", response_model=Summary)
    def summary() -> Summary:
        return store.summary()

    @app.get("/api/network")
    def network() -> dict:
        """What Manara would scan if you press the button."""
        try:
            subnet = interface_subnet()
        except Exception:  # a machine with no network at all still gets a page
            subnet = ipaddress.IPv4Network("192.168.1.0/24")
        return {
            "local_ip": local_ip(),
            "subnet": str(subnet),
            "hosts": subnet.num_addresses - 2,
            "mode": "live",
            "simulator_subnet": "10.20.0.0/24",
        }

    # ------------------------------------------------------------------ devices

    @app.get("/api/devices", response_model=list)
    def list_devices(
        kind: Optional[str] = None,
        q: Optional[str] = None,
        up: Optional[bool] = None,
    ):
        return store.list_devices(kind=kind, query=q, up=up)

    @app.get("/api/devices/{device_id}", response_model=DeviceDetail)
    def get_device(device_id: int) -> DeviceDetail:
        device = store.get_device(device_id)
        if device is None:
            raise HTTPException(status_code=404, detail="No such device")
        return device

    @app.post("/api/devices", response_model=DeviceDetail, status_code=201)
    def create_device(payload: DeviceCreate) -> DeviceDetail:
        if store.find_device_by_ip(payload.ip) is not None:
            raise HTTPException(status_code=409, detail=f"{payload.ip} is already on the fleet list")
        return store.create_device(payload)

    @app.patch("/api/devices/{device_id}", response_model=DeviceDetail)
    def update_device(device_id: int, payload: DevicePatch) -> DeviceDetail:
        device = store.update_device(device_id, payload)
        if device is None:
            raise HTTPException(status_code=404, detail="No such device")
        return device

    @app.delete("/api/devices/{device_id}", status_code=204)
    def delete_device(device_id: int) -> Response:
        if not store.delete_device(device_id):
            raise HTTPException(status_code=404, detail="No such device")
        return Response(status_code=204)

    @app.post("/api/devices/{device_id}/handover", response_model=Handover, status_code=201)
    def handover(device_id: int, payload: HandoverCreate) -> Handover:
        if store.get_device(device_id) is None:
            raise HTTPException(status_code=404, detail="No such device")
        payload.device_id = device_id
        return store.add_handover(payload)

    # ------------------------------------------------------------------- faults

    @app.get("/api/faults", response_model=list)
    def list_faults(status: Optional[str] = Query(None, pattern="^(open|closed)$")) -> list[Fault]:
        return store.list_faults(status=status)

    @app.post("/api/faults", response_model=Fault, status_code=201)
    def open_fault(payload: FaultCreate) -> Fault:
        if store.get_device(payload.device_id) is None:
            raise HTTPException(status_code=404, detail="No such device")
        return store.open_fault(payload)

    @app.post("/api/faults/{fault_id}/close", response_model=Fault)
    def close_fault(fault_id: int, payload: FaultClose) -> Fault:
        existing = store.get_fault(fault_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="No such fault")
        if existing.status == "closed":
            raise HTTPException(status_code=409, detail="This ticket is already closed")
        fault = store.close_fault(fault_id, payload.resolution)
        assert fault is not None  # the row was just read
        return fault

    @app.get("/api/faults/downtime")
    def downtime() -> dict:
        return fleet_downtime(store)

    # ----------------------------------------------------------------- findings

    @app.get("/api/findings", response_model=list)
    def list_findings(status: Optional[str] = None) -> list[Finding]:
        return store.list_findings(status=status)

    @app.patch("/api/findings/{finding_id}", response_model=Finding)
    def update_finding(finding_id: int, payload: FindingPatch) -> Finding:
        finding = store.set_finding_status(finding_id, payload)
        if finding is None:
            raise HTTPException(status_code=404, detail="No such finding")
        return finding

    # -------------------------------------------------------------------- scans

    @app.get("/api/scans", response_model=list[Scan])
    def list_scans() -> list[Scan]:
        return store.list_scans()

    @app.post("/api/scan", status_code=202)
    def start_scan(payload: ScanRequest) -> dict:
        started = runner.start(
            store, settings, subnet=payload.subnet, mode=payload.mode,
            check_credentials=payload.check_credentials,
        )
        if not started:
            raise HTTPException(status_code=409, detail="A scan is already running")
        return {"started": True, "mode": payload.mode}

    @app.get("/api/scan/status")
    def scan_status() -> dict:
        return runner.status()

    # ------------------------------------------------------------------ reports

    @app.get("/api/reports/inventory.csv")
    def inventory_csv() -> Response:
        return Response(
            reports.inventory_csv(store),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="manara-inventory.csv"'},
        )

    @app.get("/api/reports/faults.csv")
    def faults_csv() -> Response:
        return Response(
            reports.fault_log_csv(store),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="manara-faults.csv"'},
        )

    @app.get("/api/reports/technical.md")
    def technical_md() -> Response:
        return Response(
            reports.technical_report(store),
            media_type="text/markdown",
            headers={"Content-Disposition": 'attachment; filename="manara-technical-report.md"'},
        )

    @app.get("/api/reports/technical.html")
    def technical_html() -> HTMLResponse:
        return HTMLResponse(reports.technical_html(store))

    # ----------------------------------------------------------------- dashboard

    dist: Path = WEB_DIST
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/", response_class=HTMLResponse)
        def index() -> HTMLResponse:
            return HTMLResponse((dist / "index.html").read_text(encoding="utf-8"))

        @app.get("/{path:path}", response_class=HTMLResponse)
        def spa(path: str) -> HTMLResponse:
            if path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found")
            return HTMLResponse((dist / "index.html").read_text(encoding="utf-8"))
    else:
        @app.get("/", response_class=PlainTextResponse)
        def no_dashboard() -> str:
            return (
                "Manara is running, but the dashboard has not been built yet.\n"
                "Run: cd web && npm install && npm run build\n"
                "The API is live at /docs\n"
            )

    return app
