# MeshField

**MeshField** est une application de terrain **hors-ligne** pour équipes coordonnées via des nœuds
[Meshtastic](https://meshtastic.org) : carte offline, positions des nœuds,
objects tactiques (points, zones, chemins) et messages, échangés entre un
poste **PC Python** et des clients **Android** à travers le mesh LoRa.

Version courante : voir `VERSION` (alignée sur `src/meshfield/__init__.py`
et `android/app/build.gradle.kts`). Historique : `CHANGELOG.md`.
Licence : **GPL-3.0-or-later** (voir `LICENSE`).

## Architecture

```
PC Python (PySide6)  ◄──USB série / BLE──►  Nœud Meshtastic  ◄──BLE──►  Android (Kotlin/Compose)
        │                                        │  LoRa mesh          │
        └─────────────── port privé 256 (PRIVATE_APP) ─────────────────┘
                         trames binaires propriétaires (tactique)
        ports standard Meshtastic (POSITION, TELEMETRY, NODEINFO) : réception
        et affichage des nœuds sans l'application.
```

- **PC** (`src/meshfield/`) : interface PySide6, carte MapLibre dans
  WebView2 (Edge système), lien radio USB série ou BLE via la librairie
  `meshtastic`, store SQLite local, cache de tuiles MBTiles/PMTiles.
- **Android** (`android/`) : client Kotlin/Compose (minSdk 24 / Android 7.0+),
  lien BLE GATT vers un nœud, carte MapLibre Native, mêmes trames tactiques.
- **Protocole partagé** : port privé **256**, little-endian, formats documentés
  dans `docs/PROTOCOL.md` ; codecs isolés dans `tactical.py` (PC),
  `TacticalCodec.kt` (Android). Pacing d'émission tactique : ~1 paquet / 5 s,
  jamais de rafale (voir `.cursor/rules/tactical-tx-pacing.mdc`).
- **100 % hors-ligne** : aucune tuile ni donnée n'est requise en ligne au
  fonctionnement ; les fonds de carte sont des fichiers locaux (MBTiles /
  PMTiles) dans `data/`.

## Prérequis

### PC (Python)

- Windows 10/11 x64 (plateforme de développement et de packaging).
- **Python 3.12** (version testée ; 3.10+ probable mais non validée).
- **Microsoft Edge WebView2 Runtime (Evergreen)** pour la carte — présent sur
  la plupart des Windows 10/11 récents ; sinon :
  <https://developer.microsoft.com/microsoft-edge/webview2/#download-section>
- Un nœud Meshtastic joignable en **USB série** ou en **BLE**.

### Android

- Android **7.0+** (minSdk 24), Bluetooth LE.
- Pour builder : Android SDK (compileSdk 37) + `android/local.properties`
  avec `sdk.dir=...` (fichier local, **non commité**).

## Installation et lancement (PC)

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
lancer.bat          REM ou : .venv\Scripts\python.exe lancer.py
```

Configuration opérateur (optionnelle) : copier `settings.example.json` vers
`data/settings.json` (thème, timeout ACK, ordres rapides, seuils batterie /
silence, fond de carte désaturé). Le dossier `data/` (store SQLite, tuiles,
logs) est créé au premier lancement et n'est **pas** commité.

Tests PC :

```bat
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest tests/
```

## Build Android

```bat
cd android
REM créer local.properties avec sdk.dir=C\:\...\Android\Sdk
gradlew.bat assembleDebug
```

L'APK est produit sous `android/app/build/outputs/apk/debug/` (non commité).

## Carte offline

- Fonds raster : fichiers **MBTiles** ou **PMTiles** locaux, importés dans
  l'application (dossier `data/`) ; cache LRU à volume borné.
- Sources ouvertes uniquement (IGN Géoplateforme Licence Ouverte 2.0,
  OpenFreeMap/Protomaps/OSM) ; toute requête HTTP de tuiles porte un
  User-Agent applicatif explicite et n'interroge jamais
  `tile.openstreetmap.org` en massif.
- Préchargement borné de la zone visible (plafond de tuiles configurable).

## Limites connues

- **Portée** limitée par le lien radio (BLE ~10 m, LoRa selon terrain) ;
  les pertes de paquets sont gérées par retries (3 tentatives max, 20 s
  d'espacement) et ACK anti-rafale — un objet non confirmé reste local.
- **Quota radio** (duty cycle régional, ex. EU_868) : les émissions
  tactiques peuvent être **différées** ; l'interface et le journal
  l'indiquent.
- **Chiffrement** : celui du canal Meshtastic (PSK configurée sur le nœud) ;
  l'application ne chiffre pas elle-même les trames du port 256.
- **Cartes** : les tuiles doivent être préchargées à l'avance ; hors cache,
  un placeholder est affiché.
- **GPS Android** : si le nœud n'a pas de fix, repli sur le GPS du téléphone ;
  aucune position n'est inventée.
- `docs/fonctionnalites.md` est un inventaire historique (rédaction 1.5.0) :
  se fier au code et à `CHANGELOG.md` pour l'état courant.

## Pourquoi pas ATAK ?

[ATAK](https://github.com/deptofdefense/AndroidTacticalAssaultKit-CIV)
(Android Team Awareness Kit) est une excellente application — gratuite, open
source (Apache 2.0), très complète, avec un écosystème mature. Ce projet ne
cherche pas à la remplacer sur son terrain : il vise un créneau différent.
Voici les différences concrètes qui ont motivé son existence.

| | **ATAK** | **Ce projet** |
|---|---|---|
| **Synchro multi-postes** | nécessite un **TAK Server** (hub central, certificats, enrôlement) ; sans serveur, le partage se limite au multicast local — pas de vraie synchro entre postes | **pair-à-pair native sur le mesh LoRa** : inventaires, ACK applicatifs et digest anti-entropie sur le port 256, **zéro infrastructure** |
| **Intégration Meshtastic** | un plugin officiel existe (`meshtastic/ATAK-Plugin`) mais il transporte du **CoT XML** — verbeux, il lui faut de la compression (zstd + dictionnaires) pour tenir dans ~233 octets LoRa. Surtout, il faut paramétrer **l'app Meshtastic compagnon** (serveur ATAK) et la laisser tourner **en arrière-plan, en plus d'ATAK**, sur chaque poste | **protocole Meshtastic natif, une seule app** : lien **direct** BLE/USB vers le nœud (GATT côté Android, `meshtastic` côté PC) — pas d'app compagnon à paramétrer ni à laisser tourner ; trames binaires compactes (≤ 233 o) documentées dans `docs/PROTOCOL.md`, pacing anti-rafale et quota duty-cycle gérés dès la conception |
| **Prise en main terrain** | adopter l'écosystème TAK dès qu'on veut du multi-utilisateur : serveur, certificats, enrôlement, paradigme CoT (« Cursor on Target ») | pas de compte, pas de certificat, pas de serveur : on branche le nœud, on crée une campagne, ça synchronise |
| **Emprise** | plateforme C2 complète : ensemble de fonctions très large, plugins, permissions étendues | application minimale : positions, points / zones / chemins, messages, carte 100 % locale |
| **Gouvernance** | écosystème piloté par le DoD (TAK CSB) ; certaines ressources et plugins réservés aux adresses .gov/.mil | GPL-3.0, protocole documenté et modifiable par tous |

**Quand préférer ATAK** : si vous avez besoin de l'interopérabilité avec
l'écosystème TAK (WinTAK, iTAK, TAK Server), d'un serveur central de
commandement, ou de la richesse fonctionnelle d'ATAK — qui gère aussi les
cartes MBTiles hors-ligne et possède un plugin Meshtastic officiel. Ce projet
est fait pour les petites équipes **100 % déconnectées** qui veulent une
synchro tactique native sur Meshtastic, sans serveur ni infrastructure.

**Concrètement, au quotidien** : avec ATAK + Meshtastic, il faut configurer
l'app Meshtastic (paramètres serveur ATAK) et laisser **deux applications
tourner** (Meshtastic en arrière-plan + ATAK). Ici, **on lance l'app et c'est
tout** : elle se connecte seule au nœud, en BLE ou en USB.

## Structure du dépôt

```
(src) meshfield/   application PC Python
  main.py                   fenêtre principale (UI)
  radio.py                  lien série/BLE, réception/émission mesh
  tactical.py               codec trames port 256 (PC)
  store.py                  store SQLite local
  tiles.py, pmtiles_local.py  cache tuiles MBTiles/PMTiles
  map_webview.py, assets/   carte MapLibre dans WebView2
android/                    client Android (Kotlin/Compose)
  app/src/main/java/.../app/        RadioClient, TacticalCodec, carte, UI
tests/                      tests PC (pytest)
docs/                       versioning, robustesse radio, packaging, journaux
packaging/                  build Windows PyInstaller (one-folder)
settings.example.json       exemple de configuration opérateur
```

## Contribution

Règles du projet dans `AGENTS.md` et `.cursor/rules/` (SemVer + CHANGELOG FR à
chaque livraison, pas de commit automatique, pacing TX tactique, séparation
UI/radio/carte, i18n, Android 7.0+). Les binaires de `data/`, `dist/`,
`web/` et les artefacts de build ne sont pas commités (voir `.gitignore`).
