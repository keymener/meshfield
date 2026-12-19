# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Dialogues autonomes de l'application PC (extraits de main.py)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
)

from meshfield.i18n import t
from meshfield.tiles import MAX_PRELOAD_TILES, count_tiles, describe_preload


class PreloadDialog(QDialog):
    def __init__(self, bounds: dict, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("dialog_preload_zone_title"))
        self._bounds = bounds
        zoom = int(bounds.get("zoom") or 6)
        zoom = max(0, min(19, zoom))
        self.min_spin = QSpinBox()
        self.max_spin = QSpinBox()
        for spin in (self.min_spin, self.max_spin):
            spin.setRange(0, 19)
        self.min_spin.setValue(zoom)
        self.max_spin.setValue(zoom)
        self.min_spin.setToolTip(t("dialog_preload_zoom_far"))
        self.max_spin.setToolTip(t("dialog_preload_zoom_near"))
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        form = QFormLayout()
        form.addRow(t("dialog_preload_zoom_min"), self.min_spin)
        form.addRow(t("dialog_preload_zoom_max"), self.max_spin)
        form.addRow(self.summary)
        note = QLabel(t("dialog_preload_note", max=MAX_PRELOAD_TILES))
        note.setWordWrap(True)
        buttons = QDialogButtonBox()
        self._ok = buttons.addButton(t("dialog_preload_download"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(t("dialog_preload_cancel_btn"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)
        self.min_spin.valueChanged.connect(self._sync_min)
        self.max_spin.valueChanged.connect(self._sync_max)
        self._refresh()

    def _sync_min(self, value: int) -> None:
        if self.max_spin.value() < value:
            self.max_spin.setValue(value)
        self._refresh()

    def _sync_max(self, value: int) -> None:
        if self.min_spin.value() > value:
            self.min_spin.setValue(value)
        self._refresh()

    def _refresh(self) -> None:
        count = self.tile_count()
        reason = describe_preload(count)
        if reason:
            self.summary.setText(reason)
            self._ok.setEnabled(False)
        else:
            self.summary.setText(t("dialog_preload_summary", count=count))
            self._ok.setEnabled(True)

    def tile_count(self) -> int:
        south, west, north, east = self._corners()
        return count_tiles(
            south,
            west,
            north,
            east,
            self.min_spin.value(),
            self.max_spin.value(),
            cap=MAX_PRELOAD_TILES + 1,
        )

    def _corners(self) -> tuple[float, float, float, float]:
        return (
            float(self._bounds["south"]),
            float(self._bounds["west"]),
            float(self._bounds["north"]),
            float(self._bounds["east"]),
        )

    def selection(self) -> tuple[float, float, float, float, int, int]:
        south, west, north, east = self._corners()
        return south, west, north, east, self.min_spin.value(), self.max_spin.value()
