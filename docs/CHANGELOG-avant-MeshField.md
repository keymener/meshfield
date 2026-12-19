# Archive — versions antérieures à MeshField 1.0.0

> Historique figé lors de la réinitialisation en 1.0.0. Les liens relatifs ci-dessous
> utilisent les chemins de l’ancienne racine du projet.

Toutes les versions notables de **MeshField** (PC Python + Android).
Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et le numéro
suit [SemVer](https://semver.org/lang/fr/) pragmatique (voir `docs/VERSIONING.md`).

## [1.68.0] — 2026-12-19

### Changé

- Rebrand de l’application en **MeshField** sur PC et Android : nom affiché, titres de fenêtres, catalogues FR/EN, ressources Android, User-Agent des tuiles et documentation courante.
- L’exécutable Windows devient `dist/MeshField/MeshField.exe` ; les nouveaux journaux sont `meshfield.log` avec le tag Logcat `MeshField`.
- Le package Python devient `meshfield` (`src/meshfield/`) et le spec PyInstaller `packaging/meshfield.spec` ; imports, lanceurs, tests et documentation sont alignés.
- Les installations existantes conservent leurs données et leur historique : reprise de `MeshtasticOffline/data/`, des anciens journaux et des anciennes variables de journalisation. `applicationId` Android, protocole et store inchangés.

## [1.67.0] — 2026-12-19

### Ajouté

- Internationalisation **français / anglais** sur PC Python et Android selon la langue système, avec repli français complet. Catalogues JSON PC et ressources Android `values-en` couvrant les écrans, dialogues, fiches d'aide, la carte WebView et les notifications.
- Détection des locales POSIX, BCP-47 et noms longs Windows ; sur PC, priorité aux langues UI Qt avec repli sur la locale Python.
- Tests de parité des catalogues, des placeholders et des pluriels, de repli FR, de traduction des erreurs tactiques et de non-régression des données mesh.

### Changé

- Les libellés opérateur sont résolus via des clés i18n ; les erreurs tactiques portent un code canonique traduit uniquement à l'affichage.
- Les anciens statuts FR stockés et les anciennes campagnes « Campagne 1 » / « Campaign 1 » restent reconnus sous une interface anglaise.
- Protocole binaire et charges mesh inchangés : notes rally, ordres rapides, messages et données utilisateur ne sont pas traduits automatiquement.

## [1.66.0] — 2026-12-18

### Ajouté

- PC : écoute des portnum standards Meshtastic (`POSITION_APP`, `TELEMETRY_APP`, `NODEINFO_APP`). La position et la batterie des nœuds standard s'affichent dès réception, sans attendre une trame du port privé 256 — qui reste prioritaire à l'affichage quand elle est présente. Android gérait déjà ces ports, rien à changer de ce côté.
- PC : la tuile de messages de la barre du haut (entre « Effacer » et « Sombre ») fait défiler **fluidement** les messages trop longs au lieu de les tronquer — le début reste visible un instant, puis le texte défile de droite à gauche en boucle. Le texte complet et l'historique restent au survol.
- Publication GitHub : `README.md` (objectif, architecture PC ↔ Meshtastic ↔ Android, prérequis, installation, limites connues), `docs/PROTOCOL.md` (trames du port 256 : endianness, layouts, rejet des trames corrompues, pacing), `settings.example.json`, `requirements-dev.txt` et `.gitattributes` (sans renormalisation, dépôt historiquement CRLF).
- Tests PC : `tests/conftest.py` — bootstrap commun de session (`src/` sur `sys.path`, `QApplication` offscreen unique).
- README : section « Pourquoi pas ATAK ? » — comparaison factuelle (synchro pair-à-pair sans serveur vs TAK Server requis, trames binaires LoRa natives vs CoT XML via plugin officiel, **une seule app à lien direct nœud vs app Meshtastic compagnon + ATAK à laisser tourner**, zéro infrastructure vs écosystème TAK) avec paragraphe honnête « quand préférer ATAK ».

### Changé

- Règles projet (`.cursor/rules/workflow-terrain.mdc`, `AGENTS.md`) : réception et affichage des ports standard Meshtastic actés pour les nœuds **sans l'app** ; l'émission de télémétrie maison reste sur le port privé 256.
- Règles projet (`.cursor/rules/no-auto-commit.mdc`, `AGENTS.md`) : l'assistant ne lance jamais `git commit` / `git push` — c'est l'utilisateur qui committe.
- Hygiène du dépôt en vue de la publication GitHub : `.gitignore` complété (APK/AAB, keystores, `.env`, logs, `node_modules`…) ; le fichier local `tatus` (dump de git log avec email personnel) et le dossier `web/` (app Svelte miroir) sont retirés du suivi git — conservés sur disque.
- `requirements.txt` pinné (`meshtastic`, `pyserial` déclaré explicitement, `PySide6-Essentials`, `qtwebview2`) ; `main.py` : construction du layout extraite dans `ui_layout.py` (`NoticeStrip` + `build_layout`), imports inutilisés retirés, type hints de retour complétés — sans changement de comportement.
- Android : 98 ressources `strings.xml` non référencées supprimées (463 → 365 entrées) ; vérification croisée : aucune référence `R.string` orpheline.
- Journalisation : les exceptions autrefois avalées silencieusement (`radio.py`, `closeEvent` de `main.py`) sont tracées en `log.debug(..., exc_info=True)` — comportement strictement inchangé.
- Règles projet : deux nouvelles règles `.cursor/rules/repo-hygiene.mdc` (dépôt publiable : pas de secrets / données personnelles / fichiers locaux suivis, `.gitignore` complet, audit `git ls-files` avant publication) et `.cursor/rules/code-quality.mdc` (logging vs `print()`, type hints, exceptions tracées, `tests/conftest.py` à `QApplication` unique, `strings.xml` sans orphelines, requirements pinnés) ; `workflow-terrain.mdc` impose la mise à jour de `docs/PROTOCOL.md` à toute modification de trame ; `AGENTS.md` résume les deux nouvelles règles.
- Refactoring `main.py` sans changement fonctionnel : classes autonomes extraites dans `map_bridge.py` (`MapBridge`, `PreloadBridge`), `dialogs.py` (`PreloadDialog`) et `widgets.py` (`MessageInput`, `DestComboBox`, `MAX_MSG_BYTES`) avec ré-exports dans `main.py` ; construction des widgets de `__init__` extraite dans `ui_layout.py` (6 helpers, `__init__` 500 → 189 lignes) ; état de synchro tactique regroupé dans `sync_state.py` (`TacticalState`, 29 champs) et état cartes/tuiles dans `tile_context.py` (`TileRuntime`, 15 champs), accessibles via propriétés déléguées qui préservent tous les accès existants (mutations, réassignations, captures de références type `SyncAckPort`/`TileStoresPort`, parenting Qt des `QTimer`). Protocole `PRIVATE_APP` et format SQLite inchangés.

### Corrigé

- Suite de tests PC : plantage silencieux en cours de route (singleton `QCoreApplication` dans `test_core.py` puis `QApplication` dans `test_node_panel.py`) et imports de modules de test dépendants de l'ordre de collecte — corrigés par `tests/conftest.py`. Restent 3 échecs pré-existants dans `test_window.py`, sensibles à l'environnement (WebView2/COM), à rejouer hors Git Bash.

## [1.65.6] — 2026-12-15

### Changé

- Android : pastille d’objet lisible au doigt. Texte plus grand, barre et mot d’acquittement colorés, zone de toucher élargie. Le symbole reste compact.

## [1.65.5] — 2026-12-15

### Changé

- Carte : le fond des pastilles d’objet est plus clair. Le texte reste lisible.

## [1.65.4] — 2026-12-15

### Corrigé

- Carte : un objet déjà affiché (vert) le reste après fermeture. L’empreinte est enregistrée ; si le point change, il repart sans ce vert.

## [1.65.3] — 2026-12-15

### Changé

- Carte : un objet reçu d’un autre nœud est en cyan vif. Le vert, l’ambre et le rouge restent les états de tes envois.

## [1.65.2] — 2026-12-15

### Changé

- Carte : symbole plus petit. Sous chaque objet, une pastille sombre à texte clair : nom, acquittement (couleur), auteur et note.

## [1.65.1] — 2026-12-15

### Corrigé

- Carte : les points, zones et chemins ont une assiette sombre et un liseré clair. La forme reste lisible sur le plan comme sur l’ortho.

## [1.65.0] — 2026-12-15

### Ajouté

- Carte : le rôle d’un point se lit à la forme (disque, triangle, losange, croix). La couleur et le remplissage disent l’acquittement : vert plein, ambre atténué, rouge creux, gris si seulement enregistré ou reçu. Zone et chemin gardent leur géométrie ; le trait porte le même état. Le détail de l’objet rappelle le libellé.

## [1.64.2] — 2026-12-15

### Corrigé

- PC : le menu de connexion se ferme dès que le nœud est relié.

## [1.64.1] — 2026-12-15

### Changé

- PC : le bandeau ne dit plus « Radio connectée / dégradée / perdue ». Il indique la **synchronisation des nœuds** : Nœuds synchronisés, Sync incomplète, Sync coupée.

## [1.64.0] — 2026-12-15

### Ajouté

- PC : **horloge 24 h** en haut à droite (après RADIO). Elle reste lisible en plein écran, quand la barre des tâches est masquée. La date est au survol.

## [1.63.0] — 2026-12-15

### Ajouté

- PC : bandeau **Journal** entre **Effacer** et **Sombre**. Tous les messages utiles (partage, envois, alertes, quota) s’y affichent ; l’historique est au survol. Pas de popup.

### Corrigé

- PC : tous les boutons montrent l’appui (fond contrasté pendant le clic, encore un court instant après).

## [1.62.11] — 2026-12-13

### Changé

- PC : **Plein écran Windows** (F11) — couvre titre OS et barre des tâches, **chrome app conservé** (CANAL / CAMPAGNE / RADIO). Esc pour sortir.

## [1.62.10] — 2026-12-13

### Changé

- PC : plus de titre « Tactique » ; **CANAL** (cyan) et **CAMPAGNE** (ambre) étiquetés ; connexion radio repliée dans un bouton coin **RADIO OFF / RADIO**.

## [1.62.9] — 2026-12-13

### Changé

- PC : pastille GPS = picto satellite ; sans fix, satellite barré (rouge).

## [1.62.8] — 2026-12-13

### Corrigé

- PC : mini-fenêtre « Appareil en attente » à la connexion — le libellé n’était plus dans le layout et s’ouvrait tout seul.

## [1.62.7] — 2026-12-13

### Changé

- PC : pastilles bandeau = **pictos + état court** (radio locale, énergie, GPS, sync). Survol = rôle de la tuile ; détail matériel dans **Infos** (clic pastille aussi).

## [1.62.6] — 2026-12-13

### Changé

- PC : **canal** et **campagne** regroupés sur la TopBar ; libellés « Lien » / « Port » retirés (tooltips sur les combos) pour gagner de la place.

## [1.62.5] — 2026-12-13

### Corrigé

- PC : saisie message impossible (champ écrasé sous le combo destinataire) — composeur en 2 lignes, panneau 340 px, reprise du focus clavier face à WebView2.

## [1.62.4] — 2026-12-13

### Corrigé

- PC : TopBar disparue (couverte / effacée) — retrait du `QScrollArea` et du `SetWindowPos` WebView2 qui recouvrait le chrome Qt ; barre haute en 2 rangées compactes.

## [1.62.3] — 2026-12-13

### Corrigé

- PC : panneau entièrement coupé à droite — TopBar trop large (chips) ; panneau en largeur fixe dans un HBox (plus de splitter) ; TopBar scrollable ; resync WebView2 DPI.

## [1.62.2] — 2026-12-13

### Corrigé

- PC : panneau latéral / bouton **Panneau** hors écran — tailles splitter calées sur la largeur réelle ; bouton déplacé dans la MissionBar.

## [1.62.1] — 2026-12-13

### Corrigé

- PC : trou noir à droite de la carte après changement d’onglet / splitter — resync HWND WebView2 + `map.resize()` (plus besoin du plein écran pour rafraîchir).

## [1.62.0] — 2026-12-13

### Ajouté

- PC : carte via **WebView2** (Edge système) à la place de Qt WebEngine — exe Windows one-folder ~123 Mo (hors tuiles).
- PC : thème UI aligné sur le design web (noir pur, ambre / cyan) ; layout map-first (TopBar, panneau latéral onglets Nœuds/Messages, MissionBar bas).

### Changé

- Dépendances PC : `PySide6-Essentials` + `qtwebview2` (plus de `PySide6` Addons / WebEngine).
- Empaquetage PyInstaller : exclusions WebEngine/QML/Designer ; doc runtime WebView2 dans `docs/packaging-windows.md`.

## [1.61.6] — 2026-12-13

### Corrigé

- Web : gel de toute l’app à l’envoi d’un message — `fitAll()` à chaque update nœuds, `tick()` dans un `$:` de scroll, et rafale `nodeSync` après TX ; envoi allégé (plus de reload Dexie systématique).

## [1.61.5] — 2026-12-13

### Ajouté

- Web : bouton **Cadre** (recentrage auto sur tous les nœuds + objets) ; cadre aussi à la connexion / ouverture carte.

### Changé

- Web : nœuds = **pastilles** (pilule cyan / verte locale) ; objets point = **carrés ambre** — plus de confusion visuelle.
- Web : textos utilisateur en **file prioritaire** (pacing radio, avant le sync tactique) ; affichage TX immédiat ; toast RX même si IndexedDB échoue.

### Corrigé

- Web : graticule encore plus discret.

## [1.61.4] — 2026-12-13

### Ajouté

- Web : pastilles d’info sur la carte (note ou `Point #n`) + fiche objet au tap (note, auteur, source, ACK, coords) avec **Éditer** / masquer / supprimer — tactile, sans clic droit.

### Corrigé

- Web : graticule trop voyant → traits discrets ; contrôles +/- et attribution éclaircis / lisibles.
- Web : envoi message — aligne le filtre conversation sur la cible TX pour que l’écho s’affiche.

## [1.61.3] — 2026-12-13

### Corrigé

- Web : objets tactiques invisibles — le raster de fond était inséré juste sous les nœuds, donc **au-dessus** des couches objets ; insertion sous le graticule.
- Web : layout — la carte ne vit plus en `inset: 0` sur tout `.main` : colonne `map-slot` + panneau à côté (plus de chevauchement).
- Web : message TX absent de l’onglet et brouillon vidé à tort — filtre `isConversationVisible` trop strict (`peer_id === selectedNode` refusait les TX canal) ; `sendText` renvoie false si refusé (pas de lien / trop long) pour ne pas effacer le composeur ; `openConversation` aligne aussi `composerPeer`.

## [1.61.2] — 2026-12-13

### Corrigé

- Web : après ouverture de l’onglet Messages (ex. « Voir » sur un message reçu), plus aucun clic panneau — la carte en `absolute inset 0` passait au-dessus du `SidePanel` (`z-index` sans `position`). Panneau en `position: relative`, carte en `z-index: 0` ; bascule d’onglets sans `$:` qui réécrit les stores (évite une boucle réactive Svelte 5).

## [1.61.1] — 2026-12-13

### Corrigé

- Web : la carte affichait un fond noir sans tuiles — source raster MapLibre mal formée (`url` + `tileSize` 512 par défaut), bascule « globe » / import tuiles cassés (TopBar sœur de MapView, `getContext('map')` undefined), pas de rechargement du fond après activation live, et fond live basculé d’OSM (interdit en live) vers IGN Géoplateforme.

## [1.61.0] — 2026-12-08

### Changé

- PC : lisibilité terrain — fond général en noir pur (#000000, plus de teinte verte #0c120e), texte secondaire éclairci (#9ab0a0 : métadonnées cartes nœuds, horodatages du journal, titres de panneau), bordures renforcées (#2e4436), carte nœud sélectionnée en liseré bleu 2px.
- PC : bandeau supérieur en pilules groupées ; liseré coloré uniquement quand il porte un état (mesh : ● vert / ◐ ambre / ○ neutre ; connexion : ok quand la radio est liée). Structure QMainWindow/QSplitter inchangée, aucune logique métier modifiée.

## [1.60.12] — 2026-12-08

### Changé

- PC : journal — hauteur de ligne dynamique selon le contenu (jusqu'à 6 lignes) : les messages longs ne sont plus masqués ; le texte complet reste au survol.

## [1.60.11] — 2026-12-08

### Ajouté

- PC : composeur — Entrée envoie le message, Maj+Entrée insère un retour à la ligne (champ multi-lignes) ; compteur d'octets restants avant la limite LoRa (200 o), vert > 40 o, ambre, rouge à 0.

## [1.60.10] — 2026-12-08

### Changé

- PC : journal — le badge de statut porte une flèche de direction (↓ reçu, ↑ envoyé) : « ↑ OK » confirmé, « ↑ ? » en attente d'ACK, « ↑ NON » échec — plus l'expéditeur en rouge (nous) / bleu (autres).

## [1.60.9] — 2026-12-08

### Changé

- PC : les liserés horizontaux bleus sous les barres chrome (lien + campagne) sont supprimés.

## [1.60.8] — 2026-12-08

### Changé

- PC : le titre « Carte » au-dessus de la carte est supprimé (redondant avec le menu Carte).

## [1.60.7] — 2026-12-08

### Corrigé

- PC : les assets carte (map.html, map_page.js…) étaient servis avec `Cache-Control: max-age=604800` et le profil web gardait un cache disque persistant — les modifs UI de la carte n'apparaissaient pas. Assets désormais en `no-store` + cache HTTP mémoire uniquement.

## [1.60.6] — 2026-12-08

### Changé

- PC : carte — les boutons Terminer / Annuler / Tout effacer n'apparaissent qu'en mode édition (Point/Zone/Chemin/Mesure) ; les contrôles zoom +/- passent au thème sombre (fond rgba(12,18,14,.85), liseré #24362a, icônes claires).

## [1.60.5] — 2026-12-08

### Changé

- PC : chat — ordre décroissant (plus récent en haut, légèrement surligné), expéditeur coloré : notre nœud en rouge (#ff2d55), les autres en bleu info, heure en atténué.

## [1.60.4] — 2026-12-08

### Ajouté

- PC : titre « JOURNAL · <canal|nœud> » au-dessus du chat (typo colhead : capitales, letter-spacing, liseré bas), mis à jour à chaque changement de destinataire.

## [1.60.3] — 2026-12-08

### Changé

- PC : les boutons « Écrire » et « Centrer » sont retirés de l'en-tête de la liste des nœuds (actions toujours accessibles : double-clic = centrer, picto message = DM). L'en-tête n'affiche plus que « NŒUDS x/y ».

## [1.60.2] — 2026-12-08

### Changé

- PC : messagerie — la bordure colorée à gauche de chaque ligne et la légende « OK · ? · NON » sont supprimées ; seul le badge de droite (OK / ? / NON) indique l'état, expliqué au survol de la liste.

## [1.60.1] — 2026-12-08

### Changé

- PC : la messagerie (journal + composeur) passe à droite de la carte — disposition 3 colonnes nœuds | carte | messages comme la maquette, avec liseré de séparation.
- PC : style — adoption de la palette de la maquette (bg #0c120e, panneaux #131b15/#18231b, liserés #24362a, texte #d7e4da, ok #34d17a, warn #f0b429, crit #f0533d, info #4da3ff) : rayons 6px, bouton primaire bleu, liseré inférieur bleu sur la barre du haut, carte nœud sélectionnée en bleu. Aucun changement de fonctionnalité ni de disposition.

## [1.60.0] — 2026-12-08

### Changé

- PC : le bouton sync d'une carte nœud ne fait plus que activer / désactiver la synchronisation avec ce nœud ; le statut de sync (● SYNC, ◐ en cours, ○ inconnu, HORS CONTACT, IGNORÉ) est désormais affiché par une pastille dédiée à côté du bouton.
- PC + Android : bouton sync activé en bleu comme les boutons carte / message (le vert/orange reste réservé à la pastille de statut).
- PC : le contour de focus d'un bouton nœud ne s'allume que quand le bouton est actif (ON) — plus de contour allumé sur un bouton inactif ; le bouton message est inchangé.
- PC : carte — les labels (pastilles nœuds + libellés d'objets) ne se chevauchent plus : décalage en anneau, recalcul au pan/zoom, et label masqué si aucune place libre au lieu de se superposer.
- PC + Android : batterie à 101 % (nœud alimenté par USB, sans batterie) affichée « USB » avec icône de prise à la place de la jauge ; la tension n'est affichée que si > 0 (fin du « -0.00V »).
- PC : messagerie — la rangée de carrés de statut est remplacée par une légende textuelle OK · ? · NON avec explication au survol ; les lignes ne gardent que la bordure colorée + le badge ; les messages longs passent sur 2 lignes (texte complet au survol).
- PC : panneau nœuds — le mot « FRAÎCHEUR » est supprimé ; le compteur « NŒUDS x/y » descend au niveau des boutons Écrire / Centrer.

## [1.59.0] — 2026-12-08

### Changé

- PC : pictos nœuds remplacés par boutons SVG Lucide outline (26×26) — carte / sync / message, états off·on·pending, sans texte incrusté.

## [1.58.1] — 2026-12-08

### Changé

- PC + Android : état sync par point — vert = synchronisé, orange = en cours, aucun point = hors sync ; plus de badge orange « SYNC ? ».

## [1.58.0] — 2026-12-08

### Ajouté

- PC + Android : picto message sur chaque carte nœud (hors locale) pour préparer un DM direct.

### Changé

- PC + Android : épingle carte tactile — 1er clic = afficher + centrer, 2e clic = masquer (plus de clic droit / appui long).

## [1.57.4] — 2026-12-08

### Ajouté

- PC + Android : clic sur l'épingle carte = afficher + centrer le nœud ; clic droit (PC) / appui long (Android) = masquer.

## [1.57.3] — 2026-12-08

### Corrigé

- PC + Android : l'épingle « afficher sur la carte » masque bien le nœud sur la carte (tous filtres) ; défaut ON à la première vue, masquage mémorisé.

## [1.57.2] — 2026-12-08

### Changé

- PC + Android : coches Oui/Non remplacées par pictos — épingle bleue (carte) et flèche sync (attendu / SYNC·HORS·OFF).

## [1.57.1] — 2026-12-08

### Corrigé

- PC : ascenseur vertical toujours visible sur la liste nœuds (souris + molette), même style que le fil messages.

## [1.57.0] — 2026-12-08

### Ajouté

- PC + Android : liste nœuds en cartes visuelles — jauge batterie (% + V), pastilles SYNC / HORS CONTACT / IGNORÉ, fraîcheur colorée (vert / ambre / rouge), en-tête FRAÎCHEUR.

### Changé

- PC : le panneau gauche nœuds quitte la table colonnes pour des cartes denses (carte / attendu conservés) ; Android : sheet « État nœuds » aligné sur le même langage visuel.

## [1.56.3] — 2026-12-05

### Corrigé

- PC : le sélecteur canal/nœud (bas gauche) élargit son menu déroulant aux libellés complets — plus de noms tronqués du type « Nœud : 6f… ».
- PC : après un swap primary/secondary (ex. LongFast ↔ Phoebe), la liste nœuds du canal privé ne reprend plus les anciens hearers / textos collés sur l’index — vidage à la connexion et si la table des canaux change, filtre = écoute radio seule.
- PC + Android : `NodeInfo.channel` secondaire ne remplit plus la liste (index NodeDB périmé après swap) — Phoebe ne montre que les TX réellement décodés ; noms de canaux relu à la fin de config / via `_localChannels`.
- PC : hearers conservés et **remappés par nom** au swap LongFast↔Phoebe (plus de wipe à chaque connexion) ; membres du privé exclus du primary ; si Phoebe est vide, bootstrap depuis les pairs tactiques déjà reçus.
- PC : le combo d’envoi (bas gauche) se filtre sur le canal sélectionné — broadcast de ce canal + nœuds membres seulement ; DM émis sur le canal de travail.

## [1.56.2] — 2026-11-29

### Corrigé

- PC + Android : pastille globale alignée sur la colonne Sync nœud — un digest `aligned` gagne sur un `fetching` stale (offer), et `note_truth` aligned retire le pair de la récupération.

## [1.56.1] — 2026-11-29

### Corrigé

- PC + Android : pastille `● sync canal` ne reste plus collée pendant un transfert — `wipe_truth` à chaque mutation du set (TX et RX), invalidation du `COMPLETE` issu d’un ancien digest, et catch-up/heal en cours force « sync… ».

## [1.56.0] — 2026-11-29

### Ajouté

- PC + Android : snapshots `set_crc` → empreintes vivantes (`truth_snapshots`, LRU 32) à chaque TX truth ; push riche en **delta** si le hash distant est un état local passé, sinon catch-up complet.

### Changé

- Divergence truth : le nœud pauvre envoie un **inventaire** (empreintes → heal riche) au lieu de `sync_req(0)`, pour ne plus réinitialiser la file catch-up du riche sous EU_868.

## [1.55.6] — 2026-11-29

### Corrigé

- PC + Android : un `sync_req` ne réécrit plus heal/catch-up s’ils sont déjà en cours ; le pauvre n’émet plus de `truth_pull` / `sync_req(0)` pendant l’offer voisin (~45 s), pour laisser finir le transfert sous EU_868.

## [1.55.5] — 2026-11-29

### Corrigé

- PC + Android : file ACK d’affichage dédupliquée (même payload → une seule entrée) et émission en `wantAck=0` mesh, pour libérer de l’airtime EU_868 et éviter les `MAX_RETRANSMIT` sur les ACK.

## [1.55.4] — 2026-11-29

### Corrigé

- PC + Android : un digest truth concordant enregistre le pair sur la campagne active (sans attendre `0x09`), pour ne plus ignorer les objets RX quand l’annonce campagne a été mangée par le quota LoRa.

## [1.55.3] — 2026-11-29

### Corrigé

- PC + Android : `truth push` n’est plus relancé quand une file sortante (`pending/heal/catch-up`) est déjà active, pour éviter de réinitialiser le catch-up et de bloquer l’arrivée des derniers objets.

## [1.55.2] — 2026-11-29

### Corrigé

- PC + Android : si un `offer` (`0x05`) ou `truth_push_offer` est omis par `quota_wait`, il est conservé puis rejoué au tic suivant (`offer_retry` / `truth_push_offer_retry`) au lieu d’être perdu.
- PC + Android : ordre du tic renforcé `ACK` → annonce campagne → `truth_pull_retry` → `offer_retry` pour accélérer la convergence sans augmenter le débit LoRa.

## [1.55.1] — 2026-11-29

### Corrigé

- PC + Android : après `RX truth ... status=diverged`, si `truth_pull` (`sync_req(0)`) tombe sur `quota_wait`, il est conservé et rejoué au tic suivant (`truth_pull_retry`) au lieu d’être perdu.
- PC + Android : priorité explicite `ACK` puis `campaign_announce_retry` puis `truth_pull_retry` pour améliorer la convergence sans rafale LoRa.

## [1.55.0] — 2026-11-27

### Changé

- Digest campagne prioritaire : aligné → pastille Sync OK et stop des retries ACK ; plus de spam TX quand le set est déjà le même.
- Divergence : nœud riche pousse un catch-up cadencé (sans inventaire broadcast) ; nœud pauvre tire via `sync_req(0)` ; inventaire seulement si tailles égales mais CRC différent.
- Anti-doublon : offer voisin → suppress push ~45 s ; jitter avant push riche.

## [1.54.1] — 2026-11-27

### Corrigé

- PC : ensemencement des nœuds du canal depuis `NodeInfo.channel` dès le snapshot radio (canal omis → 0), comme Android — la liste n’attend plus un RX texto/tactique pour afficher les voisins connus du radio.

## [1.54.0] — 2026-11-27

### Ajouté

- PC + Android : colonne **Attendu** (coche) pour exclure un nœud éteint / hors mission du verdict sync canal — pastille bandeau peut passer au vert sans lui.
- Persistance `sync_ignore` (SQLite) ; Sync affiche `· ignoré` pour les exclus.

## [1.53.0] — 2026-11-27

### Changé

- Libellés bandeau : `● sync canal` / `◐ sync…` / `· sync ?` / `— sync` (plus de « mesh OK »).
- PC + Android : colonnes **Envoyé / Reçu** remplacées par une seule colonne **Sync** (équipement distant synchronisé ou non).

## [1.52.0] — 2026-11-27

### Ajouté

- PC + Android : pastille bandeau d’alignement sync canal (`● sync canal` / `◐ sync…` / …).

## [1.51.0] — 2026-11-27

### Changé

- PC + Android : pastilles Envoyé / Reçu **qualitatives** (complet / partiel / en cours / inconnu) — plus de ratios `N/M` fragiles après coupure.
- Reçu « complet » aussi si digest campagne **aligné** (résiste mieux à une déconnexion session).

## [1.50.0] — 2026-11-27

### Ajouté

- PC + Android : digest de vérité campagne (`0x0B`, ~34 B) — CRC des empreintes `(kind, id, crc)` triées ; probe périodique / connexion / bascule campagne.
- Aligné → pas d’inventaire multi-trames ; divergent → inventaire cadencé (`truth_mismatch`, cooldown 60 s/pair).
- Pastille hub « aligné / divergence / vérité ? » (`PeerSyncBook`).

## [1.49.4] — 2026-11-27

### Corrigé

- PC : série de points alignée sur Android — brouillon local à chaque clic ; envoi mesh à **Terminer** seulement ; Annuler / Échap jette sans TX.

## [1.49.3] — 2026-11-27

### Corrigé

- Android : série de points — chaque touche est un **brouillon local** (marqueurs carte) ; l’envoi mesh n’a lieu qu’à **Terminer** (1 immédiat, suite via quota/tic). Annuler jette le brouillon sans TX.

## [1.49.2] — 2026-11-27

### Corrigé

- PC + Android : à la création / bascule de campagne, annonce `0x09` **avant** l’inventaire ; si quota → file prioritaire au tic (`campaign_announce_retry`) puis inventaire. Évite qu’un pair garde un mapping périmé et accepte les objets d’une autre campagne.
- PC + Android : heal inventaire strict (campagne connue + identique) ; ignore objet sans source ou campagne inconnue/différente en log INFO.

## [1.49.1] — 2026-11-27

### Corrigé

- PC + Android : `HEAL_GAP` (15 s) appliqué sur les files heal/catch ; plus de seconde file UI `healRest` — `defer_heal` / `deferHeal` réinjecte après une offre.
- PC + Android : sync_req et heal inventaire acceptés si la campagne du pair est encore inconnue ; objets toujours filtrés strictement. Filtre campagne aussi sur les objets PC (`_on_tactical`).
- PC + Android : dédup RX des `MeshPacket.id` (PRIVATE_APP / texte) pour éviter double traitement LoRa.
- Android : ACK d’affichage en écriture GATT urgente ; émission immédiate (PC + Android) si le quota le permet, sinon file 1/tic.

## [1.49.0] — 2026-11-24

### Ajouté

- Android : bandeau ambre « Voir » quand un objet tactique reçu est hors de la carte (comme le PC) — recentre sans forcer le suivi ; fermeture manuelle.

## [1.48.3] — 2026-11-24

### Corrigé

- Android : journal radio — les messages tactiques rapides remontent au-dessus de la barre système (retour / accueil) ; la rangée de presets défile si elle dépasse.

## [1.48.2] — 2026-11-22

### Corrigé

- Colonne Reçu (PC) : le dénominateur est le total annoncé par l'inventaire ou par l'offre de la campagne, pas la taille du dernier lot. Sept objets reçus sur vingt-neuf annoncés affichent 7/29.

## [1.48.1] — 2026-11-22

### Corrigé

- Feuille « Choisir le fond » (PC) : chaque radio affiche Plan IGN, Ortho IGN, EOx Cloudless et OpenFreeMap. Le texte était noir sur le fond sombre.

## [1.48.0] — 2026-11-22

### Ajouté

- Feuille de fond, PC et Android : état des couches visibles (en cache, cache partiel, ou en direct). Pas dans le bandeau.

### Changé

- Prefetch de zone : fond visible et surcouches cochées, un seul fil, une tuile toutes les 0,5 s. Plafond commun de 2000 tuiles. EOx et OpenFreeMap restent en direct. L'ombrage Terrarium reste préchargeable.
- Android : le déplacement en direct sur le fond IGN n'est pas recopié dans le MBTiles ; la feuille le dit. Les hôtes autres qu'IGN sont limités à 2 requêtes simultanées. EOx et Terrarium restent cadencés.

## [1.47.0] — 2026-11-22

### Ajouté

- PC et Android : un fichier PMTiles local, fond ou surcouche, est converti en MBTiles à l'import. Le même geste des deux côtés. Pas de source réseau. Un fichier invalide est refusé. Le MBTiles converti compte dans le plafond.

## [1.46.0] — 2026-11-22

### Ajouté

- PC et Android : la feuille de fond indique que les courbes de niveau se prennent dans un MBTiles local, avec le bouton déjà présent.

## [1.45.0] — 2026-11-22

### Ajouté

- PC et Android : surcouche d’ombrage Terrarium. Le PNG d’altitude (raster-dem) n’est pas affiché tel quel ; MapLibre en fait un hillshade. Le curseur de la feuille règle l’exagération. Le prefetch de zone est autorisé : la licence du registre AWS Open Data est l’attribution Tilezen (pas d’interdiction de copie ; joerd#223 et joerd#228). Crédit dédié lorsque l’ombrage est visible.

## [1.44.0] — 2026-11-22

### Ajouté

- PC et Android : surcouche MBTiles raster locale dans la feuille de fond. Interrupteur et opacité par fichier, plusieurs surcouches en même temps, dessinées sous les objets. Le plafond de cache commun compte ces fichiers.

## [1.43.0] — 2026-11-22

### Ajouté

- PC et Android : si le fond choisi est un IGN et que le centre de la vue sort de l’emprise Géoplateforme (métropole et DROM), la carte affiche EOx Cloudless et son attribution. Le choix manuel EOx ou OpenFreeMap n’est pas remplacé. Rentrer dans l’emprise restaure l’IGN choisi.

## [1.42.0] — 2026-11-22

### Ajouté

- PC et Android : fond rue OpenFreeMap, style MapLibre liberty, dans la même feuille de fond. Attribution OpenFreeMap, OpenMapTiles et OpenStreetMap. Affichage en direct : pas de prefetch de zone, le cache image ne stocke pas le vecteur.

## [1.41.0] — 2026-11-22

### Changé

- PC : la carte dans la fenêtre utilise MapLibre GL JS. Leaflet n’est plus chargé. Les fonds Plan IGN, Ortho IGN et EOx Cloudless restent servis par le serveur local. Les objets, la sélection et la mesure restent au-dessus du fond.

## [1.40.0] — 2026-11-22

### Ajouté

- Android et Python : fond EOx Cloudless 2020, choisi à la main dans la feuille du bouton de fond (Plan IGN, Ortho IGN, EOx). L’attribution affichée est celle d’EOx quand ce fond est actif.
- Le prefetch de zone est refusé pour EOx. L’affichage reste en direct, une tuile à la fois. Le fichier entre dans le plafond partagé. Conditions lues : https://cloudless.eox.at/documentation/faq (pas de lot groupé sur l’hôte public ; les packs hors ligne relèvent de la licence commerciale).

## [1.39.1] — 2026-11-22

### Corrigé

- Android et Python : le plafond de tuiles affiché limite la somme plan + ortho. La tuile la plus ancienne des deux fichiers part en premier. La jauge et le vidage restent au même endroit.

## [1.39.0] — 2026-11-22

### Changé

- Android et Python : le fond actif est `ign-plan` ou `ign-ortho`. L’attribution affichée vient de la clé `map_attr_ign`. Le bouton PC nomme l’autre fond (Plan IGN / Ortho IGN).

## [1.38.0] — 2026-11-22

### Changé

- Android : la page de connexion Bluetooth descend sous la barre d’état et au-dessus de la navigation. Les instructions sont au vouvoiement, les boutons sont ceux de l’app, la version et une courte présentation s’affichent.

## [1.37.0] — 2026-11-22

### Ajouté

- Android et Python : accepter de rejoindre une campagne annoncée lance la récupération tout seul. L'annonce part d'abord, le sync complet au tic radio suivant (pas une rafale). Le bouton Récupérer reste pour un rattrapage. Si le quota ou la limite d'émission bloque, le message le dit.

## [1.36.5] — 2026-11-21

### Corrigé

- Android et Python : la colonne Reçu compte les objets reçus du voisin et reste affichée. Elle ne reste plus sur « — » tant qu’une récupération n’est pas lancée, et la fin de récupération ne l’efface plus.

## [1.36.4] — 2026-11-21

### Corrigé

- Android et Python : le compteur Envoyé (acquittés / émis) cumule les ACK et les trames d’inventaire. Une trame suivante, souvent plus courte, ne remet plus le nombre à un chiffre plus bas.

## [1.36.3] — 2026-11-21

### Corrigé

- Android : un nœud entendu sur le canal actif apparaît dans État, comme sur Python. La base du radio compte (le canal 0, souvent omis, est le canal par défaut) et un paquet déjà déchiffré reste sur son index, même si un hash vaut 0.

## [1.36.2] — 2026-11-21

### Corrigé

- Android : le viseur du rail et Centrer dans la fiche visent le nœud local s’il a une position, sinon le nœud affiché qui en a une. Plus de cadrage sur un waypoint, un chemin ou une zone. Le PC ne change pas.

## [1.36.1] — 2026-11-21

### Corrigé

- Android et PC : le bandeau et les libellés du canal actif suivent le canal primaire du nœud, relu à la connexion et quand la config canaux change. Le nom vient du champ `settings.name` de ce canal. On ne reste plus sur l’index 1 ni sur un « privé » générique quand le canal a un nom.

## [1.36.0] — 2026-11-21

### Changé

- Android : en mode Point et en mode Chemin, plus de réticule. La touche pose le point ou le sommet à l’endroit du doigt. La série de points (mode ouvert, Terminer, compteur) et le tracé de chemin restent. Zone et Mesure gardent le réticule au centre. Le PC ne change pas.

## [1.35.3] — 2026-11-21

### Corrigé

- Android : dans l’écran État, l’intitulé de colonne « Carte » (oui/non) devient « Trace ». Le oui/non et le basculement restent les mêmes : nœud local toujours oui, non cliquable ; les autres incluent ou retirent leur trace du mode Mission Multi.

## [1.35.2] — 2026-11-21

### Corrigé

- Android : la jauge du cache tuiles (plan + ortho) se relit à l’ouverture du tiroir Outils. Elle suit déjà la fin d’un Prefetch et le vidage du cache. Le bouton Rafraîchir, qui ne relisait que cette taille, est retiré. Prefetch, plafond et LRU inchangés.

## [1.35.1] — 2026-11-21

### Corrigé

- Android : depuis Outils → Nœuds, un bouton Retour reste visible même si le scan ne trouve rien. Le bouton, le geste et la touche Retour ferment cette page et rouvrent le tiroir Outils. Le scan et la connexion ne changent pas.

## [1.35.0] — 2026-11-21

### Changé

- Android : tiroir Outils en trois sections (campagne et objets, liaison radio et diagnostic, cache hors-ligne). Le canal, la campagne active, le fond de carte et le journal quittent ce tiroir. Limite de cache en un seul contrôle 200 / 300 / 500 Mo. Aide en bas sur plusieurs lignes, tiroir défilable.

### Ajouté

- Android : confirmation avant de couper la liaison depuis Outils. Effacer la campagne et vider le cache restent confirmés, isolés en bas au contour rouge.

## [1.34.0] — 2026-11-21

### Ajouté

- Android et PC : série de points — le mode Point reste ouvert ; chaque clic (PC) ou appui (Android) pose un point séparé, même icône, avec son `object_id` et l’envoi / quota actuels (pas de trame groupée). Compteur de la série. Terminer, ou Échap sur PC, ferme la série.

## [1.33.0] — 2026-11-21

### Ajouté

- Android et PC : pacing TX tactique selon **région + modem du nœud local** (pas d’EU868 en dur) — intervalle min et hold post-`DUTY_CYCLE_LIMIT` dérivés du profil ; états `ok` / différé / hold ; journal `quota_wait` / `duty_hold` avec `profile=REGION/MODEM` ; notices « envoi différé » vs « limite d'émission » ; statut objet `quota_wait`.

## [1.32.3] — 2026-11-21

### Corrigé

- Android et PC : après `DUTY_CYCLE_LIMIT` (quota EU868), pause des TX tactiques (retry, heal, offer, inventaire) pendant 60 s — plus d’essais empilés qui refusent en boucle ; reprise à 1 paquet / ~5 s. Journal : `Sync tic why=duty_hold` ; bandeau « Limite d'émission radio — pause sync ~Ns ».

## [1.32.2] — 2026-11-21

### Corrigé

- Android : bandeau paysage — badge `!id (MARQUE)` et `CACHE : OK` visibles sur la rangée compacte (comme en portrait, sans ré-empiler).

## [1.32.1] — 2026-11-21

### Corrigé

- Android : bandeau portrait — pastilles GPS/batterie/canal/campagne dans le même FlowRow que le nom et le badge id+marque (plus d’empilement vertical) ; paysage inchangé.

## [1.32.0] — 2026-11-21

### Changé

- Android : bandeau haut — id nœud et marque matérielle regroupés en un seul badge « !id (MARQUE) » (ex. `!6a594807 (SEEED)`).

## [1.31.0] — 2026-11-21

### Ajouté

- Android et PC : édition des objets tactiques reçus du mesh (plus seulement ceux posés localement) — note, icône de point, géométrie de chemin ; `object_id` figé sur un objet reçu (clé sync `kind`+`object_id`) ; `uuid` d’origine conservé et republish mesh pour mettre à jour les autres postes.

## [1.30.0] — 2026-11-21

### Ajouté

- Android : édition des objets tactiques posés localement (comme le clic droit Modifier du PC) — depuis le détail (tap carte / tableau) : note, identifiant, icône de point ; géométrie d’un chemin via reprise du tracé. Objets reçus du mesh en lecture seule ; type et géométrie point/zone non modifiables.

## [1.29.3] — 2026-11-20

### Corrigé

- Android : rail de droite (boussole, calques, mesure, zoom, centrage, messages) reste visible à gauche de la barre de navigation système en paysage (nav latérale Redmi 3 boutons) comme en portrait / gestes.

## [1.29.2] — 2026-11-20

### Corrigé

- Android : bandeau haut opaque jusqu’au bord (sous heure/encoche), plus de carte au-dessus ; SEEED et CACHE remontés d’une ligne ; bas Pose/Mission/Outils au-dessus de la barre système, fond opaque sans fuite de carte (Pixel 9a, Redmi Note 11).

## [1.29.1] — 2026-11-20

### Corrigé

- Android : plus de bande vide/noire sous la status bar ni au-dessus de la navigation — carte plein écran ; insets chrome limités à `statusBars`/`navigationBars` (sans cumul `safeDrawing`) ; MapView n’applique plus les insets système (Pixel + MIUI).

## [1.29.0] — 2026-11-20

### Corrigé

- Android : bandeau haut et barre bas / attribution IGN respectent les window insets (status + navigation / gestes) sur API 24–36 ; carte reste plein écran derrière.

## [1.28.1] — 2026-11-20

### Corrigé

- Exe Windows windowed : scan Bluetooth ne plante plus sur `sys.stdout.flush()` (`NoneType` — meshtastic) ; `ensure_stdio()` au démarrage et avant le scan.

## [1.28.0] — 2026-11-20

### Ajouté

- Empaquetage Windows PC : script PyInstaller one-folder (`packaging/build_windows.bat`) → `dist/MeshtasticOffline/MeshtasticOffline.exe` ; chemins assets/locale/data compatibles exe gelé. Pas d’Inno Setup dans le dépôt.

## [1.27.0] — 2026-11-20

### Changé

- PC : barre télémétrie appareil découpée en pastilles distinctes (connexion · radio/batterie/air/sauts · GPS), espacée de la barre Bluetooth ; aucun champ retiré.

## [1.26.2] — 2026-11-20

### Changé

- Libellés carte PC + Android : plus de pavé opaque ni cadre — texte fin avec halo / ombre sombre, lisible sur plan clair et ortho ; toujours sous le point, sans découpe ni chevauchement.

## [1.26.1] — 2026-11-20

### Corrigé

- PC : libellés carte — ancrage DivIcon correct (sous le point, plus de découpe) ; texte court ; décalage anti-chevauchement entre voisins ; fond sombre conservé.

## [1.26.0] — 2026-11-20

### Ajouté

- Android : boussole (style cadran + flèche) au-dessus du bascule plan/satellite sur le rail droit ; tourne avec le bearing, tap → nord en haut.
- Android : bouton recentrer en cible ronde (réticule).

### Changé

- Android : le **N** texte quitte le bandeau haut (remplacé par la boussole du rail).
- Tableau Objets densifié (lignes fines, peu d’écart) sur Android et PC ; cases toujours cliquables.

## [1.25.1] — 2026-11-20

### Corrigé

- Libellés objets tactiques et nœuds canal : placés juste **sous** le point (plus à droite).
- Contraste des libellés : fond / halo sombre pour rester lisibles sur fond clair et ortho (PC + Android).

### Ajouté

- Android : référence **N** en haut à droite du bandeau ; tap → carte nord en haut.

## [1.25.0] — 2026-11-20

### Ajouté

- Carte Android + PC : libellés courts permanents à côté des objets tactiques et des nœuds canal.
- Tableau **Objets** de la campagne (nom, type, campagne, position) avec filtre par type ou objet ; les masqués quittent la carte.
- Clic objet → détail (popup PC / dialogue Android).

### Corrigé

- Android : tap objet tactique sans effet ; nœuds canal absents après le fond MapLibre.
- PC : clic objet n’ouvrait le détail qu’en mode Sélect.

## [1.24.0] — 2026-11-20

### Ajouté

- Android (règle 13) : position locale = fix **nœud** si disponible, sinon **GPS téléphone** ; jamais de position inventée.
- Bandeau haut : source GPS visible — pastille satellite + libellé court `Nœud` / `Tél.` / `GPS —` (couleurs distinctes, catalogue FR).

## [1.23.1] — 2026-11-20

### Ajouté

- Règle Cursor 13 : Android — sans fix GPS du nœud Meshtastic, utiliser le GPS du smartphone ; le nœud prime dès qu’il a un fix ; ne jamais inventer une position.

## [1.23.0] — 2026-11-20

### Ajouté

- Fond de carte **live IGN Géoplateforme** (plan PNG + ortho JPEG) sur PC et Android MapLibre — URLs WMTS complètes, **XYZ** (`TILEROW`/`TILECOL` sans flip TMS).
- Android : User-Agent MapLibre `MeshtasticOffline/<version>` via OkHttp ; couche live au-dessus du MBTiles local.

### Changé

- MBTiles local = **repli hors-ligne** (prefetch / import) ; overlays tactiques restent au-dessus du fond.

### Corrigé

- Téléchargement / Prefetch IGN : plus d’inversion TMS erronée qui renvoyait des tuiles vides ou « non téléchargé ».

## [1.22.2] — 2026-11-20

### Corrigé

- PC : import MBTiles — lecture **XYZ et TMS** (essai dual + respect de `metadata.scheme`) ; plus de forçage `scheme=tms` sur un fond externe qui faisait renvoyer 404 / placeholder « Non téléchargée ».
- PC : après Importer, invalidation du cache Leaflet (`?v=`) et recentrage sur `bounds` / zooms du fichier importé ; colonne `accessed_at` ajoutée si absente à l’import.
- Android : Prefetch IGN → `filesDir/mbtiles/plan.mbtiles` enfin lu par MapLibre — URI `mbtiles://` corrigée (trop de `/`), `tileSize` 256, métadonnées TileJSON, fond seulement si payload > 0, rechargement du style après Prefetch.

## [1.22.1] — 2026-11-20

### Ajouté

- Règle Cursor 12 : conformité requêtes tuiles + validation cache (UA versionné, débit, HTTP 200 / Content-Type, pas de cache d’erreurs).

### Corrigé

- PC + Android : plus de prefetch / live massif vers `tile.openstreetmap.org` — préchargement **IGN** seulement ; sans MBTiles → fond neutre, overlays tactiques gardés.
- User-Agent explicite `MeshtasticOffline/<version>` ; refus d’écrire 403/429/5xx/HTML dans le cache.

## [1.22.0] — 2026-11-20

### Ajouté

- Règle Cursor 11 : cartographie open source hors ligne (MapLibre Native, MBTiles/PMTiles, IGN LO 2.0 / OSM / OpenFreeMap) ; contrat de couches GeoJSON partagé (`MapLayers` / `map_layers.py`).
- Android : fond **MapLibre Native** (OpenGL) + MBTiles dans `filesDir/mbtiles` ; overlays métier GeoJSON séparés du fournisseur de tuiles ; attribution discrète.
- PC : sources tuiles **OpenStreetMap** (plan) et **IGN ortho** (Licence Ouverte 2.0) à la place d’Esri ; attribution carte mise à jour.

### Retiré

- Android : dépendance **osmdroid** et tuiles Esri.
- PC : fournisseurs Esri Street / Imagery.

## [1.21.1] — 2026-11-20

### Corrigé

- Android + PC : reste i18n règle 9 — HelpLine / feuilles Pose·Mission·Outils, hints `TacticalViewModel`, fragments `FetchSession`, panneau GPS et tuiles `MapHud` sortis du code vers `strings.xml` / `locale/fr.json`.

## [1.21.0] — 2026-11-20

### Ajouté

- Internationalisation (règles 9–10) : catalogues FR — Android `res/values/strings.xml`, Python `locale/fr.json` + `i18n.py`.
- Chrome, dialogs, états de lien, notices radio et notifs branchés sur les catalogues (repli FR complet).

### Changé

- Contrats partagés Android ↔ PC : sync objets `displayed` / `pending` / `unconfirmed` / `stored` / `received` ; PeerSyncBook `complete` / `partial` / `unknown` / `in_progress` ; campagne par défaut `campaign_default` (plus de mots FR sur le fil / en mémoire).
- Accusés message stockés en codes anglais ; libellés via catalogue.

## [1.20.3] — 2026-11-20

### Corrigé

- Python : première passe codes canoniques + catalogue `i18n.py` / `locale/fr.json` (consolidé dans 1.21.0).

## [1.20.2] — 2026-11-20

### Ajouté

- Règle Cursor 10 : itérations multi-projets (Android + Python) dans `.cursor/rules/workflow-terrain.mdc` — cohérence des contrats partagés, pytest/gradlew avant validation, pas de toucher aux artefacts de build.

## [1.20.1] — 2026-11-20

### Ajouté

- Règle Cursor 9 : internationalisation dans `.cursor/rules/workflow-terrain.mdc` — pas de texte UI en dur ; trames = codes/clés ; repli FR complet ; clés hiérarchiques. Pas d’extraction des chaînes existantes.

## [1.20.0] — 2026-11-20

### Ajouté

- Android : service de premier plan typé `connectedDevice` (`RadioLinkService`) + notif persistante de lien radio (API 34+ / POST_NOTIFICATIONS API 33+).
- Android : `coreLibraryDesugaring` pour `java.time` et API post-24 ; `targetSdk 36` (minSdk 24 inchangé).
- Android : contrôle localisation **système** avant scan BLE (API 24–30).
- Android : `WindowInsets` status/navigation sur le chip haut et la barre d’actions (carte edge-to-edge).
- Règle Cursor 7 : compatibilité Android 7→16 détaillée in situ (desugar, BLE, FGS, insets, cache).

### Changé

- Android : plus de `safeDrawingPadding` global — insets ciblés chip + barre bas pour laisser la carte plein écran.

## [1.19.0] — 2026-11-20

### Ajouté

- Android + PC : ports courts règle 8 — `TelemetryPort` / `AckPort` / `TilePort` (Kotlin) et `Protocol` + adaptateurs Python ; UI/métier passent par ces contrats.
- Android : dispatch RX tactique via `InboundFrames` + `TacticalFrame` sealed (nouveau type = branche dédiée).
- PC : `FrameDispatcher` pour enregistrer les handlers de trames sans ifs dispersés.

## [1.18.3] — 2026-11-20

### Ajouté

- Règle Cursor 8 : SOLID pragmatique (S/O/L/I/D) dans `.cursor/rules/workflow-terrain.mdc` — sans réécrire les règles 1–7.

## [1.18.2] — 2026-11-20

### Ajouté

- PC : colonnes de la table nœuds redimensionnables (glisser le bord d’en-tête) ; largeurs mémorisées.

## [1.18.1] — 2026-11-20

### Corrigé

- PC : barre de défilement de la liste messages toujours visible et contraste fort (poignée verte sur fond sombre).

## [1.18.0] — 2026-11-20

### Ajouté

- Android : version (`versionName` / `BuildConfig`) affichée dans **Outils**.
- PC : version (`__version__`) dans le titre de fenêtre et la boîte **Infos**.

## [1.17.3] — 2026-11-20

### Corrigé

- Android + PC : **Récupérer** — `missing`/heal inventaire soigne aussi les objets `direction=in` (copies reçues) ; sans ça le pair qui n’a que des copies ne renvoyait rien après un `sync_req` perdu.
- Android + PC : repeat récupération (~45 s) = 2ᵉ `sync_req(0)` (plus un inventaire inefficace pour les `in`).
- Android + PC : réponse à `sync_req` = offre (volume) puis objets filetés 1/tic ; catch-up ne saute plus un objet déjà ACK.

## [1.17.2] — 2026-11-20

### Corrigé

- Android + PC : **Récupérer** — `sync_req(0)` (plus `last_sync` qui vidait le catch-up) ; purge des tombstones locaux pour que le LWW accepte à nouveau le vivant du pair ; inventaire reporté au tic ~5 s.

## [1.17.1] — 2026-11-20

### Corrigé

- Android + PC : télémétrie `node_status` sans wantAck mesh (pas de tempête d’ACK radio).
- Android + PC : ACK applicatifs et heal post-offre filetés 1/tic (~5 s), plus de rafale à la RX.
- Android : confirmation avant « Vider » le cache tuiles.

## [1.17.0] — 2026-11-20

### Changé

- Android : **minSdk 24** (Android 7) — Android 6 abandonné (scan BLE nœud Meshtastic non fiable) ; dépendance `org.meshtastic:protobufs-android:2.8.2` ; règle Cursor alignée.

## [1.16.4] — 2026-11-20

### Corrigé

- Android : dépendance `org.meshtastic:protobufs-jvm:2.8.2` à la place de `protobufs` (qui tire `protobufs-android` minSdk 24) — `minSdk` projet reste **23** ; merger Manifest OK.

## [1.16.3] — 2026-11-20

### Ajouté

- Règle Cursor : compatibilité Android 6.0+ (`minSdk 23`) dans `.cursor/rules/workflow-terrain.mdc`.

## [1.16.2] — 2026-11-20

### Corrigé

- Android : compilation — ouverture d’un nœud depuis la feuille État via `openNodeHub` (plus d’affectation sur `hubNum` en `val`).

## [1.16.1] — 2026-11-20

### Ajouté

- PC : bouton **Colonnes** (et menu contextuel sur l’en-tête) pour afficher/masquer Carte, Id, Envoyé, Reçu, Bat, SNR, Âge, Dist, Nom — choix mémorisé.

## [1.16.0] — 2026-11-20

### Ajouté

- PC : colonne **Dist** dans la table nœuds (haversine depuis cette radio ; « — » si GPS manquant).
- Android : feuille **État nœuds** (Outils → État) — carte, id, envoyé, reçu, bat, âge, distance, nom ; distance sur positions connues uniquement.

## [1.15.2] — 2026-11-20

### Ajouté

- Règle Cursor : protocole binaire / télémétrie broadcast / ACK par nœud dans `.cursor/rules/workflow-terrain.mdc`.

## [1.15.1] — 2026-11-20

### Ajouté

- Règles Cursor terrain : `.cursor/rules/workflow-terrain.mdc` (périmètre, séparation UI/radio/carte, cache hors-ligne, UX terrain, noms métier).

## [1.15.0] — 2026-11-20

### Ajouté

- Android + PC : diffusion télémétrie nœud (`PRIVATE_APP` `0x0A`) sur le canal actif — GPS (lat/lon, alt, sats, fix) + batterie (% + tension) en **un** paquet, **1×/min**, via le tic ~5 s (pas de rafale) ; skip si données inchangées ; les voisins affichent position carte + batterie à la réception.

## [1.14.0] — 2026-11-20

### Changé

- Android : `minSdk` **23** (Android 6) — `targetSdk` 35 inchangé ; `connectGatt` branché API 23–25 vs 26+ ; permission localisation pour BLE &lt; 31.

## [1.13.1] — 2026-11-20

### Corrigé

- Android : mesure multi-points — ligne épaisse live toujours du dernier sommet au curseur pendant le pan ; distance à jour (local).
- Android : bannière haut plus basse (polices / pastilles serrées).
- Android : icône GPS = glyphe satellite (vert si fix OK).

## [1.13.0] — 2026-11-20

### Ajouté

- Android : mesure libre sur le rail droit (règle entre fond de carte et zoom) — réticule vert fluo, ligne épaisse live + distance, 2ᵉ touche / valider pour finir (local, sans TX).
- Android : zones en hachures (plus de remplissage plein) avec libellé carte `zone N`.

## [1.12.0] — 2026-11-20

### Ajouté

- Android : pastille GPS nœud sur le chip (icône satellite vert/ambre/gris) ; tap → lat/lon, altitude, sats, fix, vitesse (champs absents = « — ») ; parsing POSITION_APP enrichi.

### Changé

- Android : bannière de statut haut en pleine largeur (fillMaxWidth, hors insets système).

## [1.11.0] — 2026-11-20

### Ajouté

- Android : rail droit icônes (plan/sat, zoom +/− collés, recentrer flèche bleue, bulle textos + badge non lus) ; sheet **Journal Radio** (liste textos + presets tactiques espacés ~5 s).

## [1.10.0] — 2026-11-20

### Ajouté

- Android : HUD adaptatif (WindowSize + orientation) — portrait : chip pleine largeur, canal/campagne sans troncature (FlowRow) ; paysage : chip ultra-compact haut-gauche, barre bas une seule rangée (texto + Pose/Mission/Outils), carte dominante ; cibles 48 dp.

## [1.9.2] — 2026-11-20

### Changé

- Android : chip haut en carte flottante (réf. screenshot) — nom court + id + CONNECTÉ, pastilles batterie `79% (4.18V)` / canal / campagne ▾, ligne SEEED + CACHE: OK ; tension + hwModel depuis NODEINFO/télémétrie.

## [1.9.1] — 2026-11-20

### Changé

- Android : chip haut flottant compact — nœud local, état lien, batterie, canal, campagne (pastilles colorées, peu de hauteur).

## [1.9.0] — 2026-11-20

### Ajouté

- PC : chrome sombre compact (lien BLE, télémétrie, nœuds | carte, campagne, messages) ; **Outils** — espace cache, plafond LRU (200–500 Mo), vider, prefetch zone (progress/annuler).
- PC : `tiles.py` — `used_bytes` / `clear` / `enforce_lru` sur MBTiles (hors thread radio).

## [1.8.1] — 2026-11-20

### Changé

- Android : migration AGP 9 **Kotlin built-in** — retrait de `org.jetbrains.kotlin.android` et des opt-out `android.builtInKotlin` / `android.newDsl` (Sync Android Studio).

## [1.8.0] — 2026-11-20

### Ajouté

- Android : HUD carte tactique — chip haut compact, sheet canal, toasts flottants, rail pouce (Sat/zoom/recentrer/journal), barre Pose + réticule, bas texto + Pose/Mission/Outils.
- Android : cache tuiles offline osmdroid — plafond LRU, espace utilisé / vider (Outils), prefetch zone visible multi-zoom avec progress/annulation (`TileCacheController`).

## [1.7.2] — 2026-11-19

### Corrigé

- PC : mode **Mesure** — les calques tactiques avalaient les clics ; désormais ligne + pastille mètres sur la carte (et barre d’outils).

## [1.7.1] — 2026-11-19

### Corrigé

- PC : distance mesure/chemin restait **0 m** — Leaflet convertissait les points en `LatLng` (accès `[0]`/`[1]` cassé). Normalisation lat/lon + copie avant `polyline`.

## [1.7.0] — 2026-11-19

### Ajouté

- **Distance sur chemins** : longueur totale (et segments si peu nombreux) en mètres — popup carte, compositeur, liste Objets (PC + Android).
- **Mesure libre** : mode carte (bouton Mesure) — clics ≥2 points, distance affichée, Annuler pour effacer ; non enregistré / non mesh (PC + Android).

## [1.6.4] — 2026-11-19

### Ajouté

- Voisin vivant (RX objet tactique) : refile immédiate des objets **non ACK** — 1 paquet tout de suite, suite au tic (~5 s), pas de rafale (PC + Android).

## [1.6.3] — 2026-11-19

### Corrigé

- Réception d’un objet tactique (waypoint, etc.) : rafraîchit l’âge de contact du voisin — PC colonne **Âge**, Android fiche Contact (`lastHeardMs` publié tout de suite).

## [1.6.2] — 2026-11-19

### Corrigé

- Fiches d’aide PC (connexion Bluetooth, liste nœuds Envoyé/Reçu) : blurbs raccourcis pour rester ≤ 220 caractères.

## [1.6.1] — 2026-11-19

### Corrigé

- PC : bascule campagne via le combo — `TacticalSync.clear_outbound()` plantait sur `_moment()` sans argument (`tactical.py`), donc le handler abortait **avant** `set_active` / redraw carte. Les objets des autres campagnes restent en base.

## [1.6.0] — 2026-11-19

### Ajouté

- **Campagnes** (PC + Android) : entité active, objets / inventaire / TX isolés par `campaign_id` ; partage mesh `PRIVATE_APP 0x09` (UUID + nom).
- Campagne : créer (`+`), **Partager**, **Effacer** (confirmé, objets de la campagne + stop TX), bascule combo / offre mesh.
- Journaux rotatifs PC et Android (sans PSK) ; logs tactiques détaillés (kind, coords, ACK, inventaire, motif).
- Logs mesh **ACK/NAK ROUTING** corrélés au TX tactique (PC + Android).
- PC : menus **Mission / Carte / Outils** (chrome carte allégé) ; connexion **Bluetooth** en plus du série.
- Colonnes nœuds **Envoyé** et **Reçu** séparées.

### Changé

- Bascule de campagne = **filtre** carte / sync / TX (objets conservés par campagne, réaffichés au retour) ; file TX stoppée.
- Pace TX tactique : heal / inventaire / tombstones / catch-up — **jamais de rafale** (~1 paquet / 5 s).
- Règle projet : tout changement → bump SemVer + entrée FR dans ce fichier (voir `.cursor/rules/semver-changelog.mdc`).

### Corrigé

- Combo campagne PC : sélection → `set_active` + rafraîchissement carte immédiat (`currentIndexChanged` / `activated`).
- Boutons Campagne PC (`+` / Effacer / Partager) effectivement câblés ; `create_campaign` force une nouvelle ligne.
- Inventaire TX à 0 après bascule ; inventaire / ACK plus bloqués par le filtre campagne (pastille Envoyé).
- Déduplication des campagnes homonymes (id puis nom) PC + Android.
- Android : `TacticalFrame?` nullable ; alignement bascule campagne sur le filtre PC.
- Divers sync canal / BLE (hash canal firmware, drain/reconnect, renvoi lent après 3 essais).

## [1.5.0] — 2026-11-17

### Ajouté

- Liste nœuds PC : colonnes **Sync** (complet / partiel / inconnu / en cours), **bat**, **SNR**, **contact** (âge) ; filtre **Canal** unique pour liste + carte + envois tactiques / Mission.
- Pastille sync par nœud basée sur inventaire / offre / récupération (`PeerSyncBook`) ; fiche nœud Android affiche aussi le statut Sync.

## [1.4.0] — 2026-11-17

### Ajouté

- **Fiche nœud** (PC + Android) au clic/tap : Suivi, Trace/Effacer/→ Chemin, infos (contact, bat, SNR, distance), historique + DM, Rally, Multi, centrer sans suivi.

## [1.3.0] — 2026-11-17

### Changé

- Android : UX **carte-first** — chrome bas compact (texto + Pose / Mission / Outils), sheets pour Mission/dessin/radio ; carte edge-to-edge.

## [1.2.0] — 2026-11-17

### Ajouté

- PC : tooltips Mission/carte + panneau **Aide** (F1 / bouton « ? ») avec fiches courtes par feature (`help_cards.py`).
- PC : **plein écran carte** (F11 / bouton) — masque nœuds/messages/chrome, garde Mission, sortie immédiate Esc ou « Quitter plein écran ».

## [1.1.0] — 2026-11-17

### Ajouté

- Panneau **Mission** unique (PC + Android) : suivi nœud sélectionné, bounds nœuds+objets+marge ~12 %, throttle, pan → pause / Reprendre.
- Trace historisée (échantillonnage >20 m), Effacer, conversion en chemin tactique mesh.
- Pack terrain : alertes proximité/zone, breadcrumb multi-nœuds, rally + ETA, nuit/gros boutons, précharge tuiles bbox, replay trace, distance+dernier contact, verrou anti-touche.
- Modules `mission.py` / `MissionLogic.kt` + tests unitaires (bounds, sampling, alertes, clip chemin).

## [1.0.0] — 2026-11-17

### Ajouté

- Client PC PySide6 : carte Leaflet offline (MBTiles, préchargement borné, fond plan / satellite), UX map-first, nœuds, messages, objets tactiques.
- Application Android Compose : BLE GATT Meshtastic, carte osmdroid, messages + notifications, canaux, insets edge-to-edge (Pixel / barres système).
- Protocole tactique port privé 256 : point (`0x01`), zone (`0x02`), ACK (`0x03`), inventaire (`0x04`), offre (`0x05`), chemin (`0x06`), enregistrement daté (`0x07`), sync_req (`0x08`).
- Robustesse radio : retries ACK, inventaire / récupération, tombstones, LWW par `updated_at`, file d’attente GATT write-with-response, poll FromRadio, déchiffrement canal AES-CTR.

[1.9.1]: ./VERSION
[1.9.0]: ./VERSION
[1.8.1]: ./VERSION
[1.8.0]: ./VERSION
[1.7.2]: ./VERSION
[1.7.1]: ./VERSION
[1.7.0]: ./VERSION
[1.6.4]: ./VERSION
[1.6.3]: ./VERSION
[1.6.2]: ./VERSION
[1.6.1]: ./VERSION
[1.6.0]: ./VERSION
[1.5.0]: ./VERSION
[1.4.0]: ./VERSION
[1.3.0]: ./VERSION
[1.2.0]: ./VERSION
[1.1.0]: ./VERSION
[1.0.0]: ./VERSION
