# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""État de synchronisation tactique regroupé hors de l'UI (extrait de main.py).

``TacticalState`` porte l'état métier de synchro (pairs, join, fetch, files
d'attente, timers de pulse/ACK…). ``MainWindow`` y accède via des propriétés
déléguées : les accès ``self._x`` existants (méthodes métier, tests) sont
préservés à l'identique.

Note Qt : les ``QTimer`` référencés dans ``ack_timers`` / ``pulse_timers`` /
``tactical_pulse_timers`` restent **parentés à MainWindow** (créés avec
``QTimer(self)`` dans les méthodes) — seul le dict qui les référence déménage.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from PySide6.QtCore import QTimer

from meshfield.tactical import (
    FetchSession,
    JoinCatchup,
    PeerSyncBook,
    TacticalSync,
)


@dataclass
class TacticalState:
    """État de synchro tactique partageable et testable sans fenêtre Qt."""
    alert_key: str = ""
    pulse_hold: dict[str, set[str]] = field(default_factory=dict)
    pulse_timers: dict[str, QTimer] = field(default_factory=dict)
    tactical_alert_key: str = ""
    tactical_pulse_timers: dict[str, QTimer] = field(default_factory=dict)
    fetch: FetchSession | None = None
    fetch_line: str = ""
    peers: PeerSyncBook = field(default_factory=PeerSyncBook)
    join: JoinCatchup = field(default_factory=JoinCatchup)
    join_payload: bytes | None = None
    peer_campaign: dict[str, str] = field(default_factory=dict)
    undo_batch: list[dict] | None = None
    ack_timers: dict[int, QTimer] = field(default_factory=dict)
    outbound_wait: deque[int] = field(default_factory=deque)
    # Dernière instruction par nœud : node_id -> {status, at, ack_kind, text} (badge liste + carte).
    last_instr: dict[str, dict] = field(default_factory=dict)
    inventory_rest: list[bytes] = field(default_factory=list)
    ack_rest: list[tuple[bytes, int]] = field(default_factory=list)
    # Inventaire issu d'un truth diverged (pauvre), à rejouer si quota au moment du pull.
    pending_truth_pull: bool = False
    # Offer (0x05) à rejouer si quota au moment du TX.
    pending_offer: tuple[bytes, int, str] | None = None
    # Annonce campagne 0x09 en attente (quota) — avant digest/inventaire.
    pending_campaign_announce: bytes | None = None
    # Partager : la fenêtre journal attend la vraie émission si le quota a différé.
    share_watch: bool = False
    pending_inventory_after_announce: bool = False
    # Dernier escalade inventaire / push / pull après digest divergent (anti-rafale).
    truth_mismatch_at: dict[str, float] = field(default_factory=dict)
    # Offer entendu d'un autre nœud → s'abstenir de push catch-up.
    foreign_offer_until: float = 0.0
    peer_telemetry: dict[str, dict] = field(default_factory=dict)
    next_node_status_at: float = 0.0
    last_node_status_sig: str = ""
    recent_out: list[tuple[str, float]] = field(default_factory=list)
    sync: TacticalSync | None = None
