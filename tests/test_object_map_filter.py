# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import unittest

from meshfield.object_map_filter import (
    is_visible,
    object_key,
    position_summary,
    short_label,
    visible_objects,
)


class ObjectMapFilterTests(unittest.TestCase):
    def test_filter_by_key_and_kind(self) -> None:
        items = [
            {"kind": "waypoint", "object_id": 1, "note": "A", "points": [[48.0, 2.0]]},
            {"kind": "polygon", "object_id": 2, "note": "", "points": [[48.1, 2.1]]},
            {"kind": "route", "object_id": 3, "note": "R", "points": [[48.2, 2.2], [48.3, 2.3]]},
        ]
        hidden_keys = {object_key("waypoint", 1)}
        hidden_kinds = {"route"}
        shown = visible_objects(items, hidden_keys, hidden_kinds)
        self.assertEqual(len(shown), 1)
        self.assertEqual(shown[0]["object_id"], 2)
        self.assertFalse(is_visible(items[0], hidden_keys, hidden_kinds))
        self.assertTrue(is_visible(items[1], hidden_keys, hidden_kinds))

    def test_short_label_and_position(self) -> None:
        item = {"kind": "waypoint", "object_id": 9, "note": "Rally nord", "points": [[48.8566, 2.3522]]}
        self.assertEqual(short_label(item, "Point"), "Rally nord")
        bare = {"kind": "waypoint", "object_id": 9, "note": "", "points": [[48.8566, 2.3522]]}
        self.assertEqual(short_label(bare, "Point"), "Point 9")
        self.assertIn("48.8566", position_summary(item))


if __name__ == "__main__":
    unittest.main()
