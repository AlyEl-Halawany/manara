import { useEffect, useState } from "react";
import { api, Scan } from "../api";

export default function Reports() {
  const [scans, setScans] = useState<Scan[]>([]);
  const [preview, setPreview] = useState(false);

  useEffect(() => {
    api.scans().then(setScans).catch(() => setScans([]));
  }, []);

  return (
    <>
      <div className="topbar">
        <div>
          <h2>Reports</h2>
          <div className="sub">Generated from the database on request, so they always match the dashboard.</div>
        </div>
      </div>

      <div className="grid-2">
        <div className="panel">
          <div className="panel-head"><h3>Download</h3></div>
          <div className="panel-body">
            <p className="muted">
              The inventory is one row per device, ready for Excel. The technical report is the same
              document an auditor would read: scope, method, findings and what was not checked.
            </p>
            <div className="row">
              <a className="btn" href="/api/reports/inventory.csv">Inventory (CSV)</a>
              <a className="btn" href="/api/reports/faults.csv">Fault log (CSV)</a>
              <a className="btn" href="/api/reports/technical.md">Technical report (Markdown)</a>
              <button className="btn primary" onClick={() => setPreview(!preview)}>
                {preview ? "Hide" : "View"} printable report
              </button>
            </div>
          </div>
        </div>

        <div className="panel">
          <div className="panel-head"><h3>Scan history</h3></div>
          <table>
            <thead><tr><th>When</th><th>Target</th><th>Mode</th><th>Hosts</th><th>New</th></tr></thead>
            <tbody>
              {scans.map((scan) => (
                <tr key={scan.id} className="static">
                  <td className="dim nowrap">{new Date(scan.started_at).toLocaleString()}</td>
                  <td className="mono">{scan.target}</td>
                  <td>{scan.mode}</td>
                  <td>{scan.hosts_seen}</td>
                  <td>{scan.devices_new}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {scans.length === 0 && <div className="panel-body empty">No scans yet.</div>}
        </div>
      </div>

      {preview && (
        <div className="panel" style={{ marginTop: 16 }}>
          <div className="panel-head"><h3>Printable technical report</h3></div>
          <iframe
            title="Technical report"
            src="/api/reports/technical.html"
            style={{ width: "100%", height: 720, border: 0, background: "#fff", borderRadius: 8 }}
          />
        </div>
      )}
    </>
  );
}
