# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Ports règle 8 : contrats courts testables sans radio ni écran."""

from __future__ import annotations

import unittest

from meshfield.ports import FrameDispatcher, SyncAckPort
from meshfield.tactical import TacticalSync, encode_ack, encode_object, payload_crc


class PortsTests(unittest.TestCase):
    def test_frame_dispatcher_registers_without_ifs(self) -> None:
        seen: list[str] = []
        dispatch = FrameDispatcher()
        dispatch.register("node_status", lambda info: seen.append(str(info.get("frame"))))
        self.assertTrue(dispatch.dispatch("node_status", {"frame": "node_status"}))
        self.assertFalse(dispatch.dispatch("unknown", {}))
        self.assertEqual(seen, ["node_status"])
        self.assertIn("node_status", dispatch.known())

    def test_ack_port_queues_one_by_one(self) -> None:
        sync = TacticalSync(clock=lambda: 0.0)
        queue: list[tuple[bytes, int]] = []
        port = SyncAckPort(sync, queue)
        payload = encode_object("waypoint", 1, 0, [[48.0, 2.0]], uuid_value="0000000000000001")
        crc = payload_crc(payload)
        sync.track("waypoint", 1, payload, 0, sent=True, now=0)
        ack = port.build_display_ack("waypoint", 1, crc)
        self.assertIsNotNone(ack)
        assert ack is not None
        port.enqueue_display_ack(ack, 2)
        first = port.poll_queued_ack()
        self.assertEqual(first, (ack, 2))
        self.assertIsNone(port.poll_queued_ack())
        self.assertTrue(port.note_peer_display_ack("waypoint", 1, crc))

    def test_ack_port_dedups_identical_payload(self) -> None:
        sync = TacticalSync(clock=lambda: 0.0)
        queue: list[tuple[bytes, int]] = []
        port = SyncAckPort(sync, queue)
        ack = encode_ack("waypoint", 12, 0x9B35ED68)
        port.enqueue_display_ack(ack, 0)
        port.enqueue_display_ack(ack, 0)
        port.enqueue_display_ack(bytes(ack), 1)  # même octets, autre canal → ignoré
        self.assertEqual(len(queue), 1)
        self.assertEqual(port.poll_queued_ack(), (ack, 0))
        self.assertIsNone(port.poll_queued_ack())


if __name__ == "__main__":
    unittest.main()
