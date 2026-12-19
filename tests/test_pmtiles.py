# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""PMTiles local : conversion MBTiles, refus, affichage de la tuile."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from meshfield.map_layers import LAYER_WAYPOINTS, overlay_stack
from meshfield.pmtiles_local import (
    COMPRESSION_GZIP,
    TILE_MVT,
    LocalArchiveError,
    build_raster_pmtiles,
    convert_pmtiles_to_mbtiles,
    iter_raster_tiles,
    tileid_to_zxy,
    zxy_to_tileid,
)
from meshfield.paths import assets_dir
from meshfield.tiles import (
    OVERLAY_PROVIDER,
    LocalTileServer,
    TileStore,
    _validate_mbtiles,
    enforce_shared_lru,
    placeholder_png,
)

PNG_A = b"\x89PNG\r\n\x1a\nA"
PNG_B = b"\x89PNG\r\n\x1a\nB"
PNG_C = b"\x89PNG\r\n\x1a\nC"
SAMPLES = [(0, 0, 0, PNG_A), (1, 0, 0, PNG_B), (1, 1, 1, PNG_C)]
FIXTURES = Path(__file__).parent / "fixtures"


class PmTilesTests(unittest.TestCase):
    def test_hilbert_roundtrip(self) -> None:
        for z in range(0, 5):
            for x in range(1 << z):
                for y in range(1 << z):
                    self.assertEqual(tileid_to_zxy(zxy_to_tileid(z, x, y)), (z, x, y))

    def test_fixture_matches_builder(self) -> None:
        self.assertEqual((FIXTURES / "raster.pmtiles").read_bytes(), build_raster_pmtiles(SAMPLES))
        self.assertEqual(
            (FIXTURES / "raster-gzip.pmtiles").read_bytes(),
            build_raster_pmtiles([(2, 1, 1, PNG_A)], tile_compression=COMPRESSION_GZIP),
        )
        self.assertEqual(
            (FIXTURES / "raster-leaf.pmtiles").read_bytes(),
            build_raster_pmtiles(SAMPLES, leaf=True),
        )

    def test_convert_displays_and_counts(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "fond.pmtiles"
            source.write_bytes((FIXTURES / "raster.pmtiles").read_bytes())
            with self.assertRaises(ValueError) as rejected:
                _validate_mbtiles(source)
            self.assertIn("table tiles", str(rejected.exception))
            dest = TileStore(root / "fond.mbtiles", min_interval=0)
            dest.put_tile(0, 0, 0, b"\x89PNG\r\n\x1a\nold")
            dest.replace_with(source)
            self.assertTrue(dest.is_external())
            self.assertEqual(dest.get_tile(0, 0, 0), PNG_A)
            self.assertEqual(dest.get_tile(1, 0, 0), PNG_B)
            self.assertEqual(dest.get_tile(1, 1, 1), PNG_C)
            self.assertEqual(dest.used_bytes(), len(PNG_A) + len(PNG_B) + len(PNG_C))
            focus = dest.basemap_focus()
            assert focus is not None
            self.assertEqual(focus["bounds"]["west"], 0.0)
            self.assertEqual(focus["bounds"]["east"], 1.0)
            before = dest.used_bytes()
            enforce_shared_lru([dest], 1)
            self.assertLess(dest.used_bytes(), before)
            stack = overlay_stack([{"id": "pm", "visible": True, "opacity": 60}])
            self.assertLess(stack["order"].index("overlay-pm"), stack["order"].index(LAYER_WAYPOINTS))
            self.assertEqual(stack["layers"][0]["type"], "raster")
            self.assertEqual(stack["layers"][0]["paint"]["raster-opacity"], 0.6)
            overlay = TileStore(root / "overlay.mbtiles", provider=OVERLAY_PROVIDER, min_interval=0)
            convert_pmtiles_to_mbtiles(FIXTURES / "raster-gzip.pmtiles", overlay.path)
            self.assertEqual(overlay.get_tile(2, 1, 1), PNG_A)
            leaf = list(iter_raster_tiles(FIXTURES / "raster-leaf.pmtiles"))
            self.assertEqual(sorted((z, x, y) for z, x, y, _data in leaf), [(0, 0, 0), (1, 0, 0), (1, 1, 1)])
            base = TileStore(root / "base.mbtiles", min_interval=0)
            server = LocalTileServer(base, assets_dir(), placeholder_png(), allow_network=False)
            try:
                server.overlay_stores["pm"] = overlay
                with urllib.request.urlopen(server.origin + "/overlay/pm/2/1/1.png") as response:
                    self.assertEqual(response.read(), PNG_A)
            finally:
                server.close()

    def test_invalid_pmtiles_refused(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            truncated = root / "short.pmtiles"
            truncated.write_bytes(b"PMTiles\x03" + b"\x00" * 20)
            mvt = root / "mvt.pmtiles"
            mvt.write_bytes(build_raster_pmtiles(SAMPLES, tile_type=TILE_MVT))
            empty = root / "empty.pmtiles"
            empty.write_bytes(build_raster_pmtiles([]))
            brotli = root / "brotli.pmtiles"
            brotli.write_bytes(build_raster_pmtiles(SAMPLES, tile_compression=3))
            dest = root / "out.mbtiles"
            for path, key in (
                (truncated, "map_import_refused"),
                (mvt, "map_pmtiles_not_image"),
                (empty, "map_pmtiles_empty"),
                (brotli, "map_pmtiles_unsupported"),
            ):
                with self.assertRaises(LocalArchiveError) as caught:
                    convert_pmtiles_to_mbtiles(path, dest)
                self.assertEqual(caught.exception.key, key)
                self.assertFalse(dest.exists())

    def test_external_basemap_does_not_fetch(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            calls = {"n": 0}

            def opener(request, timeout=0):
                del request, timeout
                calls["n"] += 1
                raise AssertionError("réseau")

            store = TileStore(root / "plan.mbtiles", opener=opener, min_interval=0)
            store.replace_with(FIXTURES / "raster.pmtiles")
            server = LocalTileServer(store, assets_dir(), placeholder_png(), allow_network=True)
            try:
                with urllib.request.urlopen(server.origin + "/v2/plan/0/0/0.png") as response:
                    self.assertEqual(response.read(), PNG_A)
                missing = urllib.request.urlopen(server.origin + "/v2/plan/3/1/1.png")
                self.assertEqual(missing.status, 404)
            except urllib.error.HTTPError as exc:
                self.assertEqual(exc.code, 404)
            finally:
                server.close()
            self.assertEqual(calls["n"], 0)


if __name__ == "__main__":
    unittest.main()
