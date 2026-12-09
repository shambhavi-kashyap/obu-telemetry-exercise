import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import psycopg
from src.parser import ParseStats, parse_frame

HEADER_RE = re.compile(r"^(\d{2}-[A-Za-z]{3}-\d{4} \d{2}:\d{2}:\d{2}):\s+([^:]+):(\d+)-$")
FRAME_RE = re.compile(r"7E(?:7D0[12]|(?!7E).)*7E", re.IGNORECASE)


def parse_collector_ts(ts_str: str) -> datetime:
    return datetime.strptime(ts_str, "%d-%b-%Y %H:%M:%S").replace(tzinfo=timezone.utc)


def make_dedup_key(parsed: dict) -> str:
    body = parsed.get("body", {})
    dev_ts = body.get("device_timestamp")
    ts_part = dev_ts.isoformat() if dev_ts else "NO_TS"
    raw_key = f"{parsed['device_id']}|{parsed['msg_id']}|{ts_part}|{parsed['serial_num']}|{parsed['raw_hash']}"
    return hashlib.sha256(raw_key.encode()).hexdigest()


def ingest_files(db_url: str, data_dir: Path) -> None:
    stats = ParseStats()
    duplicates_suppressed = 0
    inserted_frames = 0
    per_device_dups: dict[str, int] = {}

    log_files = sorted(data_dir.rglob("*.log"))
    if not log_files:
        raise FileNotFoundError(f"No .log files found under {data_dir}")

    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            for log_file in log_files:
                rel_path = str(log_file).replace("\\", "/")
                pending_ts: datetime | None = None

                with log_file.open("r", encoding="utf-8", errors="replace") as f:
                    for raw_line in f:
                        line = raw_line.strip()
                        if not line or line.startswith("Monitor"):
                            continue

                        hdr = HEADER_RE.match(line)
                        if hdr:
                            pending_ts = parse_collector_ts(hdr.group(1))
                            continue

                        frames = FRAME_RE.findall(line)
                        if not frames and line.upper().startswith("7E"):
                            frames = [line]

                        for hex_frame in frames:
                            res = parse_frame(hex_frame, stats)
                            if not res.get("valid"):
                                if res["error"] == "non_protocol_noise":
                                    continue
                                err_key = hashlib.sha256(
                                    f"{res.get('device_id')}|{res.get('error')}|{res.get('raw_hash', hex_frame)}".encode()
                                ).hexdigest()
                                cur.execute(
                                    """
                                    INSERT INTO frame_errors (dedup_key, source_file, collector_ts, device_id, msg_id, error_type, details)
                                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                                    ON CONFLICT (dedup_key) DO NOTHING
                                    """,
                                    (
                                        err_key,
                                        rel_path,
                                        pending_ts,
                                        res.get("device_id"),
                                        res.get("msg_id"),
                                        res["error"],
                                        json.dumps({k: v for k, v in res.items() if k not in ("valid", "error")}),
                                    ),
                                )
                                continue
                            dedup_key = make_dedup_key(res)
                            body = res["body"]
                            ext = body.get("known_extensions", {})
                            status_flags = body.get("status_flags")
                            dev_id = res["device_id"]

                            cur.execute(
                                """
                                INSERT INTO telemetry_frames (
                                    dedup_key, source_file, collector_ts, device_id, msg_id, serial_num, device_ts,
                                    is_positioned, acc_on, latitude, longitude, altitude_m, speed_kmh, direction_deg,
                                    alarm_raw, status_raw, alarm_flags, status_flags,
                                    mileage_km, fuel_l, tacho_speed_kmh, wireless_rssi, gnss_satellites,
                                    unknown_extensions, extra_body
                                ) VALUES (
                                    %s, %s, %s, %s, %s, %s, %s,
                                    %s, %s, %s, %s, %s, %s, %s,
                                    %s, %s, %s, %s,
                                    %s, %s, %s, %s, %s,
                                    %s, %s
                                )
                                ON CONFLICT (dedup_key) DO NOTHING
                                """,
                                (
                                    dedup_key,
                                    rel_path,
                                    pending_ts,
                                    dev_id,
                                    res["msg_id"],
                                    res["serial_num"],
                                    body.get("device_timestamp"),
                                    status_flags["positioned"] if status_flags else None,
                                    status_flags["acc_on"] if status_flags else None,
                                    body.get("latitude"),
                                    body.get("longitude"),
                                    body.get("altitude_m"),
                                    body.get("speed_kmh"),
                                    body.get("direction_deg"),
                                    body.get("alarm_raw"),
                                    body.get("status_raw"),
                                    json.dumps(body["alarm_flags"]) if "alarm_flags" in body else None,
                                    json.dumps(status_flags) if status_flags else None,
                                    ext.get("mileage_km"),
                                    ext.get("fuel_l"),
                                    ext.get("tacho_speed_kmh"),
                                    ext.get("wireless_rssi"),
                                    ext.get("gnss_satellites"),
                                    json.dumps(body["unknown_extensions"]) if body.get("unknown_extensions") else None,
                                    json.dumps(body) if res["msg_id"] != 0x0200 else None,
                                ),
                            )
                            if cur.rowcount == 1:
                                inserted_frames += 1
                            else:
                                duplicates_suppressed += 1
                                per_device_dups[dev_id] = per_device_dups.get(dev_id, 0) + 1

            for dev_id, dup_cnt in per_device_dups.items():
                cur.execute(
                    """
                    INSERT INTO device_ingest_stats (device_id, duplicates_suppressed)
                    VALUES (%s, %s)
                    ON CONFLICT (device_id) DO UPDATE
                    SET duplicates_suppressed = device_ingest_stats.duplicates_suppressed + EXCLUDED.duplicates_suppressed
                    """,
                    (dev_id, dup_cnt),
                )
        conn.commit()

    formatted_ext = {
        k: {"category": v["category"], "count": v["count"], "lengths": sorted(v["lengths"])}
        for k, v in sorted(stats.unknown_ext_summary.items())
    }
    print("=== Ingest Summary ===")
    print(f"Candidate frames seen: {stats.frames_seen}")
    print(f"Non-protocol noise:    {stats.non_protocol_noise}")
    print(f"Valid frames decoded:  {stats.frames_decoded}")
    print(f"Checksum failures:     {stats.checksum_failures}")
    print(f"Inserted rows:         {inserted_frames}")
    print(f"Duplicates suppressed: {duplicates_suppressed}")
    print(f"Total payload bytes:   {stats.total_payload_bytes}")
    print(f"Decoded bytes:         {stats.decoded_bytes}")
    print(f"Undecoded bytes:       {stats.undecoded_bytes}")
    print(f"Undocumented msg IDs:  {stats.undocumented_msg_ids}")
    print(f"Unknown extensions:    {json.dumps(formatted_ext, indent=2)}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    p.add_argument("--db-url", type=str, required=True)
    args = p.parse_args()
    ingest_files(args.db_url, args.data_dir)
