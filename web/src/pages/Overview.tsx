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
  const [problem, setProblem] = useState<string | null>(null);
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

  // Follow a scan that is already under way, wherever it was started from.
  useEffect(() => {
    api.scanStatus()
      .then((current) => {
        setStatus(current);
        if (current.running) watch();
      })
      .catch(() => undefined);
  }, []);

  const watch = () => {
    if (timer.current) window.clearInterval(timer.current);
    timer.current = window.setInterval(async () => {
      const current = await api.scanStatus();
      setStatus(current);
      if (!current.running && timer.current) {
        window.clearInterval(timer.current);
        timer.current = null;
        onChange();
      }
    }, 600);
  };

  const start = async () => {
    setProblem(null);
    try {
      await api.startScan(mode, mode === "live" ? subnet : undefined);
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      setProblem(
        message.includes("409")
          ? "A scan is already running. The progress below is that scan."
          : "The scan could not be started.",
      );
      const current = await api.scanStatus().catch(() => null);
      if (current) {
        setStatus(current);
        if (current.running) watch();
      }
      return;
    }
    setStatus({ running: true, step: "Starting", done: 0, total: 0, error: null, scan_id: null });
    watch();
  };

  const high = findings.filter((finding) => finding.severity === "high");
  const percent = status && status.total ? Math.round((status.done / status.total) * 100) : 8;

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Fleet</div>
          <h1>Overview</h1>
          <p className="sub">
            {summary
              ? `${summary.devices} devices on record, ${summary.down} not answering. Findings are the checks that failed on the last scan.`
              : "Loading the fleet."}
          </p>
        </div>
        <div className="page-actions">
          <button className="btn" onClick={() => go("reports")}>Reports</button>
        </div>
      </div>

      <div className="figures">
        <Figure
          label="Devices"
          value={summary?.devices ?? 0}
          foot={`${summary?.printers ?? 0} printers, ${summary?.cameras ?? 0} cameras`}
        />
        <Figure
          label="Not answering"
          value={summary?.down ?? 0}
          tone={summary && summary.down > 0 ? "alert" : undefined}
          foot="at last scan"
        />
        <Figure
          label="Open faults"
          value={summary?.open_faults ?? 0}
          foot="tickets"
        />
        <Figure
          label="Open findings"
          value={summary?.open_findings ?? 0}
          tone={summary && summary.open_findings > 0 ? "warn" : undefined}
          foot={`${summary?.high_findings ?? 0} high severity`}
        />
        <Figure
          label="Last scan"
          value={summary?.last_scan ? when(summary.last_scan.finished_at) : "-"}
          foot={summary?.last_scan?.target ?? "none yet"}
          text
        />
      </div>

      <div className="split">
        <section>
          <div className="section-head">
            <h2>Highest risk findings</h2>
            <span className="aside">
              {findings.length > 0 ? (
                <button className="link-btn" onClick={() => go("findings")}>
                  All {findings.length}
                </button>
              ) : null}
            </span>
          </div>

          {findings.length === 0 && (
            <div className="empty">No open findings. Run a scan to check the network.</div>
          )}

          {findings.slice(0, 4).map((finding) => (
            <article key={finding.id} className="finding">
              <div className="meta">
                <div className="code">{finding.code}</div>
                <div>{finding.device_label ?? "fleet-wide"}</div>
              </div>
              <div>
                <h3>{finding.title}</h3>
                <p className="evidence">{finding.evidence}</p>
              </div>
              <div className="aside">
                <span className={"tag " + finding.severity}>{finding.severity}</span>
              </div>
            </article>
          ))}

          {high.length > 0 && (
            <p className="hint">
              {high.length} high severity finding{high.length === 1 ? "" : "s"} should be dealt
              with before the next audit.
            </p>
          )}
        </section>

        <section>
          <div className="section-head">
            <h2>Run a scan</h2>
            <span className="aside">{mode === "live" ? "This network" : "Simulator"}</span>
          </div>

          <div style={{ paddingTop: 20 }}>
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
                className="mono"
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
            {problem && <p className="error">{problem}</p>}
            {status?.error && <p className="error">{status.error}</p>}
          </div>
        </section>
      </div>
    </>
  );
}

function Figure({ label, value, foot, tone, text }: {
  label: string;
  value: number | string;
  foot?: string;
  tone?: string;
  text?: boolean;
}) {
  return (
    <div className="figure">
      <div className="label">{label}</div>
      <div className={["value", text ? "text" : "", tone ?? ""].filter(Boolean).join(" ")}>{value}</div>
      {foot && <div className="foot">{foot}</div>}
    </div>
  );
}
