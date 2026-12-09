import os
from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
import psycopg
from psycopg.rows import dict_row

DATABASE_URL = os.environ["DATABASE_URL"]
app = FastAPI(title="OBU Telemetry Dashboard")
templates = Jinja2Templates(directory="src/templates")


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/api/summary")
def get_summary():
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn, conn.cursor() as cur:
        cur.execute(
            """
            WITH valid_stats AS (
                SELECT
                    device_id,
                    COUNT(*) AS frames_stored,
                    MIN(COALESCE(device_ts, collector_ts)) AS first_seen,
                    MAX(COALESCE(device_ts, collector_ts)) AS last_seen,
                    COUNT(*) FILTER (WHERE msg_id = 512)  AS msg_0x0200,
                    COUNT(*) FILTER (WHERE msg_id = 2)    AS msg_0x0002,
                    COUNT(*) FILTER (WHERE msg_id = 256)  AS msg_0x0100,
                    COUNT(*) FILTER (WHERE msg_id = 258)  AS msg_0x0102,
                    COUNT(*) FILTER (WHERE msg_id = 2834) AS msg_0x0b12,
                    COUNT(*) FILTER (WHERE msg_id NOT IN (2, 256, 258, 512, 2834)) AS msg_other
                FROM telemetry_frames
                GROUP BY device_id
            ),
            err_stats AS (
                SELECT
                    COALESCE(device_id, 'UNKNOWN') AS device_id,
                    COUNT(*) FILTER (WHERE error_type = 'checksum_mismatch') AS checksum_failures
                FROM frame_errors
                GROUP BY COALESCE(device_id, 'UNKNOWN')
            )
            SELECT
                COALESCE(v.device_id, e.device_id) AS device_id,
                COALESCE(v.frames_stored, 0) + COALESCE(d.duplicates_suppressed, 0) + COALESCE(e.checksum_failures, 0) AS frames_received,
                COALESCE(v.frames_stored, 0) AS frames_stored,
                COALESCE(e.checksum_failures, 0) AS checksum_failures,
                COALESCE(d.duplicates_suppressed, 0) AS duplicates_suppressed,
                v.first_seen,
                v.last_seen,
                COALESCE(v.msg_0x0200, 0) AS msg_0x0200,
                COALESCE(v.msg_0x0002, 0) AS msg_0x0002,
                COALESCE(v.msg_0x0100, 0) AS msg_0x0100,
                COALESCE(v.msg_0x0102, 0) AS msg_0x0102,
                COALESCE(v.msg_0x0b12, 0) AS msg_0x0b12,
                COALESCE(v.msg_other, 0) AS msg_other
            FROM valid_stats v
            FULL OUTER JOIN err_stats e ON v.device_id = e.device_id
            LEFT JOIN device_ingest_stats d ON COALESCE(v.device_id, e.device_id) = d.device_id
            ORDER BY frames_stored DESC, device_id ASC
            """
        )
        return cur.fetchall()


@app.get("/api/timeseries")
def get_timeseries(
    device_id: str = Query(...),
    metric: str = Query("speed_kmh", pattern="^(speed_kmh|altitude_m|direction_deg|mileage_km|gnss_satellites|wireless_rssi)$"),
):
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT
                COALESCE(device_ts, collector_ts) AS ts,
                {metric} AS value,
                is_positioned
            FROM telemetry_frames
            WHERE device_id = %s AND msg_id = 512
            ORDER BY COALESCE(device_ts, collector_ts) ASC
            """,
            (device_id,),
        )
        return cur.fetchall()
