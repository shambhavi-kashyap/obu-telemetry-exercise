from datetime import datetime, timezone
from pathlib import Path
import struct
import pytest
from src.parser import ParseStats, compute_checksum, parse_frame, unescape_frame


def build_wire_frame(msg_id: int, device_bcd_hex: str, serial_num: int, body: bytes) -> str:
    header = struct.pack(">HH", msg_id, len(body)) + bytes.fromhex(device_bcd_hex) + struct.pack(">H", serial_num)
    payload = header + body
    cs = compute_checksum(payload)
    raw_inner = payload + bytes([cs])

    escaped = bytearray()
    for b in raw_inner:
        if b == 0x7E:
            escaped.extend(b"\x7D\x02")
        elif b == 0x7D:
            escaped.extend(b"\x7D\x01")
        else:
            escaped.append(b)
    return "7E" + escaped.hex().upper() + "7E"


def test_transport_unescaping():
    escaped = bytes.fromhex("00020000008800000003007D027D01")
    assert unescape_frame(escaped) == bytes.fromhex("00020000008800000003007E7D")

    with pytest.raises(ValueError):
        unescape_frame(bytes.fromhex("007D03"))

    with pytest.raises(ValueError):
        unescape_frame(bytes.fromhex("007D"))


def test_checksum_verification_and_escaped_check_byte():
    stats = ParseStats()
    res = parse_frame("7E00020000008800000003007D02F77E", stats)
    assert res["valid"] is True
    assert res["device_id"] == "008800000003"
    assert res["serial_num"] == 0x007E
    assert stats.checksum_failures == 0

    res_cs_escaped = parse_frame("7E0002000000880000000400F37D017E", stats)
    assert res_cs_escaped["valid"] is True
    assert stats.checksum_failures == 0

    corrupted = parse_frame("7E00020000008800000003007D02F87E", stats)
    assert corrupted["valid"] is False
    assert corrupted["error"] == "checksum_mismatch"
    assert stats.checksum_failures == 1
def test_complete_0x0200_frame_decoded_to_expected_values():
    alarm_word = 1 << 13  # speed_warning
    status_word = (1 << 0) | (1 << 1) | (1 << 18)  # acc_on, positioned, gps_used
    lat_raw = 12_971599
    lon_raw = 77_594566
    altitude = 920
    speed_raw = 425
    direction = 180
    ts_bcd = bytes.fromhex("260804130211")

    ext_01 = b"\x01\x04" + struct.pack(">I", 12345)
    ext_31 = b"\x31\x01\x0B"
    ext_25 = b"\x25\x04\x00\x00\x00\x01"

    body = (
        struct.pack(">IIIIHHH", alarm_word, status_word, lat_raw, lon_raw, altitude, speed_raw, direction)
        + ts_bcd
        + ext_01
        + ext_31
        + ext_25
    )
    wire_hex = build_wire_frame(0x0200, "008800000001", 42, body)

    stats = ParseStats()
    res = parse_frame(wire_hex, stats)

    assert res["valid"] is True
    assert res["device_id"] == "008800000001"
    assert res["msg_id"] == 0x0200
    assert res["serial_num"] == 42

    b = res["body"]
    assert b["latitude"] == pytest.approx(12.971599)
    assert b["longitude"] == pytest.approx(77.594566)
    assert b["altitude_m"] == 920
    assert b["speed_kmh"] == pytest.approx(42.5)
    assert b["direction_deg"] == 180
    assert b["device_timestamp"] == datetime(2026, 8, 4, 13, 2, 11, tzinfo=timezone.utc)
    assert b["status_flags"]["acc_on"] is True
    assert b["status_flags"]["positioned"] is True
    assert b["status_flags"]["gps_used"] is True
    assert b["alarm_flags"]["speed_warning"] is True
    assert b["known_extensions"]["mileage_km"] == pytest.approx(1234.5)
    assert b["known_extensions"]["gnss_satellites"] == 11
    assert b["unknown_extensions"] == [
        {"id": "0x25", "category": "undocumented", "length": 4, "raw_hex": "00000001"}
    ]
    assert stats.total_payload_bytes == stats.decoded_bytes + stats.undecoded_bytes


def test_real_capture_first_0x0200_frame():
    log_path = Path("data/day1/capture-14.log")
    if not log_path.exists():
        pytest.skip("Sample data not present")

    first_0200 = None
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("7E0200"):
            first_0200 = line.strip()
            break

    assert first_0200 is not None
    stats = ParseStats()
    res = parse_frame(first_0200, stats)
    assert res["valid"] is True
    assert res["msg_id"] == 0x0200
    assert stats.total_payload_bytes == stats.decoded_bytes + stats.undecoded_bytes
