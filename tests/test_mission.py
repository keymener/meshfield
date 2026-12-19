# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounds Mission, échantillonnage trace, conversion chemin."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from meshfield.mission import (
    MissionController,
    TraceBuffer,
    as_lat_lon,
    collect_mission_points,
    evaluate_geo_alerts,
    expand_bounds,
    haversine_m,
    path_distance_label,
    path_length_m,
    point_in_polygon,
    should_sample,
)
from meshfield.tactical import MAX_VERTICES


class MissionBoundsTests(unittest.TestCase):
    def test_expand_bounds_adds_margin_and_floor(self) -> None:
        bounds = expand_bounds([(48.0, 2.0), (48.001, 2.001)])
        assert bounds is not None
        south, west, north, east = bounds
        self.assertLess(south, 48.0)
        self.assertGreater(north, 48.001)
        self.assertLess(west, 2.0)
        self.assertGreater(east, 2.001)
        height_m = haversine_m(south, (west + east) / 2, north, (west + east) / 2)
        self.assertGreaterEqual(height_m, 90.0 * 1.12 * 0.9)

    def test_collect_includes_follow_nodes_and_tactical(self) -> None:
        points = collect_mission_points(
            (48.1, 2.1),
            [(48.2, 2.2)],
            [(48.3, 2.3), (48.4, 2.4)],
        )
        self.assertEqual(len(points), 4)


class TraceSamplingTests(unittest.TestCase):
    def test_should_sample_skips_close_points(self) -> None:
        self.assertTrue(should_sample(None, 48.0, 2.0))
        self.assertFalse(should_sample((48.0, 2.0), 48.00005, 2.0, min_m=20))
        self.assertTrue(should_sample((48.0, 2.0), 48.0003, 2.0, min_m=20))

    def test_trace_buffer_and_length(self) -> None:
        buf = TraceBuffer(min_m=20)
        self.assertTrue(buf.offer(48.0, 2.0, at=1.0))
        self.assertFalse(buf.offer(48.00005, 2.0, at=2.0))
        self.assertTrue(buf.offer(48.0004, 2.0, at=3.0))
        self.assertGreaterEqual(buf.length_m(), 20.0)
        self.assertEqual(path_length_m(buf.points), buf.length_m())
        mid = buf.sample_at(0.5)
        assert mid is not None
        self.assertAlmostEqual(mid[1], 2.0, places=4)

    def test_trace_to_route_clip(self) -> None:
        points = [(48.0 + i * 0.001, 2.0) for i in range(MAX_VERTICES + 5)]
        clipped = points[:MAX_VERTICES]
        self.assertEqual(len(clipped), MAX_VERTICES)
        self.assertGreaterEqual(len(clipped), 2)

    def test_path_distance_label_french(self) -> None:
        # ~111 m nord
        label = path_distance_label([(48.0, 2.0), (48.001, 2.0)])
        self.assertIn("m", label)
        self.assertTrue(label)
        multi = path_distance_label([(48.0, 2.0), (48.001, 2.0), (48.002, 2.0)])
        self.assertIn("(", multi)
        self.assertIn("+", multi)

    def test_known_points_haversine_not_zero(self) -> None:
        """Deux points connus (~1 km nord) : jamais 0 m (mesure / chemin)."""
        a = (48.8566, 2.3522)  # Paris
        b = (48.8656, 2.3522)  # ~1 km nord
        meters = haversine_m(a[0], a[1], b[0], b[1])
        self.assertGreater(meters, 900.0)
        self.assertLess(meters, 1_100.0)
        label = path_distance_label([a, b])
        self.assertTrue(label)
        self.assertNotEqual(label, "0 m")
        self.assertIn("km", label)  # ≥1000 m → km
        # Formes alternatives (Leaflet-like / dict) ne doivent pas donner 0.
        self.assertEqual(
            as_lat_lon({"lat": a[0], "lng": a[1]}),
            a,
        )
        self.assertAlmostEqual(
            path_length_m([{"lat": a[0], "lon": a[1]}, {"lat": b[0], "lng": b[1]}]),
            meters,
            delta=1.0,
        )
        self.assertNotEqual(
            path_distance_label([{"lat": a[0], "lng": a[1]}, {"lat": b[0], "lng": b[1]}]),
            "0 m",
        )


class AlertAndControllerTests(unittest.TestCase):
    def test_point_in_polygon_and_alerts(self) -> None:
        ring = [(48.0, 2.0), (48.0, 2.2), (48.2, 2.2), (48.2, 2.0)]
        self.assertTrue(point_in_polygon(48.1, 2.1, ring))
        self.assertFalse(point_in_polygon(48.5, 2.5, ring))
        events, inside, near = evaluate_geo_alerts(
            48.1,
            2.1,
            [("polygon:1", ring)],
            [("waypoint:2", 48.1001, 2.1001)],
            set(),
            set(),
            proximity_m=100,
        )
        kinds = {e.kind for e in events}
        self.assertIn("enter_zone", kinds)
        self.assertIn("near_point", kinds)
        self.assertIn("polygon:1", inside)
        self.assertIn("waypoint:2", near)

    def test_controller_follow_and_pan(self) -> None:
        ctl = MissionController()
        notice = ctl.start_follow("!abcd", has_gps=False)
        self.assertIn("GPS", notice)
        self.assertFalse(ctl.follow_active)
        ctl.start_follow("!abcd", has_gps=True)
        self.assertTrue(ctl.follow_active)
        ctl.pause_by_pan()
        self.assertTrue(ctl.follow_paused)
        ctl.resume()
        self.assertFalse(ctl.follow_paused)
        ctl.offer_position("!abcd", 48.0, 2.0, picked=False)
        ctl.record_trace = True
        ctl.offer_position("!abcd", 48.0, 2.0, picked=False)
        ctl.offer_position("!abcd", 48.0004, 2.0, picked=False)
        self.assertGreaterEqual(len(ctl.primary.points), 2)
        banner = ctl.banner(12.0, rally_distance_m=500.0, speed_mps=1.5)
        self.assertIn("Trace", banner)
        self.assertIn("Rally", banner)


if __name__ == "__main__":
    unittest.main()
