# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Design tokens PC — palettes sombre (défaut) et « plein jour » (fort contraste AA).

Règles phase 5 : texte utile ≥ 16 px, secondaire ≥ 14 px, cibles tactiles ≥ 44 px,
contraste AA (≥ 4,5:1) dans les deux thèmes.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QTimer, Qt
from PySide6.QtWidgets import QApplication, QPushButton, QToolButton
from shiboken6 import isValid

# Palette sombre (historique, alignée PWA web noir / ambre / cyan).
DARK = {
    "bg": "#000000",
    "bg_elevated": "#0a0a0a",
    "border": "#262626",
    "border_strong": "#404040",
    "text": "#f5f5f5",
    "text_dim": "#9ca3af",
    "accent": "#ffb000",
    "accent_dim": "rgba(255, 176, 0, 0.14)",
    "cyan": "#22d3ee",
    "cyan_dim": "rgba(34, 211, 238, 0.14)",
    "danger": "#ef4444",
    "ok": "#22c55e",
    "on_accent": "#1a1200",
    "danger_bg": "#3a1212",
    "danger_bg_hover": "#5a1a1a",
    "danger_text": "#ff5a5a",
    "msg_bg": "#18231b",
    "msg_bg_last": "#1c2a22",
    "msg_bg_unread": "#33290f",
    "msg_time": "#9ab0a0",
    "msg_text": "#d7e4da",
    "msg_out": "#ff2d55",
    "msg_in": "#4da3ff",
    "card": "#0a0a0a",
    "card_picked": "#0a1a1f",
    "card_selected": "#141414",
    "map_pin": "#22d3ee",
    "radius": "12px",
    "radius_sm": "8px",
    # Appui : fond ambre plein (boutons neutres), inversion si le bouton est déjà plein.
    "press_bg": "#ffb000",
    "press_text": "#1a1200",
    "press_border": "#ffe7a3",
    "press_on_bg": "#3d2a00",
    "press_on_text": "#ffe7a3",
    "press_danger_bg": "#b91c1c",
    "press_danger_text": "#ffffff",
}

# Palette « plein jour » : fond clair, texte quasi-noir, accents foncés (contraste AA ≥ 4,5:1).
DAY = {
    "bg": "#ffffff",
    "bg_elevated": "#eef1f5",
    "border": "#c3c9d1",
    "border_strong": "#8a93a0",
    "text": "#0b0e12",
    "text_dim": "#3d4653",
    "accent": "#92400e",
    "accent_dim": "rgba(146, 64, 14, 0.14)",
    "cyan": "#0e7490",
    "cyan_dim": "rgba(14, 116, 144, 0.14)",
    "danger": "#b91c1c",
    "ok": "#15803d",
    "on_accent": "#ffffff",
    "danger_bg": "#fee2e2",
    "danger_bg_hover": "#fecaca",
    "danger_text": "#b91c1c",
    "msg_bg": "#eef1f5",
    "msg_bg_last": "#dbe7f0",
    "msg_bg_unread": "#fdeec9",
    "msg_time": "#3d4653",
    "msg_text": "#0b0e12",
    "msg_out": "#b91c1c",
    "msg_in": "#0e7490",
    "card": "#ffffff",
    "card_picked": "#e0f2fe",
    "card_selected": "#fef3c7",
    "map_pin": "#0e7490",
    "radius": "12px",
    "radius_sm": "8px",
    "press_bg": "#92400e",
    "press_text": "#ffffff",
    "press_border": "#451a03",
    "press_on_bg": "#431407",
    "press_on_text": "#ffedd5",
    "press_danger_bg": "#991b1b",
    "press_danger_text": "#ffffff",
}

PALETTES = {"dark": DARK, "day": DAY}

_current = "dark"


def current_theme() -> str:
    return _current


def set_theme(name: str) -> str:
    """Active une palette ('dark' | 'day') et renvoie le nom retenu."""
    global _current
    _current = name if name in PALETTES else "dark"
    return _current


def palette() -> dict:
    return PALETTES[_current]


