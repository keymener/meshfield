# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Vérifications sans radio : messages, tuiles, nœuds, refus d'envoi."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import unittest.mock
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication

from meshfield.map_layers import LAYER_WAYPOINTS, overlay_stack
from meshfield.paths import assets_dir
from meshfield.ports import TileStoresPort
from meshfield.radio import (
    LINK_BLE,
    LINK_SERIAL,
    RadioWorker,
    ack_matches_destination,
    delivery_glyph,
    delivery_label,
    delivery_tone,
    describe_delivery,
    describe_local_device,
    filter_channel_peers,
    filter_map_nodes,
    format_link_error,
    active_channel_index,
    list_channels,
    node_on_channel,
    normalize_node,
    parse_text_packet,
    peer_for_packet,
)
from meshfield.store import MessageStore
from meshfield.tactical import (
    HEAL_GAP_S,
    MAX_RECORD_POINTS,
    MAX_VERTICES,
    TACTICAL_PORT_NUM,
    FetchSession,
    JoinCatchup,
    PeerSyncBook,
    SYNC_COMPLETE,
    SYNC_PARTIAL,
    SYNC_PENDING,
    SYNC_UNKNOWN,
    MESH_ALIGN_ALIGNED,
    MESH_ALIGN_IDLE,
    MESH_ALIGN_UNKNOWN,
    MESH_ALIGN_WAITING,
    TRUTH_ALIGNED,
    TRUTH_DIVERGED,
    TRUTH_UNKNOWN,
    TacticalError,
    TacticalSync,
    truth_divergence_action,
    accept_revision,
    authored_inventory_match,
    crc24,
    decode_payload,
    derive_id3_from_uuid,
    encode_ack,
    encode_inventory,
    encode_object,
    encode_sync_req,
    encode_stored,
    encode_truth_digest,
    canonical_bytes,
    fingerprints_crc,
    inspect_payload,
    living_fingerprints,
    new_uuid,
    objects_absent_from_fingerprints,
    pack_fingerprint_blob,
    payload_crc,
    recovery_notice,
    truth_digest_from_objects,
    unpack_fingerprint_blob,
    uuid8_hex,
)
from meshfield.tiles import (
    MAX_PRELOAD_TILES,
    OVERLAY_PROVIDER,
    TERRARIUM_PROVIDER,
    TILE_URL,
    LocalTileServer,
    TileStore,
    bulk_download_allowed,
    count_tiles,
    describe_preload,
    download_tiles,
    encode_png,
    placeholder_png,
    png_size,
    xyz_to_tms_y,
)

APP = QCoreApplication.instance() or QCoreApplication([])


