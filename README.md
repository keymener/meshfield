# MeshField

**MeshField** is an **offline** field application for teams coordinated via
[Meshtastic](https://meshtastic.org) nodes: offline map, node positions,
tactical objects (points, zones, paths) and messages, exchanged between a
**Python PC** station and **Android** clients over the LoRa mesh.

Current version: see `VERSION` (aligned with `src/meshfield/__init__.py`
and `android/app/build.gradle.kts`). History: `CHANGELOG.md`.
License: **GPL-3.0-or-later** (see `LICENSE`).

## Architecture

```
PC Python (PySide6)  ◄──USB serial / BLE──►  Meshtastic node  ◄──BLE──►  Android (Kotlin/Compose)
        │                                        │  LoRa mesh          │
        └─────────────── private port 256 (PRIVATE_APP) ─────────────────┘
                         proprietary binary frames (tactical)
        standard Meshtastic ports (POSITION, TELEMETRY, NODEINFO): reception
        and display of nodes without the application.
```

- **PC** (`src/meshfield/`): PySide6 interface, MapLibre map in
  WebView2 (system Edge), radio link USB serial or BLE via the
  `meshtastic` library, local SQLite store, MBTiles/PMTiles tile cache.
- **Android** (`android/`): Kotlin/Compose client (minSdk 24 / Android 7.0+),
  BLE GATT link to a node, MapLibre Native map, same tactical frames.
- **Shared protocol**: private port **256**, little-endian, formats documented
  in `docs/PROTOCOL.md`; codecs isolated in `tactical.py` (PC),
  `TacticalCodec.kt` (Android). Tactical TX pacing: ~1 packet / 5 s,
  never a burst (see `.cursor/rules/tactical-tx-pacing.mdc`).
- **100% offline**: no tile or data is required online at runtime; basemaps
  are local files (MBTiles / PMTiles) in `data/`.

## Prerequisites

### PC (Python)

- Windows 10/11 x64 (development and packaging platform).
- **Python 3.12** (tested version; 3.10+ likely but not validated).
- **Microsoft Edge WebView2 Runtime (Evergreen)** for the map — present on
  most recent Windows 10/11; otherwise:
  <https://developer.microsoft.com/microsoft-edge/webview2/#download-section>
- A Meshtastic node reachable via **USB serial** or **BLE**.

### Android

- Android **7.0+** (minSdk 24), Bluetooth LE.
- To build: Android SDK (compileSdk 37) + `android/local.properties`
  with `sdk.dir=...` (local file, **not committed**).

## Installation and launch (PC)

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
lancer.bat          REM or: .venv\Scripts\python.exe lancer.py
```

Operator configuration (optional): copy `settings.example.json` to
`data/settings.json` (theme, ACK timeout, quick orders, battery /
silence thresholds, desaturated basemap). The `data/` folder (SQLite store,
tiles, logs) is created on first launch and is **not** committed.

PC tests:

```bat
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest tests/
```

## Android build

```bat
cd android
REM create local.properties with sdk.dir=C\:\...\Android\Sdk
gradlew.bat assembleDebug
```

The APK is produced under `android/app/build/outputs/apk/debug/` (not committed).

## Offline map

- Raster basemaps: local **MBTiles** or **PMTiles** files, imported into
  the application (`data/` folder); bounded-volume LRU cache.
- Open sources only (IGN Géoplateforme Licence Ouverte 2.0,
  OpenFreeMap/Protomaps/OSM); any tile HTTP request carries an explicit
  application User-Agent and never mass-queries
  `tile.openstreetmap.org`.
- Bounded preloading of the visible area (configurable tile ceiling).

## Known limitations

- **Range** limited by the radio link (BLE ~10 m, LoRa depending on terrain);
  packet loss is handled by retries (3 attempts max, 20 s spacing) and
  anti-burst ACK — an unconfirmed object stays local.
- **Radio quota** (regional duty cycle, e.g. EU_868): tactical transmissions
  may be **deferred**; the interface and the journal indicate it.
- **Encryption**: that of the Meshtastic channel (PSK configured on the node);
  the application does not encrypt port 256 frames itself.
- **Maps**: tiles must be preloaded in advance; outside the cache, a
  placeholder is displayed.
- **Android GPS**: if the node has no fix, fall back to the phone's GPS;
  no position is ever invented.
- `docs/fonctionnalites.md` is a historical inventory (1.5.0 drafting):
  rely on the code and `CHANGELOG.md` for the current state.

## Why not ATAK?

[ATAK](https://github.com/deptofdefense/AndroidTacticalAssaultKit-CIV)
(Android Team Awareness Kit) is an excellent application — free, open
source (Apache 2.0), very complete, with a mature ecosystem. This project
does not seek to replace it on its own turf: it targets a different niche.
Here are the concrete differences that motivated its existence.

| | **ATAK** | **This project** |
|---|---|---|
| **Multi-station sync** | requires a **TAK Server** (central hub, certificates, enrollment); without a server, sharing is limited to local multicast — no real sync between stations | **native peer-to-peer over the LoRa mesh**: inventories, application ACKs and anti-entropy digest on port 256, **zero infrastructure** |
| **Meshtastic integration** | an official plugin exists (`meshtastic/ATAK-Plugin`) but it carries **CoT XML** — verbose, it needs compression (zstd + dictionaries) to fit in ~233 LoRa bytes. Above all, the **companion Meshtastic app** must be configured (ATAK server) and left running **in the background, in addition to ATAK**, on each station | **native Meshtastic protocol, a single app**: **direct** BLE/USB link to the node (GATT on Android, `meshtastic` on PC) — no companion app to configure or keep running; compact binary frames (≤ 233 B) documented in `docs/PROTOCOL.md`, anti-burst pacing and duty-cycle quota handled by design |
| **Field onboarding** | adopting the TAK ecosystem as soon as multi-user is needed: server, certificates, enrollment, CoT (« Cursor on Target ») paradigm | no account, no certificate, no server: plug in the node, create a campaign, it synchronizes |
| **Footprint** | full C2 platform: very broad feature set, plugins, extended permissions | minimal application: positions, points / zones / paths, messages, 100% local map |
| **Governance** | ecosystem driven by the DoD (TAK CSB); some resources and plugins reserved for .gov/.mil addresses | GPL-3.0, protocol documented and modifiable by everyone |

**When to prefer ATAK**: if you need interoperability with the TAK ecosystem
(WinTAK, iTAK, TAK Server), a central command server, or ATAK's functional
richness — which also handles offline MBTiles maps and has an official
Meshtastic plugin. This project is built for small **100% disconnected**
teams that want native tactical sync over Meshtastic, with no server or
infrastructure.

**Concretely, day to day**: with ATAK + Meshtastic, you must configure the
Meshtastic app (ATAK server settings) and leave **two applications running**
(Meshtastic in the background + ATAK). Here, **you launch the app and that's
it**: it connects to the node by itself, over BLE or USB.

## Repository structure

```
(src) meshfield/   Python PC application
  main.py                   main window (UI)
  radio.py                  serial/BLE link, mesh reception/transmission
  tactical.py               port 256 frame codec (PC)
  store.py                  local SQLite store
  tiles.py, pmtiles_local.py  MBTiles/PMTiles tile cache
  map_webview.py, assets/   MapLibre map in WebView2
android/                    Android client (Kotlin/Compose)
  app/src/main/java/.../app/        RadioClient, TacticalCodec, map, UI
tests/                      PC tests (pytest)
docs/                       versioning, radio robustness, packaging, journals
packaging/                  Windows PyInstaller build (one-folder)
settings.example.json       operator configuration example
```
