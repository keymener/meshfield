# Plan — Application web MeshField (miroir de l'app Python)

Objectif : une app web autonome qui reprend les fonctionnalités de l'app Python
(`src/meshfield`, PySide6) **sans toucher à une seule ligne de l'app Python**.
Tout le code web vit dans un nouveau dossier `web/` ; `src/`, `lancer.py`, `tests/`,
`android/` restent intacts. La parité protocole est garantie par des vecteurs de test
exports depuis le code Python (lecture seule).

Références : `docs/fonctionnalites.md` (inventaire), `.cursor/rules/workflow-terrain.mdc`
(séparation UI/radio/carte, hors-ligne, SOLID pragmatique, i18n, tuiles ouvertes).

---

## 1. Architecture cible

```
web/
├── index.html                  # PWA (manifest + service worker)
├── vite.config.ts              # build, vite-plugin-pwa, mode offline-first
├── package.json                # TypeScript strict, Svelte 5, MapLibre GL, Dexie, Vitest
├── src/
│   ├── main.ts                 # amorçage, enregistre le SW, monte l'UI
│   ├── app/                    # coquille UI : layout, routeur léger, états de connexion
│   ├── ui/                     # composants Svelte (liste nœuds, messages, mission, campagne…)
│   ├── map/                    # MapLibre : couches nœuds/objets/trace, fournisseurs de tuiles
│   ├── radio/                  # worker : paquets mesh (protobuf), ACK, quota radio, pacing TX
│   ├── codec/                  # port 256 : trames binaires tactiques (0x01–0x0B), registre de codecs
│   ├── sync/                   # moteur de sync mesh (TacticalSync, FetchSession, digest 0x0B…)
│   ├── mission/                # logique Mission (port de mission.py, pure, testable)
│   ├── store/                  # IndexedDB (Dexie) : schéma miroir de messages.sqlite + OPFS pour tuiles
│   ├── transport/              # RadioTransport : WebSerialTransport, WebBluetoothTransport
│   ├── ports/                  # interfaces étroites (miroir de ports.py : TelemetryPort, AckPort, TilePort…)
│   ├── i18n/                   # clés hiérarchiques FR par défaut (comme Python)
│   └── worker/                 # Web Worker : tout le binaire/réseau hors du thread UI
├── tests/                      # Vitest (logique pure) + Playwright (fumée UI)
└── tools/export_vectors.py     # exporte des vecteurs encode/decode depuis tactical.py (lecture seule)
```

Flux de données unidirectionnel :

```
Radio (USB/BLE) → RadioTransport → Worker (décode protobuf + codec 256 + sync)
                → ports MessageChannel → store IndexedDB + stores réactifs UI → composants Svelte / MapLibre
```

Règle d'or (héritée des règles du dépôt) : **rien de lourd sur le thread UI** —
décodage binaire, tuiles, scan BLE, reconnexion tournent dans le Worker / des workers dédiés.

## 2. Stack retenue (affichage dynamique + robustesse)

| Besoin | Choix | Pourquoi |
|---|---|---|
| Framework UI | **Svelte 5** (runes) + Vite | réactivité fine-grained, perfs, bundle léger, PWA trivial |
| Carte | **MapLibre GL JS** (BSD) | rendu WebGL vectoriel/raster, 100 % hors-ligne, conforme aux règles (pas Esri/Google/Mapbox) |
| Tuiles hors-ligne | **PMTiles** (natif MapLibre) + **MBTiles** lu depuis OPFS/IndexedDB via Service Worker | mêmes sources ouvertes que le PC (IGN, OpenFreeMap, OSM) + import des `*.mbtiles` existants dans `data/` |
| Radio | **Web Serial API** (USB) + **Web Bluetooth** (BLE) | natif Chromium/Edge, aucune installation ; fallback possible plus tard via pont local optionnel (hors périmètre v1) |
| Protocole mesh | protobuf `FromRadio`/`ToRadio`/`MeshPacket` généré en TS (définitions Meshtastic vendored) | même format binaire que le firmware |
| Stockage | **IndexedDB (Dexie.js)** pour messages/objets/campagnes + **OPFS** pour fichiers tuiles | persistance disque, limite de volume gérée, vidage contrôlé |
| PWA | **vite-plugin-pwa** + Service Worker | app installable, fonctionne 100 % hors-ligne, cache disque des tuiles |
| États | stores réactifs Svelte + couche `AppController` (interface) | UI dépend d'abstractions, testable sans écran |
| Tests | **Vitest** (codec, sync, mission, idempotence) + **Playwright** (fumée) | logique testée sans radio ni écran |

Navigateurs cibles : Chrome/Edge ≥ 110 (Web Serial + Web Bluetooth + OPFS). Page de garde
expliquant le navigateur requis sinon.

## 3. SOLID appliqué (mapping avec `.cursor/rules` « SOLID pragmatique »)

