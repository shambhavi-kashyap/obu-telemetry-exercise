# Engineering Notes & Design Decisions

## 1. Protocol vs. Data Observations ("Data Wins")
- **Non-JT/T 808 Port-Scanner Noise (108 frames):** data/day1/capture-14.log contains internet scanner payloads that coincidentally contain 0x7E bytes. The parser validates frame structure (unescaped header length == 12 + body_len and valid BCD digits in the 6-byte device ID) before computing checksums so internet noise is separated from genuine device checksum errors (0 genuine OBU checksum failures).
- **Unacknowledged Retransmissions (2,262 duplicates on first pass):** Because the collecting server did not reply with 0x8001 general responses, OBUs retransmitted identical frames repeatedly.
- **Registration Retry Loop (008800000005):** Sent 376 0x0100 registration requests with 0 location frames because the silent collector never issued a 0x8100 registration reply.
- **Offline Buffered Backlog (008800000001):** Contains device_ts records starting 2026-07-31 inside the 2026-08-04 log file, confirming offline buffer flushing and validating device_ts over arrival time.
- **Undocumented Message IDs (107,793 total undecoded bytes across frames & extensions):** 0x0B12 (278 frames), 0x0FF0 (3 frames), and 0x0107 (2 frames) have valid headers/checksums; headers are counted as decoded bytes while body bytes are explicitly accounted for as undecoded and preserved in extra_body JSONB.
- **Reserved vs. Undocumented 0x0200 Extension IDs:** Reserved per spec (0x14-0x24): 0x14 (4B), 0x15 (4B), 0x16 (4B), 0x17 (2B), 0x18 (2B), 0x1A (1B), 0x24 (4B) appear in 3,092 location frames. Completely undocumented (outside reserved & 0xE1-0xFF custom ranges): 0x25 (4B), 0x28 (1B), 0x41 (2B), 0x42 (2B), 0x43 (2B), 0x50 (2B) appear in 3,092 frames. Unknown TLV headers (2B) are counted as decoded and their raw bytes preserved in unknown_extensions JSONB.
- **Untested Documented Spec Paths & Zero vs. Unmeasured Fields:** Documented extensions 0x02 (fuel), 0x03 (tachograph speed), 0x04 (manual alarm), 0x11, 0x12, and 0xE0 never appeared; 0x0100 registration bodies decode to all zeros due to anonymization; wireless_rssi had only 1 distinct value across all 887 unique 0x0200 frames, while fuel_l and tacho_speed_kmh were absent (NULL).

## 2. Database Schema & Why
- **telemetry_frames:** Stores decoded header + 0x0200 fields in strongly-typed columns for fast time-series queries, plus JSONB columns (alarm_flags, status_flags, unknown_extensions, extra_body).
- **frame_errors & device_ingest_stats:** Separates malformed/checksum-failed frames and tracks per-device suppressed duplicate counts.
- **Zero vs. Never Measured:** Extension columns (mileage_km, fuel_l, tacho_speed_kmh, wireless_rssi, gnss_satellites) default to SQL NULL when omitted and 0 / 0.0 only when explicitly sent as zero. FastAPI serializes NULL to JSON null, and Chart.js uses spanGaps: false so unmeasured points render as gaps.

## 3. De-duplication Key & Why
Each valid frame uses a SHA-256 unique key over (device_id, msg_id, device_ts_or_NO_TS, serial_num, raw_unescaped_frame_hash) enforced via UNIQUE (dedup_key) and INSERT ... ON CONFLICT (dedup_key) DO NOTHING.
- **Why device_id is mandatory:** Multiple buses report at the exact same second.
- **Why collector arrival time is a trap:** Offline buffering (008800000001 flushing 2026-07-31 records on 2026-08-04) and file re-ingestion change arrival timestamps.
- **Why serial_num alone is a trap:** JT/T 808 serial numbers are 16-bit counters (0-65535) that wrap around and reset to 0 on reboot.

## 4. What Was Not Done & Why
- **Sub-packaged multi-frame reassembly (bit 13):** Header length adjusts for sub-packages, but reassembly was omitted because no sub-packaged frames appeared in the dataset.
- **Map trajectory rendering & live TCP listener:** Focused on deterministic batch ingestion, byte accounting, idempotency, and diagnostics within the 3-day budget.
- **Batch COPY ingestion:** Row-by-row INSERT ... ON CONFLICT suffices for ~5,000 frames; production scale requires staged COPY upserts.

## 5. Where This Design Breaks at 3,300 Buses x 365 Days
- **Scale Math:** ~400 frames/hour/bus (~9,600/day) x 3,300 buses = ~31.7 million rows/day (~365 writes/sec sustained, ~1,000+ peak) and ~11.5 billion rows/year (~2.5-3.5 TB with indexes).
- **Bottlenecks:** A global B-tree index on dedup_key over 11.5B rows exceeds RAM (causing random disk IOPS), autovacuum stalls on a single unpartitioned table, and full-table GROUP BY queries on /api/summary time out.
- **Production Evolution:** Partition telemetry_frames daily by device_ts (bounding dedup_key indexes to recent partitions or a Redis window), ingest via Kafka + micro-batched PostgreSQL COPY (or TimescaleDB / ClickHouse), and serve /api/summary from incremental rollup tables.
