# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Construction de l'interface principale (layout) — extraite de main.py.

Les fonctions recoivent la fenêtre ``win`` en paramètre et posent les
mêmes attributs qu'auparavant : aucun changement de comportement.
"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QPainter, QPalette, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMenu,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QStyleOption,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from meshfield.i18n import t

from meshfield.help_cards import tip_for
from meshfield.map_bridge import MapBridge
from meshfield.map_layers import label_key
from meshfield.map_webview import MapWebView
from meshfield.mission import MissionController
from meshfield.node_panel import StatusChip, style_node_list
from meshfield.paths import data_dir
from meshfield.radio import LINK_BLE, LINK_SERIAL
from meshfield.tiles import USER_AGENT
from meshfield.widgets import DestComboBox, MessageInput


class NoticeStrip(QLabel):
    """Une ligne entre Effacer et Sombre.

    Texte court : affiché en entier. Texte trop long pour la tuile :
    défilement fluide continu (marquee) — le début du message reste visible
    un instant, puis il défile de droite à gauche et recommence en boucle.
    Le texte complet et l'historique restent au survol.
    """

    _TICK_MS = 30        # ~33 images/s
    _STEP_PX = 2         # px par tick → ~66 px/s
    _GAP_PX = 48         # espace vide entre deux passages
    _HEAD_HOLD_S = 1.2   # pause sur le début du message avant de défiler
    _LOOP_HOLD_S = 0.6   # pause avant de relancer une boucle

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = text
        self._offset = 0
        self._scrolling = False
        self._hold_until = 0.0
        self.setMinimumWidth(140)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(self._TICK_MS)
        self._scroll_timer.timeout.connect(self._on_scroll_tick)
        self._apply_elide()

    def set_notice(self, text: str, history: str) -> None:
        self._full = text
        self.setToolTip(history)
        self._offset = 0
        self._hold_until = time.monotonic() + self._HEAD_HOLD_S
        self._apply_elide()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_elide()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._scrolling:
            self._scroll_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._scroll_timer.stop()
        super().hideEvent(event)

    # ------------------------------ défilement ------------------------------

    def _text_width(self) -> int:
        return self.fontMetrics().horizontalAdvance(self._full)

    def _avail_width(self) -> int:
        return max(0, self.contentsRect().width() - 4)

    def _apply_elide(self) -> None:
        avail = self._avail_width()
        if self._text_width() <= avail:
            self._stop_scrolling()
            shown = self.fontMetrics().elidedText(
                self._full, Qt.TextElideMode.ElideRight, avail
            )
            if self.text() != shown:
                super().setText(shown)
        else:
            self._start_scrolling()

    def _start_scrolling(self) -> None:
        self._scrolling = True
        if self.isVisible() and not self._scroll_timer.isActive():
            self._scroll_timer.start()
        self.update()

    def _stop_scrolling(self) -> None:
        self._scrolling = False
        self._scroll_timer.stop()
        self._offset = 0

    def _on_scroll_tick(self) -> None:
        if not self._scrolling or not self.isVisible():
            return
        now = time.monotonic()
        if now < self._hold_until:
            return
        self._offset -= self._STEP_PX
        if self._offset <= -(self._text_width() + self._GAP_PX):
            # Sorti par la gauche : le message rentre par la droite.
            self._offset = self._avail_width()
            self._hold_until = now + self._LOOP_HOLD_S
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._scrolling:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        opt = QStyleOption()
        opt.initFrom(self)
        # Fond, bordure et arrondis du QSS (PE_Widget dessine la « box » CSS).
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, opt, painter, self)
        rect = self.contentsRect().adjusted(2, 0, -2, 0)
        painter.setClipRect(rect)
        metrics = self.fontMetrics()
        baseline = rect.y() + (rect.height() - metrics.height()) // 2 + metrics.ascent()
        painter.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        painter.drawText(rect.x() + self._offset, baseline, self._full)


