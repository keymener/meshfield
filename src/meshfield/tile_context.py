# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Contexte tuiles/cartes regroupé hors de l'UI (extrait de main.py).

``TileRuntime`` porte l'état cartes : stores MBTiles, overlays, serveur
local de tuiles, basemap courant, hillshade et préchargement. ``MainWindow``
y accède via des propriétés déléguées : les accès ``self._x`` existants
(méthodes métier, tests) sont préservés à l'identique, et les assignments
de ``__init__`` passent par les setters dans le même ordre qu'avant.

Note Qt : ``_progress`` (QProgressDialog) et ``_preload_bridge`` restent dans
MainWindow car ce sont des widgets/objets Qt parentés à la fenêtre.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from meshfield.tiles import LocalTileServer, TileStore


@dataclass
class TileRuntime:
    """État cartes/tuiles partageable et testable sans fenêtre Qt."""
    tile_max_bytes: int = 0
    tile_stores: dict[str, TileStore] = field(default_factory=dict)
    overlays: list[dict] = field(default_factory=list)
    overlay_stores: dict[str, TileStore] = field(default_factory=dict)
    basemap: str = ""
    view_lat: float = 0.0
    view_lon: float = 0.0
    shown_basemap: str = ""
    tiles: TileStore | None = None
    server: LocalTileServer | None = None
    hillshade_visible: bool = False
    hillshade_opacity: int = 50
    preloading: bool = False
    cancel_preload: threading.Event = field(default_factory=threading.Event)
    preload_thread: threading.Thread | None = None
