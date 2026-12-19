# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cache MBTiles : taille, LRU, clear."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from meshfield.tiles import (
    ABSOLUTE_MAX_BYTES,
    DEFAULT_MAX_BYTES,
    TileStore,
    clamp_max_bytes,
    enforce_shared_lru,
    format_bytes,
)


class TileCacheTests(unittest.TestCase):
    def test_format_bytes(self) -> None:
        self.assertEqual(format_bytes(512), "512 o")
        self.assertIn("Mo", format_bytes(50 * 1024 * 1024))

    def test_clamp_max_bytes(self) -> None:
        self.assertEqual(clamp_max_bytes(1), 50 * 1024 * 1024)
        self.assertEqual(clamp_max_bytes(DEFAULT_MAX_BYTES), DEFAULT_MAX_BYTES)

    def test_used_bytes_and_clear(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            store = TileStore(Path(raw) / "t.mbtiles", max_bytes=DEFAULT_MAX_BYTES)
            blob = b"\x89PNG" + b"x" * 1000
            store.put_tile(5, 1, 2, blob)
            self.assertEqual(store.tile_count(), 1)
            self.assertGreaterEqual(store.used_bytes(), 1000)
            freed = store.clear()
            self.assertGreaterEqual(freed, 1000)
            self.assertEqual(store.tile_count(), 0)
            self.assertEqual(store.used_bytes(), 0)

    def test_lru_evicts_oldest(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            store = TileStore(Path(raw) / "lru.mbtiles")
            # Plafond volontairement bas (hors clamp UI) pour forcer l'éviction.
            store.max_bytes = 2500
            a = b"\x89PNG" + b"a" * 900
            b = b"\x89PNG" + b"b" * 900
            c = b"\x89PNG" + b"c" * 900
            store.put_tile(3, 0, 0, a)
            store.put_tile(3, 1, 0, b)
            self.assertIsNotNone(store.get_tile(3, 0, 0))
            store.put_tile(3, 2, 0, c)
            self.assertLessEqual(store.used_bytes(), store.max_bytes)
            # Ne pas re-toucher via get_tile : compter sans UPDATE accessed_at.
            with store._lock:
                con = store._connect()
                try:
                    remaining = int(
                        con.execute("SELECT COUNT(*) FROM tiles").fetchone()[0]
                    )
                finally:
                    con.close()
            self.assertLess(remaining, 3)
            self.assertGreaterEqual(remaining, 1)

    def test_shared_lru_two_files_sum_respects_ceiling(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            plan = TileStore(root / "plan.mbtiles", max_bytes=ABSOLUTE_MAX_BYTES)
            ortho = TileStore(root / "ortho.mbtiles", max_bytes=ABSOLUTE_MAX_BYTES)
            tile = b"\x89PNG" + b"a" * 1000
            plan.put_tile(3, 0, 0, tile)
            plan.put_tile(3, 1, 0, b"\x89PNG" + b"b" * 1000)
            ortho.put_tile(3, 0, 0, b"\x89PNG" + b"c" * 1000)
            self._stamp(plan, 1.0)
            self._stamp(ortho, 2.0)
            cap = 2500
            before = plan.used_bytes() + ortho.used_bytes()
            self.assertGreater(before, cap)
            self.assertGreater(plan.max_bytes, cap)
            self.assertGreater(ortho.max_bytes, cap)
            enforce_shared_lru([plan, ortho], cap)
            self.assertLessEqual(plan.used_bytes() + ortho.used_bytes(), cap)
            self.assertEqual(plan.tile_count(), 1)
            self.assertEqual(ortho.tile_count(), 1)

    def test_shared_budget_on_put_evicts_the_older_file(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            plan = TileStore(root / "plan.mbtiles", max_bytes=ABSOLUTE_MAX_BYTES)
            ortho = TileStore(root / "ortho.mbtiles", max_bytes=ABSOLUTE_MAX_BYTES)
            cap = 1500
            stores = [plan, ortho]
            for store in stores:
                store.bind_shared_budget(lambda stores=stores: stores, lambda: cap)
            plan.put_tile(3, 0, 0, b"\x89PNG" + b"a" * 1000)
            self._stamp(plan, 1.0)
            ortho.put_tile(3, 0, 0, b"\x89PNG" + b"b" * 1000)
            self.assertLessEqual(plan.used_bytes() + ortho.used_bytes(), cap)
            self.assertEqual(plan.tile_count(), 0)
            self.assertEqual(ortho.tile_count(), 1)

    def _stamp(self, store: TileStore, accessed_at: float) -> None:
        with store._lock:
            con = store._connect()
            try:
                con.execute("UPDATE tiles SET accessed_at = ?", (accessed_at,))
                con.commit()
            finally:
                con.close()


if __name__ == "__main__":
    unittest.main()
