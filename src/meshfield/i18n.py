# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Catalogues UI FR/EN (JSON) — langue système, repli français complet, clés hiérarchiques."""

from __future__ import annotations

import json
import locale as _sys_locale
from collections.abc import Iterable
from functools import lru_cache

# Codes canoniques partagés Android ↔ Python (pas de mots de langue).
SYNC_DISPLAYED = "displayed"
SYNC_PENDING = "pending"
SYNC_UNCONFIRMED = "unconfirmed"
SYNC_QUOTA = "quota_wait"
SYNC_STORED = "stored"
SYNC_RECEIVED = "received"


def remembered_sync(live: str, saved_crc: int | None, current_crc: int | None) -> str:
    """File radio d'abord. Sinon l'ACK disque si l'empreinte de l'objet n'a pas changé."""
    if live:
        return live
    if (
        saved_crc is not None
        and current_crc is not None
        and (int(saved_crc) & 0xFFFFFFFF) == (int(current_crc) & 0xFFFFFFFF)
    ):
        return SYNC_DISPLAYED
    return SYNC_STORED


SYNC_COMPLETE = "complete"
SYNC_PARTIAL = "partial"
SYNC_UNKNOWN = "unknown"
SYNC_IN_PROGRESS = "in_progress"
# Digest campagne (0x0B) — codes UI partagés Android ↔ Python.
TRUTH_ALIGNED = "aligned"
TRUTH_DIVERGED = "diverged"
TRUTH_UNKNOWN = "unknown"
# Indicateur bandeau : état mesh global.
MESH_ALIGN_IDLE = "idle"
MESH_ALIGN_ALIGNED = "aligned"
MESH_ALIGN_WAITING = "waiting"
MESH_ALIGN_UNKNOWN = "unknown"
CAMPAIGN_DEFAULT = "campaign_default"

_LEGACY_CAMPAIGN = "Campagne 1"
_SUPPORTED = ("fr", "en")
_DEFAULT = "fr"
_active_locale_override: str | None = None


def _debug_exception(message: str) -> None:
    """Trace une erreur de catalogue sans initialiser le logging à l'import."""
    from meshfield.applog import get_logger

    get_logger(__name__).debug(message, exc_info=True)


def _locale_language(raw: str | None) -> str:
    text = (raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not text:
        return ""
    # Strip encoding / modifier : fr_FR.UTF-8@euro → fr_FR.
    text = text.split(".", 1)[0].split("@", 1)[0]
    # Windows peut exposer les noms longs « English_United States ».
    if text.startswith("english"):
        return "en"
    if text.startswith("french"):
        return "fr"
    return text.split("_", 1)[0]


def _supported_language(raw: str | None) -> str | None:
    lang = _locale_language(raw)
    return lang if lang in _SUPPORTED else None


def resolve_locale(raw: str | None) -> str:
    """Résolution pure : ``fr_FR``/``fr`` → ``fr``, ``en_US``/``en`` → ``en``, autre → ``fr``.

    Accepte une locale POSIX, BCP-47, un code court ou un nom long Windows.
    """
    return _supported_language(raw) or _DEFAULT


def resolve_locales(raw_locales: Iterable[str], fallback: str | None = None) -> str:
    """Première langue supportée dans une liste de préférences, sinon ``fallback``."""
    for raw in raw_locales:
        lang = _supported_language(raw)
        if lang is not None:
            return lang
    return resolve_locale(fallback)


def set_active_locales(raw_locales: Iterable[str]) -> None:
    """Fixe les préférences de langue UI ; liste vide/non supportée = locale système."""
    global _active_locale_override
    _active_locale_override = None
    for raw in raw_locales:
        lang = _supported_language(raw)
        if lang is not None:
            _active_locale_override = lang
            return


def system_locale() -> str:
    """Langue courante résolue depuis la locale système (repli ``fr``)."""
    try:
        raw, _enc = _sys_locale.getlocale()
    except (ValueError, TypeError):
        _debug_exception("Locale système illisible")
        raw = None
    if not raw:
        import os

        raw = os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
    return resolve_locale(raw)


@lru_cache(maxsize=8)
def _catalog(lang: str) -> dict[str, str]:
    """Catalogue JSON pour une langue, cache par langue."""
    if lang not in _SUPPORTED:
        return {}
    from meshfield.paths import locale_dir

    path = locale_dir() / f"{lang}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        _debug_exception(f"Catalogue i18n illisible : {lang}")
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items()}


