# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fiches d'aide Mission / carte : complétude et tooltips."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from meshfield.help_cards import GROUP_LABELS, HELP_CARDS, cards_by_group, tip_for


class HelpCardsTests(unittest.TestCase):
    def test_required_mission_keys_present(self) -> None:
        keys = {card.key for card in HELP_CARDS}
        for needed in (
            "follow",
            "trace",
            "multi",
            "alerts",
            "rally",
            "night",
            "tiles",
            "replay",
            "lock",
            "map_focus",
            "help",
            "objects",
            "node_hub",
            "node_list",
            "point",
            "zone",
            "route",
            "measure",
        ):
            self.assertIn(needed, keys)

    def test_cards_are_short(self) -> None:
        for card in HELP_CARDS:
            self.assertTrue(card.tip.strip())
            self.assertLessEqual(len(card.tip), 120)
            self.assertTrue(card.blurb.strip())
            self.assertLessEqual(len(card.blurb), 220)
            self.assertTrue(card.gesture.strip())
            self.assertIn(card.group, GROUP_LABELS)

    def test_tip_for_and_groups(self) -> None:
        self.assertIn("nœud", tip_for("follow").lower())
        self.assertEqual(tip_for("missing"), "")
        grouped = cards_by_group()
        self.assertIn("mission", grouped)
        self.assertGreaterEqual(len(grouped["mission"]), 8)


if __name__ == "__main__":
    unittest.main()
