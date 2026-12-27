# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Profils radio : région/modem locaux, pas de 868 en dur."""

from __future__ import annotations

import unittest

from meshfield.radio_quota import resolve_profile
from meshfield.tactical import TacticalSync, encode_object


class RadioQuotaTests(unittest.TestCase):
    def test_eu868_longfast_is_duty_limited_slower_than_us(self) -> None:
        eu = resolve_profile("EU_868", "LONG_FAST")
        us = resolve_profile("US", "LONG_FAST")
        self.assertTrue(eu.duty_limited)
        self.assertFalse(us.duty_limited)
        self.assertGreater(eu.min_tx_interval_s, us.min_tx_interval_s)
        self.assertGreater(eu.duty_hold_s, us.duty_hold_s)
        self.assertEqual(eu.label, "EU_868/LONG_FAST")
        self.assertEqual(us.label, "US/LONG_FAST")

    def test_unknown_region_is_prudent_not_open(self) -> None:
        unknown = resolve_profile(None, "LONG_FAST")
        us = resolve_profile("US", "LONG_FAST")
        self.assertTrue(unknown.duty_limited)
        self.assertGreaterEqual(unknown.min_tx_interval_s, us.min_tx_interval_s)

    def test_slower_modem_increases_interval(self) -> None:
        fast = resolve_profile("EU_868", "LONG_FAST")
        slow = resolve_profile("EU_868", "LONG_SLOW")
        self.assertGreater(slow.min_tx_interval_s, fast.min_tx_interval_s)

    def test_sync_uses_local_profile_hold_and_interval(self) -> None:
        now = [0.0]
        sync = TacticalSync(clock=lambda: now[0])
        sync.set_local_radio("EU_868", "LONG_FAST")
        payload = encode_object("waypoint", 1, 0, [[49.0, 2.0]], uuid_value="0000000000000001")
        sync.track("waypoint", 1, payload, 0, sent=True, now=0.0)
        sync.note_tx(now=0.0)
        self.assertEqual(sync.saturation_state(now=1.0), "deferred")
        self.assertFalse(sync.can_emit(now=1.0))
        self.assertEqual(sync.due(now=1.0, limit=1), [])

        until = sync.note_duty_cycle(now=20.0)
        self.assertAlmostEqual(until, 20.0 + sync.radio_profile().duty_hold_s)
        self.assertEqual(sync.saturation_state(now=20.0), "held")
        now[0] = until
        self.assertTrue(sync.can_emit())
        self.assertEqual(len(sync.due(limit=1)), 1)

    def test_us_profile_allows_faster_resume_than_eu(self) -> None:
        eu = TacticalSync(clock=lambda: 0.0)
        eu.set_local_radio("EU_868", "LONG_FAST")
        us = TacticalSync(clock=lambda: 0.0)
        us.set_local_radio("US", "LONG_FAST")
        eu.note_duty_cycle(now=0.0)
        us.note_duty_cycle(now=0.0)
        self.assertTrue(eu.tx_held(now=60.0))
        self.assertFalse(us.tx_held(now=60.0))


if __name__ == "__main__":
    unittest.main()