def _active_lang() -> str:
    return _active_locale_override or system_locale()


def t(key: str, **kwargs) -> str:
    """Libellé localisé pour une clé ; repli EN→FR→clé ; kwargs = format ``{name}``."""
    lang = _active_lang()
    text = _catalog(lang).get(key)
    if text is None and lang != _DEFAULT:
        text = _catalog(_DEFAULT).get(key)
    if text is None:
        text = key
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, ValueError):
            _debug_exception(f"Format i18n invalide pour la clé {key}")
            return text
    return text


def catalog_dict() -> dict[str, str]:
    """Catalogue actif complet (pour injection WebView) — repli FR fusionné."""
    lang = _active_lang()
    merged = dict(_catalog(_DEFAULT))
    if lang != _DEFAULT:
        merged.update(_catalog(lang))
    return merged


def campaign_label(raw: str | None) -> str:
    name = (raw or "").strip()
    localized = t("campaign_default_label")
    if (
        not name
        or name == CAMPAIGN_DEFAULT
        or name == _LEGACY_CAMPAIGN
        or name == localized
    ):
        return localized
    return name


def kind_label(kind: str) -> str:
    if kind == "polygon":
        return t("kind_zone")
    if kind == "route":
        return t("kind_path")
    return t("kind_point")


def sync_label(code: str) -> str:
    mapping = {
        SYNC_DISPLAYED: "ack_displayed",
        SYNC_PENDING: "ack_pending",
        SYNC_UNCONFIRMED: "ack_unconfirmed",
        SYNC_QUOTA: "ack_quota_wait",
        SYNC_STORED: "ack_stored",
        SYNC_RECEIVED: "ack_received",
    }
    key = mapping.get(code)
    return t(key) if key else code


_EVENT_KIND_KEYS = {
    "lien": "event_kind_link",
    "link": "event_kind_link",
    "alerte": "event_kind_alert",
    "alert": "event_kind_alert",
    "partage": "event_kind_share",
    "share": "event_kind_share",
    "message": "event_kind_message",
    "sans accusé": "event_kind_noack",
    "noack": "event_kind_noack",
    "échec": "event_kind_failure",
    "failure": "event_kind_failure",
}


def event_kind_label(kind: str) -> str:
    """Traduit un ancien code de journal FR ou son équivalent canonique."""
    key = _EVENT_KIND_KEYS.get(kind)
    return t(key) if key else kind


_TACTICAL_ERROR_KEYS = {
    "icon_range": "error_icon_range",
    "zone_min_vertices": "error_zone_min_vertices",
    "zone_too_large": "error_zone_too_large",
    "zone_payload": "error_zone_payload",
    "route_min_steps": "error_route_min_steps",
    "route_too_long": "error_route_too_long",
    "route_payload": "error_route_payload",
    "campaign_id": "error_campaign_id",
    "telemetry_empty": "error_telemetry_empty",
    "voltage_invalid": "error_voltage_invalid",
    "point_no_coord": "error_point_no_coord",
    "geometry_incomplete": "error_geometry_incomplete",
    "too_many_points": "error_too_many_points",
    "object_too_large": "error_object_too_large",
    "uuid_unreadable": "error_uuid_unreadable",
    "unknown_type": "error_unknown_type",
    "id_range": "error_id_range",
    "coord_range": "error_coord_range",
}


def tactical_error_label(
    error: BaseException,
    fallback_key: str = "hint_object_rejected",
) -> str:
    """Traduit l'erreur via son code canonique ; conserve le message legacy sinon."""
    key = str(getattr(error, "key", "") or "")
    catalog_key = _TACTICAL_ERROR_KEYS.get(key)
    if not catalog_key:
        return str(error) or t(fallback_key)
    format_kwargs = getattr(error, "format_kwargs", {})
    if not isinstance(format_kwargs, dict):
        format_kwargs = {}
    return t(catalog_key, **format_kwargs)
