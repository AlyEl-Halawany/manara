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
      <div className="page-head">
        <div>
          <div className="eyebrow">Output</div>
          <h1>Reports</h1>
          <p className="sub">
            Generated from the database on request, so they always match the dashboard.
          </p>
        </div>
        <div className="page-actions">
          <button className="btn" onClick={() => setPreview(!preview)}>
            {preview ? "Hide printable report" : "View printable report"}
          </button>
        </div>
      </div>

      <div className="section-head">
        <h2>Download</h2>
        <span className="aside">four files</span>
      </div>
      <a className="download" href="/api/reports/inventory.csv">
        <span>
          <span className="name">Inventory</span>
          <span className="desc">One row per device, ready for Excel.</span>
        </span>
        <span className="fmt">CSV</span>
      </a>
      <a className="download" href="/api/reports/faults.csv">
        <span>
          <span className="name">Fault log</span>
          <span className="desc">Every ticket, when it opened and what fixed it.</span>
        </span>
        <span className="fmt">CSV</span>
      </a>
      <a className="download" href="/api/reports/technical.md">
        <span>
          <span className="name">Technical report</span>
          <span className="desc">Scope, method, findings and what was not checked.</span>
        </span>
        <span className="fmt">Markdown</span>
      </a>
      <button className="download" onClick={() => setPreview(!preview)}>
        <span>
          <span className="name">Printable report</span>
          <span className="desc">The same document as a page an auditor can read.</span>
        </span>
        <span className="fmt">{preview ? "Hide" : "View"}</span>
      </button>

      <div className="section-head" style={{ marginTop: 44 }}>
        <h2>Scan history</h2>
        <span className="aside">{scans.length} run{scans.length === 1 ? "" : "s"}</span>
      </div>
      <table>
        <thead>
          <tr>
            <th>Started</th>
            <th>Target</th>
            <th>Mode</th>
            <th className="right">Hosts seen</th>
            <th className="right">New devices</th>
            <th>Finished</th>
          </tr>
        </thead>
        <tbody>
          {scans.map((scan) => (
            <tr key={scan.id} className="static">
              <td className="dim nowrap">{new Date(scan.started_at).toLocaleString()}</td>
              <td className="mono">{scan.target}</td>
              <td className="muted">{scan.mode}</td>
              <td className="right tnum">{scan.hosts_seen}</td>
              <td className="right tnum">{scan.devices_new}</td>
              <td className="dim nowrap">{scan.finished_at ? new Date(scan.finished_at).toLocaleString() : "-"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {scans.length === 0 && <div className="empty">No scans yet.</div>}

      {preview && (
        <div style={{ marginTop: 44 }}>
          <div className="section-head">
            <h2>Printable technical report</h2>
            <span className="aside">
              <a href="/api/reports/technical.html" target="_blank" rel="noreferrer">Open on its own</a>
            </span>
          </div>
          <iframe className="preview" title="Technical report" src="/api/reports/technical.html" />
        </div>
      )}
    </>
  );
}
