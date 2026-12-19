# Tactical protocol — private port 256 (PRIVATE_APP)

Proprietary binary frames exchanged between PC and Android stations via the
Meshtastic mesh. Reference codecs: `src/meshfield/tactical.py`
(PC) and `android/app/src/main/java/org/meshfield/app/TacticalCodec.kt`
(Android) — **any change must be made on both sides in the same batch**.

## General conventions

- **Port**: `PRIVATE_APP` = **256** (`TACTICAL_PORT_NUM` / `TacticalCodec.PORT`).
- **Endianness**: **little-endian** everywhere (Python `struct` formats prefixed `<`;
  Kotlin `ByteOrder.LITTLE_ENDIAN`).
- **Max payload size**: **233 bytes** (`DATA_PAYLOAD_LEN`) — ceiling of a LoRa packet.
- **Coordinates**: decimal degrees × **1e7** as signed `int32` (Meshtastic
  `latI`/`lonI` convention); valid if lat ∈ [-90, 90] and lon ∈ [-180, 180].
- **Object identifier**: `uint16` (0–65535).
- **CRC**: CRC32 (zlib) of the canonical payload; inventory digests are sorted
  `(code, id, crc)` before computation — same order on PC and Android.
- **Optional fields at end of frame** (if room allows):
  - note: `[len u8][UTF-8 ≤ 80 bytes]`;
  - author: `[0x00][len u8][UTF-8 ≤ 16 bytes, 4 characters max]`.

## Frame types (1st byte)

| Code | Name | Layout (little-endian) |
|---|---|---|
| `0x01` | Waypoint | `<BHiiB`: type u8, id u16, lat i32, lon i32, icon u8 (12 B) + note/author |
| `0x02` | Zone (polygon) | header `<BHB` (type, id u16, vertex count u8) + count × point `<ii` (8 B); 3 to 28 vertices |
| `0x03` | ACK | `<BBHI`: type, kind code u8 (1=point, 2=zone, 3=path), id u16, crc32 u32 (8 B) |
| `0x04` | Inventory | header `<BB` (type, count) + count × `<BHI` (code u8, id u16, crc u32 = 7 B); ≤ 33 entries/frame, multi-frame otherwise |
| `0x05` | Offer | 3 B: type, sending u8, total u8 |
| `0x06` | Path (route) | same layout as zone; 2 to 28 steps |
| `0x07` | Record (stored object) | `<BBBBHB16sII`: type, code u8, flags u8 (bit 0 = deleted), icon u8, id u16, point count u8, uuid 16 B, created_at u32, updated_at u32 + points + note/author |
| `0x08` | Sync request | `<BI`: type, since u32 (Unix timestamp; 0 = request everything) |
| `0x09` | Campaign | type u8 + uuid 16 B + len u8 + UTF-8 name (≤ 48 B) |
| `0x0A` | Node status | `<BBiiiBBBH`: type, flags u8, lat i32, lon i32, alt i32, sats u8, fix u8, battery u8, voltage mV u16 |
| `0x0B` | Truth (digest) | `<BB16sHHIII`: type, flags u8, campaign uuid 16 B, alive u16, tomb u16, max_updated u32, set_crc u32, tomb_crc u32 (34 B) |

`node_status` flags: `0x01` lat/lon, `0x02` altitude, `0x04` satellites,
`0x08` fix type, `0x10` battery, `0x20` voltage.

## Error handling

- **Reception**: `decode_payload` / `inspect_payload` (PC) and the Kotlin
  decoders **return `None`/`null`** if the frame is truncated, out of range or
  invalid (length checks before each `unpack`, count bounds, lat/lon validation,
  `struct.error` caught). A corrupted frame is **rejected without crashing**
  and without overwriting a newer state.
- **Transmission**: `TacticalError` (PC) / Kotlin equivalent raised **before**
  occupying the radio channel if outgoing data is invalid (out-of-range
  coordinates, id outside 0–65535, zone > 28 vertices, payload > 233 B,
  campaign without a valid UUID…).
- **RX idempotence**: deduplication by `mesh_id`; never overwrite newer
  proprietary data with an older standard frame.

## TX pacing (anti-burst, project rule)

- ~**1 mesh packet per 5 s tick**; immediate burst max `HEAL_IMMEDIATE = 1`.
- ACK: no resend before `ACK_GAP = 15 s`, deduplicated queue, `wantAck=0`
  for display ACKs and `node_status` (avoids ACK/NAK storms).
- Retries: `RETRY_AFTER = 20 s`, `MAX_ATTEMPTS = 3`.
- Periodic inventory: `INVENTORY_EVERY = 180 s`; capped heal
  (`INVENTORY_HEAL_LIMIT = 6`).
- Node telemetry (`0x0A`): **1 frame / minute** via the tick.
- **Radio quota** computed from the local node's region/modem (never hardcoded);
  if the quota refuses, the send is **deferred** and the UI + journal say so.

## Standard Meshtastic ports

`POSITION_APP`, `TELEMETRY_APP`, `NODEINFO_APP` are **received, decoded and
displayed** for nodes **without the application** (PC `radio.py`,
Android `RadioClient.kt`). In-house **transmission** stays exclusively on
private port 256.
