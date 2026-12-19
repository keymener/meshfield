# Fonctionnalités livrées (1.5.0)

Inventaire de ce qui est **déjà livré** dans le dépôt MeshField
(PC Python + Android). Pas de roadmap : uniquement le comportement présent dans le code.

## Plateformes

| Surface | Stack | Lien radio |
|---|---|---|
| PC | Python / PySide6 / Qt WebEngine + Leaflet | USB série (`serial_interface`) **ou** Bluetooth LE (`ble_interface` / Bleak) |
| Android | Kotlin / Compose / osmdroid | BLE GATT (service Meshtastic) |

Version publique alignée : `VERSION` = `1.5.0` = `__version__` Python = `versionName` Android (`versionCode` 6).

## Carte offline

- **PC** : tuiles en cache MBTiles (`tiles.mbtiles`, `tiles-satellite.mbtiles`), serveur local `127.0.0.1`, placeholder si tuile absente.
- Fonds Esri plan / satellite, bascule dans l’UI, import d’un fichier MBTiles.
- Préchargement borné de la zone visible (plafond de tuiles).
- **Android** : carte osmdroid offline-friendly, centrage / objets tactiques dessinés sur la carte.
- Affichage des nœuds (filtre « nœuds cochés », canaux) ; liste PC : Sync / bat / SNR / contact.

## Mission (barre unique PC + Android)

Une surface **Mission** (pas huit toggles épars) :

1. **Suivi** du nœud sélectionné ; sans GPS → notice courte.
2. Cadre = nœud suivi + nœuds visibles + objets tactiques + **marge ~12 %** (plancher ~90 m) ; throttle ~1,5 s ; pan/pinch → pause + **Reprendre**.
3. **Trace** historisée (échantillon >20 m), **Effacer**, **→ Chemin** (conversion chemin tactique mesh).
4. **Alertes** proximité / entrée-sortie zone (bip optionnel).
5. **Multi** : breadcrumbs locaux des nœuds cochés (pas de flood mesh).
6. **Rally** : point rassemblement (icône dédiée) + ETA grossier (distance / vitesse récente).
7. **Nuit** : thème sombre carte + gros boutons.
8. **Tuiles** : précharge / rappel bbox du suivi (plafond tuiles existant PC ; cache osmdroid Android).
9. **Replay** : scrub sur la trace du suivi.
10. Bandeau **distance parcourue + âge dernier contact** (+ Rally/ETA si présent).
11. **Verrou** anti-touche (overlay ; déverrouillage appui long).
12. **Aide** (PC) : tooltips + panneau F1 / « ? » (`help_cards.py`) — fiche courte + geste clé par contrôle.
13. **Plein écran** (PC) : F11 / bouton — maximise la carte, masque nœuds/messages/chrome, Mission reste, Esc pour sortir.
14. **Fiche nœud** : clic/tap pastille → hub (Suivi, Trace, infos, DM, Rally, Multi, centrer).
15. **Liste nœuds (PC)** : sélecteur **Canal** unique (filtre liste + carte + canal d’émission tactique / Mission) ; pastille Sync par nœud (complet / partiel / inconnu / en cours) dérivée inventaire / offre / récupération.

Logique partagée : `mission.py` (PC) / `MissionLogic.kt` (Android).

## Objets tactiques (port privé 256)

Types géométriques échangés sur le mesh :

| Type | Code legacy | Rôle |
|---|---|---|
| Point (waypoint) | `0x01` | Marqueur lat/lon + icône + note |
| Zone (polygon) | `0x02` | Polygone ≥ 3 sommets |
| Chemin (route) | `0x06` | Polyligne ≥ 2 étapes |
| Enregistrement daté | `0x07` | Forme unifiée + uuid + `created_at` / `updated_at` + flag suppression |

Commun aux deux clients :

- Note courte, auteur court, icône (dont Rassemblement).
- Création / édition / publication / masquage local.
- Liste d’objets, récupération canal, statut de sync (« en attente », « affiché », « non confirmé », etc.).

## Messages

- Textos canal ou message direct nœud (PC + Android).
- Historique local SQLite (PC) / store Android.
- **Android** : notifications système pour texto reçu et pour point/zone reçu (canaux de notif dédiés, permission `POST_NOTIFICATIONS` sur API 33+). Objet reçu **hors viewport** : bandeau ambre + **Voir** (recentre, comme le PC) ; en vue, flash carte seulement.

## UX

### PC — map-first

- Fenêtre centrée sur la carte (Leaflet via `QWebEngineView` + `QWebChannel`).
- Splitter : carte dominante + bandeau messages ; table nœuds et barre d’outils compactes.
- Lien radio : sélecteur **Série / Bluetooth**, ports COM ou scan BLE (~10 s), un transport à la fois.
- Chrome carte : **Campagne** (combo / + / Partager / Effacer) toujours visible ; menus **Mission** / **Carte** / **Outils** ; **Plein écran** / **?** ; bandeau d’état.
- Aide terrain (F1) et titres HTML des outils de dessin (fiche Connexion radio : appairage Windows).
- **Fiche nœud** flottante sur la carte (actions Mission + DM).
- Alertes visuelles (texto / objet tactique), recentrage carte, composer point / zone / chemin depuis la carte.

