# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lance l'application depuis le dossier du projet, sans installation préalable."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from meshfield.applog import ensure_stdio

ensure_stdio()

from meshfield.main import main

if __name__ == "__main__":
    main()
