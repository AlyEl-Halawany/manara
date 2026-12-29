import { useEffect, useState } from "react";
import { api, Fault, minutes, when } from "../api";

export default function Faults({ onChange }: { onChange: () => void }) {
  const [faults, setFaults] = useState<Fault[]>([]);
  const [downtime, setDowntime] = useState<{ total_minutes: number; per_device: Record<string, number> } | null>(null);
  const [resolution, setResolution] = useState<Record<number, string>>({});

  const load = () => {
    api.faults().then(setFaults);
    fetch("/api/faults/downtime").then((response) => response.json()).then(setDowntime);
  };

  useEffect(load, []);

  const close = async (id: number) => {
    await api.closeFault(id, resolution[id] || "Resolved");
    load();
    onChange();
  };

  const open = faults.filter((fault) => fault.status === "open");
  const closed = faults.filter((fault) => fault.status === "closed");

  return (
    <>
      <div className="topbar">
        <div>
          <h2>Faults</h2>
          <div className="sub">
            {open.length} open, {closed.length} closed. Downtime is counted from the ticket times.
          </div>
        </div>
        {downtime && (
          <div className="badge">fleet downtime {minutes(downtime.total_minutes)}</div>
        )}
      </div>

      <div className="panel">
        <div className="panel-head"><h3>Open tickets</h3></div>
        <table>
          <thead>
            <tr><th>Device</th><th>Fault</th><th>Severity</th><th>Opened</th><th>Open for</th><th>Close</th></tr>
          </thead>
          <tbody>
            {open.map((fault) => (
              <tr key={fault.id} className="static">
                <td className="mono">{fault.device_label}</td>
                <td>{fault.title}</td>
                <td><span className={"badge " + fault.severity}>{fault.severity}</span></td>
                <td className="dim nowrap">{when(fault.opened_at)}</td>
                <td className="dim nowrap">{minutes(Math.round((Date.now() - new Date(fault.opened_at).getTime()) / 60000))}</td>
                <td>
                  <div className="row">
                    <input
                      style={{ width: 160 }}
                      placeholder="resolution"
                      value={resolution[fault.id] ?? ""}
                      onChange={(event) => setResolution({ ...resolution, [fault.id]: event.target.value })}
                    />
                    <button className="btn" onClick={() => close(fault.id)}>Close</button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {open.length === 0 && <div className="panel-body empty">No open tickets.</div>}
      </div>

      <div className="panel" style={{ marginTop: 16 }}>
        <div className="panel-head"><h3>Closed tickets</h3></div>
        <table>
          <thead><tr><th>Device</th><th>Fault</th><th>Opened</th><th>Closed</th><th>Downtime</th><th>Resolution</th></tr></thead>
          <tbody>
            {closed.map((fault) => (
              <tr key={fault.id} className="static">
                <td className="mono">{fault.device_label}</td>
                <td>{fault.title}</td>
                <td className="dim nowrap">{when(fault.opened_at)}</td>
                <td className="dim nowrap">{when(fault.closed_at)}</td>
                <td className="dim nowrap">
                  {fault.closed_at
                    ? minutes(Math.max(0, Math.round((new Date(fault.closed_at).getTime() - new Date(fault.opened_at).getTime()) / 60000)))
                    : "-"}
                </td>
                <td className="muted">{fault.resolution ?? "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {closed.length === 0 && <div className="panel-body empty">Nothing closed yet.</div>}
      </div>
    </>
  );
}
