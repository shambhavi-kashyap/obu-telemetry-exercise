# JT/T 808 — protocol reference for this exercise

Extracted from the vendor's *OBU to Server Communication Details*, Rev 1.7. It is
enough to do the exercise. It is not the whole protocol.

Read the last section, **Known gaps**, before you start.

---

## Transport

The OBU opens a plain TCP connection to the server and sends frames. A frame is
delimited by the marker byte `0x7E` at each end.

```
7E │ message id │ body attributes │ device id │ serial │ body │ check │ 7E
   │ 2 bytes    │ 2 bytes         │ 6 bytes   │ 2 B    │ n B  │ 1 B   │
```

All multi-byte integers are **big-endian**.

| Field | Notes |
|---|---|
| Message id | See the message list below. |
| Body attributes | Bits 0–9: body length. Bits 10–12: encryption selector. Bit 13: sub-package flag. Bits 14–15 reserved. |
| Device id | 6 bytes, **BCD** — two decimal digits per byte, left-padded. |
| Serial | Message serial number, incremented by the device. |
| Check | 8-bit XOR of every byte from the first byte of the message id through the last byte of the body. The markers are excluded and the check byte itself is excluded. |

The check code is computed over the message as the protocol layer sees it, which
is not necessarily byte-for-byte how it appears between the two markers in the
log.

## Messages sent by the device

| Id | Name | Body |
|---|---|---|
| `0x0002` | Terminal heartbeat | Empty. |
| `0x0100` | Terminal registration | See below. |
| `0x0102` | Terminal authentication | Authentication code, ASCII. |
| `0x0200` | Location report | See below. |

The server is expected to answer registration with `0x8100` and everything else
with a general response `0x8001`. **The server that produced these captures did
not answer anything.** You are not asked to write a server, but it is worth
knowing when you look at the data.

### `0x0100` registration body

| Offset | Length | Field |
|---|---|---|
| 0 | 2 | Province id |
| 2 | 2 | City id |
| 4 | 5 | Manufacturer id, ASCII |
| 9 | 20 | Terminal model, ASCII, null-padded |
| 29 | 7 | Terminal id, ASCII, null-padded |
| 36 | 1 | Plate colour. `0` means no plate assigned yet. |
| 37 | .. | Registration plate, ASCII |

### `0x0200` location body

| Offset | Length | Field | Units |
|---|---|---|---|
| 0 | 4 | Alarm word | bit flags, see below |
| 4 | 4 | Status word | bit flags, see below |
| 8 | 4 | Latitude | degrees × 10⁶ |
| 12 | 4 | Longitude | degrees × 10⁶ |
| 16 | 2 | Altitude | metres |
| 18 | 2 | Speed | 1/10 km/h |
| 20 | 2 | Heading | degrees, 0 = north, clockwise |
| 22 | 6 | Timestamp | BCD `YYMMDDhhmmss` |
| 28 | .. | Extension items | see below |

Hemisphere is carried in status bits 2 and 3, not in the sign of the coordinate.

#### Status word bits

| Bit | 0 | 1 |
|---|---|---|
| 0 | ACC off | ACC on |
| 1 | Not positioned | Positioned |
| 2 | North latitude | South latitude |
| 3 | East longitude | West longitude |
| 4 | Operational | Outage |
| 5 | Lat/lon not encrypted | Encrypted by security plugin |
| 8–9 | Load state: 0 empty, 1 half, 2 reserved, 3 full | |
| 10 | Oil path normal | Oil circuit disconnected |
| 11 | Vehicle circuit normal | Vehicle circuit abnormal |
| 12 | OBU door unlocked | OBU door locked |
| 13–17 | Doors 1–5 closed (front, middle, back, driver, custom) | open |
| 18 | GPS not used for fix | GPS used for fix |
| 20 | No GLONASS | Positioning with GLONASS |
| 21 | No Galileo | Positioning with Galileo |

**Bit 1 is the one that decides whether the rest of the position is meaningful.**

#### Alarm word bits

| Bit | Meaning | Bit | Meaning |
|---|---|---|---|
| 0 | Emergency alarm | 19 | Over-time parking |
| 1 | Over-speed | 20 | In/out of area |
| 2 | Fatigue driving | 21 | In/out of route |
| 3 | Danger warning | 22 | Section travel time abnormal |
| 4 | GNSS module failure | 23 | Route deviation |
| 5 | GNSS antenna cut | 24 | Vehicle VSS failure |
| 6 | GNSS antenna short circuit | 25 | Abnormal oil quality |
| 7 | Main power under voltage | 26 | Vehicle stolen |
| 8 | Main power off | 27 | Illegal ignition |
| 9 | BDC failure | 28 | Illegal displacement |
| 10 | TTS module failure | 29 | Collision warning |
| 11 | Camera failure | 30 | Rollover warning |
| 13 | Speed warning | 31 | Illegal door opening |
| 14 | Fatigue driving warning | | |
| 18 | Daily driving time exceeded | | |

Bits not listed are reserved.

#### Location extension items

From offset 28 to the end of the body, the location report carries a sequence of
items. Each is a one-byte **id**, a one-byte **length**, then that many bytes of
value. They run back to back until the body is exhausted.

Documented ids (spec Table 27):

| Id | Length | Meaning |
|---|---|---|
| `0x01` | 4 | Mileage, 1/10 km — the odometer |
| `0x02` | 2 | Fuel quantity, 1/10 L |
| `0x03` | 2 | Speed from the driving recorder, 1/10 km/h |
| `0x04` | 2 | Manual alarm event id |
| `0x11` | 1 or 5 | Over-speed alarm detail |
| `0x12` | 6 | Area/route alarm detail |
| `0x13` | 7 | Route travel-time alarm detail |
| `0x25` | 4 | Extended vehicle signal status bits |
| `0x2A` | 2 | IO status |
| `0x2B` | 4 | Analogue inputs |
| `0x30` | 1 | Wireless signal strength |
| `0x31` | 1 | GNSS satellite count |
| `0xE0` | var | Custom, length-prefixed |

Ranges `0x05`–`0x10` and `0x14`–`0x24` are marked **Reserved** by the
specification. `0xE1`–`0xFF` is a custom area implementers may use freely.

The device may send ids that are in neither category. Treat "the document
reserves this id" and "the document does not mention this id at all" as different
findings — they are different claims about what the vendor knows.

---

## Known gaps

This extract, and the vendor document behind it, are not complete or fully
correct. Specifically:

- **Rev 1.7 has at least one significant omission at the transport layer.** It
  affects most of the frames in this capture. If your check codes fail on a large
  fraction of frames, or your parser loses sync partway through a frame, the
  problem is in the transport and not in your arithmetic.
- Several worked examples in the vendor document do not reproduce against its own
  field tables.
- The device sends message ids that appear in no vendor document we hold.
- The capture also contains traffic that is **not JT/T 808 at all**, from sources
  on the internet that found the listening port. Your parser has to cope.

Where the document and the data disagree, **the data wins**. Note it in
`NOTES.md` when it happens; those notes are part of what we are assessing.
