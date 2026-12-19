# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Contrats courts (règle 8) : télémétrie, ACK, tuiles — sans radio ni écran."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, MutableSequence
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class TelemetryPort(Protocol):
    def encode_self_status_or_none(self) -> bytes | None: ...

    def apply_peer_status(self, source: str, info: Mapping[str, Any], channel: int) -> None: ...


@runtime_checkable
class AckPort(Protocol):
    def build_display_ack(self, kind: str, object_id: int, crc: int) -> bytes | None: ...

    def enqueue_display_ack(self, payload: bytes, channel: int) -> None: ...

    def note_peer_display_ack(self, kind: str, object_id: int, crc: int) -> bool: ...

    def poll_queued_ack(self) -> tuple[bytes, int] | None: ...


@runtime_checkable
class TilePort(Protocol):
    def used_bytes(self) -> int: ...

    def set_max_bytes(self, value: int) -> None: ...

    def clear(self) -> None: ...


class WindowTelemetryPort:
    """Adaptateur : délègue aux méthodes existantes de la fenêtre principale."""

    def __init__(self, encode: Callable[[], bytes | None], apply: Callable[..., None]) -> None:
        self._encode = encode
        self._apply = apply

    def encode_self_status_or_none(self) -> bytes | None:
        return self._encode()

    def apply_peer_status(self, source: str, info: Mapping[str, Any], channel: int) -> None:
        self._apply(source, info, channel)


class SyncAckPort:
    """ACK d'affichage + file 1/tic, branché sur [TacticalSync] et une deque partagée."""

    def __init__(self, sync: Any, queue: MutableSequence[tuple[bytes, int]], *, max_queued: int = 32) -> None:
        self._sync = sync
        self._queue = queue
        self._max_queued = max_queued

    def build_display_ack(self, kind: str, object_id: int, crc: int) -> bytes | None:
        return self._sync.ack_for(kind, object_id, crc)

    def enqueue_display_ack(self, payload: bytes, channel: int) -> None:
        raw = bytes(payload)
        # Dédup : même ACK déjà en file → ne pas saturer le tic EU.
        if any(existing == raw for existing, _ch in self._queue):
            return
        self._queue.append((raw, int(channel)))
        while len(self._queue) > self._max_queued:
            self._queue.pop(0)

    def note_peer_display_ack(self, kind: str, object_id: int, crc: int) -> bool:
        return bool(self._sync.on_ack(kind, object_id, crc))

    def poll_queued_ack(self) -> tuple[bytes, int] | None:
        if not self._queue:
            return None
        return self._queue.pop(0)


class TileStoresPort:
    """Somme / plafond / vidage sur les [TileStore] plan + satellite."""

    def __init__(
        self,
        stores: Mapping[str, Any],
        *,
        get_max: Callable[[], int],
        set_max: Callable[[int], None],
        clear: Callable[[], None],
        extras: Callable[[], Iterable[Any]] | None = None,
    ) -> None:
        self._stores = stores
        self._get_max = get_max
        self._set_max = set_max
        self._clear = clear
        self._extras = extras

    def used_bytes(self) -> int:
        total = sum(int(store.used_bytes()) for store in self._stores.values())
        if self._extras is not None:
            total += sum(int(store.used_bytes()) for store in self._extras())
        return int(total)

    def set_max_bytes(self, value: int) -> None:
        self._set_max(int(value))

    def clear(self) -> None:
        self._clear()


# --- Dispatch trames (O) : enregistrer un handler par kind, pas d'ifs ajoutés ailleurs ---

FrameHandler = Callable[[Mapping[str, Any]], None]


class FrameDispatcher:
    """Registre kind → handler. Nouveau type = register(...), pas un if dans l'UI."""

    def __init__(self) -> None:
        self._handlers: dict[str, FrameHandler] = {}

    def register(self, kind: str, handler: FrameHandler) -> None:
        key = str(kind or "").strip()
        if not key:
            raise ValueError("kind de trame requis")
        self._handlers[key] = handler

    def dispatch(self, kind: str, info: Mapping[str, Any]) -> bool:
        handler = self._handlers.get(str(kind or ""))
        if handler is None:
            return False
        handler(info)
        return True

    def known(self) -> frozenset[str]:
        return frozenset(self._handlers)
