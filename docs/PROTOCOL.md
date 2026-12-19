# Protocole tactique — port privé 256 (PRIVATE_APP)

Trames binaires propriétaires échangées entre les postes PC et Android via le
mesh Meshtastic. Codecs de référence : `src/meshfield/tactical.py`
(PC) et `android/app/src/main/java/org/meshfield/app/TacticalCodec.kt`
(Android) — **toute modification doit être faite des deux côtés dans le même lot**.

## Conventions générales

- **Port** : `PRIVATE_APP` = **256** (`TACTICAL_PORT_NUM` / `TacticalCodec.PORT`).
- **Endianness** : **little-endian** partout (formats `struct` préfixés `<` côté
  Python ; `ByteOrder.LITTLE_ENDIAN` côté Kotlin).
- **Taille max d'un payload** : **233 octets** (`DATA_PAYLOAD_LEN`) — plafond
  d'un paquet LoRa.
- **Coordonnées** : degrés décimaux × **1e7** en `int32` signé (convention
  Meshtastic `latI`/`lonI`) ; valide si lat ∈ [-90, 90] et lon ∈ [-180, 180].
- **Identifiant d'objet** : `uint16` (0–65535).
- **CRC** : CRC32 (zlib) du payload canonique ; les empreintes d'inventaire sont
  triées `(code, id, crc)` avant calcul — même ordre PC et Android.
- **Champs optionnels en fin de trame** (si la place le permet) :
  - note : `[len u8][UTF-8 ≤ 80 octets]` ;
  - auteur : `[0x00][len u8][UTF-8 ≤ 16 octets, 4 caractères max]`.

## Types de trame (1er octet)

| Code | Nom | Layout (little-endian) |
|---|---|---|
| `0x01` | Waypoint | `<BHiiB` : type u8, id u16, lat i32, lon i32, icône u8 (12 o) + note/auteur |
| `0x02` | Zone (polygone) | tête `<BHB` (type, id u16, nb sommets u8) + nb × point `<ii` (8 o) ; 3 à 28 sommets |
| `0x03` | ACK | `<BBHI` : type, code kind u8 (1=point, 2=zone, 3=chemin), id u16, crc32 u32 (8 o) |
| `0x04` | Inventaire | tête `<BB` (type, nb) + nb × `<BHI` (code u8, id u16, crc u32 = 7 o) ; ≤ 33 entrées/trame, multi-trames sinon |
| `0x05` | Offer | 3 o : type, sending u8, total u8 |
| `0x06` | Chemin (route) | même layout que la zone ; 2 à 28 étapes |
| `0x07` | Record (objet stocké) | `<BBBBHB16sII` : type, code u8, flags u8 (bit 0 = supprimé), icône u8, id u16, nb points u8, uuid 16 o, created_at u32, updated_at u32 + points + note/auteur |
| `0x08` | Sync request | `<BI` : type, since u32 (horodatage Unix ; 0 = tout redemander) |
| `0x09` | Campagne | type u8 + uuid 16 o + len u8 + nom UTF-8 (≤ 48 o) |
| `0x0A` | Node status | `<BBiiiBBBH` : type, flags u8, lat i32, lon i32, alt i32, sats u8, fix u8, batterie u8, tension mV u16 |
| `0x0B` | Truth (digest) | `<BB16sHHIII` : type, flags u8, uuid campagne 16 o, alive u16, tomb u16, max_updated u32, set_crc u32, tomb_crc u32 (34 o) |

Flags `node_status` : `0x01` lat/lon, `0x02` altitude, `0x04` satellites,
`0x08` type de fix, `0x10` batterie, `0x20` tension.

## Gestion des erreurs

- **Réception** : `decode_payload` / `inspect_payload` (PC) et les decodeurs
  Kotlin **retournent `None`/`null`** si la trame est tronquée, hors plage ou
  invalide (contrôles de longueur avant chaque `unpack`, bornes de compter,
  validation lat/lon, `struct.error` intercepté). Une trame corrompue est
  **rejetée sans planter** et sans écraser un état plus récent.
- **Émission** : `TacticalError` (PC) / équivalent Kotlin levée **avant**
  d'occuper le canal radio si les données sortantes sont invalides (coordonnées
  hors plage, id hors 0–65535, zone > 28 sommets, payload > 233 o, campagne
  sans UUID valide…).
- **Idempotence RX** : déduplication par `mesh_id` ; ne jamais écraser une
  donnée propriétaire plus récente par une trame standard plus ancienne.

## Pacing d'émission (anti-rafale, règle projet)

- ~**1 paquet mesh par tic de 5 s** ; rafale immédiate max `HEAL_IMMEDIATE = 1`.
- ACK : pas de renvoi avant `ACK_GAP = 15 s`, file dédupliquée, `wantAck=0`
  pour les ACK d'affichage et `node_status` (évite les tempêtes ACK/NAK).
- Retries : `RETRY_AFTER = 20 s`, `MAX_ATTEMPTS = 3`.
- Inventaire périodique : `INVENTORY_EVERY = 180 s` ; heal plafonné
  (`INVENTORY_HEAL_LIMIT = 6`).
- Télémétrie nœud (`0x0A`) : **1 trame / minute** via le tic.
- **Quota radio** calculé depuis la région/modem du nœud local (jamais codé en
  dur) ; si le quota refuse, l'envoi est **différé** et l'UI + le journal
  l'indiquent.

## Ports standard Meshtastic

`POSITION_APP`, `TELEMETRY_APP`, `NODEINFO_APP` sont **reçus, décodés et
affichés** pour les nœuds **sans l'application** (PC `radio.py`,
Android `RadioClient.kt`). L'**émission** maison reste exclusivement sur le
port privé 256.
