# Delivered features (1.5.0)

Inventory of what is **already delivered** in the MeshField repository
(PC Python + Android). No roadmap: only behavior present in the code.

## Platforms

| Surface | Stack | Radio link |
|---|---|---|
| PC | Python / PySide6 / Qt WebEngine + Leaflet | USB serial (`serial_interface`) **or** Bluetooth LE (`ble_interface` / Bleak) |
| Android | Kotlin / Compose / osmdroid | BLE GATT (Meshtastic service) |

Aligned public version: `VERSION` = `1.5.0` = Python `__version__` = Android `versionName` (`versionCode` 6).

## Offline map

- **PC**: cached MBTiles tiles (`tiles.mbtiles`, `tiles-satellite.mbtiles`), local `127.0.0.1` server, placeholder if a tile is missing.
- Esri plan / satellite basemaps, UI toggle, MBTiles file import.
- Bounded preloading of the visible area (tile ceiling).
- **Android**: offline-friendly osmdroid map, centering / tactical objects drawn on the map.
- Node display (filter "checked nodes", channels); PC list: Sync / bat / SNR / contact.

## Mission (single bar PC + Android)

One **Mission** surface (not eight scattered toggles):

1. **Follow** the selected node; no GPS → short notice.
2. Frame = followed node + visible nodes + tactical objects + **~12 % margin** (floor ~90 m); ~1.5 s throttle; pan/pinch → pause + **Resume**.
3. **Trace** historized (sample >20 m), **Clear**, **→ Path** (tactical mesh path conversion).
4. **Alerts** proximity / zone entry-exit (optional beep).
5. **Multi**: local breadcrumbs of checked nodes (no mesh flood).
6. **Rally**: rally point (dedicated icon) + rough ETA (distance / recent speed).
7. **Night**: dark map theme + large buttons.
8. **Tiles**: preload / recall bbox of the follow (existing PC tile ceiling; Android osmdroid cache).
9. **Replay**: scrub on the followed trace.
10. Banner **distance traveled + last contact age** (+ Rally/ETA if present).
11. **Lock** anti-touch (overlay; long-press unlock).
12. **Help** (PC): tooltips + F1 / "?" panel (`help_cards.py`) — short card + key gesture per control.
13. **Full screen** (PC): F11 / button — maximizes the map, hides nodes/messages/chrome, Mission stays, Esc to exit.
14. **Node card**: click/tap badge → hub (Follow, Trace, info, DM, Rally, Multi, center).
15. **Node list (PC)**: single **Channel** selector (filters list + map + tactical / Mission TX channel); per-node Sync badge (complete / partial / unknown / in progress) derived from inventory / offer / recovery.

Shared logic: `mission.py` (PC) / `MissionLogic.kt` (Android).

## Tactical objects (private port 256)

Geometric types exchanged over the mesh:

| Type | Legacy code | Role |
|---|---|---|
| Point (waypoint) | `0x01` | lat/lon marker + icon + note |
| Zone (polygon) | `0x02` | Polygon ≥ 3 vertices |
| Path (route) | `0x06` | Polyline ≥ 2 steps |
| Dated record | `0x07` | Unified shape + uuid + `created_at` / `updated_at` + deletion flag |

Common to both clients:

- Short note, short author, icon (including Rally).
- Create / edit / publish / local hiding.
- Object list, channel recovery, sync status ("pending", "displayed", "unconfirmed", etc.).

## Messages

- Channel texts or direct node message (PC + Android).
- Local SQLite history (PC) / Android store.
- **Android**: system notifications for received text and for received point/zone (dedicated notif channels, `POST_NOTIFICATIONS` permission on API 33+). Object received **outside viewport**: amber banner + **View** (recents, like PC); in view, map flash only.

## UX

### PC — map-first

- Window centered on the map (Leaflet via `QWebEngineView` + `QWebChannel`).
- Splitter: dominant map + message banner; compact node table and toolbar.
- Radio link: **Serial / Bluetooth** selector, COM ports or BLE scan (~10 s), one transport at a time.
- Map chrome: **Campaign** (combo / + / Share / Clear) always visible; **Mission** / **Map** / **Tools** menus; **Full screen** / **?**; status banner.
- Field help (F1) and HTML titles of drawing tools (Radio connection card: Windows pairing).
- **Floating node card** on the map (Mission actions + DM).
- Visual alerts (text / tactical object), map recentering, compose point / zone / path from the map.

