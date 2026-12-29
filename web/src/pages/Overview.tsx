import { useEffect, useRef, useState } from "react";
import { api, Finding, Network, ScanStatus, Summary, when } from "../api";
import type { Page } from "../App";

interface Props {
  summary: Summary | null;
  onChange: () => void;
  go: (page: Page) => void;
}

export default function Overview({ summary, onChange, go }: Props) {
  const [network, setNetwork] = useState<Network | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [mode, setMode] = useState<"simulator" | "live">("simulator");
  const [subnet, setSubnet] = useState("");
  const [status, setStatus] = useState<ScanStatus | null>(null);
  const timer = useRef<number | null>(null);

  useEffect(() => {
    api.network().then((value) => {
      setNetwork(value);
      setSubnet(value.subnet);
    });
  }, []);

  useEffect(() => {
    api.findings("open").then(setFindings).catch(() => setFindings([]));
  }, [summary]);

  useEffect(() => () => { if (timer.current) window.clearInterval(timer.current); }, []);

  const start = async () => {
    await api.startScan(mode, mode === "live" ? subnet : undefined);
    setStatus({ running: true, step: "Starting", done: 0, total: 0, error: null, scan_id: null });
    timer.current = window.setInterval(async () => {
      const current = await api.scanStatus();
      setStatus(current);
      if (!current.running && timer.current) {
        window.clearInterval(timer.current);
        onChange();
      }
    }, 600);
  };

  const high = findings.filter((finding) => finding.severity === "high");
  const percent = status && status.total ? Math.round((status.done / status.total) * 100) : 8;

  return (
    <>
      <div className="topbar">
        <div>
          <h2>Fleet overview</h2>
          <div className="sub">
            {summary ? `${summary.devices} devices on record, ${summary.down} not answering` : "Loading"}
          </div>
        </div>
        <div className="row">
          <button className="btn" onClick={() => go("reports")}>Reports</button>
        </div>
      </div>

      <div className="stats">
        <Stat label="Devices" value={summary?.devices ?? 0} foot={`${summary?.printers ?? 0} printers, ${summary?.cameras ?? 0} cameras`} />
        <Stat label="Not answering" value={summary?.down ?? 0} tone={summary && summary.down > 0 ? "alert" : "ok"} foot="at last scan" />
        <Stat label="Open faults" value={summary?.open_faults ?? 0} tone={summary && summary.open_faults > 0 ? "warn" : "ok"} foot="tickets" />
        <Stat label="Open findings" value={summary?.open_findings ?? 0} tone={summary && summary.open_findings > 0 ? "warn" : "ok"} foot={`${summary?.high_findings ?? 0} high severity`} />
        <Stat label="Last scan" value={summary?.last_scan ? when(summary.last_scan.finished_at) : "-"} foot={summary?.last_scan?.target ?? "none yet"} small />
      </div>

      <div className="grid-2">
        <div className="panel">
          <div className="panel-head">
            <h3>Highest risk findings</h3>
            <button className="link" onClick={() => go("findings")}>all {findings.length}</button>
          </div>
          <div className="panel-body">
            {findings.length === 0 && <div className="empty">No open findings. Run a scan to check the network.</div>}
            {findings.slice(0, 4).map((finding) => (
              <div key={finding.id} className={"finding " + finding.severity}>
                <div className="head">
                  <strong>{finding.title}</strong>
                  <span className={"badge " + finding.severity}>{finding.severity}</span>
                </div>
                <p className="mono dim">{finding.code} &middot; {finding.device_label ?? "unknown device"}</p>
                <p>{finding.evidence}</p>
              </div>
            ))}
            {high.length > 0 && (
              <p className="hint">
                {high.length} high severity finding{high.length === 1 ? "" : "s"} should be dealt with before the next audit.
              </p>
            )}
          </div>
        </div>

        <div className="panel">
          <div className="panel-head">
            <h3>Run a scan</h3>
          </div>
          <div className="panel-body">
            <label className="field">
              <span>Mode</span>
              <select value={mode} onChange={(event) => setMode(event.target.value as "live" | "simulator")}>
                <option value="simulator">Simulator (no hardware)</option>
                <option value="live">This network</option>
              </select>
            </label>
            <label className="field">
              <span>Target</span>
              <input
                value={mode === "live" ? subnet : network?.simulator_subnet ?? "10.20.0.0/24"}
                onChange={(event) => setSubnet(event.target.value)}
                disabled={mode === "simulator"}
              />
            </label>
            <p className="hint">
              {mode === "live"
                ? "Scans the subnet this machine is on. Only scan a network you are responsible for."
                : "Stands up eight fake printers, cameras and hosts on loopback and scans them for real."}
            </p>
            <button className="btn primary" onClick={start} disabled={status?.running}>
              {status?.running ? "Scanning..." : "Start scan"}
            </button>
            {status?.running && (
              <>
                <div className="progress"><i style={{ width: `${percent}%` }} /></div>
                <p className="hint mono">{status.step} ({status.done}/{status.total})</p>
              </>
            )}
            {status?.error && <p className="hint" style={{ color: "var(--high)" }}>{status.error}</p>}
          </div>
        </div>
      </div>
    </>
  );
}

function Stat({ label, value, foot, tone, small }: { label: string; value: number | string; foot?: string; tone?: string; small?: boolean }) {
  return (
    <div className="stat">
      <div className="label">{label}</div>
      <div className={"value " + (tone ?? "")} style={small ? { fontSize: 18 } : undefined}>{value}</div>
      {foot && <div className="foot">{foot}</div>}
    </div>
  );
}
