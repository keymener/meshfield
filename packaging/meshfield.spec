# -*- mode: python ; coding: utf-8 -*-
# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Spec PyInstaller — dossier one-folder (WebView2 système, sans Qt WebEngine)."""

from __future__ import annotations

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
ASSETS = SRC / "meshfield" / "assets"
LOCALE = SRC / "meshfield" / "locale"

datas = [
    (str(ASSETS), "meshfield/assets"),
    (str(LOCALE), "meshfield/locale"),
    (str(ROOT / "VERSION"), "."),
]
binaries: list = []
hiddenimports: list[str] = [
    "meshfield",
    "meshfield.main",
    "meshfield.i18n",
    "meshfield.paths",
    "meshfield.tiles",
    "meshfield.radio",
    "meshfield.store",
    "meshfield.tactical",
    "meshfield.mission",
    "meshfield.ports",
    "meshfield.applog",
    "meshfield.help_cards",
    "meshfield.map_layers",
    "meshfield.map_webview",
    "meshfield.theme",
    "meshfield.object_map_filter",
    "meshfield.node_panel",
    "qtwebview2",
    "pythonnet",
    "clr",
]

# Pas de collect_all(PySide6) : trop large (WebEngine/QML). Extras ciblés.
for pkg in ("meshtastic", "qtwebview2", "bleak", "serial"):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
        datas += pkg_datas
        binaries += pkg_binaries
        hiddenimports += pkg_hidden
    except Exception as exc:  # noqa: BLE001 — build doit rester explicite
        print(f"collect_all({pkg}) ignore: {exc}", file=sys.stderr)

# Modules PySide6 réellement importés par l'app (Essentials).
hiddenimports += [
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "PySide6.QtNetwork",
    "PySide6.QtSvg",
    "shiboken6",
]

# Modules Qt inutiles / WebEngine — exclus du bundle.
excludes = [
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickControls2",
    "PySide6.QtQuickWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DExtras",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtDesigner",
    "PySide6.QtUiTools",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtGraphs",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtPositioning",
    "PySide6.QtLocation",
    "PySide6.QtSensors",
    "PySide6.QtSerialBus",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtWebSockets",
    "PySide6.QtWebView",
    "PySide6.QtTest",
]

a = Analysis(
    [str(ROOT / "lancer.py")],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MeshField",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MeshField",
)
