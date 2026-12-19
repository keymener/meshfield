# Radio exchange robustness

Mechanisms already in place (PC + Android) so that texts and tactical objects
survive LoRa losses, disconnections and concurrent revisions.

## Overview

```
Local TX → queue / retries → LoRa (port 256 or TEXT)
       ↑                                    │
       └── ACK / inventory / sync_req ←────┘
RX → (Android: channel decrypt) → LWW / tombstone → store + UI (+ notif)
```

## Mesh campaign (`0x09`)

- On creation / switch: **announce the campaign before** the inventory.
- If the quota refuses the announce: priority queue at the tick (`campaign_announce_retry`),
  inventory afterwards.
- Without `0x09`, the peer may keep a stale mapping and accept objects from
  another campaign ("same campaign" filter fooled).

## Reception acknowledgements (ACK `0x03`)

- After storing a received object, the station sends back an ACK carrying **kind**, **object_id** and the payload **CRC32**.
- The sender tracks each send in `TacticalSync`: "pending" status then "displayed" if CRC matches.
- **Anti-burst**: no identical ACK resend before `ACK_GAP` (~15 s); **deduplicated** waiting queue (same payload → single entry).
- Display ACK in mesh **`wantAck=0`** (like `node_status`): no radio ACK/NAK burst nor `MAX_RETRANSMIT` on EU_868.
- Without ACK after the attempts: "unconfirmed" status (the object stays local).

## Retries and timeouts (tactical layer)

| Parameter | Value | Effect |
|---|---|---|
| `RETRY_AFTER` | 20 s | Spacing between retransmissions |
| `MAX_ATTEMPTS` | 3 | Then auto retries abandoned |
| `INVENTORY_EVERY` | 180 s | Periodic inventory |
| `HEAL_IMMEDIATE` | 1 | Max heal/catch-up packets sent at once |
| `INVENTORY_HEAL_LIMIT` | 6 | Historical ceiling (queues); TX stays at 1/tick |
| `HEAL_GAP` | 15 s | Pause between heal/catch queue packets (PC + Android) |
| `RESEND_COOLDOWN` | 60 s | Avoids resend spam |
| `FETCH_REPEAT` | 45 s | Second `sync_req` during a recovery |
| `FETCH_DEADLINE` | 90 s | Complete / Partial verdict |
| `DUTY_CYCLE_HOLD` | local profile | After `DUTY_CYCLE_LIMIT`: pause (duration = region/modem profile) |
| Min TX interval | local profile | E.g. ~10 s under duty-limited region + LongFast; ~5 s if open (US…) |

Cadence shared by PC (`tactical.py` / `radio_quota.py`) and Android (`TacticalCodec` / `RadioQuota` / `TacticalSync`).

### Radio quota (region / modem of the local node)

Rate and saturation are computed from the **region** and **modem** read on the
**local node** (PC: `describe_local_device`; Android: `FromRadio.config.lora`).
Two peers may differ: each paces **its own** radio. No region is hardcoded as the
only one. Unknown region → **prudent** profile.

States: `ok` / `deferred` (profile interval) / `held` (`DUTY_CYCLE_LIMIT`).
Journal: `Sync tic why=duty_hold|quota_wait … profile=REGION/MODEM`.
UI: quota pause vs deferred send. Resume **1 packet** via the tick; wantAck unchanged.

### Invariant: never all at once

**Never** empty inventory, heal, catch-up or tombstones in a single mesh salvo.
The PC/Android flush (~**1 packet / 5 s**) paces retry, heal, multi-frame inventory and wipe.
Under congestion: **living objects before tombstones**; no re-heal of an already confirmed tombstone (ACK / inventory).

## Truth digest (`0x0B`) then inventory

Short LoRa probe (~34 B) before the multi-frame inventory:

1. **Truth (`0x0B`)**: `campaign_id` + `alive_count` / `tomb_count` + `max_updated_at` +
   `set_crc` / `tomb_crc` (CRC32 of **sorted** `(kind, id, crc)` digests).
2. Same digest → **aligned** (no inventory); Sent marked complete for that peer.
3. Diverging digest (same campaign):
   - **Rich** (local `alive` > remote): push catch-up; if the remote `set_crc` is a known local snapshot → **delta** only, otherwise **full**.
   - **Poor**: local inventory (`truth_pull_inventory`) so the rich one heals the holes — **no** `sync_req(0)` (avoids resetting the rich queue).
   - Equal sizes but CRC ≠: paced inventory (`truth_mismatch`).
   - 60 s/peer cooldown; neighbor offer (~45 s) → no concurrent push / pull.
