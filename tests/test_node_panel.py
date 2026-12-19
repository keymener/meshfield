# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cartes nœuds : pastilles, fraîcheur, batterie."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from meshfield.i18n import MESH_ALIGN_ALIGNED, MESH_ALIGN_UNKNOWN, MESH_ALIGN_WAITING
from meshfield.node_panel import (
    FRESH_WARN_S,
    IconToggle,
    battery_tone,
    format_freshness,
    freshness_tone,
    node_badge,
)


class NodePanelTests(unittest.TestCase):
    def test_freshness_tones(self) -> None:
        self.assertEqual(freshness_tone(4), "ok")
        self.assertEqual(freshness_tone(90), "warn")
        self.assertEqual(freshness_tone(FRESH_WARN_S), "bad")
        self.assertEqual(freshness_tone(None), "unknown")

    def test_battery_tones(self) -> None:
        self.assertEqual(battery_tone(101), "ok")
        self.assertEqual(battery_tone(55), "warn")
        self.assertEqual(battery_tone(25), "bad")
        self.assertEqual(battery_tone(None), "unknown")

    def test_format_freshness(self) -> None:
        self.assertEqual(format_freshness(4), "4s")
        self.assertEqual(format_freshness(72), "1 min 12")
        self.assertEqual(format_freshness(600), "10 min")
        self.assertEqual(format_freshness(None), "—")

    def test_badge_priority(self) -> None:
        label, tone, _tip = node_badge(
            is_local=False,
            ignored=True,
            sync_code=MESH_ALIGN_ALIGNED,
            age_s=10,
        )
        self.assertEqual(tone, "unknown")
        self.assertIn("IGNOR", label.upper())

        label, tone, _tip = node_badge(
            is_local=False,
            ignored=False,
            sync_code=MESH_ALIGN_ALIGNED,
            age_s=FRESH_WARN_S + 1,
        )
        self.assertEqual(tone, "bad")

        label, tone, _tip = node_badge(
            is_local=False,
            ignored=False,
            sync_code=MESH_ALIGN_ALIGNED,
            age_s=20,
        )
        self.assertEqual(tone, "ok")
        self.assertEqual(label, "SYNC")

        label, tone, _tip = node_badge(
            is_local=False,
            ignored=False,
            sync_code=MESH_ALIGN_WAITING,
            age_s=20,
        )
        self.assertEqual(tone, "warn")
        self.assertNotIn("?", label)

        label, tone, _tip = node_badge(
            is_local=False,
            ignored=False,
            sync_code=MESH_ALIGN_UNKNOWN,
            age_s=20,
        )
        self.assertEqual(tone, "unknown")
        self.assertEqual(label, "")
        self.assertNotIn("?", label)

    def test_icon_toggle_states_and_size(self) -> None:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        btn = IconToggle(IconToggle.KIND_SYNC)
        self.assertEqual(btn.sizeHint().width(), 28)
        self.assertEqual(btn.sizeHint().height(), 28)
        btn.set_visual_state(IconToggle.STATE_PENDING)
        self.assertEqual(btn.visual_state(), IconToggle.STATE_PENDING)
        btn.set_visual_state(IconToggle.STATE_ON)
        self.assertEqual(btn.visual_state(), IconToggle.STATE_ON)
        btn.set_visual_state(IconToggle.STATE_OFF)
        self.assertEqual(btn.visual_state(), IconToggle.STATE_OFF)
        # Pas de texte incrusté — uniquement le SVG + chrome.
        self.assertEqual(btn.text(), "")
        del app

    def test_battery_gauge_usb_powered(self) -> None:
        from PySide6.QtWidgets import QApplication

        from meshfield.node_panel import BatteryGauge

        app = QApplication.instance() or QApplication([])
        gauge = BatteryGauge()
        # 101% = alimenté USB : libellé USB + tension si > 0.
        gauge.set_reading(101, 5.02)
        self.assertIn("USB", gauge.toolTip())
        self.assertIn("5.02", gauge.toolTip())
        # Tension nulle ou négative : jamais affichée.
        gauge.set_reading(101, -0.0)
        self.assertNotIn("V", gauge.toolTip())
        gauge.set_reading(55, 3.9)
        self.assertIn("55", gauge.toolTip())
        self.assertIn("3.90", gauge.toolTip())
        del app

    def test_node_card_sync_toggle_and_badge_are_separate(self) -> None:
        from PySide6.QtWidgets import QApplication

        from meshfield.node_panel import NodeCard

        app = QApplication.instance() or QApplication([])
        card = NodeCard()
        now = time.time()
        node = {"id": "!b", "short_name": "b", "long_name": "Ben", "last_heard": now}
        # Sync activée + statut « en cours » : le bouton reste ON (toggle),
        # la pastille porte seule le verdict.
        card.bind(
            node,
            picked=False,
            ignored=False,
            sync_code=MESH_ALIGN_WAITING,
            sync_tip="tip",
            dist_text="—",
            snr_text="5.8",
            now=now,
        )
        self.assertTrue(card.sync_btn.isChecked())
        self.assertEqual(card.sync_btn.visual_state(), IconToggle.STATE_ON)
        self.assertIn("◐", card.sync_badge.text())
        self.assertFalse(card.sync_badge.isHidden())
        # Sync désactivée : bouton OFF, pastille passée à IGNORÉ.
        card.bind(
            node,
            picked=False,
            ignored=True,
            sync_code=MESH_ALIGN_UNKNOWN,
            sync_tip="",
            dist_text="—",
            snr_text="",
            now=now,
        )
        self.assertFalse(card.sync_btn.isChecked())
        self.assertEqual(card.sync_btn.visual_state(), IconToggle.STATE_OFF)
        self.assertIn("IGNOR", card.sync_badge.text().upper())
        del app


if __name__ == "__main__":
    unittest.main()
