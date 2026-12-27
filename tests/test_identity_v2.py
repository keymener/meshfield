# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Identité « option B / v2 » : id3 24 bits, uuid8, crc24, mint, migration."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from meshfield.store import MessageStore
from meshfield.tactical import (
    DATA_PAYLOAD_LEN,
    MAX_INVENTORY,
    crc24,
    decode_payload,
    derive_id3_from_uuid,
    encode_ack,
    encode_inventory,
    encode_object,
    encode_truth_digest,
    inspect_payload,
    new_uuid,
    payload_crc,
    truth_digest_from_objects,
    uuid8_hex,
)

UUID_LEGACY = "00112233-4455-6677-8899-aabbccddeeff"
UUID_LEGACY_HEX8 = "0011223344556677"
# id3 dérivé attendu : (0x00<<16)|(0x11<<8)|(0x22|0x80)
ID3_DERIVED = (0x00 << 16) | (0x11 << 8) | (0x22 | 0x80)


def _insert_legacy_row(
    path: Path,
    campaign_id: str,
    kind: str,
    object_id: int,
    uuid_value: str,
) -> None:
    """Insère une ligne « d'avant la v2 » (uuid 36 caractères) en SQL brut."""
    con = sqlite3.connect(path)
    try:
        con.execute(
            """
            INSERT INTO tactical_objects
                (campaign_id, kind, object_id, icon, points, source_id, direction, ts,
                 note, author, uuid, created_at, updated_at, deleted)
            VALUES (?, ?, ?, 0, '[[48.0,2.0]]', '!me', 'out', 0, '', '', ?, 0, 0, 0)
            """,
            (campaign_id, kind, int(object_id), uuid_value),
        )
        con.commit()
    finally:
        con.close()


def _make_legacy_store(folder: str, rows: list[tuple[str, int, str]]) -> tuple[Path, str]:
    """Base initialisée puis « régressée » en v1 : lignes legacy + flag retiré.

    ``rows`` = liste de (kind, old_object_id, uuid_legacy).
    Retourne (chemin, campaign_id). Rouvrir MessageStore déclenche la migration.
    """
    path = Path(folder) / "messages.sqlite"
    store = MessageStore(path)
    campaign_id = store.active_campaign()["id"]
    for kind, object_id, uuid_value in rows:
        _insert_legacy_row(path, campaign_id, kind, object_id, uuid_value)
    con = sqlite3.connect(path)
    try:
        con.execute("DELETE FROM app_meta WHERE key = 'identity_v2_done'")
        con.commit()
    finally:
        con.close()
    return path, campaign_id


class Crc24Tests(unittest.TestCase):
    def test_crc24_truncates_crc32_to_24_bits(self) -> None:
        # crc24(crc32) = (crc32 >> 8) & 0xFFFFFF
        self.assertEqual(crc24(0x12345678), 0x123456)
        self.assertEqual(crc24(0xFF000000), 0xFF0000)
        self.assertEqual(crc24(0x00000000), 0)
        self.assertEqual(crc24(0xFFFFFFFF), 0xFFFFFF)
        self.assertEqual(crc24(0x1ABCDEF0), 0x1ABCDE)


class Uuid8Tests(unittest.TestCase):
    def test_new_uuid_is_16_lowercase_hex(self) -> None:
        value = new_uuid()
        self.assertEqual(len(value), 16)
        self.assertEqual(value, value.lower())
        int(value, 16)  # hex valide
        self.assertNotEqual(new_uuid(), new_uuid())

    def test_uuid8_hex_strips_dashes_and_truncates(self) -> None:
        self.assertEqual(uuid8_hex(UUID_LEGACY), UUID_LEGACY_HEX8)
        self.assertEqual(uuid8_hex(UUID_LEGACY_HEX8), UUID_LEGACY_HEX8)
        self.assertEqual(uuid8_hex(""), "")
        self.assertEqual(uuid8_hex("xyz"), "")

    def test_derive_id3_marks_derived_space_and_is_deterministic(self) -> None:
        expected = (0x00 << 16) | (0x11 << 8) | (0x22 | 0x80)
        self.assertEqual(derive_id3_from_uuid(UUID_LEGACY), expected)
        # Même uuid (avec ou sans tirets) → même id3, sur tous les appareils.
        self.assertEqual(
            derive_id3_from_uuid(UUID_LEGACY),
            derive_id3_from_uuid(UUID_LEGACY.replace("-", "")),
        )
        self.assertGreaterEqual(derive_id3_from_uuid(UUID_LEGACY) & 0xFF, 0x80)
        self.assertEqual(ID3_DERIVED, expected)


