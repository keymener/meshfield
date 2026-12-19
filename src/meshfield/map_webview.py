# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Carte MapLibre via WebView2 (Edge système) — facade sans Qt WebEngine."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from meshfield.i18n import t

log = logging.getLogger("meshfield.map_webview")

# Méthodes JS → Python (miroir de MapBridge / ancien QWebChannel "tact").
BRIDGE_METHODS: tuple[str, ...] = (
    "placePoint",
    "placeSeriesPoint",
    "finishPointSeries",
    "notePointSeries",
    "commitZone",
    "commitRoute",
    "publishDraft",
    "deleteTactical",
    "deleteSelection",
    "deleteAll",
    "undoDelete",
    "dropUndo",
    "armEdit",
    "openNode",
    "nodeHub",
    "missionPan",
    "viewMoved",
    "missionUnlock",
)

WEBVIEW2_BOOTSTRAP_URL = (
    "https://developer.microsoft.com/microsoft-edge/webview2/#download-section"
)


def _bridge_apis(bridge: QObject) -> dict[str, Callable[..., Any]]:
    apis: dict[str, Callable[..., Any]] = {}
    for name in BRIDGE_METHODS:
        method = getattr(bridge, name, None)
        if callable(method):
            apis[name] = method
    return apis


class MapWebView(QWidget):
    """Conteneur carte : WebView2 si disponible, sinon message d'erreur."""

    loadFinished = Signal(bool)
    initFailed = Signal(str)

    def __init__(
        self,
        bridge: QObject,
        *,
        user_agent: str,
        parent: QWidget | None = None,
        user_data_folder: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("mapWebView")
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self._ready = False
        self._inner: Any = None
        self._fallback: QLabel | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        try:
            from qtwebview2 import QtWebView2Widget
        except Exception as exc:  # noqa: BLE001 — import / runtime manquant
            self._show_fallback(str(exc))
            return

        try:
            self._inner = QtWebView2Widget(
                parent=self,
                user_agent=user_agent,
                background_color="#000000",
                context_menus=False,
                debug=False,
                lazyload=True,
                js_apis=_bridge_apis(bridge),
                user_data_folder=user_data_folder,
                handle_new_window=True,
            )
        except Exception as exc:  # noqa: BLE001
            self._show_fallback(str(exc))
            return

        self._inner.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        layout.addWidget(self._inner, 1)
        self._inner.bridge.initialization_done.connect(self._on_init_done)
        self._inner.bridge.domContentLoaded.connect(self._on_dom_ready)
        self._sync_timer = QTimer(self)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.setInterval(50)
        self._sync_timer.timeout.connect(self._sync_geometry_now)

    def _show_fallback(self, detail: str) -> None:
        log.error("WebView2 indisponible: %s", detail)
        self._fallback = QLabel(t("map_webview_missing", detail=detail))
        self._fallback.setWordWrap(True)
        self._fallback.setObjectName("mapFallback")
        self.layout().addWidget(self._fallback, 1)
        self.initFailed.emit(detail)
        QTimer.singleShot(0, lambda: self.loadFinished.emit(False))

    @Slot(bool, str)
    def _on_init_done(self, success: bool, error_message: str) -> None:
        if success:
            self._apply_dock_fill()
            QTimer.singleShot(0, self.schedule_sync)
            return
        msg = error_message or "initialisation WebView2 échouée"
        log.error("WebView2 init: %s", msg)
        self.initFailed.emit(msg)
        self.loadFinished.emit(False)

    def _apply_dock_fill(self) -> None:
        """Le contrôle WinForms remplit son HWND — sans SetWindowPos (couvrait la TopBar)."""
        native = getattr(self._inner, "_webview", None) if self._inner else None
        if native is None:
            return
        try:
            from System.Windows.Forms import DockStyle  # type: ignore[import-not-found]

            native.Dock = DockStyle.Fill
        except Exception as exc:  # noqa: BLE001
            log.debug("Dock Fill WebView2: %s", exc)

    @Slot()
    def _on_dom_ready(self) -> None:
        self._ready = True
        self.loadFinished.emit(True)
        self.schedule_sync()

    def set_url(self, url: str) -> None:
        if self._inner is None:
            return
        self._inner.load_url(url)

    def run_js(self, script: str, callback: Callable[[Any], None] | None = None) -> None:
        if self._inner is None or not self._ready:
            if callback is not None:
                callback(None)
            return
        if callback is None:
            self._inner.evaluate_js(script)
            return

        def _wrap(result: dict) -> None:
            if result.get("success"):
                callback(result.get("result"))
            else:
                log.warning("JS carte: %s", result.get("error"))
                callback(None)

        body = script.strip().rstrip(";")
        self._inner.evaluate_js(f"return ({body});", _wrap)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.schedule_sync()

    def showEvent(self, event) -> None:  # noqa: ANN001 — signature Qt
        super().showEvent(event)
        self.schedule_sync()

    def schedule_sync(self) -> None:
        """À appeler après tout changement de layout voisin (onglet, panneau)."""
        if self._inner is None:
            return
        if not hasattr(self, "_sync_timer"):
            return
        self._sync_timer.start()

    @Slot()
    def _sync_geometry_now(self) -> None:
        """Ne touche pas au HWND Win32 : Qt gère createWindowContainer.
        On force seulement le layout Qt + map.resize() MapLibre.
        """
        if self._inner is None:
            return
        container = getattr(self._inner, "_container", None)
        if container is not None:
            try:
                container.setMinimumSize(0, 0)
                container.updateGeometry()
                container.update()
            except Exception as exc:  # noqa: BLE001
                log.debug("sync container: %s", exc)
        self._inner.updateGeometry()
        self._inner.update()
        if self._ready:
            self._inner.evaluate_js(
                "try { if (typeof map !== 'undefined' && map && map.resize) map.resize(); } catch (e) {}"
            )

    @property
    def is_available(self) -> bool:
        return self._inner is not None