4. Other campaign → digest ignored.
5. Periodic probe (~180 s), connection, campaign switch / match: **truth first**;
   each truth TX persists `set_crc` → living digests (`truth_snapshots`, LRU 32) for later delta.

## Inventory, offer and recovery

1. **Inventory (`0x04`)**: list of `(kind, id, crc)` digests. The peer compares with its store and sends back what is missing.
2. **Offer (`0x05`)**: announces the volume to resend; `FetchSession` displays `received/announced` per node.
3. **List status (`PeerSyncBook`)**: inventory → complete/partial; digest → aligned/divergence; offer/recovery → in progress; otherwise unknown (PC list + Android card).
4. **sync_req (`0x08`)**: "send everything with `updated_at` > since" (`since = 0` = all). Emitted at connection and during manual recovery — **no longer** at truth pull.
   - If **heal/catch-up already queued**: ignore the new sync_req (do not rewrite the queue — starvation of the last objects under EU_868).
   - Active neighbor offer (~45 s): the poor one does **not** emit a new inventory pull.
5. **Record (`0x07`)**: dated truth vector (uuid, created/updated, `deleted` flag).
6. Healing (`heal` / `catchUp`): queue of holes, limited salvos, re-tracking in `pending` to benefit again from ACK/retries.

## Tombstones and local hiding

- Collaborative deletion: the object is marked `deleted` and broadcast as `0x07` (tombstone), not just silently erased.
- Local hiding (`tactical_hidden` / `HiddenMark`): CRC remembered so a still-living copy elsewhere is not redisplayed until the tombstone has won.
- Inventory includes hidden digests so the peer can confirm / heal correctly.

## LWW / timestamping

- `accept_revision(local_updated, incoming_updated)`: **last-write-wins**.
- A frame **without** a clock (`updated_at == 0`) does **not** replace an already known dated revision.
- `last_sync` (store meta) bounds the following `sync_req`s.

## Android BLE layer (GATT)

The Meshtastic firmware **ignores** writes without response. The session therefore enforces:

| Mechanism | Detail |
|---|---|
| Write-with-response | `WRITE_TYPE_DEFAULT` on ToRadio |
| Queue | `ArrayDeque` of ops; a single GATT op at a time (`busy` / `pump`) |
| FromRadio poll | Repeated read after FromNum notify + periodic drain (~1 s) |
| Write timeout | ~1.5 s without callback → reported failure, queue unblocked |
| Local write retry | Up to 3 attempts spaced 80 ms if `writeCharacteristic` refuses to start |
| Heartbeat | Periodic ToRadio (~15 s) to keep the session |
| MTU / priority | MTU 512 request, `CONNECTION_PRIORITY_HIGH` |
| Config | `want_config_id` + FromRadio read on connect |

## Channel decryption (Android)

- Recent nodes may deliver a DM / packet still encrypted with the channel key.
- `ChannelCrypto`: PSK expansion (default key indexed, AES-128/256), Meshtastic nonce `(packetId, from)`, AES-CTR, trial of several keys until a valid `Data` protobuf (known port, payload present).

## PC USB / BLE

- Meshtastic serial interface with open timeout, **or** `BLEInterface` (Bleak) on the same GATT service as Android; worker off the UI thread.
- UI: Serial / Bluetooth selector; BLE scan filtered on the Meshtastic service (~10 s); a single transport at a time.
- Same tactical state machine (`TacticalSync`, inventory, sync_req, FetchSession) as Android: **application** robustness is shared even if the transport differs (USB vs BLE).

## Application queue

- **Android BLE**: serialized GATT queue (above); `writeUrgent` for display ACKs.
- **TacticalSync**: `pending` queue (ACK retries), `heal` / `catchUp` queues (inventory catch-up, spaced by `HEAL_GAP`), dedup of emitted ACKs. After an offer, immediate heals go through `defer_heal` / `deferHeal` (no second UI queue).
- PC ~5 s timer (`_flush_tactical_sync`) / Android tick for due inventory, retries and heal.
- **RX dedup**: already-seen `MeshPacket.id`s (PRIVATE_APP / text) are ignored.

## Assumed limits

- No end-to-end guarantee beyond 3 attempts + periodic digest + inventory on divergence.
- The digest is a gossiped fingerprint (not a mesh quorum): theoretical CRC32 collision, rare.
- `object_id` collision without uuid / clock remains a degraded case; `0x07` records reduce this risk.
- The LoRa channel remains low-bitrate: salvos are deliberately capped (`INVENTORY_HEAL_LIMIT`).
