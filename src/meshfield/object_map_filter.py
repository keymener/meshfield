# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Filtre d'affichage carte des objets tactiques (aligné Android ObjectMapFilter)."""

from __future__ import annotations

from typing import Any


def object_key(kind: str, object_id: int) -> str:
    return f"{kind}:{int(object_id)}"


def is_visible(
    item: dict[str, Any],
    hidden_keys: set[str],
    hidden_kinds: set[str],
) -> bool:
    if item.get("deleted"):
        return False
    kind = str(item.get("kind") or "")
    if kind in hidden_kinds:
        return False
    key = object_key(kind, int(item.get("object_id") or 0))
    if key in hidden_keys:
        return False
    return True


def visible_objects(
    items: list[dict[str, Any]],
    hidden_keys: set[str],
    hidden_kinds: set[str],
) -> list[dict[str, Any]]:
    return [item for item in items if is_visible(item, hidden_keys, hidden_kinds)]


def short_label(item: dict[str, Any], kind_word: str) -> str:
    note = " ".join(str(item.get("note") or "").split())
    if note:
        return note[:18]
    return f"{kind_word} {item.get('object_id')}".strip()[:18]


def position_summary(item: dict[str, Any]) -> str:
    points = item.get("points") or []
    if not points:
        return "—"
    kind = str(item.get("kind") or "")
    if kind in {"polygon", "route"} and len(points) >= 1:
        point = points[len(points) // 2]
    else:
        point = points[0]
    if isinstance(point, (list, tuple)) and len(point) >= 2:
        return f"{float(point[0]):.4f}, {float(point[1]):.4f}"
    if isinstance(point, dict):
        lat = point.get("lat")
        lon = point.get("lon", point.get("lng"))
        if lat is not None and lon is not None:
            return f"{float(lat):.4f}, {float(lon):.4f}"
    return "—"
