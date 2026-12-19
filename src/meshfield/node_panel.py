# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Panneau nœuds : cartes visuelles (batterie, sync, fraîcheur)."""

from __future__ import annotations

import time
from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from meshfield.i18n import (
    MESH_ALIGN_ALIGNED,
    MESH_ALIGN_WAITING,
    t,
)
from meshfield.radio import delivery_glyph, delivery_label, delivery_tone

# Seuils terrain (s) : vert → ambre → rouge / hors contact.
FRESH_OK_S = 60.0
FRESH_WARN_S = 300.0

# Palette panneau (tokens thème sombre par défaut ; apply_palette() bascule jour/sombre).
from meshfield.theme import PALETTES, palette as _theme_palette

COLOR_OK = "#22c55e"
COLOR_WARN = "#ffb000"
COLOR_BAD = "#ef4444"
COLOR_MUTED = "#9ca3af"
COLOR_PAPER = "#f5f5f5"
COLOR_SUB = "#9ca3af"
COLOR_CARD = "#0a0a0a"
COLOR_CARD_PICKED = "#0a1a1f"
COLOR_CARD_SELECTED = "#141414"
COLOR_LINE = "#262626"
# --c-map / --c-sync / --c-msg / --c-warn / icône off
C_MAP = "#22d3ee"
C_SYNC = "#22d3ee"
C_MSG = "#22d3ee"
C_WARN = "#ffb000"
C_ICON_OFF = "#9ca3af"


def apply_palette(pal: dict) -> None:
    """ReconfigURE les couleurs du panneau selon la palette (appelé au bascule de thème)."""
    global COLOR_OK, COLOR_WARN, COLOR_BAD, COLOR_MUTED, COLOR_PAPER, COLOR_SUB
    global COLOR_CARD, COLOR_CARD_PICKED, COLOR_CARD_SELECTED, COLOR_LINE
    global C_MAP, C_SYNC, C_MSG, C_WARN, C_ICON_OFF
    COLOR_OK = pal["ok"]
    COLOR_WARN = pal["accent"]
    COLOR_BAD = pal["danger"]
    COLOR_MUTED = pal["text_dim"]
    COLOR_PAPER = pal["text"]
    COLOR_SUB = pal["text_dim"]
    COLOR_CARD = pal["card"]
    COLOR_CARD_PICKED = pal["card_picked"]
    COLOR_CARD_SELECTED = pal["card_selected"]
    COLOR_LINE = pal["border"]
    C_MAP = pal["cyan"]
    C_SYNC = pal["cyan"]
    C_MSG = pal["cyan"]
    C_WARN = pal["accent"]
    C_ICON_OFF = pal["text_dim"]


apply_palette(PALETTES["dark"])

# Lucide outline (viewBox 24×24), stroke only.
_SVG_MAP_PIN = (
    '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/>'
    '<circle cx="12" cy="10" r="3"/>'
)
_SVG_REFRESH_CW = (
    '<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/>'
    '<path d="M3 3v5h5"/>'
    '<path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/>'
    '<path d="M16 21h5v-5"/>'
)
_SVG_MESSAGE = (
    '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>'
)
# Prise USB : nœud alimenté sur USB, sans batterie (pct > 100, ex. 101).
_SVG_PLUG = (
    '<path d="M12 22v-5"/>'
    '<path d="M9 8V2"/>'
    '<path d="M15 8V2"/>'
    '<path d="M18 8v5a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V8Z"/>'
)
_SVG_RADIO = (
    '<path d="M4.9 19.1C1 15.2 1 8.8 4.9 4.9"/>'
    '<path d="M7.8 16.2c-2.3-2.3-2.3-6.1 0-8.5"/>'
    '<circle cx="12" cy="12" r="2"/>'
    '<path d="M16.2 7.8c2.3 2.3 2.3 6.1 0 8.5"/>'
    '<path d="M19.1 4.9C23 8.8 23 15.1 19.1 19"/>'
)
_SVG_BATTERY = (
    '<rect x="2" y="7" width="18" height="10" rx="2" ry="2"/>'
    '<line x1="22" x2="22" y1="11" y2="13"/>'
)
# Lucide satellite / satellite-off (barre = pas de fix).
_SVG_SATELLITE = (
    '<path d="M4 10a7.31 7.31 0 0 0 10 10Z"/>'
    '<path d="m9 15 3-3"/>'
    '<path d="M17 13a6 6 0 0 0-6-6"/>'
    '<path d="M21 13A10 10 0 0 0 11 3"/>'
)
_SVG_SATELLITE_OFF = (
    _SVG_SATELLITE
    + '<line x1="2" y1="2" x2="22" y2="22"/>'
)


