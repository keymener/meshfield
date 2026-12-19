# Changelog

Toutes les versions notables de **MeshField** (PC Python + Android).
Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et le numéro
suit [SemVer](https://semver.org/lang/fr/) pragmatique (voir `docs/VERSIONING.md`).

## [1.0.0] — 2026-12-19

### Ajouté

- Première livraison de **MeshField**, application de terrain hors ligne pour nœuds Meshtastic sur PC Python et Android.
- Messages canal et directs, carte hors ligne, positions et télémétrie des nœuds, suivi de mission, points, zones, chemins et synchronisation mesh pair-à-pair sur le port privé 256.
- Interface français/anglais, journaux `meshfield.log`, User-Agent `MeshField` et packaging Windows `dist/MeshField/MeshField.exe`.
- Nouvelle identité Android `org.meshfield.app` avec `versionCode` 1 : installation séparée de l’ancienne application, sans migration automatique de ses données.

### Changé

- Numérotation initiale fixée à **1.0.0** pour le nouveau lancement de MeshField, sur la base du code fonctionnel précédent.
- Package Python `meshfield`, package Android `org.meshfield.app` et thème `Theme.MeshField`.

---

Historique des versions antérieures : [`docs/CHANGELOG-avant-MeshField.md`](docs/CHANGELOG-avant-MeshField.md).
