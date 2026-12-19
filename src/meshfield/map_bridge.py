# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Bridges carte ↔ fenêtre : clics MapLibre relayés vers MainWindow.

Extraits de main.py — l'API exposée à la WebView est construite par
introspection (map_webview._bridge_apis) : seuls les noms de méthodes
comptent, pas le module qui les définit.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal, Slot


class MapBridge(QObject):
    """Reçoit les clics de la carte sur le fil de la fenêtre."""

    def __init__(self, host: QObject) -> None:
        super().__init__(host)
        self._host = host

    @Slot(float, float)
    def placePoint(self, lat: float, lon: float) -> None:
        self._host._prompt_waypoint(float(lat), float(lon))

    @Slot(float, float, int)
    def placeSeriesPoint(self, lat: float, lon: float, icon: int) -> None:
        self._host._place_series_point(float(lat), float(lon), int(icon))

    @Slot()
    def finishPointSeries(self) -> None:
        self._host._finish_point_series()

    @Slot(bool)
    def notePointSeries(self, active: bool) -> None:
        self._host._note_point_series(bool(active))

    @Slot(str)
    def commitZone(self, raw: str) -> None:
        self._host._prompt_polygon(raw)

    @Slot(str)
    def commitRoute(self, raw: str) -> None:
        self._host._prompt_route(raw)

    @Slot(str, int, int, str, str, str)
    def publishDraft(
        self, kind: str, object_id: int, icon: int, note: str, raw: str, uuid_value: str = ""
    ) -> None:
        self._host._publish_draft(kind, int(object_id), int(icon), note, raw, uuid_value)

    @Slot(str, int)
    def deleteTactical(self, kind: str, object_id: int) -> None:
        self._host._forget_tactical([(kind, int(object_id))])

    @Slot(str)
    def deleteSelection(self, raw: str) -> None:
        self._host._forget_selection(raw)

    @Slot()
    def deleteAll(self) -> None:
        self._host._forget_all_tactical()

    @Slot()
    def undoDelete(self) -> None:
        self._host._undo_tactical_delete()

    @Slot()
    def dropUndo(self) -> None:
        self._host._drop_tactical_undo()

    @Slot(str, int)
    def armEdit(self, kind: str, object_id: int) -> None:
        self._host._arm_edit(kind, int(object_id))

    @Slot(str)
    def openNode(self, node_id: str) -> None:
        self._host._open_node_on_map(node_id)

    @Slot(str, str, str)
    def nodeHub(self, action: str, node_id: str, text: str = "") -> None:
        self._host._node_hub_action(str(action), str(node_id), str(text or ""))

    @Slot()
    def missionPan(self) -> None:
        self._host._mission_pan()

    @Slot(float, float)
    def viewMoved(self, lat: float, lon: float) -> None:
        self._host._on_view_moved(float(lat), float(lon))

    @Slot()
    def missionUnlock(self) -> None:
        self._host._mission_set_lock(False)


class PreloadBridge(QObject):
    """Relaye le fil de téléchargement vers le fil de la fenêtre."""

    progress = Signal(int, int)
    finished = Signal(bool, str)
