from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import struct
from typing import Any

STATUS_BITS = {
    0: "acc_on",
    1: "positioned",
    2: "south_latitude",
    3: "west_longitude",
    4: "outage",
    5: "coordinates_encrypted",
    10: "oil_circuit_disconnected",
    11: "vehicle_circuit_abnormal",
    12: "obu_door_locked",
    13: "door_1_front_open",
    14: "door_2_middle_open",
    15: "door_3_back_open",
    16: "door_4_driver_open",
    17: "door_5_custom_open",
    18: "gps_used",
    20: "glonass_used",
    21: "galileo_used",
}

ALARM_BITS = {
    0: "emergency_alarm",
    4: "gnss_module_failure",
    5: "gnss_antenna_cut",
    6: "gnss_antenna_short_circuit",
    7: "main_power_under_voltage",
    8: "main_power_off",
    9: "bdc_failure",
    10: "tts_module_failure",
    11: "camera_failure",
    13: "speed_warning",
    14: "fatigue_driving_warning",
    18: "daily_driving_time_exceeded",
    19: "over_time_parking",
    23: "route_deviation",
    24: "vehicle_vss_failure",
    25: "abnormal_oil_quality",
    26: "vehicle_stolen",
    27: "illegal_ignition",
    28: "illegal_displacement",
    29: "collision_warning",
    30: "rollover_warning",
    31: "illegal_door_opening",
}


@dataclass
class ParseStats:
    frames_seen: int = 0
    frames_decoded: int = 0
    checksum_failures: int = 0
    non_protocol_noise: int = 0
    total_payload_bytes: int = 0
    decoded_bytes: int = 0
    undecoded_bytes: int = 0
    unknown_ext_summary: dict[str, dict[str, Any]] = field(default_factory=dict)
    undocumented_msg_ids: dict[str, int] = field(default_factory=dict)


def classify_extension_id(ext_id: int) -> str:
    if (0x05 <= ext_id <= 0x10) or (0x14 <= ext_id <= 0x24):
        return "reserved"
    if 0xE1 <= ext_id <= 0xFF:
        return "custom"
    return "undocumented"


def unescape_frame(raw: bytes) -> bytes:
    """Reverse JT/T 808 byte escaping: 0x7D 0x02 -> 0x7E, 0x7D 0x01 -> 0x7D."""
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        if raw[i] == 0x7D:
            if i + 1 >= n:
                raise ValueError("Trailing 0x7D escape byte")
            nxt = raw[i + 1]
            if nxt == 0x02:
                out.append(0x7E)
            elif nxt == 0x01:
                out.append(0x7D)
            else:
                raise ValueError(f"Invalid escape sequence 0x7D 0x{nxt:02X}")
            i += 2
        else:
            out.append(raw[i])
            i += 1
    return bytes(out)


def compute_checksum(data: bytes) -> int:
    cs = 0
    for b in data:
        cs ^= b
    return cs


def decode_bcd(data: bytes) -> str:
    return "".join(f"{(b >> 4) & 0x0F}{b & 0x0F}" for b in data)