- **S — un rôle par module** : `codec/` (binaire 256), `transport/` (USB/BLE), `radio/`
  (paquets mesh, ACK, quota), `sync/` (état de sync), `store/` (disque), `map/`, `ui/`.
  Aucun module ne fait deux métiers.
- **O — extension par classes/registre, pas par `if`** : chaque trame 256 est un codec
  enregistré dans une map `code → TacticalCodec` (miroir de `tactical.py`) ; chaque
  transport implémente `RadioTransport` ; chaque source de tuiles implémente `TileSource` ;
  chaque couche carte implémente `MapLayer`.
- **L — contrats identiques partout** : transport réel, transport fictif de test et store
  réel/fictif respectent les mêmes contrats d'erreur (« trame invalide → jetée, jamais de crash »,
  coupures, timeouts).
- **I — interfaces courtes** dans `ports/` (miroir de `ports.py`) : `TelemetryPort`,
  `AckPort`, `TilePort`, `MessageStore`, `TacticalCodec`, `SyncEngine`…
- **D — dépendance aux abstractions** : `codec/`, `sync/`, `mission/` ne connaissent ni le
  DOM ni la radio concrète → testés en pur TS avec `vitest`, rejouables sans matériel.

## 4. Parité fonctionnelle (depuis `docs/fonctionnalites.md`)

1. **Carte offline** : fonds plan/satellite/relief, bascule, import MBTiles/PMTiles,
   préchargement borné de la zone visible (plafond de tuiles), tuile manquante → fond noir + grille.
2. **Nœuds** : pastilles carte, liste avec Sync/batterie/SNR/dernier contact, filtre par canal,
   nœuds « cochés », fiche nœud (hub : suivi, trace, DM, rally, centrer).
3. **Messages** : canaux + DM, historique persisté, statuts (envoyé/confirmé/échec).
4. **Objets tactiques** (port 256) : point `0x01`, zone `0x02`, chemin `0x06`, record daté
   `0x07` (uuid, created/updated, tombstone) ; création/édition/publication/masquage local.
5. **Sync mesh** : ACK `0x03`, inventaire `0x04`, offre `0x05`, sync_req `0x08`, campagne `0x09`,
   statut nœud `0x0A`, digest `0x0B` ; `sync_req(last_sync)` à la connexion, digest périodique,
   fetch (Complet/Partiel), pastilles sync par nœud et par canal.
6. **Pacing TX** : ~1 paquet mesh / 5 s, vivants avant tombstones, jamais de rafale
   (règle `tactical-tx-pacing`), quota radio selon région/modem du nœud local.
7. **Campagnes** : une active, isolement des objets/sync/TX par campagne, changer/effacer (confirmé).
8. **Mission** : suivi + cadre auto (marge ~12 %, plancher ~90 m, throttle 1,5 s), trace
   historisée + effacer + → chemin, alertes proximité/zone, multi-breadcrumbs, rally + ETA,
   replay, bandeau distance/âge, verrou anti-touche, plein écran, thème nuit.
9. **Radio** : sélecteur Série / Bluetooth, scan BLE ~10 s, un transport à la fois, états explicites
   (connexion en cours / connecté / hors-ligne / erreur récupérable).
10. **i18n** : FR complet par défaut, clés hiérarchiques, aucun texte en dur.
11. **Journaux** : log app dans l'UI (Outils → Journal), jamais de PSK.

## 5. UI / design (carte blanche, contrainte : fonds noir pur `#000000`)

- **Fond partout = noir pur** (`#000000`) : page, panneaux, modales, carte (style MapLibre
  custom « black base »), pas de noir verdâtre ni de gris bleuté en fond.
- **Accents sobres et contrastés** : ambre `#FFB000` (actions primaires/alertes) + cyan `#22D3EE`
  (sélection/sync OK) sur noir ; texte `#F5F5F5` / secondaire `#9CA3AF` ; succès vert, erreur rouge.
- **Typographie** : Inter (UI) + JetBrains Mono (données : coordonnées, IDs, logs) ; tailles généreuses,
  cibles tactiles ≥ 44 px (usage terrain ganté).
- **Icônes** : Lucide. **Design system** en CSS custom properties (`--bg: #000`, `--panel`,
  `--accent`…) + composants Svelte réutilisables (barre Mission, bandeau état, fiches).
- **Carte** : MapLibre style sombre à base noire, couches tactiques très visibles (halo doux),
  pastilles nœuds avec badge sync, objets avec icône + note.
- **Confort visuel** : `prefers-reduced-motion` respecté, contrastes WCAG AA, surbrillance douce
  (jamais de flash agressif ; alertes = bandeau + pulsation lente), thèmes « jour » = noir pur aussi
  (un seul thème sombre, plus un mode « nuit » carte renforcé pour la Mission).