def build_layout(win) -> None:
    """Assemble top bar, panneau latéral, carte et barre mission sur ``win``."""
    # TopBar terrain : CANAL / CAMPAGNE lisibles, santé radio, lien dans un coin.
    win._top_bar = QWidget()
    win._top_bar.setObjectName("topBar")
    win._top_bar.setSizePolicy(
        QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
    )
    win._chrome_link = win._top_bar
    win._chrome_device = win._top_bar
    top_col = QVBoxLayout(win._top_bar)
    top_col.setContentsMargins(8, 4, 8, 4)
    top_col.setSpacing(4)

    win.link_mode_label = QLabel("")
    win.link_mode_label.hide()
    win.port_label = QLabel("")
    win.port_label.hide()
    win.ble_label = QLabel("")
    win.ble_label.hide()
    win.mode_combo.setToolTip(t("ui_link_tip"))
    win.port_combo.setToolTip(t("ui_port_tip"))
    win.ble_combo.setToolTip(t("ui_ble_tip"))

    win._channel_tag = QLabel(t("ui_channel_tag"))
    win._channel_tag.setObjectName("tagCanal")
    win._campaign_tag = QLabel(t("ui_campaign_tag"))
    win._campaign_tag.setObjectName("tagCampagne")

    win._link_popup = QWidget()
    win._link_popup.setObjectName("linkPopup")
    pop = QVBoxLayout(win._link_popup)
    pop.setContentsMargins(10, 10, 10, 10)
    pop.setSpacing(6)
    pop.addWidget(win.mode_combo)
    port_row = QHBoxLayout()
    port_row.addWidget(win.port_combo, 1)
    port_row.addWidget(win.refresh_button)
    port_row.addWidget(win.ble_combo, 1)
    port_row.addWidget(win.scan_button)
    pop.addLayout(port_row)
    pop.addWidget(win.connect_button)
    pop.addWidget(win.device_button)
    win.link_label.setMaximumWidth(16777215)
    win.link_label.setSizePolicy(
        QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
    )
    pop.addWidget(win.link_label)
    win._link_menu = QMenu(win)
    link_action = QWidgetAction(win._link_menu)
    link_action.setDefaultWidget(win._link_popup)
    win._link_menu.addAction(link_action)
    win._link_btn = QToolButton()
    win._link_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
    win._link_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    win._link_btn.setMenu(win._link_menu)
    win._link_btn.setToolTip(t("ui_radio_menu_tip"))
    win._link_btn.setObjectName("linkOff")
    win._link_btn.setText(t("ui_radio_off"))

    main_row = QHBoxLayout()
    main_row.setSpacing(8)
    main_row.addWidget(win._channel_tag)
    main_row.addWidget(win.map_filter)
    main_row.addWidget(win._campaign_tag)
    main_row.addWidget(win.campaign_combo)
    main_row.addWidget(win.campaign_new)
    main_row.addWidget(win.campaign_share)
    main_row.addSpacing(16)  # « Effacer » isolé de « Partager » (action destructive, rouge)
    main_row.addWidget(win.campaign_delete)
    main_row.addSpacing(12)
    win.notice_strip = NoticeStrip(t("journal_live_empty"))
    win.notice_strip.setObjectName("noticeStrip")
    win.notice_strip.setAccessibleName(t("journal_live_title"))
    main_row.addWidget(win.notice_strip, 1)
    main_row.addSpacing(12)
    main_row.addWidget(win.theme_toggle)
    # Un seul indicateur global ; les 4 anciennes pastilles restent dans la fiche « Infos ».
    main_row.addWidget(win.radio_chip)
    main_row.addWidget(win._link_btn)
    main_row.addSpacing(8)
    win.clock_label = QLabel("--:--")
    win.clock_label.setObjectName("clock")
    win.clock_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    win.clock_label.setMinimumWidth(58)
    win.clock_label.setToolTip(t("clock_tip"))
    main_row.addWidget(win.clock_label)
    win._clock_timer = QTimer(win)
    win._clock_timer.setInterval(1000)
    win._clock_timer.timeout.connect(win._tick_clock)
    win._tick_clock()
    win._clock_timer.start()
    win._refresh_radio_chip()

    top_col.addLayout(main_row)
    win._top_scroll = win._top_bar

    win.panel_toggle = QPushButton(t("ui_panel_toggle"))
    win.panel_toggle.setCheckable(True)
    win.panel_toggle.setChecked(True)
    win.panel_toggle.setToolTip(t("ui_panel_toggle_tip"))
    win.panel_toggle.toggled.connect(win._toggle_side_panel)

    node_actions = QVBoxLayout()
    node_actions.setSpacing(2)
    node_actions.setContentsMargins(0, 0, 0, 0)
    title_row = QHBoxLayout()
    title_row.setSpacing(4)
    title_row.addWidget(win.node_title, 1)
    node_actions.addLayout(title_row)
    # Compteurs cliquables sur leur propre rangée : Actifs X/Y · Sans accusé N · Alertes M.
    counters_row = QHBoxLayout()
    counters_row.setSpacing(4)
    counters_row.addWidget(win.count_actifs)
    counters_row.addWidget(win.count_noack)
    counters_row.addWidget(win.count_alerts)
    counters_row.addStretch(1)
    node_actions.addLayout(counters_row)
    win._node_pane = QWidget()
    node_layout = QVBoxLayout(win._node_pane)
    node_layout.setContentsMargins(4, 4, 4, 4)
    node_layout.setSpacing(4)
    node_layout.addLayout(node_actions)
    node_layout.addWidget(win.node_list, 1)

    win._map_header = QWidget()
    win._map_header.hide()
    for widget in (
        win.basemap_button,
        win.import_button,
        win.objects_button,
        win.preload_button,
    ):
        widget.hide()

    # Barre d'ordres rapides au-dessus du composeur (cible visible : → 6tm2 / → TOUS).
    quick_box = QVBoxLayout()
    quick_box.setSpacing(2)
    quick_box.addWidget(win.quick_target)
    quick_box.addWidget(win.quick_bar)
    # Composeur en 2 lignes : destinataire pleine largeur, puis saisie + envoi.
    # (1 ligne dans 300 px écrasait le champ — impossible de taper.)
    compose = QVBoxLayout()
    compose.setSpacing(4)
    compose.addLayout(quick_box)
    compose.addWidget(win.dest_combo)
    compose_row = QHBoxLayout()
    compose_row.setSpacing(4)
    compose_row.addWidget(win.input, 1)
    compose_row.addWidget(win.char_count)
    compose_row.addWidget(win.send_button)
    compose.addLayout(compose_row)
    win._message_pane = QWidget()
    win._message_pane.setObjectName("messagePane")
    message_layout = QVBoxLayout(win._message_pane)
    message_layout.setContentsMargins(4, 4, 4, 4)
    message_layout.setSpacing(4)
    message_layout.addWidget(win.chat_title)
    message_layout.addWidget(win.log, 1)
    message_layout.addLayout(compose)

    win._side_tabs = QTabWidget()
    win._side_tabs.setObjectName("sideTabs")
    win._side_tabs.addTab(win._node_pane, t("ui_tab_nodes"))
    win._side_tabs.addTab(win._message_pane, t("ui_tab_messages"))
    win._side_panel = QWidget()
    win._side_panel.setObjectName("sidePanel")
    side_layout = QVBoxLayout(win._side_panel)
    side_layout.setContentsMargins(0, 0, 0, 0)
    side_layout.setSpacing(0)
    side_layout.addWidget(win._side_tabs, 1)
    # Largeur fixe : assez pour saisie message + bouton Envoyer.
    win._side_panel_width = 340
    win._side_panel.setFixedWidth(win._side_panel_width)
    win._side_tabs.currentChanged.connect(win._on_side_tab_changed)
    win.dest_combo.currentIndexChanged.connect(lambda _i: win._update_quick_target())
    win._update_quick_target()

    map_pane = QWidget()
    map_pane.setSizePolicy(
        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
    )
    map_layout = QVBoxLayout(map_pane)
    map_layout.setContentsMargins(0, 0, 0, 0)
    map_layout.setSpacing(2)
    map_layout.addWidget(win.mission_exit_focus)
    # Le résumé mission (Trace … · Contact …) vit dans la barre de statut,
    # en widget permanent à droite — plus de bandeau au-dessus de la carte.
    map_layout.addWidget(win.view, 1)

    # Rangée carte + panneau (HBox, pas Splitter).
    win._mid_row = QWidget()
    win._top_splitter = win._mid_row  # alias code legacy / focus
    mid_layout = QHBoxLayout(win._mid_row)
    mid_layout.setContentsMargins(0, 0, 0, 0)
    mid_layout.setSpacing(0)
    mid_layout.addWidget(map_pane, 1)
    mid_layout.addWidget(win._side_panel, 0)

    win._mission_bar = QWidget()
    win._mission_bar.setObjectName("missionBar")
    mission_row = QHBoxLayout(win._mission_bar)
    mission_row.setContentsMargins(8, 4, 8, 4)
    mission_row.setSpacing(4)
    # Canal / campagne sont sur la TopBar.
    mission_row.addWidget(win.menu_mission_btn)
    mission_row.addWidget(win.menu_map_btn)
    mission_row.addWidget(win.menu_tools_btn)
    mission_row.addWidget(win.mission_replay_slider)
    mission_row.addStretch(1)
    mission_row.addWidget(win.panel_toggle)
    mission_row.addWidget(win.mission_focus)
    mission_row.addWidget(win.mission_help)
    for widget in (
        win.mission_follow,
        win.mission_resume,
        win.mission_trace,
        win.mission_clear_trace,
        win.mission_to_route,
        win.mission_multi,
        win.mission_alerts,
        win.mission_rally,
        win.mission_night,
        win.mission_tiles,
        win.mission_replay,
        win.mission_lock,
        win.mission_log,
    ):
        widget.hide()
    win.mission_replay_slider.hide()

    central = QWidget()
    central.setObjectName("central")
    outer = QVBoxLayout(central)
    outer.setContentsMargins(4, 4, 4, 4)
    outer.setSpacing(4)
    alert_layout = QHBoxLayout(win.alert_host)
    alert_layout.setContentsMargins(8, 4, 4, 4)
    alert_layout.setSpacing(8)
    alert_layout.addWidget(win.alert_label, 1)
    alert_layout.addWidget(win.alert_open)
    tactical_alert_layout = QHBoxLayout(win.tactical_alert_host)
    tactical_alert_layout.setContentsMargins(8, 4, 4, 4)
    tactical_alert_layout.setSpacing(8)
    tactical_alert_layout.addWidget(win.tactical_alert_label, 1)
    tactical_alert_layout.addWidget(win.tactical_alert_open)

    outer.addWidget(win._top_bar, 0)
    outer.addWidget(win.alert_host)
    outer.addWidget(win.tactical_alert_host)
    outer.addWidget(win._mid_row, 1)
    outer.addWidget(win._mission_bar, 0)
    win.setCentralWidget(central)


