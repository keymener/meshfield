# Plan — MeshField web application (mirror of the Python app)

Goal: a standalone web app that replicates the Python app's features
(`src/meshfield`, PySide6) **without touching a single line of the Python app**.
All web code lives in a new `web/` folder; `src/`, `lancer.py`, `tests/`,
`android/` remain intact. Protocol parity is guaranteed by test vectors
exported from the Python code (read-only).

References: `docs/fonctionnalites.md` (inventory), `.cursor/rules/workflow-terrain.mdc`
(UI/radio/map separation, offline, pragmatic SOLID, i18n, open tiles).

---

## 1. Target architecture

```
web/
├── index.html                  # PWA (manifest + service worker)
├── vite.config.ts              # build, vite-plugin-pwa, offline-first mode
├── package.json                # strict TypeScript, Svelte 5, MapLibre GL, Dexie, Vitest
├── src/
│   ├── main.ts                 # bootstrap, registers the SW, mounts the UI
│   ├── app/                    # UI shell: layout, light router, connection states
│   ├── ui/                     # Svelte components (node list, messages, mission, campaign…)
│   ├── map/                    # MapLibre: node/object/trace layers, tile providers
│   ├── radio/                  # worker: mesh packets (protobuf), ACK, radio quota, TX pacing
│   ├── codec/                  # port 256: tactical binary frames (0x01–0x0B), codec registry
│   ├── sync/                   # mesh sync engine (TacticalSync, FetchSession, digest 0x0B…)
│   ├── mission/                # Mission logic (port of mission.py, pure, testable)
│   ├── store/                  # IndexedDB (Dexie): mirror schema of messages.sqlite + OPFS for tiles
│   ├── transport/              # RadioTransport: WebSerialTransport, WebBluetoothTransport
│   ├── ports/                  # narrow interfaces (mirror of ports.py: TelemetryPort, AckPort, TilePort…)
│   ├── i18n/                   # hierarchical keys FR by default (like Python)
│   └── worker/                 # Web Worker: all binary/network off the UI thread
├── tests/                      # Vitest (pure logic) + Playwright (UI smoke)
└── tools/export_vectors.py     # exports encode/decode vectors from tactical.py (read-only)
```

Unidirectional data flow:

```
Radio (USB/BLE) → RadioTransport → Worker (protobuf decode + 256 codec + sync)
                → ports MessageChannel → IndexedDB store + reactive UI stores → Svelte components / MapLibre
```

Golden rule (inherited from the repository rules): **nothing heavy on the UI thread** —
binary decoding, tiles, BLE scan, reconnection run in the Worker / dedicated workers.

## 2. Chosen stack (dynamic display + robustness)

| Need | Choice | Why |
|---|---|---|
| UI framework | **Svelte 5** (runes) + Vite | fine-grained reactivity, perfs, light bundle, trivial PWA |
| Map | **MapLibre GL JS** (BSD) | vector/raster WebGL rendering, 100 % offline, compliant with rules (no Esri/Google/Mapbox) |
| Offline tiles | **PMTiles** (native MapLibre) + **MBTiles** read from OPFS/IndexedDB via Service Worker | same open sources as PC (IGN, OpenFreeMap, OSM) + import of existing `*.mbtiles` from `data/` |
| Radio | **Web Serial API** (USB) + **Web Bluetooth** (BLE) | native Chromium/Edge, no installation; possible later fallback via optional local bridge (out of v1 scope) |
| Mesh protocol | `FromRadio`/`ToRadio`/`MeshPacket` protobuf generated in TS (vendored Meshtastic definitions) | same binary format as the firmware |
| Storage | **IndexedDB (Dexie.js)** for messages/objects/campaigns + **OPFS** for tile files | disk persistence, managed volume limit, controlled wiping |
| PWA | **vite-plugin-pwa** + Service Worker | installable app, works 100 % offline, disk cache of tiles |
| States | reactive Svelte stores + `AppController` layer (interface) | UI depends on abstractions, testable without a screen |
| Tests | **Vitest** (codec, sync, mission, idempotence) + **Playwright** (smoke) | logic tested without radio or screen |

Target browsers: Chrome/Edge ≥ 110 (Web Serial + Web Bluetooth + OPFS). Guard page
explaining the required browser otherwise.

## 3. Applied SOLID (mapping with `.cursor/rules` "pragmatic SOLID")

