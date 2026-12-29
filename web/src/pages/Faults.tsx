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
      <div className="page-head">
        <div>
          <div className="eyebrow">Tickets</div>
          <h1>Faults</h1>
          <p className="sub">
            {open.length} open, {closed.length} closed. Downtime is counted from the ticket times.
          </p>
        </div>
        {downtime && (
          <div className="page-actions">
            <span className="mono dim">fleet downtime {minutes(downtime.total_minutes)}</span>
          </div>
        )}
      </div>

      <div className="section-head">
        <h2>Open tickets</h2>
        <span className="aside">{open.length} open</span>
      </div>
      <table>
        <thead>
          <tr>
            <th>Device</th>
            <th>Fault</th>
            <th>Severity</th>
            <th>Opened</th>
            <th>Open for</th>
            <th className="right">Close</th>
          </tr>
        </thead>
        <tbody>
          {open.map((fault) => (
            <tr key={fault.id} className="static">
              <td className="mono nowrap">{fault.device_label}</td>
              <td>{fault.title}</td>
              <td><span className={"tag " + fault.severity}>{fault.severity}</span></td>
              <td className="dim nowrap">{when(fault.opened_at)}</td>
              <td className="dim nowrap tnum">
                {minutes(Math.round((Date.now() - new Date(fault.opened_at).getTime()) / 60000))}
              </td>
              <td>
                <div className="row" style={{ justifyContent: "flex-end" }}>
                  <input
                    style={{ width: 150 }}
                    placeholder="resolution"
                    value={resolution[fault.id] ?? ""}
                    onChange={(event) => setResolution({ ...resolution, [fault.id]: event.target.value })}
                  />
                  <button className="btn sm" onClick={() => close(fault.id)}>Close</button>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {open.length === 0 && <div className="empty">No open tickets.</div>}

      <div className="section-head" style={{ marginTop: 44 }}>
        <h2>Closed tickets</h2>
        <span className="aside">{closed.length} closed</span>
      </div>
      <table>
        <thead>
          <tr>
            <th>Device</th>
            <th>Fault</th>
            <th>Opened</th>
            <th>Closed</th>
            <th>Downtime</th>
            <th>Resolution</th>
          </tr>
        </thead>
        <tbody>
          {closed.map((fault) => (
            <tr key={fault.id} className="static">
              <td className="mono nowrap">{fault.device_label}</td>
              <td>{fault.title}</td>
              <td className="dim nowrap">{when(fault.opened_at)}</td>
              <td className="dim nowrap">{when(fault.closed_at)}</td>
              <td className="dim nowrap tnum">
                {fault.closed_at
                  ? minutes(Math.max(0, Math.round((new Date(fault.closed_at).getTime() - new Date(fault.opened_at).getTime()) / 60000)))
                  : "-"}
              </td>
              <td className="muted">{fault.resolution ?? "-"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {closed.length === 0 && <div className="empty">Nothing closed yet.</div>}
    </>
  );
}
