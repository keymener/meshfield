# Log journals (PC + Android)

Diagnosing radio, tactical sync and message sending **without exposing secrets** (PSK / keys).

After the **MeshField** rebrand, new journals are `meshfield.log` and the Logcat
tag `MeshField`. If only the old journal exists (`meshtastic-offline.log` on PC or
`tactique.log` on Android), it is taken over; as soon as the new file exists, it
becomes authoritative.

## PC (Python)

### Where

| Item | Location |
|---|---|
| Current file | `data/logs/meshfield.log` (under the repository root) |
| Rotations | `meshfield.log.1` … `.5` (≈ 1 MB each) |
| Console | stderr, **WARNING** level and above (detail stays in the file) |

`data/` is already git-ignored.

### Enable / level

Journals start **automatically** with `lancer.bat` / `python -m meshfield`.

```bat
set MESHFIELD_LOG_LEVEL=DEBUG
lancer.bat
```

Levels: `DEBUG` | `INFO` (default) | `WARNING` | `ERROR`.

Alternative file:

```bat
set MESHFIELD_LOG_FILE=C:\Temp\mesh.log
```

The old variables `MESHTASTIC_LOG_FILE` and `MESHTASTIC_LOG_LEVEL` remain accepted
when the new `MESHFIELD_LOG_FILE` and `MESHFIELD_LOG_LEVEL` variables are not defined.

### Typical content

- **Serial** or **BLE** connection / disconnection, BLE scan
- **Text** TX / RX (channel, recipient, length, truncated preview)
- **Tactical** TX / RX (readable INFO): `frame`, `kind#id`, point coords, `pts=N`, inventory `count=`, target ACK, `hop`, `why=retry|heal|ack_reply|…`
- Tactical TX: `mesh_id=… wantAck=1` (mesh packet id to correlate radio delivery)
- wantAck **ROUTING** acknowledgements: `RX routing id=… matched=… reason=… from=… | TX tactique …`
- Same line in more verbose **DEBUG**: author, note, crc, inventory item list
- Sync tick (`why=retry|heal|inventory…`)

INFO example:

```text
TX tactique object waypoint#12 @48.85000,2.35000 ch=0 hop=3 bytes=42 why=publish mesh_id=123456 wantAck=1
RX routing id=123456 matched=True reason=NONE dest=^all from=!a1b2c3d4 | TX tactique object waypoint#12 …
RX tactique object waypoint#12 @48.85000,2.35000 ch=0 peer=!a1b2c3d4 hop=2/3 bytes=42
TX tactique ack waypoint#12 ch=0 hop=3 bytes=8 why=ack_reply mesh_id=789 wantAck=1
```

If the PC stays in `why=retry` without confirmation: look on the Android side for a
`Drop PRIVATE_APP ch=… actif=…` (RF hash taken as an index) or an unreadable frame;
on the PC side an `ACK ignoré … why=crc_mismatch`.

### Open from the app

**Tools → Log** menu (PC): preview of the last lines + **Open folder**.

## Android

### Where

| Item | Location |
|---|---|
| File | `/data/data/<package>/files/logs/meshfield.log` (private app storage) |
| Rotations | `meshfield.log.1`, `meshfield.log.2` (≈ 512 KB) |
| Logcat | tag **`MeshField`** |

### Enable / consult

Always active from app launch.

- **In the app**: **⋯ / Tools → Log** menu (path + last lines).
- **Logcat** (USB / Android Studio):

```bat
adb logcat -s MeshField
```

File copy (rooted device or `run-as` depending on build):

```bat
adb shell run-as org.meshfield.app cat files/logs/meshfield.log
```

(The exact `applicationId` is the one of the `android/app` module.)

### Typical content

- Like PC: tactical TX with `mesh_id=… wantAck=1`
- `RX routing id=… matched=… reason=NONE|GOT_NAK|… | TX tactique …` (mesh wantAck ACK/NAK)
- Channel drop / app display ACK (PRIVATE_APP), distinct from radio routing

## Secrets

Patterns like `psk=…`, `password:…`, `private_key=…`, etc. are **masked** (`[redacted]`) on PC and Android. Never paste a channel key into a ticket: attach the log file as is.