def freshness_tone(age_s: float | None) -> str:
    """ok | warn | bad | unknown — couleur de la fraîcheur."""
    if age_s is None:
        return "unknown"
    if age_s < FRESH_OK_S:
        return "ok"
    if age_s < FRESH_WARN_S:
        return "warn"
    return "bad"


def battery_tone(pct: int | None) -> str:
    if pct is None:
        return "unknown"
    # 101 = alimenté USB côté Meshtastic.
    if pct >= 70 or pct > 100:
        return "ok"
    if pct >= 30:
        return "warn"
    return "bad"


def tone_color(tone: str) -> str:
    return {
        "ok": COLOR_OK,
        "warn": COLOR_WARN,
        "bad": COLOR_BAD,
    }.get(tone, COLOR_MUTED)


def format_freshness(age_s: float | None) -> str:
    """Âge compact type maquette (4s, 1 min 12, 10 min)."""
    if age_s is None:
        return "—"
    age = max(0, int(age_s))
    if age < 60:
        return f"{age}s"
    if age < 3600:
        minutes, seconds = divmod(age, 60)
        if seconds:
            return f"{minutes} min {seconds:02d}"
        return f"{minutes} min"
    hours, rem = divmod(age, 3600)
    minutes = rem // 60
    if minutes:
        return f"{hours} h {minutes:02d}"
    return f"{hours} h"


def heard_age_s(last_heard, now: float | None = None) -> float | None:
    if not last_heard:
        return None
    try:
        stamp = float(last_heard)
    except (TypeError, ValueError):
        return None
    moment = time.time() if now is None else float(now)
    return max(0.0, moment - stamp)


def sync_badge_html(text: str, tone: str) -> str:
    """Pastille statut sync : point coloré + libellé (texte riche QLabel)."""
    color = tone_color(tone)
    if tone == "warn":
        dot = "◐"
    elif tone in {"ok", "bad"}:
        dot = "●"
    else:
        dot = "○"
    if text:
        return (
            f'<span style="color:{color}">{dot}</span> '
            f'<span style="color:{color}">{text}</span>'
        )
    return f'<span style="color:{color}">{dot}</span>'


def node_badge(
    *,
    is_local: bool,
    ignored: bool,
    sync_code: str,
    age_s: float | None,
) -> tuple[str, str, str]:
    """(libellé, tone, tip_key_or_empty) pour la pastille d'état."""
    if is_local:
        return "—", "unknown", "sync_expect_local_tip"
    if ignored:
        return t("node_badge_ignored"), "unknown", "peer_channel_sync_ignored_tip"
    if age_s is None or age_s >= FRESH_WARN_S:
        # « PERDU » = rouge ● (hors contact) — distinct de « IGNORÉ » = gris ○.
        return t("node_badge_lost"), "bad", "node_badge_out_of_contact_tip"
    if sync_code == MESH_ALIGN_ALIGNED:
        return t("node_badge_sync"), "ok", "peer_channel_sync_ok_tip"
    if sync_code == MESH_ALIGN_WAITING:
        return t("node_badge_sync_wait"), "warn", "peer_channel_sync_wait_tip"
    # Inconnu / hors sync : neutre (pas d'orange ni de « ? » qui ressemble à une erreur).
    return t("node_badge_sync_unknown"), "unknown", "peer_channel_sync_unknown_tip"