# --- Construction des widgets de MainWindow.__init__ (extraite de main.py) ---

def build_link_widgets(win) -> None:
    """Barre de lien radio : combos port/BLE, boutons, pastilles, compteurs."""
    win._link_mode = LINK_SERIAL
    win._ble_scanning = False
    win.mode_combo = QComboBox()
    win.mode_combo.addItem(t("toolbar_serial"), LINK_SERIAL)
    win.mode_combo.addItem(t("toolbar_bluetooth"), LINK_BLE)
    win.mode_combo.setToolTip(tip_for("connection") or t("ui_link_tip"))
    win.mode_combo.setMinimumWidth(110)
    win.port_combo = QComboBox()
    win.port_combo.setMinimumWidth(100)
    win.port_combo.setMaximumWidth(180)
    win.ble_combo = QComboBox()
    win.ble_combo.setMinimumWidth(100)
    win.ble_combo.setMaximumWidth(180)
    win.ble_combo.hide()
    win.refresh_button = QPushButton(t("toolbar_ports"))
    win.refresh_button.setToolTip(t("tip_refresh_ports"))
    win.scan_button = QPushButton(t("toolbar_scanner"))
    win.scan_button.setToolTip(
        tip_for("connection") or t("status_radio_scan")
    )
    win.scan_button.hide()
    win.connect_button = QPushButton(t("action_connect"))
    win.connect_button.setObjectName("primary")
    win.link_label = QLabel(t("status_radio_none"))
    win.link_label.setObjectName("status")
    win.link_label.setMaximumWidth(160)
    win.link_label.setSizePolicy(
        QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
    )
    win.device_label = QLabel(t("status_device_waiting"), win)
    win.device_label.setObjectName("device")
    win.device_label.setWordWrap(True)
    win.device_label.hide()
    win.device_chip_connection = StatusChip("deviceChip")
    win.device_chip_radio = StatusChip("deviceChipRadio")
    win.device_chip_gps = StatusChip("deviceChipGps")
    win.device_chip_mesh = StatusChip("deviceChipMesh")
    for chip in (
        win.device_chip_connection,
        win.device_chip_radio,
        win.device_chip_gps,
        win.device_chip_mesh,
    ):
        chip.clicked.connect(win._show_device)
    # Indicateur global de sync des nœuds (complète / incomplète / coupée).
    win.radio_chip = StatusChip("radioChip")
    win.radio_chip.clicked.connect(win._show_device)
    # Bascule de thème en un tap : sombre ↔ plein jour (fort contraste).
    win.theme_toggle = QToolButton()
    win.theme_toggle.setObjectName("themeToggle")
    win.theme_toggle.setToolTip(t("theme_toggle_tip"))
    win.theme_toggle.setText(t("theme_day") if win._theme == "day" else t("theme_dark"))
    win.theme_toggle.clicked.connect(win._toggle_theme)
    # Anciennes pastilles gardées hors barre du haut (conteneur caché, jamais fenêtres flottantes).
    win._device_chip_host = QWidget()
    win._device_chip_host.hide()
    host_layout = QHBoxLayout(win._device_chip_host)
    host_layout.setContentsMargins(0, 0, 0, 0)
    for chip in (
        win.device_chip_connection,
        win.device_chip_radio,
        win.device_chip_gps,
        win.device_chip_mesh,
    ):
        host_layout.addWidget(chip)
    # Bandeau compteurs cliquables (filtrent la liste des nœuds).
    win.count_actifs = QPushButton("")
    win.count_noack = QPushButton("")
    win.count_alerts = QPushButton("")
    for chip in (win.count_actifs, win.count_noack, win.count_alerts):
        chip.setObjectName("countChip")
        chip.setToolTip(t("count_tip_filter"))
    win.count_actifs.clicked.connect(lambda: win._set_node_filter("actifs"))
    win.count_noack.clicked.connect(lambda: win._set_node_filter("noack"))
    win.count_alerts.clicked.connect(lambda: win._set_node_filter("alertes"))
    win.device_button = QPushButton(t("button_infos"))
    win.device_button.setToolTip(t("chrome_infos_tip"))
    win.device_button.setEnabled(False)
    win._device_lines: list[str] = []
    win.import_button = QPushButton(t("button_import"))
    win.import_button.setToolTip(t("map_import_basemap"))
    win.basemap_button = QPushButton(t(label_key(win._basemap)))
    win.basemap_button.setToolTip(t("map_choose_basemap"))
    win.objects_button = QPushButton(t("button_objects"))
    win.objects_button.setToolTip(tip_for("objects") or t("button_objects"))
    win.preload_button = QPushButton(t("button_zone"))
    win.preload_button.setToolTip(tip_for("preload") or t("button_zone"))