### Android — carte + appairage

- Écran d’appairage BLE puis ouverture carte dès lien `Live`.
- **Carte-first** : carte plein écran ; pastille statut en haut ; barre basse compacte (texto + **OK**, puis **Pose** / **Mission** / **Outils**).
- Sheets : Pose (Point/Zone/Chemin), Mission (suivi/trace/alertes/… + aide courte), Outils (canal, sat, objets, nœuds, couper), **Fiche nœud** (tap marqueur).
- Actions critiques en 1 geste : envoyer texto (OK), ouvrir Pose / Mission ; tap nœud = sélection + hub.
- **Insets Pixel / barres système** : `enableEdgeToEdge` + `safeDrawingPadding`.

## Radio & canaux

- Liste / sélection des canaux Meshtastic (PRIMARY / secondaires, libellés).
- Cible d’émission texto : canal courant ou nœud (DM).
- **PC** : le sélecteur Canal de la liste gauche filtre affichage (liste + carte) et porte les envois objets tactiques / Mission (indépendant du DM).
- **Android** : canal Outils = envois texto + tactiques / Mission ; déchiffrement AES-CTR (`ChannelCrypto`).
- Heartbeat / `want_config` côté BLE pour maintenir la session.

## Sync mesh tactique

| Trame | Code | Rôle |
|---|---|---|
| ACK | `0x03` | Confirme réception d’un objet (CRC) |
| Inventaire | `0x04` | Empreintes locales pour détecter les trous (si digest divergent) |
| Truth digest | `0x0B` | Empreinte courte campagne (CRC set) — probe avant inventaire |
| Offre | `0x05` | Annonce combien d’objets vont être renvoyés |
| Record | `0x07` | Objet daté (création / révision / tombstone) |
| sync_req | `0x08` | Demande les objets modifiés après un horodatage (`last_sync`) |

- À la connexion : `sync_req` avec `last_sync` local, puis **digest** périodique (`0x0B`).
- Digest **aligné** → pastille Sync OK (comme la colonne nœud ; ignore un `fetching` stale) ; catch-up/heal local force encore « sync… ». Pending ACK marqués confirmés. Mutation du set (TX/RX) invalide le digest collant jusqu’au prochain truth.
- Digest **divergé** : riche → catch-up **delta** si `set_crc` distant déjà snapshoté localement, sinon full ; pauvre → inventaire (pas `sync_req(0)`) ; tailles égales → inventaire. Offer voisin → les autres s’abstiennent (~45 s) + jitter push.
- Session de **récupération** (`FetchSession`) : compte reçu / annoncé, verdict Complet ou Partiel.
- **Sync par nœud** : une pastille `● sync` / `◐ sync…` / `· sync ?` (plus Envoyé/Reçu). Visible liste PC + fiche nœud Android.
- **Pastille bandeau** : `● sync canal` / `◐ sync…` / `· sync ?` / `— sync` — tous les voisins du canal synchronisés ou non.
- **Pacing TX** : jamais inventaire / heal / catch-up / tombstones en rafale — ~1 paquet mesh / 5 s (vivants avant tombstones). Détail : `docs/robustesse-radio.md`.
- **Campagne** : une campagne active à la fois ; objets / hidden / inventaire / file TX **isolés par campagne**. **Changer** de campagne = filtre carte/sync/TX (les objets des autres campagnes restent en base et réapparaissent au retour) ; file TX vidée ; inventaire de la campagne active. **Effacer** (confirmé) : supprime la campagne + ses objets, stoppe la file TX, active une autre ou une neuve vide. Sync mesh avec les voisins sur la même campagne (`0x09`). Pas de transport via textos. PC : chrome carte ; Android : Outils.
- Voir aussi `docs/robustesse-radio.md`.

## Données locales

- PC : `messages.sqlite` (textos, objets, meta `last_sync`, masquages, picks carte) sous le répertoire data applicatif.
- Android : `TacticalStore` (objets, hidden, last sync).
- Tombstones : objet marqué `deleted` propagé en `0x07`.
- Traces Mission / breadcrumbs : **locaux uniquement** (sauf conversion chemin / rally explicites).
- **Journaux** : PC `data/logs/meshfield.log` (menu Outils → Journal) ; Android `files/logs/meshfield.log` + Logcat `MeshField` (Outils → Journal). Les anciens journaux sont repris. Détail : `docs/journaux.md`. Pas de PSK dans les logs.

## Hors périmètre (volontairement)

- Pas de backend cloud, pas de compte utilisateur.
- Pas de CI GitHub obligatoire pour les releases (bump manuel, voir `docs/VERSIONING.md`).
- Pas de sync mesh des breadcrumbs bruts ; pas de multi-suivi caméra.