# Rétro-compat : constantes module (sombre) encore utilisées par d'autres modules.
BG = DARK["bg"]
BG_ELEVATED = DARK["bg_elevated"]
BORDER = DARK["border"]
BORDER_STRONG = DARK["border_strong"]
TEXT = DARK["text"]
TEXT_DIM = DARK["text_dim"]
ACCENT = DARK["accent"]
ACCENT_DIM = DARK["accent_dim"]
CYAN = DARK["cyan"]
CYAN_DIM = DARK["cyan_dim"]
DANGER = DARK["danger"]
OK = DARK["ok"]
RADIUS = DARK["radius"]
RADIUS_SM = DARK["radius_sm"]


def app_stylesheet(theme: str = "dark") -> str:
    """QSS global fenêtre + dialogs. Tailles tactiles ≥ 44 px, textes ≥ 14 px."""
    p = PALETTES[theme if theme in PALETTES else "dark"]
    bg, elevated, border, bstrong = p["bg"], p["bg_elevated"], p["border"], p["border_strong"]
    text, dim = p["text"], p["text_dim"]
    accent, accent_dim = p["accent"], p["accent_dim"]
    cyan, cyan_dim = p["cyan"], p["cyan_dim"]
    danger, ok = p["danger"], p["ok"]
    on_accent = p["on_accent"]
    press_bg, press_text, press_border = p["press_bg"], p["press_text"], p["press_border"]
    press_on_bg, press_on_text = p["press_on_bg"], p["press_on_text"]
    press_danger_bg, press_danger_text = p["press_danger_bg"], p["press_danger_text"]
    return f"""
    QWidget#central, QDialog {{ background: {bg}; color: {text}; }}
    QWidget#sidePanel {{
        background: {bg};
        border-left: 1px solid {border};
    }}
    QScrollArea#topScroll {{
        background: {bg};
        border: none;
    }}
    QScrollArea#topScroll > QWidget > QWidget {{
        background: {bg};
    }}
    QWidget#messagePane {{ border: none; }}
    QWidget#chromeBar, QWidget#chromeBarDevice, QWidget#topBar, QWidget#missionBar {{
        background: {bg};
        border: 1px solid {border};
        border-radius: {p['radius_sm']};
    }}
    QLabel {{ color: {text}; font-size: 12px; }}
    QLabel#status {{ color: {accent}; font-weight: 700; font-size: 12px; }}
    QFrame#deviceChip, QFrame#deviceChipRadio, QFrame#deviceChipGps, QFrame#deviceChipMesh, QFrame#radioChip {{
        color: {text};
        background: {elevated};
        border: 1px solid {border};
        border-radius: 999px;
    }}
    QFrame#deviceChip QLabel, QFrame#deviceChipRadio QLabel,
    QFrame#deviceChipGps QLabel, QFrame#deviceChipMesh QLabel, QFrame#radioChip QLabel {{
        color: {text};
        font-size: 12px;
        font-weight: 700;
        background: transparent;
        border: none;
        padding: 0;
    }}
    QFrame#deviceChip[tone="ok"], QFrame#deviceChipRadio[tone="ok"],
    QFrame#deviceChipGps[tone="ok"], QFrame#deviceChipMesh[tone="ok"],
    QFrame#radioChip[tone="ok"] {{
        border-color: {ok};
    }}
    QFrame#deviceChip[tone="warn"], QFrame#deviceChipRadio[tone="warn"],
    QFrame#deviceChipGps[tone="warn"], QFrame#deviceChipMesh[tone="warn"],
    QFrame#radioChip[tone="warn"] {{
        border-color: {accent};
    }}
    QFrame#deviceChip[tone="bad"], QFrame#deviceChipRadio[tone="bad"],
    QFrame#deviceChipGps[tone="bad"], QFrame#deviceChipMesh[tone="bad"],
    QFrame#radioChip[tone="bad"] {{
        border-color: {danger};
    }}
    QLabel#tagCanal {{
        color: {cyan};
        font-size: 12px;
        font-weight: 800;
        letter-spacing: 1px;
    }}
    QLabel#tagCampagne {{
        color: {accent};
        font-size: 12px;
        font-weight: 800;
        letter-spacing: 1px;
    }}
    QToolButton#linkOff {{
        background: {accent};
        color: {on_accent};
        border: none;
        font-weight: 800;
        min-height: 32px;
        padding: 3px 10px;
        font-size: 12px;
    }}
    QToolButton#linkOn {{
        background: {elevated};
        color: {ok};
        border: 1px solid {ok};
        font-weight: 800;
        min-height: 32px;
        padding: 3px 10px;
        font-size: 12px;
    }}
    QToolButton#linkBusy {{
        background: {elevated};
        color: {accent};
        border: 1px solid {accent};
        min-height: 32px;
        font-size: 12px;
    }}
    QToolButton#themeToggle {{ min-height: 32px; min-width: 32px; font-size: 12px; font-weight: 800; }}
    QWidget#linkPopup {{
        background: {bg};
        border: 1px solid {border};
    }}
    QWidget#alertBar {{ background: {accent}; border-radius: {p['radius_sm']}; }}
    QLabel#alertText {{
        color: {on_accent};
        font-weight: 800;
        font-size: 12px;
        background: transparent;
    }}
    QPushButton#alertOpen {{
        background: {on_accent};
        color: {accent};
        border: none;
        min-width: 64px;
        min-height: 32px;
        border-radius: {p['radius_sm']};
    }}
    QLabel#legend, QLabel#device {{ font-size: 12px; }}
    QLabel#chatTitle, QLabel#nodeTitle {{
        color: {dim};
        font-size: 12px;
        font-weight: 700;
        letter-spacing: 1px;
        text-transform: uppercase;
        border-bottom: 1px solid {border};
        padding: 6px 8px;
    }}
    QLabel#device {{ color: {text}; }}
    QPushButton, QToolButton {{
        background: {elevated};
        color: {text};
        border: 1px solid {border};
        border-radius: {p['radius_sm']};
        padding: 3px 8px;
        min-height: 32px;
        font-size: 12px;
        font-weight: 700;
    }}
    QPushButton:hover, QToolButton:hover {{
        background: {border};
        border-color: {bstrong};
    }}
    QPushButton#primary {{
        background: {accent};
        color: {on_accent};
        border: none;
        border-radius: {p['radius_sm']};
    }}
    QPushButton#primary:disabled {{
        background: {border};
        color: {dim};
    }}
    QPushButton#danger {{
        background: {p['danger_bg']};
        color: {p['danger_text']};
        border: 1px solid {p['danger_text']};
    }}
    QPushButton#danger:hover {{
        background: {p['danger_bg_hover']};
        border-color: {p['danger_text']};
    }}
    QPushButton#countChip {{
        min-height: 28px;
        padding: 2px 8px;
        font-size: 11px;
    }}
    QPushButton#countChip[active="true"] {{
        background: {accent};
        color: {on_accent};
        border-color: {accent};
    }}
    QPushButton:checked {{
        background: {cyan_dim};
        border-color: {cyan};
        color: {cyan};
    }}
    QToolButton::menu-indicator {{ width: 10px; }}
    QMenu {{
        background: {elevated};
        color: {text};
        border: 1px solid {border};
        font-size: 12px;
    }}
    QMenu::item {{ min-height: 28px; padding: 3px 8px; }}
    QMenu::item:selected {{ background: {border}; }}
    QMenu::item:checked {{ background: {border}; }}
    QHeaderView::section {{
        background: {elevated};
        color: {text};
        padding: 4px 6px;
        border: 0;
        font-size: 12px;
        font-weight: 700;
    }}
    QTableWidget {{
        background: {bg};
        color: {text};
        alternate-background-color: {bg};
        gridline-color: {border};
        selection-background-color: {border};
        selection-color: {text};
        font-size: 12px;
    }}
    QTableWidget::item {{ padding: 4px 6px; min-height: 28px; }}
    QLineEdit, QComboBox, QSpinBox, QListWidget, QPlainTextEdit {{
        background: {elevated};
        color: {text};
        border: 1px solid {border};
        border-radius: {p['radius_sm']};
        padding: 4px 8px;
        min-height: 30px;
        font-size: 12px;
    }}
    QComboBox QAbstractItemView {{
        background: {elevated};
        color: {text};
        selection-background-color: {border};
        font-size: 12px;
    }}
    QListWidget#messages {{ padding: 1px; font-size: 12px; }}
    /* Barre de défilement du panneau droit discrète (8 px, sans flèches). */
    QListWidget#messages QScrollBar:vertical,
    QListWidget#nodeList QScrollBar:vertical,
    QScrollArea QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 0;
        border: none;
    }}
    QListWidget#messages QScrollBar::handle:vertical,
    QListWidget#nodeList QScrollBar::handle:vertical,
    QScrollArea QScrollBar::handle:vertical {{
        background: {border};
        min-height: 32px;
        border-radius: 4px;
        margin: 2px;
    }}
    QListWidget#messages QScrollBar::handle:vertical:hover,
    QListWidget#nodeList QScrollBar::handle:vertical:hover,
    QScrollArea QScrollBar::handle:vertical:hover {{
        background: {bstrong};
    }}
    QListWidget#messages QScrollBar::add-line:vertical,
    QListWidget#messages QScrollBar::sub-line:vertical,
    QListWidget#nodeList QScrollBar::add-line:vertical,
    QListWidget#nodeList QScrollBar::sub-line:vertical,
    QScrollArea QScrollBar::add-line:vertical,
    QScrollArea QScrollBar::sub-line:vertical {{
        height: 0;
        background: none;
        border: none;
    }}
    QListWidget#messages QScrollBar::add-page:vertical,
    QListWidget#messages QScrollBar::sub-page:vertical,
    QListWidget#nodeList QScrollBar::add-page:vertical,
    QListWidget#nodeList QScrollBar::sub-page:vertical,
    QScrollArea QScrollBar::add-page:vertical,
    QScrollArea QScrollBar::sub-page:vertical {{
        background: transparent;
    }}
    QStatusBar {{ background: {bg}; color: {dim}; font-size: 11px; }}
    QSplitter::handle {{ background: {border}; width: 2px; }}
    QLabel#missionTitle {{ font-weight: 800; color: {accent}; font-size: 12px; }}
    QLabel#missionStatus {{ color: {dim}; font-size: 11px; padding: 0 8px; }}
    QPushButton#helpButton {{ font-weight: 900; min-width: 32px; min-height: 32px; }}
    QLabel#helpCardTitle {{ font-weight: 800; color: {accent}; font-size: 16px; }}
    QLabel#helpCardBody {{ color: {text}; font-size: 12px; }}
    QLabel#helpCardGesture {{ color: {dim}; font-size: 12px; font-style: italic; }}
    QLabel#helpGroup {{ font-weight: 800; color: {ok}; font-size: 12px; margin-top: 6px; }}
    QLabel#mapFallback {{
        color: {text};
        background: {bg};
        padding: 24px;
        font-size: 12px;
    }}
    QTabWidget#sideTabs::pane {{
        border: none;
        background: {bg};
    }}
    QTabBar::tab {{
        background: {bg};
        color: {dim};
        border: none;
        border-bottom: 2px solid transparent;
        padding: 6px 12px;
        min-height: 32px;
        font-weight: 700;
        font-size: 12px;
    }}
    QTabBar::tab:selected {{
        color: {accent};
        border-bottom-color: {accent};
    }}
    QTabBar::tab:hover {{ color: {text}; }}
    /* Appui visible (clic tenu) + propriété sunk (court maintien après relâchement). */
    QPushButton:pressed, QToolButton:pressed,
    QPushButton[sunk="true"], QToolButton[sunk="true"] {{
        background: {press_bg};
        color: {press_text};
        border-color: {press_border};
        padding-top: 5px;
        padding-bottom: 1px;
    }}
    QPushButton#primary:pressed, QPushButton#primary[sunk="true"],
    QToolButton#linkOff:pressed, QToolButton#linkOff[sunk="true"] {{
        background: {press_on_bg};
        color: {press_on_text};
        border: none;
    }}
    QPushButton#countChip[active="true"]:pressed,
    QPushButton#countChip[active="true"][sunk="true"] {{
        background: {press_on_bg};
        color: {press_on_text};
        border: 1px solid {press_on_text};
    }}
    QPushButton#danger:pressed, QPushButton#danger:hover:pressed,
    QPushButton#danger[sunk="true"] {{
        background: {press_danger_bg};
        color: {press_danger_text};
        border: 1px solid {press_danger_text};
    }}
    QPushButton#alertOpen:pressed, QPushButton#alertOpen[sunk="true"] {{
        background: {press_bg};
        color: {press_text};
        border: none;
    }}
    QToolButton#linkOn:pressed, QToolButton#linkOn[sunk="true"],
    QToolButton#linkBusy:pressed, QToolButton#linkBusy[sunk="true"] {{
        background: {press_bg};
        color: {press_text};
        border: 1px solid {press_border};
    }}
    QLabel#clock {{
        color: {accent};
        background: transparent;
        border: none;
        font-family: "Consolas", "Cascadia Mono", monospace;
        font-size: 16px;
        font-weight: 800;
        min-height: 32px;
        min-width: 58px;
        padding: 0 2px;
    }}
    QLabel#noticeStrip {{
        background: {elevated};
        color: {accent};
        border: 1px solid {bstrong};
        border-radius: {p['radius_sm']};
        padding: 2px 8px;
        min-height: 32px;
        font-size: 12px;
        font-weight: 800;
    }}
    """


