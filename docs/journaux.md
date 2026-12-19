# Journaux de logs (PC + Android)

Diagnostiquer radio, sync tactique et envoi de mensajes **sans exposer les secrets** (PSK / clés).

Après le rebrand **MeshField**, les nouveaux journaux sont `meshfield.log` et le tag Logcat
`MeshField`. Si seul l’ancien journal existe (`meshtastic-offline.log` sur PC ou `tactique.log`
sur Android), il est repris ; dès que le nouveau fichier existe, il devient prioritaire.

## PC (Python)

### Où

| Élément | Emplacement |
|---|---|
| Fichier courant | `data/logs/meshfield.log` (sous la racine du dépôt) |
| Rotations | `meshfield.log.1` … `.5` (≈ 1 Mo chacun) |
| Console | stderr, niveau **WARNING** et plus (le détail reste dans le fichier) |

`data/` est déjà ignoré par git.

### Activer / niveau

Les journaux démarrent **automatiquement** avec `lancer.bat` / `python -m meshfield`.

```bat
set MESHFIELD_LOG_LEVEL=DEBUG
lancer.bat
```

Niveaux : `DEBUG` | `INFO` (défaut) | `WARNING` | `ERROR`.

Fichier alternatif :

```bat
set MESHFIELD_LOG_FILE=C:\Temp\mesh.log
```

Les anciennes variables `MESHTASTIC_LOG_FILE` et `MESHTASTIC_LOG_LEVEL` restent acceptées
lorsque les nouvelles variables `MESHFIELD_LOG_FILE` et `MESHFIELD_LOG_LEVEL` ne sont pas définies.

### Contenu typique

- Connexion / déconnexion **série** ou **BLE**, scan BLE
- TX / RX **texto** (canal, destinataire, longueur, aperçu tronqué)
- TX / RX **tactique** (INFO lisible) : `frame`, `kind#id`, coords point, `pts=N`, inventaire `count=`, ACK cible, `hop`, `why=retry|heal|ack_reply|…`
- TX tactique : `mesh_id=… wantAck=1` (id paquet mesh pour corréler la livraison radio)
- Accusés **ROUTING** wantAck : `RX routing id=… matched=… reason=… from=… | TX tactique …`
- Même ligne en **DEBUG** plus verbeuse : auteur, note, crc, liste items inventaire
- Sync tic (`why=retry|heal|inventory…`)

Exemple INFO :

```text
TX tactique object waypoint#12 @48.85000,2.35000 ch=0 hop=3 bytes=42 why=publish mesh_id=123456 wantAck=1
RX routing id=123456 matched=True reason=NONE dest=^all from=!a1b2c3d4 | TX tactique object waypoint#12 …
RX tactique object waypoint#12 @48.85000,2.35000 ch=0 peer=!a1b2c3d4 hop=2/3 bytes=42
TX tactique ack waypoint#12 ch=0 hop=3 bytes=8 why=ack_reply mesh_id=789 wantAck=1
```

Si le PC reste en `why=retry` sans confirmation : regarder côté Android un
`Drop PRIVATE_APP ch=… actif=…` (hash RF pris pour un index) ou une trame
illisible ; côté PC un `ACK ignoré … why=crc_mismatch`.

### Ouvrir depuis l’app

Menu **Outils → Journal** (PC) : aperçu des dernières lignes + **Ouvrir le dossier**.

## Android

### Où

| Élément | Emplacement |
|---|---|
| Fichier | `/data/data/<package>/files/logs/meshfield.log` (stockage app privé) |
| Rotations | `meshfield.log.1`, `meshfield.log.2` (≈ 512 Ko) |
| Logcat | tag **`MeshField`** |

### Activer / consulter

Toujours actif dès le lancement de l’app.

- **Dans l’app** : menu **⋯ / Outils → Journal** (chemin + dernières lignes).
- **Logcat** (USB / Android Studio) :

```bat
adb logcat -s MeshField
```

Copie du fichier (appareil rooté ou `run-as` selon build) :

```bat
adb shell run-as org.meshfield.app cat files/logs/meshfield.log
```

(Le `applicationId` exact est celui du module `android/app`.)

### Contenu typique

- Comme le PC : TX tactique avec `mesh_id=… wantAck=1`
- `RX routing id=… matched=… reason=NONE|GOT_NAK|… | TX tactique …` (ACK/NAK mesh wantAck)
- Drop canal / ACK affichage app (PRIVATE_APP), distincts du routing radio

## Secrets

Les motifs `psk=…`, `password:…`, `private_key=…`, etc. sont **masqués** (`[redacted]`) dans PC et Android. Ne jamais coller une clé canal dans un ticket : joindre le fichier journal tel quel.
