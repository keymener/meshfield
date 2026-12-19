# AGENTS.md — MeshField (PC Python + Android)

## Règles projet — lecture obligatoire en début de session

Les règles de référence du projet sont dans `.cursor/rules/` (format Cursor `.mdc`).
**Les lire avant toute modif** ; en cas de divergence, le texte des `.mdc` fait foi :

- `.cursor/rules/semver-changelog.mdc` — bump SemVer + CHANGELOG **EN** à chaque livraison
- `.cursor/rules/tactical-tx-pacing.mdc` — jamais de rafale d'émission tactique mesh
- `.cursor/rules/no-auto-commit.mdc` — **ne jamais committer** : c'est l'utilisateur qui le fait,
  avec un **message de commit en anglais**
- `.cursor/rules/workflow-terrain.mdc` — workflow terrain complet (périmètre, séparation
  UI/radio/carte, hors-ligne, protocole binaire, quota radio, Android 7+, i18n, carto, SOLID)
- `.cursor/rules/repo-hygiene.mdc` — dépôt publiable : pas de secrets / données personnelles /
  fichiers locaux suivis, `.gitignore` complet, audit `git ls-files` avant publication
- `.cursor/rules/code-quality.mdc` — conventions Python/Kotlin/tests : logging vs `print()`,
  type hints, exceptions tracées, **commentaires/docstrings en anglais**, `tests/conftest.py`
  (QApplication unique), `strings.xml` sans orphelines, requirements pinnés

## L'essentiel (résumé — les `.mdc` ci-dessus font foi)

**Versioning (obligatoire à chaque livraison de code)** : bumper `VERSION` selon
`docs/VERSIONING.md` (feat/capacité visible → **mineur** `x.Y.0` ; fix/durcissement/docs/tests
→ **correctif** `x.y.Z` ; rupture protocole/reset store → **majeur**), ajouter une section
**en anglais** dans `CHANGELOG.md` (`Added`/`Changed`/`Fixed`/`Removed`), aligner
`src/meshfield/__init__.py` (`__version__`) et `android/app/build.gradle.kts`
(`versionName` = même triplet, `versionCode` **+1 pour un même `applicationId`**), le tout
**dans le même commit**. Exception « nouvelle app » : **1.0.0** et `versionCode` **1** avec
un nouvel `applicationId`, un changelog initial et l’historique archivé.
Jamais de feature livrée sans entrée changelog (en anglais).

**Langue (décision projet 2026-12-19)** : commentaires et docstrings **en anglais**,
`CHANGELOG.md` **en anglais**, messages de commit **en anglais** (règle `code-quality.mdc`).
Les textes visibles utilisateur restent i18n fr/en.

**Commits** : ne **jamais** lancer `git commit`, `git push`, `git merge` ni créer de PR — c'est
**l'utilisateur** qui committe (règle `.cursor/rules/no-auto-commit.mdc`), avec un **message
de commit en anglais**, sauf demande explicite dans la session. À la place : lister les
fichiers modifiés et rappeler que code + `VERSION` + `CHANGELOG.md` + alignements vont
dans le **même commit**.

**Périmètre et honnêteté** : plan court sur l'arborescence réelle avant toute modif ; ne
toucher que ce qui est demandé ; classe/API/protocole absent du dépôt → le dire, ne pas
inventer. Ne pas modifier `build/`, `.gradle/`, `__pycache__/`, `.venv/`. Après modif :
vérifier imports/types/erreurs, lister fichiers touchés et impacts. **Dire clairement si une
commande de build n'a pas pu être lancée.**

**Hygiène du dépôt** : jamais de secret, chemin absolu local, IP privée ou email personnel
dans les fichiers suivis ; pas de fichiers « dump » (redirections de commandes) commités ;
`.gitignore` complet (build, `local.properties`, keystores, APK, `.env`, logs) ; audit
`git ls-files` avant toute publication (règle `repo-hygiene.mdc`).

**Qualité de code** : pas de `print()` de debug (logging via `applog`) ; type hints de retour
sur les fonctions publiques ; pas d'`except` silencieux (au minimum `log.debug(exc_info=True)`,
comportement inchangé) ; tests via `tests/conftest.py` (bootstrap unique, **une seule
QApplication** par session — jamais `QCoreApplication` puis `QApplication` dans le même
process) ; `strings.xml` sans entrées non référencées ; requirements pinnés avec dépendances
directes explicites (règle `code-quality.mdc`).

**Protocole** : texte seul via Meshtastic standard ; points, zones, chemins, campagnes, états
et télémétrie (batterie, GPS) → **trames binaires propriétaires** (port privé 256), encodage
strict, versionné, défensif (trame corrompue → rejeter, ne pas planter). **Ports standard**
(`POSITION_APP`, `TELEMETRY_APP`, `NODEINFO_APP`) : les **recevoir, décoder et afficher** pour
les nœuds **sans l'app** est attendu (PC `radio.py` `_on_standard_node_packet`, Android
`RadioClient.kt`) ; l'**émission** maison reste sur le port 256, pas d'émission standard sans
arbitrage explicite ; ne pas écraser une donnée propriétaire plus récente par une standard
plus ancienne. Télémétrie broadcast
~1/min, pas de tempête d'ACK, idempotence RX (pas de doublon, ne pas écraser un état plus
récent). Quota radio calculé depuis la **région/modem du nœud local**, jamais codé en dur ;
Android et Python identiques ; retour UI+journal si envoi différé par le quota.

**Pacing TX tactique** : jamais tout d'un coup — environ 1 paquet mesh par flush ~5 s
(PC `_flush_tactical_sync`, Android `syncTick`), rafale immédiate max `HEAL_IMMEDIATE` (= 1),
objets vivants avant tombstones, ne pas re-heal un tombstone déjà confirmé.

**Séparation** : UI séparée de la radio/télémétrie et de la carte ; jamais de réseau, disque
lourd, tuiles, scan BLE ou reconnexion sur le thread UI. Hors-ligne : cache **disque** LRU à
volume limité, repli silencieux et rapide.

**i18n** : aucun texte visible utilisateur en dur (Android `strings.xml` + `values-xx`,
Python gettext/JSON/YAML) ; repli français complet ; trames binaires = codes numériques
uniquement ; libellés compacts prévoir +30 %.

**Android 7.0+** : `minSdk 24` (ne pas descendre), `targetSdk 36` si l'AGP le permet ;
coreLibraryDesugaring ; permissions runtime selon API 24–35 ; service de premier plan typé
API 34+ ; `WindowInsets` API 35+ ; caches dans `filesDir`/`cacheDir`.

**Cartographie** : 100 % hors-ligne, sources ouvertes uniquement (IGN Géoplateforme Licence
Ouverte 2.0, OpenFreeMap/Protomaps/OSM), MapLibre Native/PMTiles/MBTiles locaux ; attribution
discrète. Toute requête HTTP de tuiles : **User-Agent explicite avec nom + version de l'app**,
débit limité ; ne jamais interrogier `tile.openstreetmap.org` en massif ; avant cache : HTTP 200
+ Content-Type image/protocole valide ; **ne jamais cacher 403/429/5xx/HTML/image d'erreur**.

**GPS Android** : si le nœud n'a pas de fix, repli sur le GPS du smartphone ; ne jamais
inventer une position.

**Validation** : privilégier `pytest`, `./gradlew testDebugUnitTest`, `./gradlew assembleDebug` ;
vérifier la cohérence des contrats partagés (formats binaires, codes d'état, identifiants)
**des deux côtés** Android ↔ Python.
