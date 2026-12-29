import { useEffect, useState } from "react";
import { api, Device, DeviceDetail, Kind, minutes, when } from "../api";

const KINDS: { id: string; label: string }[] = [
  { id: "", label: "All devices" },
  { id: "printer", label: "Printers" },
  { id: "camera", label: "Cameras" },
  { id: "host", label: "Other hosts" },
];

export default function Devices({ onChange }: { onChange: () => void }) {
  const [devices, setDevices] = useState<Device[]>([]);
  const [kind, setKind] = useState("");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<number | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      api.devices({ kind: kind || undefined, q: query || undefined }).then(setDevices);
    }, 150);
    return () => window.clearTimeout(timer);
  }, [kind, query, selected]);

  return (
    <>
      <div className="topbar">
        <div>
          <h2>Devices</h2>
          <div className="sub">Everything discovery found, plus anything registered by hand.</div>
        </div>
        <div className="row">
          <input
            style={{ width: 220 }}
            placeholder="Search IP, host, holder"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <select style={{ width: 160 }} value={kind} onChange={(event) => setKind(event.target.value)}>
            {KINDS.map((item) => (
              <option key={item.id} value={item.id}>{item.label}</option>
            ))}
          </select>
        </div>
      </div>

      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>Status</th>
              <th>Address</th>
              <th>Host</th>
              <th>Type</th>
              <th>Model</th>
              <th>Location</th>
              <th>Holder</th>
              <th>Seen</th>
            </tr>
          </thead>
          <tbody>
            {devices.map((device) => (
              <tr key={device.id} onClick={() => setSelected(device.id)}>
                <td className="nowrap">
                  <span className={"dot " + (device.is_up ? "up" : "down")} />
                  <span className="dim">{device.is_up ? "up" : "down"}</span>
                </td>
                <td className="mono nowrap">{device.ip}</td>
                <td>{device.hostname ?? <span className="dim">unknown</span>}</td>
                <td><span className="badge kind">{device.kind}</span></td>
                <td>{device.model ?? <span className="dim">-</span>}</td>
                <td>{device.location ?? <span className="dim">unassigned</span>}</td>
                <td>{device.holder ?? <span className="dim">-</span>}</td>
                <td className="dim nowrap">{when(device.last_seen)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {devices.length === 0 && <div className="panel-body empty">Nothing here yet. Run a scan from the overview.</div>}
      </div>

      {selected !== null && (
        <DeviceDrawer
          id={selected}
          onClose={() => setSelected(null)}
          onChanged={() => { onChange(); setSelected(selected); }}
        />
      )}
    </>
  );
}

function DeviceDrawer({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const [device, setDevice] = useState<DeviceDetail | null>(null);
  const [form, setForm] = useState({ location: "", holder: "", department: "", warranty_until: "", serial: "", notes: "" });
  const [saving, setSaving] = useState(false);
  const [faultTitle, setFaultTitle] = useState("");
  const [faultSeverity, setFaultSeverity] = useState("medium");
  const [resolution, setResolution] = useState("");
  const [handoverTo, setHandoverTo] = useState("");

  const load = () =>
    api.device(id).then((value) => {
      setDevice(value);
      setForm({
        location: value.location ?? "",
        holder: value.holder ?? "",
        department: value.department ?? "",
        warranty_until: value.warranty_until ?? "",
        serial: value.serial ?? "",
        notes: value.notes ?? "",
      });
    });

  useEffect(() => { load(); }, [id]);

  const save = async () => {
    setSaving(true);
    await api.updateDevice(id, { ...form, kind: device?.kind as Kind });
    await load();
    setSaving(false);
    onChanged();
  };

  const openFault = async () => {
    if (!faultTitle.trim()) return;
    await api.openFault({ device_id: id, title: faultTitle, severity: faultSeverity as "low" | "medium" | "high" });
    setFaultTitle("");
    await load();
    onChanged();
  };

  const closeFault = async (faultId: number) => {
    await api.closeFault(faultId, resolution || "Resolved");
    setResolution("");
    await load();
    onChanged();
  };

  const handover = async () => {
    if (!handoverTo.trim()) return;
    await api.handover(id, handoverTo, "Recorded from the device page");
    setHandoverTo("");
    await load();
    onChanged();
  };

  if (!device) return null;
  const openFaults = device.faults.filter((fault) => fault.status === "open");

  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} />
      <aside className="drawer">
        <button className="btn ghost close" onClick={onClose}>Close</button>
        <h2>{device.hostname ?? device.ip}</h2>
        <div className="mono dim">
          {device.ip} &middot; {device.kind} &middot; {device.is_up ? "answering" : "not answering"}
        </div>

        <div className="stats" style={{ marginTop: 18, gridTemplateColumns: "repeat(3, 1fr)" }}>
          <div className="stat"><div className="label">Uptime</div><div className="value" style={{ fontSize: 20 }}>{device.uptime_pct ?? "-"}%</div></div>
          <div className="stat"><div className="label">Downtime</div><div className="value" style={{ fontSize: 20 }}>{minutes(device.downtime_minutes)}</div></div>
          <div className="stat"><div className="label">Open faults</div><div className="value" style={{ fontSize: 20 }}>{openFaults.length}</div></div>
        </div>

        <div className="section">
          <h4>Asset record</h4>
          <dl className="kv">
            <dt>Model</dt><dd>{device.model ?? "-"}</dd>
            <dt>Serial</dt><dd className="mono">{device.serial ?? "-"}</dd>
            <dt>MAC</dt><dd className="mono">{device.mac ?? "-"}</dd>
            <dt>Vendor</dt><dd>{device.vendor ?? "-"}</dd>
            <dt>Firmware</dt><dd className="mono">{device.firmware ?? "-"}</dd>
            <dt>First seen</dt><dd>{new Date(device.first_seen).toLocaleString()}</dd>
            <dt>Source</dt><dd>{device.source}</dd>
          </dl>
        </div>

        <div className="section">
          <h4>Open ports</h4>
          <table>
            <thead><tr><th>Port</th><th>Service</th><th>Detail</th></tr></thead>
            <tbody>
              {device.services.map((service) => (
                <tr key={service.port + service.proto} className="static">
                  <td className="mono">{service.port}/{service.proto}</td>
                  <td>{service.service}</td>
                  <td className="dim">{service.detail ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {device.services.length === 0 && <div className="empty">No ports answered.</div>}
        </div>

        <div className="section">
          <h4>Findings on this device</h4>
          {device.findings.length === 0 && <div className="empty">Clean.</div>}
          {device.findings.map((finding) => (
            <div key={finding.id} className={"finding " + finding.severity}>
              <div className="head">
                <strong>{finding.title}</strong>
                <span className={"badge " + finding.severity}>{finding.severity}</span>
              </div>
              <p className="mono dim">{finding.code} &middot; {finding.status}</p>
              <p>{finding.evidence}</p>
            </div>
          ))}
        </div>

        <div className="section">
          <h4>Faults</h4>
          {device.faults.length === 0 && <div className="empty">No tickets on this device.</div>}
          {device.faults.map((fault) => (
            <div key={fault.id} className="finding" style={{ borderLeftColor: fault.status === "open" ? "var(--high)" : "var(--line)" }}>
              <div className="head">
                <strong>{fault.title}</strong>
                <span className={"badge " + (fault.status === "open" ? fault.severity : "ok")}>{fault.status}</span>
              </div>
              <p className="dim">
                opened {when(fault.opened_at)} by {fault.opened_by}
                {fault.closed_at ? `, closed ${when(fault.closed_at)}` : ""}
              </p>
              {fault.detail && <p>{fault.detail}</p>}
              {fault.resolution && <p className="fix">Resolution: {fault.resolution}</p>}
              {fault.status === "open" && (
                <div className="row" style={{ marginTop: 8 }}>
                  <input placeholder="What fixed it?" value={resolution} onChange={(event) => setResolution(event.target.value)} />
                  <button className="btn" onClick={() => closeFault(fault.id)}>Close ticket</button>
                </div>
              )}
            </div>
          ))}
          <div className="row" style={{ marginTop: 8 }}>
            <input placeholder="New fault, e.g. paper jam in tray 2" value={faultTitle} onChange={(event) => setFaultTitle(event.target.value)} />
            <select style={{ width: 130 }} value={faultSeverity} onChange={(event) => setFaultSeverity(event.target.value)}>
              <option value="low">low</option>
              <option value="medium">medium</option>
              <option value="high">high</option>
            </select>
            <button className="btn" onClick={openFault}>Open ticket</button>
          </div>
        </div>

        <div className="section">
          <h4>Handover log</h4>
          {device.handovers.length === 0 && <div className="empty">Never handed over.</div>}
          {device.handovers.map((entry) => (
            <p key={entry.id} className="muted" style={{ margin: "0 0 6px" }}>
              {when(entry.at)}: {entry.from_holder ?? "unassigned"} &rarr; <strong>{entry.to_holder}</strong>
              {entry.note ? ` - ${entry.note}` : ""}
            </p>
          ))}
          <div className="row" style={{ marginTop: 8 }}>
            <input placeholder="Hand over to" value={handoverTo} onChange={(event) => setHandoverTo(event.target.value)} />
            <button className="btn" onClick={handover}>Record</button>
          </div>
        </div>

        <div className="section">
          <h4>Edit asset record</h4>
          <div className="grid-2" style={{ gap: 12 }}>
            <label className="field"><span>Location</span>
              <input value={form.location} onChange={(event) => setForm({ ...form, location: event.target.value })} />
            </label>
            <label className="field"><span>Holder</span>
              <input value={form.holder} onChange={(event) => setForm({ ...form, holder: event.target.value })} />
            </label>
            <label className="field"><span>Department</span>
              <input value={form.department} onChange={(event) => setForm({ ...form, department: event.target.value })} />
            </label>
            <label className="field"><span>Warranty until</span>
              <input placeholder="YYYY-MM-DD" value={form.warranty_until} onChange={(event) => setForm({ ...form, warranty_until: event.target.value })} />
            </label>
            <label className="field"><span>Serial</span>
              <input value={form.serial} onChange={(event) => setForm({ ...form, serial: event.target.value })} />
            </label>
          </div>
          <label className="field"><span>Notes</span>
            <textarea rows={2} value={form.notes} onChange={(event) => setForm({ ...form, notes: event.target.value })} />
          </label>
          <button className="btn primary" onClick={save} disabled={saving}>
            {saving ? "Saving..." : "Save"}
          </button>
        </div>
      </aside>
    </>
  );
}