def build_mission_widgets(win) -> None:
    """Boutons mission, campagne et menus chrome (appelés avant build_layout)."""
    win._mission = MissionController()
    # Résumé mission affiché en widget permanent de la barre de statut (pas de bandeau carte).
    win.mission_status = QLabel("")
    win.mission_status.setObjectName("missionStatus")
    win.mission_follow = QPushButton(t("mission_follow"))
    win.mission_follow.setCheckable(True)
    win.mission_resume = QPushButton(t("mission_resume"))
    win.mission_trace = QPushButton(t("mission_trace"))
    win.mission_trace.setCheckable(True)
    win.mission_clear_trace = QPushButton(t("hub_clear_trace"))
    win.mission_to_route = QPushButton(t("mission_to_path"))
    win.mission_multi = QPushButton(t("mission_multi"))
    win.mission_multi.setCheckable(True)
    win.mission_alerts = QPushButton(t("mission_alerts"))
    win.mission_alerts.setCheckable(True)
    win.mission_rally = QPushButton(t("mission_rally"))
    win.mission_night = QPushButton(t("mission_night"))
    win.mission_night.setCheckable(True)
    win.mission_tiles = QPushButton(t("mission_tiles"))
    win.mission_replay = QPushButton(t("mission_replay"))
    win.mission_replay.setCheckable(True)
    win.mission_replay_slider = QSpinBox()
    win.mission_replay_slider.setRange(0, 100)
    win.mission_replay_slider.setSuffix(" %")
    win.mission_replay_slider.setMaximumWidth(72)
    win.mission_lock = QPushButton(t("mission_lock"))
    win.mission_lock.setCheckable(True)
    win.mission_help = QPushButton("?")
    win.mission_help.setObjectName("helpButton")
    win.mission_help.setFixedWidth(28)
    win.mission_log = QPushButton(t("button_journal"))
    win.mission_log.setToolTip(t("tip_journal_open"))
    win.mission_focus = QPushButton(t("ui_fullscreen"))
    win.mission_focus.setCheckable(True)
    win.mission_focus.setToolTip(t("ui_fullscreen_tip"))
    win.mission_exit_focus = QPushButton(t("ui_fullscreen_window"))
    win.mission_exit_focus.setObjectName("primary")
    win.mission_exit_focus.hide()
    win._map_focus = False
    win._pre_focus_state = None
    win.campaign_combo = QComboBox()
    win.campaign_combo.setMinimumWidth(100)
    win.campaign_combo.setMaximumWidth(160)
    win.campaign_combo.setToolTip(t("ui_campaign_tip"))
    win.campaign_combo.setPlaceholderText(t("ui_campaign_placeholder"))
    win.campaign_new = QPushButton("+")
    win.campaign_new.setFixedWidth(28)
    win.campaign_new.setToolTip(t("tip_new_campaign"))
    win.campaign_share = QPushButton(t("button_campaign_share"))
    win.campaign_share.setToolTip(t("button_campaign_share_tip"))
    win.campaign_delete = QPushButton(t("action_delete"))
    win.campaign_delete.setObjectName("danger")
    win.campaign_delete.setToolTip(t("campaign_delete_tip"))
    win._campaign_ui_ready = False
    win._mission_actions: dict[str, QAction] = {}
    win._bind_mission_tooltips()
    win._build_chrome_menus()