class BatteryGauge(QWidget):
    """Icône batterie remplie + pourcentage / tension à droite."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pct: int | None = None
        self._voltage: float | None = None
        self.setFixedHeight(16)
        self.setMinimumWidth(86)
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

    def set_reading(self, pct: int | None, voltage: float | None = None) -> None:
        self._pct = pct
        self._voltage = voltage
        self.update()
        if pct is None:
            self.setToolTip(t("battery_unknown"))
        elif pct > 100:
            # 101 = alimenté USB, pas de batterie.
            tip = t("battery_usb_tip")
            if voltage is not None and voltage > 0:
                tip = f"{tip} · {voltage:.2f} V"
            self.setToolTip(tip)
        else:
            tip = t("battery_pct", pct=int(pct))
            if voltage is not None and voltage > 0:
                tip = f"{tip} · {voltage:.2f} V"
            self.setToolTip(tip)

    def sizeHint(self) -> QSize:
        return QSize(110, 16)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        tone = battery_tone(self._pct)
        fill = QColor(tone_color(tone))
        muted = QColor(COLOR_MUTED)
        body = QColor(COLOR_PAPER)

        x, y, w, h = 0, 3, 22, 12
        is_usb = self._pct is not None and self._pct > 100
        if is_usb:
            # Prise USB à la place du corps batterie (nœud sur alimentation USB).
            icon_rect = QRectF(1, 0, 18, 18)
            renderer = QSvgRenderer(_lucide_svg(_SVG_PLUG, tone_color(tone)))
            renderer.render(painter, icon_rect)
        else:
            # Corps batterie.
            painter.setPen(QPen(body, 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(x, y, w, h, 2, 2)
            painter.setBrush(body)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(x + w, y + 3, 3, 6, 1, 1)

            if self._pct is not None:
                level = min(100, max(0, int(self._pct)))
                inner_w = max(0, int((w - 4) * (level / 100.0)))
                painter.setBrush(fill)
                painter.drawRoundedRect(x + 2, y + 2, inner_w, h - 4, 1, 1)
            else:
                painter.setPen(QPen(muted, 1.2))
                painter.drawLine(x + 5, y + h - 3, x + w - 5, y + 3)

        painter.setPen(QColor(tone_color(tone) if self._pct is not None else COLOR_MUTED))
        font = QFont(self.font())
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        if self._pct is None:
            text = "—%"
        elif is_usb:
            text = t("battery_usb")
            if self._voltage is not None and self._voltage > 0:
                text = f"{text} {self._voltage:.2f}V"
        else:
            text = f"{int(self._pct)}%"
            if self._voltage is not None and self._voltage > 0:
                text = f"{text} {self._voltage:.2f}V"
        painter.drawText(x + w + 6, 0, self.width() - w - 6, self.height(), Qt.AlignmentFlag.AlignVCenter, text)
        painter.end()


def _rgba(hex_color: str, alpha: float) -> QColor:
    color = QColor(hex_color)
    color.setAlphaF(max(0.0, min(1.0, alpha)))
    return color


def _lucide_svg(inner: str, stroke: str) -> QByteArray:
    """SVG Lucide 24×24, stroke = couleur courante (jamais en dur dans le path)."""
    markup = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        'viewBox="0 0 24 24" fill="none" '
        f'stroke="{stroke}" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round">'
        f"{inner}</svg>"
    )
    return QByteArray(markup.encode("utf-8"))


class StatusChip(QFrame):
    """Pastille bandeau : picto + libellé court. Clic = fiche Infos."""

    clicked = Signal()

    def __init__(self, object_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(28)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 10, 2)
        layout.setSpacing(6)
        self._icon = QLabel()
        self._icon.setFixedSize(16, 16)
        self._text = QLabel("")
        self._text.setObjectName("chipText")
        layout.addWidget(self._icon)
        layout.addWidget(self._text)
        self.hide()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def set_state(
        self,
        *,
        svg: str,
        color: str,
        text: str,
        tip: str,
        tone: str = "",
    ) -> None:
        renderer = QSvgRenderer(_lucide_svg(svg, color))
        pixmap = QPixmap(16, 16)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        self._icon.setPixmap(pixmap)
        self._text.setText(text)
        self._text.setVisible(bool(text))
        self.setToolTip(tip)
        self.setProperty("tone", tone)
        self.style().unpolish(self)
        self.style().polish(self)
        self.show()

    def clear_state(self) -> None:
        self._text.setText("")
        self.setToolTip("")
        self.hide()



class IconToggle(QToolButton):
    """Bouton-icône SVG outline (Lucide), 26×26 — carte / sync / message.

    États visuels : off | on | pending (équivalent classes CSS).
    Aucun texte dans l'icône — tooltips et aria via setToolTip / accessibleName.
    """

    KIND_MAP = "map"
    KIND_SYNC = "sync"
    KIND_MSG = "msg"
    STATE_OFF = "off"
    STATE_ON = "on"
    STATE_PENDING = "pending"

    map_focus = Signal()
    msg_clicked = Signal()

    _SVG_BY_KIND = {
        KIND_MAP: _SVG_MAP_PIN,
        KIND_SYNC: _SVG_REFRESH_CW,
        KIND_MSG: _SVG_MESSAGE,
    }
    _ACCENT_BY_KIND = {
        KIND_MAP: C_MAP,
        KIND_SYNC: C_SYNC,
        KIND_MSG: C_MSG,
    }

    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind
        self._visual = self.STATE_OFF
        self._pin_locked = False
        self.setObjectName("iconToggle")
        self.setCheckable(kind != self.KIND_MSG)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.setFixedSize(26, 26)
        self.setStyleSheet(
            "QToolButton#iconToggle {"
            "  border: none;"
            "  background: transparent;"
            "  padding: 0;"
            "  min-height: 26px;"
            "  min-width: 26px;"
            "  max-height: 26px;"
            "  max-width: 26px;"
            "}"
        )
        self.setAutoRaise(True)
        self._apply_accessible()

    def sizeHint(self) -> QSize:
        return QSize(28, 28)

    def set_pin_locked(self, locked: bool) -> None:
        """Radio locale : toujours visible, clic = centrer seulement."""
        self._pin_locked = locked

    def set_visual_state(self, state: str) -> None:
        """off | on | pending — pilotage visuel indépendant du checked sync."""
        if state not in {self.STATE_OFF, self.STATE_ON, self.STATE_PENDING}:
            state = self.STATE_OFF
        if self._visual != state:
            self._visual = state
            self._apply_accessible()
            self.update()

    def visual_state(self) -> str:
        return self._visual

    def _accent(self) -> str:
        if self._visual == self.STATE_PENDING:
            return C_WARN
        return self._ACCENT_BY_KIND.get(self._kind, C_MAP)

    def _apply_accessible(self) -> None:
        # Équivalent aria-pressed pour les toggles.
        pressed = self._visual in {self.STATE_ON, self.STATE_PENDING}
        name = {
            self.KIND_MAP: t("accessible_map"),
            self.KIND_SYNC: t("accessible_sync"),
            self.KIND_MSG: t("accessible_messages"),
        }.get(self._kind, t("accessible_action"))
        state_word = t("accessible_enabled") if pressed else t("accessible_disabled")
        self.setAccessibleName(name)
        self.setAccessibleDescription(f"{name}, {state_word}")

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self.isEnabled():
            super().mouseReleaseEvent(event)
            return
        if self._kind == self.KIND_MAP:
            self.setDown(False)
            if self._pin_locked:
                self.map_focus.emit()
                event.accept()
                return
            turning_on = not self.isChecked()
            self.setChecked(turning_on)
            self.set_visual_state(self.STATE_ON if turning_on else self.STATE_OFF)
            if turning_on:
                self.map_focus.emit()
            event.accept()
            return
        if self._kind == self.KIND_MSG:
            self.setDown(False)
            self.msg_clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)
        if self._kind == self.KIND_SYNC:
            # Pur toggle : le visuel suit uniquement activé / désactivé.
            self.set_visual_state(
                self.STATE_ON if self.isChecked() else self.STATE_OFF
            )

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        accent = self._accent()
        state = self._visual
        # Message : action permanente — chrome « on » bleu (pas un toggle).
        if self._kind == self.KIND_MSG:
            state = self.STATE_ON
            accent = C_MSG

        down = bool(self.isDown() or self.property("sunk"))
        if down:
            flash = QColor(C_WARN)
            painter.setPen(QPen(flash, 2.0))
            painter.setBrush(flash)
            painter.drawRoundedRect(rect, 7, 7)
            icon_stroke = _theme_palette()["on_accent"]
        elif state == self.STATE_OFF and self._kind != self.KIND_MSG:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            icon_stroke = C_ICON_OFF
        else:
            painter.setPen(QPen(_rgba(accent, 0.55), 1.0))
            painter.setBrush(_rgba(accent, 0.14))
            painter.drawRoundedRect(rect, 7, 7)
            icon_stroke = accent

        # Focus visible : outline 2px uniquement quand le bouton est actif
        # (sinon le contour allumé sur un bouton OFF prête à confusion).
        if self.hasFocus() and state != self.STATE_OFF and not down:
            focus = QPen(QColor(accent), 2.0)
            painter.setPen(focus)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)

        icon = QRectF(0, 0, 15, 15)
        center = rect.center()
        if down:
            center = QPointF(center.x(), center.y() + 1.0)
        icon.moveCenter(center)
        renderer = QSvgRenderer(self._lucide_bytes(icon_stroke))
        renderer.render(painter, icon)
        painter.end()

    def _lucide_bytes(self, stroke: str) -> QByteArray:
        inner = self._SVG_BY_KIND.get(self._kind, _SVG_MAP_PIN)
        return _lucide_svg(inner, stroke)


class NodeCard(QFrame):
    """Ligne nœud dense : id, rôle, batterie, fraîcheur, pictos carte/sync/DM."""

    map_toggled = Signal(str, bool)
    map_focus = Signal(str)
    expect_toggled = Signal(str, bool)
    dm_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.node_id = ""
        self._picked = False
        self._selected = False
        self.setObjectName("nodeCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self.id_label = QLabel("—")
        self.id_label.setObjectName("nodeCardId")
        self.role_label = QLabel("")
        self.role_label.setObjectName("nodeCardRole")
        self.role_label.setWordWrap(False)
        self.meta_label = QLabel("")
        self.meta_label.setObjectName("nodeCardMeta")
        self.fresh_label = QLabel("—")
        self.fresh_label.setObjectName("nodeCardFresh")
        self.fresh_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.battery = BatteryGauge()

        self.map_btn = IconToggle(IconToggle.KIND_MAP)
        self.map_btn.setToolTip(t("node_icon_map_on"))
        self.map_btn.toggled.connect(self._on_pick)
        self.map_btn.map_focus.connect(self._on_map_focus)
        self.sync_btn = IconToggle(IconToggle.KIND_SYNC)
        self.sync_btn.setToolTip(t("node_icon_sync_enable"))
        self.sync_btn.toggled.connect(self._on_expect)
        self.msg_btn = IconToggle(IconToggle.KIND_MSG)
        self.msg_btn.setToolTip(t("node_icon_msg"))
        self.msg_btn.set_visual_state(IconToggle.STATE_ON)
        self.msg_btn.msg_clicked.connect(self._on_dm)
        # Pastille de statut sync, indépendante du toggle (on/off) du bouton.
        self.sync_badge = QLabel("")
        self.sync_badge.setObjectName("nodeSyncBadge")
        # Badge d'état de la dernière instruction (icône + libellé + heure, jamais couleur seule).
        self.instr_badge = QLabel("")
        self.instr_badge.setObjectName("nodeInstrBadge")
        # Chip d'alertes persistantes sur ce nœud (silencieux / batterie / sans accusé).
        self.alert_badge = QLabel("")
        self.alert_badge.setObjectName("nodeAlertBadge")
        # Alias tests (anciennes coches).
        self.pick_box = self.map_btn
        self.expect_box = self.sync_btn

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        top.addWidget(self.id_label, 1)
        top.addWidget(self.battery, 0, Qt.AlignmentFlag.AlignRight)

        # Ligne du nom long (+ fraîcheur).
        mid = QHBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(4)
        mid.addWidget(self.role_label, 1)
        mid.addWidget(self.fresh_label, 0, Qt.AlignmentFlag.AlignRight)

        # Trois toggles alignés, gap 6px, sous le nom long.
        toggles = QHBoxLayout()
        toggles.setContentsMargins(0, 0, 0, 0)
        toggles.setSpacing(6)
        toggles.addWidget(self.map_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        toggles.addWidget(self.sync_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        toggles.addWidget(self.msg_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        toggles.addWidget(self.sync_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        toggles.addWidget(self.instr_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        toggles.addWidget(self.alert_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        toggles.addWidget(self.meta_label, 1, Qt.AlignmentFlag.AlignVCenter)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 5, 8, 5)
        root.setSpacing(2)
        root.addLayout(top)
        root.addLayout(mid)
        root.addLayout(toggles)
        self._apply_chrome()

    def sizeHint(self) -> QSize:
        return QSize(260, 76)

    def _on_pick(self, checked: bool) -> None:
        if self.node_id:
            self.map_toggled.emit(self.node_id, checked)

    def _on_map_focus(self) -> None:
        if self.node_id:
            self.map_focus.emit(self.node_id)

    def _on_expect(self, checked: bool) -> None:
        if self.node_id:
            self.expect_toggled.emit(self.node_id, checked)

    def _on_dm(self) -> None:
        if self.node_id:
            self.dm_requested.emit(self.node_id)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self._apply_chrome()

    def _apply_chrome(self) -> None:
        if self._selected:
            bg = COLOR_CARD_SELECTED
            border = C_MAP  # hilite bleu info comme la maquette
            border_w = 2
        elif self._picked:
            bg = COLOR_CARD_PICKED
            border = COLOR_LINE
            border_w = 1
        else:
            bg = COLOR_CARD
            border = COLOR_LINE
            border_w = 1
        self.setStyleSheet(
            f"""
            QFrame#nodeCard {{
                background: {bg};
                border: {border_w}px solid {border};
                border-radius: 6px;
            }}
            QLabel#nodeCardId {{
                color: {COLOR_PAPER};
                font-weight: 800;
                font-size: 13px;
            }}
            QLabel#nodeCardRole {{
                color: {COLOR_SUB};
                font-size: 11px;
            }}
            QLabel#nodeCardMeta {{
                color: {COLOR_MUTED};
                font-size: 10px;
            }}
            QLabel#nodeSyncBadge {{
                font-size: 9px;
                font-weight: 700;
            }}
            QLabel#nodeInstrBadge {{
                font-size: 10px;
                font-weight: 800;
                padding: 1px 5px;
                border-radius: 4px;
                background: {COLOR_CARD};
            }}
            QLabel#nodeCardFresh {{
                font-weight: 700;
                font-size: 10px;
            }}
            """
        )

    def bind(
        self,
        node: dict,
        *,
        picked: bool,
        ignored: bool,
        sync_code: str,
        sync_tip: str,
        dist_text: str,
        snr_text: str,
        now: float | None = None,
        instr: dict | None = None,
        alert_count: int = 0,
    ) -> None:
        self.node_id = str(node.get("id") or "")
        self._picked = picked
        short = str(node.get("short_name") or "?")
        long_name = str(node.get("long_name") or "")
        is_local = bool(node.get("is_local"))
        if is_local:
            role = t("node_role_local")
            if long_name:
                role = f"{long_name} · {role}"
        else:
            role = long_name or t("node_role_peer")

        age = heard_age_s(node.get("last_heard"), now)
        badge_text, badge_tone, tip_key = node_badge(
            is_local=is_local,
            ignored=ignored,
            sync_code=sync_code,
            age_s=age,
        )
        tip = t(tip_key) if tip_key else sync_tip
        if sync_tip and tip_key.startswith("peer_channel_sync"):
            tip = sync_tip

        self.id_label.setText(short)
        self.role_label.setText(role)
        self.role_label.setToolTip(role)

        battery = node.get("battery")
        try:
            bat_pct = int(battery) if battery is not None else None
        except (TypeError, ValueError):
            bat_pct = None
        voltage = node.get("voltage")
        try:
            bat_v = float(voltage) if voltage is not None else None
        except (TypeError, ValueError):
            bat_v = None
        self.battery.set_reading(bat_pct, bat_v)

        fresh = format_freshness(age)
        fresh_tone = freshness_tone(age)
        self.fresh_label.setText(fresh)
        self.fresh_label.setStyleSheet(
            f"QLabel#nodeCardFresh {{ color: {tone_color(fresh_tone)}; "
            f"font-weight: 700; font-size: 11px; }}"
        )
        if age is None:
            self.fresh_label.setToolTip(t("node_fresh_never"))
        else:
            self.fresh_label.setToolTip(t("node_fresh_tip", age=fresh))

        meta_bits = []
        if snr_text and snr_text != "—":
            meta_bits.append(f"SNR {snr_text}")
        if dist_text and dist_text != "—":
            meta_bits.append(dist_text)
        self.meta_label.setText(" · ".join(meta_bits))

        self.map_btn.blockSignals(True)
        self.map_btn.set_pin_locked(is_local)
        map_on = True if is_local else picked
        self.map_btn.setChecked(map_on)
        self.map_btn.set_visual_state(
            IconToggle.STATE_ON if map_on else IconToggle.STATE_OFF
        )
        self.map_btn.setToolTip(
            t("node_icon_map_on") if map_on else t("node_icon_map_off")
        )
        self.map_btn.setEnabled(True)
        self.map_btn.blockSignals(False)

        self.sync_btn.blockSignals(True)
        if is_local:
            self.sync_btn.setVisible(False)
            self.sync_btn.setChecked(True)
            self.sync_btn.set_visual_state(IconToggle.STATE_ON)
        else:
            self.sync_btn.setVisible(True)
            expected = not ignored
            self.sync_btn.setChecked(expected)
            # Pur toggle : le visuel reflète seulement activé / désactivé.
            self.sync_btn.set_visual_state(
                IconToggle.STATE_ON if expected else IconToggle.STATE_OFF
            )
            self.sync_btn.setToolTip(
                t("node_icon_sync_disable")
                if expected
                else t("node_icon_sync_enable")
            )
        self.sync_btn.blockSignals(False)

        # Pastille de statut sync (aligné / en cours / hors contact / ignoré).
        self.sync_badge.setVisible(not is_local)
        if not is_local:
            self.sync_badge.setText(sync_badge_html(badge_text, badge_tone))
            self.sync_badge.setToolTip(tip or "")

        # Badge d'état de la dernière instruction envoyée à ce nœud (icône + texte + heure).
        if instr and instr.get("status"):
            st = str(instr.get("status") or "")
            kind = str(instr.get("ack_kind") or "mesh")
            at = instr.get("at")
            moment = time.strftime("%H:%M", time.localtime(float(at))) if at else ""
            label = delivery_label(st, "out", ack_kind=kind)
            glyph = delivery_glyph(st, "out", ack_kind=kind)
            tone = delivery_tone(st, "out")
            self.instr_badge.setVisible(True)
            self.instr_badge.setText(f"{glyph} {label} {moment}")
            self.instr_badge.setStyleSheet(
                f"QLabel#nodeInstrBadge {{ color: {tone_color(tone)}; "
                "font-size: 10px; font-weight: 800; "
                f"background: {COLOR_CARD}; padding: 1px 5px; border-radius: 4px; }}"
            )
            self.instr_badge.setToolTip(
                t("instr_badge_tip", status=label.lower(), time=moment)
            )
        else:
            self.instr_badge.setVisible(False)
            self.instr_badge.setText("")

        # Chip d'alertes persistantes (⚠ + nombre, rouge) — texte toujours présent.
        if alert_count > 0:
            self.alert_badge.setVisible(True)
            self.alert_badge.setText(f"⚠ {alert_count}")
            self.alert_badge.setStyleSheet(
                f"QLabel#nodeAlertBadge {{ color: {COLOR_BAD}; "
                "font-size: 10px; font-weight: 800; "
                f"background: {COLOR_CARD}; padding: 1px 5px; border-radius: 4px; }}"
            )
            self.alert_badge.setToolTip(t("node_alert_chip_tip", count=alert_count))
        else:
            self.alert_badge.setVisible(False)
            self.alert_badge.setText("")

        self.msg_btn.setVisible(not is_local)
        self.msg_btn.setEnabled(not is_local)
        self.msg_btn.set_visual_state(IconToggle.STATE_ON)
        self.msg_btn.setToolTip(t("node_icon_msg"))
        self._apply_chrome()


def style_node_list() -> str:
    return f"""
    QListWidget#nodeList {{
        background: #000000;
        border: 1px solid {COLOR_LINE};
        outline: none;
        padding: 2px;
    }}
    QListWidget#nodeList::item {{
        margin: 0 0 4px 0;
        padding: 0;
        border: none;
        background: transparent;
    }}
    QListWidget#nodeList::item:selected {{
        background: transparent;
    }}
    QListWidget#nodeList QScrollBar:vertical {{
        background: {COLOR_CARD};
        width: 14px;
        margin: 0;
        border: 1px solid {COLOR_LINE};
    }}
    QListWidget#nodeList QScrollBar::handle:vertical {{
        background: {C_MAP};
        min-height: 28px;
        border-radius: 2px;
        margin: 2px;
    }}
    QListWidget#nodeList QScrollBar::handle:vertical:hover {{
        background: {COLOR_WARN};
    }}
    QListWidget#nodeList QScrollBar::add-line:vertical,
    QListWidget#nodeList QScrollBar::sub-line:vertical {{
        height: 0;
        background: none;
        border: none;
    }}
    QListWidget#nodeList QScrollBar::add-page:vertical,
    QListWidget#nodeList QScrollBar::sub-page:vertical {{
        background: {COLOR_CARD};
    }}
    """
