import { useEffect, useState } from "react";
import { api, Finding } from "../api";

export default function Findings({ onChange }: { onChange: () => void }) {
  const [findings, setFindings] = useState<Finding[]>([]);
  const [showClosed, setShowClosed] = useState(false);

  const load = () => {
    api.findings(showClosed ? undefined : "open").then(setFindings).catch(() => setFindings([]));
  };

  useEffect(load, [showClosed]);

  const setStatus = async (id: number, status: string) => {
    await api.setFinding(id, status);
    load();
    onChange();
  };

  const groups = ["high", "medium", "low"] as const;

  return (
    <>
      <div className="topbar">
        <div>
          <h2>Security findings</h2>
          <div className="sub">Read-only checks against the fleet. The evidence is what the probe saw.</div>
        </div>
        <div className="row">
          <button className="btn ghost" onClick={() => setShowClosed(!showClosed)}>
            {showClosed ? "Open only" : "Include fixed and accepted"}
          </button>
        </div>
      </div>

      {groups.map((severity) => {
        const rows = findings.filter((finding) => finding.severity === severity);
        if (rows.length === 0) return null;
        return (
          <div className="section" key={severity}>
            <h4>{severity} severity ({rows.length})</h4>
            {rows.map((finding) => (
              <div key={finding.id} className={"finding " + finding.severity}>
                <div className="head">
                  <div>
                    <strong>{finding.title}</strong>
                    <div className="mono dim" style={{ fontSize: 12, marginTop: 3 }}>
                      {finding.code} &middot; {finding.device_label ?? "fleet-wide"} &middot; first seen{" "}
                      {new Date(finding.first_seen).toLocaleDateString()}
                    </div>
                  </div>
                  <div className="row" style={{ gap: 6 }}>
                    {finding.status !== "open" && <span className="badge">{finding.status}</span>}
                    <span className={"badge " + finding.severity}>{finding.severity}</span>
                  </div>
                </div>
                <p>{finding.evidence}</p>
                <p className="fix">{finding.remediation}</p>
                {finding.status === "open" && (
                  <div className="row" style={{ marginTop: 8 }}>
                    <button className="btn ghost" onClick={() => setStatus(finding.id, "accepted")}>Accept risk</button>
                    <button className="btn ghost" onClick={() => setStatus(finding.id, "fixed")}>Mark fixed</button>
                  </div>
                )}
              </div>
            ))}
          </div>
        );
      })}

      {findings.length === 0 && <div className="empty">No findings. Run a scan first.</div>}
    </>
  );
}
