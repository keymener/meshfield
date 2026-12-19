# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""L'ACK d'affichage survit au redémarrage, tant que l'objet n'a pas changé."""

import tempfile
import unittest
from pathlib import Path

from meshfield.i18n import SYNC_DISPLAYED, SYNC_PENDING, SYNC_STORED, remembered_sync
from meshfield.store import MessageStore


class DisplayAckTests(unittest.TestCase):
    def test_same_crc_stays_displayed_after_restart(self) -> None:
        self.assertEqual(remembered_sync("", 7, 7), SYNC_DISPLAYED)
        self.assertEqual(remembered_sync("", 7, 8), SYNC_STORED)
        self.assertEqual(remembered_sync(SYNC_PENDING, 7, 7), SYNC_PENDING)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "messages.sqlite"
            store = MessageStore(path)
            store.remember_display([("waypoint", 4, 0xABC)])
            reopened = MessageStore(path)
            self.assertEqual(reopened.display_acks(), {("waypoint", 4): 0xABC})


if __name__ == "__main__":
    unittest.main()
