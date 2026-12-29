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
      <div className="page-head">
        <div>
          <div className="eyebrow">Security</div>
          <h1>Findings</h1>
          <p className="sub">
            Read-only checks against the fleet. The evidence is what the probe saw, not a guess.
          </p>
        </div>
        <div className="page-actions">
          <button className="btn ghost" onClick={() => setShowClosed(!showClosed)}>
            {showClosed ? "Open only" : "Include fixed and accepted"}
          </button>
        </div>
      </div>

      {groups.map((severity) => {
        const rows = findings.filter((finding) => finding.severity === severity);
        if (rows.length === 0) return null;
        return (
          <section key={severity}>
            <div className="group-head">
              <span className={"tag " + severity}>{severity}</span>
              <span className="rule" />
              <span className="count">{rows.length} finding{rows.length === 1 ? "" : "s"}</span>
            </div>
            {rows.map((finding) => (
              <article key={finding.id} className="finding">
                <div className="meta">
                  <div className="code">{finding.code}</div>
                  <div>{finding.device_label ?? "fleet-wide"}</div>
                  <div>first seen {new Date(finding.first_seen).toLocaleDateString()}</div>
                </div>
                <div>
                  <h3>{finding.title}</h3>
                  <p className="evidence">{finding.evidence}</p>
                  {finding.remediation && <p className="fix">{finding.remediation}</p>}
                </div>
                <div className="aside">
                  {finding.status !== "open" && <span className="tag quiet">{finding.status}</span>}
                  {finding.status === "open" && (
                    <div className="row" style={{ gap: 14 }}>
                      <button className="link-btn" onClick={() => setStatus(finding.id, "accepted")}>
                        Accept risk
                      </button>
                      <button className="link-btn" onClick={() => setStatus(finding.id, "fixed")}>
                        Mark fixed
                      </button>
                    </div>
                  )}
                </div>
              </article>
            ))}
          </section>
        );
      })}

      {findings.length === 0 && <div className="empty">No findings. Run a scan first.</div>}
    </>
  );
}