def build_map_node_widgets(win) -> None:
    """Liste des nœuds, filtre carte, bridge MapLibre et WebView."""
    win.node_title = QLabel(t("nodes_title_all", total=0))
    win.node_title.setObjectName("nodeTitle")
    win.node_list = QListWidget()
    win.node_list.setObjectName("nodeList")
    win.node_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
    win.node_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    win.node_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    win.node_list.setSpacing(0)
    win.node_list.setUniformItemSizes(False)
    win.node_list.setStyleSheet(style_node_list())
    # Alias tests / code legacy qui attendait encore la table.
    win.table = win.node_list
    win.map_filter = QComboBox()
    win.map_filter.setMinimumWidth(88)
    win.map_filter.setMaximumWidth(160)
    win.map_filter.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    win.map_filter.setToolTip(t("ui_channel_tip"))
    win.map_filter.setPlaceholderText(t("ui_channel_placeholder"))

    win._map_bridge = MapBridge(win)
    win.view = MapWebView(
        win._map_bridge,
        user_agent=USER_AGENT,
        parent=win,
        user_data_folder=str(data_dir() / "webview2"),
    )
    win.view.initFailed.connect(win._on_webview_failed)


def build_composer_widgets(win) -> None:
    """Composeur de messages : historique, destinataire, saisie, ordres rapides."""
    win.chat_title = QLabel(t("chat_title", target="—"))
    win.chat_title.setObjectName("chatTitle")
    win.log = QListWidget()
    win.log.setObjectName("messages")
    win.log.setSelectionMode(QListWidget.SelectionMode.NoSelection)
    win.log.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    win.log.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    win.log.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    win.log.setSpacing(1)
    win.log.setToolTip(
        f"{t('legend_delivery')} "
        f"{t('legend_delivery_red')}"
    )
    win.dest_combo = DestComboBox()
    win.dest_combo.setMinimumWidth(0)
    win.dest_combo.setSizePolicy(
        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
    )
    win.dest_combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    win.dest_combo.setMinimumContentsLength(6)
    win.input = MessageInput()
    win.input.setPlaceholderText(t("placeholder_msg_main_channel"))
    win.input.setFixedHeight(36)
    win.input.setMinimumWidth(100)
    win.input.setSizePolicy(
        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
    )
    win.input.setTabChangesFocus(False)
    win.input.send_requested.connect(win._send)
    win.input.textChanged.connect(win._update_char_count)
    win.char_count = QLabel("")
    win.char_count.setObjectName("charCount")
    win.char_count.setMinimumWidth(36)
    win._update_char_count()
    win.send_button = QPushButton(t("button_send"))
    win.send_button.setObjectName("primary")
    win.send_button.setMinimumWidth(72)
    # Barre d'ordres rapides : rappel de cible visible + gros boutons (un tap = envoi).
    win.quick_target = QLabel("")
    win.quick_target.setObjectName("quickTarget")
    win.quick_target.setStyleSheet(
        "color: #ffb000; font-weight: 800; font-size: 12px; padding: 2px 4px;"
    )
    win.quick_bar = QWidget()
    win.quick_bar.setObjectName("quickBar")
    # Grille 3 colonnes : les libellés longs (« Rassembler ici ») tiennent en 340 px.
    win._quick_layout = QGridLayout(win.quick_bar)
    win._quick_layout.setContentsMargins(0, 0, 0, 0)
    win._quick_layout.setSpacing(4)
    win._rebuild_quick_orders()


