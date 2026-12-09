CREATE TABLE IF NOT EXISTS telemetry_frames (
    id                  BIGSERIAL PRIMARY KEY,
    dedup_key           TEXT NOT NULL UNIQUE,
    source_file         TEXT NOT NULL,
    collector_ts        TIMESTAMPTZ,
    device_id           TEXT NOT NULL,
    msg_id              INTEGER NOT NULL,
    serial_num          INTEGER NOT NULL,
    device_ts           TIMESTAMPTZ,

    is_positioned       BOOLEAN,
    acc_on              BOOLEAN,
    latitude            DOUBLE PRECISION,
    longitude           DOUBLE PRECISION,
    altitude_m          INTEGER,
    speed_kmh           DOUBLE PRECISION,
    direction_deg       INTEGER,
    alarm_raw           BIGINT,
    status_raw          BIGINT,
    alarm_flags         JSONB,
    status_flags        JSONB,

    mileage_km          DOUBLE PRECISION,
    fuel_l              DOUBLE PRECISION,
    tacho_speed_kmh     DOUBLE PRECISION,
    wireless_rssi       INTEGER,
    gnss_satellites     INTEGER,

    unknown_extensions  JSONB,
    extra_body          JSONB
);

CREATE INDEX IF NOT EXISTS idx_frames_device_ts
    ON telemetry_frames (device_id, COALESCE(device_ts, collector_ts));

CREATE TABLE IF NOT EXISTS frame_errors (
    id                  BIGSERIAL PRIMARY KEY,
    dedup_key           TEXT NOT NULL UNIQUE,
    source_file         TEXT NOT NULL,
    collector_ts        TIMESTAMPTZ,
    device_id           TEXT,
    msg_id              INTEGER,
    error_type          TEXT NOT NULL,
    details             JSONB
);

CREATE TABLE IF NOT EXISTS device_ingest_stats (
    device_id               TEXT PRIMARY KEY,
    duplicates_suppressed   BIGINT NOT NULL DEFAULT 0
);
