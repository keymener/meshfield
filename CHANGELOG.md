# Changelog

All notable versions of **MeshField** (Python PC + Android).
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the version number
follows pragmatic [SemVer](https://semver.org/) (see `docs/VERSIONING.md`).

## [2.0.1] — 2026-12-27

### Fixed

- Android + PC: the object create/edit dialog still enforced the **v1 id range** — the Android dialog truncated the id field to 5 digits and its confirm button silently did nothing for any id above 65535 (all v2 minted ids exceed that), and the PC composer input had `max="65535"`. Both now accept the full v2 24-bit id range (`0..0xFFFFFF`, shared `TacticalCodec.MAX_OBJECT_ID` constant on Android). Field symptom: « modifier un objet » appeared broken after upgrading to 2.0.0.

## [2.0.0] — 2026-12-27

### Changed (breaking protocol change — all fleet members must update together)

- **Object identity v2 (« option B »)**: object ids are now 24-bit values minted as `(node16 << 8) | counter` — `node16` = local radio node number low 16 bits, `counter` = per-campaign counter persisted across restarts/reinstalls (1..127 per device per campaign). Two devices creating objects simultaneously can no longer collide: each mints ids only in its own node16 space. The wire uuid shrinks from 16 to **8 bytes** (16 hex chars), carried in object frames only.
- **Wire formats v2** (new frame type bytes so v1 peers ignore v2 frames instead of misparsing them): RECORD2 `0x0C` (24-byte head: type, kind, deleted, icon, id3, count, uuid8, createdAt, updatedAt), INVENTORY2 `0x0D` (7-byte items: kind, id3, **crc24** — inventory crc is truncated to 24 bits on the wire), ACK2 `0x0E` (9 bytes, full crc32), TRUTH2 `0x0F` (unchanged 34-byte layout). Legacy v1 frame types (0x01/0x02/0x03/0x04/0x06/0x07/0x0B) are no longer emitted or decoded. Single-packet inventory still holds 33 objects (30 objects = 212 bytes).
- **Automatic migration on first launch**: every stored object is re-identified deterministically from its uuid (same uuid → same id3 on every device, so previously synced objects keep their identity on both sides) and its stored uuid shrinks to 8 bytes. Existing cross-device id collisions (e.g. two Androids that each created waypoint#1..15) are resolved **without data loss**: distinct uuids derive distinct ids. Local derivation collisions are resolved deterministically (low byte incremented within the marked 0x80..0xFF derived space, disjoint from minted counters ≤ 0x7F). `tactical_ack`/`tactical_hidden` follow the re-id; `truth_snapshots` are cleared (blob format changed).
- **Merge rules hardened**: receiving an object whose (kind, id3) matches a local row with a **different uuid8** is now treated as a true id collision — rejected, loudly logged (« ID collision »), and **never ACKed**. The rare residual case « same uuid8 under divergent ids » (migration collision on disjoint device subsets) converges deterministically on the smaller id (local re-id or merge into the local row, no ACK on the divergent id; the peer converges via the normal heal).
- Offline creation uses the persisted last-known node16 (random persisted prefix until the first connection, logged).

### Fixed

- PC + Android: inventory crc comparisons now compare **crc24** (wire) against the truncated local crc32 — previously decoded inventory items were compared against full crc32 values.

## [1.1.3] — 2026-12-26

### Fixed

- PC + Android: automatic divergence « push » was permanently blocked. `hasOutbound()` counted **acked** objects (kept in the pending queue for the « Envoyé » UI status, never purged), so after the first sent object the truth-push guard skipped every push forever (« Truth push omis (outbound déjà en cours) »). `hasOutbound()` now counts only **unacked** pending + heal/catch-up queues, and the push guards use `hasCatchupInFlight()` (protect in-flight queues) with bounded rescheduling instead of dropping.
- PC + Android: display ACKs are no longer sent for **rejected merges**. Previously the ACK was enqueued before the `if (!accepted) return`, so senders believed their version was displayed and stopped retrying — silent permanent divergence. ACKs now only confirm accepted merges or byte-identical copies, and every merge rejection is logged (kind#id, author, local/incoming updatedAt, local/incoming CRC) for field diagnosis.
- PC + Android: the inventory reaction to equal-count/different-CRC divergence is **deferred on quota** instead of being logged and forgotten (« TX inventaire omis (quota_wait) »), and retried at the next free sync tick (`inventory_mismatch_retry`).

## [1.1.2] — 2026-12-26

### Fixed

- PC + Android: an explicit sync request (« Recover » button, connect_sync) is no longer silently dropped. The « foreign offer active » guard now only applies to automatic push/pull triggered by digest divergence, and a request received while a transfer is in flight is deferred to the next free sync tick instead of being discarded — recovery requests always get answered (field symptom: objects sent by another node never arrived at a node that had reconnected, even after manual « Recover »).
- PC + Android: queued resends now follow the active channel. Objects tracked on a previous channel used to be resent on that old channel forever — invisible to peers on the new channel, never acked, send queue never draining, which also starved automatic pushes and caused sync requests to be refused. Channel changes now remap all pending / heal / catch-up queues to the active channel.

## [1.1.1] — 2026-12-26

### Fixed

- Android: returning from another app no longer drops back to the BLE pairing page while the link is still live. The root screen state (`mapOpen` etc.) now survives activity recreation (`rememberSaveable`), and the auto-connect on launch no longer tears down an already-live or in-progress connection — which previously also wiped all in-memory sync state (nodes, peers, fetch queues).
- Android: bounded BLE retry (4 attempts, 1/2/4/8 s backoff) when the initial connection fails (e.g. GATT status 133 on Pixel) instead of a definitive `Failed` state stuck on the pairing page. Retry on loss of an established link is unchanged.
- Android: the peer → campaign mapping is now persisted (SharedPreferences) instead of memory-only. After an app restart the strict same-campaign RX filter no longer silently drops objects received from peers whose campaign was « unknown », so channel-sync recovery (automatic and manual « Recover ») works again after a background kill.

## [1.1.0] — 2026-12-26

### Added

- Android: top status band animations. While a BLE connection to the node is in progress (scanning/connecting), the link badge next to the node name pulses amber with an ellipsis label instead of the static OFF state (TalkBack gets a dedicated "connection in progress" description); once live it stays steady green ON as before. The link state line on the BLE pairing screen pulses amber the same way while scanning/connecting. While channel sync is in progress (◐ sync…), the mesh-sync pill now pulses to show work is ongoing; once peers are aligned (● sync canal) it stays steady green.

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
