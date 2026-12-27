# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fenêtre principale : radio USB, nœuds, carte hors ligne, messages."""

from __future__ import annotations

import json
import random
import threading
import time
import uuid
import zlib
from collections import deque
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDate, QEvent, QEventLoop, QLocale, QObject, QRect, QSize, QThread, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QCloseEvent, QColor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QInputDialog,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressDialog,
    QButtonGroup,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QSlider,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from meshfield import __version__
from meshfield.ports import (
    FrameDispatcher,
    SyncAckPort,
    TileStoresPort,
    WindowTelemetryPort,
)
from meshfield.applog import (
    get_logger,
    log_file,
    open_log_folder,
    setup_logging,
    summarize_tactical,
    tail_log,
)
from meshfield.help_cards import GROUP_LABELS, cards_by_group, tip_for
from meshfield.i18n import (
    MESH_ALIGN_ALIGNED,
    MESH_ALIGN_IDLE,
    MESH_ALIGN_UNKNOWN,
    MESH_ALIGN_WAITING,
    SYNC_DISPLAYED,
    SYNC_RECEIVED,
    SYNC_UNCONFIRMED,
    campaign_label,
    event_kind_label,
    remembered_sync,
    kind_label as i18n_kind_label,
    sync_label,
    t,
    tactical_error_label,
    set_active_locales,
)
from meshfield.map_layers import (
    TERRARIUM_ID,
    active_cache_key,
    attribution_key,
    basemap_cache_kind,
    basemap_ids,
    basemap_spec,
    displayed_basemap,
    label_key,
    prefetch_targets,
)
from meshfield.mission import (
    RALLY_ICON,
    collect_mission_points,
    evaluate_geo_alerts,
    expand_bounds,
    format_distance_m,
    haversine_m,
)
from meshfield.map_webview import WEBVIEW2_BOOTSTRAP_URL
from meshfield.ui_layout import NoticeStrip, build_layout  # noqa: F401 (ré-export)
from meshfield.ui_layout import (
    build_alert_widgets,
    build_composer_widgets,
    build_link_widgets,
    build_map_node_widgets,
    build_mission_widgets,
    connect_signals,
)
from meshfield.map_bridge import MapBridge, PreloadBridge  # noqa: F401 — MapBridge ré-exporté
from meshfield.dialogs import PreloadDialog
from meshfield.widgets import MAX_MSG_BYTES, DestComboBox, MessageInput  # noqa: F401 — ré-exports tests
from meshfield.node_panel import (
    NodeCard,
    _SVG_BATTERY,
    _SVG_PLUG,
    _SVG_RADIO,
    _SVG_REFRESH_CW,
    _SVG_SATELLITE,
    _SVG_SATELLITE_OFF,
    battery_tone,
    freshness_tone,
    heard_age_s,
    tone_color,
)
from meshfield.paths import assets_dir, data_dir
from meshfield.pmtiles_local import LocalArchiveError
from meshfield.theme import (
    ACCENT,
    BG,
    OK,
    app_stylesheet,
    install_button_ack,
    palette,
    set_theme,
)


def _archive_message(exc: Exception) -> str:
    if isinstance(exc, LocalArchiveError):
        return t(exc.key)
    return str(exc)
from meshfield.radio import (
    DELIVERY_FAIL,
    DELIVERY_HEARD,
    DELIVERY_NAK,
    DELIVERY_OK,
    DELIVERY_PENDING,
    DELIVERY_RELAYED,
    DELIVERY_SENT,
    DELIVERY_TIMEOUT,
    LINK_BLE,
    LINK_SERIAL,
    RadioWorker,
    _delivery_base_status,
    delivery_glyph,
    delivery_label,
    delivery_tone,
    active_channel_index,
    filter_channel_peers,
    filter_map_nodes,
    list_serial_ports,
    node_on_channel,
    peer_for_packet,
)
from meshfield.store import MessageStore
from meshfield.sync_state import TacticalState
from meshfield.tile_context import TileRuntime
from meshfield.object_map_filter import (
    is_visible as object_map_visible,
    object_key as object_map_key,
    position_summary as object_position_summary,
    short_label as object_short_label,
    visible_objects as filter_map_objects,
)
from meshfield.tactical import (
    MAX_RECORD_POINTS,
    NODE_STATUS_EVERY_S,
    TRUTH_ALIGNED,
    TRUTH_DIVERGED,
    TRUTH_FOREIGN_OFFER_SUPPRESS_S,
    TRUTH_MISMATCH_COOLDOWN_S,
    TRUTH_PUSH_JITTER_S,
    TacticalError,
    FetchSession,
    JoinCatchup,
    PeerSyncBook,
    TacticalSync,
    encode_campaign,
    encode_inventory,
    encode_node_status,
    encode_object,
    encode_stored,
    encode_sync_req,
    encode_truth_digest,
    inspect_payload,
    inventory_items,
    living_fingerprints,
    new_uuid,
    node_status_signature,
    payload_crc,
    recovery_notice,
    truth_digest_from_objects,
    truth_divergence_action,
)
from meshfield.tiles import (
    ABSOLUTE_MAX_BYTES,
    DEFAULT_MAX_BYTES,
    MAX_PRELOAD_TILES,
    OVERLAY_PROVIDER,
    TERRARIUM_PROVIDER,
    LocalTileServer,
    TileStore,
    clamp_max_bytes,
    count_tiles,
    describe_preload,
    download_tiles,
    enforce_shared_lru,
    format_bytes,
    iter_tiles,
    placeholder_png,
)


TONE_COLOR = {
    "green": OK,
    "red": "#ef4444",
    "amber": ACCENT,
}


def apply_theme_palette(pal: dict) -> None:
    """Réassigne les couleurs dépendantes du thème (bascule sombre ↔ plein jour)."""
    global TONE_COLOR
    TONE_COLOR = {"green": pal["ok"], "red": pal["danger"], "amber": pal["accent"]}

log = get_logger("ui")
PICKED_BG = QColor("#145c32")
NODE_BG = QColor(BG)
META_MAP_PICK_INIT = "map_pick_initialized"

# Ordres rapides par défaut (6 à 8 gros boutons, modifiables dans Outils → Réglages).
DEFAULT_QUICK_ORDERS = [
    "Retour base",
    "Stop",
    "Attente",
    "Position ?",
    "Rassembler ici",
    "Urgence",
]


def format_message(row: dict) -> str:
    moment = datetime.fromtimestamp(row["ts"]).strftime("%H:%M")
    who = row.get("sender_name") or row.get("sender_id") or "?"
    return t("format_message_line", moment=moment, who=who, text=row['text'])


def _kind_label(kind: str) -> tuple[str, str]:
    word = i18n_kind_label(kind)
    if kind == "polygon":
        return word, t("kind_received_f")
    if kind == "route":
        return word, t("kind_received_m")
    return word, t("kind_received_m")


def _dash(value, suffix: str = "") -> str:
    if value is None:
        return "—"
    return f"{value}{suffix}"


class PreloadBridge(QObject):
    """Relaye le fil de téléchargement vers le fil de la fenêtre."""

    progress = Signal(int, int)
    finished = Signal(bool, str)


# Plafond de replanifications d'un push truth (anti famine dans un mesh saturé).
MAX_TRUTH_PUSH_RETRIES = 8