- **S — one role per module**: `codec/` (256 binary), `transport/` (USB/BLE), `radio/`
  (mesh packets, ACK, quota), `sync/` (sync state), `store/` (disk), `map/`, `ui/`.
  No module does two jobs.
- **O — extension by classes/registry, not by `if`**: each 256 frame is a codec
  registered in a `code → TacticalCodec` map (mirror of `tactical.py`); each
  transport implements `RadioTransport`; each tile source implements `TileSource`;
  each map layer implements `MapLayer`.
- **L — identical contracts everywhere**: real transport, fake test transport and
  real/fake store respect the same error contracts ("invalid frame → thrown, never a crash",
  disconnections, timeouts).
- **I — short interfaces** in `ports/` (mirror of `ports.py`): `TelemetryPort`,
  `AckPort`, `TilePort`, `MessageStore`, `TacticalCodec`, `SyncEngine`…
- **D — dependency on abstractions**: `codec/`, `sync/`, `mission/` know neither the
  DOM nor the concrete radio → tested in pure TS with `vitest`, replayable without hardware.

## 4. Functional parity (from `docs/fonctionnalites.md`)

1. **Offline map**: plan/satellite/relief basemaps, toggle, MBTiles/PMTiles import,
   bounded preloading of the visible area (tile ceiling), missing tile → black background + grid.
2. **Nodes**: map badges, list with Sync/battery/SNR/last contact, channel filter,
   "checked" nodes, node card (hub: follow, trace, DM, rally, center).
3. **Messages**: channels + DM, persisted history, statuses (sent/confirmed/failed).
4. **Tactical objects** (port 256): point `0x01`, zone `0x02`, path `0x06`, dated record
   `0x07` (uuid, created/updated, tombstone); create/edit/publish/local hiding.
5. **Mesh sync**: ACK `0x03`, inventory `0x04`, offer `0x05`, sync_req `0x08`, campaign `0x09`,
   node status `0x0A`, digest `0x0B`; `sync_req(last_sync)` at connection, periodic digest,
   fetch (Complete/Partial), per-node and per-channel sync badges.
6. **TX pacing**: ~1 mesh packet / 5 s, living before tombstones, never a burst
   (`tactical-tx-pacing` rule), radio quota according to the local node's region/modem.
7. **Campaigns**: one active, object/sync/TX isolation per campaign, switch/clear (confirmed).
8. **Mission**: follow + auto frame (~12 % margin, ~90 m floor, 1.5 s throttle), historized
   trace + clear + → path, proximity/zone alerts, multi-breadcrumbs, rally + ETA,
   replay, distance/age banner, anti-touch lock, full screen, night theme.
9. **Radio**: Serial / Bluetooth selector, ~10 s BLE scan, one transport at a time, explicit states
   (connecting / connected / offline / recoverable error).
10. **i18n**: complete FR by default, hierarchical keys, no hardcoded text.
11. **Logs**: app log in the UI (Tools → Log), never any PSK.

## 5. UI / design (blank check, constraint: pure black backgrounds `#000000`)

- **Background everywhere = pure black** (`#000000`): page, panels, modals, map (custom
  MapLibre "black base" style), no greenish black or bluish grey background.
- **Sobers and contrasted accents**: amber `#FFB000` (primary actions/alerts) + cyan `#22D3EE`
  (selection/sync OK) on black; text `#F5F5F5` / secondary `#9CA3AF`; success green, error red.
- **Typography**: Inter (UI) + JetBrains Mono (data: coordinates, IDs, logs); generous sizes,
  touch targets ≥ 44 px (gloved field use).
- **Icons**: Lucide. **Design system** in CSS custom properties (`--bg: #000`, `--panel`,
  `--accent`…) + reusable Svelte components (Mission bar, status banner, cards).
- **Map**: dark MapLibre style with black base, highly visible tactical layers (soft halo),
  node badges with sync badge, objects with icon + note.
- **Visual comfort**: `prefers-reduced-motion` respected, WCAG AA contrasts, soft highlighting
  (never an aggressive flash; alerts = banner + slow pulse), "day" themes = pure black too
  (a single dark theme, plus a reinforced map "night" mode for Mission).
- **Layout**: map-first — full-frame map, collapsible side panels (translucent on black),
  toggleable message banner, compact Mission bar always visible.

