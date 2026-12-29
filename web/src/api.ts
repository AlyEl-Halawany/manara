// One small client for the JSON API. No state library: the pages fetch what
// they need and re-fetch after a write, which is enough for a tool this size.

export type Kind = "printer" | "camera" | "host" | "unknown";
export type Severity = "low" | "medium" | "high";

export interface Device {
  id: number;
  ip: string;
  mac: string | null;
  hostname: string | null;
  vendor: string | null;
  kind: Kind;
  model: string | null;
  serial: string | null;
  firmware: string | null;
  location: string | null;
  holder: string | null;
  department: string | null;
  warranty_until: string | null;
  notes: string | null;
  source: string;
  first_seen: string;
  last_seen: string;
  is_up: boolean;
  latency_ms: number | null;
}

export interface Service {
  port: number;
  proto: string;
  service: string | null;
  detail: string | null;
  first_seen: string | null;
  last_seen: string | null;
}

export interface Fault {
  id: number;
  device_id: number;
  title: string;
  detail: string | null;
  severity: Severity;
  status: "open" | "closed";
  opened_at: string;
  closed_at: string | null;
  resolution: string | null;
  opened_by: string;
  device_label: string | null;
}

export interface Handover {
  id: number;
  device_id: number;
  from_holder: string | null;
  to_holder: string;
  at: string;
  note: string | null;
}

export interface Finding {
  id: number;
  device_id: number | null;
  code: string;
  title: string;
  severity: Severity;
  evidence: string | null;
  remediation: string | null;
  status: "open" | "accepted" | "fixed";
  first_seen: string;
  last_seen: string;
  device_label: string | null;
}

export interface DeviceDetail extends Device {
  services: Service[];
  faults: Fault[];
  handovers: Handover[];
  findings: Finding[];
  uptime_pct: number | null;
  downtime_minutes: number | null;
}

export interface Scan {
  id: number;
  started_at: string;
  finished_at: string | null;
  target: string;
  mode: string;
  status: string;
  hosts_seen: number;
  devices_new: number;
  error: string | null;
}

export interface Summary {
  devices: number;
  printers: number;
  cameras: number;
  hosts: number;
  down: number;
  open_faults: number;
  open_findings: number;
  high_findings: number;
  last_scan: Scan | null;
}

export interface Network {
  local_ip: string;
  subnet: string;
  hosts: number;
  mode: string;
  simulator_subnet: string;
}

export interface ScanStatus {
  running: boolean;
  step: string;
  done: number;
  total: number;
  error: string | null;
  scan_id: number | null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: init?.body ? { "Content-Type": "application/json" } : undefined,
    ...init,
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${body}`);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  summary: () => request<Summary>("/api/summary"),
  network: () => request<Network>("/api/network"),
  devices: (params: { kind?: string; q?: string } = {}) => {
    const search = new URLSearchParams();
    if (params.kind) search.set("kind", params.kind);
    if (params.q) search.set("q", params.q);
    const suffix = search.toString() ? `?${search}` : "";
    return request<Device[]>(`/api/devices${suffix}`);
  },
  device: (id: number) => request<DeviceDetail>(`/api/devices/${id}`),
  updateDevice: (id: number, patch: Partial<Device>) =>
    request<DeviceDetail>(`/api/devices/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  deleteDevice: (id: number) => request<void>(`/api/devices/${id}`, { method: "DELETE" }),
  handover: (id: number, to_holder: string, note: string) =>
    request<Handover>(`/api/devices/${id}/handover`, {
      method: "POST",
      body: JSON.stringify({ device_id: id, to_holder, note }),
    }),
  faults: (status?: string) =>
    request<Fault[]>(`/api/faults${status ? `?status=${status}` : ""}`),
  openFault: (payload: { device_id: number; title: string; detail?: string; severity: Severity }) =>
    request<Fault>("/api/faults", { method: "POST", body: JSON.stringify(payload) }),
  closeFault: (id: number, resolution: string) =>
    request<Fault>(`/api/faults/${id}/close`, { method: "POST", body: JSON.stringify({ resolution }) }),
  findings: (status?: string) =>
    request<Finding[]>(`/api/findings${status ? `?status=${status}` : ""}`),
  setFinding: (id: number, status: string) =>
    request<Finding>(`/api/findings/${id}`, { method: "PATCH", body: JSON.stringify({ status }) }),
  scans: () => request<Scan[]>("/api/scans"),
  startScan: (mode: "live" | "simulator", subnet?: string) =>
    request<{ started: boolean }>("/api/scan", {
      method: "POST",
      body: JSON.stringify({ mode, subnet: subnet || null }),
    }),
  scanStatus: () => request<ScanStatus>("/api/scan/status"),
};

export function when(iso: string | null): string {
  if (!iso) return "-";
  const date = new Date(iso);
  const diff = (Date.now() - date.getTime()) / 1000;
  if (diff < 90) return "just now";
  if (diff < 3600) return `${Math.round(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.round(diff / 3600)} h ago`;
  return date.toLocaleDateString(undefined, { day: "2-digit", month: "short" });
}

export function minutes(value: number | null): string {
  if (value === null) return "-";
  if (value < 60) return `${value} min`;
  const hours = Math.floor(value / 60);
  if (hours < 48) return `${hours} h ${value % 60} min`;
  return `${Math.round(hours / 24)} d`;
}