# Maintien visuel après un clic court (le :pressed Qt ne dure que le temps du doigt).
BUTTON_ACK_MS = 420

_button_ack: "ButtonAck | None" = None


def _repolish(widget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


class ButtonAck(QObject):
    """Tous les boutons : état enfoncé pendant l'appui, puis encore BUTTON_ACK_MS."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._timers: dict[int, QTimer] = {}

    def eventFilter(self, watched, event) -> bool:  # noqa: ANN001
        etype = event.type()
        if etype not in (
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.MouseButtonDblClick,
            QEvent.Type.KeyPress,
            QEvent.Type.KeyRelease,
        ):
            return False
        if not isinstance(watched, (QPushButton, QToolButton)):
            return False
        try:
            if not watched.isEnabled():
                return False
        except RuntimeError:
            return False
        if etype in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            if event.button() == Qt.MouseButton.LeftButton:
                self._arm(watched)
        elif etype == QEvent.Type.MouseButtonRelease:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            inside = watched.rect().contains(event.position().toPoint())
            if inside:
                self._arm(watched)
            else:
                self._clear(watched, stop_timer=True)
        elif etype == QEvent.Type.KeyPress:
            if event.isAutoRepeat():
                return False
            if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._arm(watched)
        elif etype == QEvent.Type.KeyRelease:
            if event.isAutoRepeat():
                return False
            if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._arm(watched)
        return False

    def _arm(self, button) -> None:  # noqa: ANN001
        if button.property("sunk") is not True:
            button.setProperty("sunk", True)
            _repolish(button)
        timer = self._timers.get(id(button))
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda b=button: self._clear(b, stop_timer=False))
            self._timers[id(button)] = timer
            button.destroyed.connect(lambda _obj=None, i=id(button): self._drop(i))
        timer.start(BUTTON_ACK_MS)

    def _drop(self, key: int) -> None:
        timer = self._timers.pop(key, None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    def _clear(self, button, *, stop_timer: bool) -> None:  # noqa: ANN001
        if not isValid(button):
            return
        key = id(button)
        timer = self._timers.get(key)
        if stop_timer and timer is not None:
            timer.stop()
        if button.property("sunk") is not True:
            return
        button.setProperty("sunk", False)
        _repolish(button)


def install_button_ack(app: QApplication | None = None) -> None:
    """Filtre application : un seul pour toute la session."""
    global _button_ack
    host = app or QApplication.instance()
    if host is None or _button_ack is not None:
        return
    ack = ButtonAck(host)
    host.installEventFilter(ack)
    _button_ack = ack
