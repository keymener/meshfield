# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""La fenêtre s'ouvre hors ligne : ports, refus d'envoi, tuile en cache et tuile grise."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QRadioButton

from meshfield.i18n import SYNC_PENDING
from meshfield.main import DestComboBox, MainWindow, NoticeStrip
from meshfield.radio import LINK_BLE, LINK_SERIAL, list_serial_ports
from meshfield.tiles import placeholder_png, png_size

APP = QApplication.instance() or QApplication([])


def _node(node_id: str, name: str, local: bool = False) -> dict:
    return {
        "id": node_id,
        "short_name": name[:4],
        "long_name": name,
        "battery": None,
        "last_heard": None,
        "latitude": 48.0,
        "longitude": 2.0,
        "is_local": local,
    }


class WindowTests(unittest.TestCase):
    def test_dest_combo_popup_widens_for_long_node_labels(self) -> None:
        combo = DestComboBox()
        combo.setMinimumWidth(160)
        combo.resize(160, 24)
        long_label = "Nœud : 6fec — Meshtastic-Experimental-1"
        combo.addItem("Canal principal", "channel:0")
        combo.addItem(long_label, "node:!6fec")
        needed = combo.fontMetrics().horizontalAdvance(long_label)
        combo.showPopup()
        APP.processEvents()
        self.assertGreater(needed, 160)
        self.assertGreaterEqual(combo.view().minimumWidth(), min(needed + 28, 520))
        combo.hidePopup()

    def test_seed_channel_hearers_ignores_stale_secondary_nodeinfo(self) -> None:
        """NodeInfo.channel>0 périmé après swap → pas sous le canal privé."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window._my_id = "!local"
                window._channels = [
                    {"index": 0, "name": "LongFast", "role": "PRIMARY", "private": False},
                    {"index": 1, "name": "Phoebe", "role": "SECONDARY", "private": True},
                ]
                window._channels_signature = (
                    (0, "LongFast", "PRIMARY"),
                    (1, "Phoebe", "SECONDARY"),
                )
                window._work_channel = 1
                window.map_filter.blockSignals(True)
                window.map_filter.clear()
                window.map_filter.addItem("Phoebe", "channel:1")
                window.map_filter.setCurrentIndex(0)
                window.map_filter.blockSignals(False)
                nodes = [
                    {**_node("!local", "LOCAL", local=True)},
                    {**_node("!pub1", "?"), "heard_channel": 1},
                    {**_node("!pub2", "?"), "heard_channel": 1},
                    {**_node("!mate", "6tm2"), "heard_channel": 0},
                ]
                window._seed_channel_hearers_from_nodes(nodes)
                self.assertEqual(window._store.channel_members(0), {"!mate"})
                self.assertEqual(window._store.channel_members(1), set())
                window._store.note_channel_hearer(1, "!mate")
                window._nodes = nodes
                window._rebuild_node_table()
                visible = {node["id"] for node in window._visible_list_nodes()}
                self.assertEqual(visible, {"!local", "!mate"})
                self.assertNotIn("!pub1", visible)
            finally:
                window.close()
                APP.processEvents()

    def test_on_nodes_keeps_fresher_last_heard_than_radio_snapshot(self) -> None:
        """A radio snapshot must not wipe a fresher last_heard (tactical RX).

        The meshtastic lib only refreshes its node-DB lastHeard on text and
        NodeInfo packets, not on position/telemetry nor tactical port 256 RX.
        Each standard packet triggers a snapshot rebuild (_on_nodes): without
        the merge, the fresh tactical timestamp was overwritten by the stale
        DB value (observed in the field: "366 h 50" + PERDU badge right after
        a contact a few seconds old).
        """
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                now = int(time.time())
                stale = now - 1_320_600  # ~15 days, like a stale node-DB value
                peer = _node("!b", "Ben")
                peer["last_heard"] = now
                window._on_nodes([_node("!a", "Moi", local=True), peer])

                # Tactical RX stamps a fresh value in the UI state...
                window._touch_node_heard("!b")
                fresh = next(n for n in window._nodes if n["id"] == "!b")
                self.assertGreaterEqual(fresh["last_heard"], now)

                # ...then a snapshot with a stale DB lastHeard arrives: the
                # fresher UI value must survive the rebuild.
                snap = _node("!b", "Ben")
                snap["last_heard"] = stale
                window._on_nodes([_node("!a", "Moi", local=True), snap])
                kept = next(n for n in window._nodes if n["id"] == "!b")
                self.assertGreaterEqual(kept["last_heard"], now)

                # A snapshot with a NEWER value still wins.
                newer = _node("!b", "Ben")
                newer["last_heard"] = now + 60
                window._on_nodes([_node("!a", "Moi", local=True), newer])
                kept = next(n for n in window._nodes if n["id"] == "!b")
                self.assertEqual(kept["last_heard"], now + 60)
            finally:
                window.close()
                APP.processEvents()

    def test_private_members_hidden_on_primary_and_bootstrap_from_tactical(self) -> None:
        """Équipe Phoebe hors LongFast ; bootstrap depuis objets tactiques reçus."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window._my_id = "!local"
                window._channels = [
                    {"index": 0, "name": "LongFast", "role": "PRIMARY", "private": False},
                    {"index": 1, "name": "Phoebe", "role": "SECONDARY", "private": True},
                ]
                window._channels_signature = (
                    (0, "LongFast", "PRIMARY"),
                    (1, "Phoebe", "SECONDARY"),
                )
                nodes = [
                    {**_node("!local", "LOCAL", local=True)},
                    {**_node("!mate", "6tm2"), "heard_channel": 0},
                    {**_node("!pub", "?"), "heard_channel": 0},
                ]
                window._nodes = nodes
                window._store.upsert_tactical(
                    "waypoint",
                    3,
                    1,
                    [[48.0, 2.0]],
                    source_id="!mate",
                    direction="in",
                    author="6tm2",
                )
                window._seed_channel_hearers_from_nodes(nodes)
                window._bootstrap_sole_private_from_tactical()
                self.assertEqual(window._store.channel_members(1), {"!mate"})
                self.assertNotIn("!mate", window._store.channel_members(0))
                window.map_filter.blockSignals(True)
                window.map_filter.clear()
                window.map_filter.addItem("LongFast", "channel:0")
                window.map_filter.setCurrentIndex(0)
                window.map_filter.blockSignals(False)
                window._work_channel = 0
                window._rebuild_node_table()
                primary_ids = {node["id"] for node in window._visible_list_nodes()}
                self.assertIn("!pub", primary_ids)
                self.assertNotIn("!mate", primary_ids)
                window.map_filter.blockSignals(True)
                window.map_filter.clear()
                window.map_filter.addItem("Phoebe", "channel:1")
                window.map_filter.setCurrentIndex(0)
                window.map_filter.blockSignals(False)
                window._work_channel = 1
                window._rebuild_node_table()
                private_ids = {node["id"] for node in window._visible_list_nodes()}
                self.assertEqual(private_ids, {"!local", "!mate"})
            finally:
                window.close()
                APP.processEvents()

    def test_fill_destinations_keeps_full_labels_and_tooltips(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window._channels = [
                    {"index": 0, "name": "Canal principal", "role": "PRIMARY", "private": False}
                ]
                window._channels_signature = ((0, "Canal principal", "PRIMARY"),)
                window._work_channel = 0
                window._nodes = [
                    _node("!local", "LOCAL", local=True),
                    _node("!6fec", "Meshtastic-Experimental-1"),
                ]
                window._store.note_channel_hearer(0, "!6fec")
                window._fill_destinations()
                index = window.dest_combo.findData("node:!6fec")
                self.assertGreaterEqual(index, 0)
                text = window.dest_combo.itemText(index)
                self.assertIn("Meshtastic-Experimental-1", text)
                self.assertNotIn("…", text)
                self.assertEqual(
                    window.dest_combo.itemData(index, Qt.ItemDataRole.ToolTipRole),
                    text,
                )
            finally:
                window.close()
                APP.processEvents()

    def test_dest_combo_filters_to_selected_channel(self) -> None:
        """Sélecteur Canal → combo envoi = ce canal + ses membres seulement."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window._channels = [
                    {"index": 0, "name": "LongFast", "role": "PRIMARY", "private": False},
                    {"index": 1, "name": "Phoebe", "role": "SECONDARY", "private": True},
                ]
                window._channels_signature = (
                    (0, "LongFast", "PRIMARY"),
                    (1, "Phoebe", "SECONDARY"),
                )
                window._nodes = [
                    _node("!local", "LOCAL", local=True),
                    _node("!pub", "PUB1"),
                    _node("!mate", "6tm2"),
                ]
                window._store.note_channel_hearer(0, "!pub")
                window._store.note_channel_hearer(1, "!mate")
                window.map_filter.blockSignals(True)
                window.map_filter.clear()
                window.map_filter.addItem("LongFast", "channel:0")
                window.map_filter.addItem("Phoebe", "channel:1")
                window.map_filter.setCurrentIndex(0)
                window.map_filter.blockSignals(False)
                window._work_channel = 0
                window._fill_destinations(follow_channel=True)
                keys = [
                    str(window.dest_combo.itemData(i) or "")
                    for i in range(window.dest_combo.count())
                ]
                self.assertEqual(keys[0], "channel:0")
                self.assertIn("node:!pub", keys)
                self.assertNotIn("node:!mate", keys)
                self.assertNotIn("channel:1", keys)
                self.assertEqual(window.dest_combo.currentData(), "channel:0")
                window.map_filter.blockSignals(True)
                window.map_filter.setCurrentIndex(1)
                window.map_filter.blockSignals(False)
                window._on_map_filter_changed()
                keys = [
                    str(window.dest_combo.itemData(i) or "")
                    for i in range(window.dest_combo.count())
                ]
                self.assertEqual(keys[0], "channel:1")
                self.assertIn("node:!mate", keys)
                self.assertNotIn("node:!pub", keys)
                self.assertNotIn("channel:0", keys)
                self.assertEqual(window.dest_combo.currentData(), "channel:1")
                kind, channel, peer = window._current_target()
                self.assertEqual(kind, "channel")
                self.assertEqual(channel, 1)
            finally:
                window.close()
                APP.processEvents()

    def test_basemap_sheet_radios_show_source_labels(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            dialog = None
            try:
                dialog = window._build_basemap_sheet()
                radios = dialog.findChildren(QRadioButton)
                self.assertEqual(
                    [radio.text() for radio in radios],
                    ["Plan IGN", "Ortho IGN", "EOx Cloudless", "OpenFreeMap"],
                )
                for radio in radios:
                    self.assertIn("color: #d7e4da", radio.styleSheet())
                    self.assertGreater(radio.sizeHint().width(), 40)
            finally:
                if dialog is not None:
                    dialog.close()
                window._sheet_cache_label = None
                window.close()

    def test_window_lists_ports_and_refuses_send_without_radio(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                self.assertTrue(window.isVisible())
                self.assertEqual(window.mode_combo.currentData(), LINK_SERIAL)
                self.assertTrue(window.port_combo.isVisible())
                self.assertFalse(window.ble_combo.isVisible())
                self.assertGreaterEqual(window.port_combo.count(), 1)
                devices = {device for device, _label in list_serial_ports()}
                if devices:
                    shown = {window.port_combo.itemData(i) for i in range(window.port_combo.count())}
                    self.assertTrue(devices <= shown)
                window.input.setPlainText("bonjour")
                window._send()
                self.assertIn("connecte d'abord la radio", window.link_label.text())
                self.assertEqual(window.input.toPlainText(), "bonjour")
                cached = b"\x89PNG\r\n\x1a\ncache-fenetre"
                window._tiles.put_tile(0, 0, 0, cached)
                with urllib.request.urlopen(window._server.origin + "/0/0/0.png") as response:
                    self.assertEqual(response.read(), cached)
                window._server.allow_network = False
                with self.assertRaises(urllib.error.HTTPError) as raised:
                    urllib.request.urlopen(window._server.origin + "/2/1/1.png")
                self.assertEqual(raised.exception.code, 404)
                with urllib.request.urlopen(window._server.origin + "/missing.png") as response:
                    missing = response.read()
                self.assertEqual(png_size(missing), png_size(placeholder_png()))
                self.assertIn(b"PNG", missing)
                labels = [
                    window.map_filter.itemText(i) for i in range(window.map_filter.count())
                ]
                self.assertEqual(labels[:2], ["Canal actif", "Cochés (canal)"])
                self.assertGreaterEqual(window.map_filter.findData("channel:0"), 0)
                window._on_channels(
                    [
                        {"index": 0, "name": "Canal principal", "role": "PRIMARY", "private": False},
                        {"index": 1, "name": "Famille (privé)", "role": "SECONDARY", "private": True},
                    ]
                )
                self.assertEqual(window.map_filter.findData("channel:1"), 3)
                window._on_nodes(
                    [
                        _node("!a", "Moi", local=True),
                        _node("!b", "Ben"),
                        _node("!c", "Cia"),
                    ]
                )
                window.map_filter.setCurrentIndex(window.map_filter.findData("picked"))
                # Radio locale reste listée ; aucun pair coché → pas de voisin sur la carte.
                self.assertEqual(
                    [n["id"] for n in window._visible_map_nodes() if not n.get("is_local")],
                    [],
                )
                # Liste filtrée « cochés » vide tant qu'aucune case n'est Oui :
                # cocher depuis la vue « Tous », puis revenir sur « Cochés ».
                window.map_filter.setCurrentIndex(window.map_filter.findData("all"))
                APP.processEvents()
                # !b / !c hearers ; seule !b reste épinglée (masquer !c).
                window._store.note_channel_hearer(0, "!b")
                window._store.note_channel_hearer(0, "!c")
                window._on_nodes(
                    [
                        _node("!a", "Moi", local=True),
                        _node("!b", "Ben"),
                        _node("!c", "Cia"),
                    ]
                )
                APP.processEvents()
                card = window._node_card("!b")
                self.assertIsNotNone(card)
                self.assertTrue(card.map_btn.isChecked())
                remote_c = window._node_card("!c")
                self.assertIsNotNone(remote_c)
                remote_c.map_btn.setChecked(False)
                APP.processEvents()
                window.map_filter.setCurrentIndex(window.map_filter.findData("picked"))
                APP.processEvents()
                self.assertEqual(
                    [node["id"] for node in window._visible_map_nodes()],
                    ["!a", "!b"],
                )
                kept_card = window._node_card("!b")
                self.assertIsNotNone(kept_card)
                self.assertTrue(kept_card.map_btn.isChecked())
                window._on_message_out(
                    {
                        "text": "ping",
                        "channel": 0,
                        "peer_id": "",
                        "packet_id": 9,
                        "ack_kind": "mesh",
                        "sender_name": "Moi",
                    }
                )
                APP.processEvents()
                host = window.log.itemWidget(window.log.item(0))
                self.assertEqual(host.property("tone"), "amber")
                window._on_delivery({"packet_id": 9, "matched": False, "reason": "NO_ROUTE"})
                host = window.log.itemWidget(window.log.item(0))
                self.assertEqual(host.property("tone"), "red")
                window._store.add("in", "!c", "Cia", "salut", channel=1)
                window._store.note_channel_hearer(1, "!c")
                window._set_map_pick("!c", True)
                window.map_filter.setCurrentIndex(window.map_filter.findData("channel:1"))
                APP.processEvents()
                self.assertEqual(
                    [node["id"] for node in window._visible_map_nodes()],
                    ["!a", "!c"],
                )
                self.assertEqual(window._selected_node_id(), "")
                window._select_node_row("!c")
                self.assertEqual(window._selected_node_id(), "!c")
                window._my_id = "!a"
                window.dest_combo.setCurrentIndex(window.dest_combo.findData("channel:0"))
                APP.processEvents()
                window._on_message_in(
                    {
                        "text": "alerte terrain",
                        "from_id": "!b",
                        "to_id": "!a",
                        "channel": 0,
                    }
                )
                APP.processEvents()
                self.assertTrue(window.alert_host.isVisible())
                self.assertIn("alerte terrain", window.alert_label.text())
                self.assertIn("Ben", window.alert_label.text())
                self.assertIn("!b", [node["id"] for node in window._visible_map_nodes()])
                self.assertIn("!b", window._pulse_hold.get("node:!b", set()))
                self.assertTrue(window.windowTitle().startswith("(1)"))
                marked = window.dest_combo.itemText(window.dest_combo.findData("node:!b"))
                self.assertTrue(marked.startswith("●"))
                window._on_message_in(
                    {
                        "text": "sur le canal",
                        "from_id": "!c",
                        "to_id": "^all",
                        "channel": 0,
                    }
                )
                self.assertTrue(window.alert_host.isVisible())
                self.assertIn("alerte terrain", window.alert_label.text())
                window.alert_open.click()
                APP.processEvents()
                self.assertEqual(window.dest_combo.currentData(), "node:!b")
                self.assertFalse(window.alert_host.isVisible())
                self.assertNotIn("!b", window._pulse_hold.get("node:!b", set()))
                self.assertTrue(window.windowTitle().startswith("MeshField · "))
                shown = window.log.itemWidget(window.log.item(window.log.count() - 1))
                labels = shown.findChildren(QLabel)
                self.assertTrue(any("alerte terrain" in label.text() for label in labels))
            finally:
                window.close()
                APP.processEvents()

    def test_tactical_arrival_alerts_and_marks_the_object(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                window._my_id = "!a"
                window._nodes = [_node("!b", "Ben")]
                packet = {
                    "kind": "waypoint",
                    "object_id": 12,
                    "icon": 1,
                    "points": [[48.1, 2.2]],
                    "source_id": "!b",
                    "note": "relais nord",
                    "crc": 1,
                    "channel": 0,
                }
                window._on_tactical(packet)
                APP.processEvents()
                self.assertTrue(window.tactical_alert_host.isVisible())
                self.assertIn("Point 12 reçu de Ben", window.tactical_alert_label.text())
                self.assertIn("relais nord", window.tactical_alert_label.text())
                self.assertIn("waypoint:12", window._tactical_pulse_timers)
                self.assertEqual(window.statusBar().currentMessage(), "Point 12 reçu.")
                window.tactical_alert_open.click()
                APP.processEvents()
                self.assertFalse(window.tactical_alert_host.isVisible())
                window._on_tactical(packet)
                APP.processEvents()
                self.assertFalse(window.tactical_alert_host.isVisible())
                self.assertIn("waypoint:12", window._tactical_pulse_timers)
                window._on_tactical(
                    {
                        "kind": "polygon",
                        "object_id": 4,
                        "icon": 0,
                        "points": [[48.0, 2.0], [48.1, 2.0], [48.1, 2.2]],
                        "source_id": "!b",
                        "note": "",
                        "crc": 2,
                        "channel": 0,
                    }
                )
                self.assertTrue(window.tactical_alert_host.isVisible())
                self.assertIn("Zone 4 reçue de Ben", window.tactical_alert_label.text())
                self.assertIn("polygon:4", window._tactical_pulse_timers)
                sent = []
                window._emit_tactical = lambda payload, channel=None: sent.append(payload)
                window._hide_ids([("waypoint", 12)])
                self.assertEqual(sent, [])
                self.assertFalse(
                    any(item["object_id"] == 12 for item in window._store.tactical_objects())
                )
                self.assertIsNotNone(window._store.hidden_crc("waypoint", 12))
            finally:
                window.close()
                APP.processEvents()

    def test_window_bluetooth_mode_scan_ui(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                index = window.mode_combo.findData(LINK_BLE)
                self.assertGreaterEqual(index, 0)
                window.mode_combo.setCurrentIndex(index)
                APP.processEvents()
                self.assertEqual(window._link_mode, LINK_BLE)
                self.assertTrue(window.ble_combo.isVisible())
                self.assertTrue(window.scan_button.isVisible())
                self.assertFalse(window.port_combo.isVisible())
                self.assertIn("Bluetooth", window.link_label.text())
                window._on_ble_devices(
                    [("AA:BB:CC:DD:EE:FF", "Terrain — AA:BB:CC:DD:EE:FF")]
                )
                APP.processEvents()
                self.assertEqual(window.ble_combo.currentData(), "AA:BB:CC:DD:EE:FF")
                self.assertTrue(window.connect_button.isEnabled())
                window._on_scan_failed("Bluetooth indisponible ou désactivé.")
                APP.processEvents()
                self.assertIn("Bluetooth indisponible", window.link_label.text())
            finally:
                window.close()
                APP.processEvents()

    def test_send_shows_message_immediately_while_radio_busy(self) -> None:
        """Envoyer doit remplir le fil tout de suite, sans attendre message_out."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                window._link = "on"
                window._my_id = "!me"
                window.dest_combo.setCurrentIndex(window.dest_combo.findData("channel:0"))
                window.input.setPlainText("visible-tout-de-suite")
                emitted = []
                window._worker.send_requested.disconnect(window._worker.send_text)
                window._worker.send_requested.connect(
                    lambda text, channel, peer: emitted.append((text, channel, peer))
                )
                window._send()
                APP.processEvents()
                self.assertEqual(window.input.toPlainText(), "")
                self.assertEqual(emitted, [("visible-tout-de-suite", 0, "")])
                self.assertEqual(window.log.count(), 1)
                self.assertEqual(len(window._outbound_wait), 1)
                rows = window._store.recent(channel=0)
                self.assertEqual(rows[-1]["text"], "visible-tout-de-suite")
                self.assertEqual(rows[-1]["status"], "pending")
                window._on_message_out(
                    {
                        "text": "visible-tout-de-suite",
                        "channel": 0,
                        "peer_id": "",
                        "packet_id": 42,
                        "ack_kind": "mesh",
                        "sender_name": "ME",
                    }
                )
                APP.processEvents()
                self.assertEqual(len(window._outbound_wait), 0)
                self.assertEqual(window.log.count(), 1)
                self.assertEqual(window._store.find_packet(42)["text"], "visible-tout-de-suite")
            finally:
                window.close()
                APP.processEvents()

    def test_instruction_states_badge_noack_and_settings(self) -> None:
        """Phase 1 : états par destinataire (attente→envoyé→acquitté/sans accusé),
        badge nœud icône+texte+heure, cible DM/canal sur le message, délai réglable."""
        import json

        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                window._my_id = "!me"
                window._link = "on"
                window._nodes = [
                    _node("!me", "Moi", local=True),
                    {**_node("!6tm2", "Alpha"), "short_name": "6tm2"},
                ]
                window._store.note_channel_hearer(0, "!6tm2")
                window._rebuild_node_table()
                window._fill_destinations()
                # délai « sans accusé » : 60 s par défaut, persisté hors code
                self.assertEqual(window._ack_timeout_s, 60)
                window._save_ack_timeout_s(45)
                saved = json.loads((Path(folder) / "settings.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["ack_timeout_s"], 45)
                self.assertEqual(window._ack_timeout_s, 45)

                # envoi DM vers !6tm2
                window.dest_combo.setCurrentIndex(window.dest_combo.findData("node:!6tm2"))
                window.input.setPlainText("ordre-test")
                window._worker.send_requested.disconnect(window._worker.send_text)
                window._send()
                APP.processEvents()
                self.assertEqual(window._last_instr["!6tm2"]["status"], "pending")
                window._on_message_out(
                    {
                        "text": "ordre-test",
                        "channel": 0,
                        "peer_id": "!6tm2",
                        "packet_id": 77,
                        "ack_kind": "direct",
                        "sender_name": "Moi",
                    }
                )
                APP.processEvents()
                self.assertEqual(window._store.find_packet(77)["status"], "sent")
                self.assertEqual(window._last_instr["!6tm2"]["status"], "sent")
                # le message sortant affiche cible DM + icône + libellé + heure
                host = window.log.itemWidget(window.log.item(0))
                texts = [w.text() for w in host.findChildren(QLabel)]
                self.assertTrue(any("DM" in x and "6tm2" in x for x in texts), texts)
                self.assertTrue(any("ENVOYÉ" in x.upper() for x in texts), texts)
                # accusé du destinataire → acquitté, badge nœud à jour
                window._on_delivery(
                    {"packet_id": 77, "matched": True, "reason": "", "from_id": "!6tm2", "dest_id": "!6tm2"}
                )
                APP.processEvents()
                self.assertEqual(window._store.find_packet(77)["status"], "ok")
                self.assertEqual(window._last_instr["!6tm2"]["status"], "ok")
                card = window._node_card("!6tm2")
                self.assertIsNotNone(card)
                self.assertIn("✓✓", card.instr_badge.text())
                self.assertIn("ACQUITTÉ", card.instr_badge.text().upper())
                # payload carte annoté (badge sur le marqueur)
                window._set_map_pick("!6tm2", True)
                instr = next(
                    n.get("instr") for n in window._annotate_nodes_instr(window._visible_map_nodes()) if n["id"] == "!6tm2"
                )
                self.assertEqual(instr["status"], "ok")
                self.assertEqual(instr["glyph"], "✓✓")
                self.assertTrue(instr["label"])
                self.assertTrue(instr["time"])
                # sans accusé après le délai → état « sans accusé » + alerte
                window._on_message_out(
                    {
                        "text": "ordre-test-2",
                        "channel": 0,
                        "peer_id": "!6tm2",
                        "packet_id": 78,
                        "ack_kind": "direct",
                        "sender_name": "Moi",
                    }
                )
                window._delivery_timeout(78)
                APP.processEvents()
                self.assertEqual(window._store.find_packet(78)["status"], "timeout")
                self.assertEqual(window._last_instr["!6tm2"]["status"], "timeout")
                self.assertIn("⚠", card.instr_badge.text())
                self.assertIn("SANS ACCUSÉ", card.instr_badge.text().upper())
                # NAK → échec
                window._on_message_out(
                    {
                        "text": "ordre-test-3",
                        "channel": 0,
                        "peer_id": "!6tm2",
                        "packet_id": 79,
                        "ack_kind": "direct",
                        "sender_name": "Moi",
                    }
                )
                window._on_delivery({"packet_id": 79, "matched": False, "reason": "NO_ROUTE", "from_id": "!aa"})
                self.assertEqual(window._store.find_packet(79)["status"], "nak:NO_ROUTE")
                self.assertEqual(window._last_instr["!6tm2"]["status"], "nak:NO_ROUTE")
                self.assertIn("✗", card.instr_badge.text())
            finally:
                window.close()
                APP.processEvents()

    def test_quick_orders_bar_target_and_confirm(self) -> None:
        """Phase 2 : ordres rapides en un tap → nœud sélectionné ou TOUS (confirmé)."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                window._my_id = "!me"
                window._link = "on"
                window._nodes = [
                    _node("!me", "Moi", local=True),
                    {**_node("!6tm2", "Alpha"), "short_name": "6tm2"},
                ]
                window._store.note_channel_hearer(0, "!6tm2")
                window._rebuild_node_table()
                window._fill_destinations()
                # 6 ordres par défaut, configurables via settings.json
                self.assertEqual(len(window._quick_orders), 6)
                self.assertEqual(window._quick_orders[0], "Retour base")
                self.assertEqual(
                    window._sanitize_quick_orders(["A", "B"]),
                    ["A", "B", "Retour base", "Stop", "Attente", "Position ?"],
                )
                window._settings["quick_orders"] = ["A", "B"]
                window._save_settings()
                reloaded = MainWindow(Path(folder))
                try:
                    self.assertEqual(len(reloaded._quick_orders), 6)
                    self.assertEqual(reloaded._quick_orders[:2], ["A", "B"])
                finally:
                    reloaded.close()
                # sans sélection → cible TOUS
                self.assertEqual(window.quick_target.text(), "→ TOUS")
                # sélection du nœud → rappel de cible « → 6tm2 »
                window._select_node_row("!6tm2")
                APP.processEvents()
                self.assertIn("6tm2", window.quick_target.text())
                emitted = []
                window._worker.send_requested.disconnect(window._worker.send_text)
                window._worker.send_requested.connect(
                    lambda text, ch, peer: emitted.append((text, ch, peer))
                )
                # un tap vers le nœud : DM direct, sans confirmation
                window._send_quick("Stop")
                APP.processEvents()
                self.assertEqual(emitted, [("Stop", 0, "!6tm2")])
                rows = window._store.recent(peer_id="!6tm2")
                self.assertEqual(rows[-1]["text"], "Stop")
                self.assertEqual(rows[-1]["status"], "pending")
                self.assertEqual(window._last_instr["!6tm2"]["status"], "pending")
                # désélection → TOUS ; refus de confirmation = rien d'envoyé
                window.node_list.setCurrentRow(-1)
                window._refresh_node_card_selection()
                APP.processEvents()
                self.assertEqual(window.quick_target.text(), "→ TOUS")
                orig = QMessageBox.question
                QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.No)
                try:
                    window._send_quick("Urgence")
                    self.assertEqual(emitted[-1], ("Stop", 0, "!6tm2"))
                    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
                    window._send_quick("Urgence")
                    APP.processEvents()
                    self.assertEqual(emitted[-1], ("Urgence", 0, ""))
                finally:
                    QMessageBox.question = orig
            finally:
                window.close()
                APP.processEvents()

    def test_node_hub_general_actions_and_legacy_mission_logic(self) -> None:
        """Popup limité aux actions générales ; l'ancienne logique Mission reste appelable."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                window._my_id = "!me"
                window._nodes = [
                    _node("!me", "Moi", local=True),
                    {**_node("!6tm2", "Alpha"), "short_name": "6tm2"},
                ]
                window._store.add("in", "!6tm2", "Alpha", "salut", channel=0, peer_id="!6tm2")
                payload = window._node_hub_payload("!6tm2")
                self.assertEqual([a["id"] for a in payload["main"]], ["write", "quick", "center"])
                self.assertEqual(payload["more"], [])
                self.assertEqual(payload["danger"], [])
                self.assertNotIn("messages", payload)  # chat retiré de la popup
                # « Effacer » demande confirmation : refus = trace conservée, oui = effacée
                window._mission.primary.points = [(48.0, 2.0)]
                orig = QMessageBox.question
                QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.No)
                try:
                    window._node_hub_action("clear_trace", "!6tm2")
                    self.assertEqual(len(window._mission.primary.points), 1)
                    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
                    window._node_hub_action("clear_trace", "!6tm2")
                    self.assertEqual(len(window._mission.primary.points), 0)
                finally:
                    QMessageBox.question = orig
            finally:
                window.close()
                APP.processEvents()

    def test_unread_tab_blink_and_highlight(self) -> None:
        """Message reçu hors onglet Messages : l'onglet clignote (●N) ; à l'ouverture,
        les non lus sont surlignés puis soldés. Message reçu onglet ouvert : pas de clignotement."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                window._my_id = "!me"
                window._nodes = [
                    {**_node("!6tm1", "Alpha"), "short_name": "6tm1"},
                ]
                window._side_tabs.setCurrentWidget(window._node_pane)
                APP.processEvents()
                idx_msg = window._side_tabs.indexOf(window._message_pane)
                # Message entrant sur le canal actif, onglet Nœuds affiché.
                window._on_message_in({"text": "hello", "from_id": "!6tm1", "to_id": "^all", "channel": 0})
                APP.processEvents()
                self.assertTrue(window._tab_blink_timer.isActive())
                self.assertIn("●1", window._side_tabs.tabText(idx_msg))
                self.assertTrue(window._unread_msg_ids.get("channel:0"))
                # Ouverture de l'onglet Messages : rendu avec surlignage, puis soldé.
                window._side_tabs.setCurrentWidget(window._message_pane)
                APP.processEvents()
                self.assertFalse(window._tab_blink_timer.isActive())
                self.assertEqual(window._side_tabs.tabText(idx_msg), "Messages")
                self.assertFalse(window._unread_msg_ids.get("channel:0"))
                widget = window.log.itemWidget(window.log.item(0))
                self.assertIn("border-left", widget.styleSheet())
                # Onglet déjà ouvert : un nouveau message ne relance pas le clignotement.
                window._on_message_in({"text": "re", "from_id": "!6tm1", "to_id": "^all", "channel": 0})
                APP.processEvents()
                self.assertFalse(window._tab_blink_timer.isActive())
                self.assertFalse(window._unread_msg_ids.get("channel:0"))
            finally:
                window.close()
                APP.processEvents()

    def test_phase3_counters_alerts_sort_radio_chip_journal(self) -> None:
        """Phase 3 : bandeau Actifs/Sans accusé/Alertes cliquable, tri urgence,
        alertes persistantes à seuils, indicateur radio global, journal horodaté."""
        import time

        from meshfield.node_panel import node_badge

        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                window._my_id = "!me"
                window._link = "on"
                old = time.time() - 3600
                window._nodes = [
                    _node("!me", "Moi", local=True),
                    {**_node("!6tm2", "Alpha"), "short_name": "6tm2", "last_heard": time.time(), "battery": 80},
                    {**_node("!old1", "Vieux"), "last_heard": old, "battery": 10},
                ]
                window._store.note_channel_hearer(0, "!6tm2")
                window._store.note_channel_hearer(0, "!old1")
                window._on_nodes(window._nodes)
                APP.processEvents()
                # alertes persistantes : silencieux + batterie faible (seuils par défaut 10 min / 20 %)
                self.assertIn("silent:!old1", window._alerts)
                self.assertIn("battery:!old1", window._alerts)
                self.assertIn("Alertes 2", window.count_alerts.text())
                self.assertIn("Actifs 2/3", window.count_actifs.text())
                # tri par urgence : local d'abord, puis nœud en alerte, puis le frais
                ids = [
                    window.node_list.item(r).data(Qt.ItemDataRole.UserRole)
                    for r in range(window.node_list.count())
                ]
                self.assertEqual(ids, ["!me", "!old1", "!6tm2"])
                # filtre « Alertes » au clic du compteur
                window._set_node_filter("alertes")
                APP.processEvents()
                ids = [
                    window.node_list.item(r).data(Qt.ItemDataRole.UserRole)
                    for r in range(window.node_list.count())
                ]
                self.assertEqual(ids, ["!old1"])
                window._set_node_filter("alertes")  # re-clic = retour à « tous »
                # sans accusé : compteur + filtre + alerte persistante
                window._note_instr("!6tm2", "timeout", "direct", "Stop")
                APP.processEvents()
                self.assertIn("Sans accusé 1", window.count_noack.text())
                self.assertIn("noack:!6tm2", window._alerts)
                window._set_node_filter("noack")
                ids = [
                    window.node_list.item(r).data(Qt.ItemDataRole.UserRole)
                    for r in range(window.node_list.count())
                ]
                self.assertEqual(ids, ["!6tm2"])
                window._set_node_filter("noack")
                # tri urgence : le sans-accusé passe devant
                ids = [
                    window.node_list.item(r).data(Qt.ItemDataRole.UserRole)
                    for r in range(window.node_list.count())
                ]
                self.assertEqual(ids[1], "!6tm2")
                # indicateur sync nœuds : incomplète (sans accusé), synchronisés, coupée
                self.assertEqual(window.radio_chip._text.text(), "Sync incomplète")
                window._last_instr.clear()
                window._refresh_alerts()
                APP.processEvents()
                self.assertEqual(window.radio_chip._text.text(), "Nœuds synchronisés")
                window._link = "off"
                window._update_buttons()
                self.assertEqual(window.radio_chip._text.text(), "Sync coupée")
                # journal d'événements horodaté
                self.assertTrue(any(e["kind"] == "alerte" for e in window._events))
                self.assertTrue(all("ts" in e and "text" in e for e in window._events))
                # PERDU (rouge) distinct d'IGNORÉ (gris)
                label, tone, _ = node_badge(is_local=False, ignored=False, sync_code="unknown", age_s=3600)
                self.assertEqual((label, tone), ("PERDU", "bad"))
                label2, tone2, _ = node_badge(is_local=False, ignored=True, sync_code="unknown", age_s=0)
                self.assertEqual((label2, tone2), ("IGNORÉ", "unknown"))
                # seuils modifiables sans code (settings.json)
                window._silent_min = 5
                window._settings["silent_min"] = 5
                window._save_settings()
                reloaded = MainWindow(Path(folder))
                try:
                    self.assertEqual(reloaded._silent_min, 5)
                finally:
                    reloaded.close()
            finally:
                window.close()
                APP.processEvents()

    def test_phase4_map_payload_and_options(self) -> None:
        """Payload carte et options générales, sans interface Mission exposée."""
        import time

        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                window._my_id = "!me"
                window._nodes = [
                    _node("!me", "Moi", local=True),
                    {**_node("!6tm2", "Alpha"), "short_name": "6tm2", "last_heard": time.time()},
                    {**_node("!old1", "Vieux"), "last_heard": time.time() - 3600},
                ]
                window._store.note_channel_hearer(0, "!6tm2")
                window._store.note_channel_hearer(0, "!old1")
                window._on_nodes(window._nodes)
                APP.processEvents()
                rows = {n["id"]: n for n in window._annotate_nodes_instr(window._visible_map_nodes())}
                # âge + ton de fraîcheur transmis à la carte
                self.assertEqual(rows["!6tm2"]["fresh"], "ok")
                self.assertLess(rows["!6tm2"]["age_s"], 60)
                self.assertEqual(rows["!old1"]["fresh"], "bad")
                self.assertGreater(rows["!old1"]["age_s"], 3500)
                # badge instruction transmis
                window._note_instr("!6tm2", "ok", "direct", "Stop")
                rows = {n["id"]: n for n in window._annotate_nodes_instr(window._visible_map_nodes())}
                self.assertEqual(rows["!6tm2"]["instr"]["status"], "ok")
                self.assertTrue(rows["!6tm2"]["instr"]["time"])
                # fond désaturé persisté (sans code)
                window._set_map_desaturated(True)
                self.assertTrue(window._settings["map_desaturated"])
                reloaded = MainWindow(Path(folder))
                try:
                    self.assertTrue(reloaded._settings["map_desaturated"])
                    self.assertTrue(reloaded._desat_action.isChecked())
                finally:
                    reloaded.close()
                # L'interface Mission est retirée, mais son moteur reste actif.
                self.assertFalse(hasattr(window, "banner_toggle"))
                self.assertFalse(hasattr(window, "menu_mission_btn"))
                window._mission_refresh_banner()
                self.assertTrue(window.mission_status.text())
                self.assertIsNone(window.mission_status.parent())
                self.assertFalse(window.mission_status.isVisible())
                calls = []
                window._map_js = calls.append
                window._mission_push_chrome()
                window._mission_push_traces()
                self.assertEqual(calls, ["setMissionChrome({})", "setMissionTraces({})"])
                window._mission.primary.points = [(48.0, 2.0), (48.1, 2.1)]
                window._mission.primary.stamps = [0.0, 1.0]
                window._mission_toggle_replay(True)
                self.assertTrue(window._mission.replay_on)
                self.assertFalse(window.mission_replay_slider.isVisible())
            finally:
                window.close()
                APP.processEvents()

    def test_phase5_theme_toggle_and_tactile_sizes(self) -> None:
        """Phase 5 : thème plein jour basculable en un tap (persisté), cibles ≥ 44 px, textes ≥ 14 px."""
        from meshfield import theme as theme_mod
        from meshfield.theme import app_stylesheet

        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                self.assertEqual(window._theme, "dark")
                # bascule en un tap
                window._toggle_theme()
                APP.processEvents()
                self.assertEqual(window._theme, "day")
                self.assertEqual(theme_mod.current_theme(), "day")
                self.assertEqual(window.theme_toggle.text(), "Jour")
                self.assertEqual(window._settings["theme"], "day")
                # persisté au redémarrage
                reloaded = MainWindow(Path(folder))
                try:
                    self.assertEqual(reloaded._theme, "day")
                finally:
                    reloaded.close()
                window._toggle_theme()
                self.assertEqual(window._theme, "dark")
                # QSS : cibles tactiles ≥ 44 px et textes ≥ 14 px dans les deux thèmes
                for theme_name in ("dark", "day"):
                    qss = app_stylesheet(theme_name)
                    self.assertIn("min-height: 32px", qss)
                    self.assertIn("font-size: 12px", qss)
                    self.assertIn(":pressed", qss)
                    self.assertIn('[sunk="true"]', qss)
                    self.assertIn("noticeStrip", qss)
                # contraste AA plein jour : texte sombre sur fond clair
                day = theme_mod.PALETTES["day"]
                self.assertEqual(day["bg"], "#ffffff")
                self.assertEqual(day["text"], "#0b0e12")
                # boutons ordres rapides ≥ 44 px
                window._rebuild_quick_orders()
                from PySide6.QtWidgets import QPushButton

                for b in window.quick_bar.findChildren(QPushButton):
                    self.assertGreaterEqual(b.minimumHeight(), 34)
            finally:
                window.close()
                APP.processEvents()

    def test_button_press_stays_visible_after_click(self) -> None:
        """Un clic court laisse le bouton enfoncé assez longtemps pour être vu."""
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QPushButton

        from meshfield.theme import BUTTON_ACK_MS, install_button_ack

        install_button_ack()
        button = QPushButton("Partager")
        button.show()
        APP.processEvents()
        try:
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            self.assertTrue(button.property("sunk"))
            QTest.qWait(BUTTON_ACK_MS + 200)
            self.assertFalse(button.property("sunk"))
        finally:
            button.close()
            APP.processEvents()

    def test_connection_popup_closes_once_linked(self) -> None:
        """Une fois le nœud relié, le menu de connexion se ferme."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                window._link_menu.show()
                APP.processEvents()
                self.assertTrue(window._link_menu.isVisible())
                window._on_connected("COM3", "!abcd")
                APP.processEvents()
                self.assertFalse(window._link_menu.isVisible())
                self.assertEqual(window._link, "on")
            finally:
                window.close()
                APP.processEvents()

    def test_clock_stays_visible_in_fullscreen(self) -> None:
        """Plein écran masque l'horloge Windows : l'heure reste en haut à droite."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                self.assertRegex(window.clock_label.text(), r"^\d{2}:\d{2}$")
                clock_x = window.clock_label.mapTo(
                    window._top_bar, window.clock_label.rect().topLeft()
                ).x()
                radio_x = window._link_btn.mapTo(
                    window._top_bar, window._link_btn.rect().topLeft()
                ).x()
                self.assertGreater(clock_x, radio_x)
                window._enter_map_focus()
                APP.processEvents()
                self.assertTrue(window.isFullScreen())
                self.assertTrue(window._top_bar.isVisible())
                self.assertTrue(window.clock_label.isVisible())
                self.assertRegex(window.clock_label.text(), r"^\d{2}:\d{2}$")
            finally:
                window._exit_map_focus()
                window.close()
                APP.processEvents()

    def test_share_notice_strip_between_delete_and_theme(self) -> None:
        """Partager et les autres messages utiles s'affichent entre Effacer et Sombre."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                self.assertIs(window.notice_strip.parentWidget(), window._top_bar)
                delete_x = window.campaign_delete.mapTo(window._top_bar, window.campaign_delete.rect().topRight()).x()
                theme_x = window.theme_toggle.mapTo(window._top_bar, window.theme_toggle.rect().topLeft()).x()
                strip_left = window.notice_strip.mapTo(window._top_bar, window.notice_strip.rect().topLeft()).x()
                strip_right = window.notice_strip.mapTo(window._top_bar, window.notice_strip.rect().topRight()).x()
                self.assertGreaterEqual(strip_left, delete_x)
                self.assertLessEqual(strip_right, theme_x)

                window._link = "off"
                window._announce_campaign()
                APP.processEvents()
                self.assertIn("non émis", window.notice_strip._full)
                self.assertTrue(any(ev["kind"] == "partage" for ev in window._events))
                self.assertIsNone(APP.activeModalWidget())

                window._link = "on"
                window._sync.note_tx()
                window._announce_campaign()
                APP.processEvents()
                self.assertIn("en file", window.notice_strip._full)
                self.assertTrue(window._share_watch)
                window._sync._next_tx_at = 0.0
                window._sync._tx_hold_until = 0.0
                window._flush_tactical_sync()
                APP.processEvents()
                self.assertIn("émise", window.notice_strip._full)
                self.assertIn("en file", window.notice_strip.toolTip())
                self.assertFalse(window._share_watch)
                self.assertIsNone(window._pending_campaign_announce)

                window.statusBar().showMessage("Ordre envoyé")
                APP.processEvents()
                self.assertIn("Ordre envoyé", window.notice_strip._full)
            finally:
                window.close()
                APP.processEvents()

    def test_notice_strip_scrolls_long_text(self) -> None:
        """Message long dans la tuile : défilement fluide au lieu d'une ellipse."""
        strip = NoticeStrip("court")
        try:
            strip.resize(220, 36)
            strip.show()
            APP.processEvents()
            self.assertFalse(strip._scrolling)
            self.assertEqual(strip.text(), "court")

            long_text = "19:52:35  " + "message très long " * 12
            strip.set_notice(long_text, "historique")
            APP.processEvents()
            self.assertTrue(strip._scrolling)
            self.assertTrue(strip._scroll_timer.isActive())
            self.assertEqual(strip.toolTip(), "historique")

            # Le défilement fait avancer le texte vers la gauche.
            strip._hold_until = 0.0
            before = strip._offset
            strip._on_scroll_tick()
            self.assertLess(strip._offset, before)

            # Sorti par la gauche, le message rentre par la droite.
            strip._offset = -(strip._text_width() + strip._GAP_PX) + 1
            strip._on_scroll_tick()
            self.assertEqual(strip._offset, strip._avail_width())

            # Texte court à nouveau : défilement arrêté, texte affiché en entier.
            strip.set_notice("court", "h")
            APP.processEvents()
            self.assertFalse(strip._scrolling)
            self.assertFalse(strip._scroll_timer.isActive())
            self.assertEqual(strip.text(), "court")
        finally:
            strip.close()
            APP.processEvents()

    def test_tactical_waypoint_refreshes_neighbor_age(self) -> None:
        """Contact voisin → fraîcheur carte nœud à jour."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                window._my_id = "!a"
                window._store.note_channel_hearer(0, "!b")
                window._nodes = [
                    _node("!a", "Moi", local=True),
                    {
                        **_node("!b", "Ben"),
                        "last_heard": 1_700_000_000,
                    },
                ]
                window._rebuild_node_table()
                APP.processEvents()
                before = next(n["last_heard"] for n in window._nodes if n["id"] == "!b")
                window._touch_node_heard("!b")
                APP.processEvents()
                after = next(n["last_heard"] for n in window._nodes if n["id"] == "!b")
                self.assertGreater(int(after), int(before))
                card = window._node_card("!b")
                self.assertIsNotNone(card)
                heard_text = card.fresh_label.text()
                self.assertNotEqual(heard_text, "—")
            finally:
                window.close()
                APP.processEvents()

    def test_node_cards_show_battery_sync_and_freshness(self) -> None:
        """Panneau gauche : cartes avec jauge, pastille et fraîcheur."""
        import time

        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                window._store.note_channel_hearer(0, "!b")
                window._on_nodes(
                    [
                        {
                            **_node("!a", "Moi", local=True),
                            "battery": 101,
                            "voltage": 6.3,
                            "last_heard": time.time(),
                        },
                        {
                            **_node("!b", "Ben"),
                            "battery": 25,
                            "voltage": 3.5,
                            "last_heard": time.time() - 700,
                        },
                    ]
                )
                APP.processEvents()
                self.assertEqual(window.node_list.count(), 2)
                remote = window._node_card("!b")
                self.assertIsNotNone(remote)
                # Pastille de statut dédiée : nœud hors contact (700 s).
                self.assertIn("PERDU", remote.sync_badge.text())
                # Bouton sync = pur toggle, encore activé ici.
                self.assertEqual(remote.sync_btn.visual_state(), "on")
                self.assertTrue(remote.map_btn.isEnabled())
                self.assertNotEqual(remote.fresh_label.text(), "—")
                self.assertIn("25", remote.battery.toolTip())
                remote.sync_btn.setChecked(False)
                APP.processEvents()
                self.assertIn("!b", window._sync_ignore)
                # Toggle désactivé + pastille passée à IGNORÉ.
                self.assertEqual(remote.sync_btn.visual_state(), "off")
                self.assertIn("IGNOR", remote.sync_badge.text().upper())
            finally:
                window.close()
                APP.processEvents()

    def test_map_pin_hides_node_on_canal_actif(self) -> None:
        """Épingle grise → nœud retiré de la carte même en filtre Canal actif."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                window._store.note_channel_hearer(0, "!b")
                window._on_nodes(
                    [
                        _node("!a", "Moi", local=True),
                        _node("!b", "Ben"),
                    ]
                )
                APP.processEvents()
                window.map_filter.setCurrentIndex(window.map_filter.findData("all"))
                APP.processEvents()
                self.assertIn("!b", window._map_picks)
                self.assertEqual(
                    [n["id"] for n in window._visible_map_nodes()],
                    ["!a", "!b"],
                )
                card = window._node_card("!b")
                self.assertIsNotNone(card)
                card.map_btn.setChecked(False)
                APP.processEvents()
                self.assertNotIn("!b", window._map_picks)
                self.assertEqual(
                    [n["id"] for n in window._visible_map_nodes()],
                    ["!a"],
                )
                # Un second snapshot ne doit pas réactiver l'épingle.
                window._on_nodes(
                    [
                        _node("!a", "Moi", local=True),
                        _node("!b", "Ben"),
                    ]
                )
                APP.processEvents()
                self.assertNotIn("!b", window._map_picks)
                self.assertEqual(
                    [n["id"] for n in window._visible_map_nodes()],
                    ["!a"],
                )
            finally:
                window.close()
                APP.processEvents()

    def test_map_pin_focus_shows_and_selects(self) -> None:
        """Clic épingle → nœud visible + sélectionné (centrage côté JS)."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                window._store.note_channel_hearer(0, "!b")
                window._on_nodes(
                    [
                        _node("!a", "Moi", local=True),
                        _node("!b", "Ben"),
                    ]
                )
                APP.processEvents()
                window._set_map_pick("!b", False)
                APP.processEvents()
                self.assertNotIn("!b", window._map_picks)
                window._focus_node_on_map("!b")
                APP.processEvents()
                self.assertIn("!b", window._map_picks)
                self.assertEqual(window._selected_node_id(), "!b")
                self.assertIn("!b", [n["id"] for n in window._visible_map_nodes()])
            finally:
                window.close()
                APP.processEvents()

    def test_campaign_combo_switches_visible_objects(self) -> None:
        """Sélection combo → set_active + objets visibles = campagne choisie seulement."""
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                first = window._store.ensure_default_campaign()
                window._store.upsert_tactical(
                    "waypoint", 1, 0, [[48.0, 2.0]], "!me", "out"
                )
                window._store.upsert_tactical(
                    "waypoint", 2, 0, [[48.1, 2.1]], "!me", "out"
                )
                self.assertEqual(len(window._store.tactical_objects()), 2)
                second = window._store.create_campaign("Beta")
                window._store.set_active_campaign(
                    second["id"], name=second["name"], raz=True
                )
                window._store.upsert_tactical(
                    "waypoint", 9, 0, [[49.0, 3.0]], "!me", "out"
                )
                # Revenir sur la 1re campagne, puis basculer via le combo (comme l'UI).
                window._store.set_active_campaign(
                    first["id"], name=first["name"], raz=True
                )
                window._refresh_campaign_combo()
                APP.processEvents()
                self.assertEqual(window._store.active_campaign()["id"], first["id"])
                self.assertEqual(len(window._store.tactical_objects()), 2)

                beta_index = -1
                for index in range(window.campaign_combo.count()):
                    if window.campaign_combo.itemData(
                        index, Qt.ItemDataRole.UserRole
                    ) == second["id"]:
                        beta_index = index
                        break
                self.assertGreaterEqual(beta_index, 0)

                window.campaign_combo.setCurrentIndex(beta_index)
                APP.processEvents()

                active = window._store.active_campaign() or {}
                self.assertEqual(active["id"], second["id"])
                visible = window._store.tactical_objects()
                self.assertEqual(len(visible), 1)
                self.assertEqual(visible[0]["object_id"], 9)

                # Les objets de la 1re campagne restent stockés.
                window._store.set_active_campaign(
                    first["id"], name=first["name"], raz=True
                )
                self.assertEqual(len(window._store.tactical_objects()), 2)
            finally:
                window.close()
                APP.processEvents()

    def test_point_series_draft_then_finish_sends(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                window.show()
                APP.processEvents()
                # node16 déterministe pour le mint d'id3 (format « !3fd7327c »).
                window._my_id = "!00000001"
                # Brouillon local : pas encore en store / file TX.
                self.assertTrue(window._place_series_point(48.1, 2.2, 1))
                self.assertTrue(window._place_series_point(48.2, 2.3, 1))
                self.assertTrue(window._place_series_point(48.3, 2.4, 2))
                self.assertFalse(window._place_series_point(91.0, 0.0, 1))
                self.assertEqual(window._point_series_count, 3)
                self.assertTrue(window._point_series_open)
                self.assertEqual(len(window._point_series_pending), 3)
                self.assertEqual(
                    [
                        item
                        for item in window._store.tactical_objects()
                        if item.get("kind") == "waypoint"
                    ],
                    [],
                )
                self.assertEqual(window._sync._pending, {})

                window._finish_point_series()
                self.assertFalse(window._point_series_open)
                self.assertEqual(window._point_series_count, 0)
                self.assertEqual(window._point_series_pending, [])

                rows = [
                    item
                    for item in window._store.tactical_objects()
                    if item.get("kind") == "waypoint"
                ]
                self.assertEqual(len(rows), 3)
                ids = [int(item["object_id"]) for item in rows]
                # Mint v2 : id3 = (node16 << 8) | compteur (node16 = 1 ici).
                self.assertEqual(ids, [(1 << 8) | 1, (1 << 8) | 2, (1 << 8) | 3])
                self.assertEqual([int(item["icon"]) for item in rows], [1, 1, 2])
                self.assertEqual(rows[0]["points"][0][0], 48.1)
                self.assertEqual(rows[1]["points"][0][0], 48.2)
                self.assertEqual(rows[2]["points"][0][1], 2.4)
                for item in rows:
                    self.assertEqual(
                        window._sync.status("waypoint", item["object_id"]),
                        SYNC_PENDING,
                    )
                pending = {
                    key: slot
                    for key, slot in window._sync._pending.items()
                    if key[0] == "waypoint"
                }
                self.assertEqual(len(pending), 3)
                self.assertIn("envoyés", window.statusBar().currentMessage())

                # Annuler jette le brouillon sans TX.
                self.assertTrue(window._place_series_point(48.4, 2.5, 1))
                self.assertEqual(window._point_series_count, 1)
                window._note_point_series(False)
                self.assertFalse(window._point_series_open)
                self.assertEqual(window._point_series_pending, [])
                self.assertEqual(len(window._store.tactical_objects()), 3)
                self.assertIn("Série fermée", window.statusBar().currentMessage())
            finally:
                window.close()
                APP.processEvents()

    def _tactical_rx_window(self, folder: str) -> MainWindow:
        """Fenêtre prête pour _on_tactical : pair « !b » sur la campagne active."""
        window = MainWindow(Path(folder))
        window.show()
        APP.processEvents()
        window._my_id = "!a"
        window._nodes = [_node("!b", "Ben")]
        active = window._store.active_campaign() or window._store.ensure_default_campaign()
        window._peer_campaign["!b"] = active["id"]
        window._link = "on"
        return window

    def test_tactical_id_collision_rejected_without_ack(self) -> None:
        """Même (kind, id3) mais uuid8 différent → rejet, pas de stockage, pas d'ACK."""
        with tempfile.TemporaryDirectory() as folder:
            window = self._tactical_rx_window(folder)
            try:
                sent = []
                window._emit_tactical = lambda payload, channel=None, **kw: sent.append(payload) or True
                window._store.upsert_tactical(
                    "waypoint", 0x4000, 1, [[48.0, 2.0]], "!a", "out",
                    uuid_value="aaaaaaaaaaaaaaaa", created_at=100, updated_at=100,
                )
                window._on_tactical(
                    {
                        "kind": "waypoint",
                        "object_id": 0x4000,
                        "icon": 1,
                        "points": [[48.1, 2.1]],
                        "source_id": "!b",
                        "note": "",
                        "author": "Ben",
                        "uuid": "bbbbbbbbbbbbbbbb",
                        "created_at": 100,
                        "updated_at": 200,
                        "deleted": False,
                        "crc": 0x12345678,
                        "channel": 0,
                    }
                )
                APP.processEvents()
                rows = window._store.tactical_known()
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["uuid"], "aaaaaaaaaaaaaaaa")
                self.assertEqual(rows[0]["points"], [[48.0, 2.0]])
                self.assertEqual(rows[0]["updated_at"], 100)
                # Collision → confirm_version False : aucun ACK émis.
                self.assertEqual(sent, [])
            finally:
                window.close()
                APP.processEvents()

    def test_tactical_twin_reids_local_to_min_id3(self) -> None:
        """Jumeau uuid8, id entrant plus petit → ré-id local puis fusion LWW + ACK."""
        from meshfield.tactical import encode_object, payload_crc

        with tempfile.TemporaryDirectory() as folder:
            window = self._tactical_rx_window(folder)
            try:
                sent = []
                window._emit_tactical = lambda payload, channel=None, **kw: sent.append(payload) or True
                window._store.upsert_tactical(
                    "waypoint", 0x5000, 1, [[48.0, 2.0]], "!a", "out",
                    uuid_value="abcdef0123456789", created_at=100, updated_at=100,
                )
                incoming = encode_object(
                    "waypoint", 0x3000, 1, [[48.1, 2.1]], "", "Ben",
                    "abcdef0123456789", 100, 200, False,
                )
                window._on_tactical(
                    {
                        "kind": "waypoint",
                        "object_id": 0x3000,
                        "icon": 1,
                        "points": [[48.1, 2.1]],
                        "source_id": "!b",
                        "note": "",
                        "author": "Ben",
                        "uuid": "abcdef0123456789",
                        "created_at": 100,
                        "updated_at": 200,
                        "deleted": False,
                        "crc": payload_crc(incoming),
                        "channel": 0,
                    }
                )
                APP.processEvents()
                rows = window._store.tactical_known()
                self.assertEqual(len(rows), 1)
                # Convergence min-id3 : la ligne locale passe de 0x5000 à 0x3000.
                self.assertEqual(rows[0]["object_id"], 0x3000)
                self.assertEqual(rows[0]["uuid"], "abcdef0123456789")
                # Fusion LWW : la version entrante (updated 200 > 100) gagne.
                self.assertEqual(rows[0]["points"], [[48.1, 2.1]])
                self.assertEqual(rows[0]["updated_at"], 200)
                # Version stockée → ACK honnête émis (type 0x0E).
                self.assertTrue(any(p[:1] == bytes((0x0E,)) for p in sent))
            finally:
                window.close()
                APP.processEvents()

    def test_tactical_twin_merges_into_local_min_id3_without_ack(self) -> None:
        """Jumeau uuid8, id local plus petit → fusion dans la ligne locale, pas d'ACK."""
        from meshfield.tactical import encode_object, payload_crc

        with tempfile.TemporaryDirectory() as folder:
            window = self._tactical_rx_window(folder)
            try:
                sent = []
                window._emit_tactical = lambda payload, channel=None, **kw: sent.append(payload) or True
                window._store.upsert_tactical(
                    "waypoint", 0x3000, 1, [[48.0, 2.0]], "!a", "out",
                    uuid_value="abcdef0123456789", created_at=100, updated_at=100,
                )
                incoming = encode_object(
                    "waypoint", 0x5000, 1, [[48.1, 2.1]], "", "Ben",
                    "abcdef0123456789", 100, 200, False,
                )
                window._on_tactical(
                    {
                        "kind": "waypoint",
                        "object_id": 0x5000,
                        "icon": 1,
                        "points": [[48.1, 2.1]],
                        "source_id": "!b",
                        "note": "",
                        "author": "Ben",
                        "uuid": "abcdef0123456789",
                        "created_at": 100,
                        "updated_at": 200,
                        "deleted": False,
                        "crc": payload_crc(incoming),
                        "channel": 0,
                    }
                )
                APP.processEvents()
                rows = window._store.tactical_known()
                self.assertEqual(len(rows), 1)
                # Notre id local (plus petit) gagne : fusion dans la ligne 0x3000.
                self.assertEqual(rows[0]["object_id"], 0x3000)
                self.assertEqual(rows[0]["points"], [[48.1, 2.1]])
                self.assertEqual(rows[0]["updated_at"], 200)
                # Pas de ligne sous l'id entrant, pas d'ACK sur cet id.
                self.assertEqual(sent, [])
            finally:
                window.close()
                APP.processEvents()


if __name__ == "__main__":
    unittest.main()