def build_alert_widgets(win) -> None:
    """Bandeaux d'alerte message et position reçue."""
    win.alert_host = QWidget()
    win.alert_host.setObjectName("alertBar")
    win.alert_label = QLabel(t("alert_message_received"))
    win.alert_label.setObjectName("alertText")
    win.alert_label.setWordWrap(True)
    win.alert_open = QPushButton(t("alert_open_conversation"))
    win.alert_open.setObjectName("alertOpen")
    win.alert_open.setToolTip(t("alert_open_conversation_tip"))
    win.alert_host.hide()
    win.tactical_alert_host = QWidget()
    win.tactical_alert_host.setObjectName("alertBar")
    win.tactical_alert_label = QLabel(t("alert_position_received"))
    win.tactical_alert_label.setObjectName("alertText")
    win.tactical_alert_label.setWordWrap(True)
    win.tactical_alert_open = QPushButton(t("alert_view_position"))
    win.tactical_alert_open.setObjectName("alertOpen")
    win.tactical_alert_open.setToolTip(t("alert_view_position_tip"))
    win.tactical_alert_host.hide()


def connect_signals(win) -> None:
    """Connexions de signaux et raccourcis clavier (après build_layout)."""
    win.device_button.clicked.connect(win._show_device)
    win.mode_combo.currentIndexChanged.connect(win._on_link_mode_changed)
    win.refresh_button.clicked.connect(win.refresh_ports)
    win.scan_button.clicked.connect(win._scan_ble)
    win.connect_button.clicked.connect(win._toggle_connection)
    win.import_button.clicked.connect(win._import_mbtiles)
    win.basemap_button.clicked.connect(win._open_basemap_sheet)
    win.objects_button.clicked.connect(win._show_objects)
    win.preload_button.clicked.connect(win._ask_preload)
    win.mission_follow.toggled.connect(win._mission_toggle_follow)
    win.mission_resume.clicked.connect(win._mission_resume)
    win.mission_trace.toggled.connect(win._mission_toggle_trace)
    win.mission_clear_trace.clicked.connect(win._mission_clear_trace)
    win.mission_to_route.clicked.connect(win._mission_trace_to_route)
    win.mission_multi.toggled.connect(win._mission_toggle_multi)
    win.mission_alerts.toggled.connect(win._mission_toggle_alerts)
    win.mission_rally.clicked.connect(win._mission_rally)
    win.mission_night.toggled.connect(win._mission_toggle_night)
    win.mission_tiles.clicked.connect(win._mission_preload_tiles)
    win.mission_replay.toggled.connect(win._mission_toggle_replay)
    win.mission_replay_slider.valueChanged.connect(win._mission_replay_scrub)
    win.mission_lock.toggled.connect(win._mission_toggle_lock)
    win.mission_help.clicked.connect(win._show_help)
    win.mission_log.clicked.connect(win._show_log)
    win._wire_campaign_controls()
    win._refresh_campaign_combo()
    win._campaign_ui_ready = True
    win.mission_focus.toggled.connect(win._toggle_map_focus)
    win.mission_exit_focus.clicked.connect(win._exit_map_focus)
    win._mission_timer = QTimer(win)
    win._mission_timer.setInterval(1_500)
    win._mission_timer.timeout.connect(win._mission_tick)
    win._mission_timer.start()
    win.node_list.itemDoubleClicked.connect(win._on_node_list_double)
    win.node_list.currentItemChanged.connect(win._on_node_list_current)
    win.map_filter.currentIndexChanged.connect(win._on_map_filter_changed)
    win.dest_combo.currentIndexChanged.connect(win._on_destination_changed)
    win.send_button.clicked.connect(win._send)
    win.alert_open.clicked.connect(win._open_alert)
    win.tactical_alert_open.clicked.connect(win._open_tactical_alert)
    win.view.loadFinished.connect(win._on_map_loaded)
    escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), win)
    escape.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
    escape.activated.connect(win._on_escape)
    delete = QShortcut(QKeySequence(Qt.Key.Key_Delete), win)
    delete.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
    delete.activated.connect(lambda: win._map_key("delete"))
    help_key = QShortcut(QKeySequence(Qt.Key.Key_F1), win)
    help_key.setContext(Qt.ShortcutContext.WindowShortcut)
    help_key.activated.connect(win._show_help)
    focus_key = QShortcut(QKeySequence(Qt.Key.Key_F11), win)
    focus_key.setContext(Qt.ShortcutContext.WindowShortcut)
    focus_key.activated.connect(win._toggle_map_focus_shortcut)