### Android — map + pairing

- BLE pairing screen then map opens as soon as the link is `Live`.
- **Map-first**: full-screen map; status badge at top; compact bottom bar (text + **OK**, then **Pose** / **Mission** / **Tools**).
- Sheets: Pose (Point/Zone/Path), Mission (follow/trace/alerts/… + short help), Tools (channel, sat, objects, nodes, disconnect), **Node card** (marker tap).
- Critical actions in 1 gesture: send text (OK), open Pose / Mission; node tap = selection + hub.
- **Pixel insets / system bars**: `enableEdgeToEdge` + `safeDrawingPadding`.

## Radio & channels

- List / selection of Meshtastic channels (PRIMARY / secondary, labels).
- Text TX target: current channel or node (DM).
- **PC**: the left-list Channel selector filters display (list + map) and carries tactical object / Mission sends (independent of DM).
- **Android**: Tools channel = text + tactical / Mission sends; AES-CTR decryption (`ChannelCrypto`).
- Heartbeat / `want_config` on BLE side to keep the session alive.

## Tactical mesh sync

| Frame | Code | Role |
|---|---|---|
| ACK | `0x03` | Confirms reception of an object (CRC) |
| Inventory | `0x04` | Local digests to detect holes (if digest diverges) |
| Truth digest | `0x0B` | Short campaign digest (set CRC) — probe before inventory |
| Offer | `0x05` | Announces how many objects will be resent |
| Record | `0x07` | Dated object (creation / revision / tombstone) |
| sync_req | `0x08` | Requests objects modified after a timestamp (`last_sync`) |

- On connection: `sync_req` with local `last_sync`, then periodic **digest** (`0x0B`).
- **Aligned** digest → Sync OK badge (like the node column; ignores a stale `fetching`); local catch-up/heal still forces "sync…". Pending ACKs marked confirmed. Set mutation (TX/RX) invalidates the sticky digest until the next truth.
- **Diverged** digest: rich → **delta** catch-up if the remote `set_crc` is already snapshotted locally, otherwise full; poor → inventory (not `sync_req(0)`); equal sizes → inventory. Neighbor offer → others abstain (~45 s) + push jitter.
- **Recovery** session (`FetchSession`): received / announced count, Complete or Partial verdict.
- **Per-node sync**: a `● sync` / `◐ sync…` / `· sync ?` badge (plus Sent/Received). Visible in PC list + Android node card.
- **Banner badge**: `● channel sync` / `◐ sync…` / `· sync ?` / `— sync` — whether all channel neighbors are synchronized.
- **TX pacing**: never inventory / heal / catch-up / tombstones in a burst — ~1 mesh packet / 5 s (living before tombstones). Detail: `docs/robustesse-radio.md`.
- **Campaign**: one active campaign at a time; objects / hidden / inventory / TX queue **isolated per campaign**. **Switching** campaign = map/sync/TX filter (other campaigns' objects stay in the DB and reappear on return); TX queue emptied; active campaign inventory. **Clear** (confirmed): deletes the campaign + its objects, stops the TX queue, activates another or a new empty one. Mesh sync with neighbors on the same campaign (`0x09`). No transport via texts. PC: map chrome; Android: Tools.
- See also `docs/robustesse-radio.md`.

## Local data

- PC: `messages.sqlite` (texts, objects, `last_sync` meta, hidings, map picks) under the app data directory.
- Android: `TacticalStore` (objects, hidden, last sync).
- Tombstones: object marked `deleted` propagated as `0x07`.
- Mission traces / breadcrumbs: **local only** (unless explicit path / rally conversion).
- **Logs**: PC `data/logs/meshfield.log` (Tools → Log menu); Android `files/logs/meshfield.log` + Logcat `MeshField` (Tools → Log). Old logs are taken over. Detail: `docs/journaux.md`. No PSK in logs.

## Out of scope (deliberately)

- No cloud backend, no user account.
- No mandatory GitHub CI for releases (manual bump, see `docs/VERSIONING.md`).
- No mesh sync of raw breadcrumbs; no multi-camera follow.
