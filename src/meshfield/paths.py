# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Chemins du projet et du dossier de données local."""

from __future__ import annotations

import sys
from pathlib import Path


def _frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _meipass() -> Path | None:
    raw = getattr(sys, "_MEIPASS", None)
    if not raw:
        return None
    return Path(raw)


def project_root() -> Path:
    """Racine writable : dossier de l'exe (gelé) ou dépôt (dev)."""
    if _frozen():
        return Path(sys.executable).resolve().parent
    here = Path(__file__).resolve()
    candidate = here.parents[2]
    if (candidate / "requirements.txt").exists():
        return candidate
    return Path.cwd()


def data_dir() -> Path:
    root = project_root()
    path = root / "data"
    if _frozen() and not path.exists():
        # Le renommage du dossier packaging ne doit pas isoler les données existantes.
        legacy = root.parent / "MeshtasticOffline" / "data"
        if legacy.is_dir():
            return legacy
    path.mkdir(parents=True, exist_ok=True)
    return path


def package_dir() -> Path:
    """Dossier du paquet ``meshfield`` (code + assets + locale)."""
    root = _meipass()
    if root is not None:
        bundled = root / "meshfield"
        if bundled.is_dir():
            return bundled
        return root
    return Path(__file__).resolve().parent


def assets_dir() -> Path:
    candidate = package_dir() / "assets"
    if candidate.is_dir():
        return candidate
    return Path(__file__).resolve().parent / "assets"


def locale_dir() -> Path:
    candidate = package_dir() / "locale"
    if candidate.is_dir():
        return candidate
    return Path(__file__).resolve().parent / "locale"