- **Layout** : map-first — carte plein cadre, panneaux latéraux repliables (translucides sur noir),
  bandeau messages basculable, barre Mission compacte toujours visible.

## 6. Phases de réalisation

| Phase | Livrable | Vérification |
|---|---|---|
| 0 | Scaffold `web/` (Vite + TS strict + Svelte 5 + PWA + Vitest + lint) | `npm run build`, `npm test` passent |
| 1 | Cœur pur : protobuf mesh + codec 256 + vecteurs exportés de `tactical.py` | tests de vecteurs 100 % conformes |
| 2 | Store IndexedDB (schéma miroir SQLite) + OPFS tuiles | tests migration + persistance |
| 3 | Transports WebSerial/WebBluetooth + worker radio (pacing, quota, ACK) | test avec transport fictif + bench |
| 4 | Moteur de sync (digest, inventaire, offre, fetch, campagnes) | scénarios rejoués depuis logs Python |
| 5 | Carte MapLibre + tuiles PMTiles/MBTiles + couches + Mission (logique pure d'abord) | tests mission + rendu Playwright |
| 6 | UI complète : liste nœuds, messages, objets, campagnes, fiche nœud, aide, i18n FR | checklist parité `fonctionnalites.md` |
| 7 | PWA hors-ligne, import tuiles, journaux, réglages, page de garde navigateur | test offline (réseau coupé) |
| 8 | Validation croisée | `pytest` (Python, inchangé) toujours vert + vecteurs + fumée Playwright |

## 7. Garanties « sans casser l'app Python »

- Aucun fichier existant modifié : tout est sous `web/` + ce plan sous `docs/`.
- `tools/export_vectors.py` **importe** `src/meshfield` en lecture seule pour
  générer `web/tests/vectors/*.json` : si le codec Python change, les vecteurs régénérés
  rendent la dérive visible immédiatement (test de parité dans `web/`).
- Les contrats partagés (codes de trames, champs) restent documentés des deux côtés ;
  la source de vérité web est le code Python, jamais l'inverse.
- Vérification finale : `python -m pytest tests/` (inchangé) doit rester vert après tout le chantier.
- Versioning (règle SemVer) : bump `VERSION`/`CHANGELOG.md` à la **première livraison de code**
  web (mineur : nouvelle surface), pas pour ce plan.

## 8. État de réalisation (web/ livré)

| Phase | Statut | Vérification |
|---|---|---|
| 0 Scaffold | ✅ Vite + TS strict + Svelte 5 + PWA + Vitest | `npm run build`, `svelte-check` 0 erreur |
| 1 Cœur pur | ✅ codec 256 + protobuf mesh + framing série | **121 tests Vitest**, vecteurs octet-pour-octet depuis `tactical.py` / `meshtastic` |
| 2 Store | ✅ IndexedDB (schéma miroir SQLite) + OPFS tuiles + cache LRU | `tsc` |
| 3 Transports | ✅ Web Serial (framing 0x94 0xC3) + Web Bluetooth (UUID Meshtastic), worker radio dédié | tests framing |
| 4 Sync | ✅ TacticalSync (ACK, relances, pacing, catch-up, inventaire) + profil quota région/modem | `tests/sync.spec.ts` |
| 5 Carte + Mission | ✅ MapLibre fond noir pur, PMTiles/MBTiles hors-ligne, couches tactiques, logique Mission pure | `tests/mission.spec.ts` |
| 6 UI | ✅ topbar, panneau nœuds/messages/objets, barre Mission, fiche nœud, i18n FR, noir pur `#000` | `svelte-check` |
| 7 PWA | ✅ service worker, manifest, import tuiles, page de garde navigateur, journal | `vite preview` + curl 200 |
| 8 Validation | ✅ `pytest tests/` Python **inchangé et vert** ; `git status` : seuls `web/` + ce plan sont nouveaux | voir ci-dessous |

Commandes :

```bash
cd web
npm install        # déjà fait
npm run dev        # http://localhost:5173 (Chrome/Edge, Web Serial + Web Bluetooth)
npm test           # 121 tests (parité binaire Python incluse)
npm run vectors    # régénère les vecteurs depuis l'app Python (lecture seule)
npm run build      # dist/ + service worker (PWA hors-ligne)
```

## 9. Risques et parades

| Risque | Parade |
|---|---|
| Web Serial/BLE indisponible (Firefox/Safari) | page de garde claire + plus tard pont local optionnel (hors v1) |
| Dérive protobuf vs firmware | définitions vendored + tests contre paquets capturés |
| Quota OPFS / IndexedDB | limites de volume, LRU, vidage contrôlé avec confirmation |
| Service Worker agressif | stratégie cache-first seulement pour l'app shell ; tuiles jamais mises en cache si réponse invalide (HTTP 200 + content-type image requis) |
| BLE GATT Meshtastic | UUID service/characteristics Meshtastic standard, reconnexion avec backoff, jamais sur le thread UI |