class MainWindow(QMainWindow):
    def __init__(self, data_path: Path | None = None) -> None:
        super().__init__()
        install_button_ack()
        self.setWindowTitle(t("window_title", version=__version__))
        self.resize(1100, 640)
        self._data_path = Path(data_path) if data_path else data_dir()
        self._data_path.mkdir(parents=True, exist_ok=True)
        self._store = MessageStore(self._data_path / "messages.sqlite")
        # État cartes/tuiles regroupé dans TileRuntime (tile_context.py) ;
        # les accès self._x sont délégués par propriétés (setters inclus).
        self._tile_rt = TileRuntime()
        self._tile_max_bytes = self._load_tile_max_bytes()
        self._tile_stores = {
            "ign-plan": TileStore(
                self._data_path / "tiles.mbtiles",
                provider="ign-plan",
                max_bytes=ABSOLUTE_MAX_BYTES,
            ),
            "ign-ortho": TileStore(
                self._data_path / "tiles-satellite.mbtiles",
                provider="ign-ortho",
                max_bytes=ABSOLUTE_MAX_BYTES,
            ),
            "eox-cloudless": TileStore(
                self._data_path / "tiles-eox.mbtiles",
                provider="eox-cloudless",
                max_bytes=ABSOLUTE_MAX_BYTES,
            ),
            TERRARIUM_PROVIDER: TileStore(
                self._data_path / "tiles-terrarium.mbtiles",
                provider=TERRARIUM_PROVIDER,
                max_bytes=ABSOLUTE_MAX_BYTES,
            ),
        }
        self._bind_tile_budget()
        self._overlays: list[dict] = []
        self._overlay_stores: dict[str, TileStore] = {}
        self._load_overlays()
        self._basemap = "ign-plan"
        self._view_lat = 46.6
        self._view_lon = 2.4
        self._shown_basemap = "ign-plan"
        self._tiles = self._tile_stores[self._basemap]
        self._server = LocalTileServer(
            self._tiles,
            assets_dir(),
            placeholder_png(),
        )
        self._server.overlay_stores = self._overlay_stores
        self._server.dem_store = self._tile_stores[TERRARIUM_PROVIDER]
        self._hillshade_visible = False
        self._hillshade_opacity = 50
        self._load_hillshade()
        self._alive = True
        self._nodes: list[dict] = []
        self._channels = [
            {"index": 0, "name": t("label_main_channel"), "role": "PRIMARY", "private": False}
        ]
        self._dest_signature = None
        self._dest_bases: dict[str, str] = {}
        self._unread: dict[str, int] = {}
        self._unread_note: dict[str, tuple[str, str, str]] = {}
        # Id des messages entrants non encore présentés dans l'onglet Messages (surlignage).
        self._unread_msg_ids: dict[str, set[int]] = {}
        self._tab_blink_on = False
        self._tab_blink_timer = QTimer(self)
        self._tab_blink_timer.setInterval(550)
        self._tab_blink_timer.timeout.connect(self._on_tab_blink)
        # État de synchro tactique regroupé dans TacticalState (sync_state.py) ;
        # les accès self._x (méthodes métier, tests) sont délégués par propriétés.
        self._state = TacticalState()
        self._object_hidden_keys: set[str] = set()
        self._object_hidden_kinds: set[str] = set()
        self._objects_table: QTableWidget | None = None
        self._fetch_label: QLabel | None = None
        self._work_channel = 0
        self._pending_sync_req: tuple[int, int] | None = None
        self._truth_push_retries = 0
        self._pending_inventory_mismatch = False
        self._primary_signature = None
        self._channels_signature = None
        self._objects_dialog: QDialog | None = None
        self._settings = self._load_settings()
        # Thème « sombre » par défaut, « plein jour » basculable en un tap (persisté).
        self._theme = set_theme(str(self._settings.get("theme", "dark")))
        self._ack_timeout_s = int(self._settings.get("ack_timeout_s", 60))
        self._quick_orders = self._sanitize_quick_orders(self._settings.get("quick_orders"))
        self._silent_min = int(self._settings.get("silent_min", 10))
        self._battery_pct = int(self._settings.get("battery_pct", 20))
        # Journal d'événements horodaté + alertes persistantes (phase 3).
        self._events: list[dict] = []
        self._notices: list[tuple[float, str]] = []
        self._alerts: dict[str, dict] = {}
        self._node_filter_mode = "all"  # all | actifs | noack | alertes
        self._my_id = ""
        self._link = "off"
        self._link_mute = False
        self._link_port = ""
        self._preloading = False
        self._cancel_preload = threading.Event()
        self._preload_thread: threading.Thread | None = None
        self._progress: QProgressDialog | None = None
        self._map_ready = False
        self._point_series_open = False
        self._point_series_count = 0
        self._point_series_pending: list[tuple[float, float, int]] = []
        self._pending_fit = False
        self._map_picks = self._store.map_picks()
        self._sync_ignore = self._store.sync_ignore()

        build_link_widgets(self)

        build_mission_widgets(self)


        build_map_node_widgets(self)

        build_composer_widgets(self)

        build_alert_widgets(self)


        self._build_layout()
        self._apply_style()
        self.setStatusBar(QStatusBar())
        self.statusBar().messageChanged.connect(self._on_status_message)
        self.statusBar().showMessage(t("status_bar_init"))
        self.mission_status.hide()
        # Rebranche après layout : les boutons Campagne sont alors dans l’arbre Qt.
        self._wire_campaign_controls()

        connect_signals(self)


        self._thread = QThread()
        self._worker = RadioWorker()
        self._worker.moveToThread(self._thread)
        self._thread.start()
        self._worker.connect_requested.connect(self._worker.open_link)
        self._worker.disconnect_requested.connect(self._worker.close_port)
        self._worker.scan_requested.connect(self._worker.scan_ble)
        self._worker.send_requested.connect(self._worker.send_text)
        self._worker.tactical_send_requested.connect(self._worker.send_tactical)
        self._worker.shutdown_requested.connect(self._worker.shutdown)
        self._worker.connected.connect(self._on_connected)
        self._worker.disconnected.connect(self._on_disconnected)
        self._worker.error.connect(self._on_radio_error)
        self._worker.scan_started.connect(self._on_scan_started)
        self._worker.devices_found.connect(self._on_ble_devices)
        self._worker.scan_failed.connect(self._on_scan_failed)
        self._worker.nodes_changed.connect(self._on_nodes)
        self._worker.channels_changed.connect(self._on_channels)
        self._worker.local_changed.connect(self._on_local)
        self._worker.message_in.connect(self._on_message_in)
        self._worker.tactical_in.connect(self._on_tactical)
        self._worker.tactical_sync.connect(self._on_tactical_sync)
        self._sync = TacticalSync()
        self._telemetry = WindowTelemetryPort(
            self._encode_self_node_status_or_none,
            self._apply_node_status,
        )
        self._acks = SyncAckPort(self._sync, self._ack_rest)
        self._tiles_port = TileStoresPort(
            self._tile_stores,
            get_max=lambda: int(self._tile_max_bytes),
            set_max=self._port_set_tile_max_bytes,
            clear=self._port_clear_tile_stores,
            extras=lambda: self._overlay_stores.values(),
        )
        self._frames = FrameDispatcher()
        self._bind_frame_handlers()
        self._sync_labels: tuple = ()
        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(5_000)
        self._sync_timer.timeout.connect(self._flush_tactical_sync)
        self._sync_timer.start()
        self._heard_timer = QTimer(self)
        self._heard_timer.setInterval(15_000)
        self._heard_timer.timeout.connect(self._refresh_heard_columns)
        self._heard_timer.start()
        self._worker.message_out.connect(self._on_message_out)
        self._worker.delivery.connect(self._on_delivery)
        self._worker.send_failed.connect(self._on_send_failed)
        self._worker.link_mute.connect(self._on_link_mute)

        self.refresh_ports()
        self._fill_ble_devices([])
        self._apply_link_mode_widgets()
        self._fill_map_filter()
        self._fill_destinations()
        self._load_history()
        self._update_buttons()
        self.view.set_url(self._server.map_url)


    # --- Délégation d'état vers TacticalState (sync_state.py) ---
    # Les accès self._x existants sont préservés : chaque propriété lit/écrit
    # l'attribut correspondant de self._state (mutations et réassignations incluses).

    @property
    def _alert_key(self) -> str:
        return self._state.alert_key

    @_alert_key.setter
    def _alert_key(self, value: str) -> None:
        self._state.alert_key = value


    @property
    def _pulse_hold(self) -> dict[str, set[str]]:
        return self._state.pulse_hold

    @_pulse_hold.setter
    def _pulse_hold(self, value: dict[str, set[str]]) -> None:
        self._state.pulse_hold = value


    @property
    def _pulse_timers(self) -> dict[str, QTimer]:
        return self._state.pulse_timers

    @_pulse_timers.setter
    def _pulse_timers(self, value: dict[str, QTimer]) -> None:
        self._state.pulse_timers = value


    @property
    def _tactical_alert_key(self) -> str:
        return self._state.tactical_alert_key

    @_tactical_alert_key.setter
    def _tactical_alert_key(self, value: str) -> None:
        self._state.tactical_alert_key = value


    @property
    def _tactical_pulse_timers(self) -> dict[str, QTimer]:
        return self._state.tactical_pulse_timers

    @_tactical_pulse_timers.setter
    def _tactical_pulse_timers(self, value: dict[str, QTimer]) -> None:
        self._state.tactical_pulse_timers = value


    @property
    def _fetch(self) -> FetchSession | None:
        return self._state.fetch

    @_fetch.setter
    def _fetch(self, value: FetchSession | None) -> None:
        self._state.fetch = value


    @property
    def _fetch_line(self) -> str:
        return self._state.fetch_line

    @_fetch_line.setter
    def _fetch_line(self, value: str) -> None:
        self._state.fetch_line = value


    @property
    def _peers(self) -> PeerSyncBook:
        return self._state.peers

    @_peers.setter
    def _peers(self, value: PeerSyncBook) -> None:
        self._state.peers = value


    @property
    def _join(self) -> JoinCatchup:
        return self._state.join

    @_join.setter
    def _join(self, value: JoinCatchup) -> None:
        self._state.join = value


    @property
    def _join_payload(self) -> bytes | None:
        return self._state.join_payload

    @_join_payload.setter
    def _join_payload(self, value: bytes | None) -> None:
        self._state.join_payload = value


    @property
    def _peer_campaign(self) -> dict[str, str]:
        return self._state.peer_campaign

    @_peer_campaign.setter
    def _peer_campaign(self, value: dict[str, str]) -> None:
        self._state.peer_campaign = value


    @property
    def _undo_batch(self) -> list[dict] | None:
        return self._state.undo_batch

    @_undo_batch.setter
    def _undo_batch(self, value: list[dict] | None) -> None:
        self._state.undo_batch = value


    @property
    def _ack_timers(self) -> dict[int, QTimer]:
        return self._state.ack_timers

    @_ack_timers.setter
    def _ack_timers(self, value: dict[int, QTimer]) -> None:
        self._state.ack_timers = value


    @property
    def _outbound_wait(self) -> deque[int]:
        return self._state.outbound_wait

    @_outbound_wait.setter
    def _outbound_wait(self, value: deque[int]) -> None:
        self._state.outbound_wait = value


    @property
    def _last_instr(self) -> dict[str, dict]:
        return self._state.last_instr

    @_last_instr.setter
    def _last_instr(self, value: dict[str, dict]) -> None:
        self._state.last_instr = value


    @property
    def _inventory_rest(self) -> list[bytes]:
        return self._state.inventory_rest

    @_inventory_rest.setter
    def _inventory_rest(self, value: list[bytes]) -> None:
        self._state.inventory_rest = value


    @property
    def _ack_rest(self) -> list[tuple[bytes, int]]:
        return self._state.ack_rest

    @_ack_rest.setter
    def _ack_rest(self, value: list[tuple[bytes, int]]) -> None:
        self._state.ack_rest = value


    @property
    def _pending_truth_pull(self) -> bool:
        return self._state.pending_truth_pull

    @_pending_truth_pull.setter
    def _pending_truth_pull(self, value: bool) -> None:
        self._state.pending_truth_pull = value


    @property
    def _pending_offer(self) -> tuple[bytes, int, str] | None:
        return self._state.pending_offer

    @_pending_offer.setter
    def _pending_offer(self, value: tuple[bytes, int, str] | None) -> None:
        self._state.pending_offer = value


    @property
    def _pending_campaign_announce(self) -> bytes | None:
        return self._state.pending_campaign_announce

    @_pending_campaign_announce.setter
    def _pending_campaign_announce(self, value: bytes | None) -> None:
        self._state.pending_campaign_announce = value


    @property
    def _share_watch(self) -> bool:
        return self._state.share_watch

    @_share_watch.setter
    def _share_watch(self, value: bool) -> None:
        self._state.share_watch = value


    @property
    def _pending_inventory_after_announce(self) -> bool:
        return self._state.pending_inventory_after_announce

    @_pending_inventory_after_announce.setter
    def _pending_inventory_after_announce(self, value: bool) -> None:
        self._state.pending_inventory_after_announce = value


    @property
    def _truth_mismatch_at(self) -> dict[str, float]:
        return self._state.truth_mismatch_at

    @_truth_mismatch_at.setter
    def _truth_mismatch_at(self, value: dict[str, float]) -> None:
        self._state.truth_mismatch_at = value


    @property
    def _foreign_offer_until(self) -> float:
        return self._state.foreign_offer_until

    @_foreign_offer_until.setter
    def _foreign_offer_until(self, value: float) -> None:
        self._state.foreign_offer_until = value


    @property
    def _peer_telemetry(self) -> dict[str, dict]:
        return self._state.peer_telemetry

    @_peer_telemetry.setter
    def _peer_telemetry(self, value: dict[str, dict]) -> None:
        self._state.peer_telemetry = value


    @property
    def _next_node_status_at(self) -> float:
        return self._state.next_node_status_at

    @_next_node_status_at.setter
    def _next_node_status_at(self, value: float) -> None:
        self._state.next_node_status_at = value


    @property
    def _last_node_status_sig(self) -> str:
        return self._state.last_node_status_sig

    @_last_node_status_sig.setter
    def _last_node_status_sig(self, value: str) -> None:
        self._state.last_node_status_sig = value


    @property
    def _recent_out(self) -> list[tuple[str, float]]:
        return self._state.recent_out

    @_recent_out.setter
    def _recent_out(self, value: list[tuple[str, float]]) -> None:
        self._state.recent_out = value


    @property
    def _sync(self) -> TacticalSync | None:
        return self._state.sync

    @_sync.setter
    def _sync(self, value: TacticalSync | None) -> None:
        self._state.sync = value


    # --- Délégation d'état cartes vers TileRuntime (tile_context.py) ---

    @property
    def _tile_max_bytes(self) -> int:
        return self._tile_rt.tile_max_bytes

    @_tile_max_bytes.setter
    def _tile_max_bytes(self, value: int) -> None:
        self._tile_rt.tile_max_bytes = value


    @property
    def _tile_stores(self) -> dict[str, TileStore]:
        return self._tile_rt.tile_stores

    @_tile_stores.setter
    def _tile_stores(self, value: dict[str, TileStore]) -> None:
        self._tile_rt.tile_stores = value


    @property
    def _overlays(self) -> list[dict]:
        return self._tile_rt.overlays

    @_overlays.setter
    def _overlays(self, value: list[dict]) -> None:
        self._tile_rt.overlays = value


    @property
    def _overlay_stores(self) -> dict[str, TileStore]:
        return self._tile_rt.overlay_stores

    @_overlay_stores.setter
    def _overlay_stores(self, value: dict[str, TileStore]) -> None:
        self._tile_rt.overlay_stores = value


    @property
    def _basemap(self) -> str:
        return self._tile_rt.basemap

    @_basemap.setter
    def _basemap(self, value: str) -> None:
        self._tile_rt.basemap = value


    @property
    def _view_lat(self) -> float:
        return self._tile_rt.view_lat

    @_view_lat.setter
    def _view_lat(self, value: float) -> None:
        self._tile_rt.view_lat = value


    @property
    def _view_lon(self) -> float:
        return self._tile_rt.view_lon

    @_view_lon.setter
    def _view_lon(self, value: float) -> None:
        self._tile_rt.view_lon = value


    @property
    def _shown_basemap(self) -> str:
        return self._tile_rt.shown_basemap

    @_shown_basemap.setter
    def _shown_basemap(self, value: str) -> None:
        self._tile_rt.shown_basemap = value


    @property
    def _tiles(self) -> TileStore | None:
        return self._tile_rt.tiles

    @_tiles.setter
    def _tiles(self, value: TileStore | None) -> None:
        self._tile_rt.tiles = value


    @property
    def _server(self) -> LocalTileServer | None:
        return self._tile_rt.server

    @_server.setter
    def _server(self, value: LocalTileServer | None) -> None:
        self._tile_rt.server = value


    @property
    def _hillshade_visible(self) -> bool:
        return self._tile_rt.hillshade_visible

    @_hillshade_visible.setter
    def _hillshade_visible(self, value: bool) -> None:
        self._tile_rt.hillshade_visible = value


    @property
    def _hillshade_opacity(self) -> int:
        return self._tile_rt.hillshade_opacity

    @_hillshade_opacity.setter
    def _hillshade_opacity(self, value: int) -> None:
        self._tile_rt.hillshade_opacity = value


    @property
    def _preloading(self) -> bool:
        return self._tile_rt.preloading

    @_preloading.setter
    def _preloading(self, value: bool) -> None:
        self._tile_rt.preloading = value


    @property
    def _cancel_preload(self) -> threading.Event:
        return self._tile_rt.cancel_preload

    @_cancel_preload.setter
    def _cancel_preload(self, value: threading.Event) -> None:
        self._tile_rt.cancel_preload = value


    @property
    def _preload_thread(self) -> threading.Thread | None:
        return self._tile_rt.preload_thread

    @_preload_thread.setter
    def _preload_thread(self, value: threading.Thread | None) -> None:
        self._tile_rt.preload_thread = value

    def _build_layout(self) -> None:
        """Délègue la construction des widgets à [ui_layout.build_layout]."""
        build_layout(self)
    def _fit_side_splitter(self) -> None:
        """Assure largeur fixe du panneau + resync carte (nom historique)."""
        if self._side_panel.isVisible():
            self._side_panel.setFixedWidth(self._side_panel_width)
        self._on_map_layout_changed()

    def _toggle_side_panel(self, visible: bool) -> None:
        self._side_panel.setVisible(bool(visible))
        QTimer.singleShot(0, self._fit_side_splitter)

    def _on_side_tab_changed(self, index: int) -> None:
        self._on_map_layout_changed()
        # Onglet Messages : donner le focus au champ (WebView2 ne doit pas garder le clavier).
        if index == self._side_tabs.indexOf(self._message_pane):
            # Re-rendu AVANT de solder les non lus : les messages non lus
            # restent surlignés dans la liste (le surlignage disparaît au prochain rendu).
            self._load_history()
            self._clear_unread(self._current_key())
            QTimer.singleShot(0, self.input.setFocus)

    def _on_map_layout_changed(self, *_args) -> None:
        """Resync HWND WebView2 après onglet / panneau (évite trou noir)."""
        self.view.schedule_sync()

    def _on_webview_failed(self, detail: str) -> None:
        self.statusBar().showMessage(t("map_webview_status"))
        log.error("WebView2 (%s): %s", WEBVIEW2_BOOTSTRAP_URL, detail)

    def _apply_style(self) -> None:
        self.setStyleSheet(app_stylesheet(self._theme))

    def _toggle_theme(self) -> None:
        """Bascule sombre ↔ plein jour en un tap (persisté dans settings.json)."""
        self._theme = set_theme("day" if self._theme == "dark" else "dark")
        self._settings["theme"] = self._theme
        self._save_settings()
        apply_theme_palette(palette())
        import meshfield.node_panel as node_panel

        node_panel.apply_palette(palette())
        self._apply_style()
        self.theme_toggle.setText(t("theme_day") if self._theme == "day" else t("theme_dark"))
        self.theme_toggle.setToolTip(t("theme_toggle_tip"))
        # repeint les cartes nœuds et la liste des messages avec la nouvelle palette
        self._rebuild_node_table()
        self._load_history()
        self._refresh_counters()
        for w in self.findChildren(QWidget):
            w.style().unpolish(w)
            w.style().polish(w)
        log.info("Thème UI: %s", self._theme)

    def refresh_ports(self) -> None:
        current = self.port_combo.currentData()
        self.port_combo.clear()
        ports = list_serial_ports()
        if not ports:
            self.port_combo.addItem(t("status_no_com_port"), "")
        for device, label in ports:
            self.port_combo.addItem(label, device)
        if current:
            index = self.port_combo.findData(current)
            if index >= 0:
                self.port_combo.setCurrentIndex(index)
        self._update_buttons()

    def _fill_ble_devices(self, devices: list) -> None:
        current = self.ble_combo.currentData()
        self.ble_combo.clear()
        if not devices:
            self.ble_combo.addItem(t("status_no_ble_node"), "")
        for item in devices:
            if isinstance(item, (tuple, list)) and len(item) >= 2:
                address, label = str(item[0] or ""), str(item[1] or item[0] or "")
            else:
                continue
            if address:
                self.ble_combo.addItem(label or address, address)
        if current:
            index = self.ble_combo.findData(current)
            if index >= 0:
                self.ble_combo.setCurrentIndex(index)

    def _selected_port(self) -> str:
        return self.port_combo.currentData() or ""

    def _selected_ble(self) -> str:
        return self.ble_combo.currentData() or ""

    def _selected_endpoint(self) -> str:
        if self._link_mode == LINK_BLE:
            return self._selected_ble()
        return self._selected_port()

    def _apply_link_mode_widgets(self) -> None:
        ble = self._link_mode == LINK_BLE
        # Libellés Lien/Port/Nœud volontairement absents (tooltips sur les combos).
        self.port_label.hide()
        self.link_mode_label.hide()
        self.ble_label.hide()
        self.port_combo.setVisible(not ble)
        self.refresh_button.setVisible(not ble)
        self.ble_combo.setVisible(ble)
        self.scan_button.setVisible(ble)

    def _on_link_mode_changed(self, _index: int = 0) -> None:
        mode = self.mode_combo.currentData() or LINK_SERIAL
        if mode == self._link_mode:
            self._apply_link_mode_widgets()
            self._update_buttons()
            return
        if self._link in {"on", "connecting"}:
            # Un seul transport à la fois : déconnecter avant de changer de mode.
            self._link = "off"
            self._my_id = ""
            self._ble_scanning = False
            self.link_label.setText(t("status_radio_disconnected_link_change"))
            self.link_label.setStyleSheet("color: #f0b429; font-weight: 800;")
            self._clear_device()
            self._worker.disconnect_requested.emit()
        self._link_mode = mode
        self._apply_link_mode_widgets()
        if mode == LINK_BLE:
            self.link_label.setText(t("status_ble_scan_then_connect"))
            self.link_label.setStyleSheet("color: #f0b429; font-weight: 800;")
        elif self._link == "off":
            self.link_label.setText(t("status_radio_none"))
            self.link_label.setStyleSheet("")
        self._update_buttons()

    def _scan_ble(self) -> None:
        if self._link in {"on", "connecting"} or self._ble_scanning:
            return
        if self._link_mode != LINK_BLE:
            return
        self._worker.scan_requested.emit()

    def _on_scan_started(self) -> None:
        self._ble_scanning = True
        self.link_label.setText(t("status_ble_scan_duration"))
        self.link_label.setStyleSheet("color: #f0b429; font-weight: 800;")
        self._update_buttons()

    def _on_ble_devices(self, devices: list) -> None:
        self._ble_scanning = False
        self._fill_ble_devices(list(devices or []))
        if devices:
            self.link_label.setText(t("status_ble_found_count", count=len(devices)))
            self.link_label.setStyleSheet("color: #34d17a; font-weight: 800;")
        else:
            self.link_label.setText(t("status_ble_none_found"))
            self.link_label.setStyleSheet("color: #f0b429; font-weight: 800;")
        self._update_buttons()

    def _on_scan_failed(self, message: str) -> None:
        self._ble_scanning = False
        self.link_label.setText(message or t("status_ble_scan_failed"))
        self.link_label.setStyleSheet("color: #f0533d; font-weight: 800;")
        self._update_buttons()

    def _toggle_connection(self) -> None:
        if self._link == "connecting" or self._ble_scanning:
            return
        if self._link == "on":
            self._link = "off"
            self._my_id = ""
            self.link_label.setText(t("status_radio_disconnected"))
            self.link_label.setStyleSheet("color: #f0b429; font-weight: 800;")
            self._clear_device()
            self._update_buttons()
            self._worker.disconnect_requested.emit()
            return
        endpoint = self._selected_endpoint()
        mode = self._link_mode
        if not endpoint:
            if mode == LINK_BLE:
                self.link_label.setText(t("status_choose_ble_node"))
            else:
                self.link_label.setText(t("status_choose_com_port"))
            return
        self._link = "connecting"
        if mode == LINK_BLE:
            self.link_label.setText(t("status_connecting_ble", endpoint=endpoint))
        else:
            self.link_label.setText(t("status_connecting_serial", endpoint=endpoint))
        self.link_label.setStyleSheet("color: #f0b429; font-weight: 800;")
        self._update_buttons()
        self._worker.connect_requested.emit(mode, endpoint)

    def _on_connected(self, port: str, my_id: str) -> None:
        self._link = "on"
        self._link_mute = False
        self._link_port = port
        self._ble_scanning = False
        self._my_id = my_id or ""
        if self._my_id.startswith("!"):
            # Persiste le node16 local pour le mint d'id3 hors connexion.
            try:
                self._store.meta_set("last_node16", str(int(self._my_id[1:], 16) & 0xFFFF))
            except ValueError:
                pass
        # Ne pas wipe les hearers : remap par nom à l'arrivée de la table canaux.
        # Force une réconciliation même si la session UI avait déjà une signature.
        self._channels_signature = None
        self._sync.arm_inventory(15)
        self._emit_tactical(encode_sync_req(self._store.meta_int("last_sync")))
        active = self._store.ensure_default_campaign()
        # File si sync_req vient de consommer le quota.
        self._queue_campaign_announce(
            encode_campaign(active["id"], active["name"]),
            inventory_after=False,
        )
        # Inventaire tôt pour la pastille Envoyé du voisin (sans attendre 15 s).
        QTimer.singleShot(2_500, lambda: self._send_truth(reason="connect_truth"))
        self._next_node_status_at = time.monotonic() + NODE_STATUS_EVERY_S
        self._last_node_status_sig = ""
        self.link_label.setText(t("status_radio_connected", port=port))
        self.link_label.setStyleSheet("color: #34d17a; font-weight: 800;")
        self._update_buttons()
        # Le nœud est relié : le menu de connexion n'a plus à rester ouvert.
        self._link_menu.hide()

    def _on_disconnected(self, message: str) -> None:
        if self._link == "off":
            return
        self._link = "off"
        self._ble_scanning = False
        self._my_id = ""
        self._peers.clear()
        self._inventory_rest.clear()
        self._ack_rest.clear()
        self._truth_mismatch_at.clear()
        self._foreign_offer_until = 0.0
        self._pending_truth_pull = False
        self._pending_offer = None
        self._pending_sync_req = None
        self._pending_inventory_mismatch = False
        self._truth_push_retries = 0
        self._pending_campaign_announce = None
        self._pending_inventory_after_announce = False
        self._join.clear()
        self._join_payload = None
        self._peer_telemetry.clear()
        self._next_node_status_at = 0.0
        self._last_node_status_sig = ""
        self.link_label.setText(message)
        self.link_label.setStyleSheet("color: #f0b429; font-weight: 800;")
        self._clear_device()
        self._update_buttons()
        self._refresh_heard_columns()
        self._log_event("lien", t("status_radio_lost", message=message))

    @Slot(bool, float)
    def _on_link_mute(self, mute: bool, silence_s: float) -> None:
        """Worker watchdog: the node link is mute (or recovered).

        Makes the outage **visible**: status label, status bar and event
        journal. While the link is mute, tactical retries are suspended in
        `_flush_tactical_sync` (transmitting into the void achieves nothing
        and hammers the quota); the truth probe keeps polling the node to
        detect recovery.
        """
        if self._link != "on":
            self._link_mute = False
            return
        if mute == self._link_mute:
            return
        self._link_mute = mute
        if mute:
            text = t("status_link_mute", minutes=max(1, int(silence_s // 60)))
            self.link_label.setText(text)
            self.link_label.setStyleSheet("color: #f0533d; font-weight: 800;")
            self.statusBar().showMessage(text)
            self._log_event("lien", text)
        else:
            text = t("status_link_recovered")
            self.link_label.setText(t("status_radio_connected", port=self._link_port))
            self.link_label.setStyleSheet("color: #34d17a; font-weight: 800;")
            self.statusBar().showMessage(text)
            self._log_event("lien", text)
        self._update_buttons()

    def _on_radio_error(self, message: str) -> None:
        self._link = "off"
        self._ble_scanning = False
        self._my_id = ""
        self._peers.clear()
        self._inventory_rest.clear()
        self._ack_rest.clear()
        self._truth_mismatch_at.clear()
        self._foreign_offer_until = 0.0
        self._pending_truth_pull = False
        self._pending_offer = None
        self._pending_sync_req = None
        self._pending_inventory_mismatch = False
        self._truth_push_retries = 0
        self._pending_campaign_announce = None
        self._pending_inventory_after_announce = False
        self._join.clear()
        self._join_payload = None
        self._peer_telemetry.clear()
        self._next_node_status_at = 0.0
        self._last_node_status_sig = ""
        self.link_label.setText(message)
        self.link_label.setStyleSheet("color: #f0533d; font-weight: 800;")
        self._clear_device()
        self._update_buttons()
        self._refresh_heard_columns()

    def _clear_device(self) -> None:
        self._device_lines = []
        self.device_label.setText(t("status_device_waiting"))
        self.device_label.setToolTip("")
        self.device_label.hide()
        for chip in (
            self.device_chip_connection,
            self.device_chip_radio,
            self.device_chip_gps,
            self.device_chip_mesh,
        ):
            chip.clear_state()
        self.device_button.setEnabled(False)

    def _on_local(self, info: dict) -> None:
        lines = [str(line) for line in (info.get("lines") or []) if line]
        self._device_lines = lines
        summary = info.get("summary") or ""
        chrome = info.get("chrome") or {}
        groups = info.get("summary_groups") or {}
        short_name = str(chrome.get("short_name") or "").strip()
        battery = chrome.get("battery")
        gps_fix = bool(chrome.get("gps_fix"))
        has_chrome = bool(short_name or groups.get("connection") or groups.get("radio"))
        if has_chrome:
            self.device_label.hide()
            ident = short_name or "—"
            self.device_chip_connection.set_state(
                svg=_SVG_RADIO,
                color=OK,
                text=ident,
                tip=t("chrome_chip_id_tip"),
                tone="ok",
            )
            usb = isinstance(battery, int) and battery > 100
            power_tone = battery_tone(battery if isinstance(battery, int) else None)
            power_text = t("battery_usb") if usb else (
                f"{int(battery)}%" if isinstance(battery, int) else "—"
            )
            self.device_chip_radio.set_state(
                svg=_SVG_PLUG if usb else _SVG_BATTERY,
                color=tone_color(power_tone),
                text=power_text,
                tip=t("chrome_chip_power_tip"),
                tone=power_tone if power_tone != "unknown" else "",
            )
            gps_tone = "ok" if gps_fix else "bad"
            self.device_chip_gps.set_state(
                svg=_SVG_SATELLITE if gps_fix else _SVG_SATELLITE_OFF,
                color=tone_color(gps_tone),
                text="",
                tip=t("chrome_chip_gps_ok_tip") if gps_fix else t("chrome_chip_gps_off_tip"),
                tone=gps_tone,
            )
            self._refresh_mesh_align_chip()
        else:
            self.device_label.setText(summary or t("status_device_waiting"))
            self.device_label.setToolTip("")
            self.device_label.hide()
            for chip in (
                self.device_chip_connection,
                self.device_chip_radio,
                self.device_chip_gps,
                self.device_chip_mesh,
            ):
                chip.clear_state()
        self.device_button.setEnabled(bool(lines))
        profile = self._sync.set_local_radio(info.get("region"), info.get("modem_preset"))
        log.info(
            "Profil radio local %s interval=%.1fs hold=%.0fs duty_limited=%s",
            profile.label,
            profile.min_tx_interval_s,
            profile.duty_hold_s,
            profile.duty_limited,
        )

    def _show_device(self) -> None:
        if not self._device_lines:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("dialog_device_title", version=__version__))
        dialog.resize(460, 380)
        text = QPlainTextEdit(t("dialog_device_app_line", version=__version__) + "\n\n" + "\n".join(self._device_lines))
        text.setReadOnly(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addWidget(text)
        layout.addWidget(buttons)
        dialog.exec()

    def _with_peer_telemetry(self, node: dict) -> dict:
        """Fusionne la télémétrie PRIVATE_APP (node_status) sur le snapshot radio."""
        node_id = str(node.get("id") or "")
        extra = self._peer_telemetry.get(node_id)
        if not extra:
            return node
        merged = dict(node)
        for key in (
            "latitude",
            "longitude",
            "altitude",
            "battery",
            "voltage",
            "sats_in_view",
            "fix_type",
        ):
            if extra.get(key) is not None:
                merged[key] = extra[key]
        return merged

    @staticmethod
    def _keep_fresher_last_heard(node: dict, old: dict) -> dict:
        """Keep the most recent ``last_heard`` between snapshot and UI state.

        The meshtastic lib only refreshes its node-DB ``lastHeard`` on text and
        NodeInfo packets — not on position/telemetry nor on tactical port 256
        RX — while ``_touch_node_heard``/``_apply_node_status`` stamp fresh
        epoch values here. A radio snapshot must never overwrite a fresher
        value with the stale DB one (project rule: never let an older standard
        source overwrite a newer proprietary one).
        """
        try:
            new_stamp = float(node.get("last_heard") or 0.0)
            old_stamp = float(old.get("last_heard") or 0.0)
        except (TypeError, ValueError):
            return node
        if old_stamp > new_stamp:
            return {**node, "last_heard": old.get("last_heard")}
        return node

    def _on_nodes(self, nodes: list) -> None:
        previous = {str(node.get("id") or ""): node for node in self._nodes}
        merged = []
        for node in nodes:
            item = self._with_peer_telemetry(node)
            old = previous.get(str(item.get("id") or ""))
            if old is not None:
                item = self._keep_fresher_last_heard(item, old)
            merged.append(item)
        self._nodes = merged
        # Aligné Android : ensemencer les hearers depuis NodeInfo.channel dès le snapshot
        # (pas seulement après RX texto / tactique / télémétrie).
        self._seed_channel_hearers_from_nodes(self._nodes)
        self._bootstrap_sole_private_from_tactical()
        self._seed_default_map_picks()
        visible = self._visible_list_nodes()
        total = len(self._nodes)
        shown = len(visible)
        self._set_nodes_title(shown, total)
        ids = [node["id"] for node in visible]
        if ids and ids == self._table_node_ids():
            for row, node in enumerate(visible):
                self._write_node_card(row, node)
        else:
            self._rebuild_node_table()
        self._push_nodes()
        self._fill_destinations()
        self._mission_ingest_positions()
        self._mission_refresh_banner()
        self._refresh_mesh_align_chip()
        self._refresh_alerts()

    def _private_channel_indexes(self) -> set[int]:
        found: set[int] = set()
        for item in self._channels:
            if str(item.get("role") or "") != "SECONDARY":
                continue
            if not item.get("private"):
                continue
            try:
                found.add(int(item.get("index") if item.get("index") is not None else 0))
            except (TypeError, ValueError):
                continue
        return found

    def _private_channel_members(self) -> set[str]:
        members: set[str] = set()
        for index in self._private_channel_indexes():
            members |= self._store.channel_members(index)
        return members

    def _bootstrap_sole_private_from_tactical(self) -> None:
        """Si un seul canal privé est vide : y rattacher les pairs tactiques déjà connus.

        Après un wipe / swap, NodeInfo place l'équipe sur le primary. Les
        ``source_id`` des objets reçus sont les vrais pairs de campagne — on
        les replace sur l'unique secondaire privé (ex. Phoebe).
        """
        privates = self._private_channel_indexes()
        if len(privates) != 1:
            return
        index = next(iter(privates))
        if self._store.channel_members(index):
            return
        primary = active_channel_index(self._channels)
        known_ids = {str(node.get("id") or "") for node in self._nodes}
        for obj in self._store.tactical_objects():
            if str(obj.get("direction") or "") != "in":
                continue
            source = str(obj.get("source_id") or "").strip()
            if not source or source == self._my_id:
                continue
            if known_ids and source not in known_ids:
                continue
            self._store.note_channel_hearer(index, source)
            if primary != index:
                self._store.drop_channel_hearer(primary, source)

    def _seed_channel_hearers_from_nodes(self, nodes: list) -> None:
        """Ensemencement NodeInfo : primary seulement.

        ``NodeInfo.channel`` secondaire est périmé après un swap d'index.
        Les privés se remplissent via TX décodés ; on n'y réinjecte pas le NodeDB.
        Les nœuds déjà sur un privé ne sont pas repoussés sur le primary.
        """
        primary = active_channel_index(self._channels)
        private_members = self._private_channel_members()
        for node in nodes:
            if node.get("is_local"):
                continue
            node_id = str(node.get("id") or "").strip()
            if not node_id or node_id == self._my_id:
                continue
            if node_id in private_members:
                continue
            channel = node.get("heard_channel")
            if channel is None:
                continue
            try:
                index = int(channel)
            except (TypeError, ValueError):
                index = 0
            if index != 0:
                continue
            self._store.note_channel_hearer(primary, node_id)

    def _table_node_ids(self) -> list[str]:
        found = []
        for row in range(self.node_list.count()):
            card = self._node_card_at(row)
            if card is None:
                return []
            found.append(card.node_id)
        return found

    def _node_card_at(self, row: int) -> NodeCard | None:
        item = self.node_list.item(row)
        if item is None:
            return None
        widget = self.node_list.itemWidget(item)
        return widget if isinstance(widget, NodeCard) else None

    def _node_card(self, node_id: str) -> NodeCard | None:
        for row in range(self.node_list.count()):
            card = self._node_card_at(row)
            if card is not None and card.node_id == node_id:
                return card
        return None

    def _set_nodes_title(self, shown: int, total: int) -> None:
        if shown == total:
            self.node_title.setText(t("nodes_title_all", total=total))
        else:
            self.node_title.setText(t("nodes_title_count", shown=shown, total=total))

    # ------------------------------ alertes & journal (phase 3) ------------------------------

    def _log_event(self, kind: str, text: str) -> None:
        """Journal d'événements horodaté (consultable via Outils → Journal événements…)."""
        self._events.append({"ts": time.time(), "kind": kind, "text": text})
        if len(self._events) > 500:
            del self._events[: len(self._events) - 500]
        self._push_notice(text)

    def _tick_clock(self) -> None:
        """Heure locale 24 h. Le texte ne change qu'à la minute (pas de clignotement)."""
        text = datetime.now().strftime("%H:%M")
        if self.clock_label.text() == text:
            return
        self.clock_label.setText(text)
        date = QLocale().toString(QDate.currentDate(), QLocale.FormatType.LongFormat)
        self.clock_label.setToolTip(f"{t('clock_tip')}\n{date}")
        self.clock_label.setAccessibleName(t("clock_name", time=text))

    def _on_status_message(self, text: str) -> None:
        """Tout showMessage (partage, envoi, alerte, quota…) alimente le bandeau."""
        self._push_notice(str(text or ""))

    def _push_notice(self, text: str) -> None:
        text = " ".join(str(text or "").split())
        if not text or not hasattr(self, "notice_strip"):
            return
        now = time.time()
        if self._notices and self._notices[-1][1] == text:
            self._notices[-1] = (now, text)
        else:
            self._notices.append((now, text))
            if len(self._notices) > 12:
                del self._notices[: len(self._notices) - 12]
        lines = [
            f"{datetime.fromtimestamp(ts).strftime('%H:%M:%S')}  {line}"
            for ts, line in reversed(self._notices)
        ]
        stamp = datetime.fromtimestamp(now).strftime("%H:%M:%S")
        self.notice_strip.set_notice(f"{stamp}  {text}", "\n".join(lines))

    def _show_events_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(t("events_title"))
        dialog.resize(560, 420)
        root = QVBoxLayout(dialog)
        lst = QListWidget(dialog)
        if not self._events:
            lst.addItem(t("events_empty"))
        for ev in reversed(self._events):
            moment = datetime.fromtimestamp(ev["ts"]).strftime("%H:%M:%S")
            lst.addItem(t("format_event_line", moment=moment, kind=event_kind_label(str(ev['kind'])), text=ev['text']))
        root.addWidget(lst, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        root.addWidget(buttons)
        dialog.exec()

    def _node_age_s(self, node: dict) -> float | None:
        lh = node.get("last_heard")
        if not lh:
            return None
        try:
            return max(0.0, time.time() - float(lh))
        except (TypeError, ValueError):
            return None

    def _node_noack(self, node: dict) -> bool:
        instr = self._last_instr.get(node.get("id") or "")
        if not instr:
            return False
        return _delivery_base_status(str(instr.get("status") or "")) in (
            DELIVERY_NAK,
            DELIVERY_FAIL,
            DELIVERY_TIMEOUT,
        )

    def _node_urgency(self, node: dict) -> int:
        """Score d'urgence pour le tri par défaut : 100 sans accusé/échec, 80 alerte, 60+ contact vieux."""
        nid = str(node.get("id") or "")
        if self._node_noack(node):
            return 100
        if any(key.endswith(":" + nid) for key in self._alerts):
            return 80
        age = self._node_age_s(node)
        if age is None or age >= 300:
            return 60
        if age >= 60:
            return 40
        return 10

    def _refresh_alerts(self) -> None:
        """Alertes persistantes : nœud silencieux, batterie faible, ordre non acquitté."""
        now = time.time()
        silent_s = self._silent_min * 60.0
        alerts: dict[str, dict] = {}
        for node in self._nodes:
            nid = str(node.get("id") or "")
            if not nid or node.get("is_local"):
                continue
            name = str(node.get("short_name") or node.get("long_name") or nid)
            age = self._node_age_s(node)
            if age is not None and age >= silent_s:
                minutes = int(age // 60)
                alerts[f"silent:{nid}"] = {
                    "kind": "silent",
                    "node": nid,
                    "text": t("alert_silent", node=name, age=f"{minutes} min"),
                }
            bat = node.get("battery")
            try:
                bat_i = int(bat) if bat is not None else None
            except (TypeError, ValueError):
                bat_i = None
            if bat_i is not None and bat_i <= 100 and bat_i < self._battery_pct:
                alerts[f"battery:{nid}"] = {
                    "kind": "battery",
                    "node": nid,
                    "text": t("alert_battery", node=name, pct=bat_i),
                }
            if self._node_noack(node):
                instr = self._last_instr.get(nid) or {}
                status = delivery_label(str(instr.get("status") or ""), "out", ack_kind=str(instr.get("ack_kind") or "mesh"))
                alerts[f"noack:{nid}"] = {
                    "kind": "noack",
                    "node": nid,
                    "text": t("alert_noack", node=name, status=status.lower()),
                }
        for key, entry in alerts.items():
            if key not in self._alerts:
                self._log_event("alerte", entry["text"])
        self._alerts = alerts
        self._refresh_counters()
        self._refresh_radio_chip()

    def _refresh_counters(self) -> None:
        """Bandeau : Actifs X/Y · Sans accusé N · Alertes M (cliquables = filtre liste)."""
        if not hasattr(self, "count_actifs"):
            return
        visible = self._visible_list_nodes()
        silent_s = self._silent_min * 60.0
        actifs = sum(
            1
            for n in visible
            if n.get("is_local") or (self._node_age_s(n) is not None and self._node_age_s(n) < silent_s)
        )
        noack = sum(1 for n in visible if self._node_noack(n))
        alerts = len(self._alerts)
        self.count_actifs.setText(t("count_actifs", x=actifs, y=len(visible)))
        self.count_noack.setText(t("count_noack", n=noack))
        self.count_alerts.setText(t("count_alerts", n=alerts))
        for chip, mode in (
            (self.count_actifs, "actifs"),
            (self.count_noack, "noack"),
            (self.count_alerts, "alertes"),
        ):
            chip.setProperty("active", self._node_filter_mode == mode)
            chip.style().unpolish(chip)
            chip.style().polish(chip)

    def _set_node_filter(self, mode: str) -> None:
        self._node_filter_mode = "all" if self._node_filter_mode == mode else mode
        self._rebuild_node_table()

    def _refresh_radio_chip(self) -> None:
        """Indicateur global : nœuds synchronisés / sync incomplète / sync coupée."""
        if not hasattr(self, "radio_chip"):
            return
        if self._link != "on":
            tone, text = "bad", t("sync_chip_off")
            svg = _SVG_RADIO
        elif any(key.startswith("noack:") for key in self._alerts) or getattr(self, "_mesh_status", "") == MESH_ALIGN_WAITING:
            tone, text = "warn", t("sync_chip_partial")
            svg = _SVG_RADIO
        else:
            tone, text = "ok", t("sync_chip_ok")
            svg = _SVG_RADIO
        self.radio_chip.set_state(
            svg=svg,
            color=tone_color(tone),
            text=text,
            tip=t("radio_detail_tip"),
            tone=tone,
        )

    def _active_channel(self) -> int:
        return int(self._tactical_channel())

    def _channel_members(self, channel: int | None = None) -> set[str]:
        used = self._active_channel() if channel is None else int(channel)
        members = set(self._store.channel_members(used))
        primary = active_channel_index(self._channels)
        # Primary = mesh public ; les membres d'un secondaire privé restent sur ce privé.
        if used == primary:
            members -= self._private_channel_members()
        return members

    def _node_on_active_channel(self, node_id: str, is_local: bool = False) -> bool:
        return node_on_channel(
            node_id,
            self._channel_members(),
            my_id=self._my_id,
            is_local=is_local,
        )

    def _packet_on_active_channel(self, channel) -> bool:
        try:
            index = int(channel)
        except (TypeError, ValueError):
            index = 0
        return index == self._active_channel()

    def _note_channel_presence(self, channel, node_id: str) -> None:
        if not node_id or node_id == self._my_id:
            return
        try:
            index = int(channel)
        except (TypeError, ValueError):
            index = 0
        before = self._store.channel_members(index)
        self._store.note_channel_hearer(index, node_id)
        # TX sur un privé : retirer du primary pour ne plus les lister sous LongFast.
        if index in self._private_channel_indexes():
            primary = active_channel_index(self._channels)
            if primary != index:
                self._store.drop_channel_hearer(primary, node_id)
        if node_id not in before and (
            self._map_filter_key() in {f"channel:{index}", "all", "picked"}
            or index == self._active_channel()
        ):
            self._rebuild_node_table()
            self._push_nodes()

    def _visible_list_nodes(self) -> list[dict]:
        key = self._map_filter_key()
        members = self._channel_members()
        if key == "picked":
            picked = {node_id for node_id in self._map_picks if node_id in members or node_id == self._my_id}
            local_ids = {node["id"] for node in self._nodes if node.get("is_local")}
            picked |= local_ids
            return filter_map_nodes(self._nodes, "picked", picked, set())
        # « Tous » = tous les membres du canal actif (plus cette radio), jamais le mesh entier.
        return filter_map_nodes(self._nodes, "channel", set(), members)

    def _rebuild_node_table(self) -> None:
        selected = self._selected_node_id()
        visible = self._visible_list_nodes()
        # Filtre du bandeau (Actifs / Sans accusé / Alertes), puis tri par urgence par défaut.
        silent_s = self._silent_min * 60.0
        if self._node_filter_mode == "actifs":
            visible = [
                n for n in visible
                if n.get("is_local") or (self._node_age_s(n) is not None and self._node_age_s(n) < silent_s)
            ]
        elif self._node_filter_mode == "noack":
            visible = [n for n in visible if self._node_noack(n)]
        elif self._node_filter_mode == "alertes":
            visible = [n for n in visible if any(key.endswith(":" + str(n.get("id") or "")) for key in self._alerts)]
        visible = sorted(
            visible,
            key=lambda n: (
                0 if n.get("is_local") else 1,
                -self._node_urgency(n),
                self._node_age_s(n) if self._node_age_s(n) is not None else 1e12,
                str(n.get("short_name") or ""),
            ),
        )
        self.node_list.blockSignals(True)
        self.node_list.clear()
        for node in visible:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, node["id"])
            card = NodeCard()
            card.map_toggled.connect(self._set_map_pick)
            card.map_focus.connect(self._focus_node_on_map)
            card.expect_toggled.connect(self._set_sync_expect)
            card.dm_requested.connect(self._write_to_node)
            self._bind_node_card(card, node, item)
            self.node_list.addItem(item)
            self.node_list.setItemWidget(item, card)
        self.node_list.blockSignals(False)
        if selected:
            self._select_node_row(selected)
        self._refresh_node_card_selection()

    def _bind_node_card(
        self,
        card: NodeCard,
        node: dict,
        item: QListWidgetItem | None = None,
    ) -> None:
        ignored = (not node.get("is_local")) and node["id"] in self._sync_ignore
        if node.get("is_local") or ignored:
            sync_code = MESH_ALIGN_UNKNOWN
            sync_tip = (
                t("sync_expect_local_tip")
                if node.get("is_local")
                else t("peer_channel_sync_ignored_tip")
            )
        else:
            sync_code = self._peers.peer_channel_sync_status(node["id"])
            sync_tip = self._peers.peer_channel_sync_tip(node["id"])
        dist_text, _dist_tip = self._format_node_distance(node)
        snr_text = _format_snr(node.get("snr"))
        card.bind(
            node,
            picked=node["id"] in self._map_picks,
            ignored=ignored,
            sync_code=sync_code,
            sync_tip=sync_tip,
            dist_text=dist_text,
            snr_text=snr_text,
            instr=self._last_instr.get(node["id"]),
            alert_count=sum(1 for key in self._alerts if key.endswith(":" + node["id"])),
        )
        # Hauteur stable pour listes denses terrain.
        height = max(76, card.sizeHint().height())
        card.setMinimumHeight(height)
        if item is None:
            for row in range(self.node_list.count()):
                candidate = self.node_list.item(row)
                if candidate and candidate.data(Qt.ItemDataRole.UserRole) == node["id"]:
                    item = candidate
                    break
        if item is not None:
            item.setSizeHint(QSize(self.node_list.viewport().width(), height + 4))

    def _write_node_card(self, row: int, node: dict) -> None:
        card = self._node_card_at(row)
        item = self.node_list.item(row)
        if card is None:
            return
        self._bind_node_card(card, node, item)

    def _format_node_distance(self, node: dict) -> tuple[str, str]:
        """Haversine depuis cette radio ; « — » si une position manque (jamais inventée)."""
        if node.get("is_local"):
            return "—", t("label_local_radio")
        local = next((item for item in self._nodes if item.get("is_local")), None)
        if local is None:
            return "—", t("position_local_unknown")
        lat1 = local.get("latitude")
        lon1 = local.get("longitude")
        lat2 = node.get("latitude")
        lon2 = node.get("longitude")
        if lat1 is None or lon1 is None or lat2 is None or lon2 is None:
            return "—", t("label_position_missing")
        try:
            meters = haversine_m(float(lat1), float(lon1), float(lat2), float(lon2))
        except (TypeError, ValueError):
            return "—", t("label_position_invalid")
        label = format_distance_m(meters)
        return label, t("label_distance", label=label)

    def _refresh_heard_columns(self) -> None:
        self._refresh_mesh_align_chip()
        self._refresh_alerts()
        if not self.node_list.count():
            return
        for row in range(self.node_list.count()):
            card = self._node_card_at(row)
            if card is None:
                continue
            node = next((item for item in self._nodes if item.get("id") == card.node_id), None)
            if node is None:
                continue
            self._write_node_card(row, node)

    def _refresh_mesh_align_chip(self) -> None:
        """Pastille bandeau : alignement mesh d'un coup d'œil."""
        if self._link != "on":
            self.device_chip_mesh.clear_state()
            return
        peer_ids = [
            node_id
            for node_id, _short in self._known_peers()
            if node_id not in self._sync_ignore
        ]
        transfer = self._sync.has_catchup_in_flight()
        status = self._peers.mesh_align_status(
            peer_ids,
            has_outbound=self._sync.has_outbound(),
            transfer_in_flight=transfer,
        )
        tip = self._peers.mesh_align_tip(
            peer_ids,
            has_outbound=self._sync.has_outbound(),
            transfer_in_flight=transfer,
        )
        if status == MESH_ALIGN_ALIGNED:
            tone, text = "ok", t("chrome_chip_sync_ok")
        elif status == MESH_ALIGN_WAITING:
            tone, text = "warn", t("chrome_chip_sync_wait")
        elif status == MESH_ALIGN_UNKNOWN:
            tone, text = "warn", t("chrome_chip_sync_unknown")
        elif status == MESH_ALIGN_IDLE:
            tone, text = "", t("chrome_chip_sync_idle")
        else:
            tone, text = "", t("chrome_chip_sync_idle")
        self._mesh_status = status
        self.device_chip_mesh.set_state(
            svg=_SVG_REFRESH_CW,
            color=tone_color(tone or "unknown"),
            text=text,
            tip=tip,
            tone=tone,
        )
        self._refresh_radio_chip()

    def _set_sync_expect(self, node_id: str, expected: bool) -> None:
        if not node_id:
            return
        ignored = not expected
        if ignored:
            self._sync_ignore.add(node_id)
        else:
            self._sync_ignore.discard(node_id)
        self._store.set_sync_ignore(node_id, ignored)
        card = self._node_card(node_id)
        if card is not None:
            node = next((n for n in self._nodes if n.get("id") == node_id), None)
            if node is not None:
                self._bind_node_card(card, node)
        self._refresh_mesh_align_chip()

    def _map_pick_initialized(self) -> set[str]:
        raw = self._store.meta_get(META_MAP_PICK_INIT, "")
        return {part.strip() for part in raw.split(",") if part.strip()}

    def _mark_map_pick_initialized(self, *node_ids: str) -> None:
        known = self._map_pick_initialized()
        before = set(known)
        for nid in node_ids:
            if nid:
                known.add(str(nid))
        if known != before:
            self._store.meta_set(META_MAP_PICK_INIT, ",".join(sorted(known)))

    def _seed_default_map_picks(self) -> None:
        """Première vue d'un pair du canal → épingle ON (masquage = choix explicite)."""
        known = self._map_pick_initialized()
        members = self._channel_members()
        added: list[str] = []
        for node in self._nodes:
            if node.get("is_local"):
                continue
            nid = str(node.get("id") or "")
            if not nid or nid in known:
                continue
            if nid not in members:
                continue
            known.add(nid)
            added.append(nid)
            if nid not in self._map_picks:
                self._map_picks.add(nid)
                self._store.set_map_pick(nid, True)
        if added:
            self._store.meta_set(META_MAP_PICK_INIT, ",".join(sorted(known)))

    def _set_map_pick(self, node_id: str, picked: bool) -> None:
        if not node_id:
            return
        node = next((n for n in self._nodes if n.get("id") == node_id), None)
        if node and node.get("is_local"):
            # Cette radio reste toujours sur la carte.
            picked = True
        if picked:
            self._map_picks.add(node_id)
        else:
            self._map_picks.discard(node_id)
        self._store.set_map_pick(node_id, picked)
        self._mark_map_pick_initialized(node_id)
        card = self._node_card(node_id)
        if card is not None and node is not None:
            self._bind_node_card(card, node)
        if self._map_filter_key() == "picked":
            self._rebuild_node_table()
            visible = self._visible_list_nodes()
            self._set_nodes_title(len(visible), len(self._nodes))
        # Toujours pousser la carte : l'épingle commande la visibilité terrain.
        self._push_nodes()

    def _focus_node_on_map(self, node_id: str) -> None:
        """Épingle : afficher le nœud et centrer la carte dessus."""
        if not node_id:
            return
        self._set_map_pick(node_id, True)
        self._select_node_row(node_id)
        node = next((item for item in self._nodes if item.get("id") == node_id), None)
        if node is None:
            return
        if node.get("latitude") is None or node.get("longitude") is None:
            self.link_label.setText(t("node_map_no_position"))
            self.statusBar().showMessage(t("node_map_no_position"))
            return
        lat = float(node["latitude"])
        lon = float(node["longitude"])
        self.view.run_js(f"focusNode({lat:.7f}, {lon:.7f})")
        self.statusBar().showMessage(t("node_map_centered", name=node.get("short_name") or node_id))

    def _on_node_list_double(self, item: QListWidgetItem) -> None:
        if item is None:
            return
        self._center_selected()

    def _on_node_list_current(self, current: QListWidgetItem, _previous: QListWidgetItem) -> None:
        self._refresh_node_card_selection()

    def _refresh_node_card_selection(self) -> None:
        selected = self._selected_node_id()
        for row in range(self.node_list.count()):
            card = self._node_card_at(row)
            if card is not None:
                card.set_selected(card.node_id == selected and bool(selected))
        self._update_quick_target()

    def _channels_table_signature(self, channels: list | None = None) -> tuple:
        rows = channels if channels is not None else self._channels
        return tuple(
            (
                int(item.get("index") if item.get("index") is not None else 0),
                str(item.get("name") or ""),
                str(item.get("role") or ""),
            )
            for item in rows
        )

    def _load_channels_signature(self) -> tuple | None:
        raw = self._store.meta_get("channels_signature", "")
        if not raw:
            return None
        try:
            data = json.loads(raw)
        except (TypeError, ValueError, json.JSONDecodeError):
            return None
        if not isinstance(data, list):
            return None
        try:
            return tuple(
                (int(item[0]), str(item[1]), str(item[2]))
                for item in data
                if isinstance(item, (list, tuple)) and len(item) >= 3
            )
        except (TypeError, ValueError, IndexError):
            return None

    def _save_channels_signature(self, signature: tuple) -> None:
        self._store.meta_set(
            "channels_signature",
            json.dumps([list(item) for item in signature], ensure_ascii=True),
        )

    def _on_channels(self, channels: list) -> None:
        if not channels:
            return
        incoming = list(channels)
        table_sig = self._channels_table_signature(incoming)
        if table_sig == self._channels_signature:
            return
        previous_sig = self._channels_signature
        if previous_sig is None:
            previous_sig = self._load_channels_signature()
        self._channels = incoming
        # Swap d'index : réattribuer les hearers par nom (Phoebe reste Phoebe).
        if previous_sig is not None and previous_sig != table_sig:
            self._store.remap_channel_hearers(list(previous_sig), incoming)
        self._seed_channel_hearers_from_nodes(self._nodes)
        self._bootstrap_sole_private_from_tactical()
        self._rebuild_node_table()
        self._push_nodes()
        self._channels_signature = table_sig
        self._save_channels_signature(table_sig)
        primary_index = active_channel_index(self._channels)
        primary_name = next(
            (
                str(item.get("name") or "")
                for item in self._channels
                if int(item.get("index") if item.get("index") is not None else 0) == primary_index
            ),
            "",
        )
        signature = (primary_index, primary_name)
        follow = signature != self._primary_signature
        self._primary_signature = signature
        if follow:
            self._set_work_channel(primary_index)
        self._fill_map_filter(follow_primary=follow)
        self._fill_destinations(follow_channel=follow)

    def _fill_map_filter(self, follow_primary: bool = False) -> None:
        previous = None if follow_primary else self.map_filter.currentData()
        self.map_filter.blockSignals(True)
        self.map_filter.clear()
        self.map_filter.addItem(t("filter_active_channel"), "all")
        self.map_filter.addItem(t("filter_checked_channel"), "picked")
        for channel in self._channels:
            self.map_filter.addItem(channel["name"], f"channel:{channel['index']}")
        if follow_primary:
            wanted = f"channel:{active_channel_index(self._channels)}"
        else:
            wanted = previous
        index = self.map_filter.findData(wanted) if wanted else 0
        self.map_filter.setCurrentIndex(0 if index < 0 else index)
        self.map_filter.blockSignals(False)
        if follow_primary:
            self._set_work_channel(active_channel_index(self._channels))
        else:
            self._remember_work_channel()
        if follow_primary or (previous and self.map_filter.currentData() != previous):
            self._rebuild_node_table()
            self._push_nodes(fit=True)

    def _map_filter_key(self) -> str:
        return str(self.map_filter.currentData() or "all")

    def _visible_map_nodes(self) -> list[dict]:
        """Liste canal filtrée, puis épingle carte (local / pulse toujours visibles)."""
        base = self._with_pulsing_nodes(self._visible_list_nodes())
        forced = {node_id for ids in self._pulse_hold.values() for node_id in ids}
        forced.update(self._pulse_timers)
        return [
            node
            for node in base
            if node.get("is_local")
            or node.get("id") in self._map_picks
            or node.get("id") in forced
        ]

    def _with_pulsing_nodes(self, visible: list[dict]) -> list[dict]:
        forced = {node_id for ids in self._pulse_hold.values() for node_id in ids}
        forced.update(self._pulse_timers)
        if not forced:
            return visible
        have = {node["id"] for node in visible}
        extra = [
            node
            for node in self._nodes
            if node["id"] in forced
            and node["id"] not in have
            and node.get("latitude") is not None
            and node.get("longitude") is not None
        ]
        return visible + extra

    def _on_map_filter_changed(self) -> None:
        self._remember_work_channel()
        self._rebuild_node_table()
        visible = self._visible_list_nodes()
        total = len(self._nodes)
        shown = len(visible)
        self._set_nodes_title(shown, total)
        self._push_nodes(fit=True)
        # Combo d'envoi = même périmètre que le canal sélectionné.
        self._fill_destinations(follow_channel=True)
        key = self._map_filter_key()
        if key == "picked" and not self._map_picks:
            self.statusBar().showMessage(t("hint_enable_map_pin"))
        elif key.startswith("channel:") or key == "all":
            self.statusBar().showMessage(t("hint_channel_filter", channel=self._active_channel()))

    def _remember_work_channel(self) -> None:
        key = self._map_filter_key()
        if key.startswith("channel:"):
            try:
                self._set_work_channel(int(key.split(":", 1)[1]))
            except ValueError:
                pass

    def _set_work_channel(self, value: int) -> None:
        """Canal de travail : les renvois en file suivent le canal actif.

        Sans cela, des objets enregistrés sur l'ancien canal y sont renvoyés
        indéfiniment (invisibles pour les pairs du nouveau canal, jamais
        acquittés, file jamais vide → blocage des demandes de sync).
        """
        value = int(value)
        if value == self._work_channel:
            return
        self._work_channel = value
        self._sync.set_channel(value)

    def _fill_destinations(self, follow_channel: bool = False) -> None:
        """Destinations d'envoi = canal actif + nœuds membres (même filtre que la liste)."""
        active = self._active_channel()
        members = self._channel_members(active)
        active_channel = next(
            (
                item
                for item in self._channels
                if int(item.get("index") if item.get("index") is not None else 0) == active
            ),
            None,
        )
        peer_nodes = [
            node
            for node in self._nodes
            if not node.get("is_local") and node.get("id") in members
        ]
        signature = (
            active,
            (
                int(active_channel.get("index") if active_channel and active_channel.get("index") is not None else active),
                str((active_channel or {}).get("name") or ""),
            ),
            tuple(
                (node["id"], node["short_name"], node["long_name"])
                for node in peer_nodes
            ),
        )
        if signature == self._dest_signature and self.dest_combo.count() and not follow_channel:
            self._paint_unread_marks()
            return
        self._dest_signature = signature
        previous = self.dest_combo.currentData()
        active_key = f"channel:{active}"
        if follow_channel or previous is None or str(previous).startswith("channel:"):
            previous = active_key
        self.dest_combo.blockSignals(True)
        self.dest_combo.clear()
        self._dest_bases = {}
        if active_channel is not None:
            key = f"channel:{active_channel['index']}"
            name = str(active_channel.get("name") or t("label_channel_n", channel=active))
            self._dest_bases[key] = name
            self.dest_combo.addItem(name, key)
            self.dest_combo.setItemData(
                self.dest_combo.count() - 1, name, Qt.ItemDataRole.ToolTipRole
            )
        elif self._channels:
            # Repli : index actif hors table (ne devrait pas arriver).
            name = t("label_channel_n", channel=active)
            self._dest_bases[active_key] = name
            self.dest_combo.addItem(name, active_key)
        for node in peer_nodes:
            label = t("label_node_prefix", name=node['short_name'])
            if node["long_name"]:
                label += f" — {node['long_name']}"
            key = f"node:{node['id']}"
            self._dest_bases[key] = label
            self.dest_combo.addItem(label, key)
            self.dest_combo.setItemData(
                self.dest_combo.count() - 1, label, Qt.ItemDataRole.ToolTipRole
            )
        if previous:
            index = self.dest_combo.findData(previous)
            if index < 0:
                index = self.dest_combo.findData(active_key)
            if index >= 0:
                self.dest_combo.setCurrentIndex(index)
        self.dest_combo.blockSignals(False)
        self._paint_unread_marks()
        self._update_input_hint()
        if self.dest_combo.currentData() != previous:
            self._load_history()

    def _current_target(self) -> tuple[str, int, str]:
        active = self._active_channel()
        key = self.dest_combo.currentData() or f"channel:{active}"
        if str(key).startswith("node:"):
            # DM sur le canal de travail (ex. Phoebe), pas forcément le primary.
            return ("node", active, str(key)[5:])
        try:
            channel = int(str(key).split(":", 1)[1])
        except (IndexError, ValueError):
            channel = active
        return ("channel", channel, "")

    def _update_input_hint(self) -> None:
        kind, _channel, _peer = self._current_target()
        if kind == "node":
            self.input.setPlaceholderText(t("placeholder_dm_node"))
        else:
            key = str(self.dest_combo.currentData() or "")
            name = self._dest_bases.get(key) or self.dest_combo.currentText()
            self.input.setPlaceholderText(t("placeholder_msg_on", name=name))
        # Titre du chat : canal ou nœud courant (majuscule via CSS).
        target = self.dest_combo.currentText() or "—"
        self.chat_title.setText(t("chat_title", target=target))

    def _update_char_count(self) -> None:
        """Octets restants avant la limite LoRa (200 o) — évite les troncatures."""
        used = len(self.input.toPlainText().encode("utf-8"))
        left = max(0, MAX_MSG_BYTES - used)
        self.char_count.setText(f"{left} o")
        tone = "green" if left > 40 else ("amber" if left > 0 else "red")
        self.char_count.setStyleSheet(
            f"color: {TONE_COLOR[tone]}; background: transparent; border: 0;"
            "font-size: 10px; font-weight: 700;"
        )
        self.char_count.setToolTip(t("composer_limit_tip", limit=MAX_MSG_BYTES))

    def _on_destination_changed(self) -> None:
        self._update_input_hint()
        self._load_history()
        self._clear_unread(self._current_key())

    def _write_to_node(self, node_id: str) -> None:
        """Picto message : préparer un DM vers ce nœud."""
        if not node_id:
            return
        self._select_node_row(node_id)
        self._write_to_selected()

    def _write_to_selected(self) -> None:
        node = self._selected_node()
        if node is None or node["is_local"]:
            self.link_label.setText(t("hint_choose_other_node_write"))
            return
        key = f"node:{node['id']}"
        where = str(node.get("short_name") or node["id"])
        self._ensure_destination(key, where)
        index = self.dest_combo.findData(key)
        if index < 0:
            self.link_label.setText(t("hint_node_not_in_list"))
            return
        self.dest_combo.setCurrentIndex(index)
        self.input.setFocus()

    def _annotate_nodes_instr(self, rows: list[dict]) -> list[dict]:
        """Ajoute à chaque nœud son badge d'instruction (état + libellé + heure) + âge/fraîcheur pour la carte."""
        for node in rows:
            age = heard_age_s(node.get("last_heard"))
            node["age_s"] = age
            node["fresh"] = freshness_tone(age)
            instr = self._last_instr.get(node.get("id") or "")
            if not instr:
                continue
            status = instr.get("status") or ""
            ack_kind = instr.get("ack_kind") or "mesh"
            at = instr.get("at") or 0
            node["instr"] = {
                "status": status,
                "glyph": delivery_glyph(status, "out", ack_kind=ack_kind),
                "label": delivery_label(status, "out", ack_kind=ack_kind),
                "time": datetime.fromtimestamp(at).strftime("%H:%M") if at else "",
            }
        return rows

    def _push_nodes(self, fit: bool = False) -> None:
        if not self._map_ready:
            self._pending_fit = fit or self._pending_fit
            return
        payload = json.dumps(self._annotate_nodes_instr(self._visible_map_nodes()), ensure_ascii=True)
        flag = "true" if fit else "false"
        self.view.run_js(f"setNodes({payload}, {flag})")
        self._pending_fit = False

    def _on_map_loaded(self, ok: bool) -> None:
        self._map_ready = bool(ok)
        if not ok:
            self.statusBar().showMessage(t("hint_map_load_failed"))
            return
        fit = self._pending_fit
        self._pending_fit = False
        self._push_nodes(fit=fit)
        # option persistée : fond simplifié/désaturé
        self._map_js(f"setDesaturated({json.dumps(bool(self._settings.get('map_desaturated', False)))})")
        self._push_basemap()
        self._push_overlays()
        self._reapply_pulses()
        self._push_tactical()
        self._reapply_tactical_pulses()
        self._mission_push_chrome()
        self._mission_push_traces()
        self._mission_refresh_banner()

    def _push_tactical(self) -> None:
        if not self._map_ready:
            return
        filtered = filter_map_objects(
            self._store.tactical_objects(),
            self._object_hidden_keys,
            self._object_hidden_kinds,
        )
        rows = self._annotate_tactical(filtered)
        for item in rows:
            item["sync_code"] = item.get("sync") or ""
            item["sync"] = sync_label(item.get("sync") or "")
            if "name" in item:
                item["name"] = campaign_label(item.get("name"))
            word, _accord = _kind_label(item.get("kind") or "")
            item["title"] = f"{word} {item.get('object_id')}"
            item["label"] = object_short_label(item, word)
        payload = json.dumps(rows, ensure_ascii=True)
        self.view.run_js(f"setTactical({payload})")

    def _tactical_channel(self) -> int:
        key = self._map_filter_key()
        if key.startswith("channel:"):
            try:
                return int(key.split(":", 1)[1])
            except ValueError:
                pass
        return int(self._work_channel or 0)

    def _map_js(self, script: str) -> None:
        if self._map_ready:
            self.view.run_js(script)

    def _map_key(self, action: str) -> None:
        if QApplication.activeModalWidget() is not None or self.input.hasFocus():
            return
        self._map_js(f"mapShortcut({json.dumps(action)})")

    def _bind_mission_tooltips(self) -> None:
        mapping = {
            "follow": self.mission_follow,
            "resume": self.mission_resume,
            "trace": self.mission_trace,
            "clear_trace": self.mission_clear_trace,
            "to_route": self.mission_to_route,
            "multi": self.mission_multi,
            "alerts": self.mission_alerts,
            "rally": self.mission_rally,
            "night": self.mission_night,
            "tiles": self.mission_tiles,
            "replay": self.mission_replay,
            "lock": self.mission_lock,
            "map_focus": self.mission_focus,
            "help": self.mission_help,
            "basemap": self.basemap_button,
            "objects": self.objects_button,
            "preload": self.preload_button,
        }
        for key, widget in mapping.items():
            tip = tip_for(key)
            if tip:
                widget.setToolTip(tip)
        self.import_button.setToolTip(t("map_import_basemap"))
        self.mission_log.setToolTip(t("tip_mission_log"))
        self.mission_replay_slider.setToolTip(t("tip_replay_slider"))
        self.mission_exit_focus.setToolTip(t("tip_exit_fullscreen"))

    def _chrome_menu_button(self, title: str, tip: str) -> tuple[QToolButton, QMenu]:
        button = QToolButton(self)
        button.setText(title)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        button.setToolTip(tip)
        menu = QMenu(button)
        button.setMenu(menu)
        return button, menu

    def _menu_action_from_button(self, menu: QMenu, button: QPushButton, label: str | None = None) -> QAction:
        action = menu.addAction(label or button.text())
        action.setCheckable(button.isCheckable())
        action.setToolTip(button.toolTip())
        if button.isCheckable():
            action.triggered.connect(lambda _checked=False, b=button: b.toggle())
        else:
            action.triggered.connect(button.click)
        return action

    def _sync_menu_checks(self) -> None:
        for key, action in self._mission_actions.items():
            button = getattr(self, key, None)
            if not isinstance(button, QPushButton):
                continue
            action.setEnabled(button.isEnabled())
            action.setText(button.text())
            action.setToolTip(button.toolTip())
            if button.isCheckable():
                action.setChecked(button.isChecked())

    def _build_chrome_menus(self) -> None:
        """Barre allégée : Campagne visible + menus Carte / Outils."""
        self.menu_map_btn, map_menu = self._chrome_menu_button(
            t("menu_map_title"),
            t("menu_map_tip"),
        )
        self.menu_tools_btn, tools_menu = self._chrome_menu_button(
            t("menu_tools_title"),
            t("menu_tools_tip"),
        )
        for menu in (map_menu, tools_menu):
            menu.setToolTipsVisible(True)
            menu.aboutToShow.connect(self._sync_menu_checks)

        pairs = [
            (map_menu, self.basemap_button, "basemap_button"),
            (map_menu, self.mission_night, "mission_night"),
            (tools_menu, self.objects_button, "objects_button"),
            (tools_menu, self.mission_log, "mission_log"),
            (tools_menu, self.preload_button, "preload_button"),
            (tools_menu, self.mission_tiles, "mission_tiles"),
            (tools_menu, self.import_button, "import_button"),
        ]
        for menu, button, key in pairs:
            self._mission_actions[key] = self._menu_action_from_button(menu, button)
        # Fond de carte simplifié / désaturé (option opération, persistée).
        self._desat_action = map_menu.addAction(t("map_desaturated"))
        self._desat_action.setCheckable(True)
        self._desat_action.setChecked(bool(self._settings.get("map_desaturated", False)))
        self._desat_action.setToolTip(t("map_desaturated_tip"))
        self._desat_action.toggled.connect(self._set_map_desaturated)
        tools_menu.addSeparator()
        events_act = tools_menu.addAction(t("tools_events"))
        events_act.setToolTip(t("tools_events_tip"))
        events_act.triggered.connect(self._show_events_dialog)
        settings_act = tools_menu.addAction(t("tools_settings"))
        settings_act.setToolTip(t("tools_settings_tip"))
        settings_act.triggered.connect(self._show_settings_dialog)
        self._cache_status_action = tools_menu.addAction(t("menu_cache_tiles"))
        self._cache_status_action.setToolTip(t("menu_cache_tiles_tip"))
        self._cache_status_action.triggered.connect(self._show_tile_cache_dialog)
        for mb in (200, 300, 400, 500):
            act = tools_menu.addAction(t("menu_cache_cap_mb", mb=mb))
            act.setToolTip(t("menu_cache_cap_mb_tip", mb=mb))
            act.triggered.connect(lambda _=False, value=mb: self._set_tile_max_mb(value))
        clear_act = tools_menu.addAction(t("menu_cache_clear"))
        clear_act.setToolTip(t("menu_cache_clear_tip"))
        clear_act.triggered.connect(self._clear_tile_cache)

    def _set_map_desaturated(self, on: bool) -> None:
        """Fond simplifié/désaturé pour l'opération — persisté dans settings.json."""
        self._settings["map_desaturated"] = bool(on)
        self._save_settings()
        self._map_js(f"setDesaturated({json.dumps(bool(on))})")

    def _show_log(self) -> None:
        path = log_file()
        dialog = QDialog(self)
        dialog.setWindowTitle(t("dialog_log_title"))
        dialog.resize(640, 420)
        root = QVBoxLayout(dialog)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)
        intro = QLabel(t("dialog_log_intro", path=path))
        intro.setWordWrap(True)
        intro.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(intro)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(tail_log(120))
        view.setFont(view.font())
        root.addWidget(view, 1)
        buttons = QDialogButtonBox()
        open_btn = buttons.addButton(t("dialog_log_open_folder"), QDialogButtonBox.ButtonRole.ActionRole)
        refresh_btn = buttons.addButton(t("dialog_log_refresh"), QDialogButtonBox.ButtonRole.ActionRole)
        close_btn = buttons.addButton(QDialogButtonBox.StandardButton.Close)
        open_btn.clicked.connect(lambda: open_log_folder())
        refresh_btn.clicked.connect(lambda: view.setPlainText(tail_log(120)))
        close_btn.clicked.connect(dialog.accept)
        root.addWidget(buttons)
        log.info("Journal consulté depuis l'UI")
        dialog.exec()

    def _show_help(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(t("dialog_help_title"))
        dialog.resize(420, 520)
        root = QVBoxLayout(dialog)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)
        intro = QLabel(t("dialog_help_intro"))
        intro.setWordWrap(True)
        root.addWidget(intro)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(4, 4, 4, 4)
        column.setSpacing(8)
        grouped = cards_by_group()
        for group_key in ("carte", "dessin"):
            cards = grouped.get(group_key) or []
            if not cards:
                continue
            heading = QLabel(GROUP_LABELS.get(group_key, group_key))
            heading.setObjectName("helpGroup")
            column.addWidget(heading)
            for card in cards:
                block = QWidget()
                block_layout = QVBoxLayout(block)
                block_layout.setContentsMargins(6, 4, 6, 4)
                block_layout.setSpacing(2)
                title = QLabel(card.title)
                title.setObjectName("helpCardTitle")
                blurb = QLabel(card.blurb)
                blurb.setObjectName("helpCardBody")
                blurb.setWordWrap(True)
                gesture = QLabel(t("help_gesture_prefix", gesture=card.gesture))
                gesture.setObjectName("helpCardGesture")
                gesture.setWordWrap(True)
                block_layout.addWidget(title)
                block_layout.addWidget(blurb)
                block_layout.addWidget(gesture)
                block.setStyleSheet(
                    "QWidget { background: #18231b; border: 1px solid #2e4436; border-radius: 6px; }"
                )
                column.addWidget(block)
        column.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        root.addWidget(buttons)
        dialog.exec()

    def _on_escape(self) -> None:
        if self._point_series_open:
            self._map_key("escape")
            return
        if self._map_focus:
            self._exit_map_focus()
            return
        self._map_key("escape")

    def _toggle_map_focus_shortcut(self) -> None:
        self.mission_focus.setChecked(not self._map_focus)

    def _toggle_map_focus(self, on: bool) -> None:
        if on:
            self._enter_map_focus()
        else:
            self._exit_map_focus()

    def _enter_map_focus(self) -> None:
        if self._map_focus:
            return
        self._map_focus = True
        self._pre_focus_state = self.windowState()
        self.mission_focus.blockSignals(True)
        self.mission_focus.setChecked(True)
        self.mission_focus.setText(t("ui_fullscreen_window"))
        self.mission_focus.blockSignals(False)
        # Plein écran Windows : titre OS + barre des tâches masqués.
        # Chrome app (CANAL / CAMPAGNE / RADIO) reste — lecture terrain.
        self.showFullScreen()
        QTimer.singleShot(0, self._on_map_layout_changed)
        self.statusBar().showMessage(t("ui_fullscreen_on"))

    def _exit_map_focus(self) -> None:
        if not self._map_focus:
            self.mission_focus.blockSignals(True)
            self.mission_focus.setChecked(False)
            self.mission_focus.setText(t("ui_fullscreen"))
            self.mission_focus.blockSignals(False)
            return
        self._map_focus = False
        self.mission_exit_focus.hide()
        self.mission_focus.blockSignals(True)
        self.mission_focus.setChecked(False)
        self.mission_focus.setText(t("ui_fullscreen"))
        self.mission_focus.blockSignals(False)
        if self._pre_focus_state is not None and self._pre_focus_state & Qt.WindowState.WindowMaximized:
            self.showMaximized()
        else:
            self.showNormal()
        self._pre_focus_state = None
        QTimer.singleShot(0, self._fit_side_splitter)
        self.statusBar().showMessage(t("ui_fullscreen_off"))

    def _open_composer(self, kind: str, points: list, item: dict | None = None) -> None:
        if item is None:
            payload = {
                "kind": kind,
                "objectId": self._next_tactical_id(kind),
                "icon": 0,
                "note": "",
                "points": points,
                "editing": False,
            }
        else:
            direction = str(item.get("direction") or "")
            payload = {
                "kind": item.get("kind") or kind,
                "objectId": int(item.get("object_id") or 0),
                "icon": int(item.get("icon") or 0),
                "note": item.get("note") or "",
                "points": item.get("points") or points,
                "editing": True,
                "uuid": item.get("uuid") or "",
                # Reçu mesh : object_id figé (clé sync kind+object_id).
                "lockId": direction != "out",
            }
        self._map_js(f"openComposer({json.dumps(payload, ensure_ascii=True)})")

    def _prompt_waypoint(self, lat: float, lon: float) -> None:
        self._open_composer("waypoint", [[lat, lon]])

    def _note_point_series(self, active: bool) -> None:
        """Ouvre / ferme la série. Fermeture sans finish = annulation (pas de TX)."""
        self._point_series_open = bool(active)
        if active:
            self._point_series_count = 0
            self._point_series_pending = []
            return
        placed = self._point_series_count
        self._point_series_count = 0
        self._point_series_pending = []
        if placed:
            self.statusBar().showMessage(t("hint_point_series_closed"))

    def _place_series_point(self, lat: float, lon: float, icon: int) -> bool:
        """Un clic = brouillon local. TX mesh uniquement à Terminer."""
        try:
            latitude = float(lat)
            longitude = float(lon)
        except (TypeError, ValueError):
            return False
        if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
            return False
        try:
            icon_value = int(icon)
        except (TypeError, ValueError):
            icon_value = 0
        icon_value = max(0, min(3, icon_value))
        self._point_series_open = True
        self._point_series_pending.append((latitude, longitude, icon_value))
        self._point_series_count = len(self._point_series_pending)
        self._map_js(
            "setPointSeriesDraft("
            + json.dumps(
                [[lat, lon, icon] for lat, lon, icon in self._point_series_pending],
                ensure_ascii=True,
            )
            + ")"
        )
        self.statusBar().showMessage(
            t("hint_point_series_draft", count=self._point_series_count)
        )
        return True

    def _finish_point_series(self) -> None:
        """Terminer : publie les brouillons (1 immédiat, suite via quota/tic)."""
        drops = list(self._point_series_pending)
        self._point_series_pending = []
        self._point_series_count = 0
        self._point_series_open = False
        if not drops:
            self._map_js("clearDraft()")
            return
        sent = 0
        for latitude, longitude, icon_value in drops:
            object_id = self._next_tactical_id("waypoint")
            if self._publish_tactical(
                "waypoint",
                object_id,
                icon_value,
                [[latitude, longitude]],
                "",
            ):
                sent += 1
        self._map_js("clearDraft()")
        if sent:
            self.statusBar().showMessage(t("hint_point_series_sent", count=sent))
        else:
            self.statusBar().showMessage(t("hint_point_series_closed"))

    def _prompt_polygon(self, raw: str) -> None:
        try:
            points = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            self.link_label.setText(t("error_zone_unreadable"))
            return
        if not isinstance(points, list) or len(points) < 3:
            self.link_label.setText(t("error_zone_min_vertices"))
            return
        if len(points) > MAX_RECORD_POINTS:
            self.link_label.setText(t("error_zone_too_large", max=MAX_RECORD_POINTS))
            return
        self._open_composer("polygon", points)

    def _prompt_route(self, raw: str) -> None:
        try:
            payload = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            self.link_label.setText(t("error_route_unreadable"))
            return
        route_uuid = ""
        route_lock = False
        if isinstance(payload, dict):
            points = payload.get("points")
            try:
                object_id = int(payload.get("objectId", -1))
            except (TypeError, ValueError):
                object_id = -1
            note = str(payload.get("note") or "")
            route_uuid = str(payload.get("uuid") or "")
            route_lock = bool(payload.get("lockId"))
        elif isinstance(payload, list):
            points = payload
            object_id = -1
            note = ""
        else:
            self.link_label.setText(t("error_route_unreadable"))
            return
        if not isinstance(points, list) or len(points) < 2:
            self.link_label.setText(t("error_route_min_steps"))
            return
        if len(points) > MAX_RECORD_POINTS:
            self.link_label.setText(t("error_route_too_long", max=MAX_RECORD_POINTS))
            return
        if object_id >= 0:
            current = next(
                (
                    item
                    for item in self._store.tactical_objects()
                    if item.get("kind") == "route" and int(item.get("object_id") or 0) == object_id
                ),
                None,
            )
            item = dict(current or {"kind": "route", "object_id": object_id, "icon": 0, "direction": "out"})
            item["points"] = points
            item["note"] = note or item.get("note") or ""
            if route_uuid:
                item["uuid"] = route_uuid
            if route_lock or str(item.get("direction") or "") != "out":
                item["direction"] = item.get("direction") or "in"
            self._open_composer("route", points, item)
            return
        self._open_composer("route", points)

    def _publish_draft(
        self, kind: str, object_id: int, icon: int, note: str, raw: str, uuid_value: str = ""
    ) -> None:
        try:
            points = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            self.link_label.setText(t("error_trace_unreadable"))
            return
        if kind not in ("waypoint", "polygon", "route") or not isinstance(points, list):
            self.link_label.setText(t("error_trace_unreadable"))
            return
        if kind == "polygon" and (len(points) < 3 or len(points) > MAX_RECORD_POINTS):
            self.link_label.setText(t("error_zone_range", max=MAX_RECORD_POINTS))
            return
        if kind == "route" and (len(points) < 2 or len(points) > MAX_RECORD_POINTS):
            self.link_label.setText(t("error_route_range", max=MAX_RECORD_POINTS))
            return
        if kind == "waypoint" and not points:
            self.link_label.setText(t("error_point_no_coord"))
            return
        self._publish_tactical(kind, object_id, icon, points, note, uuid_hint=uuid_value or "")
        self._map_js("closeComposer()")

    def _arm_edit(self, kind: str, object_id: int) -> None:
        for item in self._store.tactical_objects():
            if item.get("kind") != kind or int(item.get("object_id") or 0) != object_id:
                continue
            if item.get("deleted"):
                self.statusBar().showMessage(t("hint_edit_deleted"))
                return
            if kind == "route":
                payload = {
                    "objectId": int(item.get("object_id") or 0),
                    "note": item.get("note") or "",
                    "points": item.get("points") or [],
                    "uuid": item.get("uuid") or "",
                    "lockId": str(item.get("direction") or "") != "out",
                }
                self._map_js(f"loadRouteDraft({json.dumps(payload, ensure_ascii=True)})")
                self.statusBar().showMessage(t("hint_steps_reloaded"))
                return
            self._open_composer(kind, item.get("points") or [], item)
            return

    def _forget_tactical(self, keys: list[tuple[str, int]]) -> None:
        wanted = {(kind, int(object_id)) for kind, object_id in keys if kind}
        saved = [
            dict(item)
            for item in self._store.tactical_objects()
            if (item.get("kind"), int(item.get("object_id") or 0)) in wanted
        ]
        if not saved:
            self.statusBar().showMessage(t("hint_nothing_to_remove"))
            self._map_js("hideUndo()")
            return
        self._undo_batch = saved
        self._hide_ids([(item["kind"], int(item["object_id"])) for item in saved])
        if len(saved) == 1:
            item = saved[0]
            word, _accord = _kind_label(item.get("kind") or "")
            text = t("hint_object_removed", word=word, id=item.get('object_id'))
        else:
            text = t("hint_objects_removed", count=len(saved))
        self.statusBar().showMessage(text + " " + t("hint_undo_available"))
        self._map_js(f"showUndo({json.dumps(text, ensure_ascii=True)})")
        self._map_js("clearSelection()")

    def _forget_selection(self, raw: str) -> None:
        try:
            rows = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return
        keys = []
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, dict):
                    continue
                keys.append((str(row.get("kind") or ""), int(row.get("object_id") or 0)))
        self._forget_tactical(keys)

    def _forget_all_tactical(self) -> None:
        keys = [
            (item.get("kind") or "", int(item.get("object_id") or 0))
            for item in self._store.tactical_objects()
        ]
        self._forget_tactical(keys)

    def _undo_tactical_delete(self) -> None:
        saved = self._undo_batch
        self._undo_batch = None
        if not saved:
            return
        now = int(time.time())
        channel = self._tactical_channel()
        for item in saved:
            self._store.lift_hidden(item.get("kind") or "", int(item.get("object_id") or 0))
            created = int(item.get("created_at") or 0) or now
            ident = item.get("uuid") or new_uuid()
            restored = self._store.upsert_tactical(
                item.get("kind") or "",
                int(item.get("object_id") or 0),
                int(item.get("icon") or 0),
                item.get("points") or [],
                source_id=item.get("source_id") or "",
                direction=item.get("direction") or "in",
                ts=item.get("ts"),
                note=item.get("note") or "",
                author=item.get("author") or "",
                uuid_value=ident,
                created_at=created,
                updated_at=now,
                deleted=0,
            )
            try:
                payload = encode_stored(restored)
            except TacticalError:
                continue
            self._sync.track(restored["kind"], restored["object_id"], payload, channel, self._link == "on")
            if self._link == "on":
                self._emit_tactical(payload, channel)
        self._push_tactical()
        self._map_js("hideUndo()")
        self.statusBar().showMessage(t("hint_delete_cancelled"))

    def _drop_tactical_undo(self) -> None:
        self._undo_batch = None

    def _select_node_row(self, node_id: str) -> None:
        for row in range(self.node_list.count()):
            item = self.node_list.item(row)
            if item and item.data(Qt.ItemDataRole.UserRole) == node_id:
                self.node_list.setCurrentItem(item)
                break
        self._refresh_node_card_selection()

    def _open_node_on_map(self, node_id: str) -> None:
        self._select_node_row(node_id)
        self._push_node_hub(node_id)

    def _node_hub_payload(self, node_id: str) -> dict:
        node = next((n for n in self._nodes if n["id"] == node_id), None)
        local = next((n for n in self._nodes if n.get("is_local")), None)
        name = self._name_for(node_id)
        short = (node or {}).get("short_name") or name
        long_name = (node or {}).get("long_name") or ""
        title = short if not long_name or long_name == short else f"{short} · {long_name}"
        meta_parts: list[str] = []
        if node and node.get("last_heard"):
            try:
                age = max(0.0, time.time() - float(node["last_heard"]))
                from meshfield.mission import format_age_s

                meta_parts.append(t("hub_meta_contact", age=format_age_s(age)))
            except (TypeError, ValueError):
                pass
        if node and node.get("battery") is not None:
            meta_parts.append(t("hub_meta_bat", pct=node['battery']))
        if node and node.get("snr") is not None:
            try:
                meta_parts.append(f"SNR {float(node['snr']):.1f} dB")
            except (TypeError, ValueError):
                pass
        if (
            node
            and local
            and node.get("latitude") is not None
            and node.get("longitude") is not None
            and local.get("latitude") is not None
            and local.get("longitude") is not None
        ):
            dist = haversine_m(
                float(local["latitude"]),
                float(local["longitude"]),
                float(node["latitude"]),
                float(node["longitude"]),
            )
            meta_parts.append(format_distance_m(dist))
        elif node and (node.get("latitude") is None or node.get("longitude") is None):
            meta_parts.append(t("hub_meta_no_gps"))
        if node and node.get("is_local"):
            meta_parts.append(t("hub_meta_sync_dash"))
        elif node:
            meta_parts.append(self._peers.peer_channel_sync_label(node_id))
        work = int(self._work_channel or 0)
        channel_name = next(
            (c.get("name") for c in self._channels if int(c.get("index") or 0) == work),
            t("label_channel_n", channel=work),
        )
        meta_parts.append(str(channel_name))
        # Fiche simplifiée : les actions générales restent, les actions Mission
        # demeurent dans le moteur sans être exposées dans cette popup.
        main_actions = [
            {"id": "write", "label": t("hub_action_write"), "tip": t("hub_action_write_tip")},
            {"id": "quick", "label": t("hub_quick"), "tip": t("hub_quick_tip")},
            {"id": "center", "label": t("hub_action_center"), "tip": t("hub_action_center_tip")},
        ]
        more_actions = []
        danger_actions = []
        # Popup simplifiée : actions uniquement (le chat reste dans le panneau Messages).
        return {
            "id": node_id,
            "title": title,
            "meta": " · ".join(meta_parts) if meta_parts else t("hub_meta_limited"),
            "main": main_actions,
            "more": more_actions,
            "danger": danger_actions,
        }

    def _push_node_hub(self, node_id: str) -> None:
        payload = self._node_hub_payload(node_id)
        self._map_js(f"showNodeHub({json.dumps(payload, ensure_ascii=True)})")

    def _node_hub_action(self, action: str, node_id: str, text: str = "") -> None:
        node = next((n for n in self._nodes if n["id"] == node_id), None)
        self._select_node_row(node_id)
        if action == "follow":
            has_gps = bool(node and node.get("latitude") is not None and node.get("longitude") is not None)
            notice = self._mission.start_follow(node_id, has_gps)
            self.mission_follow.blockSignals(True)
            self.mission_follow.setChecked(self._mission.follow_active)
            self.mission_follow.blockSignals(False)
            self.link_label.setText(notice)
            self._mission_tick(force=True)
        elif action == "center":
            if node is None or node.get("latitude") is None or node.get("longitude") is None:
                self.link_label.setText(t("node_map_no_position"))
            else:
                lat = float(node["latitude"])
                lon = float(node["longitude"])
                self._map_js(f"focusNode({lat:.7f}, {lon:.7f})")
        elif action == "trace":
            has_gps = bool(node and node.get("latitude") is not None and node.get("longitude") is not None)
            if not self._mission.follow_active or self._mission.follow_id != node_id:
                self._mission.start_follow(node_id, has_gps)
                self.mission_follow.blockSignals(True)
                self.mission_follow.setChecked(self._mission.follow_active)
                self.mission_follow.blockSignals(False)
            self._mission.record_trace = not (
                self._mission.record_trace and self._mission.follow_id == node_id
            )
            if self._mission.record_trace:
                self._mission.follow_id = node_id
            self.mission_trace.blockSignals(True)
            self.mission_trace.setChecked(self._mission.record_trace)
            self.mission_trace.blockSignals(False)
            self._mission.notice = t("notice_trace_on") if self._mission.record_trace else t("notice_trace_off")
            self._mission_refresh_banner()
        elif action == "quick":
            # Ordre rapide vers ce nœud : ouvre le panneau Messages + cible le nœud.
            if node is None or node.get("is_local"):
                self.link_label.setText(t("hint_choose_other_node_quick"))
            else:
                self._write_to_node(node_id)
                self._side_tabs.setCurrentWidget(self._message_pane)
                self._update_quick_target()
                self._select_node_row(node_id)
                self.statusBar().showMessage(t("hub_quick") + f" → {self._name_for(node_id)}", 4000)
        elif action == "clear_trace":
            # Action destructive : confirmation explicite (ou annulation).
            answer = QMessageBox.question(
                self,
                t("hub_clear_confirm_title"),
                t("hub_clear_confirm_body"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._mission_clear_trace()
        elif action == "to_route":
            self._mission_trace_to_route()
        elif action == "multi":
            if not self._mission.multi_breadcrumb:
                self._mission.multi_breadcrumb = True
                self.mission_multi.blockSignals(True)
                self.mission_multi.setChecked(True)
                self.mission_multi.blockSignals(False)
            picked = node_id in self._map_picks
            self._set_map_pick(node_id, not picked)
            self._mission.notice = t("notice_multi_on") if not picked else t("notice_multi_off_node")
            self._mission_refresh_banner()
        elif action == "rally":
            if node is None or node.get("latitude") is None or node.get("longitude") is None:
                self.link_label.setText(t("hint_no_position_rally"))
            else:
                object_id = self._next_tactical_id("waypoint")
                self._publish_tactical(
                    "waypoint",
                    object_id,
                    RALLY_ICON,
                    [[float(node["latitude"]), float(node["longitude"])]],
                    "Rassemblement",
                )
                self.link_label.setText(t("hint_rally_emitted_node"))
        elif action == "write":
            if node is None or node.get("is_local"):
                self.link_label.setText(t("hint_choose_other_node_write"))
            else:
                key = f"node:{node_id}"
                self._ensure_destination(key, self._name_for(node_id))
                index = self.dest_combo.findData(key)
                if index < 0:
                    self.link_label.setText(t("hint_node_not_in_list"))
                else:
                    self.dest_combo.setCurrentIndex(index)
                    self.input.setFocus()
        elif action == "dm":
            body = (text or "").strip()
            if not body:
                return
            if node is None or node.get("is_local"):
                self.link_label.setText(t("hint_dm_impossible_local"))
                return
            if self._link != "on":
                self.link_label.setText(t("hint_connect_to_write"))
                return
            key = f"node:{node_id}"
            self._ensure_destination(key, self._name_for(node_id))
            index = self.dest_combo.findData(key)
            if index >= 0:
                self.dest_combo.setCurrentIndex(index)
            self.input.setPlainText(body)
            self._send()
        self._push_node_hub(node_id)
        self._mission_refresh_banner()

    def _show_map_message(self, node_id: str, who: str, text: str) -> None:
        self._map_js(
            "showNodeNote("
            + json.dumps(node_id)
            + ","
            + json.dumps(who, ensure_ascii=True)
            + ","
            + json.dumps(text, ensure_ascii=True)
            + ")"
        )

    def _annotate_tactical(self, objects: list[dict]) -> list[dict]:
        """Attache des codes sync canoniques ; l'UI / carte traduit via sync_label."""
        saved = self._store.display_acks()
        fresh: list[tuple[str, int, int]] = []
        for item in objects:
            if item.get("direction") == "out":
                kind = item.get("kind") or ""
                object_id = int(item.get("object_id") or 0)
                live = self._sync.status(kind, object_id)
                try:
                    current = self._object_crc(item)
                except TacticalError:
                    current = None
                item["sync"] = remembered_sync(live, saved.get((kind, object_id)), current)
                if item["sync"] == SYNC_DISPLAYED and current is not None and saved.get((kind, object_id)) != current:
                    fresh.append((kind, object_id, current))
            else:
                item["sync"] = SYNC_RECEIVED
        if fresh:
            self._store.remember_display(fresh)
        return objects

    def _emit_tactical(
        self, payload: bytes, channel: int | None = None, *, reason: str = ""
    ) -> bool:
        state = self._sync.saturation_state()
        if state != "ok":
            rem = int(
                self._sync.tx_hold_remaining()
                if state == "held"
                else self._sync.tx_interval_remaining()
            )
            profile = self._sync.radio_profile().label
            why = "duty_hold" if state == "held" else "quota_wait"
            log.info(
                "TX tactique omis (%s remaining=%ss profile=%s) why=%s",
                why,
                rem,
                profile,
                reason or "?",
            )
            return False
        used = self._tactical_channel() if channel is None else int(channel)
        self._worker.tactical_send_requested.emit(
            {
                "payload": bytes(payload),
                "channel": used,
                "reason": reason,
            }
        )
        self._sync.note_tx()
        return True

    def _tx_block_notice(self) -> str:
        state = self._sync.saturation_state()
        rem = int(
            self._sync.tx_hold_remaining()
            if state == "held"
            else self._sync.tx_interval_remaining()
        )
        key = "notice_duty_cycle_hold" if state == "held" else "notice_quota_deferred"
        return t(key, seconds=max(0, rem))

    def _show_fetch_notice(self, notice: str) -> None:
        self._fetch_line = notice
        self.statusBar().showMessage(notice)
        if self._fetch_label is not None:
            self._fetch_label.setText(notice)

    def _encode_self_node_status_or_none(self) -> bytes | None:
        """GPS+batterie local si frais ; None pour sauter le tic."""
        local = next((node for node in self._nodes if node.get("is_local")), None)
        if local is None:
            return None
        lat = local.get("latitude")
        lon = local.get("longitude")
        battery = local.get("battery")
        voltage = local.get("voltage")
        has_gps = lat is not None and lon is not None
        has_bat = battery is not None or voltage is not None
        if not has_gps and not has_bat:
            return None
        kwargs = {
            "latitude": lat,
            "longitude": lon,
            "altitude": local.get("altitude"),
            "sats_in_view": local.get("sats_in_view"),
            "fix_type": local.get("fix_type"),
            "battery": battery,
            "voltage": voltage,
        }
        sig = node_status_signature(**kwargs)
        if sig == self._last_node_status_sig:
            return None
        try:
            payload = encode_node_status(**kwargs)
        except TacticalError:
            return None
        self._last_node_status_sig = sig
        return payload

    def _apply_node_status(self, source: str, info: dict, channel: int) -> None:
        if not source:
            return
        patch: dict = {}
        if info.get("latitude") is not None and info.get("longitude") is not None:
            patch["latitude"] = float(info["latitude"])
            patch["longitude"] = float(info["longitude"])
        if info.get("altitude") is not None:
            patch["altitude"] = int(info["altitude"])
        if info.get("sats_in_view") is not None:
            patch["sats_in_view"] = int(info["sats_in_view"])
        if info.get("fix_type") is not None:
            patch["fix_type"] = int(info["fix_type"])
        if info.get("battery") is not None:
            patch["battery"] = int(info["battery"])
        if info.get("voltage") is not None:
            patch["voltage"] = float(info["voltage"])
        if not patch:
            return
        self._peer_telemetry[source] = {**self._peer_telemetry.get(source, {}), **patch}
        self._note_channel_presence(channel, source)
        found = False
        for index, node in enumerate(self._nodes):
            if node.get("id") != source:
                continue
            merged = dict(node)
            merged.update(patch)
            merged["last_heard"] = int(time.time())
            self._nodes[index] = merged
            found = True
            break
        if not found:
            self._nodes.append(
                {
                    "id": source,
                    "num": None,
                    "short_name": source[-4:] if len(source) >= 4 else (source or "?"),
                    "long_name": source or "?",
                    "battery": patch.get("battery"),
                    "voltage": patch.get("voltage"),
                    "last_heard": int(time.time()),
                    "latitude": patch.get("latitude"),
                    "longitude": patch.get("longitude"),
                    "altitude": patch.get("altitude"),
                    "sats_in_view": patch.get("sats_in_view"),
                    "fix_type": patch.get("fix_type"),
                    "snr": None,
                    "is_local": False,
                }
            )
        self._on_nodes(list(self._nodes))

    def _flush_tactical_sync(self) -> None:
        if self._link != "on":
            return
        # Un seul paquet mesh par tic : évite le bouchon TX qui enterre Envoyer.
        paced = ""
        detail = ""
        state = self._sync.saturation_state()
        if state != "ok":
            rem = int(
                self._sync.tx_hold_remaining()
                if state == "held"
                else self._sync.tx_interval_remaining()
            )
            paced = "duty_hold" if state == "held" else "quota_wait"
            detail = f"remaining={rem}s profile={self._sync.radio_profile().label}"
        else:
            queued_ack = self._acks.poll_queued_ack()
            if queued_ack is not None:
                frame, channel = queued_ack
                self._emit_tactical(frame, channel, reason="ack_reply")
                paced = "ack_reply"
                detail = summarize_tactical(inspect_payload(frame), reason=paced)
            elif self._pending_campaign_announce is not None:
                payload = self._pending_campaign_announce
                if self._emit_tactical(payload, reason="campaign_announce_retry"):
                    self._pending_campaign_announce = None
                    paced = "campaign_announce_retry"
                    detail = summarize_tactical(inspect_payload(payload), reason=paced)
                    if self._share_watch:
                        self._share_watch = False
                        info = inspect_payload(payload) or {}
                        emitted = campaign_label(str(info.get("name") or ""))
                        self._log_event("partage", t("journal_share_emitted", name=emitted))
                    if self._pending_inventory_after_announce:
                        self._pending_inventory_after_announce = False
                        self._sync.arm_inventory(0)
                else:
                    paced = "campaign_announce_retry"
                    detail = "quota — reste en file"
            elif self._pending_truth_pull:
                if time.monotonic() < float(self._foreign_offer_until):
                    paced = "truth_pull_retry"
                    detail = (
                        f"offer voisin — reporté "
                        f"{max(0.0, self._foreign_offer_until - time.monotonic()):.0f}s"
                    )
                else:
                    self._pending_truth_pull = False
                    self._send_inventory(pace=True, reason="truth_pull_retry")
                    paced = "truth_pull_retry"
                    detail = "inventaire"
            elif self._pending_inventory_mismatch:
                # Inventaire de divergence différé (quota) : retenté dès que possible.
                self._pending_inventory_mismatch = False
                self._send_inventory(pace=True, reason="truth_mismatch_retry")
                paced = "inventory_mismatch_retry"
                detail = "inventaire divergence"
            elif self._pending_offer is not None:
                payload, channel, why = self._pending_offer
                if self._emit_tactical(payload, channel, reason=f"{why}_retry"):
                    self._pending_offer = None
                    paced = f"{why}_retry"
                    detail = summarize_tactical(inspect_payload(payload), reason=paced)
                else:
                    paced = f"{why}_retry"
                    detail = "quota — reste en file"
            elif self._pending_sync_req is not None and not self._sync.has_catchup_in_flight():
                # Demande de sync explicite différée : traitée dès que la file se vide.
                since, req_channel = self._pending_sync_req
                self._pending_sync_req = None
                self._answer_sync_req(since, req_channel)
                paced = "sync_req_deferred"
                detail = f"since={since}"
            elif (step := self._join.take_next(can_emit=True)) is not None:
                if step == "announce" and self._join_payload:
                    if self._emit_tactical(self._join_payload, reason="campaign_join"):
                        paced = "campaign_join"
                        detail = "annonce puis récupération au tic suivant"
                    else:
                        self._join.reopen_announce()
                elif step == "recover":
                    self._start_fetch()
                    paced = "recover_sync"
                    detail = "sync_req since=0"
            elif self._inventory_rest:
                frame = self._inventory_rest.pop(0)
                self._emit_tactical(frame, reason="inventory_rest")
                paced = "inventory_rest"
                detail = summarize_tactical(inspect_payload(frame), reason=paced)
            elif self._sync.inventory_due():
                # Probe digest (~34 B) ; inventaire multi-trames seulement si divergence.
                self._send_truth(reason="truth_probe")
                paced = "truth"
            else:
                # Mute link (watchdog): retries, heal and node_status suspended —
                # transmitting into the void achieves nothing and hammers the
                # quota. The truth probe above keeps polling the node; objects
                # stay "due" and resume as soon as the link recovers.
                due = [] if self._link_mute else self._sync.due(limit=1)
                if due:
                    self._emit_tactical(due[0][0], due[0][1], reason="retry")
                    paced = "retry"
                    detail = summarize_tactical(inspect_payload(due[0][0]), reason=paced)
                else:
                    heal = [] if self._link_mute else self._sync.heal_due(limit=1)
                    if heal:
                        self._emit_tactical(heal[0][0], heal[0][1], reason="heal")
                        paced = "heal"
                        detail = summarize_tactical(inspect_payload(heal[0][0]), reason=paced)
                    elif self._fetch is not None and self._fetch.repeat_due(time.monotonic()):
                        # 2ᵉ sync_req(0) — l'inventaire seul ne soignait pas les direction=in.
                        self._emit_tactical(encode_sync_req(0), reason="fetch_sync_retry")
                        paced = "fetch_sync_retry"
                    elif not self._link_mute and time.monotonic() >= self._next_node_status_at:
                        self._next_node_status_at = time.monotonic() + NODE_STATUS_EVERY_S
                        status = self._telemetry.encode_self_status_or_none()
                        if status is not None:
                            self._emit_tactical(status, reason="node_status")
                            paced = "node_status"
                            detail = summarize_tactical(inspect_payload(status), reason=paced)
        if paced:
            log.info("Sync tic why=%s%s", paced, f" · {detail}" if detail else "")
            log.debug("Sync tactique tic=%s detail=%s", paced, detail or paced)
        self._refresh_fetch()
        labels = tuple(
            self._sync.status(item.get("kind") or "", item.get("object_id") or 0)
            for item in self._store.tactical_objects()
            if item.get("direction") == "out"
        )
        if labels != self._sync_labels:
            lost = labels.count(SYNC_UNCONFIRMED) > self._sync_labels.count(SYNC_UNCONFIRMED)
            self._sync_labels = labels
            self._push_tactical()
            if lost:
                self.statusBar().showMessage(t("notice_object_unconfirmed_slow"))
                self.link_label.setText(t("notice_object_unconfirmed"))
        self._refresh_mesh_align_chip()

    def _local_node16(self) -> int:
        """node16 = numéro du nœud radio local & 0xFFFF (persistant hors connexion)."""
        my_id = str(self._my_id or "").strip()
        if my_id:
            text = my_id[1:] if my_id.startswith("!") else my_id
            try:
                return int(text, 16) & 0xFFFF
            except ValueError:
                pass
        held = self._store.meta_int("last_node16")
        if held:
            return held & 0xFFFF
        node16 = random.SystemRandom().randrange(0x10000)
        self._store.meta_set("last_node16", str(node16))
        log.warning(
            "Local node16 unknown → random %04x generated and persisted (last_node16)",
            node16,
        )
        return node16

    def _next_tactical_id(self, kind: str) -> int:
        """Mint id3 = (node16 << 8) | compteur persistant par campagne."""
        return self._store.next_tactical_id(kind, self._local_node16())

    def _publish_tactical(
        self,
        kind: str,
        object_id: int,
        icon: int,
        points: list,
        note: str = "",
        uuid_hint: str = "",
    ) -> bool:
        if kind == "polygon" and (len(points) < 3 or len(points) > MAX_RECORD_POINTS):
            self.link_label.setText(t("error_zone_too_large", max=MAX_RECORD_POINTS))
            return False
        channel = self._tactical_channel()
        now = int(time.time())
        previous = next(
            (
                item
                for item in self._store.tactical_known()
                if item.get("kind") == kind and int(item.get("object_id") or 0) == int(object_id)
            ),
            None,
        )
        hint = (uuid_hint or "").strip()
        if previous is None and hint:
            previous = next(
                (
                    item
                    for item in self._store.tactical_known()
                    if (item.get("uuid") or "") == hint
                ),
                None,
            )
        ident = hint or (previous or {}).get("uuid") or new_uuid()
        created = int((previous or {}).get("created_at") or 0) or now
        author = self._my_short()
        try:
            payload = encode_object(kind, object_id, icon, points, note, author, ident, created, now, False)
        except TacticalError as exc:
            self.link_label.setText(tactical_error_label(exc))
            return False
        blocked = self._link == "on" and not self._sync.can_emit()
        sent = self._link == "on" and not blocked
        self._sync.track(kind, object_id, payload, channel, sent)
        self._store.upsert_tactical(
            kind,
            object_id,
            icon,
            points,
            source_id=self._my_id,
            direction="out",
            note=note,
            author=author,
            uuid_value=ident,
            created_at=created,
            updated_at=now,
            deleted=0,
        )
        # Post-wipe mark_empty laissait Envoyé « complet » vide : réaligner sur les objets vivants.
        self._peers.wipe_truth()
        self._peers.realign_outbound(self._store.tactical_known())
        self._refresh_heard_columns()
        self._push_tactical()
        if not sent:
            if blocked:
                state = self._sync.saturation_state()
                rem = int(
                    self._sync.tx_hold_remaining()
                    if state == "held"
                    else self._sync.tx_interval_remaining()
                )
                key = (
                    "notice_duty_cycle_hold"
                    if state == "held"
                    else "notice_quota_deferred"
                )
                notice = t(key, seconds=rem)
                self.link_label.setText(notice)
                self.statusBar().showMessage(notice)
            else:
                self.link_label.setText(t("notice_object_saved"))
            return True
        self._emit_tactical(payload, channel)
        self.link_label.setText(t("notice_object_pending"))
        return True

    def _touch_node_heard(self, node_id: str, *, stamp: float | None = None) -> None:
        """Met à jour l’âge de contact (liste Âge) : le voisin a émis, il est vivant."""
        nid = str(node_id or "").strip()
        if not nid or nid == self._my_id:
            return
        moment = int(time.time() if stamp is None else stamp)
        found = None
        for node in self._nodes:
            if node.get("id") == nid:
                node["last_heard"] = moment
                found = node
                break
        if found is None:
            return
        for row in range(self.node_list.count()):
            card = self._node_card_at(row)
            if card is not None and card.node_id == nid:
                self._write_node_card(row, found)
                break
        if self._mission.follow_id == nid:
            self._mission_refresh_banner()
        self._requeue_unacked_for_alive_peer(nid)

    def _requeue_unacked_for_alive_peer(self, peer_id: str) -> None:
        """Voisin vivant + objets non ACK → refile cadencée (1 pkt immédiat, suite au tic)."""
        if self._link != "on":
            return
        waiting = self._sync.nudge_unacked()
        if waiting <= 0:
            return
        log.info(
            "Voisin vivant %s → refile %s objet(s) non ACK (1/tic)",
            peer_id or "?",
            waiting,
        )
        if not self._sync.can_emit():
            return
        # HEAL_IMMEDIATE = 1 : un seul TX tout de suite, pas de rafale.
        due = self._sync.due(limit=1)
        if due:
            self._emit_tactical(due[0][0], due[0][1], reason="alive_retry")
            self._push_tactical()

    def _on_tactical(self, obj: dict) -> None:
        source = obj.get("source_id") or ""
        if source and source == self._my_id:
            return
        try:
            packet_channel = int(obj.get("channel") or 0)
        except (TypeError, ValueError):
            packet_channel = 0
        if source:
            self._note_channel_presence(packet_channel, source)
        # Hors canal actif : mémoriser la présence pour un futur filtre, sans UI/store/ACK.
        if not self._packet_on_active_channel(packet_channel):
            return
        # Campagne stricte : source absente / inconnue / différente → pas de store/ACK.
        if not source or not self._peer_on_active_campaign(source):
            log.info(
                "Ignore objet peer=%s (campagne différente ou inconnue)",
                source or "?",
            )
            return
        # Objet tactique reçu = voisin vivant → rafraîchir Âge immédiatement.
        self._touch_node_heard(source)
        kind = obj.get("kind") or "waypoint"
        object_id = int(obj.get("object_id") or 0)
        icon = int(obj.get("icon") or 0)
        points = obj.get("points") or []
        note = obj.get("note") or ""
        author = (obj.get("author") or "")[:4] or self._short_for(source)
        crc = int(obj.get("crc") or 0)
        hidden = self._store.hidden_crc(kind, object_id)
        if hidden is not None and hidden == crc and not obj.get("deleted"):
            return
        previous = next(
            (
                o
                for o in self._store.tactical_known()
                if o.get("kind") == kind and int(o.get("object_id") or 0) == object_id
            ),
            None,
        )
        incoming_uuid = str(obj.get("uuid") or "").strip().lower()
        merge_obj = {
            "kind": kind,
            "object_id": object_id,
            "icon": icon,
            "points": points,
            "source_id": source,
            "direction": "in",
            "note": note,
            "author": author,
            "uuid": obj.get("uuid") or "",
            "created_at": int(obj.get("created_at") or 0),
            "updated_at": int(obj.get("updated_at") or 0),
            "deleted": bool(obj.get("deleted")),
        }
        collision = False
        suppress_ack = False
        effective_id = object_id
        if previous is not None:
            local_uuid = str(previous.get("uuid") or "").strip().lower()
            if local_uuid and incoming_uuid and local_uuid != incoming_uuid:
                # Vraie collision d'id : même (kind, id3), uuid8 différents.
                # Rejet de la fusion, pas de stockage, pas d'ACK.
                try:
                    collision_local_crc: int | None = self._object_crc(previous)
                except TacticalError:
                    collision_local_crc = None
                log.error(
                    "ID collision %s#%s local_uuid=%s incoming_uuid=%s "
                    "local_author=%s incoming_author=%s local_updated=%s incoming_updated=%s "
                    "local_crc=%s incoming_crc=%08x",
                    kind,
                    object_id,
                    local_uuid or "?",
                    incoming_uuid or "?",
                    previous.get("author") or "?",
                    author or "?",
                    previous.get("updated_at"),
                    int(obj.get("updated_at") or 0),
                    ("%08x" % (collision_local_crc & 0xFFFFFFFF))
                    if collision_local_crc is not None
                    else "?",
                    crc & 0xFFFFFFFF,
                )
                collision = True
                accepted = False
            else:
                changed = self._tactical_changed(kind, object_id, icon, points, note, author)
                accepted = self._store.merge_remote(merge_obj)
        elif incoming_uuid:
            # Pas de ligne sur (kind, id3) : chercher un « jumeau » par uuid8.
            twin = next(
                (
                    o
                    for o in self._store.tactical_known()
                    if o.get("kind") == kind
                    and int(o.get("object_id") or 0) != object_id
                    and str(o.get("uuid") or "").strip().lower() == incoming_uuid
                ),
                None,
            )
            if twin is None:
                changed = self._tactical_changed(kind, object_id, icon, points, note, author)
                accepted = self._store.merge_remote(merge_obj)
            else:
                twin_id = int(twin.get("object_id") or 0)
                target = min(twin_id, object_id)
                if target == object_id:
                    # L'id entrant gagne : ré-ider la ligne locale puis fusion LWW.
                    log.warning(
                        "Twin uuid8 %s: re-id local %s#%s → %s (min-id3 convergence)",
                        incoming_uuid,
                        kind,
                        twin_id,
                        object_id,
                    )
                    if self._store.reid_tactical(kind, twin_id, object_id):
                        self._sync.drop(kind, twin_id)
                        self._peers.wipe_truth()
                        previous = next(
                            (
                                o
                                for o in self._store.tactical_known()
                                if o.get("kind") == kind
                                and int(o.get("object_id") or 0) == object_id
                            ),
                            None,
                        )
                        changed = self._tactical_changed(
                            kind, object_id, icon, points, note, author
                        )
                        accepted = self._store.merge_remote(merge_obj)
                    else:
                        changed = False
                        accepted = False
                        suppress_ack = True
                else:
                    # Notre id local gagne : fusion LWW dans la ligne existante ;
                    # le pair convergera de lui-même via le heal. Pas d'ACK sur
                    # l'id entrant (aucune ligne locale ne porte cet id3).
                    log.warning(
                        "Twin uuid8 %s: merge into local %s#%s (incoming id %s, min-id3 convergence)",
                        incoming_uuid,
                        kind,
                        twin_id,
                        object_id,
                    )
                    effective_id = twin_id
                    merge_obj["object_id"] = twin_id
                    changed = self._tactical_changed(
                        kind, twin_id, icon, points, note, author
                    )
                    accepted = self._store.merge_remote(merge_obj)
                    suppress_ack = True
        else:
            changed = self._tactical_changed(kind, object_id, icon, points, note, author)
            accepted = self._store.merge_remote(merge_obj)
        if accepted:
            # Set local changé → digest collant invalidé (ne pas realign :
            # sans objets « out », mark_empty remettrait COMPLETE = faux OK).
            self._peers.wipe_truth()
        if source and accepted:
            self._peers.note_received(source, kind, effective_id, deleted=bool(obj.get("deleted")))
            self._refresh_heard_columns()
        if self._fetch is not None and source:
            self._fetch.on_object(source)
            offer = self._fetch.offers.get(source) or {}
            if offer:
                self._peers.note_offer(
                    source,
                    int(offer.get("sending") or 0),
                    int(offer.get("got") or 0),
                    total=int(offer.get("total") or 0) or None,
                )
                self._refresh_heard_columns()
        # ACK honnête : ne confirmer que les versions réellement stockées (acceptées)
        # ou déjà présentes à l'identique. Un refus de fusion ne doit JAMAIS être
        # acquitté, sinon l'expéditeur croit sa version affichée et arrête de renvoyer
        # (divergence silencieuse permanente). Les refus sont journalisés pour diagnostic.
        local_crc = self._object_crc(previous) if previous is not None else None
        if not accepted:
            log.info(
                "Fusion refusée %s#%s by=%s local_updated=%s incoming_updated=%s local_crc=%s incoming_crc=%08x",
                kind,
                object_id,
                author or "?",
                previous.get("updated_at") if previous else None,
                int(obj.get("updated_at") or 0),
                ("%08x" % (local_crc & 0xFFFFFFFF)) if local_crc is not None else "?",
                crc & 0xFFFFFFFF,
            )
        confirm_version = (not collision and not suppress_ack) and (
            accepted
            or (local_crc is not None and (local_crc & 0xFFFFFFFF) == (crc & 0xFFFFFFFF))
        )
        if confirm_version:
            ack = self._acks.build_display_ack(kind, object_id, crc)
            if ack is not None and self._link == "on":
                try:
                    channel = int(obj.get("channel") or 0)
                except (TypeError, ValueError):
                    channel = 0
                # Immédiat si quota OK et file vide ; sinon 1/tic (pas de rafale).
                if self._sync.can_emit() and not self._ack_rest:
                    if not self._emit_tactical(ack, channel, reason="ack_reply"):
                        self._acks.enqueue_display_ack(ack, channel)
                else:
                    self._acks.enqueue_display_ack(ack, channel)
        else:
            log.debug("ACK non envoyé (version refusée) %s#%s", kind, object_id)
        if not accepted:
            return
        if not obj.get("deleted"):
            self._store.lift_hidden(kind, effective_id)
        self._push_tactical()
        word, _accord = _kind_label(kind)
        if obj.get("deleted"):
            self.statusBar().showMessage(t("hint_object_removed_short", word=word, id=effective_id))
            self._refresh_fetch()
            return
        self._pulse_tactical(kind, effective_id)
        self.statusBar().showMessage(t("hint_object_received_short", word=word, id=effective_id))
        if changed:
            self._raise_tactical_alert(kind, effective_id, source, note, author)
        self._refresh_fetch()

    def _tactical_changed(
        self, kind: str, object_id: int, icon: int, points: list, note: str, author: str = ""
    ) -> bool:
        for item in self._store.tactical_objects():
            if item.get("kind") != kind or int(item.get("object_id") or 0) != object_id:
                continue
            return (
                int(item.get("icon") or 0) != icon
                or (item.get("note") or "") != note
                or (item.get("author") or "") != author
                or item.get("points") != points
            )
        return True

    def _my_short(self) -> str:
        for node in self._nodes:
            if node.get("is_local") or node.get("id") == self._my_id:
                return str(node.get("short_name") or "")[:4]
        return ""

    def _short_for(self, node_id: str) -> str:
        for node in self._nodes:
            if node.get("id") == node_id:
                return str(node.get("short_name") or "")[:4]
        return ""

    def _known_peers(self) -> list[tuple[str, str]]:
        """Pairs attendus pour FetchSession : uniquement membres du canal actif."""
        members = self._channel_members()
        peers = []
        for node in filter_channel_peers(self._nodes, members, self._my_id):
            node_id = node.get("id") or ""
            if not node_id or node.get("is_local") or node_id == self._my_id:
                continue
            peers.append((node_id, str(node.get("short_name") or "")[:4]))
        return peers

    def _local_truth_digest(self) -> dict | None:
        active = self._store.active_campaign() or {}
        campaign_id = str(active.get("id") or "").strip()
        if not campaign_id:
            return None
        try:
            return truth_digest_from_objects(campaign_id, self._store.tactical_known())
        except (TacticalError, TypeError, ValueError):
            return None

    def _send_truth(self, *, reason: str = "truth_probe") -> None:
        """Probe d'alignement campagne (1 trame). Inventaire seulement si divergence RX."""
        if self._link != "on":
            return
        if not self._sync.can_emit():
            state = self._sync.saturation_state()
            rem = int(
                self._sync.tx_hold_remaining()
                if state == "held"
                else self._sync.tx_interval_remaining()
            )
            why = "duty_hold" if state == "held" else "quota_wait"
            log.info(
                "TX truth omis (%s remaining=%ss profile=%s) why=%s",
                why,
                rem,
                self._sync.radio_profile().label,
                reason,
            )
            return
        digest = self._local_truth_digest()
        if digest is None:
            return
        self._remember_truth_snapshot(digest)
        try:
            payload = encode_truth_digest(digest)
        except TacticalError:
            return
        log.info(
            "TX tactique truth alive=%s tomb=%s crc=%08x why=%s ch=%s",
            digest.get("alive_count"),
            digest.get("tomb_count"),
            int(digest.get("set_crc") or 0),
            reason,
            self._tactical_channel(),
        )
        self._emit_tactical(payload, reason=reason)

    def _remember_truth_snapshot(self, digest: dict | None = None) -> None:
        """Persiste set_crc → empreintes vivantes pour delta ultérieur."""
        dig = digest if isinstance(digest, dict) else self._local_truth_digest()
        if not dig:
            return
        campaign_id = str(dig.get("campaign_id") or "").strip()
        if not campaign_id:
            return
        try:
            fps = living_fingerprints(self._store.tactical_known())
        except (TacticalError, TypeError, ValueError):
            return
        self._store.save_truth_snapshot(campaign_id, int(dig.get("set_crc") or 0), fps)

    def _send_inventory(self, *, pace: bool = False, reason: str = "inventory") -> None:
        if self._link != "on":
            return
        if not self._sync.can_emit():
            state = self._sync.saturation_state()
            rem = int(
                self._sync.tx_hold_remaining()
                if state == "held"
                else self._sync.tx_interval_remaining()
            )
            why = "duty_hold" if state == "held" else "quota_wait"
            log.info(
                "TX inventaire omis (%s remaining=%ss profile=%s) why=%s",
                why,
                rem,
                self._sync.radio_profile().label,
                reason,
            )
            return
        items = inventory_items(self._store.tactical_known(), self._store.hidden_tactical())
        frames = encode_inventory(items)
        if not frames:
            return
        log.info(
            "TX tactique inventory count=%s frames=%s why=%s ch=%s",
            len(items),
            len(frames),
            reason,
            self._tactical_channel(),
        )
        if pace:
            self._emit_tactical(frames[0], reason=reason)
            if len(frames) > 1:
                self._inventory_rest.extend(frames[1:])
            return
        for frame in frames:
            self._emit_tactical(frame, reason=reason)

    def _truth_mismatch_ready(self, peer: str, *, action: str) -> bool:
        """Cooldown cooldown anti-rafale par pair (push / pull / inventaire)."""
        nid = str(peer or "")
        now = time.monotonic()
        last = float(self._truth_mismatch_at.get(nid, 0.0))
        if nid and now - last < TRUTH_MISMATCH_COOLDOWN_S:
            log.info(
                "Truth %s omis (truth_mismatch_cooldown peer=%s)",
                action,
                nid or "?",
            )
            return False
        if nid:
            self._truth_mismatch_at[nid] = now
        return True

    def _react_truth_diverged(self, peer: str, remote: dict, local: dict) -> None:
        """Riche pousse, pauvre tire ; inventaire seulement si tailles égales (CRC ≠)."""
        local_alive = int(local.get("alive_count") or 0)
        remote_alive = int(remote.get("alive_count") or 0)
        action = truth_divergence_action(local_alive, remote_alive)
        log.info(
            "Truth diverged peer=%s action=%s alive local/remote=%s/%s",
            peer or "?",
            action,
            local_alive,
            remote_alive,
        )
        if action == "push":
            self._push_catchup_after_truth(
                peer,
                remote_crc=int(remote.get("set_crc") or 0) & 0xFFFFFFFF,
            )
        elif action == "pull":
            self._pull_sync_after_truth(peer)
        else:
            self._escalate_inventory_after_truth(peer)

    def _push_jitter_ms(self) -> int:
        """0–TRUTH_PUSH_JITTER_S selon l'id local (anti A+B simultanés)."""
        seed = (self._my_id or "local").encode("utf-8", errors="ignore")
        slot = zlib.crc32(seed) & 0xFFFFFFFF
        seconds = (slot % int(max(1, TRUTH_PUSH_JITTER_S * 10))) / 10.0
        return int(seconds * 1000)

    def _push_catchup_after_truth(self, peer: str, *, remote_crc: int = 0) -> None:
        """Nœud riche : delta si ``remote_crc`` connu, sinon catch-up complet."""
        if not self._truth_mismatch_ready(peer, action="push"):
            return
        # On planifie toujours : la file catch-up/heal en cours est protégée dans
        # _run_truth_push_catchup (replanification bornée), plus de push abandonné ici.
        delay_ms = self._push_jitter_ms()
        log.info(
            "Truth push catch-up peer=%s jitter=%sms remote_crc=%08x",
            peer or "?",
            delay_ms,
            int(remote_crc) & 0xFFFFFFFF,
        )
        self._truth_push_retries = 0
        QTimer.singleShot(
            delay_ms,
            lambda p=peer, crc=int(remote_crc) & 0xFFFFFFFF: self._run_truth_push_catchup(p, crc),
        )

    def _schedule_truth_push_retry(self, peer: str, remote_crc: int, delay_ms: int, why: str) -> None:
        """Replanifie le push truth en cours avec un plafond d'essais (anti famine mesh saturé)."""
        if self._truth_push_retries >= MAX_TRUTH_PUSH_RETRIES:
            log.info("Truth push abandonné peer=%s (%s, trop d'essais)", peer or "?", why)
            return
        self._truth_push_retries += 1
        log.info(
            "Truth push replanifié peer=%s essai=%d/%d dans %.1fs (%s)",
            peer or "?",
            self._truth_push_retries,
            MAX_TRUTH_PUSH_RETRIES,
            delay_ms / 1000.0,
            why,
        )
        QTimer.singleShot(
            max(500, int(delay_ms)),
            lambda p=peer, c=int(remote_crc) & 0xFFFFFFFF: self._run_truth_push_catchup(p, c),
        )

    def _run_truth_push_catchup(self, peer: str, remote_crc: int = 0) -> None:
        if self._link != "on":
            return
        # File catch-up/heal en cours : ne pas la réinitialiser (starvation des derniers
        # objets) — replanification bornée au lieu d'abandonner le push.
        if self._sync.has_catchup_in_flight():
            self._schedule_truth_push_retry(peer, remote_crc, 15_000, "transfert en cours")
            return
        if time.monotonic() < float(self._foreign_offer_until):
            wait_ms = int((float(self._foreign_offer_until) - time.monotonic()) * 1000) + 1000
            self._schedule_truth_push_retry(peer, remote_crc, max(1000, wait_ms), "offer voisin")
            return
        self._truth_push_retries = 0
        packet_channel = self._tactical_channel()
        known = self._store.tactical_known()
        source = known
        mode = "full"
        crc = int(remote_crc) & 0xFFFFFFFF
        if crc:
            delta = self._store.objects_after_truth_crc(crc, known)
            if delta is not None:
                if not delta:
                    log.info(
                        "Truth push peer=%s mode=delta gap=0 (snapshot %08x déjà couvert)",
                        peer or "?",
                        crc,
                    )
                    self._refresh_mesh_align_chip()
                    return
                source = delta
                mode = "delta"
        replies = self._sync.catch_up(0, source, packet_channel)
        offer = self._sync.take_offer()
        log.info(
            "Truth push peer=%s mode=%s gap=%s offer=%s immédiat=%s catch-up fileté",
            peer or "?",
            mode,
            len(source) if mode == "delta" else "all",
            offer is not None,
            len(replies),
        )
        if offer is not None:
            if not self._emit_tactical(offer, packet_channel, reason="truth_push_offer"):
                self._pending_offer = (offer, packet_channel, "truth_push_offer")
            self._sync.defer_heal(replies)
        elif replies:
            self._emit_tactical(replies[0][0], replies[0][1], reason="truth_push")
            if len(replies) > 1:
                self._sync.defer_heal(replies[1:])
        self._refresh_mesh_align_chip()

    def _pull_sync_after_truth(self, peer: str) -> None:
        """Nœud pauvre : inventaire local pour que le riche soigne les trous (pas sync_req 0)."""
        if self._link != "on":
            return
        # Offer voisin = transfert déjà en cours → ne pas relancer.
        if time.monotonic() < float(self._foreign_offer_until):
            log.info(
                "Truth pull omis peer=%s (offer voisin actif encore %.0fs)",
                peer or "?",
                max(0.0, self._foreign_offer_until - time.monotonic()),
            )
            return
        if not self._truth_mismatch_ready(peer, action="pull"):
            return
        log.info("Truth pull inventory peer=%s (empreintes → heal riche)", peer or "?")
        if not self._sync.can_emit():
            self._pending_truth_pull = True
            log.info("Truth pull inventaire différé (quota) peer=%s", peer or "?")
            return
        self._send_inventory(pace=True, reason="truth_pull_inventory")

    def _escalate_inventory_after_truth(self, peer: str) -> None:
        """Tailles égales mais CRC ≠ : inventaire cadencé (empreintes)."""
        if not self._truth_mismatch_ready(peer, action="inventory"):
            return
        if not self._sync.can_emit():
            # Ne pas perdre la réaction de divergence sur quota : différée au prochain tic libre.
            self._pending_inventory_mismatch = True
            log.info("Inventaire divergence différé (quota) peer=%s", peer or "?")
            return
        self._send_inventory(pace=True, reason="truth_mismatch")

    def _object_crc(self, item: dict) -> int:
        payload = encode_stored(item)
        return payload_crc(payload)

    def _hide_ids(self, keys: list[tuple[str, int]]) -> None:
        wanted = {(kind, int(object_id)) for kind, object_id in keys}
        rows = []
        for item in self._store.tactical_objects():
            key = (item.get("kind") or "", int(item.get("object_id") or 0))
            if key not in wanted:
                continue
            try:
                crc = self._object_crc(item)
            except TacticalError:
                continue
            rows.append({"kind": key[0], "object_id": key[1], "crc": crc})
            self._sync.drop(key[0], key[1])
        if rows:
            self._store.hide_tactical(rows)
        channel = self._tactical_channel()
        linked = self._link == "on"
        first = True
        for item in self._store.tactical_known():
            key = (item.get("kind") or "", int(item.get("object_id") or 0))
            if key not in wanted or not item.get("deleted"):
                continue
            try:
                payload = encode_stored(item)
            except TacticalError:
                continue
            # 1 tombstone immédiat, le reste via le flush retry (~5 s).
            send_now = linked and first
            self._sync.track(key[0], key[1], payload, channel, send_now)
            if send_now:
                self._emit_tactical(payload, channel, reason="tombstone")
                first = False
        self._peers.wipe_truth()
        self._peers.realign_outbound(self._store.tactical_known())
        self._refresh_heard_columns()
        self._push_tactical()

    def _start_fetch(self) -> None:
        if self._link != "on":
            self._join.note_recover_sent()
            self._show_fetch_notice(t("notice_fetch_impossible"))
            return
        if not self._sync.can_emit():
            self._join.defer_recover()
            notice = self._tx_block_notice()
            self._show_fetch_notice(notice)
            log.info("Récupérer refusé (quota) — %s", notice)
            return
        # 1) Lever masques + ôter tombstones locaux (sinon LWW refuse le vivant du pair).
        # 2) sync_req(0) = tout redemander (last_sync coupe le catch-up).
        # 3) Inventaire au prochain tic (~5 s) — un seul paquet immédiat.
        self._store.clear_hidden()
        for kind, object_id in self._store.purge_deleted():
            self._sync.drop(kind, object_id)
        sent = self._emit_tactical(encode_sync_req(0), reason="recover_sync")
        if not sent:
            self._join.defer_recover()
            notice = self._tx_block_notice()
            self._show_fetch_notice(notice)
            log.info("Récupérer refusé (quota) — %s", notice)
            return
        self._join.note_recover_sent()
        peers = self._known_peers()
        self._fetch = FetchSession(peers, time.monotonic())
        self._peers.note_fetch_start(node_id for node_id, _short in peers)
        self._refresh_heard_columns()
        self._sync.arm_inventory(5.0)
        self._push_tactical()
        self._refresh_fetch()
        self._show_fetch_notice(t(recovery_notice(sent=True, blocked="")))
        log.info("Récupérer → sync_req since=0 + inventaire dans ~5 s")

    def _schedule_join_recovery(self, campaign_id: str, name: str) -> None:
        """Annonce (pour que le pair accepte le sync), puis récupération au tic suivant."""
        self._sync.arm_inventory(20)
        self._join_payload = encode_campaign(campaign_id, name)
        decision = self._join.on_accept(
            linked=self._link == "on",
            can_emit=self._sync.can_emit(),
        )
        if decision == "offline":
            self._show_fetch_notice(t("notice_fetch_impossible"))
            log.info("Rejoindre : récupération impossible, radio coupée")
            return
        if decision == "deferred":
            notice = self._tx_block_notice()
            self._show_fetch_notice(notice)
            log.info("Rejoindre : annonce différée (quota) — %s", notice)
            return
        if not self._emit_tactical(self._join_payload, reason="campaign_join"):
            self._join.reopen_announce()
            notice = self._tx_block_notice()
            self._show_fetch_notice(notice)
            log.info("Rejoindre : annonce refusée (quota) — %s", notice)
            return
        log.info("Rejoindre : annonce envoyée, récupération au prochain tic")

    def _refresh_fetch(self) -> None:
        session = self._fetch
        if session is None:
            return
        verdict = session.verdict(time.monotonic())
        shown = session.line() if verdict is None else f"{session.line()} · {verdict}"
        self._fetch_line = shown
        self.statusBar().showMessage(shown)
        if self._fetch_label is not None:
            self._fetch_label.setText(shown)
        if verdict is not None:
            self._fetch = None
            self._peers.note_fetch_done()
            self._refresh_heard_columns()

    def _show_objects(self) -> None:
        if self._objects_dialog is not None:
            self._objects_dialog.raise_()
            self._objects_dialog.activateWindow()
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(t("dialog_objects_title"))
        layout = QVBoxLayout(dialog)
        label = QLabel(self._fetch_line or t("fetch_none"))
        label.setWordWrap(True)
        self._fetch_label = label
        layout.addWidget(label)

        kind_row = QHBoxLayout()
        kind_buttons: dict[str, QPushButton] = {}
        for kind in ("waypoint", "polygon", "route"):
            word, _accord = _kind_label(kind)
            btn = QPushButton(word)
            btn.setCheckable(True)
            btn.setChecked(kind not in self._object_hidden_kinds)
            kind_buttons[kind] = btn
            kind_row.addWidget(btn)
        show_all = QPushButton(t("objects_show_all"))
        kind_row.addWidget(show_all)
        kind_row.addStretch(1)
        layout.addLayout(kind_row)

        table = QTableWidget(0, 5)
        table.setHorizontalHeaderLabels(
            [
                t("objects_col_show"),
                t("objects_col_name"),
                t("objects_col_type"),
                t("objects_col_campaign"),
                t("objects_col_position"),
            ]
        )
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setStretchLastSection(True)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(22)
        table.verticalHeader().setMinimumSectionSize(20)
        table.setStyleSheet(
            "QTableWidget { font-size: 11px; gridline-color: #2e4436; }"
            "QTableWidget::item { padding: 0px 3px; }"
            "QHeaderView::section { padding: 1px 3px; font-size: 10px; }"
        )
        self._objects_table = table
        layout.addWidget(table, 1)

        active = self._store.active_campaign() or {}
        campaign_name = campaign_label(active.get("name"))

        def refill() -> None:
            table.blockSignals(True)
            try:
                table.setRowCount(0)
                rows = [item for item in self._store.tactical_objects() if not item.get("deleted")]
                for item in rows:
                    kind = str(item.get("kind") or "")
                    object_id = int(item.get("object_id") or 0)
                    word, _accord = _kind_label(kind)
                    visible = object_map_visible(item, self._object_hidden_keys, self._object_hidden_kinds)
                    row = table.rowCount()
                    table.insertRow(row)
                    show_item = QTableWidgetItem()
                    show_item.setFlags(
                        Qt.ItemFlag.ItemIsUserCheckable
                        | Qt.ItemFlag.ItemIsEnabled
                        | Qt.ItemFlag.ItemIsSelectable
                    )
                    show_item.setCheckState(
                        Qt.CheckState.Checked if visible else Qt.CheckState.Unchecked
                    )
                    show_item.setData(Qt.ItemDataRole.UserRole, (kind, object_id))
                    table.setItem(row, 0, show_item)
                    table.setItem(row, 1, QTableWidgetItem(object_short_label(item, word)))
                    table.setItem(row, 2, QTableWidgetItem(word))
                    table.setItem(row, 3, QTableWidgetItem(campaign_name))
                    table.setItem(row, 4, QTableWidgetItem(object_position_summary(item)))
                    table.setRowHeight(row, 22)
            finally:
                table.blockSignals(False)

        def on_cell_changed(row: int, column: int) -> None:
            if column != 0:
                return
            cell = table.item(row, 0)
            if cell is None:
                return
            data = cell.data(Qt.ItemDataRole.UserRole)
            if not data:
                return
            kind, object_id = data
            key = object_map_key(kind, object_id)
            checked = cell.checkState() == Qt.CheckState.Checked
            if checked:
                self._object_hidden_keys.discard(key)
            else:
                self._object_hidden_keys.add(key)
            self._push_tactical()

        def toggle_kind(kind: str) -> None:
            if kind in self._object_hidden_kinds:
                self._object_hidden_kinds.discard(kind)
            else:
                self._object_hidden_kinds.add(kind)
            kind_buttons[kind].setChecked(kind not in self._object_hidden_kinds)
            refill()
            self._push_tactical()

        def show_everything() -> None:
            self._object_hidden_keys.clear()
            self._object_hidden_kinds.clear()
            for kind, btn in kind_buttons.items():
                btn.setChecked(True)
            refill()
            self._push_tactical()

        for kind, btn in kind_buttons.items():
            btn.clicked.connect(lambda _checked=False, k=kind: toggle_kind(k))
        show_all.clicked.connect(show_everything)
        table.cellChanged.connect(on_cell_changed)
        table.cellDoubleClicked.connect(
            lambda row, _col: self._focus_object_from_table(table, row)
        )

        refill()
        buttons = QHBoxLayout()
        remove = QPushButton(t("action_remove"))
        wipe = QPushButton(t("action_wipe_all"))
        fetch = QPushButton(t("action_recover"))
        buttons.addWidget(remove)
        buttons.addWidget(wipe)
        buttons.addWidget(fetch)
        layout.addLayout(buttons)

        def remove_one() -> None:
            row = table.currentRow()
            cell = table.item(row, 0) if row >= 0 else None
            if cell is None:
                return
            data = cell.data(Qt.ItemDataRole.UserRole)
            if not data:
                return
            kind, object_id = data
            self._hide_ids([(kind, object_id)])
            refill()

        def wipe_all() -> None:
            answer = QMessageBox.question(
                dialog,
                t("dialog_wipe_title"),
                t("dialog_wipe_body"),
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            self._hide_ids(
                [(item.get("kind") or "", int(item.get("object_id") or 0)) for item in self._store.tactical_objects()]
            )
            self._peers.mark_empty()
            self._refresh_heard_columns()
            refill()

        remove.clicked.connect(remove_one)
        wipe.clicked.connect(wipe_all)
        fetch.clicked.connect(self._start_fetch)

        def release(_code: int) -> None:
            if self._fetch_label is label:
                self._fetch_label = None
            self._objects_table = None
            self._objects_dialog = None

        dialog.finished.connect(release)
        dialog.resize(640, 420)
        self._objects_dialog = dialog
        dialog.show()

    def _focus_object_from_table(self, table: QTableWidget, row: int) -> None:
        cell = table.item(row, 0)
        if cell is None:
            return
        data = cell.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind, object_id = data
        key = object_map_key(kind, object_id)
        if self._map_ready:
            self.view.run_js(f"focusTactical({json.dumps(key)})")
            self.view.run_js(f"openTacticalPopup({json.dumps(key)})")

    def _raise_tactical_alert(self, kind: str, object_id: int, source: str, note: str, author: str = "") -> None:
        word, accord = _kind_label(kind)
        who = author or (self._name_for(source) if source else t("label_unknown_sender"))
        text = t("format_alert_tactical", word=word, id=object_id, accord=accord, who=who)
        comment = " ".join(note.split())
        if comment:
            if len(comment) > 72:
                comment = comment[:69] + "…"
            text += f" : {comment}"
        self._tactical_alert_key = f"{kind}:{object_id}"
        self.tactical_alert_label.setText(text)
        self.tactical_alert_host.show()
        QApplication.alert(self, 0)
        QApplication.beep()

    def _open_tactical_alert(self) -> None:
        key = self._tactical_alert_key
        self._tactical_alert_key = ""
        self.tactical_alert_host.hide()
        if key and self._map_ready:
            self.view.run_js(f"focusTactical({json.dumps(key)})")

    def _pulse_tactical(self, kind: str, object_id: int) -> None:
        key = f"{kind}:{int(object_id)}"
        timer = self._tactical_pulse_timers.get(key)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda marker=key: self._end_tactical_pulse(marker))
            self._tactical_pulse_timers[key] = timer
        timer.start(9_000)
        if self._map_ready:
            self.view.run_js(f"pulseTactical({json.dumps(key)})")

    def _end_tactical_pulse(self, key: str) -> None:
        timer = self._tactical_pulse_timers.pop(key, None)
        if timer is not None:
            timer.deleteLater()
        if self._map_ready:
            self.view.run_js(f"stopTacticalPulse({json.dumps(key)})")

    def _reapply_tactical_pulses(self) -> None:
        if not self._map_ready:
            return
        for key in self._tactical_pulse_timers:
            self.view.run_js(f"pulseTactical({json.dumps(key)})")

    def _wire_campaign_controls(self) -> None:
        """Branche + / Partager / Effacer / combo (re-entrant safe)."""
        for button, slot in (
            (self.campaign_new, self._create_campaign_dialog),
            (self.campaign_share, self._announce_campaign),
            (self.campaign_delete, self._delete_campaign_dialog),
        ):
            try:
                button.clicked.disconnect()
            except TypeError:
                pass
            button.clicked.connect(slot)
            button.setEnabled(True)
        for signal in (
            self.campaign_combo.currentIndexChanged,
            self.campaign_combo.activated,
        ):
            try:
                signal.disconnect(self._on_campaign_chosen)
            except (TypeError, RuntimeError):
                pass
        # activated = choix utilisateur dans la liste ; currentIndexChanged = tout changement.
        self.campaign_combo.currentIndexChanged.connect(self._on_campaign_chosen)
        self.campaign_combo.activated.connect(self._on_campaign_chosen)
        self.campaign_combo.setEnabled(True)
        log.info("Campagne UI branchée (+ / Partager / Effacer / combo)")

    def _refresh_campaign_combo(self) -> None:
        active = self._store.ensure_default_campaign()
        rows = self._store.list_campaigns()
        self.campaign_combo.blockSignals(True)
        self.campaign_combo.clear()
        current = 0
        for index, row in enumerate(rows):
            self.campaign_combo.addItem(str(row["name"]))
            self.campaign_combo.setItemData(
                index, str(row["id"]), Qt.ItemDataRole.UserRole
            )
            if row["id"] == active["id"]:
                current = index
        if rows:
            self.campaign_combo.setCurrentIndex(current)
        self.campaign_combo.blockSignals(False)
        self.mission_status.setText(t("status_campaign_colon", name=active['name']))

    @Slot(int)
    def _on_campaign_chosen(self, index: int) -> None:
        """Combo → set_active + rafraîchit la carte tout de suite (pas de confirm)."""
        if not self._campaign_ui_ready:
            return
        try:
            idx = int(index)
        except (TypeError, ValueError):
            return
        if idx < 0 or idx >= self.campaign_combo.count():
            return
        raw = self.campaign_combo.itemData(idx, Qt.ItemDataRole.UserRole)
        campaign_id = str(raw or "").strip()
        if not campaign_id:
            log.warning("Campagne combo: index=%s sans id", idx)
            return
        name = self.campaign_combo.itemText(idx).strip() or t("status_campaign_default_name")
        active = self._store.active_campaign() or {}
        if campaign_id != active.get("id"):
            # Stop TX de l'ancienne vue — objets conservés en base.
            self._inventory_rest.clear()
            self._sync.clear_outbound()
            self._fetch = None
            self._fetch_line = ""
            self._peers = PeerSyncBook()
            switched = self._store.set_active_campaign(
                campaign_id, name=name, raz=True
            )
            campaign_id = switched["id"]
            name = switched["name"]
            log.info("Campagne combo → %s (%s)", name, campaign_id)
            if self._link == "on":
                self._send_truth(reason="campaign_switch")
                self._sync.arm_inventory(20)
                self._emit_tactical(
                    encode_campaign(campaign_id, name),
                    reason="campaign_switch",
                )
        self._refresh_campaign_combo()
        self._apply_campaign_view()
        shown = len(self._store.tactical_objects())
        display_name = campaign_label(name)
        self.statusBar().showMessage(
            t("campaign_active", name=display_name, count=shown)
        )
        self.link_label.setText(t("status_campaign_colon", name=display_name))

    def _create_campaign_dialog(self) -> None:
        log.info("Campagne UI: clic +")
        name, ok = QInputDialog.getText(
            self,
            t("dialog_campaign_new_title"),
            t("dialog_campaign_new_name_prompt"),
        )
        if not ok:
            return
        label = (name or "").strip()
        if not label:
            QMessageBox.information(self, t("dialog_campaign_new_title"), t("dialog_campaign_new_empty_name"))
            return
        created = self._store.create_campaign(label)
        self._activate_campaign(created["id"], created["name"], announce=True, confirm=False)
        self._refresh_campaign_combo()
        self.statusBar().showMessage(t("dialog_campaign_created", name=created['name']))
        log.info("Campagne créée %s (%s)", created["name"], created["id"])

    def _announce_campaign(self) -> None:
        log.info("Campagne UI: clic Partager link=%s", self._link)
        active = self._store.ensure_default_campaign()
        name = campaign_label(active["name"])
        if self._link != "on":
            self._share_watch = False
            text = t("journal_share_offline", name=name)
            self._log_event("partage", text)
            self.statusBar().showMessage(text)
            return
        self._queue_campaign_announce(
            encode_campaign(active["id"], active["name"]),
            inventory_after=False,
        )
        if self._pending_campaign_announce is None:
            self._share_watch = False
            text = t("journal_share_sent", name=name)
        else:
            self._share_watch = True
            text = t("journal_share_queued", name=name)
        self._log_event("partage", text)
        self.statusBar().showMessage(text)
        log.info("Campagne annoncée %s (%s)", active["name"], active["id"])

    def _delete_campaign_dialog(self) -> None:
        log.info("Campagne UI: clic Effacer")
        active = self._store.active_campaign() or self._store.ensure_default_campaign()
        answer = QMessageBox.question(
            self,
            t("dialog_campaign_delete_confirm_title"),
            t("dialog_campaign_delete_confirm_body", name=active['name']),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._delete_active_campaign()

    def _delete_active_campaign(self) -> None:
        active = self._store.active_campaign() or self._store.ensure_default_campaign()
        removed_name = active["name"]
        removed_id = active["id"]
        self._inventory_rest.clear()
        self._sync.clear_outbound()
        self._fetch = None
        self._fetch_line = ""
        self._peers = PeerSyncBook()
        self._join.clear()
        self._join_payload = None
        nxt = self._store.delete_campaign(removed_id)
        self._refresh_campaign_combo()
        self._push_tactical()
        self._refresh_heard_columns()
        self._refresh_fetch()
        log.info(
            "Campagne effacée %s (%s) → active %s (%s)",
            removed_name,
            removed_id,
            nxt["name"],
            nxt["id"],
        )
        self.statusBar().showMessage(t("dialog_campaign_deleted", removed=removed_name, active=nxt['name']))
        self.link_label.setText(t("status_campaign_colon", name=nxt['name']))
        if self._link == "on":
            self._sync.arm_inventory(20)
            self._queue_campaign_announce(
                encode_campaign(nxt["id"], nxt["name"]),
                inventory_after=True,
            )

    def _apply_campaign_view(self) -> None:
        """Carte / sync UI = objets de la campagne active seulement (rien n'est effacé en base)."""
        # Vider d'abord le calque pour éviter que l'ancienne campagne reste affichée.
        self._map_js("setTactical([])")
        self._push_tactical()
        self._mission.clear_primary_trace()
        self._mission.clear_all_crumbs()
        self._mission.replay_on = False
        self.mission_replay.blockSignals(True)
        self.mission_replay.setChecked(False)
        self.mission_replay.blockSignals(False)
        self.mission_replay_slider.hide()
        self._mission_push_traces()
        self._mission_refresh_banner()
        self._refresh_heard_columns()
        self._refresh_fetch()

    def _activate_campaign(
        self,
        campaign_id: str,
        name: str,
        *,
        announce: bool,
        confirm: bool,
        source: str = "",
        recover: bool = False,
    ) -> bool:
        """Bascule la campagne active : filtre affichage/TX, objets conservés par campagne."""
        active = self._store.active_campaign() or {}
        target_id = str(campaign_id or "").strip()
        label = (name or "").strip() or str(active.get("name") or "Campagne")
        if not target_id:
            return False
        if target_id == active.get("id"):
            if label and label != active.get("name"):
                self._store.upsert_campaign(target_id, label)
                self._refresh_campaign_combo()
            self._apply_campaign_view()
            return True
        if confirm and (self._store.has_tactical_work() or self._sync.has_outbound()):
            who = source or t("source_mesh")
            answer = QMessageBox.question(
                self,
                t("dialog_campaign_switch_confirm_title"),
                t("dialog_campaign_switch_confirm_body", who=who, label=label),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if int(answer) != int(QMessageBox.StandardButton.Yes):
                log.info("Campagne: bascule refusée (%s)", label)
                return False
        # Stop TX / pending de l'ancienne vue — ne pas supprimer les objets en base.
        self._inventory_rest.clear()
        self._sync.clear_outbound()
        self._fetch = None
        self._fetch_line = ""
        self._peers = PeerSyncBook()
        self._join.clear()
        self._join_payload = None
        switched = self._store.set_active_campaign(target_id, name=label, raz=True)
        self._refresh_campaign_combo()
        self._apply_campaign_view()
        shown = len(self._store.tactical_objects())
        log.info(
            "Campagne active → %s (%s) objets_visibles=%s",
            switched["name"],
            switched["id"],
            shown,
        )
        display_name = campaign_label(switched["name"])
        self.statusBar().showMessage(
            t("campaign_active", name=display_name, count=shown)
        )
        self.link_label.setText(t("status_campaign_colon", name=display_name))
        if recover:
            self._schedule_join_recovery(switched["id"], switched["name"])
        elif self._link == "on":
            self._sync.arm_inventory(20)
            if announce:
                # Annonce AVANT inventaire (sinon quota EU mange le 0x09).
                self._queue_campaign_announce(
                    encode_campaign(switched["id"], switched["name"]),
                    inventory_after=True,
                )
            else:
                self._send_truth(reason="campaign_switch")
        return True

    def _queue_campaign_announce(self, payload: bytes, *, inventory_after: bool) -> None:
        """Tente l'annonce 0x09 ; si quota → file prioritaire au tic (~5 s)."""
        if inventory_after:
            self._pending_inventory_after_announce = True
        if self._link == "on" and self._sync.can_emit():
            if self._emit_tactical(payload, reason="campaign_switch"):
                self._pending_campaign_announce = None
                if self._pending_inventory_after_announce:
                    self._pending_inventory_after_announce = False
                    self._sync.arm_inventory(0)
                return
        self._pending_campaign_announce = bytes(payload)
        log.info("Annonce campagne différée (quota) — prioritaire au prochain tic")

    def _peer_on_active_campaign(self, source: str, *, allow_unknown: bool = False) -> bool:
        """True si le voisin est sur la campagne active.

        ``allow_unknown`` : campagne pas encore annoncée → sync_req seulement.
        Inventaire heal et objets : strict (connue + identique). Le mapping
        vient de 0x09 ou d'un truth concordant (évite de jeter les objets si
        l'annonce a été mangée par le quota).
        """
        active = self._store.active_campaign() or {}
        active_id = str(active.get("id") or "")
        if not active_id or not source:
            return False
        known = self._peer_campaign.get(source)
        if known is None:
            return bool(allow_unknown)
        return known == active_id

    def _bind_frame_handlers(self) -> None:
        """OCP : nouveau type de trame = register ici, pas un if dans l'UI."""
        self._frames.register("node_status", self._frame_node_status)
        self._frames.register("offer", self._frame_offer)
        self._frames.register("ack", self._frame_ack)
        self._frames.register("sync", self._frame_sync)
        self._frames.register("inventory", self._frame_inventory)
        self._frames.register("truth", self._frame_truth)

    def _frame_truth(self, info: dict) -> None:
        """Digest 0x0F : aligné → stop retry ; divergent → push/pull/inventaire selon tailles."""
        source = str(info.get("source_id") or "")
        if source and not self._node_on_active_channel(source):
            return
        local = self._local_truth_digest()
        if local is None:
            return
        remote_id = str(info.get("campaign_id") or "")
        if remote_id != local.get("campaign_id"):
            log.info(
                "RX truth ignoré peer=%s (campagne %s ≠ active)",
                source or "?",
                (remote_id or "?")[:8],
            )
            return
        # Truth concordant = pair sur la campagne active (même sans 0x09 reçu).
        if source and remote_id:
            prev = self._peer_campaign.get(source)
            self._peer_campaign[source] = remote_id
            if prev != remote_id:
                log.info(
                    "Campagne pair %s → %s (via truth)",
                    source,
                    remote_id[:8],
                )
        known = self._store.tactical_known()
        status = self._peers.note_truth(source, info, local, known)
        self._refresh_heard_columns()
        log.info(
            "RX truth peer=%s status=%s remote_crc=%08x local_crc=%08x alive=%s/%s",
            source or "?",
            status,
            int(info.get("set_crc") or 0),
            int(local.get("set_crc") or 0),
            info.get("alive_count"),
            local.get("alive_count"),
        )
        if status == TRUTH_DIVERGED:
            self._react_truth_diverged(source, info, local)
        elif status == TRUTH_ALIGNED:
            confirmed = self._sync.confirm_all_pending()
            if confirmed:
                self._store.remember_display(self._sync.acked_marks())
                log.info(
                    "Truth aligned peer=%s → %s pending marqué(s) ACK (plus de retry)",
                    source or "?",
                    confirmed,
                )
            self._refresh_mesh_align_chip()
            self._push_tactical()

    def _frame_node_status(self, info: dict) -> None:
        source = str(info.get("source_id") or "")
        try:
            channel = int(info.get("channel") or 0)
        except (TypeError, ValueError):
            channel = 0
        self._telemetry.apply_peer_status(source, info, channel)

    def _frame_offer(self, info: dict) -> None:
        source = str(info.get("source_id") or "")
        expected = {node_id for node_id, _short in (self._fetch.known if self._fetch else self._known_peers())}
        if expected and source and source not in expected:
            return
        sending = int(info.get("sending") or 0)
        total = int(info.get("total") or 0)
        got = 0
        if self._fetch is not None:
            self._fetch.on_offer(source, self._short_for(source), sending, total=total)
            offer = self._fetch.offers.get(source) or {}
            got = int(offer.get("got") or 0)
            self._refresh_fetch()
        self._peers.note_offer(source, sending, got, total=total or None)
        # Autre soigneur actif → on ne lance pas un second catch-up truth.
        if source and source != self._my_id:
            self._foreign_offer_until = time.monotonic() + TRUTH_FOREIGN_OFFER_SUPPRESS_S
            # Transfert annoncé → inutile de rejouer un truth_pull inventaire.
            self._pending_truth_pull = False
            log.info(
                "Offer voisin %s → suppress push/pull %.0fs",
                source,
                TRUTH_FOREIGN_OFFER_SUPPRESS_S,
            )
        self._refresh_heard_columns()

    def _frame_ack(self, info: dict) -> None:
        source = str(info.get("source_id") or "")
        kind = info.get("kind") or ""
        object_id = int(info.get("object_id") or 0)
        crc = int(info.get("crc") or 0) & 0xFFFFFFFF
        accepted = self._acks.note_peer_display_ack(kind, object_id, crc)
        if source and self._node_on_active_channel(source):
            self._peers.note_ack(source, kind, object_id, self._store.tactical_known())
            self._refresh_heard_columns()
        if accepted:
            self._store.remember_display([(kind, object_id, crc)])
            self._push_tactical()
            word, _accord = _kind_label(kind)
            notice = t("notice_object_displayed", word=word, id=object_id)
            self.statusBar().showMessage(notice)
            self.link_label.setText(notice)
            log.info("ACK affichage %s#%s from=%s", kind or "?", object_id, source or "?")
        else:
            why = self._sync.ack_reject_reason(kind, object_id, crc)
            log.warning(
                "ACK ignoré %s#%s from=%s why=%s",
                kind or "?",
                object_id,
                source or "?",
                why or "?",
            )

    def _frame_sync(self, info: dict) -> None:
        source = str(info.get("source_id") or "")
        try:
            packet_channel = int(info.get("channel") or 0)
        except (TypeError, ValueError):
            packet_channel = 0
        since = int(info.get("since") or 0)
        # Une demande explicite (bouton Récupérer, connect_sync) ne se jette jamais :
        # pas de garde « offer voisin » ici (elle ne concerne que les renvois
        # automatiques push/pull) ; si un transfert est en cours, on diffère la
        # demande au prochain tic libre au lieu de la perdre.
        if self._sync.has_catchup_in_flight():
            self._pending_sync_req = (since, packet_channel)
            log.info(
                "RX sync_req since=%s from=%s → différé (catch-up/heal en cours)",
                since,
                source or "?",
            )
            return
        self._answer_sync_req(since, packet_channel, source)

    def _answer_sync_req(self, since: int, packet_channel: int, source: str = "") -> None:
        """Répond à une demande de sync : offer + catch-up pacé, sur le canal de la demande."""
        replies = self._sync.catch_up(
            since,
            self._store.tactical_known(),
            packet_channel,
        )
        offer = self._sync.take_offer()
        log.info(
            "RX sync_req since=%s from=%s → offer=%s immédiat=%s catch-up fileté",
            since,
            source or "?",
            offer is not None,
            len(replies),
        )
        if offer is not None:
            if not self._emit_tactical(offer, packet_channel, reason="offer"):
                self._pending_offer = (offer, packet_channel, "offer")
            self._sync.defer_heal(replies)
        else:
            for payload, used in replies:
                self._emit_tactical(payload, used, reason="catch_up")

    def _frame_inventory(self, info: dict) -> None:
        source = str(info.get("source_id") or "")
        try:
            packet_channel = int(info.get("channel") or 0)
        except (TypeError, ValueError):
            packet_channel = 0
        if source and not self._node_on_active_channel(source):
            return
        known = self._store.tactical_known()
        items = info.get("items") or []
        self._peers.note_inventory(source, items, known)
        self._refresh_heard_columns()
        # Heal strict : mapping connu + même campagne (pas d'inconnu — évite heal
        # vers un pair qui a changé de campagne sans 0x09 encore reçu).
        same_campaign = bool(source) and self._peer_on_active_campaign(source)
        if not same_campaign:
            log.info(
                "RX inventory count=%s from=%s (Envoyé OK, heal omis — campagne différente ou inconnue)",
                len(items),
                source or "?",
            )
            return
        resend, confirmed = self._sync.missing(items, known)
        if resend:
            self._peers.note_heal(source)
        log.info(
            "RX inventory count=%s from=%s resend=%s confirmed=%s",
            len(items),
            source or "?",
            len(resend),
            len(confirmed),
        )
        offer = self._sync.take_offer()
        if offer is not None:
            if not self._emit_tactical(offer, packet_channel, reason="offer"):
                self._pending_offer = (offer, packet_channel, "offer")
            self._sync.defer_heal(resend)
        elif resend:
            self._emit_tactical(resend[0][0], resend[0][1], reason="heal")
        if confirmed or resend:
            self._push_tactical()
        self._refresh_heard_columns()
        if confirmed:
            self.statusBar().showMessage(t("hint_objects_confirmed_peer"))

    def _on_tactical_sync(self, info: dict) -> None:
        source = info.get("source_id") or ""
        if source and source == self._my_id:
            return
        try:
            packet_channel = int(info.get("channel") or 0)
        except (TypeError, ValueError):
            packet_channel = 0
        if source:
            self._note_channel_presence(packet_channel, source)
        if not self._packet_on_active_channel(packet_channel):
            return
        frame = info.get("frame")
        if frame == "campaign":
            campaign_id = str(info.get("campaign_id") or "")
            name = str(info.get("name") or "").strip() or "Campagne"
            if not campaign_id:
                return
            resolved = self._store.upsert_campaign(campaign_id, name)
            if source:
                # Id canonique (réemploi par nom) pour le filtre campagne.
                self._peer_campaign[source] = resolved["id"]
                log.info(
                    "Campagne pair %s → %s (%s)",
                    source,
                    resolved["name"],
                    resolved["id"],
                )
            already_same = resolved["id"] == (self._store.active_campaign() or {}).get("id")
            self._activate_campaign(
                resolved["id"],
                resolved["name"],
                announce=False,
                confirm=True,
                recover=True,
                source=source or t("source_neighbor"),
            )
            # Déjà alignés : renvoyer l'inventaire (activate no-op ne le fait pas).
            if already_same and self._link == "on":
                self._send_truth(reason="campaign_peer_match")
            return
        # Inventaire / ACK / offre / truth : toujours traités (pastille Envoyé).
        # sync_req : OK si campagne inconnue (répondre avec nos objets) ; bloqué si différente.
        if frame == "sync" and source and not self._peer_on_active_campaign(source, allow_unknown=True):
            log.info(
                "Ignore tactique peer=%s frame=sync (campagne différente)",
                source,
            )
            return
        # OCP : nouveau kind = register sur FrameDispatcher, pas un if ici.
        if self._frames.dispatch(str(frame or ""), info):
            return

    def _selected_node_id(self) -> str:
        item = self.node_list.currentItem()
        if item is None:
            return ""
        return str(item.data(Qt.ItemDataRole.UserRole) or "")

    def _selected_node(self) -> dict | None:
        node_id = self._selected_node_id()
        return next((node for node in self._nodes if node["id"] == node_id), None)

    def _center_selected(self) -> None:
        node = self._selected_node()
        if node is None:
            self.link_label.setText(t("hint_choose_node_list"))
            return
        if node["latitude"] is None or node["longitude"] is None:
            self.link_label.setText(t("node_map_no_position"))
            return
        lat = float(node["latitude"])
        lon = float(node["longitude"])
        self.view.run_js(f"focusNode({lat:.7f}, {lon:.7f})")

    def _mission_pan(self) -> None:
        self._mission.pause_by_pan()
        self.mission_follow.setChecked(self._mission.follow_active)
        self._mission_refresh_banner()

    def _mission_set_lock(self, locked: bool) -> None:
        self._mission.lock = locked
        self.mission_lock.blockSignals(True)
        self.mission_lock.setChecked(locked)
        self.mission_lock.blockSignals(False)
        self._mission_push_chrome()
        self._mission.notice = t("notice_lock_released") if not locked else t("notice_map_locked")
        self._mission_refresh_banner()

    def _mission_toggle_follow(self, on: bool) -> None:
        if not on:
            self._mission.stop_follow()
            self._mission_refresh_banner()
            return
        node = self._selected_node()
        node_id = node["id"] if node else None
        has_gps = bool(node and node.get("latitude") is not None and node.get("longitude") is not None)
        notice = self._mission.start_follow(node_id, has_gps)
        self.mission_follow.blockSignals(True)
        self.mission_follow.setChecked(self._mission.follow_active)
        self.mission_follow.blockSignals(False)
        self.link_label.setText(notice)
        self._mission_tick(force=True)

    def _mission_resume(self) -> None:
        self._mission.resume()
        self._mission_tick(force=True)

    def _mission_toggle_trace(self, on: bool) -> None:
        self._mission.record_trace = bool(on)
        self._mission.notice = t("notice_trace_running") if on else t("notice_trace_paused")
        self._mission_refresh_banner()

    def _mission_clear_trace(self) -> None:
        self._mission.clear_primary_trace()
        self._mission_push_traces()
        self._mission_refresh_banner()

    def _mission_trace_to_route(self) -> None:
        points = [[lat, lon] for lat, lon in self._mission.primary.points]
        if len(points) < 2:
            self.link_label.setText(t("hint_trace_too_short"))
            return
        if len(points) > MAX_RECORD_POINTS:
            points = points[:MAX_RECORD_POINTS]
            self.link_label.setText(t("hint_trace_truncated", max=MAX_RECORD_POINTS))
        self._open_composer("route", points)

    def _mission_toggle_multi(self, on: bool) -> None:
        self._mission.multi_breadcrumb = bool(on)
        if not on:
            self._mission.clear_all_crumbs()
            self._mission_push_traces()
        self._mission.notice = t("notice_multi_traces_on") if on else t("notice_multi_traces_off")
        self._mission_refresh_banner()

    def _mission_toggle_alerts(self, on: bool) -> None:
        self._mission.alerts_on = bool(on)
        self._mission.alert_inside.clear()
        self._mission.alert_near.clear()
        self._mission.notice = t("notice_alerts_on") if on else t("notice_alerts_off")
        self._mission_refresh_banner()

    def _mission_rally(self) -> None:
        node = self._selected_node() or next((n for n in self._nodes if n.get("is_local")), None)
        if node is None or node.get("latitude") is None or node.get("longitude") is None:
            self.link_label.setText(t("hint_no_position_rally"))
            return
        object_id = self._next_tactical_id("waypoint")
        self._publish_tactical(
            "waypoint",
            object_id,
            RALLY_ICON,
            [[float(node["latitude"]), float(node["longitude"])]],
            "Rassemblement",
        )
        self.link_label.setText(t("notice_rally_point_emitted"))
        self._mission_refresh_banner()

    def _mission_toggle_night(self, on: bool) -> None:
        self._mission.night = bool(on)
        self._mission_push_chrome()
        self._mission_refresh_banner()

    def _mission_toggle_lock(self, on: bool) -> None:
        self._mission_set_lock(bool(on))

    def _on_replay_chrome(self, on: bool) -> None:
        self.mission_replay_slider.hide()

    def _mission_toggle_replay(self, on: bool) -> None:
        self._mission.replay_on = bool(on)
        if on and not self._mission.primary.points:
            self.link_label.setText(t("hint_no_trace_replay"))
            self.mission_replay.blockSignals(True)
            self.mission_replay.setChecked(False)
            self.mission_replay.blockSignals(False)
            self._mission.replay_on = False
            self.mission_replay_slider.hide()
            return
        self.mission_replay_slider.hide()
        self._mission_push_traces()
        self._mission_refresh_banner()

    def _mission_replay_scrub(self, value: int) -> None:
        self._mission.replay_ratio = max(0.0, min(1.0, value / 100.0))
        if self._mission.replay_on:
            self._mission_push_traces()

    def _mission_preload_tiles(self) -> None:
        bounds = self._mission_current_bounds()
        if bounds is None:
            self.link_label.setText(t("hint_activate_follow_gps"))
            return
        south, west, north, east = bounds
        payload = json.dumps(
            {"south": south, "west": west, "north": north, "east": east, "zoom": 14},
            ensure_ascii=True,
        )
        self._open_preload_dialog(payload)

    def _mission_push_chrome(self) -> None:
        # Le moteur conserve son état, mais aucun chrome Mission n'est exposé.
        self._map_js("setMissionChrome({})")

    def _mission_push_traces(self) -> None:
        # Les buffers restent alimentés dans le moteur, sans traces ni replay à l'écran.
        self._map_js("setMissionTraces({})")

    def _mission_ingest_positions(self) -> None:
        for node in self._nodes:
            lat, lon = node.get("latitude"), node.get("longitude")
            if lat is None or lon is None:
                continue
            self._mission.offer_position(
                node["id"],
                float(lat),
                float(lon),
                node["id"] in self._map_picks,
            )
        self._mission_push_traces()
        self._mission_check_alerts()

    def _mission_check_alerts(self) -> None:
        if not self._mission.alerts_on:
            return
        node = None
        if self._mission.follow_id:
            node = next((n for n in self._nodes if n["id"] == self._mission.follow_id), None)
        if node is None:
            node = next((n for n in self._nodes if n.get("is_local")), None)
        if node is None or node.get("latitude") is None or node.get("longitude") is None:
            return
        lat, lon = float(node["latitude"]), float(node["longitude"])
        zones = []
        points = []
        for item in self._store.tactical_objects():
            if item.get("deleted"):
                continue
            key = f"{item.get('kind')}:{item.get('object_id')}"
            pts = item.get("points") or []
            if item.get("kind") == "polygon" and len(pts) >= 3:
                zones.append((key, [(float(p[0]), float(p[1])) for p in pts]))
            elif item.get("kind") == "waypoint" and pts:
                points.append((key, float(pts[0][0]), float(pts[0][1])))
        _events, inside, near = evaluate_geo_alerts(
            lat,
            lon,
            zones,
            points,
            self._mission.alert_inside,
            self._mission.alert_near,
            self._mission.proximity_m,
        )
        self._mission.alert_inside = inside
        self._mission.alert_near = near
        # Les états inside/near restent calculés, sans alerte visuelle ou sonore Mission.

    def _mission_follow_point(self) -> tuple[float, float] | None:
        node_id = self._mission.follow_id or self._selected_node_id()
        node = next((n for n in self._nodes if n["id"] == node_id), None)
        if node is None or node.get("latitude") is None or node.get("longitude") is None:
            return None
        return float(node["latitude"]), float(node["longitude"])

    def _mission_visible_node_points(self) -> list[tuple[float, float]]:
        points = []
        for node in self._visible_map_nodes():
            if node.get("latitude") is None or node.get("longitude") is None:
                continue
            points.append((float(node["latitude"]), float(node["longitude"])))
        return points

    def _mission_tactical_points(self) -> list[tuple[float, float]]:
        points = []
        for item in self._store.tactical_objects():
            if item.get("deleted"):
                continue
            for pair in item.get("points") or []:
                try:
                    points.append((float(pair[0]), float(pair[1])))
                except (TypeError, ValueError, IndexError):
                    continue
        return points

    def _mission_current_bounds(self) -> tuple[float, float, float, float] | None:
        follow = self._mission_follow_point()
        packed = collect_mission_points(
            follow,
            self._mission_visible_node_points(),
            self._mission_tactical_points(),
        )
        return expand_bounds(packed)

    def _mission_tick(self, force: bool = False) -> None:
        if self._mission.follow_active and not self._mission.follow_paused:
            if force or self._mission.throttle_ready():
                bounds = self._mission_current_bounds()
                if bounds is not None:
                    # Bornes toujours calculées pour la logique, sans cadrage caméra Mission.
                    south, west, north, east = bounds
        self._mission_refresh_banner()

    def _mission_refresh_banner(self) -> None:
        node = None
        if self._mission.follow_id:
            node = next((n for n in self._nodes if n["id"] == self._mission.follow_id), None)
        age = None
        if node and node.get("last_heard"):
            try:
                age = max(0.0, time.time() - float(node["last_heard"]))
            except (TypeError, ValueError):
                age = None
        rally_dist = None
        speed = self._mission.primary.recent_speed_mps()
        follow = self._mission_follow_point()
        if follow is not None:
            for item in self._store.tactical_objects():
                if item.get("deleted") or int(item.get("icon") or 0) != RALLY_ICON:
                    continue
                pts = item.get("points") or []
                if not pts:
                    continue
                try:
                    rally_dist = haversine_m(follow[0], follow[1], float(pts[0][0]), float(pts[0][1]))
                except (TypeError, ValueError, IndexError):
                    continue
                break
        text = self._mission.banner(age, rally_dist, speed)
        if self._mission.notice:
            text = f"{text} · {self._mission.notice}"
        self.mission_status.setText(text)
        self.mission_status.setToolTip(text)

    def _load_history(self) -> None:
        kind, channel, peer = self._current_target()
        if kind == "node":
            rows = self._store.recent(peer_id=peer)
        else:
            rows = self._store.recent(channel=channel)
        self._show_messages(rows)

    def _show_messages(self, rows: list[dict]) -> None:
        self.log.clear()
        unread_ids = self._unread_msg_ids.get(self._current_key(), set())
        # Ordre décroissant : le plus récent en haut, légèrement surligné.
        for index, row in enumerate(reversed(rows)):
            item = QListWidgetItem()
            widget = self._message_widget(
                row, is_last=index == 0, unread=int(row["id"]) in unread_ids
            )
            item.setSizeHint(QSize(0, max(38, widget.sizeHint().height() + 4)))
            self.log.addItem(item)
            self.log.setItemWidget(item, widget)
        if self.log.count():
            self.log.scrollToTop()

    def _message_widget(self, row: dict, *, is_last: bool = False, unread: bool = False) -> QWidget:
        direction = row.get("direction") or "out"
        status = row.get("status") or ""
        tone = delivery_tone(status, direction)
        color = TONE_COLOR[tone]
        pal = palette()
        host = QWidget()
        host.setProperty("tone", tone)
        # Non lu : fond ambre + liseré accent (jamais la couleur seule : le badge
        # d'état et l'heure restent lisibles). Sinon dernier message légèrement surligné.
        if unread:
            host.setStyleSheet(
                f"background: {pal['msg_bg_unread']};"
                f"border-left: 3px solid {pal['accent']};"
            )
        else:
            host.setStyleSheet(
                f"background: {pal['msg_bg_last'] if is_last else pal['msg_bg']};"
            )
        layout = QVBoxLayout(host)
        layout.setContentsMargins(6, 0, 6, 0)
        layout.setSpacing(2)
        moment = datetime.fromtimestamp(row["ts"]).strftime("%H:%M")
        time_lbl = QLabel(f"[{moment}]")
        time_lbl.setStyleSheet(
            f"color: {pal['msg_time']}; background: transparent; border: 0; font-size: 11px;"
        )
        # Sortant : la cible est explicite (DM vers un nœud, ou canal). Entrant : l'expéditeur.
        if direction == "out":
            peer_id = str(row.get("peer_id") or "")
            who = (
                t("msg_to_dm", name=self._name_for(peer_id))
                if peer_id
                else t("msg_to_channel", channel=int(row.get("channel") or 0))
            )
        else:
            who = str(row.get("sender_name") or row.get("sender_id") or "?")
        who_lbl = QLabel(who)
        who_color = pal["msg_out"] if direction == "out" else pal["msg_in"]
        who_lbl.setStyleSheet(
            f"color: {who_color}; background: transparent; border: 0;"
            "font-weight: 700; font-size: 11px;"
        )
        content = str(row.get("text") or "")
        # Rangée d'en-tête : heure + auteur/cible + badge d'état (jamais coupé, à droite).
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(6)
        head.addWidget(time_lbl)
        head.addWidget(who_lbl, 1)
        ack_kind = row.get("ack_kind") or "mesh"
        detail = delivery_label(status, direction, ack_kind=ack_kind)
        # Badge d'état : icône + libellé texte + heure (jamais la couleur seule).
        arrow = "↓" if direction == "in" else "↑"
        glyph = delivery_glyph(status, direction, ack_kind=ack_kind)
        badge_text = f"{arrow} {glyph} {detail} {moment}"
        badge = QLabel(badge_text)
        badge.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        badge.setMinimumWidth(52)
        badge.setToolTip(f"{detail} — {moment}")
        badge.setStyleSheet(
            f"color: {color}; background: transparent; border: 0;"
            "font-weight: 800; font-size: 11px;"
        )
        head.addWidget(badge)
        # Rangée texte : pleine largeur, hauteur dynamique (jusqu'à 6 lignes).
        text = QLabel(content)
        text.setWordWrap(True)
        fm = text.fontMetrics()
        rect = fm.boundingRect(
            QRect(0, 0, 300, 10000),
            Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
            content,
        )
        lines = max(1, min(6, rect.height() // max(1, fm.height()) + 1))
        text.setFixedHeight(lines * fm.height() + 2)
        text.setToolTip(f"{format_message(row)} — {detail} [{moment}]")
        text.setStyleSheet(
            f"color: {pal['msg_text']}; background: transparent; border: 0; font-size: 13px;"
        )
        layout.addLayout(head)
        layout.addWidget(text)
        return host


    def _shows_current(self, channel: int, peer_id: str) -> bool:
        kind, current_channel, current_peer = self._current_target()
        if kind == "node":
            return peer_id == current_peer
        return peer_id == "" and channel == current_channel

    def _conversation_label(self, channel: int, peer_id: str) -> str:
        if peer_id:
            return self._name_for(peer_id)
        for item in self._channels:
            if item["index"] == channel:
                return item["name"]
        return t("label_channel_n", channel=channel)

    def _conversation_key(self, channel: int, peer_id: str) -> str:
        if peer_id:
            return f"node:{peer_id}"
        return f"channel:{int(channel)}"

    def _current_key(self) -> str:
        kind, channel, peer = self._current_target()
        return self._conversation_key(channel, peer if kind == "node" else "")

    def _paint_unread_marks(self) -> None:
        self.dest_combo.blockSignals(True)
        for index in range(self.dest_combo.count()):
            key = str(self.dest_combo.itemData(index) or "")
            base = self._dest_bases.get(key, "")
            count = self._unread.get(key, 0)
            text = f"● {count}  {base}" if count and base else base
            if text:
                self.dest_combo.setItemText(index, text)
                self.dest_combo.setItemData(index, text, Qt.ItemDataRole.ToolTipRole)
        self.dest_combo.blockSignals(False)
        self._update_window_title()
        self._update_tab_blink()

    def _pending_msg_count(self) -> int:
        return sum(len(ids) for ids in self._unread_msg_ids.values())

    def _update_tab_blink(self) -> None:
        """Onglet Messages clignotant tant que des messages non lus attendent
        et que l'onglet n'est pas affiché."""
        idx = self._side_tabs.indexOf(self._message_pane)
        if self._pending_msg_count() and self._side_tabs.currentIndex() != idx:
            if not self._tab_blink_timer.isActive():
                self._tab_blink_on = True
                self._tab_blink_timer.start()
            self._paint_tab_text(idx)
        else:
            self._tab_blink_timer.stop()
            self._tab_blink_on = False
            self._side_tabs.setTabText(idx, t("ui_tab_messages"))

    def _on_tab_blink(self) -> None:
        self._tab_blink_on = not self._tab_blink_on
        self._paint_tab_text(self._side_tabs.indexOf(self._message_pane))

    def _paint_tab_text(self, idx: int) -> None:
        base = t("ui_tab_messages")
        pending = self._pending_msg_count()
        if self._tab_blink_on and pending:
            self._side_tabs.setTabText(idx, f"{base} ●{pending}")
        else:
            self._side_tabs.setTabText(idx, base)

    def _note_unread_msg(self, row_id: int, channel: int, peer_id: str) -> None:
        key = self._conversation_key(channel, peer_id)
        self._unread_msg_ids.setdefault(key, set()).add(int(row_id))
        self._update_tab_blink()

    def _update_window_title(self) -> None:
        total = sum(self._unread.values())
        base = t("window_title_base", version=__version__)
        self.setWindowTitle(f"({total}) {base}" if total else base)

    def _refresh_alert(self) -> None:
        key = self._alert_key
        if not key or not self._unread.get(key):
            key = next((item for item, count in self._unread.items() if count), "")
            self._alert_key = key
        if not key:
            self.alert_host.hide()
            return
        who, text, where = self._unread_note.get(key, ("?", "", ""))
        preview = " ".join(text.split())
        if len(preview) > 72:
            preview = preview[:69] + "…"
        pending = sum(1 for count in self._unread.values() if count)
        suffix = t("alert_conversations_suffix", count=pending) if pending > 1 else ""
        count = self._unread.get(key, 0)
        times = f" ({count})" if count > 1 else ""
        self.alert_label.setText(t("alert_message_from", who=who, times=times, preview=preview, where=where, suffix=suffix))
        self.alert_host.show()

    def _raise_message_alert(
        self, channel: int, peer_id: str, who: str, text: str, where: str
    ) -> None:
        key = self._conversation_key(channel, peer_id)
        self._unread[key] = self._unread.get(key, 0) + 1
        self._unread_note[key] = (who, text, where)
        self._alert_key = key
        self._log_event("message", t("event_message_text", who=who, where=where, text=text[:80]))
        self._refresh_alert()
        self._paint_unread_marks()
        QApplication.alert(self, 0)
        QApplication.beep()

    def _clear_unread(self, key: str) -> None:
        if not key:
            return
        self._unread.pop(key, None)
        self._unread_note.pop(key, None)
        self._unread_msg_ids.pop(key, None)
        if self._alert_key == key:
            self._alert_key = ""
        self._release_pulses(key)
        self._refresh_alert()
        self._paint_unread_marks()

    def _ensure_destination(self, key: str, where: str) -> None:
        if self.dest_combo.findData(key) >= 0:
            return
        base = t("label_node_prefix", name=where) if key.startswith("node:") else where
        self._dest_bases[key] = base
        self.dest_combo.addItem(base, key)
        self.dest_combo.setItemData(
            self.dest_combo.count() - 1, base, Qt.ItemDataRole.ToolTipRole
        )
        self._paint_unread_marks()

    def _open_alert(self) -> None:
        key = self._alert_key or next((item for item, count in self._unread.items() if count), "")
        if not key:
            self.alert_host.hide()
            return
        where = self._unread_note.get(key, ("", "", key))[2]
        self._ensure_destination(key, where)
        index = self.dest_combo.findData(key)
        if index < 0:
            return
        if self.dest_combo.currentIndex() == index:
            self._clear_unread(key)
            self._load_history()
            return
        self.dest_combo.setCurrentIndex(index)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            key = self._current_key()
            if self._unread.get(key):
                self._clear_unread(key)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not hasattr(self, "_fit_resize_timer"):
            self._fit_resize_timer = QTimer(self)
            self._fit_resize_timer.setSingleShot(True)
            self._fit_resize_timer.setInterval(80)
            self._fit_resize_timer.timeout.connect(self._ensure_panel_on_screen)
        self._fit_resize_timer.start()

    def _ensure_panel_on_screen(self) -> None:
        """Après resize fenêtre : garder le panneau visible + resync carte."""
        if not hasattr(self, "_mid_row"):
            return
        self._fit_side_splitter()

    def _append_message(self, row: dict) -> None:
        del row
        self._load_history()

    def _name_for(self, node_id: str) -> str:
        for node in self._nodes:
            if node["id"] == node_id:
                return node["short_name"] or node["long_name"] or node_id
        return node_id or "?"

    def _is_recent_echo(self, text: str) -> bool:
        now = time.monotonic()
        self._recent_out = [(body, moment) for body, moment in self._recent_out if now - moment < 15]
        return any(body == text for body, _moment in self._recent_out)

    def _send(self) -> None:
        if self._send_text(self.input.toPlainText()):
            self.input.clear()

    def _send_text(self, raw_text: str) -> bool:
        """Envoie un texte vers la cible courante. @return True si accepté (file TX)."""
        text = raw_text.strip()
        if not text:
            return False
        if len(text.encode("utf-8")) > MAX_MSG_BYTES:
            self.link_label.setText(
                t("composer_too_long", limit=MAX_MSG_BYTES)
            )
            return False
        if self._link != "on":
            self.link_label.setText(t("hint_send_impossible_connect"))
            return False
        kind, channel, peer = self._current_target()
        peer_id = peer if kind == "node" else ""
        ack_kind = "direct" if peer_id else "mesh"
        # Affichage immédiat : le fil radio peut être occupé (sync tactique / file TX).
        row = self._store.add(
            "out",
            self._my_id,
            t("label_me"),
            text,
            channel=channel,
            peer_id=peer_id,
            status=DELIVERY_PENDING,
            packet_id=0,
            ack_kind=ack_kind,
        )
        self._outbound_wait.append(int(row["id"]))
        self._recent_out.append((text, time.monotonic()))
        if peer_id:
            self._note_instr(peer_id, DELIVERY_PENDING, ack_kind, text)
        if self._shows_current(channel, peer_id):
            self._append_message(row)
        self.link_label.setText(t("hint_message_queued"))
        log.info(
            "UI Envoyer ch=%s peer=%s len=%s",
            channel,
            peer_id or "^all",
            len(text.encode("utf-8")),
        )
        self._worker.send_requested.emit(text, channel, peer_id)
        return True

    # ------------------------------ ordres rapides ------------------------------

    def _rebuild_quick_orders(self) -> None:
        """Reconstruit les gros boutons d'ordres rapides (6 à 8, configurables) en grille 3 colonnes."""
        while self._quick_layout.count():
            item = self._quick_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for index, order in enumerate(self._quick_orders):
            btn = QPushButton(order)
            btn.setMinimumHeight(34)
            btn.setToolTip(t("settings_quick_orders_tip"))
            btn.clicked.connect(lambda _checked=False, o=order: self._send_quick(o))
            self._quick_layout.addWidget(btn, index // 3, index % 3)
        self._update_quick_target()

    def _quick_target(self) -> tuple[str, int, str, str]:
        """Cible des ordres rapides : nœud sélectionné (DM) sinon TOUS (canal)."""
        node = self._selected_node()
        if node and not node.get("is_local"):
            name = str(node.get("short_name") or node.get("long_name") or node["id"])
            return "node", int(self._active_channel()), str(node["id"]), t("quick_target_node", name=name)
        channel = self._active_channel()
        return "channel", channel, "", t("quick_target_all")

    def _update_quick_target(self) -> None:
        _kind, _channel, _peer, label = self._quick_target()
        self.quick_target.setText(label)

    def _send_quick(self, order: str) -> None:
        """Envoi en un tap vers le nœud sélectionné ou TOUS (confirmation si groupé)."""
        order = (order or "").strip()
        if not order:
            return
        if self._link != "on":
            self.link_label.setText(t("quick_need_link"))
            return
        kind, channel, peer, label = self._quick_target()
        if kind == "channel":
            ch_name = next(
                (str(c.get("name")) for c in self._channels if int(c.get("index") or 0) == channel),
                t("label_channel_n", channel=channel),
            )
            answer = QMessageBox.question(
                self,
                t("quick_confirm_title"),
                t("quick_confirm_body", order=order, channel=ch_name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.statusBar().showMessage(t("quick_cancelled"), 3000)
                return
            # aligne le composeur sur le canal pour que l'envoi parte bien à TOUS
            key = f"channel:{channel}"
            index = self.dest_combo.findData(key)
            if index >= 0:
                self.dest_combo.setCurrentIndex(index)
        else:
            # aligne la conversation sur le nœud ciblé pour voir l'ordre partir
            key = f"node:{peer}"
            self._ensure_destination(key, self._name_for(peer))
            index = self.dest_combo.findData(key)
            if index >= 0:
                self.dest_combo.setCurrentIndex(index)
        if self._send_text(order):
            self.statusBar().showMessage(t("quick_sent", order=order, target=label), 4000)

    def _on_send_failed(self, message: str) -> None:
        if self._outbound_wait:
            row_id = self._outbound_wait.popleft()
            row = self._store.update_message(
                row_id,
                status=f"{DELIVERY_FAIL}:radio",
            )
            if row is not None:
                self._refresh_if_visible(row)
        self.link_label.setText(message)

    def _on_message_out(self, info: dict) -> None:
        text = info.get("text") or ""
        channel = int(info.get("channel") or 0)
        peer_id = info.get("peer_id") or ""
        packet_id = int(info.get("packet_id") or 0)
        ack_kind = info.get("ack_kind") or ("direct" if peer_id else "mesh")
        name = info.get("sender_name") or t("label_me")
        # Le paquet vient d'être émis sur l'air : état « envoyé » (l'accusé suivra).
        status = DELIVERY_SENT
        row = None
        if self._outbound_wait:
            row_id = self._outbound_wait.popleft()
            row = self._store.update_message(
                row_id,
                packet_id=packet_id,
                status=status,
                ack_kind=ack_kind,
                sender_name=name,
            )
            if peer_id:
                self._note_instr(peer_id, DELIVERY_SENT, ack_kind, text)
        if row is None:
            # Envoi hors UI (tests / ancien chemin) : historiser comme avant.
            self._recent_out.append((text, time.monotonic()))
            row = self._store.add(
                "out",
                self._my_id,
                name,
                text,
                channel=channel,
                peer_id=peer_id,
                status=status,
                packet_id=packet_id,
                ack_kind=ack_kind,
            )
            if self._shows_current(channel, peer_id):
                self._append_message(row)
            self.input.clear()
        if packet_id:
            self._arm_ack_timer(packet_id)
        if row is not None:
            self._refresh_if_visible(row)
        if self.link_label.text().startswith(t("hint_message_queued")):
            self.link_label.setText(t("hint_message_sent"))

    def _arm_ack_timer(self, packet_id: int) -> None:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda pid=packet_id: self._delivery_timeout(pid))
        self._ack_timers[packet_id] = timer
        # Délai « sans accusé » réglable (Outils → Réglages, défaut 60 s).
        timer.start(self._ack_timeout_s * 1000)

    def _delivery_timeout(self, packet_id: int) -> None:
        self._ack_timers.pop(packet_id, None)
        current = self._store.find_packet(packet_id)
        if current is None or current.get("status") not in (DELIVERY_PENDING, DELIVERY_SENT):
            return
        row = self._store.set_status(packet_id, DELIVERY_TIMEOUT)
        self._refresh_if_visible(row)
        # Alerte opérateur sans action requise : badge nœud + barre de statut + journal.
        if row is not None:
            peer_id = row.get("peer_id") or ""
            who = self._name_for(peer_id) if peer_id else t("msg_to_channel", channel=int(row.get("channel") or 0))
            text = str(row.get("text") or "")
            notice = t("alert_noack_timeout", node=who, text=text[:60], s=self._ack_timeout_s)
            if peer_id:
                self._note_instr(peer_id, DELIVERY_TIMEOUT, row.get("ack_kind") or "mesh", text)
            self.statusBar().showMessage(notice, 8000)
            log.warning("%s", notice)
            self._log_event("sans accusé", notice)

    def _on_delivery(self, info: dict) -> None:
        packet_id = int(info.get("packet_id") or 0)
        current = self._store.find_packet(packet_id)
        previous = (current or {}).get("status") or ""
        kind = (current or {}).get("ack_kind") or "mesh"
        if _delivery_base_status(previous) in (DELIVERY_OK, DELIVERY_HEARD):
            return
        reason = info.get("reason") or ""
        if reason == "DUTY_CYCLE_LIMIT":
            until = self._sync.note_duty_cycle()
            rem = int(max(0.0, until - time.monotonic()))
            profile = self._sync.radio_profile().label
            notice = t("notice_duty_cycle_hold", seconds=rem)
            log.info(
                "Duty cycle hold %ss profile=%s — pause TX tactique (retry/heal/offer/inventory)",
                rem,
                profile,
            )
            self.link_label.setText(notice)
            self.statusBar().showMessage(notice)
        if info.get("matched"):
            state = "ok"
        elif reason:
            state = "nak"
        elif kind == "direct":
            state = "relayed"
        else:
            state = "heard"
        if state == "relayed" and _delivery_base_status(previous) == DELIVERY_NAK:
            return
        if state == "nak" and reason:
            stored = f"{DELIVERY_NAK}:{reason}"
        elif state == "fail" and reason:
            stored = f"{DELIVERY_FAIL}:{reason}"
        else:
            stored = {
                "ok": DELIVERY_OK,
                "heard": DELIVERY_HEARD,
                "pending": DELIVERY_PENDING,
                "timeout": DELIVERY_TIMEOUT,
                "relayed": DELIVERY_RELAYED,
            }.get(state, state)
        row = self._store.set_status(packet_id, stored)
        if state != "relayed":
            timer = self._ack_timers.pop(packet_id, None)
            if timer is not None:
                timer.stop()
        self._refresh_if_visible(row)
        # Badge d'instruction par destinataire : DM → le nœud ciblé ; canal → le nœud accusant.
        if row is not None:
            peer_id = row.get("peer_id") or ""
            text = str(row.get("text") or "")
            if peer_id:
                self._note_instr(peer_id, stored, kind, text)
            elif info.get("from_id"):
                self._note_instr(str(info["from_id"]), DELIVERY_HEARD, "mesh", text)
            if state == "nak" or state == "fail":
                who = self._name_for(peer_id) if peer_id else t("msg_to_channel", channel=int(row.get("channel") or 0))
                reason_txt = reason or str(info.get("reason") or "")
                notice = t("alert_nak", node=who, reason=reason_txt)
                self.statusBar().showMessage(notice, 8000)
                log.warning("%s", notice)
                self._log_event("échec", notice)

    def _note_instr(self, node_id: str, status: str, ack_kind: str, text: str = "") -> None:
        """Mémorise l'état de la dernière instruction pour un nœud et rafraîchit badges + carte."""
        if not node_id:
            return
        self._last_instr[node_id] = {
            "status": status,
            "at": time.time(),
            "ack_kind": ack_kind,
            "text": text,
        }
        self._refresh_instr_badges()
        self._refresh_alerts()

    def _refresh_instr_badges(self) -> None:
        """Rebind des cartes nœuds visibles (badge instruction) + push carte."""
        if self.node_list.count():
            for row in range(self.node_list.count()):
                card = self._node_card_at(row)
                if card is None:
                    continue
                node = next((item for item in self._nodes if item.get("id") == card.node_id), None)
                if node is not None:
                    self._write_node_card(row, node)
        self._push_nodes()

    def _refresh_if_visible(self, row: dict | None) -> None:
        if row is None:
            return
        if self._shows_current(int(row.get("channel") or 0), row.get("peer_id") or ""):
            self._load_history()

    def _sender_located(self, node_id: str) -> bool:
        for node in self._nodes:
            if node.get("id") == node_id:
                return node.get("latitude") is not None and node.get("longitude") is not None
        return False

    def _pulse_node(self, node_id: str, hold_key: str | None) -> None:
        if not node_id or not self._sender_located(node_id):
            return
        if hold_key:
            self._pulse_hold.setdefault(hold_key, set()).add(node_id)
            timer = self._pulse_timers.pop(node_id, None)
            if timer is not None:
                timer.stop()
                timer.deleteLater()
        elif any(node_id in ids for ids in self._pulse_hold.values()):
            return
        else:
            self._arm_short_pulse(node_id)
        self._push_nodes()
        if not self._map_ready:
            return
        hold = "true" if hold_key else "false"
        self.view.run_js(f"pulseNode({json.dumps(node_id)}, {hold})")

    def _arm_short_pulse(self, node_id: str) -> None:
        timer = self._pulse_timers.get(node_id)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda nid=node_id: self._end_short_pulse(nid))
            self._pulse_timers[node_id] = timer
        timer.start(9_000)

    def _end_short_pulse(self, node_id: str) -> None:
        timer = self._pulse_timers.pop(node_id, None)
        if timer is not None:
            timer.deleteLater()
        if any(node_id in ids for ids in self._pulse_hold.values()):
            return
        if self._map_ready:
            self.view.run_js(f"stopPulse({json.dumps(node_id)})")
        self._push_nodes()

    def _release_pulses(self, key: str) -> None:
        ids = self._pulse_hold.pop(key, set())
        if not ids:
            return
        still = {node_id for held in self._pulse_hold.values() for node_id in held}
        still.update(self._pulse_timers)
        stop = sorted(node_id for node_id in ids if node_id not in still)
        if stop and self._map_ready:
            self.view.run_js(f"stopPulses({json.dumps(stop)})")
        self._push_nodes()

    def _reapply_pulses(self) -> None:
        if not self._map_ready:
            return
        held = {node_id for ids in self._pulse_hold.values() for node_id in ids}
        for node_id in held | set(self._pulse_timers):
            hold = "true" if node_id in held else "false"
            self.view.run_js(f"pulseNode({json.dumps(node_id)}, {hold})")

    def _on_message_in(self, packet: dict) -> None:
        text = packet.get("text") or ""
        sender = packet.get("from_id") or ""
        if sender and sender == self._my_id and self._is_recent_echo(text):
            return
        channel = int(packet.get("channel") or 0)
        peer_id = peer_for_packet(sender, packet.get("to_id") or "", self._my_id)
        if sender and not peer_id:
            self._note_channel_presence(channel, sender)
        # Canal texte hors actif : historiser seulement si DM ; sinon ignorer l'UI carte/liste.
        if not peer_id and not self._packet_on_active_channel(channel):
            row = self._store.add(
                "in",
                sender,
                self._name_for(sender),
                text,
                channel=channel,
                peer_id=peer_id,
            )
            self._note_unread_msg(int(row["id"]), channel, peer_id)
            return
        row = self._store.add(
            "in",
            sender,
            self._name_for(sender),
            text,
            channel=channel,
            peer_id=peer_id,
        )
        self._note_unread_msg(int(row["id"]), channel, peer_id)
        who = self._name_for(sender)
        where = self._conversation_label(channel, peer_id)
        if self._shows_current(channel, peer_id):
            self._append_message(row)
            self._pulse_node(sender, None)
            # Onglet Messages déjà ouvert sur cette conversation : le message est
            # affiché (surligné) → plus rien en attente.
            if self._side_tabs.currentWidget() is self._message_pane:
                key = self._conversation_key(channel, peer_id)
                self._unread_msg_ids.get(key, set()).discard(int(row["id"]))
                self._clear_unread(key)
            if not self.isActiveWindow():
                QApplication.alert(self, 0)
                QApplication.beep()
                self.statusBar().showMessage(t("alert_message_on", who=who, where=where))
        else:
            self._raise_message_alert(channel, peer_id, who, text, where)
            self._pulse_node(sender, self._conversation_key(channel, peer_id))
            self.statusBar().showMessage(t("alert_message_on", who=who, where=where))
        if not peer_id and channel == self._active_channel():
            self._push_nodes()
        self._show_map_message(sender, who, text)

    def _tile_prefs_path(self) -> Path:
        return self._data_path / "tile_cache.json"

    def _settings_path(self) -> Path:
        return self._data_path / "settings.json"

    def _load_settings(self) -> dict:
        """Réglages opérateur persistés (data/settings.json) — modifiables sans code."""
        try:
            raw = json.loads(self._settings_path().read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        except (OSError, ValueError, json.JSONDecodeError):
            pass
        return {}

    def _save_settings(self) -> None:
        try:
            self._settings_path().write_text(
                json.dumps(self._settings, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            pass

    @staticmethod
    def _sanitize_quick_orders(raw) -> list[str]:
        """6 à 8 ordres non vides ; complète/tronque depuis les défauts."""
        items = [str(x).strip() for x in (raw or []) if str(x).strip()]
        if not items:
            return list(DEFAULT_QUICK_ORDERS)
        items = items[:8]
        while len(items) < 6:
            nxt = next((o for o in DEFAULT_QUICK_ORDERS if o not in items), None)
            if nxt is None:
                break
            items.append(nxt)
        return items

    def _save_ack_timeout_s(self, seconds: int) -> None:
        self._ack_timeout_s = min(3600, max(5, int(seconds)))
        self._settings["ack_timeout_s"] = self._ack_timeout_s
        self._save_settings()

    def _show_settings_dialog(self) -> None:
        """Réglages opérateur (délai sans accusé, ordres rapides) — sans toucher au code."""
        dialog = QDialog(self)
        dialog.setWindowTitle(t("settings_title"))
        dialog.resize(420, 360)
        root = QVBoxLayout(dialog)
        form = QFormLayout()
        spin = QSpinBox(dialog)
        spin.setRange(5, 3600)
        spin.setSingleStep(5)
        spin.setValue(self._ack_timeout_s)
        spin.setSuffix(" s")
        spin.setToolTip(t("settings_ack_timeout_tip"))
        form.addRow(t("settings_ack_timeout"), spin)
        silent_spin = QSpinBox(dialog)
        silent_spin.setRange(1, 180)
        silent_spin.setValue(self._silent_min)
        silent_spin.setSuffix(" min")
        form.addRow(t("settings_silent_min"), silent_spin)
        battery_spin = QSpinBox(dialog)
        battery_spin.setRange(5, 100)
        battery_spin.setValue(self._battery_pct)
        battery_spin.setSuffix(" %")
        form.addRow(t("settings_battery_pct"), battery_spin)
        root.addLayout(form)
        orders_label = QLabel(t("settings_quick_orders"))
        orders_label.setToolTip(t("settings_quick_orders_tip"))
        orders_edit = QPlainTextEdit(dialog)
        orders_edit.setPlainText("\n".join(self._quick_orders))
        orders_edit.setToolTip(t("settings_quick_orders_tip"))
        root.addWidget(orders_label)
        root.addWidget(orders_edit, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        root.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._save_ack_timeout_s(spin.value())
            self._silent_min = silent_spin.value()
            self._battery_pct = battery_spin.value()
            self._settings["silent_min"] = self._silent_min
            self._settings["battery_pct"] = self._battery_pct
            orders = self._sanitize_quick_orders(orders_edit.toPlainText().splitlines())
            self._quick_orders = orders
            self._settings["quick_orders"] = orders
            self._save_settings()
            self._rebuild_quick_orders()
            self._refresh_alerts()
            self._rebuild_node_table()
            self.statusBar().showMessage(t("settings_saved"), 4000)
            log.info(
                "Réglages: sans accusé = %s s, silencieux = %s min, batterie < %s %%, %d ordres",
                self._ack_timeout_s, self._silent_min, self._battery_pct, len(orders),
            )

    def _load_tile_max_bytes(self) -> int:
        path = self._data_path / "tile_cache.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return clamp_max_bytes(int(raw.get("max_bytes", DEFAULT_MAX_BYTES)))
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            return DEFAULT_MAX_BYTES

    def _save_tile_max_bytes(self) -> None:
        path = self._tile_prefs_path()
        try:
            path.write_text(
                json.dumps({"max_bytes": self._tile_max_bytes}, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def _tile_cache_summary(self) -> str:
        used = self._tiles_port.used_bytes()
        count = sum(store.tile_count() for store in self._tile_stores.values())
        return t("status_tiles_summary", used=format_bytes(used), max=format_bytes(self._tile_max_bytes), count=count)

    def _tile_budget_stores(self) -> list[TileStore]:
        return list(self._tile_stores.values()) + list(self._overlay_stores.values())

    def _bind_tile_budget(self) -> None:
        for store in self._tile_stores.values():
            store.bind_shared_budget(self._tile_budget_stores, lambda: self._tile_max_bytes)

    def _port_set_tile_max_bytes(self, value: int) -> None:
        self._tile_max_bytes = clamp_max_bytes(int(value))
        for store in self._tile_stores.values():
            store.max_bytes = ABSOLUTE_MAX_BYTES
        enforce_shared_lru(self._tile_budget_stores(), self._tile_max_bytes)
        self._save_tile_max_bytes()

    def _port_clear_tile_stores(self) -> None:
        for store in self._tile_stores.values():
            store.clear()

    def _set_tile_max_mb(self, megabytes: int) -> None:
        self._tiles_port.set_max_bytes(int(megabytes) * 1024 * 1024)
        self.link_label.setText(t("status_cache_cap", mb=megabytes, summary=self._tile_cache_summary()))
        self.statusBar().showMessage(self._tile_cache_summary())

    def _clear_tile_cache(self) -> None:
        if self._preloading:
            self.link_label.setText(t("hint_wait_preload_end"))
            return
        reply = QMessageBox.question(
            self,
            t("dialog_cache_clear_confirm_title"),
            t("dialog_cache_clear_confirm_body"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        def work() -> None:
            before = self._tiles_port.used_bytes()
            self._tiles_port.clear()
            after = sum(store.used_bytes() for store in self._tile_stores.values())
            freed = max(0, before - after)
            QTimer.singleShot(
                0,
                lambda: self._on_tile_cache_cleared(freed),
            )

        threading.Thread(target=work, name="tile-clear", daemon=True).start()
        self.link_label.setText(t("status_cache_clearing"))

    def _on_tile_cache_cleared(self, freed: int) -> None:
        if not self._alive:
            return
        self.link_label.setText(t("status_cache_cleared", freed=format_bytes(freed), summary=self._tile_cache_summary()))
        if self._map_ready:
            self.view.run_js("redrawTiles()")

    def _show_tile_cache_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(t("dialog_cache_title"))
        dialog.resize(360, 220)
        root = QVBoxLayout(dialog)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        summary = QLabel(self._tile_cache_summary())
        summary.setWordWrap(True)
        root.addWidget(summary)
        help_line = QLabel(t("dialog_cache_help"))
        help_line.setWordWrap(True)
        root.addWidget(help_line)
        row = QHBoxLayout()
        for mb in (200, 300, 400, 500):
            btn = QPushButton(f"{mb} Mo")
            btn.clicked.connect(lambda _=False, value=mb: self._set_tile_max_mb(value))
            row.addWidget(btn)
        root.addLayout(row)
        buttons = QDialogButtonBox()
        prefetch = buttons.addButton(t("dialog_cache_prefetch_zone"), QDialogButtonBox.ButtonRole.ActionRole)
        clear = buttons.addButton(t("dialog_cache_clear_btn"), QDialogButtonBox.ButtonRole.DestructiveRole)
        close = buttons.addButton(QDialogButtonBox.StandardButton.Close)
        prefetch.clicked.connect(lambda: (dialog.accept(), self._ask_preload()))
        clear.clicked.connect(lambda: (dialog.accept(), self._clear_tile_cache()))
        close.clicked.connect(dialog.accept)
        root.addWidget(buttons)
        dialog.exec()

    def _prefetch_plan(self) -> dict[str, list[str]]:
        external = False
        if self._shown_basemap in self._tile_stores:
            external = self._tiles.is_external()
        return prefetch_targets(
            self._shown_basemap,
            self._overlays,
            self._hillshade_visible,
            external=external,
        )

    def _active_cache_key(self) -> str:
        layers: list[dict] = []
        shown = self._shown_basemap
        store = self._tile_stores.get(shown)
        if store is not None and store.is_external():
            layers.append({"kind": "local", "bytes": store.used_bytes()})
        else:
            layers.append(
                {
                    "kind": basemap_cache_kind(shown, external=False),
                    "bytes": store.used_bytes() if store is not None else 0,
                    "live_fills": True,
                }
            )
        for item in self._overlays:
            if not item.get("visible"):
                continue
            overlay = self._overlay_stores.get(str(item.get("id") or ""))
            layers.append({"kind": "local", "bytes": overlay.used_bytes() if overlay else 0})
        if self._hillshade_visible:
            dem = self._tile_stores.get(TERRARIUM_ID)
            layers.append(
                {
                    "kind": "prefetch",
                    "bytes": dem.used_bytes() if dem is not None else 0,
                    "live_fills": True,
                }
            )
        return active_cache_key(layers)

    def _refresh_sheet_cache(self) -> None:
        label = getattr(self, "_sheet_cache_label", None)
        if label is not None:
            label.setText(t(self._active_cache_key()))

    def _ask_preload(self) -> None:
        if self._preloading:
            return
        if not self._prefetch_plan()["network"]:
            external = (
                self._shown_basemap in self._tile_stores and self._tiles.is_external()
            )
            message = t("map_pmtiles_keep") if external else t("map_cache_live")
            self.statusBar().showMessage(message)
            return
        self.view.run_js("viewBounds()", self._open_preload_dialog)

    def _open_preload_dialog(self, payload) -> None:
        if self._preloading:
            return
        if not payload:
            self.link_label.setText(t("hint_map_not_ready"))
            return
        try:
            bounds = json.loads(payload)
        except (TypeError, json.JSONDecodeError):
            self.link_label.setText(t("hint_map_not_ready"))
            return
        dialog = PreloadDialog(bounds, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        south, west, north, east, zoom_min, zoom_max = dialog.selection()
        count = count_tiles(
            south, west, north, east, zoom_min, zoom_max, cap=MAX_PRELOAD_TILES + 1
        )
        reason = describe_preload(count)
        if reason:
            QMessageBox.information(self, t("dialog_preload_title"), reason)
            return
        coords = list(iter_tiles(south, west, north, east, zoom_min, zoom_max))
        self._start_preload(coords)

    def _start_preload(self, coords: list) -> None:
        stores: list[TileStore] = []
        for target in self._prefetch_plan()["network"]:
            store = self._tile_stores.get(target)
            if store is not None:
                stores.append(store)
        external = (
            self._shown_basemap in self._tile_stores and self._tiles.is_external()
        )
        if not stores:
            message = t("map_pmtiles_keep") if external else t("map_cache_live")
            self.statusBar().showMessage(message)
            return
        self._preloading = True
        self._cancel_preload = threading.Event()
        self._update_buttons()
        self._progress = QProgressDialog(
            t("dialog_preload_progress_label"),
            t("dialog_preload_cancel"),
            0,
            max(len(coords), 1),
            self,
        )
        self._progress.setWindowTitle(t("dialog_preload_title"))
        self._progress.setMinimumDuration(0)
        self._progress.setValue(0)
        self._progress.canceled.connect(self._cancel_preload.set)
        bridge = PreloadBridge(self)
        bridge.progress.connect(self._set_progress)
        bridge.finished.connect(self._finish_preload)
        self._preload_bridge = bridge

        def work() -> None:
            ok_all = True
            messages: list[str] = []
            for store in stores:
                ok, message = download_tiles(
                    store,
                    coords,
                    self._cancel_preload,
                    bridge.progress.emit,
                )
                messages.append(message)
                ok_all = ok_all and ok
                if self._cancel_preload.is_set() or not ok:
                    break
            bridge.finished.emit(ok_all, " · ".join(messages))

        self._preload_thread = threading.Thread(target=work, name="prechargement", daemon=True)
        self._preload_thread.start()

    def _set_progress(self, done: int, total: int) -> None:
        if self._progress is None:
            return
        self._progress.setMaximum(max(total, 1))
        self._progress.setValue(min(done, total))

    def _finish_preload(self, ok: bool, message: str) -> None:
        del ok
        if not self._alive:
            return
        if self._progress is not None:
            self._progress.reset()
            self._progress = None
        self._preloading = False
        self._update_buttons()
        enforce_shared_lru(self._tile_budget_stores(), self._tile_max_bytes)
        display_message = t(message) if message == "map_cache_live" else message
        self.link_label.setText(f"{display_message} · {self._tile_cache_summary()}")
        if self._map_ready:
            self.view.run_js("redrawTiles()")

    def _import_mbtiles(self) -> None:
        if self._preloading:
            self.link_label.setText(t("hint_wait_preload_import"))
            return
        if basemap_spec(self._shown_basemap).get("type") != "raster":
            QMessageBox.warning(self, t("map_import_basemap"), t("map_import_basemap_vector"))
            return
        path, _selected = QFileDialog.getOpenFileName(
            self,
            t("map_import_basemap"),
            str(Path.home()),
            t("map_filter_archives"),
        )
        if not path:
            return
        try:
            self._tiles.replace_with(Path(path))
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, t("map_import_basemap"), _archive_message(exc))
            return
        enforce_shared_lru(self._tile_budget_stores(), self._tile_max_bytes)
        # Le serveur local lit déjà self._tiles ; recentrer + invalider le cache.
        self._server.store = self._tiles
        self._push_basemap()
        focus = self._tiles.basemap_focus() or {}
        count = int(focus.get("tile_count") or self._tiles.tile_count())
        self.link_label.setText(
            t("status_basemap_imported_count", count=count)
            if count
            else t("status_basemap_imported")
        )
        if self._map_ready:
            bounds = focus.get("bounds") or {}
            if bounds:
                west = float(bounds["west"])
                south = float(bounds["south"])
                east = float(bounds["east"])
                north = float(bounds["north"])
                min_z = focus.get("minzoom")
                max_z = focus.get("maxzoom")
                min_js = "null" if min_z is None else str(int(min_z))
                max_js = "null" if max_z is None else str(int(max_z))
                self.view.run_js(
                    "focusImportedBasemap("
                    f"{west}, {south}, {east}, {north}, {min_js}, {max_js})"
                )
            else:
                self.view.run_js("redrawTiles()")

    def _basemap_credit(self) -> str:
        external = self._tiles.is_external()
        if external:
            credit = t("map_attr_local")
        else:
            credit = t(attribution_key(self._shown_basemap))
        if any(item.get("visible") for item in self._overlays) and not external:
            credit = credit + " · " + t("map_attr_local")
        if self._hillshade_visible:
            credit = credit + " · " + t("map_attr_hillshade")
        return credit

    def _hillshade_path(self) -> Path:
        return self._data_path / "hillshade.json"

    def _load_hillshade(self) -> None:
        path = self._hillshade_path()
        if not path.is_file():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeError, TypeError):
            return
        if not isinstance(raw, dict):
            return
        try:
            opacity = int(raw.get("opacity", 50))
        except (TypeError, ValueError):
            opacity = 50
        self._hillshade_visible = bool(raw.get("visible", False))
        self._hillshade_opacity = max(0, min(100, opacity))

    def _save_hillshade(self) -> None:
        try:
            self._hillshade_path().write_text(
                json.dumps(
                    {
                        "visible": bool(self._hillshade_visible),
                        "opacity": int(self._hillshade_opacity),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        except OSError:
            pass

    def _hillshade_spec(self) -> dict:
        return {
            "id": "hillshade",
            "kind": "hillshade",
            "visible": bool(self._hillshade_visible),
            "opacity": int(self._hillshade_opacity),
        }

    def _set_hillshade_visible(self, visible: bool) -> None:
        self._hillshade_visible = bool(visible)
        self._save_hillshade()
        self._push_overlays()
        self._push_basemap()
        self._refresh_sheet_cache()

    def _set_hillshade_opacity(self, opacity: int) -> None:
        self._hillshade_opacity = max(0, min(100, int(opacity)))
        self._save_hillshade()
        self._push_overlays()

    def _overlay_path(self, overlay_id: str) -> Path:
        return self._data_path / "overlays" / f"{overlay_id}.mbtiles"

    def _overlay_state_path(self) -> Path:
        return self._data_path / "overlays.json"

    def _load_overlays(self) -> None:
        path = self._overlay_state_path()
        if not path.is_file():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeError):
            return
        if not isinstance(raw, list):
            return
        for item in raw:
            if not isinstance(item, dict):
                continue
            overlay_id = str(item.get("id") or "")
            if not overlay_id.isalnum() or not overlay_id.isascii() or overlay_id.lower() != overlay_id:
                continue
            file = self._overlay_path(overlay_id)
            if not file.is_file():
                continue
            try:
                opacity = int(item.get("opacity", 100))
            except (TypeError, ValueError):
                opacity = 100
            store = TileStore(
                file,
                provider=OVERLAY_PROVIDER,
                max_bytes=ABSOLUTE_MAX_BYTES,
            )
            store.bind_shared_budget(self._tile_budget_stores, lambda: self._tile_max_bytes)
            self._overlay_stores[overlay_id] = store
            name = str(item.get("name") or "").strip()[:80]
            self._overlays.append(
                {
                    "id": overlay_id,
                    "name": name,
                    "visible": bool(item.get("visible", True)),
                    "opacity": max(0, min(100, opacity)),
                }
            )
        self._bind_tile_budget()

    def _save_overlays(self) -> None:
        payload = [
            {
                "id": item["id"],
                "name": item["name"],
                "visible": bool(item["visible"]),
                "opacity": int(item["opacity"]),
            }
            for item in self._overlays
        ]
        try:
            self._overlay_state_path().write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def _import_overlay_file(self, source: Path) -> None:
        overlay_id = uuid.uuid4().hex[:12]
        store = TileStore(
            self._overlay_path(overlay_id),
            provider=OVERLAY_PROVIDER,
            max_bytes=ABSOLUTE_MAX_BYTES,
        )
        store.replace_with(source)
        store.bind_shared_budget(self._tile_budget_stores, lambda: self._tile_max_bytes)
        self._overlay_stores[overlay_id] = store
        self._overlays.append(
            {
                "id": overlay_id,
                "name": source.stem.strip()[:80],
                "visible": True,
                "opacity": 100,
            }
        )
        enforce_shared_lru(self._tile_budget_stores(), self._tile_max_bytes)
        self._save_overlays()
        self._push_overlays()
        self._push_basemap()

    def _push_overlays(self) -> None:
        if not self._map_ready:
            return
        payload = [self._hillshade_spec()] + [
            {
                "id": item["id"],
                "visible": bool(item["visible"]),
                "opacity": int(item["opacity"]),
            }
            for item in self._overlays
        ]
        self.view.run_js("setOverlays(" + json.dumps(payload) + ")")

    def _set_overlay_visible(self, overlay_id: str, visible: bool) -> None:
        for item in self._overlays:
            if item["id"] == overlay_id:
                item["visible"] = bool(visible)
        self._save_overlays()
        self._push_overlays()
        self._push_basemap()
        self._refresh_sheet_cache()

    def _set_overlay_opacity(self, overlay_id: str, opacity: int) -> None:
        for item in self._overlays:
            if item["id"] == overlay_id:
                item["opacity"] = max(0, min(100, int(opacity)))
        self._save_overlays()
        self._push_overlays()

    def _refresh_basemap_button(self) -> None:
        self.basemap_button.setText(t(label_key(self._shown_basemap)))

    def _push_basemap(self) -> None:
        if not self._map_ready:
            return
        if self._shown_basemap == "ign-ortho":
            token = "sat"
        elif self._shown_basemap == "eox-cloudless":
            token = "eox"
        elif self._shown_basemap == "openfreemap":
            token = "ofm"
        else:
            token = "plan"
        self.view.run_js(
            "setBasemap("
            + json.dumps(token)
            + ","
            + json.dumps(self._basemap_credit(), ensure_ascii=True)
            + ")"
        )

    def _open_basemap_sheet(self) -> None:
        if self._preloading:
            return
        dialog = self._build_basemap_sheet()
        dialog.exec()
        self._sheet_cache_label = None

    def _build_basemap_sheet(self) -> QDialog:
        dialog = QDialog(self)
        dialog.setWindowTitle(t("map_choose_basemap"))
        dialog.setMinimumWidth(280)
        layout = QVBoxLayout(dialog)
        group = QButtonGroup(dialog)
        note = QLabel("")
        note.setWordWrap(True)
        # Le style global assombrit le dialogue sans règle QRadioButton :
        # le libellé reste noir sur fond noir. Couleur posée ici, sur la feuille.
        radio_style = (
            "QRadioButton { color: #d7e4da; background: transparent;"
            " font-size: 13px; spacing: 8px; }"
            "QRadioButton::indicator { width: 16px; height: 16px; }"
        )
        for basemap_id in basemap_ids():
            radio = QRadioButton(t(label_key(basemap_id)))
            radio.setStyleSheet(radio_style)
            radio.setChecked(basemap_id == self._basemap)
            group.addButton(radio)
            layout.addWidget(radio)
            radio.toggled.connect(
                lambda on, bid=basemap_id, label=note: self._on_basemap_radio(on, bid, label)
            )
        self._sheet_cache_label = note
        self._refresh_sheet_cache()
        layout.addWidget(note)
        layout.addWidget(self._hillshade_row())
        rows = QVBoxLayout()
        layout.addLayout(rows)

        def refill() -> None:
            while rows.count():
                taken = rows.takeAt(0)
                widget = taken.widget()
                if widget is not None:
                    widget.deleteLater()
            for entry in self._overlays:
                rows.addWidget(self._overlay_row(entry))

        refill()
        contours = QLabel(t("map_overlay_contours"))
        contours.setWordWrap(True)
        layout.addWidget(contours)
        pmtiles = QLabel(t("map_overlay_pmtiles"))
        pmtiles.setWordWrap(True)
        layout.addWidget(pmtiles)
        add = QPushButton(t("map_overlay_local"))
        add.clicked.connect(lambda: self._pick_overlay(dialog, refill))
        layout.addWidget(add)
        fond = QPushButton(t("map_import_basemap"))
        fond.clicked.connect(self._import_mbtiles)
        layout.addWidget(fond)
        close = QPushButton(t("action_close"))
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        return dialog

    def _hillshade_row(self) -> QWidget:
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        box = QCheckBox(t("map_overlay_hillshade"))
        box.setChecked(self._hillshade_visible)
        box.toggled.connect(self._set_hillshade_visible)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(int(self._hillshade_opacity))
        slider.setAccessibleName(t("map_layer_opacity"))
        slider.valueChanged.connect(self._set_hillshade_opacity)
        line.addWidget(box, 1)
        line.addWidget(QLabel(t("map_layer_opacity")))
        line.addWidget(slider, 2)
        return row

    def _overlay_row(self, entry: dict) -> QWidget:
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        title = entry["name"] or t("map_overlay_local")
        box = QCheckBox(title)
        box.setChecked(bool(entry["visible"]))
        box.toggled.connect(
            lambda on, overlay_id=entry["id"]: self._set_overlay_visible(overlay_id, on)
        )
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(int(entry["opacity"]))
        slider.setAccessibleName(t("map_layer_opacity"))
        slider.valueChanged.connect(
            lambda value, overlay_id=entry["id"]: self._set_overlay_opacity(overlay_id, value)
        )
        label = QLabel(t("map_layer_opacity"))
        line.addWidget(box, 1)
        line.addWidget(label)
        line.addWidget(slider, 2)
        return row

    def _pick_overlay(self, parent: QWidget, refill) -> None:
        if self._preloading:
            return
        path, _selected = QFileDialog.getOpenFileName(
            parent,
            t("map_overlay_local"),
            str(Path.home()),
            t("map_filter_archives"),
        )
        if not path:
            return
        try:
            self._import_overlay_file(Path(path))
        except (ValueError, OSError) as exc:
            QMessageBox.warning(parent, t("map_overlay_local"), _archive_message(exc))
            return
        refill()

    def _on_basemap_radio(self, on: bool, basemap_id: str, note: QLabel) -> None:
        if not on:
            return
        self._select_basemap(basemap_id)
        self._refresh_sheet_cache()

    def _select_basemap(self, basemap_id: str) -> None:
        if self._preloading:
            return
        chosen = basemap_spec(basemap_id)["id"]
        if chosen == self._basemap:
            return
        self._basemap = chosen
        self._sync_shown_basemap(announce=True)

    def _on_view_moved(self, lat: float, lon: float) -> None:
        if not self._alive:
            return
        if lat != lat or lon != lon:
            return
        self._view_lat = lat
        self._view_lon = lon
        self._sync_shown_basemap(announce=False)

    def _sync_shown_basemap(self, announce: bool) -> None:
        shown = displayed_basemap(self._basemap, self._view_lat, self._view_lon)
        changed = shown != self._shown_basemap
        self._shown_basemap = shown
        if shown in self._tile_stores:
            self._tiles = self._tile_stores[shown]
            self._server.store = self._tiles
        if changed:
            self._refresh_basemap_button()
            self._push_basemap()
        if changed or announce:
            message = t(label_key(shown)) + " — " + t(attribution_key(shown))
            self.statusBar().showMessage(message)

    def _update_buttons(self) -> None:
        scanning = self._ble_scanning
        connecting = self._link == "connecting"
        idle = self._link == "off" and not scanning
        self._refresh_radio_chip()
        endpoint_ok = bool(self._selected_endpoint())
        self.connect_button.setEnabled(
            not scanning and not connecting and (self._link == "on" or endpoint_ok)
        )
        self.connect_button.setText(
            t("action_disconnect") if self._link == "on" else t("action_connect")
        )
        self.mode_combo.setEnabled(idle or self._link == "on")
        self.refresh_button.setEnabled(not connecting and not scanning)
        self.scan_button.setEnabled(idle and self._link_mode == LINK_BLE)
        self.port_combo.setEnabled(idle)
        self.ble_combo.setEnabled(idle)
        self.preload_button.setEnabled(not self._preloading)
        self.import_button.setEnabled(not self._preloading)
        self.basemap_button.setEnabled(not self._preloading)
        if hasattr(self, "_link_btn"):
            if self._link == "on":
                self._link_btn.setText(t("ui_radio_on"))
                self._link_btn.setObjectName("linkOn")
            elif connecting or scanning:
                self._link_btn.setText(t("ui_radio_connecting"))
                self._link_btn.setObjectName("linkBusy")
            else:
                self._link_btn.setText(t("ui_radio_off"))
                self._link_btn.setObjectName("linkOff")
            self._link_btn.style().unpolish(self._link_btn)
            self._link_btn.style().polish(self._link_btn)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._alive = False
        self._cancel_preload.set()
        self._stop_radio()
        try:
            self._server.close()
        except Exception:
            log.debug("Fermeture du serveur local de tuiles impossible", exc_info=True)
        super().closeEvent(event)

    def _stop_radio(self) -> None:
        if not self._thread.isRunning():
            return
        loop = QEventLoop()
        self._worker.stopped.connect(loop.quit)
        QTimer.singleShot(5000, loop.quit)
        self._worker.shutdown_requested.emit()
        loop.exec()
        self._thread.quit()
        self._thread.wait(2000)


def _format_heard(epoch) -> str:
    text, _tip = _format_heard_age(epoch)
    return text


def _format_heard_age(epoch, now: float | None = None) -> tuple[str, str]:
    if not epoch:
        return "—", t("label_never_heard")
    try:
        stamp = int(epoch)
        absolute = datetime.fromtimestamp(stamp).strftime("%d/%m/%Y %H:%M")
    except (OverflowError, OSError, TypeError, ValueError):
        return "—", t("label_invalid_timestamp")
    from meshfield.mission import format_age_s

    moment = time.time() if now is None else float(now)
    age = format_age_s(max(0.0, moment - stamp))
    return age, t("label_last_contact", absolute=absolute)


def _format_snr(value) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):.1f}"
    except (TypeError, ValueError):
        return "—"


def _format_coord(value) -> str:
    if value is None:
        return "—"
    return f"{float(value):.5f}"


def main() -> None:
    setup_logging()
    log.info("Démarrage application PC")
    app = QApplication([])
    set_active_locales(QLocale.system().uiLanguages())
    app.setApplicationName(t("app_process_name"))
    # Police de base ≥ 14 px (texte secondaire), les textes utiles passent à 16 px via le QSS.
    base_font = app.font()
    base_font.setPointSize(14)
    app.setFont(base_font)
    window = MainWindow()
    window.show()
    app.exec()
    log.info("Arrêt application PC")
