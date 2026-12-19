# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Widgets de saisie autonomes (extraits de main.py)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QPlainTextEdit


MAX_MSG_BYTES = 200  # Taille utile max d'un paquet texte LoRa.


class MessageInput(QPlainTextEdit):
    """Saisie message : Entrée = envoyer, Maj+Entrée = retour à la ligne."""

    send_requested = Signal()

    def focusInEvent(self, event) -> None:
        # WebView2 (HWND) peut capturer le clavier : forcer le focus Qt.
        super().focusInEvent(event)
        self.activateWindow()
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def keyPressEvent(self, event) -> None:
        if (
            event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            self.send_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class DestComboBox(QComboBox):
    """Canal / nœud : le popup s'élargit aux libellés (évite « Nœud : 6f… »)."""

    _POPUP_PAD = 28
    _POPUP_MAX = 520

    def showPopup(self) -> None:
        metrics = self.fontMetrics()
        widest = self.width()
        for index in range(self.count()):
            widest = max(widest, metrics.horizontalAdvance(self.itemText(index)))
        target = min(widest + self._POPUP_PAD, self._POPUP_MAX)
        view = self.view()
        view.setTextElideMode(Qt.TextElideMode.ElideNone)
        view.setMinimumWidth(max(target, self.width()))
        if widest + self._POPUP_PAD > self._POPUP_MAX:
            view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        else:
            view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        super().showPopup()
