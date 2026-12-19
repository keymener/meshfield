# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Bootstrap commun des tests PC.

- ``src/`` sur ``sys.path`` une fois pour toute la session (les modules de
  test n'ont plus à le faire chacun, et l'ordre de collecte n'importe plus).
- ``QT_QPA_PLATFORM=offscreen`` + une **QApplication unique** partagée :
  créer un ``QCoreApplication`` puis un ``QApplication`` dans le même
  process fait avorter Qt (singleton shiboken) — d'où ce point d'entrée unique.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from meshfield.i18n import set_active_locales  # noqa: E402

APP = QApplication.instance() or QApplication([])
# Les tests historiques assertent des libellés FR ; les tests i18n simulent EN explicitement.
set_active_locales(("fr",))
