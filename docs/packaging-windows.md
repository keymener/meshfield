# Windows packaging (PC Python)

## Product

- PyInstaller one-folder directory: `dist/MeshField/`
- Executable: `dist/MeshField/MeshField.exe`
- User data (MBTiles, logs, store): `dist/MeshField/data/` (created at launch)
- Compatibility: if this folder does not exist but `dist/MeshtasticOffline/data/` exists,
  the old folder is reused to preserve the previous installation's data.

No Inno Setup script in this repository: the exe (folder) is enough for sideload.

## Target machine prerequisites

- Windows 10/11 x64
- **Microsoft Edge WebView2 Runtime** (Evergreen) — already present on most recent
  Windows 10/11. Otherwise install the bootstrapper:
  https://developer.microsoft.com/microsoft-edge/webview2/#download-section

The map (MapLibre) runs in WebView2; Qt WebEngine is **no longer** packaged
(target size < ~150 MB excluding tiles in `data/`).

## Build prerequisites

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Deps: `meshtastic`, `PySide6-Essentials`, `qtwebview2` (not `PySide6` Addons /
WebEngine).

## Build

From the repository root:

```bat
packaging\build_windows.bat
```

The script installs `pyinstaller` into `.venv` if needed, then runs the spec
`packaging/meshfield.spec`.

## Notes

- One-folder rather than one-file: native binaries (pythonnet / WebView2 host) and
  map assets next to the exe.
- The spec **excludes** Qt WebEngine, QML, Quick3D, Designer, Pdf, etc.; no
  `collect_all(PySide6)`.
- Do not version `dist/` nor `packaging/work/` (gitignore).
- The exe is windowed (`console=False`): `ensure_stdio()` provides stdout/stderr
  for the meshtastic BLE scan.
- WebView2 user profile: `data/webview2/` next to the exe (or under the app
  data folder).
