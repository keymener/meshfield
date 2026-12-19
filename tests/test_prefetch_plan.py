# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prefetch : fond visible, surcouches cochées, plafond commun."""

from __future__ import annotations

import unittest
from pathlib import Path

from meshfield.map_layers import (
    CACHE_LIVE,
    CACHE_PARTIAL,
    CACHE_READY,
    MAX_PREFETCH_TILES,
    active_cache_key,
    prefetch_targets,
)
from meshfield.tiles import MAX_PRELOAD_TILES, describe_preload

ROOT = Path(__file__).resolve().parents[1]
LAYERS_KT = (
    ROOT
    / "android"
    / "app"
    / "src"
    / "main"
    / "java"
    / "org"
    / "meshfield"
    / "app"
    / "MapLayers.kt"
)


class PrefetchPlanTests(unittest.TestCase):
    def test_shared_cap_is_2000(self) -> None:
        self.assertEqual(MAX_PREFETCH_TILES, 2000)
        self.assertEqual(MAX_PRELOAD_TILES, MAX_PREFETCH_TILES)
        self.assertIn("plus de 2000", describe_preload(2001) or "")
        text = LAYERS_KT.read_text(encoding="utf-8")
        self.assertIn("const val MAX_PREFETCH_TILES = 2000", text)
        self.assertIn("const val LIVE_HOST_CONCURRENCY = 2", text)
        server = (ROOT / "src" / "meshfield" / "tiles.py").read_text(encoding="utf-8")
        self.assertIn(
            "paced = server.store.provider in {EOX_PROVIDER, TERRARIUM_PROVIDER}",
            server,
        )

    def test_targets_visible_basemap_and_checked_overlays(self) -> None:
        overlays = [
            {"id": "contours", "visible": True},
            {"id": "hidden", "visible": False},
        ]
        plan = prefetch_targets("ign-plan", overlays, True)
        self.assertEqual(plan["network"], ["ign-plan", "terrarium"])
        self.assertEqual(plan["local"], ["contours"])
        ortho = prefetch_targets("ign-ortho", [], False)
        self.assertEqual(ortho["network"], ["ign-ortho"])
        self.assertEqual(ortho["local"], [])
        eox = prefetch_targets("eox-cloudless", overlays, False)
        self.assertNotIn("eox-cloudless", eox["network"])
        self.assertEqual(eox["network"], [])
        self.assertEqual(eox["local"], ["contours"])
        street = prefetch_targets("openfreemap", overlays, True)
        self.assertNotIn("openfreemap", street["network"])
        self.assertEqual(street["network"], ["terrarium"])
        kept = prefetch_targets("ign-plan", overlays, False, external=True)
        self.assertEqual(kept["network"], [])
        self.assertEqual(kept["local"], ["contours"])

    def test_cache_state_for_active_layers(self) -> None:
        self.assertEqual(
            active_cache_key([{"kind": "live", "bytes": 0}]),
            CACHE_LIVE,
        )
        self.assertEqual(
            active_cache_key([{"kind": "local", "bytes": 40}]),
            CACHE_READY,
        )
        self.assertEqual(
            active_cache_key([{"kind": "prefetch", "bytes": 10, "live_fills": True}]),
            CACHE_READY,
        )
        self.assertEqual(
            active_cache_key([{"kind": "prefetch", "bytes": 10, "live_fills": False}]),
            CACHE_PARTIAL,
        )
        self.assertEqual(
            active_cache_key([{"kind": "prefetch", "bytes": 0, "live_fills": False}]),
            CACHE_LIVE,
        )
        mixed = active_cache_key(
            [
                {"kind": "live", "bytes": 0},
                {"kind": "local", "bytes": 8},
            ]
        )
        self.assertEqual(mixed, CACHE_PARTIAL)


if __name__ == "__main__":
    unittest.main()
