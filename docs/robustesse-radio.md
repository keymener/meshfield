# Robustesse des échanges radio

Mécanismes déjà en place (PC + Android) pour que textos et objets tactiques
survivent aux pertes LoRa, aux déconnexions et aux révisions concurrentes.

## Vue d’ensemble

```
Émission locale → file / retries → LoRa (port 256 ou TEXT)
       ↑                                    │
       └── ACK / inventaire / sync_req ←────┘
Réception → (Android: decrypt canal) → LWW / tombstone → store + UI (+ notif)
```

## Campagne mesh (`0x09`)

- À la création / bascule : **annoncer la campagne avant** l’inventaire.
- Si le quota refuse l’annonce : file prioritaire au tic (`campaign_announce_retry`),
  inventaire ensuite.
- Sans `0x09`, le pair peut garder un mapping périmé et accepter des objets
  d’une autre campagne (filtre « même campagne » trompé).

## Accusés de réception (ACK `0x03`)

- Après enregistrement d’un objet reçu, le poste renvoie un ACK portant **kind**, **object_id** et **CRC32** du payload.
- L’émetteur suit chaque envoi dans `TacticalSync` : statut « en attente » puis « affiché » si CRC concordant.
- **Anti-rafale** : pas de renvoi d’ACK identique avant `ACK_GAP` (~15 s) ; file d’attente **dédupliquée** (même payload → une seule entrée).
- ACK d’affichage en **`wantAck=0`** mesh (comme `node_status`) : pas de rafale ACK/NAK radio ni `MAX_RETRANSMIT` sur EU_868.
- Sans ACK après les tentatives : statut « non confirmé » (l’objet reste en local).

## Retries et timeouts (couche tactique)

| Paramètre | Valeur | Effet |
|---|---|---|
| `RETRY_AFTER` | 20 s | Espacement entre retransmissions |
| `MAX_ATTEMPTS` | 3 | Puis abandon des retries auto |
| `INVENTORY_EVERY` | 180 s | Inventaire périodique |
| `HEAL_IMMEDIATE` | 1 | Max paquets heal/catch-up émis d’un coup |
| `INVENTORY_HEAL_LIMIT` | 6 | Plafond historique (files) ; l’émission reste à 1/tic |
| `HEAL_GAP` | 15 s | Pause entre paquets de la file heal/catch (PC + Android) |
| `RESEND_COOLDOWN` | 60 s | Évite le spam de renvoi |
| `FETCH_REPEAT` | 45 s | Second `sync_req` pendant une récupération |
| `FETCH_DEADLINE` | 90 s | Verdict Complet / Partiel |
| `DUTY_CYCLE_HOLD` | profil local | Après `DUTY_CYCLE_LIMIT` : pause (durée = profil région/modem) |
| Intervalle min TX | profil local | Ex. ~10 s sous région duty-limited + LongFast ; ~5 s si ouvert (US…) |

Cadence commune PC (`tactical.py` / `radio_quota.py`) et Android (`TacticalCodec` / `RadioQuota` / `TacticalSync`).

### Quota radio (région / modem du nœud local)

Le débit et la saturation se calculent depuis la **région** et le **modem** lus sur
le **nœud local** (PC : `describe_local_device` ; Android : `FromRadio.config.lora`).
Deux pairs peuvent différer : chacun pace **son** radio. Aucune région n’est codée
en dur comme unique. Région inconnue → profil **prudent**.

États : `ok` / `deferred` (intervalle profil) / `held` (`DUTY_CYCLE_LIMIT`).
Journal : `Sync tic why=duty_hold|quota_wait … profile=REGION/MODEM`.
UI : pause quota vs envoi différé. Reprise **1 paquet** via le tic ; wantAck inchangé.

### Invariant : jamais tout d’un coup

**Ne jamais** vider inventaire, heal, catch-up ou tombstones en une seule salve mesh.
Le flush PC/Android (~**1 paquet / 5 s**) rythme retry, heal, inventaire multi-trames et wipe.
Sous congestion : **objets vivants avant tombstones** ; pas de re-heal d’un tombstone déjà confirmé (ACK / inventaire).

## Digest de vérité (`0x0B`) puis inventaire

Probe LoRa courte (~34 B) avant l’inventaire multi-trames :

1. **Truth (`0x0B`)** : `campaign_id` + `alive_count` / `tomb_count` + `max_updated_at` +
   `set_crc` / `tomb_crc` (CRC32 des empreintes `(kind, id, crc)` **triées**).
2. Même digest → **aligné** (pas d’inventaire) ; Envoyé marqué complet pour ce pair.
3. Digest divergent (même campagne) :
   - **Riche** (`alive` local > remote) : push catch-up ; si le `set_crc` distant est un snapshot local connu → **delta** seulement, sinon **full**.
   - **Pauvre** : inventaire local (`truth_pull_inventory`) pour que le riche soigne les trous — **pas** de `sync_req(0)` (évite de réinitialiser la file riche).
   - Tailles égales mais CRC ≠ : inventaire cadencé (`truth_mismatch`).
   - Cooldown 60 s/pair ; offer voisin (~45 s) → pas de push / pull concurrent.
