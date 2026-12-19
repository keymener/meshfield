# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Contrat de couches carte partagé Android ↔ Python (hors fournisseur de tuiles)."""

from __future__ import annotations

import json
from pathlib import Path

# Identifiants stables des sources / couches métier (GeoJSON-style).
LAYER_NODES = "layer_nodes"
LAYER_TELEMETRY = "layer_telemetry"
LAYER_WAYPOINTS = "layer_waypoints"
LAYER_ZONES = "layer_zones"
LAYER_ROUTES = "layer_routes"
LAYER_DRAFT = "layer_draft"
LAYER_MEASURE = "layer_measure"
LAYER_TRACES = "layer_traces"

SOURCE_NODES = "source_nodes"
SOURCE_TELEMETRY = "source_telemetry"
SOURCE_WAYPOINTS = "source_waypoints"
SOURCE_ZONES = "source_zones"
SOURCE_ROUTES = "source_routes"
SOURCE_DRAFT = "source_draft"
SOURCE_MEASURE = "source_measure"
SOURCE_TRACES = "source_traces"

# Attribution discrète — production / prefetch : IGN (règle 12).
ATTR_OSM = "© OpenStreetMap"
ATTR_OPENFREEMAP = "© OpenFreeMap · OpenStreetMap"
ATTR_IGN = "© IGN · Licence Ouverte 2.0"
ATTR_DEFAULT = ATTR_IGN

# Fonds affichés. Bascule manuelle. Pas de repli auto.
BASEMAP_IGN_PLAN = "ign-plan"
BASEMAP_IGN_ORTHO = "ign-ortho"
BASEMAP_EOX = "eox-cloudless"
BASEMAP_OPENFREEMAP = "openfreemap"
# Style public figé : Liberty. Pas le PNG natural-earth.
# https://openfreemap.org/quick_start/
OPENFREEMAP_STYLE = "https://tiles.openfreemap.org/styles/liberty"
_ATTR_KEY_IGN = "map_attr_ign"
_ATTR_KEY_EOX = "map_attr_eox"
_ATTR_KEY_OPENFREEMAP = "map_attr_openfreemap"

BASEMAP_CATALOG: dict[str, dict[str, str]] = {
    BASEMAP_IGN_PLAN: {
        "id": BASEMAP_IGN_PLAN,
        "role": "basemap",
        "type": "raster",
        "attribution_key": _ATTR_KEY_IGN,
        "label_key": "map_source_ign_plan",
    },
    BASEMAP_IGN_ORTHO: {
        "id": BASEMAP_IGN_ORTHO,
        "role": "basemap",
        "type": "raster",
        "attribution_key": _ATTR_KEY_IGN,
        "label_key": "map_source_ign_ortho",
    },
    BASEMAP_EOX: {
        "id": BASEMAP_EOX,
        "role": "basemap",
        "type": "raster",
        "attribution_key": _ATTR_KEY_EOX,
        "label_key": "map_source_eox",
    },
    BASEMAP_OPENFREEMAP: {
        "id": BASEMAP_OPENFREEMAP,
        "role": "basemap",
        "type": "vector",
        "source": OPENFREEMAP_STYLE,
        "attribution_key": _ATTR_KEY_OPENFREEMAP,
        "label_key": "map_source_openfreemap",
    },
}


def basemap_spec(basemap_id: str) -> dict[str, str]:
    """Fiche du fond. Un id hors catalogue retombe sur le plan IGN."""
    return BASEMAP_CATALOG.get(str(basemap_id or ""), BASEMAP_CATALOG[BASEMAP_IGN_PLAN])


def attribution_key(basemap_id: str) -> str:
    """Clé i18n du crédit du fond actif — pas le texte affiché."""
    return basemap_spec(basemap_id)["attribution_key"]


def label_key(basemap_id: str) -> str:
    return basemap_spec(basemap_id)["label_key"]


def basemap_ids() -> list[str]:
    """Ordre de la feuille : Plan IGN, Ortho IGN, EOx, rue OpenFreeMap."""
    return list(BASEMAP_CATALOG)


def bulk_ok(basemap_id: str) -> bool:
    """Lot de zone autorisé seulement pour les deux IGN (Licence Ouverte).

    OpenFreeMap : le style liberty est du vecteur. Le lot image ne le stocke pas.
    """
    current = basemap_spec(basemap_id)["id"]
    return current in {BASEMAP_IGN_PLAN, BASEMAP_IGN_ORTHO}


_IGN_AREAS: list[dict[str, float | str]] | None = None


def _ign_areas() -> list[dict[str, float | str]]:
    global _IGN_AREAS
    if _IGN_AREAS is None:
        path = Path(__file__).with_name("ign_coverage.json")
        payload = json.loads(path.read_text(encoding="utf-8"))
        _IGN_AREAS = list(payload["areas"])
    return _IGN_AREAS


def ign_covers(lat: float, lon: float) -> bool:
    """Vrai si le point tombe dans une étendue IGN écrite (métropole ou DROM)."""
    for area in _ign_areas():
        if float(area["south"]) <= lat <= float(area["north"]) and float(area["west"]) <= lon <= float(area["east"]):
            return True
    return False