def decode_bcd_timestamp(data: bytes) -> datetime | None:
    for b in data:
        if ((b >> 4) & 0x0F) > 9 or (b & 0x0F) > 9:
            return None
    digits = decode_bcd(data)
    if digits == "000000000000":
        return None
    try:
        return datetime.strptime(digits, "%y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def decode_status_word(word: int) -> dict[str, Any]:
    flags = {name: bool((word >> bit) & 1) for bit, name in STATUS_BITS.items()}
    flags["load_state"] = (word >> 8) & 0x03
    return flags


def decode_alarm_word(word: int) -> dict[str, bool]:
    return {name: bool((word >> bit) & 1) for bit, name in ALARM_BITS.items()}
def decode_extensions(ext_bytes: bytes, stats: ParseStats) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    known: dict[str, Any] = {}
    unknown: list[dict[str, Any]] = []
    idx = 0
    n = len(ext_bytes)

    while idx < n:
        if idx + 2 > n:
            stats.undecoded_bytes += (n - idx)
            break
        ext_id = ext_bytes[idx]
        ext_len = ext_bytes[idx + 1]
        if idx + 2 + ext_len > n:
            stats.undecoded_bytes += (n - idx)
            break

        val = ext_bytes[idx + 2 : idx + 2 + ext_len]
        item_total = 2 + ext_len

        if ext_id == 0x01 and ext_len == 4:
            known["mileage_km"] = struct.unpack(">I", val)[0] / 10.0
            stats.decoded_bytes += item_total
        elif ext_id == 0x02 and ext_len == 2:
            known["fuel_l"] = struct.unpack(">H", val)[0] / 10.0
            stats.decoded_bytes += item_total
        elif ext_id == 0x03 and ext_len == 2:
            known["tacho_speed_kmh"] = struct.unpack(">H", val)[0] / 10.0
            stats.decoded_bytes += item_total
        elif ext_id == 0x04 and ext_len == 2:
            known["manual_alarm_event_id"] = struct.unpack(">H", val)[0]
            stats.decoded_bytes += item_total
        elif ext_id == 0x11 and ext_len in (1, 5):
            known["overspeed_alarm_detail_hex"] = val.hex().upper()
            stats.decoded_bytes += item_total
        elif ext_id == 0x12 and ext_len == 6:
            known["area_route_alarm_hex"] = val.hex().upper()
            stats.decoded_bytes += item_total
        elif ext_id == 0x30 and ext_len == 1:
            known["wireless_rssi"] = val[0]
            stats.decoded_bytes += item_total
        elif ext_id == 0x31 and ext_len == 1:
            known["gnss_satellites"] = val[0]
            stats.decoded_bytes += item_total
        elif ext_id == 0xE0:
            known["custom_0xE0_hex"] = val.hex().upper()
            stats.decoded_bytes += item_total
        else:
            hex_id = f"0x{ext_id:02X}"
            category = classify_extension_id(ext_id)
            entry = stats.unknown_ext_summary.setdefault(
                hex_id, {"category": category, "count": 0, "lengths": set()}
            )
            entry["count"] += 1
            entry["lengths"].add(ext_len)
            stats.decoded_bytes += 2
            stats.undecoded_bytes += ext_len
            unknown.append(
                {"id": hex_id, "category": category, "length": ext_len, "raw_hex": val.hex().upper()}
            )

        idx += item_total

    return known, unknown


def parse_frame(hex_line: str, stats: ParseStats) -> dict[str, Any]:
    """Parse one candidate 0x7E...0x7E hex frame."""
    stats.frames_seen += 1
    clean_hex = hex_line.strip()
    try:
        raw = bytes.fromhex(clean_hex)
    except ValueError:
        stats.non_protocol_noise += 1
        return {"valid": False, "error": "non_protocol_noise", "reason": "invalid_hex"}

    if len(raw) < 15 or raw[0] != 0x7E or raw[-1] != 0x7E:
        stats.non_protocol_noise += 1
        return {"valid": False, "error": "non_protocol_noise", "reason": "invalid_delimiters_or_length"}

    try:
        unescaped = unescape_frame(raw[1:-1])
    except ValueError as exc:
        stats.non_protocol_noise += 1
        return {"valid": False, "error": "non_protocol_noise", "reason": str(exc)}

    if len(unescaped) < 13:
        stats.non_protocol_noise += 1
        return {"valid": False, "error": "non_protocol_noise", "reason": "unescaped_too_short"}

    payload = unescaped[:-1]
    expected_cs = unescaped[-1]
    actual_cs = compute_checksum(payload)

    msg_id, body_attrs = struct.unpack(">HH", payload[:4])
    body_len = body_attrs & 0x03FF
    is_subpkg = bool((body_attrs >> 13) & 1)
    header_len = 12 + (4 if is_subpkg else 0)

    bcd_bytes = payload[4:10]
    is_valid_bcd = all(((b >> 4) & 0x0F) <= 9 and (b & 0x0F) <= 9 for b in bcd_bytes)
    device_id = decode_bcd(bcd_bytes) if is_valid_bcd else bcd_bytes.hex().upper()
    serial_num = struct.unpack(">H", payload[10:12])[0]
    raw_hash = hashlib.sha256(unescaped).hexdigest()

    if len(payload) != header_len + body_len or not is_valid_bcd:
        stats.non_protocol_noise += 1
        return {
            "valid": False,
            "error": "non_protocol_noise",
            "reason": "header_length_or_bcd_mismatch",
            "raw_hash": raw_hash,
        }

    if actual_cs != expected_cs:
        stats.checksum_failures += 1
        return {
            "valid": False,
            "error": "checksum_mismatch",
            "device_id": device_id,
            "msg_id": msg_id,
            "serial_num": serial_num,
            "expected_cs": expected_cs,
            "actual_cs": actual_cs,
            "raw_hash": raw_hash,
        }

    stats.total_payload_bytes += len(payload)
    stats.decoded_bytes += header_len
    body = payload[header_len:]
    decoded_body: dict[str, Any] = {}

    if msg_id == 0x0002:
        stats.decoded_bytes += len(body)

    elif msg_id == 0x0100:
        if len(body) >= 37:
            province_id, city_id = struct.unpack(">HH", body[:4])
            manufacturer = body[4:9].rstrip(b"\x00").decode("ascii", errors="replace")
            terminal_model = body[9:29].rstrip(b"\x00").decode("ascii", errors="replace")
            terminal_id = body[29:36].rstrip(b"\x00").decode("ascii", errors="replace")
            plate_color = body[36]
            plate_number = body[37:].rstrip(b"\x00").decode("ascii", errors="replace")
            decoded_body = {
                "province_id": province_id,
                "city_id": city_id,
                "manufacturer": manufacturer,
                "terminal_model": terminal_model,
                "terminal_id": terminal_id,
                "plate_color": plate_color,
                "plate_number": plate_number,
            }
            stats.decoded_bytes += len(body)
        else:
            stats.undecoded_bytes += len(body)
            decoded_body = {"raw_hex": body.hex().upper()}

    elif msg_id == 0x0102:
        decoded_body = {"auth_code": body.rstrip(b"\x00").decode("ascii", errors="replace")}
        stats.decoded_bytes += len(body)

    elif msg_id == 0x0200:
        if len(body) < 28:
            stats.undecoded_bytes += len(body)
            return {"valid": False, "error": "malformed_0x0200", "device_id": device_id, "raw_hash": raw_hash}

        alarm_raw, status_raw, lat_raw, lon_raw, alt, speed_raw, direction = struct.unpack(
            ">IIIIHHH", body[:22]
        )
        device_ts = decode_bcd_timestamp(body[22:28])
        stats.decoded_bytes += 28

        status_flags = decode_status_word(status_raw)
        alarm_flags = decode_alarm_word(alarm_raw)

        lat = lat_raw / 1_000_000.0
        if status_flags["south_latitude"]:
            lat = -lat
        lon = lon_raw / 1_000_000.0
        if status_flags["west_longitude"]:
            lon = -lon

        known_ext, unknown_ext = decode_extensions(body[28:], stats)

        decoded_body = {
            "alarm_raw": alarm_raw,
            "alarm_flags": alarm_flags,
            "status_raw": status_raw,
            "status_flags": status_flags,
            "latitude": lat,
            "longitude": lon,
            "altitude_m": alt,
            "speed_kmh": speed_raw / 10.0,
            "direction_deg": direction,
            "device_timestamp": device_ts,
            "known_extensions": known_ext,
            "unknown_extensions": unknown_ext,
        }
    else:
        hex_msg = f"0x{msg_id:04X}"
        stats.undocumented_msg_ids[hex_msg] = stats.undocumented_msg_ids.get(hex_msg, 0) + 1
        stats.undecoded_bytes += len(body)
        decoded_body = {"unparsed_msg_hex": body.hex().upper()}

    stats.frames_decoded += 1
    return {
        "valid": True,
        "device_id": device_id,
        "msg_id": msg_id,
        "serial_num": serial_num,
        "raw_hash": raw_hash,
        "body": decoded_body,
    }