4. Autre campagne → digest ignoré.
5. Probe périodique (~180 s), connexion, bascule / match campagne : **truth d’abord** ;
   chaque TX truth persiste `set_crc` → empreintes vivantes (`truth_snapshots`, LRU 32) pour delta ultérieur.

## Inventaire, offre et récupération

1. **Inventaire (`0x04`)** : liste d’empreintes `(kind, id, crc)`. Le pair compare à son store et renvoie ce qui manque.
2. **Offre (`0x05`)** : annonce le volume à renvoyer ; `FetchSession` affiche `reçu/annoncé` par nœud.
3. **Statut liste (`PeerSyncBook`)** : inventaire → complet/partiel ; digest → aligné/divergence ; offre/récupération → en cours ; sinon inconnu (PC liste + fiche Android).
4. **sync_req (`0x08`)** : « envoie tout ce qui a `updated_at` > since » (`since = 0` = tout). Émis à la connexion et pendant la récupération manuelle — **plus** au pull truth.
   - Si **heal/catch-up déjà en file** : ignorer le nouveau sync_req (ne pas réécrire la file — starvation des derniers objets sous EU_868).
   - Offer voisin actif (~45 s) : le pauvre **n’émet pas** de nouveau pull inventaire.
5. **Record (`0x07`)** : vecteur de vérité daté (uuid, created/updated, flag `deleted`).
6. Soin (`heal` / `catchUp`) : file des trous, salves limitées, re-tracking dans `pending` pour re-bénéficier des ACK/retries.

## Tombstones et masquage local

- Suppression collaboratrice : l’objet est marqué `deleted` et diffusé en `0x07` (tombstone), pas seulement effacé en silence.
- Masquage local (`tactical_hidden` / `HiddenMark`) : CRC mémorisé pour ne pas réafficher une copie encore vivante ailleurs tant que le tombstone n’a pas gagné.
- Inventaire inclut les empreintes masquées pour que le pair puisse confirmer / soigner correctement.

## LWW / horodatage

- `accept_revision(local_updated, incoming_updated)` : **last-write-wins**.
- Une trame **sans** horloge (`updated_at == 0`) ne remplace **pas** une révision datée déjà connue.
- `last_sync` (meta store) borne les `sync_req` suivants.

## Couche BLE Android (GATT)

Le firmware Meshtastic **ignore** les écritures sans réponse. La session impose donc :

| Mécanisme | Détail |
|---|---|
| Write-with-response | `WRITE_TYPE_DEFAULT` sur ToRadio |
| File d’attente | `ArrayDeque` d’ops ; une seule op GATT à la fois (`busy` / `pump`) |
| Poll FromRadio | Lecture répétée après notify FromNum + drain périodique (~1 s) |
| Timeout écriture | ~1,5 s sans callback → échec reporté, file débloquée |
| Retry écriture locale | Jusqu’à 3 tentatives espacées de 80 ms si `writeCharacteristic` refuse de démarrer |
| Heartbeat | ToRadio périodique (~15 s) pour garder la session |
| MTU / priorité | Demande MTU 512, `CONNECTION_PRIORITY_HIGH` |
| Config | `want_config_id` + lecture FromRadio au branchement |

## Déchiffrement canal (Android)

- Les nœuds récents peuvent livrer un DM / paquet encore chiffré par la clé canal.
- `ChannelCrypto` : expansion PSK (default key indexée, AES-128/256), nonce Meshtastic `(packetId, from)`, AES-CTR, essai de plusieurs clés jusqu’à un `Data` protobuf valide (port connu, payload présent).

## PC USB / BLE

- Interface série Meshtastic avec timeout d’ouverture, **ou** `BLEInterface` (Bleak) sur le même service GATT que Android ; worker hors UI thread.
- UI : sélecteur Série / Bluetooth ; scan BLE filtré sur le service Meshtastic (~10 s) ; un seul transport à la fois.
- Même machine à états tactique (`TacticalSync`, inventaire, sync_req, FetchSession) que Android : la robustesse **applicative** est partagée même si le transport diffère (USB vs BLE).

## File d’attente applicative

- **Android BLE** : queue GATT sérialisée (ci-dessus) ; `writeUrgent` pour les ACK d’affichage.
- **TacticalSync** : queue `pending` (retries ACK), queues `heal` / `catchUp` (rattrapage inventaire, espacées par `HEAL_GAP`), déduplication d’ACK émis. Après une offre, les heals immédiats passent par `defer_heal` / `deferHeal` (pas de seconde file UI).
- Timer PC ~5 s (`_flush_tactical_sync`) / tic Android pour inventaire dû, retries et heal.
- **Dédup RX** : les `MeshPacket.id` déjà vus (PRIVATE_APP / texte) sont ignorés.

## Limites assumées

- Pas de garantie bout-en-bout au-delà de 3 tentatives + digest périodique + inventaire si divergence.
- Le digest est une empreinte gossipée (pas un quorum mesh) : collision CRC32 théorique rare.
- Collision d’`object_id` sans uuid / horloge reste un cas dégradé ; les records `0x07` réduisent ce risque.
- Le canal LoRa reste à débit faible : les salves sont volontairement plafonnées (`INVENTORY_HEAL_LIMIT`).
