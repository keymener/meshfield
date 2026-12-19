# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Profil de pacing TX selon région + modem du nœud local.

Ne code aucune région en dur comme unique : le profil se calcule depuis
les valeurs lues sur l'appareil. Deux pairs peuvent différer.
"""

from __future__ import annotations

from dataclasses import dataclass

# États de saturation (codes canoniques, pas de langue).
SATURATION_OK = "ok"
SATURATION_DEFERRED = "deferred"
SATURATION_HELD = "held"

# Régions avec contrainte de type duty-cycle / airtime légal connue.
# Liste ouverte : compléter si le firmware ajoute des codes.
_DUTY_LIMITED_REGIONS = frozenset(
    {
        "EU_433",
        "EU_868",
        "UA_433",
        "UA_868",
        "NZ_865",
        "MY_433",
        "MY_919",
        "SG_923",
        "IN",
        "RU",
        "TH",
        "NP_865",
        "PH_868",
        "PH_915",
        "KZ_433",
        "KZ_863",
    }
)

# Facteur d'airtime relatif au preset LongFast (1.0).
# Modem plus lent → intervalle plus long pour le même budget.
_MODEM_AIRTIME = {
    "SHORT_TURBO": 0.7,
    "SHORT_FAST": 0.85,
    "MEDIUM_FAST": 0.95,
    "LONG_FAST": 1.0,
    "LONG_MODERATE": 1.25,
    "MEDIUM_SLOW": 1.35,
    "LONG_SLOW": 1.5,
    "SHORT_SLOW": 1.2,
    "VERY_LONG_SLOW": 2.0,
    "LONG_TURBO": 0.9,
    "LITE_FAST": 1.0,
    "LITE_SLOW": 1.3,
    "NARROW_FAST": 1.2,
    "NARROW_SLOW": 1.4,
    "TINY_FAST": 1.5,
    "TINY_SLOW": 1.8,
}

# Intervalle de base entre TX tactiques (secondes) selon famille réglementaire.
_BASE_INTERVAL_OPEN_S = 5.0  # aligné sur le tic mesh actuel
_BASE_INTERVAL_DUTY_S = 10.0  # plus prudent sous plafond légal
_BASE_INTERVAL_UNKNOWN_S = 10.0  # région inconnue → prudent

# Hold après DUTY_CYCLE_LIMIT (secondes) — filet firmware, pas contournement.
_HOLD_OPEN_S = 30.0
_HOLD_DUTY_S = 90.0
_HOLD_UNKNOWN_S = 90.0


@dataclass(frozen=True)
class RadioProfile:
    """Cadence dérivée du nœud local (région + modem)."""

    region: str
    modem: str
    duty_limited: bool
    min_tx_interval_s: float
    duty_hold_s: float

    @property
    def label(self) -> str:
        return f"{self.region}/{self.modem}"


def normalize_token(raw) -> str:
    """Normalise un enum / chaîne firmware (EU_868, LongFast, …)."""
    text = str(raw or "").strip()
    if not text:
        return ""
    # Enum Meshtastic parfois « RegionCode.EU_868 » ou « EU_868 ».
    if "." in text:
        text = text.rsplit(".", 1)[-1]
    text = text.replace("-", "_").replace(" ", "_")
    return text.upper()


def resolve_profile(region=None, modem=None) -> RadioProfile:
    """Construit le profil depuis la config LoRa locale (jamais une région figée)."""
    region_key = normalize_token(region) or "UNSET"
    modem_key = normalize_token(modem) or "LONG_FAST"
    if region_key in ("", "UNSET", "NONE", "UNKNOWN"):
        # Inconnu → prudent (comme le plus restrictif), pas « ouvrir les vannes ».
        duty_limited = True
        base = _BASE_INTERVAL_UNKNOWN_S
        hold = _HOLD_UNKNOWN_S
        region_key = "UNSET"
    elif region_key in _DUTY_LIMITED_REGIONS:
        duty_limited = True
        base = _BASE_INTERVAL_DUTY_S
        hold = _HOLD_DUTY_S
    else:
        # Ex. US, ANZ, CN, JP, KR, TW, LORA_24… : pas le même plafond EU.
        duty_limited = False
        base = _BASE_INTERVAL_OPEN_S
        hold = _HOLD_OPEN_S
    factor = float(_MODEM_AIRTIME.get(modem_key, 1.15))
    interval = max(5.0, round(base * factor, 1))
    return RadioProfile(
        region=region_key,
        modem=modem_key,
        duty_limited=duty_limited,
        min_tx_interval_s=interval,
        duty_hold_s=hold,
    )


DEFAULT_PROFILE = resolve_profile(None, None)