def displayed_basemap(basemap_id: str, lat: float, lon: float) -> str:
    """Fond dessiné. Le repli EOx ne s'applique qu'à un IGN choisi, hors emprise.

    EOx ou OpenFreeMap choisis à la main ne sont pas ramenés sur l'IGN.
    """
    chosen = basemap_spec(basemap_id)["id"]
    if chosen in {BASEMAP_IGN_PLAN, BASEMAP_IGN_ORTHO} and not ign_covers(lat, lon):
        return BASEMAP_EOX
    return chosen


def toggle_basemap(basemap_id: str) -> str:
    """L'autre fond IGN. Un id inconnu part du plan, donc bascule vers l'ortho."""
    current = basemap_spec(basemap_id)["id"]
    if current == BASEMAP_IGN_ORTHO:
        return BASEMAP_IGN_PLAN
    return BASEMAP_IGN_ORTHO


def overlay_layer_id(overlay_id: str) -> str:
    return "overlay-" + str(overlay_id)


def raster_opacity(percent: int) -> float:
    """Curseur 0–100 → raster-opacity MapLibre (0–1)."""
    value = int(percent)
    if value < 0:
        value = 0
    if value > 100:
        value = 100
    return value / 100.0


def overlay_stack(overlays: list[dict]) -> dict:
    """Surcouches visibles, dans l'ordre de la liste, sous layer_waypoints.

    Un MBTiles local utilise raster-opacity. L'ombrage Terrarium est une
    couche hillshade : le curseur est l'exagération, pas un alpha de PNG.
    Une ligne masquée n'entre pas dans le style.
    """
    layers: list[dict] = []
    for item in overlays:
        if not item or not item.get("visible"):
            continue
        layer_id = overlay_layer_id(str(item.get("id") or ""))
        amount = raster_opacity(int(item.get("opacity") or 0))
        if item.get("kind") == "hillshade":
            layers.append(
                {
                    "id": layer_id,
                    "type": "hillshade",
                    "source": layer_id,
                    "encoding": "terrarium",
                    "paint": {"hillshade-exaggeration": amount},
                }
            )
            continue
        layers.append(
            {
                "id": layer_id,
                "type": "raster",
                "source": layer_id,
                "paint": {"raster-opacity": amount},
            }
        )
    order = ["basemap"] + [layer["id"] for layer in layers] + [LAYER_WAYPOINTS]
    return {"layers": layers, "order": order}


# Plafond de zone, PC et Android. Ancien écart : 2000 / 2500.
MAX_PREFETCH_TILES = 2000
TERRARIUM_ID = "terrarium"
CACHE_READY = "map_cache_ready"
CACHE_PARTIAL = "map_cache_partial"
CACHE_LIVE = "map_cache_live"
_PREFETCH_BASEMAPS = {BASEMAP_IGN_PLAN, BASEMAP_IGN_ORTHO}
_LIVE_BASEMAPS = {BASEMAP_EOX, BASEMAP_OPENFREEMAP}


def prefetch_targets(
    basemap_id: str,
    overlays: list[dict] | None,
    hillshade_visible: bool,
    *,
    external: bool = False,
) -> dict[str, list[str]]:
    """Fond visible + surcouches cochées.

    Réseau : Plan/Ortho IGN, et Terrarium si l'ombrage est coché.
    EOx et OpenFreeMap n'y entrent pas. Un MBTiles local coché est déjà là :
    il est listé, pas téléchargé. Une ligne masquée est ignorée.
    """
    network: list[str] = []
    shown = basemap_spec(basemap_id)["id"]
    if shown in _PREFETCH_BASEMAPS and not external:
        network.append(shown)
    local: list[str] = []
    for item in overlays or []:
        if not item or not item.get("visible"):
            continue
        overlay_id = str(item.get("id") or "").strip()
        if overlay_id:
            local.append(overlay_id)
    if hillshade_visible:
        network.append(TERRARIUM_ID)
    return {"network": network, "local": local}


def layer_cache_key(kind: str, stored_bytes: int, *, live_fills: bool = False) -> str:
    """Une couche visible.

    ``live`` : pas de prefetch (EOx, OpenFreeMap).
    ``local`` : fichier déjà sur l'appareil.
    ``prefetch`` : IGN ou Terrarium. ``live_fills`` vrai si le déplacement
    écrit le MBTiles (PC, et Terrarium Android). Faux pour le fond IGN Android.
    """
    nbytes = max(0, int(stored_bytes))
    if kind == "live":
        return CACHE_LIVE
    if kind == "local":
        return CACHE_READY if nbytes > 0 else CACHE_PARTIAL
    if nbytes <= 0:
        return CACHE_PARTIAL if live_fills else CACHE_LIVE
    return CACHE_READY if live_fills else CACHE_PARTIAL


def active_cache_key(layers: list[dict]) -> str:
    """État unique de la feuille. Un mélange devient partiel."""
    if not layers:
        return CACHE_PARTIAL
    keys = [
        layer_cache_key(
            str(item.get("kind") or "live"),
            int(item.get("bytes") or 0),
            live_fills=bool(item.get("live_fills")),
        )
        for item in layers
    ]
    first = keys[0]
    if all(key == first for key in keys):
        return first
    return CACHE_PARTIAL


def basemap_cache_kind(basemap_id: str, *, external: bool = False) -> str:
    if external:
        return "local"
    shown = basemap_spec(basemap_id)["id"]
    if shown in _LIVE_BASEMAPS:
        return "live"
    if shown in _PREFETCH_BASEMAPS:
        return "prefetch"
    return "live"