class MintTests(unittest.TestCase):
    def test_mint_node16_plus_counter(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = MessageStore(Path(folder) / "messages.sqlite")
            first = store.next_tactical_id("waypoint", 0x1234)
            self.assertEqual(first, (0x1234 << 8) | 1)
            # Compteur par campagne (partagé entre kinds), pas par kind.
            second = store.next_tactical_id("polygon", 0x1234)
            self.assertEqual(second, (0x1234 << 8) | 2)
            # Octet bas ≤ 0x7F : disjoint de l'espace « dérivé » (≥ 0x80).
            self.assertLessEqual(first & 0xFF, 0x7F)
            self.assertLessEqual(second & 0xFF, 0x7F)

    def test_mint_counter_persists_across_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "messages.sqlite"
            store = MessageStore(path)
            store.next_tactical_id("waypoint", 0xAB)
            store.next_tactical_id("waypoint", 0xAB)
            reopened = MessageStore(path)
            self.assertEqual(reopened.next_tactical_id("waypoint", 0xAB), (0xAB << 8) | 3)

    def test_mint_counter_is_per_campaign(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = MessageStore(Path(folder) / "messages.sqlite")
            first_campaign = store.active_campaign()["id"]
            store.next_tactical_id("waypoint", 0x77)
            other = store.create_campaign("Autre")
            store.set_active_campaign(other["id"], name=other["name"], raz=True)
            # Nouveau campaign → compteur repart à 1.
            self.assertEqual(store.next_tactical_id("waypoint", 0x77), (0x77 << 8) | 1)
            store.set_active_campaign(first_campaign, raz=True)
            # Retour sur la 1re campagne → le compteur avait été persisté à 1.
            self.assertEqual(store.next_tactical_id("waypoint", 0x77), (0x77 << 8) | 2)

    def test_mint_wraps_at_0x7f(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = MessageStore(Path(folder) / "messages.sqlite")
            campaign_id = store.active_campaign()["id"]
            store.meta_set(f"idcounter_{campaign_id}", "127")
            wrapped = store.next_tactical_id("waypoint", 0x55)
            self.assertEqual(wrapped, (0x55 << 8) | 1)
            self.assertEqual(store.meta_get(f"idcounter_{campaign_id}"), "1")


class MigrationTests(unittest.TestCase):
    def test_migration_derives_id3_and_stores_uuid8(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path, _campaign = _make_legacy_store(folder, [("waypoint", 5, UUID_LEGACY)])
            migrated = MessageStore(path)
            rows = migrated.tactical_known()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["object_id"], ID3_DERIVED)
            self.assertEqual(rows[0]["uuid"], UUID_LEGACY_HEX8)
            # Flag posé : une réouverture ne re-migre pas.
            again = MessageStore(path)
            self.assertEqual(again.tactical_known()[0]["object_id"], ID3_DERIVED)
            self.assertEqual(again.tactical_known()[0]["uuid"], UUID_LEGACY_HEX8)

    def test_migration_empty_uuid_regenerates_uuid8(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path, _campaign = _make_legacy_store(folder, [("waypoint", 7, "")])
            migrated = MessageStore(path)
            row = migrated.tactical_known()[0]
            self.assertEqual(len(row["uuid"]), 16)
            int(row["uuid"], 16)
            # id3 dérivé de l'uuid8 regénéré, octet bas ≥ 0x80.
            self.assertEqual(row["object_id"], derive_id3_from_uuid(row["uuid"]))
            self.assertGreaterEqual(row["object_id"] & 0xFF, 0x80)

    def test_migration_is_deterministic_same_uuid_same_id3(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path, _campaign = _make_legacy_store(
                folder,
                [("waypoint", 1, UUID_LEGACY), ("polygon", 2, UUID_LEGACY)],
            )
            migrated = MessageStore(path)
            ids = {row["kind"]: row["object_id"] for row in migrated.tactical_known()}
            self.assertEqual(ids["waypoint"], ID3_DERIVED)
            self.assertEqual(ids["polygon"], ID3_DERIVED)

    def test_migration_resolves_local_collision_by_incrementing_low_byte(self) -> None:
        # Même 6 premiers caractères hex → même id3 dérivé (0xAABBCC) : collision locale.
        uuid_a = "aabbcc00-1111-4000-8000-000000000001"
        uuid_b = "aabbcc00-2222-4000-8000-000000000002"
        with tempfile.TemporaryDirectory() as folder:
            path, _campaign = _make_legacy_store(
                folder, [("waypoint", 1, uuid_a), ("waypoint", 2, uuid_b)]
            )
            migrated = MessageStore(path)
            rows = {row["uuid"]: row["object_id"] for row in migrated.tactical_known()}
            self.assertEqual(len(rows), 2)
            derived = (0xAA << 16) | (0xBB << 8) | (0xCC | 0x80)
            self.assertEqual(derived, 0xAABBCC)
            # Tri par uuid8 : « aabbcc0011114000 » < « aabbcc0022224000 »
            # → le premier garde l'id3 dérivé, le second incrémente l'octet bas.
            self.assertEqual(rows["aabbcc0011114000"], 0xAABBCC)
            self.assertEqual(rows["aabbcc0022224000"], 0xAABBCD)

    def test_migration_collision_wraps_low_byte_at_0x80(self) -> None:
        uuid_a = "aabbff00-1111-4000-8000-000000000001"
        uuid_b = "aabbff00-2222-4000-8000-000000000002"
        with tempfile.TemporaryDirectory() as folder:
            path, _campaign = _make_legacy_store(
                folder, [("waypoint", 1, uuid_a), ("waypoint", 2, uuid_b)]
            )
            migrated = MessageStore(path)
            rows = {row["uuid"]: row["object_id"] for row in migrated.tactical_known()}
            self.assertEqual(rows["aabbff0011114000"], 0xAABBFF)
            # 0xFF + 1 déborde → wrap à 0x80.
            self.assertEqual(rows["aabbff0022224000"], 0xAABB80)

    def test_migration_reids_ack_hidden_and_drops_orphans(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path, campaign_id = _make_legacy_store(folder, [("waypoint", 5, UUID_LEGACY)])
            con = sqlite3.connect(path)
            try:
                con.execute(
                    "INSERT INTO tactical_ack (campaign_id, kind, object_id, crc)"
                    " VALUES (?, 'waypoint', 5, 123)",
                    (campaign_id,),
                )
                con.execute(
                    "INSERT INTO tactical_hidden (campaign_id, kind, object_id, crc)"
                    " VALUES (?, 'waypoint', 5, 456)",
                    (campaign_id,),
                )
                # Orphelin : ancien id inconnu du mapping → supprimé.
                con.execute(
                    "INSERT INTO tactical_ack (campaign_id, kind, object_id, crc)"
                    " VALUES (?, 'waypoint', 999, 789)",
                    (campaign_id,),
                )
                con.execute(
                    "INSERT INTO truth_snapshots (campaign_id, set_crc, fingerprints, saved_at)"
                    " VALUES (?, 1, x'00', 0)",
                    (campaign_id,),
                )
                con.execute("DELETE FROM app_meta WHERE key = 'identity_v2_done'")
                con.commit()
            finally:
                con.close()
            migrated = MessageStore(path)
            self.assertEqual(migrated.display_acks(), {("waypoint", ID3_DERIVED): 123})
            self.assertEqual(migrated.hidden_crc("waypoint", ID3_DERIVED), 456)
            self.assertIsNone(migrated.hidden_crc("waypoint", 999))
            # truth_snapshots vidés (format de blob changé).
            con = sqlite3.connect(path)
            try:
                remaining = con.execute("SELECT COUNT(*) FROM truth_snapshots").fetchone()[0]
                flag = con.execute(
                    "SELECT value FROM app_meta WHERE key = 'identity_v2_done'"
                ).fetchone()
            finally:
                con.close()
            self.assertEqual(remaining, 0)
            self.assertEqual(str(flag[0]), "1")


class InventoryV2Tests(unittest.TestCase):
    def test_30_items_fit_in_one_packet(self) -> None:
        items = [
            {"kind": "waypoint", "object_id": index, "crc": 0x12340000 + index}
            for index in range(1, 31)
        ]
        frames = encode_inventory(items)
        self.assertEqual(len(frames), 1)
        self.assertLessEqual(len(frames[0]), DATA_PAYLOAD_LEN)
        self.assertEqual(len(frames[0]), 2 + 30 * 7)
        seen = inspect_payload(frames[0])
        self.assertEqual(seen["frame"], "inventory")
        self.assertEqual(len(seen["items"]), 30)
        self.assertEqual(seen["items"][0]["object_id"], 1)
        # Wire = crc24 tronqué.
        self.assertEqual(seen["items"][0]["crc"], crc24(0x12340001))

    def test_inventory_chunking_and_empty_frame(self) -> None:
        self.assertEqual(encode_inventory([]), [bytes((0x0D, 0x00))])
        items = [
            {"kind": "waypoint", "object_id": index, "crc": index}
            for index in range(1, MAX_INVENTORY + 2)
        ]
        frames = encode_inventory(items)
        self.assertEqual(len(frames), 2)
        self.assertEqual(len(frames[0]), 2 + MAX_INVENTORY * 7)
        self.assertEqual(len(frames[1]), 2 + 7)


class RoundTripV2Tests(unittest.TestCase):
    def test_record_round_trip(self) -> None:
        payload = encode_object(
            "polygon", 0x123456, 2,
            [[48.0, 2.0], [48.1, 2.1], [48.2, 2.0]],
            note="zone nord", author="6tm2",
            uuid_value="0123456789abcdef", created_at=1000, updated_at=2000,
        )
        self.assertEqual(payload[0], 0x0C)
        self.assertLessEqual(len(payload), DATA_PAYLOAD_LEN)
        found = decode_payload(payload)
        self.assertEqual(found["kind"], "polygon")
        self.assertEqual(found["object_id"], 0x123456)
        self.assertEqual(found["uuid"], "0123456789abcdef")
        self.assertEqual(found["note"], "zone nord")
        self.assertEqual(found["author"], "6tm2")
        self.assertEqual(found["created_at"], 1000)
        self.assertEqual(found["updated_at"], 2000)
        self.assertFalse(found["deleted"])
        self.assertEqual(len(found["points"]), 3)

    def test_ack_round_trip(self) -> None:
        ack = encode_ack("route", 0xABCDEF, 0xDEADBEEF)
        self.assertEqual(ack[0], 0x0E)
        self.assertEqual(len(ack), 9)
        seen = inspect_payload(ack)
        self.assertEqual(seen["frame"], "ack")
        self.assertEqual(seen["kind"], "route")
        self.assertEqual(seen["object_id"], 0xABCDEF)
        self.assertEqual(seen["crc"], 0xDEADBEEF)

    def test_truth_round_trip(self) -> None:
        campaign = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        obj = {
            "kind": "waypoint",
            "object_id": 0x1234,
            "icon": 1,
            "points": [[48.0, 2.0]],
            "direction": "out",
            "uuid": "0123456789abcdef",
            "created_at": 1,
            "updated_at": 2,
            "deleted": False,
        }
        digest = truth_digest_from_objects(campaign, [obj])
        frame = encode_truth_digest(digest)
        self.assertEqual(frame[0], 0x0F)
        self.assertEqual(len(frame), 34)
        seen = inspect_payload(frame)
        self.assertEqual(seen["frame"], "truth")
        self.assertEqual(seen["campaign_id"], campaign)
        self.assertEqual(seen["alive_count"], 1)
        self.assertEqual(seen["tomb_count"], 0)
        self.assertEqual(seen["set_crc"], digest["set_crc"])
        self.assertEqual(seen["tomb_crc"], digest["tomb_crc"])

    def test_legacy_type_bytes_are_not_decoded(self) -> None:
        for legacy in (0x01, 0x02, 0x03, 0x04, 0x06, 0x07, 0x0B):
            self.assertIsNone(inspect_payload(bytes((legacy, 0, 0, 0, 0, 0, 0, 0))))
            self.assertIsNone(decode_payload(bytes((legacy, 0, 0, 0, 0, 0, 0, 0))))

    def test_payload_crc_is_full_crc32(self) -> None:
        payload = encode_object("waypoint", 1, 0, [[48.0, 2.0]], uuid_value="0000000000000001")
        crc = payload_crc(payload)
        self.assertGreater(crc, 0xFFFFFF)  # crc32 complet, pas tronqué
        self.assertEqual(crc24(crc), (crc >> 8) & 0xFFFFFF)


if __name__ == "__main__":
    unittest.main()
