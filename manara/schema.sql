-- Manara schema. One file, applied on every start with IF NOT EXISTS,
-- so an existing database keeps working after an upgrade.

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- One row per device the tool knows about, discovered or registered by hand.
CREATE TABLE IF NOT EXISTS devices (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ip              TEXT NOT NULL,
    mac             TEXT,
    hostname        TEXT,
    vendor          TEXT,
    kind            TEXT NOT NULL DEFAULT 'unknown',   -- printer | camera | host | unknown
    model           TEXT,
    serial          TEXT,
    firmware        TEXT,
    location        TEXT,
    holder          TEXT,                              -- who is responsible for it
    department      TEXT,
    warranty_until  TEXT,
    notes           TEXT,
    source          TEXT NOT NULL DEFAULT 'discovered',-- discovered | registered
    first_seen      TEXT NOT NULL,
    last_seen       TEXT NOT NULL,
    is_up           INTEGER NOT NULL DEFAULT 1,
    latency_ms      REAL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_devices_ip   ON devices(ip);
CREATE INDEX        IF NOT EXISTS idx_devices_kind ON devices(kind);

-- Open ports found on a device, with whatever the probe learned about them.
CREATE TABLE IF NOT EXISTS services (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    port        INTEGER NOT NULL,
    proto       TEXT NOT NULL DEFAULT 'tcp',
    service     TEXT,
    detail      TEXT,
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL,
    UNIQUE(device_id, port, proto)
);

-- Handover log: who had the device, who has it now.
CREATE TABLE IF NOT EXISTS handovers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    from_holder TEXT,
    to_holder   TEXT NOT NULL,
    at          TEXT NOT NULL,
    note        TEXT
);

-- Fault tickets. A ticket is opened by hand or by the scanner when a device
-- that used to answer stops answering, and is closed when it is back.
CREATE TABLE IF NOT EXISTS faults (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    detail      TEXT,
    severity    TEXT NOT NULL DEFAULT 'medium',        -- low | medium | high
    status      TEXT NOT NULL DEFAULT 'open',          -- open | closed
    opened_at   TEXT NOT NULL,
    closed_at   TEXT,
    resolution  TEXT,
    opened_by   TEXT NOT NULL DEFAULT 'manual'         -- manual | scanner
);

CREATE INDEX IF NOT EXISTS idx_faults_device ON faults(device_id);
CREATE INDEX IF NOT EXISTS idx_faults_status ON faults(status);

-- One availability sample per device per scan. Downtime is derived from these
-- plus the fault tickets, never stored twice.
CREATE TABLE IF NOT EXISTS checks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    scan_id     INTEGER REFERENCES scans(id) ON DELETE SET NULL,
    at          TEXT NOT NULL,
    up          INTEGER NOT NULL,
    latency_ms  REAL
);

CREATE INDEX IF NOT EXISTS idx_checks_device ON checks(device_id, at);

-- Every scan, live or simulated.
CREATE TABLE IF NOT EXISTS scans (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at   TEXT NOT NULL,
    finished_at  TEXT,
    target       TEXT NOT NULL,
    mode         TEXT NOT NULL DEFAULT 'live',         -- live | simulator
    status       TEXT NOT NULL DEFAULT 'running',      -- running | done | failed
    hosts_seen   INTEGER NOT NULL DEFAULT 0,
    devices_new  INTEGER NOT NULL DEFAULT 0,
    error        TEXT
);

-- Security findings, one row per device and check code while it stays open.
CREATE TABLE IF NOT EXISTS findings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   INTEGER REFERENCES devices(id) ON DELETE CASCADE,
    scan_id     INTEGER REFERENCES scans(id) ON DELETE SET NULL,
    code        TEXT NOT NULL,                         -- e.g. CAM-001
    title       TEXT NOT NULL,
    severity    TEXT NOT NULL,                         -- low | medium | high
    evidence    TEXT,
    remediation TEXT,
    status      TEXT NOT NULL DEFAULT 'open',          -- open | accepted | fixed
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_findings_open
    ON findings(device_id, code) WHERE status <> 'fixed';

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
