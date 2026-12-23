# Changelog

All notable versions of **MeshField** (Python PC + Android).
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the version number
follows pragmatic [SemVer](https://semver.org/) (see `docs/VERSIONING.md`).

## [1.0.3] — 2026-12-23

### Fixed

- Android: accessibility of the map HUD — icon-only controls (right rail: compass, layers, measure, zoom in/out, recenter, journal; GPS detail pill; see-banner close button) now expose a `contentDescription` for TalkBack, backed by new `a11y_*` strings declared in both FR and EN catalogues.
- Android: top status band text floor raised from 8–9 sp to 10 sp (ON/OFF label, node ID/hardware badge, GPS source label, cache label) so compact labels stay readable in the field and absorb the +30 % i18n growth rule without truncation.
- Android: the landscape compact band showed the link state as a colored dot only; the ON/OFF label now sits next to it, as in portrait (no more color-only state encoding).

## [1.0.2] — 2026-12-19

### Fixed

- PC: node « last heard » age no longer reset by radio snapshots. The meshtastic lib only refreshes its node-DB `lastHeard` on text and NodeInfo packets — not on position/telemetry nor tactical port 256 RX — and every standard packet triggered a snapshot rebuild (`_on_nodes`) that overwrote the fresher tactical-RX timestamp with the stale DB value (field symptom: « 366 h 50 » + PERDU badge seconds after a contact). `_on_nodes` now keeps the most recent `last_heard` per node (never let an older standard source overwrite a newer proprietary one).

### Changed

- Code comments/docstrings of the mute-link watchdog (1.0.1) translated to English, per the project language rule.

## [1.0.1] — 2026-12-19

### Fixed

- PC: "mute node link" watchdog. When the local node stops answering (no incoming packet for 4 min while a `wantAck` transmission stays unanswered for 1 min), the UI now shows it — red status label, status bar message and event journal entry — instead of keeping « connected » and retrying tactical objects forever into the void. Retries, heal and `node_status` are paused while the link is mute (the truth probe keeps polling the node) and resume automatically on recovery.

## [1.0.0] — 2026-12-19

### Added

- Initial release of **MeshField**, an offline field application for Meshtastic nodes on Windows and Android.
- Channel and direct messages, offline maps, node positions and telemetry, points, zones, paths, and peer-to-peer mesh synchronization over proprietary port 256.
- French/English UI, `meshfield.log` logs, `MeshField` User-Agent, and Windows packaging at `dist/MeshField/MeshField.exe`.
- New Android identity `org.meshfield.app` with `versionCode` 1: installs separately from the previous application, with no automatic data migration.

### Changed

- Version numbering starts at **1.0.0** for the new MeshField launch, using the previous functional codebase.
- Python package `meshfield`, Android package `org.meshfield.app`, and `Theme.MeshField` theme.

### Removed

- Mission menus, buttons, panels, summaries, and UI overlays are removed on PC and Android. Mission logic, data, and radio frames are retained for compatibility; general Campaign, Map, and Tools features remain available.