class MessageStoreTests(unittest.TestCase):
    def test_recent_is_chronological(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = MessageStore(Path(folder) / "messages.sqlite")
            store.add("in", "!a", "Ada", "un", ts=10)
            store.add("out", "!b", "Ben", "deux", ts=20)
            store.add("in", "!a", "Ada", "secret", channel=1, ts=30)
            store.add("in", "!c", "Cia", "direct", channel=0, peer_id="!c", ts=40)
            rows = store.recent()
            self.assertEqual([row["text"] for row in rows], ["un", "deux"])
            self.assertEqual(rows[1]["direction"], "out")
            self.assertEqual([row["text"] for row in store.recent(channel=1)], ["secret"])
            self.assertEqual([row["text"] for row in store.recent(peer_id="!c")], ["direct"])
            self.assertEqual([row["text"] for row in store.messages_about("!a")], ["un", "secret"])
            self.assertEqual([row["text"] for row in store.messages_about("!c")], ["direct"])
            store.add("out", "!b", "Ben", "ping", packet_id=7, status="en attente", ack_kind="direct")
            updated = store.set_status(7, "reçu")
            self.assertEqual(updated["status"], "reçu")
            self.assertEqual(store.find_packet(7)["ack_kind"], "direct")
            pending = store.add("out", "!me", "Moi", "file", status="en attente", packet_id=0)
            bound = store.update_message(pending["id"], packet_id=11, status="en attente", sender_name="ME")
            self.assertEqual(bound["packet_id"], 11)
            self.assertEqual(bound["sender_name"], "ME")
            self.assertEqual(store.find_packet(11)["text"], "file")
            store.upsert_tactical("waypoint", 4, 1, [[48.1, 2.2]], "!me", "out", ts=70)
            store.upsert_tactical("waypoint", 4, 2, [[48.2, 2.3]], "!other", "in", ts=80)
            store.upsert_tactical("polygon", 8, 0, [[1, 2], [3, 4], [5, 6]], "!me", "out", ts=90)
            objects = store.tactical_objects()
            self.assertEqual([item["object_id"] for item in objects], [4, 8])
            self.assertEqual(objects[0]["icon"], 2)
            self.assertEqual(objects[0]["points"], [[48.2, 2.3]])
            self.assertEqual(objects[0]["direction"], "in")
            self.assertEqual(objects[0]["author"], "")
            store.upsert_tactical(
                "waypoint", 4, 2, [[48.2, 2.3]], "!other", "in", note="relais", author="6tm2"
            )
            named = next(item for item in store.tactical_objects() if item["object_id"] == 4)
            self.assertEqual(named["author"], "6tm2")
            # Mint v2 : id3 = (node16 << 8) | compteur persistant par campagne.
            self.assertEqual(store.next_tactical_id("waypoint", 0xAB), (0xAB << 8) | 1)
            self.assertEqual(store.next_tactical_id("polygon", 0xAB), (0xAB << 8) | 2)
            from meshfield.tactical import encode_object, payload_crc

            store.hide_tactical(
                [{"kind": "waypoint", "object_id": 4, "crc": payload_crc(encode_object(
                    "waypoint", 4, 2, [[48.2, 2.3]], "relais", "6tm2",
                    uuid_value="0000000000000004",
                ))}]
            )
            self.assertEqual(
                [item["object_id"] for item in store.tactical_objects()],
                [8],
            )
            self.assertEqual(store.hidden_crc("waypoint", 4), payload_crc(encode_object(
                "waypoint", 4, 2, [[48.2, 2.3]], "relais", "6tm2",
                uuid_value="0000000000000004",
            )))
            store.clear_hidden()
            self.assertIsNone(store.hidden_crc("waypoint", 4))
            store.add("in", "!b", "Ben", "famille", channel=1, ts=50)
            store.add("in", "!c", "Cia", "direct-prive", channel=1, peer_id="!c", ts=60)
            self.assertEqual(store.channel_senders(1), {"!a", "!b"})
            store.note_channel_hearer(1, "!d")
            store.note_channel_hearer(1, "!d")
            store.note_channel_hearer(2, "!e")
            self.assertEqual(store.channel_hearers(1), {"!d"})
            # Membres = hearers seulement (pas les textos : index collant après swap canal).
            self.assertEqual(store.channel_members(1), {"!d"})
            self.assertEqual(store.channel_members(2), {"!e"})
            store.clear_channel_hearers()
            self.assertEqual(store.channel_members(1), set())
            self.assertEqual(store.channel_senders(1), {"!a", "!b"})
            store.note_channel_hearer(0, "!team")
            store.note_channel_hearer(1, "!pub")
            store.remap_channel_hearers(
                [(0, "Phoebe", "PRIMARY"), (1, "LongFast", "SECONDARY")],
                [
                    {"index": 0, "name": "LongFast", "role": "PRIMARY"},
                    {"index": 1, "name": "Phoebe", "role": "SECONDARY"},
                ],
            )
            self.assertEqual(store.channel_members(0), {"!pub"})
            self.assertEqual(store.channel_members(1), {"!team"})
            store.set_map_pick("!b", True)
            store.set_map_pick("!c", True)
            store.set_map_pick("!c", False)
            self.assertEqual(store.map_picks(), {"!b"})
            store.set_sync_ignore("!d", True)
            store.set_sync_ignore("!e", True)
            store.set_sync_ignore("!e", False)
            self.assertEqual(store.sync_ignore(), {"!d"})


class TileTests(unittest.TestCase):
    def test_placeholder_is_a_gray_png_with_text(self) -> None:
        image = placeholder_png()
        self.assertEqual(png_size(image), (256, 256))
        solid = encode_png([[(214, 216, 214) for _ in range(256)] for _ in range(256)])
        self.assertNotEqual(image, solid)

    def test_mbtiles_flips_y_to_tms(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tiles.mbtiles"
            store = TileStore(path, min_interval=0)
            payload = b"\x89PNG\r\n\x1a\ncache"
            store.put_tile(2, 1, 0, payload)
            self.assertEqual(store.get_tile(2, 1, 0), payload)
            con = sqlite3.connect(path)
            try:
                row = con.execute(
                    "SELECT tile_row FROM tiles WHERE zoom_level = 2 AND tile_column = 1"
                ).fetchone()
            finally:
                con.close()
            self.assertEqual(row[0], xyz_to_tms_y(2, 0))

    def test_old_osm_cache_is_discarded(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tiles.mbtiles"
            store = TileStore(path, min_interval=0)
            store.put_tile(1, 0, 0, b"\x89PNG\r\n\x1a\nblocked")
            con = sqlite3.connect(path)
            con.execute("DELETE FROM metadata WHERE name = 'tile_provider'")
            con.commit()
            con.close()
            reopened = TileStore(path, min_interval=0)
            self.assertIsNone(reopened.get_tile(1, 0, 0))

    def test_download_url_is_ign_plan_not_osm_bulk(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            seen = {}

            class Headers(dict):
                def get(self, key, default=None):  # type: ignore[override]
                    for k, v in self.items():
                        if k.lower() == str(key).lower():
                            return v
                    return default

            class Body:
                status = 200
                headers = Headers({"Content-Type": "image/png"})

                def read(self, _n=-1):
                    return b"\x89PNG\r\n\x1a\n" + b"\x00" * 16

                def __enter__(self):
                    return self

                def __exit__(self, *_args):
                    return False

            def opener(request, timeout=0):
                del timeout
                seen["url"] = request.full_url
                seen["ua"] = request.get_header("User-agent") or request.get_header("User-Agent")
                return Body()

            store = TileStore(
                Path(folder) / "tiles.mbtiles",
                opener=opener,
                min_interval=0,
                provider="ign-plan",
            )
            store.fetch_and_store(3, 1, 2)
            # XYZ : TILEROW = y carte (pas de flip TMS).
            self.assertIn("GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2", seen["url"])
            self.assertIn("TILEROW=2", seen["url"])
            self.assertIn("TILECOL=1", seen["url"])
            self.assertNotIn("tile.openstreetmap.org", seen["url"])
            self.assertTrue(TILE_URL.startswith("https://data.geopf.fr/"))
            self.assertIn("MeshField/", seen.get("ua") or "")

            # OSM provider : aucun fetch massif (règle 12).
            blocked = TileStore(
                Path(folder) / "tiles-osm.mbtiles",
                opener=opener,
                min_interval=0,
                provider="openstreetmap",
            )
            seen.clear()
            self.assertIsNone(blocked.fetch_and_store(3, 1, 2))
            self.assertEqual(seen, {})

    def test_satellite_url_is_ign_ortho(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            seen = {}

            class Headers(dict):
                def get(self, key, default=None):  # type: ignore[override]
                    for k, v in self.items():
                        if k.lower() == str(key).lower():
                            return v
                    return default

            class Body:
                status = 200
                headers = Headers({"Content-Type": "image/jpeg"})

                def read(self, _n=-1):
                    return b"\xff\xd8" + b"\x00" * 16 + b"\xd9"

                def __enter__(self):
                    return self

                def __exit__(self, *_args):
                    return False

            def opener(request, timeout=0):
                del timeout
                seen["url"] = request.full_url
                return Body()

            store = TileStore(
                Path(folder) / "tiles-satellite.mbtiles",
                opener=opener,
                min_interval=0,
                provider="ign-ortho",
            )
            store.fetch_and_store(5, 4, 9)
            # IGN WMTS PM : TILEROW = Y XYZ (ortho jpeg).
            self.assertIn("ORTHOIMAGERY.ORTHOPHOTOS", seen["url"])
            self.assertIn("TILEMATRIX=5", seen["url"])
            self.assertIn("TILECOL=4", seen["url"])
            self.assertIn("TILEROW=9", seen["url"])
            self.assertNotIn("arcgisonline.com", seen["url"])

    def test_basemap_attribution_key_follows_active_id(self) -> None:
        from meshfield.i18n import t as label
        from meshfield.map_layers import (
            attribution_key,
            basemap_ids,
            basemap_spec,
            bulk_ok,
            label_key,
            toggle_basemap,
        )
        from meshfield.tiles import TILE_PROVIDERS, bulk_download_allowed

        self.assertEqual(attribution_key("ign-plan"), "map_attr_ign")
        self.assertEqual(attribution_key("ign-ortho"), "map_attr_ign")
        self.assertEqual(basemap_spec("ign-plan")["attribution_key"], attribution_key("ign-plan"))
        self.assertEqual(basemap_spec("ign-ortho")["attribution_key"], attribution_key("ign-ortho"))
        self.assertEqual(label_key("ign-plan"), "map_source_ign_plan")
        self.assertEqual(label_key("ign-ortho"), "map_source_ign_ortho")
        self.assertEqual(toggle_basemap("ign-plan"), "ign-ortho")
        self.assertEqual(toggle_basemap("ign-ortho"), "ign-plan")
        self.assertEqual(attribution_key("openfreemap"), "map_attr_openfreemap")
        self.assertEqual(basemap_spec("openfreemap")["id"], "openfreemap")
        self.assertEqual(basemap_spec("openfreemap")["type"], "vector")
        self.assertIn("/styles/liberty", basemap_spec("openfreemap")["source"])
        self.assertNotIn("natural-earth", basemap_spec("openfreemap")["source"])
        self.assertNotIn("openfreemap", basemap_spec("ign-plan")["id"])
        self.assertEqual(basemap_spec("eox-cloudless")["id"], "eox-cloudless")
        self.assertEqual(attribution_key("eox-cloudless"), "map_attr_eox")
        self.assertEqual(label_key("eox-cloudless"), "map_source_eox")
        self.assertEqual(label_key("openfreemap"), "map_source_openfreemap")
        self.assertEqual(
            basemap_ids(),
            ["ign-plan", "ign-ortho", "eox-cloudless", "openfreemap"],
        )
        self.assertFalse(bulk_ok("openfreemap"))
        self.assertFalse(bulk_download_allowed("openfreemap", basemap_spec("openfreemap")["source"]))
        self.assertTrue(bulk_ok("ign-plan"))
        self.assertTrue(bulk_ok("ign-ortho"))
        self.assertFalse(bulk_ok("eox-cloudless"))
        self.assertFalse(bulk_download_allowed("eox-cloudless", TILE_PROVIDERS["eox-cloudless"]))
        self.assertTrue(bulk_download_allowed("ign-plan", TILE_PROVIDERS["ign-plan"]))
        self.assertEqual(label("map_attr_ign"), "© IGN · Licence Ouverte 2.0")
        self.assertEqual(label("map_attr_eox"), "EOxCloudless · cloudless.eox.at · EOX · Copernicus Sentinel 2020")
        self.assertEqual(label("map_source_ign_plan"), "Plan IGN")
        self.assertEqual(label("map_source_ign_ortho"), "Ortho IGN")
        self.assertEqual(label("map_source_eox"), "EOx Cloudless")
        self.assertEqual(label("map_source_openfreemap"), "OpenFreeMap")
        self.assertEqual(
            label("map_attr_openfreemap"),
            "OpenFreeMap © OpenMapTiles Data from OpenStreetMap",
        )
        self.assertEqual(label("map_cache_live"), "En direct, sans prefetch de zone.")
        self.assertNotIn("natural-earth", str(TILE_PROVIDERS))
        self.assertIn("PLANIGNV2", TILE_PROVIDERS["ign-plan"])
        self.assertIn("ORTHOPHOTOS", TILE_PROVIDERS["ign-ortho"])
        self.assertIn("s2cloudless-2020_3857", TILE_PROVIDERS["eox-cloudless"])
        self.assertIn("tiles.maps.eox.at", TILE_PROVIDERS["eox-cloudless"])
        self.assertNotIn("openfreemap", TILE_PROVIDERS["eox-cloudless"])

    def test_ign_fallback_dom_stays_and_manual_choice_holds(self) -> None:
        from meshfield.map_layers import attribution_key, displayed_basemap, ign_covers

        dom = {
            "guadeloupe": (16.24, -61.53),
            "martinique": (14.60, -61.07),
            "guyane": (4.92, -52.33),
            "reunion": (-20.88, 55.45),
            "mayotte": (-12.78, 45.23),
        }
        for name, (lat, lon) in dom.items():
            self.assertTrue(ign_covers(lat, lon), name)
            self.assertEqual(displayed_basemap("ign-plan", lat, lon), "ign-plan", name)
        self.assertEqual(displayed_basemap("ign-ortho", 4.92, -52.33), "ign-ortho")
        self.assertEqual(attribution_key(displayed_basemap("ign-plan", 16.24, -61.53)), "map_attr_ign")
        self.assertTrue(ign_covers(48.86, 2.35))
        berlin = (52.52, 13.40)
        tokyo = (35.68, 139.76)
        self.assertFalse(ign_covers(*berlin))
        self.assertFalse(ign_covers(*tokyo))
        self.assertEqual(displayed_basemap("ign-plan", *berlin), "eox-cloudless")
        self.assertEqual(displayed_basemap("ign-ortho", *tokyo), "eox-cloudless")
        self.assertEqual(attribution_key(displayed_basemap("ign-plan", *berlin)), "map_attr_eox")
        self.assertEqual(displayed_basemap("openfreemap", *berlin), "openfreemap")
        self.assertEqual(displayed_basemap("openfreemap", 48.86, 2.35), "openfreemap")
        self.assertEqual(displayed_basemap("eox-cloudless", *tokyo), "eox-cloudless")
        coverage = json.loads(
            (Path(__file__).resolve().parents[1] / "src" / "meshfield" / "ign_coverage.json").read_text(
                encoding="utf-8"
            )
        )
        kotlin = (
            Path(__file__).resolve().parents[1]
            / "android"
            / "app"
            / "src"
            / "main"
            / "java"
            / "org"
            / "meshfield"
            / "app"
            / "IgnCoverage.kt"
        ).read_text(encoding="utf-8")
        self.assertGreaterEqual(len(coverage["areas"]), 6)
        self.assertIn("guadeloupe", {area["id"] for area in coverage["areas"]})
        self.assertIn("mayotte", {area["id"] for area in coverage["areas"]})
        for area in coverage["areas"]:
            self.assertIn(f'"{area["id"]}"', kotlin)
            for edge in ("west", "south", "east", "north"):
                self.assertIn(str(area[edge]), kotlin)

    def test_world_zoom_and_cap(self) -> None:
        self.assertEqual(count_tiles(-85, -180, 85, 180, 0, 0), 1)
        self.assertEqual(count_tiles(-85, -180, 85, 180, 1, 1), 4)
        capped = count_tiles(-85, -180, 85, 180, 0, 12, cap=MAX_PRELOAD_TILES + 1)
        self.assertEqual(capped, MAX_PRELOAD_TILES + 1)
        self.assertIn("plus de 2000", describe_preload(capped) or "")
        self.assertIsNone(describe_preload(1))

    def test_fetch_caches_and_stops_when_offline(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            calls = {"n": 0}

            class Body:
                status = 200

                def read(self, _n=-1):
                    return b"\x89PNG\r\n\x1a\nbonjour"

                def __enter__(self):
                    return self

                def __exit__(self, *_args):
                    return False

            def opener(_request, timeout=0):
                del timeout
                calls["n"] += 1
                return Body()

            store = TileStore(Path(folder) / "tiles.mbtiles", opener=opener, min_interval=0)
            first = store.fetch_and_store(3, 1, 2)
            second = store.fetch_and_store(3, 1, 2)
            self.assertEqual(first, second)
            self.assertEqual(calls["n"], 1)

            def offline(_request, timeout=0):
                del timeout
                calls["n"] += 1
                raise urllib.error.URLError("offline")

            store._opener = offline
            self.assertIsNone(store.fetch_and_store(3, 1, 3))
            self.assertEqual(store.network_block_reason(), "internet")
            before = calls["n"]
            self.assertIsNone(store.fetch_and_store(3, 1, 4))
            self.assertEqual(calls["n"], before)

    def test_download_reports_offline(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            def opener(_request, timeout=0):
                del timeout
                raise urllib.error.URLError("offline")

            store = TileStore(Path(folder) / "tiles.mbtiles", opener=opener, min_interval=0)
            import threading

            ok, message = download_tiles(store, [(4, 1, 1), (4, 1, 2)], threading.Event(), lambda *_a: None)
            self.assertFalse(ok)
            self.assertIn("Internet indisponible", message)

    def test_eox_bulk_refused_live_tile_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            calls = {"n": 0}

            class Body:
                status = 200
                headers = {"Content-Type": "image/jpeg"}

                def read(self, _n=-1):
                    return b"\xff\xd8\xff" + b"jpeg-tile"

                def __enter__(self):
                    return self

                def __exit__(self, *_args):
                    return False

            def opener(request, timeout=0):
                del timeout
                calls["n"] += 1
                self.assertIn("tiles.maps.eox.at", request.full_url)
                self.assertIn("s2cloudless-2020_3857", request.full_url)
                self.assertIn("MeshField/", request.get_header("User-agent") or "")
                return Body()

            store = TileStore(
                Path(folder) / "tiles-eox.mbtiles",
                opener=opener,
                min_interval=0,
                provider="eox-cloudless",
            )
            import threading

            ok, message = download_tiles(
                store,
                [(4, 1, 1), (4, 1, 2)],
                threading.Event(),
                lambda *_a: None,
            )
            self.assertFalse(ok)
            self.assertEqual(message, "map_cache_live")
            self.assertEqual(calls["n"], 0)
            tile = store.fetch_and_store(4, 1, 1)
            self.assertEqual(tile, b"\xff\xd8\xff" + b"jpeg-tile")
            self.assertEqual(calls["n"], 1)
            self.assertEqual(store.tile_count(), 1)

    def test_openfreemap_bulk_refused_and_pbf_not_cached(self) -> None:
        from meshfield.tiles import OPENFREEMAP_PROVIDER, _validate_tile_bytes

        self.assertIsNone(_validate_tile_bytes(b"\x1f\x8b\x08" + b"pbf-tile"))
        with tempfile.TemporaryDirectory() as folder:
            calls = {"n": 0}

            def opener(request, timeout=0):
                del timeout
                calls["n"] += 1
                raise AssertionError(request.full_url)

            store = TileStore(
                Path(folder) / "tiles-ofm.mbtiles",
                opener=opener,
                min_interval=0,
                provider=OPENFREEMAP_PROVIDER,
            )
            import threading

            self.assertEqual(store.provider, "openfreemap")
            self.assertEqual(store.tile_url, "")
            ok, message = download_tiles(
                store,
                [(4, 1, 1), (4, 1, 2)],
                threading.Event(),
                lambda *_a: None,
            )
            self.assertFalse(ok)
            self.assertEqual(message, "map_cache_live")
            self.assertIsNone(store.fetch_and_store(4, 1, 1))
            self.assertEqual(calls["n"], 0)
            self.assertEqual(store.tile_count(), 0)

    def test_import_replaces_cache(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            folder_path = Path(folder)
            source = TileStore(folder_path / "source.mbtiles", min_interval=0)
            source.put_tile(0, 0, 0, b"\x89PNG\r\n\x1a\nsource")
            dest = TileStore(folder_path / "dest.mbtiles", min_interval=0)
            dest.put_tile(0, 0, 0, b"\x89PNG\r\n\x1a\nold")
            dest.replace_with(source.path)
            reopened = TileStore(dest.path, min_interval=0)
            self.assertEqual(reopened.get_tile(0, 0, 0), b"\x89PNG\r\n\x1a\nsource")

    def test_import_xyz_scheme_readable(self) -> None:
        """MBTiles scheme=xyz : lecture XYZ (pas seulement TMS) après import."""
        import sqlite3

        with tempfile.TemporaryDirectory() as folder:
            folder_path = Path(folder)
            source_path = folder_path / "xyz.mbtiles"
            con = sqlite3.connect(source_path)
            try:
                con.execute(
                    "CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, "
                    "tile_row INTEGER, tile_data BLOB, PRIMARY KEY (zoom_level, tile_column, tile_row))"
                )
                con.execute(
                    "CREATE TABLE metadata (name TEXT PRIMARY KEY, value TEXT)"
                )
                con.execute(
                    "INSERT INTO metadata VALUES ('format', 'png')"
                )
                con.execute(
                    "INSERT INTO metadata VALUES ('scheme', 'xyz')"
                )
                con.execute(
                    "INSERT INTO metadata VALUES ('bounds', '2.0,48.0,3.0,49.0')"
                )
                con.execute(
                    "INSERT INTO metadata VALUES ('minzoom', '5')"
                )
                con.execute(
                    "INSERT INTO metadata VALUES ('maxzoom', '12')"
                )
                payload = b"\x89PNG\r\n\x1a\nxyz-tile"
                # Zoom 3, x=2, y=1 en XYZ → stocké tel quel (pas de flip TMS).
                con.execute(
                    "INSERT INTO tiles VALUES (3, 2, 1, ?)",
                    (payload,),
                )
                con.commit()
            finally:
                con.close()
            dest = TileStore(folder_path / "dest.mbtiles", min_interval=0)
            dest.replace_with(source_path)
            self.assertEqual(dest.get_tile(3, 2, 1), payload)
            focus = dest.basemap_focus()
            assert focus is not None
            self.assertEqual(focus["tile_count"], 1)
            self.assertEqual(focus["bounds"]["west"], 2.0)
            self.assertEqual(focus["minzoom"], 5)
            # Rouvrir : ne doit pas écraser scheme=xyz ni vider les tuiles.
            reopened = TileStore(dest.path, provider="ign-plan", min_interval=0)
            self.assertEqual(reopened.get_tile(3, 2, 1), payload)

    def test_local_server_cache_placeholder_and_maplibre(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = TileStore(Path(folder) / "tiles.mbtiles", min_interval=0)
            cached = b"\x89PNG\r\n\x1a\nlocale"
            store.put_tile(0, 0, 0, cached)
            server = LocalTileServer(
                store,
                assets_dir(),
                placeholder_png(),
                allow_network=False,
            )
            try:
                with urllib.request.urlopen(server.origin + "/0/0/0.png") as response:
                    self.assertEqual(response.read(), cached)
                with self.assertRaises(urllib.error.HTTPError) as raised:
                    urllib.request.urlopen(server.origin + "/1/0/0.png")
                self.assertEqual(raised.exception.code, 404)
                with urllib.request.urlopen(server.origin + "/missing.png") as response:
                    missing = response.read()
                self.assertEqual(png_size(missing), (256, 256))
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                with urllib.request.urlopen(server.origin + "/map.html") as response:
                    html = response.read().decode("utf-8")
                self.assertNotIn("unpkg", html)
                self.assertNotIn("cdn", html.lower())
                self.assertNotIn("leaflet", html.lower())
                self.assertIn(server.origin, html)
                self.assertIn("/maplibre/maplibre-gl.js", html)
                self.assertIn("/maplibre/map_page.js", html)
                self.assertIn("mode-select", html)
                page = (assets_dir() / "maplibre" / "map_page.js").read_text(encoding="utf-8")
                bridge = (assets_dir() / "maplibre" / "map_bridge.js").read_text(encoding="utf-8")
                self.assertIn("function setTactical", page)
                self.assertIn("function setBasemap", page)
                self.assertIn("function setOverlays", page)
                self.assertIn("raster-opacity", page)
                self.assertIn("tact-fill", page)
                self.assertIn("function focusTactical", page)
                self.assertIn("function viewBounds", page)
                self.assertIn("function mapShortcut", page)
                self.assertIn("function showNodeNote", page)
                self.assertIn("MapBridge.basemapToken", page)
                self.assertIn("MapBridge.tacticalCollection", page)
                self.assertNotIn("leaflet", page.lower())
                self.assertIn("styles/liberty", bridge)
                self.assertNotIn("natural-earth", bridge)
                with urllib.request.urlopen(server.origin + "/maplibre/maplibre-gl.js") as response:
                    script = response.read().decode("utf-8", errors="replace")
                self.assertIn("maplibregl", script)
                with urllib.request.urlopen(server.origin + "/maplibre/map_page.js") as response:
                    self.assertIn("setTactical", response.read().decode("utf-8"))
                with self.assertRaises(urllib.error.HTTPError):
                    urllib.request.urlopen(server.origin + "/maplibre/../map.html")
            finally:
                server.close()

    def test_map_bridge_active_basemap_and_tactical(self) -> None:
        script = Path(__file__).resolve().parents[1] / "tests" / "map_bridge.test.js"
        completed = subprocess.run(
            ["node", str(script)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)

    def test_overlay_under_waypoints_opacity_and_two_files(self) -> None:
        stack = overlay_stack(
            [
                {"id": "a", "visible": True, "opacity": 40},
                {"id": "b", "visible": True, "opacity": 75},
                {"id": "c", "visible": False, "opacity": 10},
            ]
        )
        order = stack["order"]
        self.assertLess(order.index("overlay-a"), order.index(LAYER_WAYPOINTS))
        self.assertLess(order.index("overlay-b"), order.index(LAYER_WAYPOINTS))
        self.assertNotIn("overlay-c", order)
        self.assertEqual(len(stack["layers"]), 2)
        by_id = {layer["id"]: layer for layer in stack["layers"]}
        self.assertEqual(by_id["overlay-a"]["paint"]["raster-opacity"], 0.4)
        self.assertEqual(by_id["overlay-b"]["paint"]["raster-opacity"], 0.75)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            base = TileStore(root / "base.mbtiles", min_interval=0)
            left = TileStore(root / "a.mbtiles", provider=OVERLAY_PROVIDER, min_interval=0)
            right = TileStore(root / "b.mbtiles", provider=OVERLAY_PROVIDER, min_interval=0)
            tile_a = b"\x89PNG\r\n\x1a\na-tile"
            tile_b = b"\x89PNG\r\n\x1a\nb-tile"
            left.put_tile(0, 0, 0, tile_a)
            right.put_tile(0, 0, 0, tile_b)
            port = TileStoresPort(
                {},
                get_max=lambda: 100,
                set_max=lambda _value: None,
                clear=lambda: None,
                extras=lambda: (left, right),
            )
            self.assertEqual(port.used_bytes(), left.used_bytes() + right.used_bytes())
            self.assertGreater(port.used_bytes(), left.used_bytes())
            server = LocalTileServer(base, assets_dir(), placeholder_png(), allow_network=False)
            try:
                server.overlay_stores["aa"] = left
                server.overlay_stores["bb"] = right
                with urllib.request.urlopen(server.origin + "/overlay/aa/0/0/0.png") as response:
                    self.assertEqual(response.read(), tile_a)
                with urllib.request.urlopen(server.origin + "/overlay/bb/0/0/0.png") as response:
                    self.assertEqual(response.read(), tile_b)
            finally:
                server.close()

    def test_hillshade_under_waypoints_exaggeration_and_bulk(self) -> None:
        stack = overlay_stack(
            [
                {"id": "hillshade", "kind": "hillshade", "visible": True, "opacity": 40},
                {"id": "local", "kind": "raster", "visible": True, "opacity": 80},
            ]
        )
        order = stack["order"]
        self.assertLess(order.index("overlay-hillshade"), order.index(LAYER_WAYPOINTS))
        self.assertLess(order.index("overlay-local"), order.index(LAYER_WAYPOINTS))
        by_id = {layer["id"]: layer for layer in stack["layers"]}
        shade = by_id["overlay-hillshade"]
        self.assertEqual(shade["type"], "hillshade")
        self.assertEqual(shade["encoding"], "terrarium")
        self.assertEqual(shade["paint"]["hillshade-exaggeration"], 0.4)
        self.assertNotIn("raster-opacity", shade["paint"])
        self.assertEqual(by_id["overlay-local"]["paint"]["raster-opacity"], 0.8)
        self.assertTrue(bulk_download_allowed(TERRARIUM_PROVIDER))
        self.assertFalse(bulk_download_allowed("eox-cloudless"))
        with tempfile.TemporaryDirectory() as folder:
            store = TileStore(
                Path(folder) / "dem.mbtiles",
                provider=TERRARIUM_PROVIDER,
                min_interval=0,
            )
            cancel = threading.Event()
            ok, message = download_tiles(store, [], cancel, lambda *_args: None)
            self.assertTrue(ok)
            self.assertNotEqual(message, "map_cache_live")
            tile = b"\x89PNG\r\n\x1a\ndem"
            store.put_tile(1, 0, 0, tile)
            base = TileStore(Path(folder) / "base.mbtiles", min_interval=0)
            server = LocalTileServer(base, assets_dir(), placeholder_png(), allow_network=False)
            try:
                server.dem_store = store
                with urllib.request.urlopen(server.origin + "/v2/hill/1/0/0.png") as response:
                    self.assertEqual(response.read(), tile)
                    self.assertEqual(response.headers["Content-Type"], "image/png")
            finally:
                server.close()


class RadioLogicTests(unittest.TestCase):
    def test_normalize_node_converts_and_drops_null_island(self) -> None:
        node = normalize_node(
            "!00000001",
            {
                "num": 1,
                "user": {"id": "!00000001", "shortName": "AA", "longName": "Alpha"},
                "position": {"latitudeI": 488000000, "longitudeI": 23000000, "altitude": 42},
                "deviceMetrics": {"batteryLevel": 80},
                "lastHeard": 1_700_000_000,
            },
            local_num=1,
        )
        self.assertAlmostEqual(node["latitude"], 48.8)
        self.assertAlmostEqual(node["longitude"], 2.3)
        self.assertEqual(node["battery"], 80)
        self.assertTrue(node["is_local"])
        self.assertIsNone(node["heard_channel"])
        missing = normalize_node("!z", {"position": {"latitude": 0, "longitude": 0}})
        self.assertIsNone(missing["latitude"])
        self.assertIsNone(missing["longitude"])
        # Canal omis → primaire 0 (comme Android) ; canal 2 explicite.
        peer = normalize_node(
            "!a",
            {"num": 2, "user": {"id": "!a", "shortName": "A"}},
            local_num=1,
        )
        self.assertEqual(peer["heard_channel"], 0)
        other = normalize_node(
            "!b",
            {"num": 3, "channel": 2, "user": {"id": "!b", "shortName": "B"}},
            local_num=1,
        )
        self.assertEqual(other["heard_channel"], 2)

    def test_parse_text_keeps_each_channel_and_direct_peer(self) -> None:
        kept = parse_text_packet({"channel": 0, "fromId": "!a", "toId": "^all", "decoded": {"text": "salut"}})
        self.assertEqual(kept["text"], "salut")
        private = parse_text_packet(
            {"channel": 1, "fromId": "!a", "toId": "^all", "decoded": {"text": "autre"}}
        )
        self.assertEqual(private["channel"], 1)
        self.assertEqual(peer_for_packet("!a", "^all", "!me"), "")
        self.assertEqual(peer_for_packet("!a", "!me", "!me"), "!a")
        self.assertIsNone(parse_text_packet({"decoded": {}}))

    def test_list_channels_hides_disabled_and_marks_private(self) -> None:
        class Settings:
            def __init__(self, name, psk=b"\x01"):
                self.name = name
                self.psk = psk

        class Channel:
            def __init__(self, index, role, name, psk=b"\x01"):
                self.index = index
                self.role = role
                self.settings = Settings(name, psk)

        class Radio:
            localNode = type("Node", (), {})()

        Radio.localNode.channels = [
            Channel(0, 1, ""),
            Channel(1, 2, "Famille", b"secret-key"),
            Channel(2, 0, "off"),
            Channel(3, 2, "", b""),
        ]
        channels = list_channels(Radio())
        self.assertEqual([item["name"] for item in channels], ["Canal principal", "Famille"])
        self.assertEqual(channels[1]["index"], 1)
        self.assertTrue(channels[1]["private"])
        self.assertEqual(active_channel_index(channels), 0)

    def test_list_channels_reads_local_channels_before_setChannels(self) -> None:
        class Settings:
            def __init__(self, name, psk=b"\x01"):
                self.name = name
                self.psk = psk

        class Channel:
            def __init__(self, index, role, name, psk=b"\x01"):
                self.index = index
                self.role = role
                self.settings = Settings(name, psk)

        class Radio:
            localNode = type("Node", (), {"channels": None})()
            _localChannels = [
                Channel(0, 1, "LongFast"),
                Channel(1, 2, "Phoebe", b"secret"),
            ]

        channels = list_channels(Radio())
        self.assertEqual([item["name"] for item in channels], ["LongFast", "Phoebe"])
        self.assertTrue(channels[1]["private"])

    def test_active_channel_follows_renamed_primary(self) -> None:
        class Settings:
            def __init__(self, name, psk=b"\x01"):
                self.name = name
                self.psk = psk

        class Channel:
            def __init__(self, index, role, name, psk=b"\x01"):
                self.index = index
                self.role = role
                self.settings = Settings(name, psk)

        class Radio:
            localNode = type("Node", (), {})()

        # Priorité changée : Phoebe est primaire, l'ancien slot 0 n'a plus de nom.
        Radio.localNode.channels = [
            Channel(0, 2, ""),
            Channel(1, 1, "Phoebe"),
            Channel(1, 2, ""),
            Channel(1, 1, "Phoebe"),
        ]
        channels = list_channels(Radio())
        self.assertEqual(active_channel_index(channels), 1)
        self.assertEqual(channels[1]["name"], "Phoebe")
        self.assertNotIn("privé", channels[0]["name"])
        self.assertEqual(channels[0]["name"], "Canal 0")

    def test_local_device_lists_identity_and_skips_secrets(self) -> None:
        class Info:
            device_id = bytes.fromhex("aabb")
            reboot_count = 3

        class Local:
            localConfig = {
                "device": {"role": "CLIENT"},
                "lora": {
                    "region": "EU_868",
                    "modemPreset": "LONG_FAST",
                    "hopLimit": 3,
                    "txPower": 20,
                },
                "position": {"gpsEnabled": True},
                "security": {"privateKey": "secret-clef"},
            }

        class Radio:
            myInfo = Info()
            metadata = {
                "firmwareVersion": "2.6.4",
                "hwModel": "TBEAM",
                "hasBluetooth": True,
            }
            localNode = Local()
            nodes = {
                "!aabbccdd": {
                    "num": 10,
                    "user": {
                        "id": "!aabbccdd",
                        "shortName": "ME",
                        "longName": "Ma radio",
                        "publicKey": "secret-clef",
                    },
                    "position": {"latitude": 48.1, "longitude": 2.2, "altitude": 120},
                    "deviceMetrics": {
                        "batteryLevel": 80,
                        "voltage": 4.05,
                        "airUtilTx": 2.4,
                        "uptimeSeconds": 3700,
                    },
                }
            }

            def getMyNodeInfo(self):
                return self.nodes["!aabbccdd"]

        info = describe_local_device(Radio())
        self.assertIn("!aabbccdd", info["summary"])
        self.assertIn("TBEAM", info["summary"])
        self.assertIn("2.6.4", info["summary"])
        self.assertIn("EU_868", info["summary"])
        self.assertIn("80%", info["summary"])
        groups = info["summary_groups"]
        self.assertIn("!aabbccdd", groups["connection"])
        self.assertIn("TBEAM", groups["connection"])
        self.assertIn("80%", groups["radio"])
        self.assertIn("EU_868", groups["radio"])
        chrome = info["chrome"]
        self.assertEqual(chrome["short_name"], "ME")
        self.assertEqual(chrome["battery"], 80)
        self.assertTrue(chrome["gps_fix"])
        text = "\n".join(info["lines"])
        self.assertIn("Identifiant : !aabbccdd", text)
        self.assertIn("Firmware : 2.6.4", text)
        self.assertIn("GPS : oui", text)
        self.assertIn("Identifiant matériel : aabb", text)
        self.assertNotIn("secret-clef", text)

    def test_tactical_roundtrip_and_private_port_stays_out_of_chat(self) -> None:
        payload = encode_object("waypoint", 7, 1, [[48.1, 2.2]], uuid_value="0000000000000007")
        self.assertEqual(payload[0], 0x0C)  # MSG_RECORD2
        self.assertEqual(len(payload), 24 + 8)
        self.assertEqual(decode_payload(payload).get("note"), "")
        noted = encode_object("waypoint", 7, 1, [[48.1, 2.2]], note="relais nord", uuid_value="0000000000000007")
        self.assertGreater(len(noted), len(payload))
        self.assertEqual(decode_payload(noted)["note"], "relais nord")
        self.assertEqual(decode_payload(noted)["author"], "")
        signed = encode_object("waypoint", 7, 1, [[48.1, 2.2]], note="relais nord", author="6tm2", uuid_value="0000000000000007")
        self.assertEqual(decode_payload(signed)["author"], "6tm2")
        self.assertEqual(decode_payload(signed)["note"], "relais nord")
        self.assertEqual(payload_crc(canonical_bytes(signed)), payload_crc(signed))
        self.assertGreater(len(signed), len(noted))
        self.assertEqual(payload_crc(canonical_bytes(noted)), payload_crc(noted))
        decoded = decode_payload(payload)
        self.assertEqual(decoded["kind"], "waypoint")
        self.assertEqual(decoded["object_id"], 7)
        self.assertEqual(decoded["icon"], 1)
        self.assertEqual(decoded["uuid"], "0000000000000007")
        self.assertAlmostEqual(decoded["points"][0][0], 48.1, places=5)
        self.assertAlmostEqual(decoded["points"][0][1], 2.2, places=5)
        points = [[48.0, 2.0], [48.1, 2.1], [48.2, 2.0]]
        zone = decode_payload(encode_object("polygon", 3, 0, points, uuid_value="0000000000000003"))
        self.assertEqual(zone["kind"], "polygon")
        self.assertEqual(len(zone["points"]), 3)
        self.assertIsNone(decode_payload(b"bonjour"))
        self.assertIsNone(decode_payload(payload[:4]))
        # Anciens types legacy : plus décodés.
        self.assertIsNone(decode_payload(bytes((0x01, 7, 0, 0))))
        self.assertIsNone(decode_payload(bytes((0x07, 1, 0, 0))))
        with self.assertRaises(TacticalError):
            encode_object("polygon", 1, 0, points[:2], uuid_value="0000000000000001")
        with self.assertRaises(TacticalError):
            encode_object("polygon", 1, 0, [[48.0, 2.0]] * (MAX_RECORD_POINTS + 1), uuid_value="0000000000000001")
        encode_object("polygon", 1, 0, [[48.0, 2.0], [48.1, 2.1], [48.2, 2.0]] + [[48.0, 2.2]] * (MAX_RECORD_POINTS - 3), uuid_value="0000000000000001")

        class Radio:
            def __init__(self) -> None:
                self.calls = []

            def sendData(self, data, portNum=0, wantAck=False, channelIndex=0, onResponse=None, hopLimit=None):
                self.calls.append((data, portNum, wantAck, channelIndex, onResponse, hopLimit))
                return type("Packet", (), {"id": 9})()

        radio = Radio()
        marker = object()
        from meshfield.tactical import send_payload

        send_payload(radio, payload, channel=2, on_response=marker)
        send_payload(radio, encode_object("polygon", 3, 0, points, uuid_value="0000000000000003"), channel=0)
        self.assertEqual(radio.calls[0][1], TACTICAL_PORT_NUM)
        self.assertTrue(radio.calls[0][2])
        self.assertEqual(radio.calls[0][3], 2)
        self.assertIs(radio.calls[0][4], marker)
        self.assertEqual(radio.calls[0][5], 3)
        self.assertEqual(radio.calls[1][3], 0)
        self.assertIsNone(radio.calls[1][4])

        worker = RadioWorker(interface_factory=lambda _mode, _endpoint: None)
        tactical = []
        incoming = []
        worker.tactical_in.connect(tactical.append)
        worker.message_in.connect(incoming.append)
        worker._interface = radio
        worker._on_private(
            {
                "fromId": "!abc",
                "channel": 1,
                "decoded": {"portnum": "PRIVATE_APP", "payload": payload},
            },
            interface=radio,
        )
        self.assertEqual(tactical[0]["object_id"], 7)
        self.assertEqual(tactical[0]["source_id"], "!abc")
        worker._on_text(
            {"channel": 0, "fromId": "!abc", "decoded": {"text": "bonjour"}},
            interface=radio,
        )
        self.assertEqual([item["text"] for item in incoming], ["bonjour"])
        self.assertEqual(len(tactical), 1)
        self.assertEqual(tactical[0]["frame"], "object")
        controls = []
        worker.tactical_sync.connect(controls.append)
        ack = encode_ack("waypoint", 7, payload_crc(payload))
        worker._on_private(
            {
                "fromId": "!abc",
                "channel": 1,
                "decoded": {"portnum": "PRIVATE_APP", "payload": ack},
            },
            interface=radio,
        )
        self.assertEqual(controls[0]["frame"], "ack")
        self.assertEqual(len(tactical), 1)

    def test_route_keeps_step_order_and_rejects_a_single_step(self) -> None:
        import struct as _struct

        steps = [[48.0, 2.0], [48.1, 2.1]]
        ident = "00000000000000ff"
        payload = encode_object("route", 4, 9, steps, uuid_value=ident)
        # RECORD2 attendu, reconstruit indépendamment depuis la spec :
        # head "<BBBB3sB8sII" puis count×"<ii".
        expected = _struct.pack(
            "<BBBB3sB8sII",
            0x0C, 3, 0, 9, (4).to_bytes(3, "little"), 2,
            bytes.fromhex(ident), 0, 0,
        )
        for lat, lon in steps:
            expected += _struct.pack("<ii", round(lat * 1e7), round(lon * 1e7))
        self.assertEqual(payload, expected)
        decoded = decode_payload(payload)
        self.assertEqual(decoded["kind"], "route")
        self.assertEqual(decoded["object_id"], 4)
        self.assertEqual(decoded["points"], steps)
        self.assertEqual(decoded["note"], "")
        self.assertEqual(decoded["uuid"], ident)
        signed = encode_object("route", 4, 9, steps, note="nord", author="6tm2", uuid_value=ident)
        found = decode_payload(signed)
        self.assertEqual(found["note"], "nord")
        self.assertEqual(found["author"], "6tm2")
        self.assertEqual(payload_crc(canonical_bytes(signed)), payload_crc(signed))
        self.assertIsNone(decode_payload(payload[:-1]))
        with self.assertRaises(TacticalError):
            encode_object("route", 4, 9, [[48.0, 2.0]], uuid_value=ident)
        with self.assertRaises(TacticalError):
            encode_object("route", 4, 9, [[48.0, 2.0]] * (MAX_RECORD_POINTS + 1), uuid_value=ident)
        full = encode_object("route", 1, 0, [[48.0, 2.0 + index * 0.01] for index in range(MAX_RECORD_POINTS)], uuid_value=ident)
        self.assertEqual(len(full), 24 + MAX_RECORD_POINTS * 8)
        listed = inspect_payload(
            encode_inventory([{"kind": "route", "object_id": 4, "crc": payload_crc(payload)}])[0]
        )
        self.assertEqual(listed["items"][0]["kind"], "route")
        self.assertEqual(listed["items"][0]["object_id"], 4)
        self.assertEqual(listed["items"][0]["crc"], crc24(payload_crc(payload)))
        ack = encode_ack("route", 4, payload_crc(payload))
        self.assertEqual(ack[0], 0x0E)  # MSG_ACK2
        self.assertEqual(ack[1], 3)
        self.assertEqual(inspect_payload(ack)["kind"], "route")

    def test_dated_record_stays_under_one_packet_and_keeps_the_newer_copy(self) -> None:
        import struct as _struct

        ident = "0000000000000001"
        payload = encode_object(
            "waypoint", 4, 3, [[48.0, 2.0]], "", "", ident, 1000, 2000, False
        )
        self.assertLessEqual(len(payload), 200)
        expected = _struct.pack(
            "<BBBB3sB8sII",
            0x0C, 1, 0, 3, (4).to_bytes(3, "little"), 1,
            bytes.fromhex(ident), 1000, 2000,
        ) + _struct.pack("<ii", 480000000, 20000000)
        self.assertEqual(payload, expected)
        found = decode_payload(payload)
        self.assertEqual(found["uuid"], ident)
        self.assertEqual(found["created_at"], 1000)
        self.assertEqual(found["updated_at"], 2000)
        self.assertFalse(found["deleted"])
        self.assertEqual(found["points"], [[48.0, 2.0]])
        self.assertEqual(payload_crc(canonical_bytes(payload)), payload_crc(payload))
        tomb = encode_object("waypoint", 4, 3, [], "", "", ident, 1000, 3000, True)
        gone = decode_payload(tomb)
        self.assertTrue(gone["deleted"])
        self.assertEqual(gone["points"], [])
        self.assertTrue(accept_revision(2000, 3000))
        self.assertFalse(accept_revision(3000, 2000))
        self.assertFalse(accept_revision(3000, 0))
        asked = inspect_payload(encode_sync_req(2000))
        self.assertEqual(asked["frame"], "sync")
        self.assertEqual(asked["since"], 2000)
        sync = TacticalSync(clock=lambda: 0.0)
        row = {
            "kind": "waypoint",
            "object_id": 4,
            "icon": 3,
            "points": [[48.0, 2.0]],
            "note": "",
            "author": "",
            "uuid": ident,
            "created_at": 1000,
            "updated_at": 2000,
            "deleted": 0,
        }
        self.assertEqual(len(sync.catch_up(1000, [row], channel=2)), 1)
        self.assertEqual(sync.catch_up(2000, [row], channel=2), [])
        # Récupérer envoie since=0 : le pair renvoie tout (pas coupé par last_sync).
        self.assertEqual(len(sync.catch_up(0, [row], channel=2)), 1)
        with tempfile.TemporaryDirectory() as folder:
            store = MessageStore(Path(folder) / "messages.sqlite")
            store.upsert_tactical(
                "waypoint", 4, 3, [[48.0, 2.0]], "!me", "out",
                uuid_value=ident, created_at=1000, updated_at=2000,
            )
            older = {
                "kind": "waypoint",
                "object_id": 4,
                "icon": 1,
                "points": [[1.0, 1.0]],
                "uuid": ident,
                "created_at": 1000,
                "updated_at": 1500,
                "deleted": False,
            }
            self.assertFalse(store.merge_remote(older))
            self.assertEqual(store.tactical_objects()[0]["points"], [[48.0, 2.0]])
            newer = dict(older, points=[], updated_at=3000, deleted=True)
            self.assertTrue(store.merge_remote(newer))
            self.assertEqual(store.tactical_objects(), [])
            self.assertEqual(store.tactical_known()[0]["deleted"], 1)
            self.assertEqual(store.meta_int("last_sync"), 3000)
            # Collision d'id : uuid8 différent → refus sans écriture.
            foreign = dict(older, uuid="ffffffffffffffff", updated_at=9999)
            self.assertFalse(store.merge_remote(foreign))
            self.assertEqual(store.tactical_known()[0]["uuid"], ident)

    def test_tactical_sync_confirms_display_and_heals_gaps(self) -> None:
        now = [0.0]
        sync = TacticalSync(clock=lambda: now[0])
        payload = encode_object("waypoint", 7, 1, [[48.1, 2.2]], uuid_value="0000000000000007")
        crc = payload_crc(payload)
        sync.track("waypoint", 7, payload, 1, sent=True)
        self.assertEqual(sync.status("waypoint", 7), "pending")
        self.assertEqual(sync.due(), [])
        now[0] = 20
        resent, channel = sync.due()[0]
        self.assertEqual(resent, payload)
        self.assertEqual(channel, 1)
        self.assertFalse(sync.on_ack("waypoint", 7, crc ^ 1))
        self.assertTrue(sync.on_ack("waypoint", 7, crc))
        self.assertEqual(sync.status("waypoint", 7), "displayed")
        self.assertFalse(sync.on_ack("waypoint", 7, crc))
        self.assertEqual(sync.ack_reject_reason("waypoint", 7, crc), "already")
        other = TacticalSync(clock=lambda: now[0])
        other.track("waypoint", 7, payload, 1, sent=True)
        self.assertIn("crc_mismatch", other.ack_reject_reason("waypoint", 7, crc ^ 1))
        self.assertEqual(other.ack_reject_reason("waypoint", 99, 1), "unknown_object")

        ack = encode_ack("waypoint", 7, crc)
        self.assertEqual(ack[0], 0x0E)  # MSG_ACK2
        self.assertEqual(ack[1], 1)
        self.assertEqual(int.from_bytes(ack[2:5], "little"), 7)
        self.assertEqual(int.from_bytes(ack[5:9], "little"), crc)
        seen = inspect_payload(ack)
        self.assertEqual(seen["frame"], "ack")
        self.assertEqual(seen["crc"], crc)
        self.assertIsNone(decode_payload(ack))
        self.assertEqual(encode_inventory([]), [bytes((0x0D, 0x00))])
        listed = inspect_payload(encode_inventory([{"kind": "waypoint", "object_id": 7, "crc": crc}])[0])
        self.assertEqual(listed["items"][0]["object_id"], 7)
        # L'inventaire wire porte un crc24 tronqué.
        self.assertEqual(listed["items"][0]["crc"], crc24(crc))

        campaign = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        living = {
            "kind": "waypoint",
            "object_id": 7,
            "icon": 1,
            "points": [[48.1, 2.2]],
            "direction": "out",
            "uuid": "1111111122223333",
            "created_at": 100,
            "updated_at": 200,
            "deleted": False,
        }
        digest = truth_digest_from_objects(campaign, [living])
        self.assertEqual(digest["alive_count"], 1)
        self.assertEqual(digest["tomb_count"], 0)
        self.assertEqual(digest["set_crc"], fingerprints_crc([{
            "kind": "waypoint",
            "object_id": 7,
            "crc": payload_crc(encode_stored(living)),
        }]))
        truth_frame = encode_truth_digest(digest)
        self.assertEqual(truth_frame[0], 0x0F)  # MSG_TRUTH2
        self.assertEqual(len(truth_frame), 34)
        seen_truth = inspect_payload(truth_frame)
        self.assertEqual(seen_truth["frame"], "truth")
        self.assertEqual(seen_truth["campaign_id"], campaign)
        self.assertEqual(seen_truth["set_crc"], digest["set_crc"])
        other_obj = dict(living)
        other_obj["object_id"] = 8
        other_obj["uuid"] = "1111111122223334"
        other_digest = truth_digest_from_objects(campaign, [living, other_obj])
        self.assertNotEqual(other_digest["set_crc"], digest["set_crc"])
        book = PeerSyncBook()
        self.assertEqual(
            book.note_truth("!a", seen_truth, digest, [living]),
            TRUTH_ALIGNED,
        )
        self.assertEqual(book.truth_status("!a"), TRUTH_ALIGNED)
        self.assertEqual(book.status("!a"), SYNC_COMPLETE)
        self.assertEqual(
            book.note_truth("!b", other_digest, digest, [living]),
            TRUTH_DIVERGED,
        )
        self.assertEqual(book.truth_status("!b"), TRUTH_DIVERGED)
        self.assertEqual(book.mesh_align_status([]), MESH_ALIGN_IDLE)
        self.assertEqual(book.mesh_align_status(["!a"]), MESH_ALIGN_ALIGNED)
        self.assertEqual(book.mesh_align_status(["!a", "!b"]), MESH_ALIGN_WAITING)
        # Digest aligné gagne : file pending ACK n'empêche plus la pastille OK.
        self.assertEqual(book.mesh_align_status(["!a"], has_outbound=True), MESH_ALIGN_ALIGNED)
        # Catch-up / heal en cours → pas OK même si digest encore collant.
        self.assertEqual(
            book.mesh_align_status(["!a"], transfer_in_flight=True),
            MESH_ALIGN_WAITING,
        )
        # Offer / récup stale : colonne nœud OK et pastille globale doivent coller.
        book.note_fetch_start(["!a"])
        self.assertTrue(book.is_fetching("!a"))
        self.assertEqual(book.peer_channel_sync_status("!a"), MESH_ALIGN_ALIGNED)
        self.assertEqual(book.mesh_align_status(["!a"]), MESH_ALIGN_ALIGNED)
        self.assertEqual(
            book.note_truth("!a", seen_truth, digest, [living]),
            TRUTH_ALIGNED,
        )
        self.assertFalse(book.is_fetching("!a"))
        # Mutation set : wipe invalide COMPLETE issu du digest.
        book.wipe_truth()
        self.assertEqual(book.truth_status("!a"), TRUTH_UNKNOWN)
        self.assertNotEqual(book.mesh_align_status(["!a"]), MESH_ALIGN_ALIGNED)
        # Re-digest : sync_ignore côté UI — nœud divergent filtré → pastille OK.
        self.assertEqual(
            book.note_truth("!a", seen_truth, digest, [living]),
            TRUTH_ALIGNED,
        )
        self.assertEqual(
            book.note_truth("!b", other_digest, digest, [living]),
            TRUTH_DIVERGED,
        )
        expected = ["!a"]  # "!b" exclu
        self.assertEqual(book.mesh_align_status(expected), MESH_ALIGN_ALIGNED)
        self.assertIn("sync", book.mesh_align_label(["!a"]).lower())
        self.assertIn("sync", book.peer_channel_sync_label("!a").lower())
        self.assertEqual(book.peer_channel_sync_status("!b"), MESH_ALIGN_WAITING)
        self.assertEqual(truth_divergence_action(10, 0), "push")
        self.assertEqual(truth_divergence_action(0, 10), "pull")
        self.assertEqual(truth_divergence_action(5, 5), "inventory")
        fps = living_fingerprints([living, other_obj])
        self.assertEqual(len(fps), 2)
        blob = pack_fingerprint_blob(fps)
        restored = unpack_fingerprint_blob(blob)
        self.assertIsNotNone(restored)
        self.assertEqual(
            {(r["kind"], r["object_id"], r["crc"]) for r in restored},
            {(r["kind"], r["object_id"], r["crc"]) for r in fps},
        )
        gap = objects_absent_from_fingerprints([living, other_obj], living_fingerprints([living]))
        self.assertEqual([g["object_id"] for g in gap], [8])
        self.assertEqual(objects_absent_from_fingerprints([living], fps), [])
        pending_sync = TacticalSync(clock=lambda: 0.0)
        wp = encode_object("waypoint", 1, 0, [[48.0, 2.0]], uuid_value="0000000000000001")
        pending_sync.track("waypoint", 1, wp, 0, sent=True)
        self.assertEqual(pending_sync.confirm_all_pending(), 1)
        self.assertEqual(pending_sync.status("waypoint", 1), "displayed")
        self.assertEqual(pending_sync.due(), [])

        local = {
            "kind": "waypoint",
            "object_id": 7,
            "icon": 1,
            "points": [[48.1, 2.2]],
            "direction": "out",
            "uuid": "0000000000000007",
        }
        other = TacticalSync(clock=lambda: now[0])
        resend, confirmed = other.missing([], [local])
        self.assertEqual(resend[0][0], payload)
        self.assertEqual(confirmed, [])
        # Inventaire distant : crc24 (tronqué) comparé au crc32 local.
        resend, confirmed = other.missing([{"kind": "waypoint", "object_id": 7, "crc": crc24(crc)}], [local])
        self.assertEqual(resend, [])
        self.assertEqual(confirmed, [("waypoint", 7)])
        self.assertEqual(other.status("waypoint", 7), "displayed")
        heard = dict(local)
        heard["direction"] = "in"
        # Récupérer : les copies reçues (direction=in) doivent aussi être soignées.
        heard_resend, _ = other.missing([], [heard])
        self.assertEqual(len(heard_resend), 1)
        self.assertEqual(heard_resend[0][0], payload)

        fresh = TacticalSync(clock=lambda: now[0])
        fresh.track("waypoint", 1, payload, 0, sent=True, now=0)
        self.assertEqual(len(fresh.due(now=20)), 1)
        self.assertEqual(len(fresh.due(now=40)), 1)
        self.assertEqual(fresh.status("waypoint", 1, now=40), "unconfirmed")
        # Après MAX_ATTEMPTS : renvoi lent (RESEND_COOLDOWN), pas d'arrêt définitif.
        self.assertEqual(len(fresh.due(now=60)), 1)
        self.assertEqual(fresh.due(now=70), [])
        self.assertEqual(len(fresh.due(now=120)), 1)
        self.assertEqual(fresh.status("waypoint", 1, now=120), "unconfirmed")

        crowded = TacticalSync(clock=lambda: now[0])
        for index in range(1, 5):
            crowded.track("waypoint", index, payload, 0, sent=True, now=0)
        now[0] = 25
        self.assertEqual(len(crowded.due(now=25, limit=1)), 1)
        self.assertEqual(len(crowded.due(now=25, limit=2)), 2)

        self.assertIsNotNone(sync.ack_for("waypoint", 9, 5, now=0))
        self.assertIsNone(sync.ack_for("waypoint", 9, 5, now=10))
        self.assertIsNotNone(sync.ack_for("waypoint", 9, 5, now=15))
        gate = TacticalSync(clock=lambda: now[0])
        now[0] = 100
        gate.arm_inventory(15)
        self.assertFalse(gate.inventory_due())
        now[0] = 115
        self.assertTrue(gate.inventory_due())
        self.assertFalse(gate.inventory_due())
        now[0] = 295
        self.assertTrue(gate.inventory_due())

        crowd = [
            {
                "kind": "waypoint",
                "object_id": index,
                "icon": 0,
                "points": [[48.0, 2.0]],
                "direction": "out",
                "author": "6tm2",
                "uuid": f"{index:016x}",
            }
            for index in range(1, 9)
        ]
        paced = TacticalSync(clock=lambda: now[0])
        now[0] = 0
        first, _confirmed = paced.missing([], crowd)
        self.assertEqual(len(first), 1)
        offer = paced.take_offer()
        self.assertEqual(offer[0], 5)
        self.assertEqual(offer[1], 8)
        self.assertEqual(offer[2], 8)
        self.assertEqual(inspect_payload(offer)["frame"], "offer")
        # Suite résiduelle : HEAL_GAP entre paquets (pas au seul rythme 5 s).
        self.assertEqual(len(paced.heal_due(now=0)), 0)
        self.assertEqual(len(paced.heal_due(now=5)), 0)
        self.assertEqual(len(paced.heal_due(now=15)), 1)
        self.assertEqual(len(paced.heal_due(now=20)), 0)
        self.assertEqual(len(paced.heal_due(now=30)), 1)
        now[0] = 20
        again, _confirmed = paced.missing([], crowd, now=20)
        self.assertEqual(len(again), 1)
        second = paced.take_offer()
        self.assertEqual(second[1], 8)
        self.assertEqual(second[2], 8)
        held = []
        for index in range(1, 9):
            raw = encode_object("waypoint", index, 0, [[48.0, 2.0]], "", "6tm2", uuid_value=f"{index:016x}")
            held.append({"kind": "waypoint", "object_id": index, "crc": crc24(payload_crc(raw))})
        done, _confirmed = paced.missing(held, crowd, now=30)
        self.assertEqual(done, [])
        quiet = paced.take_offer()
        self.assertEqual(quiet[1], 0)
        self.assertEqual(quiet[2], 8)

        # Tombstones confirmés : pas de re-heal ; vivants avant deleted.
        from meshfield.tactical import HEAL_IMMEDIATE

        self.assertEqual(HEAL_IMMEDIATE, 1)
        mixed_sync = TacticalSync(clock=lambda: now[0])
        now[0] = 50
        live = {
            "kind": "waypoint",
            "object_id": 1,
            "icon": 0,
            "points": [[48.0, 2.0]],
            "direction": "out",
            "deleted": False,
            "uuid": "a" * 16,
            "created_at": 1,
            "updated_at": 50,
        }
        dead = {
            "kind": "polygon",
            "object_id": 7,
            "icon": 0,
            "points": [[48.0, 2.0], [48.1, 2.1], [48.0, 2.1]],
            "direction": "out",
            "deleted": True,
            "uuid": "b" * 16,
            "created_at": 1,
            "updated_at": 50,
        }
        dead_payload = encode_stored(dead)
        dead_crc = payload_crc(dead_payload)
        mixed_sync.track("polygon", 7, dead_payload, 0, sent=True, now=50)
        mixed_sync.on_ack("polygon", 7, dead_crc)
        resend, _conf = mixed_sync.missing([], [dead, live], now=50)
        self.assertEqual(len(resend), 1)
        self.assertFalse(inspect_payload(resend[0][0]).get("deleted"))
        resend2, _ = mixed_sync.missing([], [dead], now=51)
        self.assertEqual(resend2, [])

        session = FetchSession([("!b", "6tm2"), ("!c", "Cia")], now=0)
        session.on_object("!b")
        session.on_object("!b")
        session.on_offer("!b", "6tm2", 5)
        self.assertIn("2/5", session.line())
        self.assertIn("6tm2 3 restants", session.line())
        self.assertIsNone(session.verdict(10))
        session.on_offer("!c", "Cia", 0)
        session.on_object("!b")
        session.on_object("!b")
        session.on_object("!b")
        self.assertEqual(session.verdict(20), "Complet")
        partial = FetchSession([("!b", "6tm2"), ("!c", "Cia")], now=0)
        partial.on_offer("!b", "6tm2", 1)
        partial.on_object("!b")
        self.assertEqual(partial.verdict(90), "Partiel : Cia")

    def test_map_filter_keeps_picked_or_channel_nodes(self) -> None:
        nodes = [
            {"id": "!a", "is_local": True},
            {"id": "!b", "is_local": False},
            {"id": "!c", "is_local": False},
        ]
        self.assertEqual(
            [node["id"] for node in filter_map_nodes(nodes, "all", set(), set())],
            ["!a", "!b", "!c"],
        )
        picked = filter_map_nodes(nodes, "picked", {"!c"}, set())
        self.assertEqual([node["id"] for node in picked], ["!c"])
        heard = filter_map_nodes(nodes, "channel", set(), {"!b"})
        self.assertEqual([node["id"] for node in heard], ["!a", "!b"])
        channel_only = filter_channel_peers(nodes, {"!b"}, my_id="!a")
        self.assertEqual([node["id"] for node in channel_only], ["!a", "!b"])
        self.assertTrue(node_on_channel("!b", {"!b"}, my_id="!a"))
        self.assertFalse(node_on_channel("!c", {"!b"}, my_id="!a"))
        # Offre / objets hors known (hors canal) ignorés par FetchSession.
        gated = FetchSession([("!b", "6tm2")], now=0)
        gated.on_offer("!z", "Out", 9)
        gated.on_object("!z")
        self.assertNotIn("!z", gated.offers)
        gated.on_offer("!b", "6tm2", 0)
        self.assertEqual(gated.verdict(20), "Complet")

    def test_peer_sync_book_from_inventory_and_offer(self) -> None:
        out = {
            "kind": "waypoint",
            "object_id": 7,
            "icon": 0,
            "points": [[48.0, 2.0]],
            "note": "",
            "author": "moi",
            "direction": "out",
            "uuid": "aaaaaaaaaaaaaaaa",
            "created_at": 1,
            "updated_at": 1,
            "deleted": 0,
        }
        payload = encode_stored(out)
        # Inventaire distant = crc24 tronqué.
        full = [{"kind": "waypoint", "object_id": 7, "crc": crc24(payload_crc(payload))}]
        status, matched, authored, keys = authored_inventory_match(full, [out])
        self.assertEqual(status, SYNC_COMPLETE)
        self.assertEqual((matched, authored), (1, 1))
        self.assertEqual(keys, {("waypoint", 7)})
        partial, matched, authored, keys = authored_inventory_match([], [out])
        self.assertEqual(partial, SYNC_PARTIAL)
        self.assertEqual((matched, authored), (0, 1))
        self.assertEqual(keys, set())

        book = PeerSyncBook()
        self.assertEqual(book.status("!b"), SYNC_UNKNOWN)
        self.assertIn("inconnu", book.sent_label("!b"))
        self.assertEqual(book.received_compact("!b"), "—")
        book.note_inventory("!b", full, [out])
        self.assertEqual(book.status("!b"), SYNC_COMPLETE)
        self.assertIn("complet", book.sent_label("!b"))
        # Une offre inbound ne doit pas écraser Envoyé ; Reçu porte le fetch.
        book.note_fetch_start(["!b"])
        book.note_offer("!b", sending=2, got=0)
        self.assertEqual(book.status("!b"), SYNC_COMPLETE)
        self.assertIn("complet", book.sent_compact("!b"))
        self.assertIn("en cours", book.received_compact("!b"))
        self.assertEqual(book.inbound_counts("!b"), (0, 2))
        self.assertIn("Envoyé", book.sent_tip("!b"))
        self.assertNotIn("Récupération", book.sent_tip("!b"))
        self.assertIn("Reçu", book.received_tip("!b"))
        book.note_offer("!b", sending=2, got=2)
        self.assertEqual(book.status("!b"), SYNC_COMPLETE)
        self.assertIn("en cours", book.received_compact("!b"))  # fetch encore ouvert
        self.assertEqual(book.inbound_counts("!b"), (2, 2))
        book.note_fetch_done()
        self.assertEqual(book.status("!b"), SYNC_COMPLETE)
        self.assertIn("complet", book.sent_compact("!b"))
        self.assertIn("complet", book.received_compact("!b"))

        book.note_inventory("!c", [], [out])
        self.assertEqual(book.status("!c"), SYNC_PARTIAL)
        book.note_heal("!c")
        self.assertEqual(book.status("!c"), SYNC_PENDING)
        self.assertIn("en cours", book.sent_compact("!c"))
        book.note_offer("!d", sending=3, got=1)
        self.assertEqual(book.status("!d"), SYNC_UNKNOWN)
        # Offre incomplète → en récup (en cours), pas un ratio.
        self.assertIn("en cours", book.received_compact("!d"))
        self.assertEqual(book.inbound_counts("!d"), (1, 3))
        self.assertIn("inconnu", book.sent_compact("!d"))
        book.note_fetch_done()
        self.assertIn("partiel", book.received_compact("!d"))
        book.note_fetch_start(["!e"])
        self.assertEqual(book.status("!e"), SYNC_UNKNOWN)
        self.assertIn("en cours", book.received_compact("!e"))
        self.assertIn("inconnu", book.sent_compact("!e"))
        book.note_fetch_done()
        self.assertEqual(book.status("!e"), SYNC_UNKNOWN)
        self.assertEqual(book.received_compact("!e"), "—")

        # ACK 0x03 met à jour Envoyé jusqu'à complet.
        book.note_ack("!f", "waypoint", 7, [out])
        self.assertEqual(book.status("!f"), SYNC_COMPLETE)
        self.assertIn("complet", book.sent_compact("!f"))

        # Après tout effacer / store vide : Envoyé complet (vide) ; Reçu séparé.
        tomb = dict(out)
        tomb["deleted"] = 1
        empty_book = PeerSyncBook()
        empty_book.note_inventory("!b", full, [out])
        self.assertIn("complet", empty_book.sent_compact("!b"))
        empty_book.note_inventory("!b", full, [tomb])
        self.assertEqual(empty_book.status("!b"), SYNC_COMPLETE)
        self.assertEqual(empty_book.counts("!b"), (0, 0))
        self.assertIn("complet", empty_book.sent_compact("!b"))
        self.assertIn("complet", empty_book.sent_label("!b"))
        empty_book.note_heal("!b")
        self.assertIn("complet", empty_book.sent_compact("!b"))
        empty_book.note_fetch_start(["!b"])
        empty_book.note_offer("!b", sending=13, got=13)
        self.assertIn("complet", empty_book.sent_compact("!b"))
        self.assertIn("en cours", empty_book.received_compact("!b"))
        self.assertEqual(empty_book.inbound_counts("!b"), (13, 13))
        empty_book.note_fetch_done()
        self.assertIn("complet", empty_book.received_compact("!b"))
        empty_book.note_fetch_start(["!b"])
        empty_book.note_offer("!b", sending=3, got=0)
        self.assertIn("complet", empty_book.sent_compact("!b"))
        self.assertIn("en cours", empty_book.received_compact("!b"))
        got, want = empty_book.inbound_counts("!b")
        self.assertEqual(got, 0)
        self.assertGreaterEqual(want, 3)
        empty_book.note_fetch_done()
        self.assertIn("complet", empty_book.sent_compact("!b"))
        self.assertIn("partiel", empty_book.received_compact("!b"))
        empty_book.mark_empty()
        self.assertIn("complet", empty_book.sent_compact("!b"))
        self.assertIn("complet", empty_book.compact_label("!b"))
        # Après wipe puis nouvel objet : Envoyé ne reste pas faussement complet.
        empty_book.realign_outbound([out])
        self.assertEqual(empty_book.counts("!b"), (0, 1))
        self.assertEqual(empty_book.status("!b"), SYNC_PARTIAL)
        self.assertIn("partiel", empty_book.sent_compact("!b"))

    def test_sent_count_accumulates_across_inventory_frames(self) -> None:
        def outbound(object_id: int) -> dict:
            return {
                "kind": "waypoint",
                "object_id": object_id,
                "icon": 0,
                "points": [[48.0, 2.0]],
                "note": "",
                "author": "moi",
                "direction": "out",
                "uuid": f"{object_id:016x}",
                "created_at": 1,
                "updated_at": 1,
                "deleted": 0,
            }

        first = outbound(7)
        second = outbound(8)
        local = [first, second]
        book = PeerSyncBook()
        book.note_ack("!p", "waypoint", 7, local)
        book.note_ack("!p", "waypoint", 8, local)
        self.assertEqual(book.counts("!p"), (2, 2))
        only_first = [{
            "kind": "waypoint",
            "object_id": 7,
            "crc": crc24(payload_crc(encode_stored(first))),
        }]
        book.note_inventory("!p", only_first, local)
        self.assertEqual(book.counts("!p"), (2, 2))
        book.note_inventory("!p", [], local)
        self.assertEqual(book.counts("!p"), (2, 2))

        other = PeerSyncBook()
        other.note_inventory("!q", only_first, local)
        self.assertEqual(other.counts("!q"), (1, 2))
        only_second = [{
            "kind": "waypoint",
            "object_id": 8,
            "crc": crc24(payload_crc(encode_stored(second))),
        }]
        other.note_inventory("!q", only_second, local)
        self.assertEqual(other.counts("!q"), (2, 2))

    def test_received_count_tracks_objects_outside_fetch(self) -> None:
        book = PeerSyncBook()
        self.assertEqual(book.received_compact("!b"), "—")
        book.note_received("!b", "waypoint", 1)
        self.assertEqual(book.inbound_counts("!b"), (1, 1))
        self.assertIn("complet", book.received_compact("!b"))
        book.note_received("!b", "waypoint", 2)
        self.assertEqual(book.inbound_counts("!b"), (2, 2))
        self.assertIn("complet", book.received_compact("!b"))
        book.note_received("!b", "waypoint", 2)
        self.assertEqual(book.inbound_counts("!b"), (2, 2))
        book.note_offer("!b", sending=4, got=2)
        self.assertEqual(book.inbound_counts("!b"), (2, 4))
        self.assertIn("en cours", book.received_compact("!b"))
        book.note_fetch_done()
        self.assertIn("partiel", book.received_compact("!b"))
        book.note_received("!b", "waypoint", 1, deleted=True)
        self.assertEqual(book.inbound_counts("!b"), (1, 4))
        self.assertIn("partiel", book.received_compact("!b"))
        self.assertEqual(book.counts("!b"), (0, 0))

    def test_received_denominator_is_campaign_total_not_batch(self) -> None:
        items = [
            {"kind": "waypoint", "object_id": index, "crc": 1}
            for index in range(29)
        ]
        book = PeerSyncBook()
        book.note_inventory("!p", items, [])
        for index in range(7):
            book.note_received("!p", "waypoint", index)
        self.assertEqual(book.inbound_counts("!p"), (7, 29))
        self.assertIn("partiel", book.received_compact("!p"))
        book.note_offer("!p", sending=7, got=7)
        self.assertEqual(book.inbound_counts("!p"), (7, 29))
        self.assertNotEqual(book.inbound_counts("!p"), (7, 7))
        # Offre avec reste → en cours tant que fetch non clos.
        self.assertIn("en cours", book.received_compact("!p"))
        book.note_fetch_done()
        self.assertIn("partiel", book.received_compact("!p"))

        chunked = PeerSyncBook()
        chunked.note_inventory("!r", items[:22], [])
        chunked.note_inventory("!r", items[22:], [])
        for index in range(7):
            chunked.note_received("!r", "waypoint", index)
        self.assertEqual(chunked.inbound_counts("!r"), (7, 29))
        self.assertIn("partiel", chunked.received_compact("!r"))

        offered = PeerSyncBook()
        for index in range(7):
            offered.note_received("!q", "waypoint", index)
        offered.note_offer("!q", sending=7, got=7, total=29)
        self.assertEqual(offered.inbound_counts("!q"), (7, 29))
        self.assertIn("en cours", offered.received_compact("!q"))
        offered.note_fetch_done()
        self.assertIn("partiel", offered.received_compact("!q"))

    def test_join_accept_arms_recover_without_a_burst(self) -> None:
        step = JoinCatchup()
        self.assertEqual(step.on_accept(linked=True, can_emit=True), "announced")
        self.assertFalse(step.announce_pending)
        self.assertTrue(step.recover_pending)
        self.assertEqual(step.take_next(can_emit=True), "recover")
        self.assertIsNone(step.take_next(can_emit=True))
        self.assertEqual(recovery_notice(sent=True, blocked="notice_quota_deferred"), "notice_recover_started")

    def test_join_accept_says_deferred_when_quota_blocks(self) -> None:
        step = JoinCatchup()
        self.assertEqual(step.on_accept(linked=True, can_emit=False), "deferred")
        self.assertEqual(
            recovery_notice(sent=False, blocked="notice_quota_deferred"),
            "notice_quota_deferred",
        )
        self.assertIsNone(step.take_next(can_emit=False))
        self.assertTrue(step.announce_pending)
        self.assertEqual(step.take_next(can_emit=True), "announce")
        self.assertEqual(step.take_next(can_emit=True), "recover")
        self.assertIsNone(step.take_next(can_emit=True))

    def test_join_accept_offline_does_not_claim_started(self) -> None:
        step = JoinCatchup()
        self.assertEqual(step.on_accept(linked=False, can_emit=True), "offline")
        self.assertNotEqual(recovery_notice(sent=False, blocked="notice_duty_cycle_hold"), "notice_recover_started")
        step.clear()
        self.assertIsNone(step.take_next(can_emit=True))

    def test_packet_source_id_and_ack_crc_mask(self) -> None:
        from meshfield.radio import packet_source_id

        self.assertEqual(packet_source_id({"fromId": "!abcd1234"}), "!abcd1234")
        self.assertEqual(packet_source_id({"from": 0xABCD1234}), "!abcd1234")
        payload = encode_object("waypoint", 3, 1, [[48.0, 2.0]], uuid_value="0000000000000003")
        crc = payload_crc(payload)
        sync = TacticalSync()
        sync.track("waypoint", 3, payload, 0, sent=True)
        self.assertTrue(sync.on_ack("waypoint", 3, crc))
        sync.track("waypoint", 4, payload, 0, sent=True)
        # CRC signé éventuel (bit 31) : toujours accepté via masque 32 bits.
        signed = crc - 0x100000000 if crc >= 0x80000000 else crc
        self.assertTrue(sync.on_ack("waypoint", 4, signed))

    def test_clear_outbound_does_not_raise(self) -> None:
        """Bascule campagne appelle clear_outbound — ne doit pas planter sur _moment."""
        sync = TacticalSync(clock=lambda: 100.0)
        payload = encode_object("waypoint", 1, 0, [[48.0, 2.0]], uuid_value="0000000000000001")
        sync.track("waypoint", 1, payload, 0, sent=True)
        sync.clear_outbound()
        self.assertFalse(sync.has_outbound())
        self.assertFalse(sync.has_catchup_in_flight())
        self.assertGreater(sync._inventory_at, 100.0)

    def test_catchup_in_flight_ignores_pending_only(self) -> None:
        """Pending ACK seul ≠ catch-up ; heal/catch oui (anti-reset sync_req)."""
        sync = TacticalSync(clock=lambda: 0.0)
        a = encode_object("waypoint", 1, 0, [[48.0, 2.0]], uuid_value="0000000000000001")
        sync.track("waypoint", 1, a, 0, sent=True, now=0.0)
        self.assertTrue(sync.has_outbound())
        self.assertFalse(sync.has_catchup_in_flight())
        # ≥2 objets : 1 immédiat + reste en _catch (HEAL_IMMEDIATE=1).
        rows = [
            {
                "kind": "waypoint",
                "object_id": n,
                "icon": 0,
                "points": [[48.0 + n * 0.01, 2.0]],
                "note": "",
                "author": "",
                "uuid": f"{n:016x}",
                "created_at": 1000 + n,
                "updated_at": 2000 + n,
                "deleted": 0,
            }
            for n in (2, 3)
        ]
        self.assertEqual(len(sync.catch_up(0, rows, channel=0, now=0.0)), 1)
        self.assertTrue(sync.has_catchup_in_flight())
        self.assertTrue(sync.has_outbound())

    def test_nudge_unacked_makes_pending_due_without_burst(self) -> None:
        """Voisin vivant : nudge rend dus les non-ACK ; due(limit=1) = 1 paquet/appel."""
        sync = TacticalSync(clock=lambda: 0.0)
        a = encode_object("waypoint", 1, 0, [[48.0, 2.0]], uuid_value="0000000000000001")
        b = encode_object("waypoint", 2, 0, [[48.1, 2.1]], uuid_value="0000000000000002")
        sync.track("waypoint", 1, a, 0, sent=True, now=0.0)
        sync.track("waypoint", 2, b, 0, sent=True, now=0.0)
        # Encore dans la fenêtre RETRY : rien de dû.
        self.assertEqual(sync.due(now=1.0, limit=1), [])
        self.assertEqual(sync.nudge_unacked(now=1.0), 2)
        first = sync.due(now=1.0, limit=1)
        self.assertEqual(len(first), 1)
        # Un appel = un paquet ; le 2e sort au tic suivant (2e due), pas en rafale.
        second = sync.due(now=1.0, limit=1)
        self.assertEqual(len(second), 1)
        self.assertNotEqual(first[0][0], second[0][0])
        self.assertEqual(sync.due(now=1.0, limit=1), [])

    def test_duty_cycle_hold_blocks_retry_heal_inventory(self) -> None:
        """DUTY_CYCLE_LIMIT → pause profil local ; pas d'empilement ; reprise 1/appel."""
        now = [10.0]
        sync = TacticalSync(clock=lambda: now[0])
        sync.set_local_radio("EU_868", "LONG_FAST")
        hold = sync.radio_profile().duty_hold_s
        payload = encode_object("waypoint", 6, 0, [[49.2, 2.2]], uuid_value="0000000000000006")
        sync.track("waypoint", 6, payload, 0, sent=True, now=0.0)
        sync.arm_inventory(0, now=0.0)
        local = {
            "kind": "waypoint",
            "object_id": 7,
            "icon": 0,
            "points": [[49.2, 2.2]],
            "direction": "out",
            "uuid": "0000000000000007",
        }
        resend, _ = sync.missing([], [local], now=10.0)
        self.assertEqual(len(resend), 1)
        self.assertIsNotNone(sync.take_offer())

        until = sync.note_duty_cycle(now=10.0)
        self.assertEqual(until, 10.0 + hold)
        self.assertTrue(sync.tx_held(now=10.0))
        self.assertEqual(sync.due(now=10.0, limit=1), [])
        self.assertEqual(sync.heal_due(now=10.0, limit=1), [])
        self.assertFalse(sync.inventory_due(now=10.0))
        self.assertIsNone(sync.take_offer())

        sync.nudge_unacked(now=15.0)
        self.assertEqual(sync.due(now=15.0, limit=1), [])

        now[0] = 10.0 + hold
        self.assertFalse(sync.tx_held())
        first = sync.due(limit=1)
        self.assertEqual(len(first), 1)
        # Pas de rafale : un seul paquet par appel (2ᵉ pending au tic suivant).
        # Intervalle profil : note_tx n'est pas appelé ici ; due() peut enchaîner
        # plusieurs appels dans le même instant de test.
        second = sync.due(limit=1)
        self.assertEqual(len(second), 1)
        self.assertNotEqual(first[0][0], second[0][0])
        self.assertEqual(sync.due(limit=1), [])

    def test_heal_gap_and_defer_heal(self) -> None:
        """HEAL_GAP espace la file ; defer_heal réinjecte sans seconde file UI."""
        sync = TacticalSync(clock=lambda: 0.0)
        crowd = [
            {
                "kind": "waypoint",
                "object_id": index,
                "icon": 0,
                "points": [[48.0, 2.0]],
                "direction": "out",
                "author": "6tm2",
                "uuid": f"{index:016x}",
            }
            for index in range(1, 5)
        ]
        immediate, _ = sync.missing([], crowd, now=0.0)
        self.assertEqual(len(immediate), 1)
        self.assertEqual(sync.heal_due(now=0.0, limit=1), [])
        self.assertEqual(sync.heal_due(now=HEAL_GAP_S - 1.0, limit=1), [])
        self.assertEqual(len(sync.heal_due(now=HEAL_GAP_S, limit=1)), 1)

        deferred = TacticalSync(clock=lambda: 0.0)
        payload = encode_object("waypoint", 42, 0, [[48.0, 2.0]], uuid_value="000000000000002a")
        deferred.defer_heal([(payload, 1)], now=0.0)
        batch = deferred.heal_due(now=0.0, limit=1)
        self.assertEqual(len(batch), 1)
        self.assertEqual(batch[0][1], 1)
        self.assertEqual(deferred.heal_due(now=1.0, limit=1), [])
        self.assertEqual(len(deferred.heal_due(now=HEAL_GAP_S, limit=1)), 0)

    def test_mesh_rx_dedup(self) -> None:
        worker = RadioWorker(interface_factory=lambda _mode, _endpoint: None)
        self.assertTrue(worker._remember_mesh_rx(42))
        self.assertFalse(worker._remember_mesh_rx(42))
        self.assertTrue(worker._remember_mesh_rx(43))
        self.assertTrue(worker._remember_mesh_rx(0))
        self.assertTrue(worker._remember_mesh_rx(0))

    def test_delivery_labels(self) -> None:
        # Chaîne phase 1 : en attente → envoyé → relayé/reçu → acquitté, + échec / sans accusé.
        self.assertEqual(describe_delivery("direct", "pending"), "en attente")
        self.assertEqual(describe_delivery("direct", "sent"), "envoyé")
        self.assertEqual(describe_delivery("direct", "relayed"), "relayé")
        self.assertEqual(describe_delivery("mesh", "heard"), "reçu")
        self.assertEqual(describe_delivery("mesh", "ok"), "reçu")
        self.assertEqual(describe_delivery("direct", "ok"), "acquitté")
        self.assertEqual(describe_delivery("direct", "timeout"), "sans accusé")
        self.assertIn("pas de route", describe_delivery("direct", "nak", "NO_ROUTE"))
        self.assertIn("échec", describe_delivery("direct", "nak", "NO_ROUTE"))
        self.assertEqual(delivery_tone("reçu", "out"), "green")
        self.assertEqual(delivery_tone("acquitté", "out"), "green")
        self.assertEqual(delivery_tone("", "in"), "green")
        self.assertEqual(delivery_tone("échec (pas de route)"), "red")
        self.assertEqual(delivery_tone("sans accusé"), "red")
        self.assertEqual(delivery_tone("en attente"), "amber")
        self.assertEqual(delivery_tone("envoyé"), "amber")
        self.assertEqual(delivery_tone("relayé"), "amber")
        self.assertEqual(delivery_tone("entendu"), "amber")
        self.assertEqual(delivery_label("", "in"), "REÇU")
        # Chaque état a une icône (jamais la couleur seule).
        self.assertEqual(delivery_glyph("pending"), "…")
        self.assertEqual(delivery_glyph("sent"), "➤")
        self.assertEqual(delivery_glyph("relayed"), "↗")
        self.assertEqual(delivery_glyph("heard"), "▼")
        self.assertEqual(delivery_glyph("ok", ack_kind="mesh"), "✓")
        self.assertEqual(delivery_glyph("ok", ack_kind="direct"), "✓✓")
        self.assertEqual(delivery_glyph("timeout"), "⚠")
        self.assertEqual(delivery_glyph("nak:NO_ROUTE"), "✗")
        self.assertEqual(delivery_glyph("", "in"), "↓")
        self.assertTrue(
            ack_matches_destination({"fromId": "!0000000b"}, "!0000000b")
        )
        self.assertTrue(ack_matches_destination({"from": 11}, "!0000000b"))
        self.assertFalse(
            ack_matches_destination({"fromId": "!0000000c", "from": 12}, "!0000000b")
        )
        self.assertFalse(ack_matches_destination({"from": 0}, "!0000000b"))

    def test_send_without_radio_is_refused(self) -> None:
        worker = RadioWorker(interface_factory=lambda _mode, _endpoint: None)
        errors = []
        worker.send_failed.connect(errors.append)
        worker.send_text("bonjour")
        self.assertEqual(errors, ["Envoie impossible : connecte d'abord la radio."])

    def test_format_link_error_ble_messages(self) -> None:
        self.assertIn(
            "Appairage Windows",
            format_link_error(LINK_BLE, "AA:BB", Exception("pairing PIN required")),
        )
        self.assertIn(
            "désactivé",
            format_link_error(LINK_BLE, "AA:BB", Exception("Bluetooth is turned off")),
        )
        self.assertIn(
            "Délai dépassé",
            format_link_error(LINK_BLE, "AA:BB", Exception("connection timed out")),
        )
        missing = type("Err", (Exception,), {"kind": "device_not_found"})(
            "No Meshtastic BLE peripheral"
        )
        self.assertIn("introuvable", format_link_error(LINK_BLE, "AA:BB", missing))

    def test_ble_scan_and_open_link_with_fake_factory(self) -> None:
        class Fake:
            def __init__(self) -> None:
                self.closed = False
                self.nodes = {
                    "!0000000a": {
                        "num": 10,
                        "user": {"id": "!0000000a", "shortName": "ME", "longName": "Moi"},
                        "position": {"latitude": 48.1, "longitude": 2.2, "altitude": 10},
                    }
                }
                self.myInfo = None

            def getMyNodeInfo(self):
                return self.nodes["!0000000a"]

            def getShortName(self):
                return "ME"

            def sendText(self, text, destinationId="^all", channelIndex=0, wantAck=False, onResponse=None):
                return type("Packet", (), {"id": 1})()

            def close(self):
                self.closed = True

        opened = []
        fake = Fake()

        def factory(mode, endpoint):
            opened.append((mode, endpoint))
            return fake

        scanned = []
        worker = RadioWorker(
            interface_factory=factory,
            scan_factory=lambda: [("AA:BB:CC:DD:EE:FF", "Nœud — AA:BB:CC:DD:EE:FF")],
        )
        worker.devices_found.connect(scanned.append)
        started = []
        worker.scan_started.connect(lambda: started.append(True))
        worker.scan_ble()
        self.assertEqual(started, [True])
        self.assertEqual(scanned[-1][0][0], "AA:BB:CC:DD:EE:FF")
        linked = []
        worker.connected.connect(lambda endpoint, my_id: linked.append((endpoint, my_id)))
        worker.open_link(LINK_BLE, "AA:BB:CC:DD:EE:FF")
        self.assertEqual(opened, [(LINK_BLE, "AA:BB:CC:DD:EE:FF")])
        self.assertEqual(linked[-1][0], "AA:BB:CC:DD:EE:FF")
        self.assertEqual(linked[-1][1], "!0000000a")
        worker.close_port()
        self.assertTrue(fake.closed)

    def test_fake_radio_lists_nodes_and_sends_on_channel_zero(self) -> None:
        class Fake:
            def __init__(self) -> None:
                self.sent = []
                self.closed = False
                self.nodes = {
                    "!0000000a": {
                        "num": 10,
                        "user": {"id": "!0000000a", "shortName": "ME", "longName": "Moi"},
                        "position": {"latitude": 48.1, "longitude": 2.2, "altitude": 10},
                    }
                }
                self.myInfo = None

            def getMyNodeInfo(self):
                return self.nodes["!0000000a"]

            def getShortName(self):
                return "ME"

            def sendText(self, text, destinationId="^all", channelIndex=0, wantAck=False, onResponse=None):
                self.sent.append((text, channelIndex, destinationId, wantAck))
                self.on_response = onResponse
                return type("Packet", (), {"id": 42})()

            def close(self):
                self.closed = True

        fake = Fake()
        worker = RadioWorker(interface_factory=lambda mode, port: fake)
        nodes = []
        sent = []
        worker.nodes_changed.connect(nodes.append)
        worker.message_out.connect(sent.append)
        worker.open_port("COM9")
        self.assertEqual(nodes[-1][0]["short_name"], "ME")
        self.assertTrue(nodes[-1][0]["is_local"])
        worker.send_text("  salut  ")
        self.assertEqual(fake.sent, [("salut", 0, "^all", True)])
        worker.send_text("perso", 1, "!0000000b")
        self.assertEqual(fake.sent[-1], ("perso", 1, "!0000000b", True))
        self.assertEqual(sent[-1]["peer_id"], "!0000000b")
        self.assertEqual(sent[-1]["channel"], 1)
        self.assertEqual(sent[-1]["packet_id"], 42)
        self.assertEqual(sent[-1]["ack_kind"], "direct")
        acks = []
        worker.delivery.connect(acks.append)
        worker.onAckNak(
            {
                "fromId": "!0000000c",
                "from": 12,
                "decoded": {"requestId": 42, "routing": {"errorReason": "NONE"}},
            }
        )
        self.assertFalse(acks[-1]["matched"])
        self.assertEqual(acks[-1]["packet_id"], 42)
        worker._on_routing(
            {
                "fromId": "!0000000b",
                "from": 11,
                "decoded": {"requestId": 42, "routing": {"errorReason": "NONE"}},
            },
            interface=fake,
        )
        self.assertTrue(acks[-1]["matched"])
        self.assertEqual(sent[-1]["sender_name"], "ME")
        worker._on_text(
            {"channel": 0, "fromId": "!0000000b", "decoded": {"text": "reçu"}},
            interface=fake,
        )
        incoming = []
        worker.message_in.connect(incoming.append)
        worker._on_text(
            {"channel": 0, "fromId": "!0000000b", "decoded": {"text": "reçu"}},
            interface=fake,
        )
        self.assertEqual(incoming[-1]["text"], "reçu")
        worker._on_text(
            {"channel": 2, "toId": "^all", "decoded": {"text": "secret"}},
            interface=fake,
        )
        self.assertEqual([item["text"] for item in incoming], ["reçu", "secret"])
        self.assertEqual(incoming[-1]["channel"], 2)
        worker.close_port()
        self.assertTrue(fake.closed)

    def test_standard_position_telemetry_refresh_snapshot(self) -> None:
        """POSITION_APP / TELEMETRY_APP : la lib met à jour interface.nodes avant
        de publier le topic ; le worker doit rafraîchir le snapshot pour l'UI."""

        class Fake:
            def __init__(self) -> None:
                self.closed = False
                self.nodes = {
                    "!0000000a": {
                        "num": 10,
                        "user": {"id": "!0000000a", "shortName": "ME", "longName": "Moi"},
                        "position": {"latitude": 48.1, "longitude": 2.2, "altitude": 10},
                    },
                    "!0000000b": {
                        "num": 11,
                        "user": {"id": "!0000000b", "shortName": "PA", "longName": "Pair"},
                    },
                }
                self.myInfo = None

            def getMyNodeInfo(self):
                return self.nodes["!0000000a"]

            def getShortName(self):
                return "ME"

            def close(self):
                self.closed = True

        fake = Fake()
        worker = RadioWorker(interface_factory=lambda mode, port: fake)
        nodes = []
        worker.nodes_changed.connect(nodes.append)
        worker.open_port("COM9")
        # POSITION_APP : la lib a déjà écrit la position dans interface.nodes.
        fake.nodes["!0000000b"]["position"] = {
            "latitude": 48.5,
            "longitude": 2.5,
            "altitude": 120,
        }
        worker._on_position(
            {"id": 700, "fromId": "!0000000b", "decoded": {"portnum": "POSITION_APP"}},
            interface=fake,
        )
        pair = next(n for n in nodes[-1] if n["id"] == "!0000000b")
        self.assertEqual(pair["latitude"], 48.5)
        self.assertEqual(pair["longitude"], 2.5)
        self.assertEqual(pair["altitude"], 120)
        # TELEMETRY_APP : deviceMetrics (batterie / tension).
        fake.nodes["!0000000b"]["deviceMetrics"] = {"batteryLevel": 87, "voltage": 4.1}
        worker._on_telemetry(
            {"id": 701, "fromId": "!0000000b", "decoded": {"portnum": "TELEMETRY_APP"}},
            interface=fake,
        )
        pair = next(n for n in nodes[-1] if n["id"] == "!0000000b")
        self.assertEqual(pair["battery"], 87)
        self.assertAlmostEqual(pair["voltage"], 4.1)
        # Doublon LoRa (même mesh id relayé) : pas de second rafraîchissement.
        count = len(nodes)
        worker._on_position(
            {"id": 700, "fromId": "!0000000b", "decoded": {"portnum": "POSITION_APP"}},
            interface=fake,
        )
        self.assertEqual(len(nodes), count)
        # Paquet d'une autre interface ignoré.
        worker._on_telemetry(
            {"id": 702, "fromId": "!0000000b", "decoded": {"portnum": "TELEMETRY_APP"}},
            interface=object(),
        )
        self.assertEqual(len(nodes), count)
        worker.close_port()
        self.assertTrue(fake.closed)

    def test_node_status_frame_roundtrip(self) -> None:
        from meshfield.tactical import (
            encode_node_status,
            inspect_payload,
            node_status_signature,
        )

        raw = encode_node_status(
            latitude=48.8566,
            longitude=2.3522,
            altitude=35,
            sats_in_view=9,
            fix_type=3,
            battery=87,
            voltage=3.91,
        )
        seen = inspect_payload(raw)
        self.assertEqual(seen["frame"], "node_status")
        self.assertAlmostEqual(seen["latitude"], 48.8566, places=5)
        self.assertAlmostEqual(seen["longitude"], 2.3522, places=5)
        self.assertEqual(seen["altitude"], 35)
        self.assertEqual(seen["sats_in_view"], 9)
        self.assertEqual(seen["fix_type"], 3)
        self.assertEqual(seen["battery"], 87)
        self.assertAlmostEqual(seen["voltage"], 3.91, places=2)
        sig = node_status_signature(
            latitude=48.8566,
            longitude=2.3522,
            altitude=35,
            sats_in_view=9,
            fix_type=3,
            battery=87,
            voltage=3.91,
        )
        self.assertEqual(
            sig,
            node_status_signature(
                latitude=48.8566,
                longitude=2.3522,
                altitude=35,
                sats_in_view=9,
                fix_type=3,
                battery=87,
                voltage=3.91,
            ),
        )
        bat_only = encode_node_status(battery=50)
        self.assertEqual(inspect_payload(bat_only)["battery"], 50)
        self.assertIsNone(inspect_payload(bat_only).get("latitude"))

    def test_campaign_frame_roundtrip_and_store_raz(self) -> None:
        from meshfield.tactical import (
            encode_campaign,
            inspect_payload,
            new_campaign_id,
        )

        campaign_id = new_campaign_id()
        raw = encode_campaign(campaign_id, "Mission Nord")
        seen = inspect_payload(raw)
        self.assertEqual(seen["frame"], "campaign")
        self.assertEqual(seen["campaign_id"], campaign_id)
        self.assertEqual(seen["name"], "Mission Nord")

        with tempfile.TemporaryDirectory() as folder:
            store = MessageStore(Path(folder) / "messages.sqlite")
            first = store.ensure_default_campaign()
            store.upsert_tactical(
                "waypoint", 1, 0, [[48.0, 2.0]], "!me", "out",
            )
            self.assertTrue(store.has_tactical_work())
            other = store.create_campaign("Autre")
            store.set_active_campaign(other["id"], name=other["name"], raz=True)
            self.assertFalse(store.has_tactical_work())
            self.assertEqual(store.active_campaign()["id"], other["id"])
            self.assertNotEqual(first["id"], other["id"])

    def test_truth_snapshot_delta_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = MessageStore(Path(folder) / "messages.sqlite")
            store.ensure_default_campaign()
            store.upsert_tactical(
                "waypoint", 1, 0, [[48.0, 2.0]], "!me", "out",
                uuid_value="1111111122223331",
                created_at=100, updated_at=100,
            )
            known = store.tactical_known()
            digest = truth_digest_from_objects(store.active_campaign()["id"], known)
            store.save_truth_snapshot(
                digest["campaign_id"], digest["set_crc"], living_fingerprints(known),
            )
            store.upsert_tactical(
                "waypoint", 2, 0, [[48.1, 2.1]], "!me", "out",
                uuid_value="1111111122223332",
                created_at=200, updated_at=200,
            )
            after = store.tactical_known()
            delta = store.objects_after_truth_crc(digest["set_crc"], after)
            self.assertIsNotNone(delta)
            self.assertEqual([int(o["object_id"]) for o in delta], [2])
            self.assertIsNone(store.objects_after_truth_crc(0xDEADBEEF, after))
            covered = store.objects_after_truth_crc(
                digest["set_crc"],
                [o for o in after if int(o["object_id"]) == 1],
            )
            self.assertEqual(covered, [])

    def test_tactical_tx_registers_mesh_id_for_routing_ack(self) -> None:
        class Fake:
            def __init__(self) -> None:
                self.nodes = {
                    "!0000000a": {
                        "num": 10,
                        "user": {"id": "!0000000a", "shortName": "ME", "longName": "Moi"},
                    }
                }
                self.myInfo = None
                self.queueStatus = None

            def getMyNodeInfo(self):
                return self.nodes["!0000000a"]

            def getShortName(self):
                return "ME"

            def sendData(self, data, portNum=0, wantAck=False, channelIndex=0, onResponse=None, hopLimit=None):
                self.on_response = onResponse
                return type("Packet", (), {"id": 77})()

            def close(self):
                pass

        fake = Fake()
        worker = RadioWorker(interface_factory=lambda mode, port: fake)
        worker.open_port("COM9")
        payload = encode_object("waypoint", 35, 1, [[48.1, 2.2]], uuid_value="0000000000000023")
        deliveries = []
        worker.delivery.connect(deliveries.append)
        worker.send_tactical({"payload": payload, "channel": 0, "reason": "publish"})
        self.assertIn(77, worker._awaiting)
        self.assertIn(77, worker._awaiting_tact)
        self.assertIn("waypoint#35", worker._awaiting_tact[77])
        worker.onAckNak(
            {
                "fromId": "!0000000b",
                "from": 11,
                "decoded": {"requestId": 77, "routing": {"errorReason": "NONE"}},
            }
        )
        self.assertEqual(len(deliveries), 1)
        self.assertTrue(deliveries[0]["matched"])
        self.assertNotIn(77, worker._awaiting)
        self.assertNotIn(77, worker._awaiting_tact)
        worker.close_port()

    def test_link_mute_watchdog_detects_dead_node_and_recovers(self) -> None:
        """Mute-link watchdog: total RX silence + unanswered wantAck TX.

        Reproduces the 2026-12-19 ~15:13 outage (local node mute on the serial
        port while wantAck TXs piled up unanswered): the watchdog must declare
        the link mute exactly once, not fire on plain silence with nothing
        awaiting an answer, then recover as soon as a packet comes back in.
        """

        class Fake:
            def __init__(self) -> None:
                self.closed = False
                self.nodes = {
                    "!0000000a": {
                        "num": 10,
                        "user": {"id": "!0000000a", "shortName": "ME", "longName": "Moi"},
                    }
                }
                self.myInfo = None

            def getMyNodeInfo(self):
                return self.nodes["!0000000a"]

            def getShortName(self):
                return "ME"

            def sendText(self, text, destinationId="^all", channelIndex=0, wantAck=False, onResponse=None):
                return type("Packet", (), {"id": 42})()

            def close(self):
                self.closed = True

        from meshfield.radio import LINK_MUTE_ACK_S, LINK_MUTE_SILENCE_S

        fake = Fake()
        worker = RadioWorker(interface_factory=lambda mode, port: fake)
        events = []
        worker.link_mute.connect(lambda mute, silence: events.append((mute, silence)))
        worker.open_port("COM9")
        now = 10_000.0

        # wantAck TX (text) -> timestamped for the watchdog.
        worker.send_text("salut")
        self.assertIn(42, worker._awaiting_since)

        # False positives avoided while the link is not declared mute:
        # long RX silence but recent wantAck (< threshold) -> nothing.
        worker._last_rx_at = now - (LINK_MUTE_SILENCE_S + 60)
        worker._awaiting_since[42] = now - (LINK_MUTE_ACK_S - 10)
        worker._check_link_mute(now=now)
        self.assertEqual(events, [])
        # Long RX silence with no wantAck TX awaiting -> nothing.
        worker._awaiting_since.clear()
        worker._check_link_mute(now=now)
        self.assertEqual(events, [])

        # Long RX silence + old wantAck -> mute link, emitted exactly once.
        worker._awaiting_since[42] = now - (LINK_MUTE_ACK_S + 30)
        worker._check_link_mute(now=now)
        self.assertEqual(len(events), 1)
        self.assertTrue(events[0][0])
        worker._check_link_mute(now=now + 5)
        self.assertEqual(len(events), 1)

        # A packet comes back in (local node auto-ACK) -> recovered.
        worker._last_rx_at = now + 20
        worker._awaiting_since.clear()
        worker._check_link_mute(now=now + 20)
        self.assertEqual(len(events), 2)
        self.assertFalse(events[1][0])

        # Reception really timestamps the watchdog (real RX path).
        worker._on_text(
            {"channel": 0, "fromId": "!0000000b", "decoded": {"text": "reçu"}},
            interface=fake,
        )
        self.assertGreater(worker._last_rx_at, 0)

        # ACK received -> the wantAck TX leaves the watch list.
        worker.send_text("encore")
        self.assertIn(42, worker._awaiting_since)
        worker.onAckNak(
            {
                "fromId": "!0000000b",
                "from": 11,
                "decoded": {"requestId": 42, "routing": {"errorReason": "NONE"}},
            }
        )
        self.assertNotIn(42, worker._awaiting_since)

        # Link closed -> watchdog disarmed, no more mute emission.
        worker._last_rx_at = now - (LINK_MUTE_SILENCE_S + 60)
        worker._awaiting_since[42] = now - (LINK_MUTE_ACK_S + 30)
        worker.close_port()
        self.assertFalse(worker._mute)
        worker._check_link_mute(now=now + 100)
        self.assertEqual(len(events), 2)


class AppLogTests(unittest.TestCase):
    def test_ensure_stdio_restores_flush_when_none(self) -> None:
        from meshfield.applog import ensure_stdio

        saved_out, saved_err = sys.stdout, sys.stderr
        try:
            sys.stdout = None  # type: ignore[assignment]
            sys.stderr = None  # type: ignore[assignment]
            ensure_stdio()
            self.assertIsNotNone(sys.stdout)
            self.assertIsNotNone(sys.stderr)
            sys.stdout.flush()
            sys.stderr.flush()
        finally:
            sys.stdout, sys.stderr = saved_out, saved_err

    def test_redact_and_rotating_file(self) -> None:
        from meshfield import applog

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.log"
            os.environ["MESHFIELD_LOG_FILE"] = str(path)
            os.environ["MESHFIELD_LOG_LEVEL"] = "INFO"
            try:
                applog.setup_logging(force=True)
                logger = applog.get_logger("test")
                logger.info("channel psk=deadbeef password: hunter2 ready")
                for handler in logging.getLogger(applog.LOGGER_NAME).handlers:
                    handler.flush()
                text = path.read_text(encoding="utf-8")
                self.assertIn("[redacted]", text)
                self.assertNotIn("deadbeef", text)
                self.assertNotIn("hunter2", text)
                self.assertEqual(applog.preview_text("a" * 100, 20)[-1], "…")
                self.assertIn("psk", applog.redact("psk=abc").lower())
            finally:
                for key in (
                    "MESHFIELD_LOG_FILE",
                    "MESHFIELD_LOG_LEVEL",
                    "MESHTASTIC_LOG_FILE",
                    "MESHTASTIC_LOG_LEVEL",
                ):
                    os.environ.pop(key, None)
                applog.setup_logging(force=True)

    def test_log_file_rebrand_keeps_legacy_history(self) -> None:
        from meshfield import applog

        with tempfile.TemporaryDirectory() as folder:
            env = {
                "MESHFIELD_LOG_FILE": "",
                "MESHTASTIC_LOG_FILE": "",
                "MESHFIELD_LOG_LEVEL": "",
                "MESHTASTIC_LOG_LEVEL": "DEBUG",
            }
            with (
                unittest.mock.patch.dict(os.environ, env),
                unittest.mock.patch.object(applog, "log_dir", return_value=Path(folder)),
            ):
                legacy = Path(folder) / "meshtastic-offline.log"
                legacy.write_text("old", encoding="utf-8")
                self.assertEqual(applog.log_file(), legacy)
                self.assertEqual(applog.resolve_level(), logging.DEBUG)
                current = Path(folder) / "meshfield.log"
                current.write_text("new", encoding="utf-8")
                self.assertEqual(applog.log_file(), current)

    def test_frozen_data_dir_reuses_legacy_packaging_folder(self) -> None:
        from meshfield import paths

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            current_root = root / "MeshField"
            legacy_data = root / "MeshtasticOffline" / "data"
            legacy_data.mkdir(parents=True)
            with (
                unittest.mock.patch.object(paths, "_frozen", return_value=True),
                unittest.mock.patch.object(paths, "project_root", return_value=current_root),
            ):
                self.assertEqual(paths.data_dir(), legacy_data)
                current_data = current_root / "data"
                current_data.mkdir(parents=True)
                self.assertEqual(paths.data_dir(), current_data)

    def test_summarize_tactical_info_and_debug(self) -> None:
        from meshfield.applog import summarize_tactical

        point = {
            "frame": "object",
            "kind": "waypoint",
            "object_id": 12,
            "points": [[48.85, 2.35]],
            "author": "Ada",
            "note": "relais",
            "crc": 0xABCD,
        }
        info = summarize_tactical(point, direction="RX", channel=0, peer="!ab", hop=2, hop_start=3)
        self.assertIn("waypoint#12", info)
        self.assertIn("@48.85000,2.35000", info)
        self.assertIn("hop=2/3", info)
        self.assertNotIn("note=", info)
        debug = summarize_tactical(point, direction="RX", channel=0, verbose=True)
        self.assertIn("by=Ada", debug)
        self.assertIn("note=", debug)
        ack = summarize_tactical(
            {"frame": "ack", "kind": "waypoint", "object_id": 12, "crc": 1},
            direction="TX",
            reason="ack_reply",
        )
        self.assertIn("ack", ack)
        self.assertIn("waypoint#12", ack)
        self.assertIn("why=ack_reply", ack)
        inv = summarize_tactical(
            {"frame": "inventory", "items": [{"kind": "waypoint", "object_id": 1}]},
            verbose=True,
        )
        self.assertIn("count=1", inv)
        self.assertIn("items=[waypoint#1]", inv)


if __name__ == "__main__":
    unittest.main()
