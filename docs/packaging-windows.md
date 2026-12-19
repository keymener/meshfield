# Empaquetage Windows (PC Python)

## Produit

- Dossier one-folder PyInstaller : `dist/MeshField/`
- Exécutable : `dist/MeshField/MeshField.exe`
- Données utilisateur (MBTiles, logs, store) : `dist/MeshField/data/` (créé au lancement)
- Compatibilité : si ce dossier n’existe pas mais que `dist/MeshtasticOffline/data/` existe,
  l’ancien dossier est réutilisé pour conserver les données de l’installation précédente.

Pas de script Inno Setup dans ce dépôt : l’exe (dossier) suffit pour un sideload.

## Prérequis machine cible

- Windows 10/11 x64
- **Runtime Microsoft Edge WebView2** (Evergreen) — déjà présent sur la plupart des
  Windows 10/11 récents. Sinon installer le bootstrapper :
  https://developer.microsoft.com/microsoft-edge/webview2/#download-section

La carte (MapLibre) tourne dans WebView2 ; Qt WebEngine n’est **plus** emballé
(objectif taille &lt; ~150 Mo hors tuiles dans `data/`).

## Prérequis build

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Deps : `meshtastic`, `PySide6-Essentials`, `qtwebview2` (pas `PySide6` Addons /
WebEngine).

## Build

Depuis la racine du dépôt :

```bat
packaging\build_windows.bat
```

Le script installe `pyinstaller` dans `.venv` si besoin, puis lance le spec
`packaging/meshfield.spec`.

## Notes

- One-folder plutôt que one-file : binaires natifs (pythonnet / WebView2 host) et
  assets carte voisins de l’exe.
- Le spec **exclut** Qt WebEngine, QML, Quick3D, Designer, Pdf, etc. ; pas de
  `collect_all(PySide6)`.
- Ne pas versionner `dist/` ni `packaging/work/` (gitignore).
- L’exe est windowed (`console=False`) : `ensure_stdio()` fournit stdout/stderr
  pour le scan BLE meshtastic.
- Profil WebView2 utilisateur : `data/webview2/` à côté de l’exe (ou sous le
  dossier data de l’app).