## 6. Implementation phases

| Phase | Deliverable | Verification |
|---|---|---|
| 0 | `web/` scaffold (Vite + strict TS + Svelte 5 + PWA + Vitest + lint) | `npm run build`, `npm test` pass |
| 1 | Pure core: mesh protobuf + 256 codec + vectors exported from `tactical.py` | 100 % compliant vector tests |
| 2 | IndexedDB store (SQLite mirror schema) + OPFS tiles | migration + persistence tests |
| 3 | WebSerial/WebBluetooth transports + radio worker (pacing, quota, ACK) | fake transport test + bench |
| 4 | Sync engine (digest, inventory, offer, fetch, campaigns) | scenarios replayed from Python logs |
| 5 | MapLibre map + PMTiles/MBTiles tiles + layers + Mission (pure logic first) | mission tests + Playwright rendering |
| 6 | Complete UI: node list, messages, objects, campaigns, node card, help, i18n FR | `fonctionnalites.md` parity checklist |
| 7 | Offline PWA, tile import, logs, settings, browser guard page | offline test (network cut) |
| 8 | Cross-validation | `pytest` (Python, unchanged) still green + vectors + Playwright smoke |

## 7. "Without breaking the Python app" guarantees

- No existing file modified: everything is under `web/` + this plan under `docs/`.
- `tools/export_vectors.py` **imports** `src/meshfield` read-only to
  generate `web/tests/vectors/*.json`: if the Python codec changes, the regenerated
  vectors make the drift immediately visible (parity test in `web/`).
- Shared contracts (frame codes, fields) stay documented on both sides;
  the web source of truth is the Python code, never the reverse.
- Final verification: `python -m pytest tests/` (unchanged) must stay green after the whole project.
- Versioning (SemVer rule): bump `VERSION`/`CHANGELOG.md` at the **first web code delivery**
  (minor: new surface), not for this plan.

## 8. Implementation status (web/ delivered)

| Phase | Status | Verification |
|---|---|---|
| 0 Scaffold | ✅ Vite + strict TS + Svelte 5 + PWA + Vitest | `npm run build`, `svelte-check` 0 error |
| 1 Pure core | ✅ 256 codec + mesh protobuf + serial framing | **121 Vitest tests**, byte-for-byte vectors from `tactical.py` / `meshtastic` |
| 2 Store | ✅ IndexedDB (SQLite mirror schema) + OPFS tiles + LRU cache | `tsc` |
| 3 Transports | ✅ Web Serial (0x94 0xC3 framing) + Web Bluetooth (Meshtastic UUID), dedicated radio worker | framing tests |
| 4 Sync | ✅ TacticalSync (ACK, retries, pacing, catch-up, inventory) + region/modem quota profile | `tests/sync.spec.ts` |
| 5 Map + Mission | ✅ MapLibre pure black background, offline PMTiles/MBTiles, tactical layers, pure Mission logic | `tests/mission.spec.ts` |
| 6 UI | ✅ topbar, node/message/object panel, Mission bar, node card, i18n FR, pure black `#000` | `svelte-check` |
| 7 PWA | ✅ service worker, manifest, tile import, browser guard page, log | `vite preview` + curl 200 |
| 8 Validation | ✅ `pytest tests/` Python **unchanged and green**; `git status`: only `web/` + this plan are new | see below |

Commands:

```bash
cd web
npm install        # already done
npm run dev        # http://localhost:5173 (Chrome/Edge, Web Serial + Web Bluetooth)
npm test           # 121 tests (Python binary parity included)
npm run vectors    # regenerates vectors from the Python app (read-only)
npm run build      # dist/ + service worker (offline PWA)
```

## 9. Risks and countermeasures

| Risk | Countermeasure |
|---|---|
| Web Serial/BLE unavailable (Firefox/Safari) | clear guard page + later optional local bridge (out of v1) |
| Protobuf drift vs firmware | vendored definitions + tests against captured packets |
| OPFS / IndexedDB quota | volume limits, LRU, controlled wiping with confirmation |
| Aggressive Service Worker | cache-first strategy only for the app shell; tiles never cached if the response is invalid (HTTP 200 + image content-type required) |
| Meshtastic BLE GATT | standard Meshtastic service/characteristic UUIDs, reconnection with backoff, never on the UI thread |
