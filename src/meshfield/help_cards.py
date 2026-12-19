# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fiches d'aide courtes pour la carte / Mission (tooltips + panneau Aide).

Les textes sont des clés i18n résolues via ``t()`` au moment de l'affichage.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from meshfield.i18n import t


@dataclass(frozen=True)
class HelpCard:
    """Une feature = titre, tooltip court, fiche 1–2 phrases, geste clé.

    Les champs ``title_key``/``tip_key``/``blurb_key``/``gesture_key`` sont des
    clés de catalogue ; les propriétés résolvent via ``t()``.
    """

    key: str
    title_key: str
    tip_key: str
    blurb_key: str
    gesture_key: str
    group: str = "mission"

    @property
    def title(self) -> str:
        return t(self.title_key)

    @property
    def tip(self) -> str:
        return t(self.tip_key)

    @property
    def blurb(self) -> str:
        return t(self.blurb_key)

    @property
    def gesture(self) -> str:
        return t(self.gesture_key)


# (key, group, title_key, tip_key, blurb_key, gesture_key)
_CARD_DEFS: tuple[tuple[str, str, str, str, str, str], ...] = (
    ("connection", "carte", "help_card_connection_title", "help_card_connection_tip", "help_card_connection_blurb", "help_card_connection_gesture"),
    ("follow", "mission", "help_card_follow_title", "help_card_follow_tip", "help_card_follow_blurb", "help_card_follow_gesture"),
    ("resume", "mission", "help_card_resume_title", "help_card_resume_tip", "help_card_resume_blurb", "help_card_resume_gesture"),
    ("trace", "mission", "help_card_trace_title", "help_card_trace_tip", "help_card_trace_blurb", "help_card_trace_gesture"),
    ("clear_trace", "mission", "help_card_clear_trace_title", "help_card_clear_trace_tip", "help_card_clear_trace_blurb", "help_card_clear_trace_gesture"),
    ("to_route", "mission", "help_card_to_route_title", "help_card_to_route_tip", "help_card_to_route_blurb", "help_card_to_route_gesture"),
    ("multi", "mission", "help_card_multi_title", "help_card_multi_tip", "help_card_multi_blurb", "help_card_multi_gesture"),
    ("alerts", "mission", "help_card_alerts_title", "help_card_alerts_tip", "help_card_alerts_blurb", "help_card_alerts_gesture"),
    ("rally", "mission", "help_card_rally_title", "help_card_rally_tip", "help_card_rally_blurb", "help_card_rally_gesture"),
    ("night", "mission", "help_card_night_title", "help_card_night_tip", "help_card_night_blurb", "help_card_night_gesture"),
    ("tiles", "mission", "help_card_tiles_title", "help_card_tiles_tip", "help_card_tiles_blurb", "help_card_tiles_gesture"),
    ("replay", "mission", "help_card_replay_title", "help_card_replay_tip", "help_card_replay_blurb", "help_card_replay_gesture"),
    ("lock", "mission", "help_card_lock_title", "help_card_lock_tip", "help_card_lock_blurb", "help_card_lock_gesture"),
    ("map_focus", "carte", "help_card_map_focus_title", "help_card_map_focus_tip", "help_card_map_focus_blurb", "help_card_map_focus_gesture"),
    ("help", "carte", "help_card_help_title", "help_card_help_tip", "help_card_help_blurb", "help_card_help_gesture"),
    ("journal", "carte", "help_card_journal_title", "help_card_journal_tip", "help_card_journal_blurb", "help_card_journal_gesture"),
    ("objects", "carte", "help_card_objects_title", "help_card_objects_tip", "help_card_objects_blurb", "help_card_objects_gesture"),
    ("node_hub", "carte", "help_card_node_hub_title", "help_card_node_hub_tip", "help_card_node_hub_blurb", "help_card_node_hub_gesture"),
    ("node_list", "carte", "help_card_node_list_title", "help_card_node_list_tip", "help_card_node_list_blurb", "help_card_node_list_gesture"),
    ("point", "dessin", "help_card_point_title", "help_card_point_tip", "help_card_point_blurb", "help_card_point_gesture"),
    ("zone", "dessin", "help_card_zone_title", "help_card_zone_tip", "help_card_zone_blurb", "help_card_zone_gesture"),
    ("route", "dessin", "help_card_route_title", "help_card_route_tip", "help_card_route_blurb", "help_card_route_gesture"),
    ("measure", "dessin", "help_card_measure_title", "help_card_measure_tip", "help_card_measure_blurb", "help_card_measure_gesture"),
    ("select", "dessin", "help_card_select_title", "help_card_select_tip", "help_card_select_blurb", "help_card_select_gesture"),
    ("wipe", "dessin", "help_card_wipe_title", "help_card_wipe_tip", "help_card_wipe_blurb", "help_card_wipe_gesture"),
    ("basemap", "carte", "help_card_basemap_title", "help_card_basemap_tip", "help_card_basemap_blurb", "help_card_basemap_gesture"),
    ("preload", "carte", "help_card_preload_title", "help_card_preload_tip", "help_card_preload_blurb", "help_card_preload_gesture"),
    ("tile_cache", "carte", "help_card_tile_cache_title", "help_card_tile_cache_tip", "help_card_tile_cache_blurb", "help_card_tile_cache_gesture"),
)

HELP_CARDS: tuple[HelpCard, ...] = tuple(
    HelpCard(key, title_key, tip_key, blurb_key, gesture_key, group)
    for key, group, title_key, tip_key, blurb_key, gesture_key in _CARD_DEFS
)


def tip_for(key: str) -> str:
    for card in HELP_CARDS:
        if card.key == key:
            return card.tip
    return ""


def cards_by_group() -> dict[str, list[HelpCard]]:
    grouped: dict[str, list[HelpCard]] = {}
    for card in HELP_CARDS:
        grouped.setdefault(card.group, []).append(card)
    return grouped


def _group_labels() -> dict[str, str]:
    return {
        "mission": t("menu_mission_title"),
        "carte": t("help_group_carte"),
        "dessin": t("help_group_dessin"),
    }


class _GroupLabels(Mapping[str, str]):
    """Mapping paresseux : résout les libellés de groupe via ``t()`` à l'accès."""

    def __getitem__(self, key: str) -> str:
        return _group_labels()[key]

    def __iter__(self) -> Iterator[str]:
        return iter(_group_labels())

    def __len__(self) -> int:
        return len(_group_labels())


GROUP_LABELS = _GroupLabels()
