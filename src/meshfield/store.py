# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Historique local des messages, par canal et par nœud."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from meshfield.applog import get_logger

log = get_logger("store")


class MessageStore:
    """SQLite des textos vus pendant que l'application est ouverte."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        con = self._connect()
        try:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    direction TEXT NOT NULL,
                    sender_id TEXT,
                    sender_name TEXT,
                    text TEXT NOT NULL,
                    channel INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS messages_ts ON messages (ts)"
            )
            columns = [row[1] for row in con.execute("PRAGMA table_info(messages)")]
            if "peer_id" not in columns:
                con.execute(
                    "ALTER TABLE messages ADD COLUMN peer_id TEXT NOT NULL DEFAULT ''"
                )
            if "status" not in columns:
                con.execute(
                    "ALTER TABLE messages ADD COLUMN status TEXT NOT NULL DEFAULT ''"
                )
            if "packet_id" not in columns:
                con.execute(
                    "ALTER TABLE messages ADD COLUMN packet_id INTEGER NOT NULL DEFAULT 0"
                )
            if "ack_kind" not in columns:
                con.execute(
                    "ALTER TABLE messages ADD COLUMN ack_kind TEXT NOT NULL DEFAULT ''"
                )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS map_picks (
                    node_id TEXT PRIMARY KEY
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS sync_ignore (
                    node_id TEXT PRIMARY KEY
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS tactical_objects (
                    kind TEXT NOT NULL,
                    object_id INTEGER NOT NULL,
                    icon INTEGER NOT NULL DEFAULT 0,
                    points TEXT NOT NULL,
                    source_id TEXT NOT NULL DEFAULT '',
                    direction TEXT NOT NULL,
                    ts REAL NOT NULL,
                    PRIMARY KEY (kind, object_id)
                )
                """
            )
            tactical_columns = [row[1] for row in con.execute("PRAGMA table_info(tactical_objects)")]
            if "note" not in tactical_columns:
                con.execute(
                    "ALTER TABLE tactical_objects ADD COLUMN note TEXT NOT NULL DEFAULT ''"
                )
            if "author" not in tactical_columns:
                con.execute(
                    "ALTER TABLE tactical_objects ADD COLUMN author TEXT NOT NULL DEFAULT ''"
                )
            for name, ddl in (
                ("uuid", "ALTER TABLE tactical_objects ADD COLUMN uuid TEXT NOT NULL DEFAULT ''"),
                ("created_at", "ALTER TABLE tactical_objects ADD COLUMN created_at INTEGER NOT NULL DEFAULT 0"),
                ("updated_at", "ALTER TABLE tactical_objects ADD COLUMN updated_at INTEGER NOT NULL DEFAULT 0"),
                ("deleted", "ALTER TABLE tactical_objects ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0"),
            ):
                if name not in tactical_columns:
                    con.execute(ddl)
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS app_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS tactical_ack (
                    campaign_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    object_id INTEGER NOT NULL,
                    crc INTEGER NOT NULL,
                    PRIMARY KEY (campaign_id, kind, object_id)
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS tactical_hidden (
                    kind TEXT NOT NULL,
                    object_id INTEGER NOT NULL,
                    crc INTEGER NOT NULL,
                    PRIMARY KEY (kind, object_id)
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS channel_hearers (
                    channel INTEGER NOT NULL,
                    node_id TEXT NOT NULL,
                    PRIMARY KEY (channel, node_id)
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS campaigns (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS truth_snapshots (
                    campaign_id TEXT NOT NULL,
                    set_crc INTEGER NOT NULL,
                    fingerprints BLOB NOT NULL,
                    saved_at INTEGER NOT NULL,
                    PRIMARY KEY (campaign_id, set_crc)
                )
                """
            )
            con.commit()
        finally:
            con.close()
        self.ensure_default_campaign()
        self._ensure_campaign_scope()
        self._migrate_identity_v2()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=5000")
        return con

    def _active_campaign_id_locked(self, con: sqlite3.Connection) -> str:
        """Id campagne active (crée Campagne 1 si besoin). Appeler sous lock."""
        from meshfield.i18n import CAMPAIGN_DEFAULT as DEFAULT_CAMPAIGN_NAME
        from meshfield.tactical import new_campaign_id

        meta = con.execute(
            "SELECT value FROM app_meta WHERE key = 'active_campaign'"
        ).fetchone()
        if meta is not None and str(meta["value"] or "").strip():
            return str(meta["value"])
        row = con.execute("SELECT id FROM campaigns ORDER BY name, id LIMIT 1").fetchone()
        if row is None:
            campaign_id = new_campaign_id()
            con.execute(
                "INSERT INTO campaigns (id, name) VALUES (?, ?)",
                (campaign_id, DEFAULT_CAMPAIGN_NAME),
            )
        else:
            campaign_id = str(row["id"])
        con.execute(
            """
            INSERT INTO app_meta (key, value) VALUES ('active_campaign', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (campaign_id,),
        )
        return campaign_id

    def _ensure_campaign_scope(self) -> None:
        """Objets / hidden scopés par campaign_id (PK composite)."""
        with self._lock:
            con = self._connect()
            try:
                cols = [row[1] for row in con.execute("PRAGMA table_info(tactical_objects)")]
                if "campaign_id" not in cols:
                    active_id = self._active_campaign_id_locked(con)
                    con.execute(
                        """
                        CREATE TABLE tactical_objects_scoped (
                            campaign_id TEXT NOT NULL,
                            kind TEXT NOT NULL,
                            object_id INTEGER NOT NULL,
                            icon INTEGER NOT NULL DEFAULT 0,
                            points TEXT NOT NULL,
                            source_id TEXT NOT NULL DEFAULT '',
                            direction TEXT NOT NULL,
                            ts REAL NOT NULL,
                            note TEXT NOT NULL DEFAULT '',
                            author TEXT NOT NULL DEFAULT '',
                            uuid TEXT NOT NULL DEFAULT '',
                            created_at INTEGER NOT NULL DEFAULT 0,
                            updated_at INTEGER NOT NULL DEFAULT 0,
                            deleted INTEGER NOT NULL DEFAULT 0,
                            PRIMARY KEY (campaign_id, kind, object_id)
                        )
                        """
                    )
                    con.execute(
                        """
                        INSERT INTO tactical_objects_scoped (
                            campaign_id, kind, object_id, icon, points, source_id, direction, ts,
                            note, author, uuid, created_at, updated_at, deleted
                        )
                        SELECT ?, kind, object_id, icon, points, source_id, direction, ts,
                               note, author, uuid, created_at, updated_at, deleted
                        FROM tactical_objects
                        """,
                        (active_id,),
                    )
                    con.execute("DROP TABLE tactical_objects")
                    con.execute(
                        "ALTER TABLE tactical_objects_scoped RENAME TO tactical_objects"
                    )
                hidden_cols = [
                    row[1] for row in con.execute("PRAGMA table_info(tactical_hidden)")
                ]
                if "campaign_id" not in hidden_cols:
                    active_id = self._active_campaign_id_locked(con)
                    con.execute(
                        """
                        CREATE TABLE tactical_hidden_scoped (
                            campaign_id TEXT NOT NULL,
                            kind TEXT NOT NULL,
                            object_id INTEGER NOT NULL,
                            crc INTEGER NOT NULL,
                            PRIMARY KEY (campaign_id, kind, object_id)
                        )
                        """
                    )
                    con.execute(
                        """
                        INSERT INTO tactical_hidden_scoped (campaign_id, kind, object_id, crc)
                        SELECT ?, kind, object_id, crc FROM tactical_hidden
                        """,
                        (active_id,),
                    )
                    con.execute("DROP TABLE tactical_hidden")
                    con.execute(
                        "ALTER TABLE tactical_hidden_scoped RENAME TO tactical_hidden"
                    )
                con.commit()
            finally:
                con.close()

    def _migrate_identity_v2(self) -> None:
        """Migration « option B / v2 » (une fois, au démarrage du store).

        - id3 dérivé = (b0<<16)|(b1<<8)|(b2|0x80) sur les 3 premiers octets de
          l'ancien uuid : déterministe (même uuid → même id3 sur tous les appareils).
        - uuid stocké = 16 premiers caractères hex ; uuid vide → 16 hex aléatoires.
        - Collisions locales résolues en incrémentant l'octet bas (0x80..0xFF, wrap 0x80).
        - tactical_ack / tactical_hidden ré-idés avec le même mapping, orphelins supprimés.
        - truth_snapshots vidés (format de blob changé) ; sync_ignore est clé par
          node_id (pas object_id) → intact.
        """
        from meshfield.tactical import derive_id3_from_uuid, uuid8_hex

        with self._lock:
            con = self._connect()
            try:
                flag = con.execute(
                    "SELECT value FROM app_meta WHERE key = 'identity_v2_done'"
                ).fetchone()
                if flag is not None and str(flag["value"] or "") == "1":
                    return
                rows = con.execute(
                    "SELECT campaign_id, kind, object_id, uuid FROM tactical_objects"
                ).fetchall()
                # (campaign_id, kind, old_id) → (new_id3, uuid8)
                mapping: dict[tuple[str, str, int], tuple[int, str]] = {}
                per_scope: dict[tuple[str, str], list[list]] = {}
                warned_empty = 0
                for row in rows:
                    campaign_id = str(row["campaign_id"] or "")
                    kind = str(row["kind"] or "")
                    old_id = int(row["object_id"] or 0)
                    hex8 = uuid8_hex(row["uuid"])
                    if not hex8:
                        hex8 = uuid.uuid4().hex[:16]
                        warned_empty += 1
                        log.warning(
                            "Identity v2 migration: empty uuid for %s#%s (campaign %s) → random uuid8",
                            kind,
                            old_id,
                            campaign_id[:8],
                        )
                    id3 = derive_id3_from_uuid(hex8)
                    mapping[(campaign_id, kind, old_id)] = (id3, hex8)
                    per_scope.setdefault((campaign_id, kind), []).append([old_id, id3, hex8])
                # Local collision resolution, per (campaign, kind).
                collisions = 0
                for (campaign_id, kind), members in per_scope.items():
                    used = {member[1] for member in members}
                    groups: dict[int, list[list]] = {}
                    for member in members:
                        groups.setdefault(member[1], []).append(member)
                    for derived_id3 in sorted(groups):
                        group = sorted(groups[derived_id3], key=lambda member: member[2])
                        for member in group[1:]:
                            b0 = (derived_id3 >> 16) & 0xFF
                            b1 = (derived_id3 >> 8) & 0xFF
                            b2 = derived_id3 & 0xFF
                            candidate = derived_id3
                            guard = 0
                            while candidate in used:
                                b2 += 1
                                if b2 > 0xFF:
                                    b2 = 0x80
                                candidate = (b0 << 16) | (b1 << 8) | b2
                                guard += 1
                                if guard > 128:
                                    log.error(
                                        "Identity v2 migration: no free id3 left for %s#%s (campaign %s)",
                                        kind,
                                        member[0],
                                        campaign_id[:8],
                                    )
                                    break
                            member[1] = candidate
                            used.add(candidate)
                            mapping[(campaign_id, kind, member[0])] = (candidate, member[2])
                            collisions += 1
                # Phase 1: temporary negative ids (avoids PK conflicts during re-id).
                for index, (key, _target) in enumerate(mapping.items()):
                    con.execute(
                        "UPDATE tactical_objects SET object_id = ?"
                        " WHERE campaign_id = ? AND kind = ? AND object_id = ?",
                        (-(index + 1), *key),
                    )
                # Phase 2: final id3 + uuid8.
                for index, (key, (new_id, hex8)) in enumerate(mapping.items()):
                    con.execute(
                        "UPDATE tactical_objects SET object_id = ?, uuid = ?"
                        " WHERE campaign_id = ? AND kind = ? AND object_id = ?",
                        (new_id, hex8, key[0], key[1], -(index + 1)),
                    )
                # Re-id tactical_ack / tactical_hidden with the same mapping.
                for table in ("tactical_ack", "tactical_hidden"):
                    trows = con.execute(
                        f"SELECT campaign_id, kind, object_id FROM {table}"
                    ).fetchall()
                    pending: list[tuple[tuple[str, str, int], int, int]] = []
                    for index, trow in enumerate(trows):
                        key = (
                            str(trow["campaign_id"] or ""),
                            str(trow["kind"] or ""),
                            int(trow["object_id"] or 0),
                        )
                        target = mapping.get(key)
                        if target is None:
                            # Orphan (old id unknown to the mapping) → drop.
                            con.execute(
                                f"DELETE FROM {table}"
                                " WHERE campaign_id = ? AND kind = ? AND object_id = ?",
                                key,
                            )
                            continue
                        temp = -(index + 1)
                        con.execute(
                            f"UPDATE {table} SET object_id = ?"
                            " WHERE campaign_id = ? AND kind = ? AND object_id = ?",
                            (temp, *key),
                        )
                        pending.append((key, temp, target[0]))
                    for key, temp, new_id in pending:
                        con.execute(
                            f"UPDATE {table} SET object_id = ?"
                            " WHERE campaign_id = ? AND kind = ? AND object_id = ?",
                            (new_id, key[0], key[1], temp),
                        )
                # truth_snapshots: blob format changed → wiped.
                con.execute("DELETE FROM truth_snapshots")
                con.execute(
                    """
                    INSERT INTO app_meta (key, value) VALUES ('identity_v2_done', '1')
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """
                )
                con.commit()
                log.info(
                    "Identity v2 migration done: %d row(s) re-idded, %d collision(s) resolved, %d empty uuid(s) regenerated",
                    len(mapping),
                    collisions,
                    warned_empty,
                )
            finally:
                con.close()

    def add(
        self,
        direction: str,
        sender_id: str,
        sender_name: str,
        text: str,
        channel: int = 0,
        peer_id: str = "",
        status: str = "",
        packet_id: int = 0,
        ack_kind: str = "",
        ts: float | None = None,
    ) -> dict:
        moment = time.time() if ts is None else ts
        with self._lock:
            con = self._connect()
            try:
                cursor = con.execute(
                    """
                    INSERT INTO messages
                        (ts, direction, sender_id, sender_name, text, channel, peer_id,
                         status, packet_id, ack_kind)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        moment,
                        direction,
                        sender_id,
                        sender_name,
                        text,
                        channel,
                        peer_id or "",
                        status,
                        int(packet_id or 0),
                        ack_kind or "",
                    ),
                )
                row_id = int(cursor.lastrowid or 0)
                con.commit()
            finally:
                con.close()
        return {
            "id": row_id,
            "ts": moment,
            "direction": direction,
            "sender_id": sender_id,
            "sender_name": sender_name,
            "text": text,
            "channel": channel,
            "peer_id": peer_id or "",
            "status": status,
            "packet_id": int(packet_id or 0),
            "ack_kind": ack_kind or "",
        }

    def find_packet(self, packet_id: int) -> dict | None:
        if not packet_id:
            return None
        with self._lock:
            con = self._connect()
            try:
                row = con.execute(
                    """
                    SELECT id, ts, direction, sender_id, sender_name, text, channel,
                           peer_id, status, packet_id, ack_kind
                    FROM messages
                    WHERE packet_id = ?
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (int(packet_id),),
                ).fetchone()
            finally:
                con.close()
        return dict(row) if row else None

    def set_status(self, packet_id: int, status: str) -> dict | None:
        if not packet_id:
            return None
        with self._lock:
            con = self._connect()
            try:
                con.execute(
                    "UPDATE messages SET status = ? WHERE packet_id = ?",
                    (status, int(packet_id)),
                )
                con.commit()
            finally:
                con.close()
        return self.find_packet(packet_id)

    def update_message(
        self,
        row_id: int,
        *,
        packet_id: int | None = None,
        status: str | None = None,
        ack_kind: str | None = None,
        sender_name: str | None = None,
    ) -> dict | None:
        """Met à jour une ligne messages par id local (envoi optimiste → radio)."""
        if not row_id:
            return None
        fields: list[str] = []
        values: list = []
        if packet_id is not None:
            fields.append("packet_id = ?")
            values.append(int(packet_id))
        if status is not None:
            fields.append("status = ?")
            values.append(status)
        if ack_kind is not None:
            fields.append("ack_kind = ?")
            values.append(ack_kind)
        if sender_name is not None:
            fields.append("sender_name = ?")
            values.append(sender_name)
        if not fields:
            return self.get_message(row_id)
        values.append(int(row_id))
        with self._lock:
            con = self._connect()
            try:
                con.execute(
                    f"UPDATE messages SET {', '.join(fields)} WHERE id = ?",
                    values,
                )
                con.commit()
            finally:
                con.close()
        return self.get_message(row_id)

    def get_message(self, row_id: int) -> dict | None:
        if not row_id:
            return None
        with self._lock:
            con = self._connect()
            try:
                row = con.execute(
                    """
                    SELECT id, ts, direction, sender_id, sender_name, text, channel,
                           peer_id, status, packet_id, ack_kind
                    FROM messages
                    WHERE id = ?
                    """,
                    (int(row_id),),
                ).fetchone()
            finally:
                con.close()
        return dict(row) if row else None

    def recent(self, channel: int = 0, peer_id: str = "", limit: int = 500) -> list[dict]:
        """Fil d'un canal (peer_id vide) ou d'une conversation directe."""
        with self._lock:
            con = self._connect()
            try:
                if peer_id:
                    rows = con.execute(
                        """
                        SELECT id, ts, direction, sender_id, sender_name, text, channel,
                               peer_id, status, packet_id, ack_kind
                        FROM messages
                        WHERE IFNULL(peer_id, '') = ?
                        ORDER BY ts DESC, id DESC
                        LIMIT ?
                        """,
                        (peer_id, limit),
                    ).fetchall()
                else:
                    rows = con.execute(
                        """
                        SELECT id, ts, direction, sender_id, sender_name, text, channel,
                               peer_id, status, packet_id, ack_kind
                        FROM messages
                        WHERE channel = ? AND IFNULL(peer_id, '') = ''
                        ORDER BY ts DESC, id DESC
                        LIMIT ?
                        """,
                        (channel, limit),
                    ).fetchall()
            finally:
                con.close()
        return [dict(row) for row in reversed(rows)]

    def channel_senders(self, channel: int) -> set[str]:
        """Nœuds qui ont envoyé un message sur ce canal (pas un message direct)."""
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute(
                    """
                    SELECT DISTINCT sender_id FROM messages
                    WHERE channel = ?
                      AND IFNULL(peer_id, '') = ''
                      AND IFNULL(sender_id, '') != ''
                    """,
                    (int(channel),),
                ).fetchall()
            finally:
                con.close()
        return {str(row[0]) for row in rows if row[0]}

    def note_channel_hearer(self, channel: int, node_id: str) -> None:
        """Mémorise qu'un nœud a été entendu sur ce canal (texto, tactique, etc.)."""
        nid = str(node_id or "").strip()
        if not nid:
            return
        with self._lock:
            con = self._connect()
            try:
                con.execute(
                    """
                    INSERT OR IGNORE INTO channel_hearers (channel, node_id)
                    VALUES (?, ?)
                    """,
                    (int(channel), nid),
                )
                con.commit()
            finally:
                con.close()

    def drop_channel_hearer(self, channel: int, node_id: str) -> None:
        """Retire un nœud d'un index canal (ex. bascule primary → privé)."""
        nid = str(node_id or "").strip()
        if not nid:
            return
        with self._lock:
            con = self._connect()
            try:
                con.execute(
                    "DELETE FROM channel_hearers WHERE channel = ? AND node_id = ?",
                    (int(channel), nid),
                )
                con.commit()
            finally:
                con.close()

    def clear_channel_hearers(self) -> None:
        """Efface tous les écouteurs canal."""
        with self._lock:
            con = self._connect()
            try:
                con.execute("DELETE FROM channel_hearers")
                con.commit()
            finally:
                con.close()

    def all_channel_hearers(self) -> dict[int, set[str]]:
        """Hearers groupés par index canal."""
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute(
                    """
                    SELECT channel, node_id FROM channel_hearers
                    WHERE IFNULL(node_id, '') != ''
                    """
                ).fetchall()
            finally:
                con.close()
        found: dict[int, set[str]] = {}
        for channel, node_id in rows:
            try:
                index = int(channel)
            except (TypeError, ValueError):
                continue
            found.setdefault(index, set()).add(str(node_id))
        return found

    def remap_channel_hearers(
        self,
        old_signature: list[tuple[int, str, str]],
        new_channels: list[dict],
    ) -> None:
        """Réattribue les hearers par **nom** de canal (stable si LongFast↔Phoebe swap)."""
        by_index = self.all_channel_hearers()
        by_name: dict[str, set[str]] = {}
        for index, name, _role in old_signature or []:
            key = str(name or "").strip().casefold()
            if not key:
                key = f"#{int(index)}"
            by_name.setdefault(key, set()).update(by_index.get(int(index), set()))
        self.clear_channel_hearers()
        for channel in new_channels or []:
            try:
                index = int(channel.get("index") if channel.get("index") is not None else 0)
            except (TypeError, ValueError):
                index = 0
            name = str(channel.get("name") or "").strip()
            key = name.casefold() if name else f"#{index}"
            for node_id in by_name.get(key, set()):
                self.note_channel_hearer(index, node_id)

    def channel_hearers(self, channel: int) -> set[str]:
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute(
                    """
                    SELECT node_id FROM channel_hearers
                    WHERE channel = ? AND IFNULL(node_id, '') != ''
                    """,
                    (int(channel),),
                ).fetchall()
            finally:
                con.close()
        return {str(row[0]) for row in rows if row[0]}

    def channel_members(self, channel: int) -> set[str]:
        """Nœuds du canal : écoute radio mémorisée (NodeInfo primary / TX décodés)."""
        return self.channel_hearers(channel)

    def messages_about(self, node_id: str, limit: int = 6) -> list[dict]:
        """Derniers messages envoyés par ce nœud ou échangés en direct avec lui."""
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute(
                    """
                    SELECT id, ts, direction, sender_id, sender_name, text, channel, peer_id
                    FROM messages
                    WHERE sender_id = ? OR IFNULL(peer_id, '') = ?
                    ORDER BY ts DESC, id DESC
                    LIMIT ?
                    """,
                    (node_id, node_id, int(limit)),
                ).fetchall()
            finally:
                con.close()
        return [dict(row) for row in reversed(rows)]

    def map_picks(self) -> set[str]:
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute("SELECT node_id FROM map_picks").fetchall()
            finally:
                con.close()
        return {str(row[0]) for row in rows if row[0]}

    def set_map_pick(self, node_id: str, picked: bool) -> None:
        if not node_id:
            return
        with self._lock:
            con = self._connect()
            try:
                if picked:
                    con.execute(
                        "INSERT OR IGNORE INTO map_picks (node_id) VALUES (?)",
                        (node_id,),
                    )
                else:
                    con.execute("DELETE FROM map_picks WHERE node_id = ?", (node_id,))
                con.commit()
            finally:
                con.close()

    def sync_ignore(self) -> set[str]:
        """Nœuds exclus du verdict sync canal (éteints, hors mission, …)."""
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute("SELECT node_id FROM sync_ignore").fetchall()
            finally:
                con.close()
        return {str(row[0]) for row in rows if row[0]}

    def set_sync_ignore(self, node_id: str, ignored: bool) -> None:
        if not node_id:
            return
        with self._lock:
            con = self._connect()
            try:
                if ignored:
                    con.execute(
                        "INSERT OR IGNORE INTO sync_ignore (node_id) VALUES (?)",
                        (node_id,),
                    )
                else:
                    con.execute("DELETE FROM sync_ignore WHERE node_id = ?", (node_id,))
                con.commit()
            finally:
                con.close()

    def upsert_tactical(
        self,
        kind: str,
        object_id: int,
        icon: int,
        points: list,
        source_id: str = "",
        direction: str = "out",
        ts: float | None = None,
        note: str = "",
        author: str = "",
        uuid_value: str = "",
        created_at: int = 0,
        updated_at: int = 0,
        deleted: int = 0,
    ) -> dict:
        """Remplace l'objet du même identifiant. L'écriture locale est toujours appliquée."""
        moment = time.time() if ts is None else ts
        encoded = json.dumps(points, separators=(",", ":"))
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                con.execute(
                    """
                    INSERT INTO tactical_objects
                        (campaign_id, kind, object_id, icon, points, source_id, direction, ts, note, author,
                         uuid, created_at, updated_at, deleted)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(campaign_id, kind, object_id) DO UPDATE SET
                        icon = excluded.icon,
                        points = excluded.points,
                        source_id = excluded.source_id,
                        direction = excluded.direction,
                        ts = excluded.ts,
                        note = excluded.note,
                        author = excluded.author,
                        uuid = excluded.uuid,
                        created_at = excluded.created_at,
                        updated_at = excluded.updated_at,
                        deleted = excluded.deleted
                    """,
                    (
                        campaign_id,
                        kind,
                        int(object_id),
                        int(icon or 0),
                        encoded,
                        source_id or "",
                        direction,
                        moment,
                        note or "",
                        author or "",
                        uuid_value or "",
                        int(created_at or 0),
                        int(updated_at or 0),
                        1 if deleted else 0,
                    ),
                )
                con.commit()
            finally:
                con.close()
        return {
            "kind": kind,
            "object_id": int(object_id),
            "icon": int(icon or 0),
            "points": points,
            "source_id": source_id or "",
            "direction": direction,
            "ts": moment,
            "note": note or "",
            "author": author or "",
            "uuid": uuid_value or "",
            "created_at": int(created_at or 0),
            "updated_at": int(updated_at or 0),
            "deleted": 1 if deleted else 0,
        }

    def hide_tactical(self, rows: list[dict]) -> None:
        """Marque une suppression logique et retient l'empreinte de la version retirée."""
        stamp = int(time.time())
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                for row in rows:
                    kind = row["kind"]
                    object_id = int(row["object_id"])
                    con.execute(
                        """
                        INSERT INTO tactical_hidden (campaign_id, kind, object_id, crc)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(campaign_id, kind, object_id) DO UPDATE SET crc = excluded.crc
                        """,
                        (campaign_id, kind, object_id, int(row["crc"]) & 0xFFFFFFFF),
                    )
                    current = con.execute(
                        """
                        SELECT uuid, created_at, updated_at FROM tactical_objects
                        WHERE campaign_id = ? AND kind = ? AND object_id = ?
                        """,
                        (campaign_id, kind, object_id),
                    ).fetchone()
                    if current is None:
                        continue
                    ident = current["uuid"] or uuid.uuid4().hex[:16]
                    created = int(current["created_at"] or 0) or stamp
                    updated = stamp if stamp > int(current["updated_at"] or 0) else int(current["updated_at"]) + 1
                    con.execute(
                        """
                        UPDATE tactical_objects
                        SET deleted = 1, direction = 'out', uuid = ?, created_at = ?, updated_at = ?
                        WHERE campaign_id = ? AND kind = ? AND object_id = ?
                        """,
                        (ident, created, updated, campaign_id, kind, object_id),
                    )
                con.commit()
            finally:
                con.close()

    def hidden_tactical(self) -> list[dict]:
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                rows = con.execute(
                    """
                    SELECT kind, object_id, crc FROM tactical_hidden
                    WHERE campaign_id = ?
                    ORDER BY kind, object_id
                    """,
                    (campaign_id,),
                ).fetchall()
            finally:
                con.close()
        return [dict(row) for row in rows]

    def remember_display(self, marks: list[tuple[str, int, int]]) -> None:
        """Mémorise l'ACK d'affichage (empreinte) pour la campagne active."""
        if not marks:
            return
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                for kind, object_id, crc in marks:
                    if not kind:
                        continue
                    con.execute(
                        """
                        INSERT INTO tactical_ack (campaign_id, kind, object_id, crc)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(campaign_id, kind, object_id) DO UPDATE SET crc = excluded.crc
                        """,
                        (campaign_id, str(kind), int(object_id), int(crc) & 0xFFFFFFFF),
                    )
                con.commit()
            finally:
                con.close()

    def display_acks(self) -> dict[tuple[str, int], int]:
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                rows = con.execute(
                    """
                    SELECT kind, object_id, crc FROM tactical_ack
                    WHERE campaign_id = ?
                    """,
                    (campaign_id,),
                ).fetchall()
            finally:
                con.close()
        return {
            (str(row["kind"]), int(row["object_id"])): int(row["crc"]) & 0xFFFFFFFF
            for row in rows
        }

    def hidden_crc(self, kind: str, object_id: int) -> int | None:
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                row = con.execute(
                    """
                    SELECT crc FROM tactical_hidden
                    WHERE campaign_id = ? AND kind = ? AND object_id = ?
                    """,
                    (campaign_id, kind, int(object_id)),
                ).fetchone()
            finally:
                con.close()
        if row is None:
            return None
        return int(row["crc"]) & 0xFFFFFFFF

    def lift_hidden(self, kind: str, object_id: int) -> None:
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                con.execute(
                    """
                    DELETE FROM tactical_hidden
                    WHERE campaign_id = ? AND kind = ? AND object_id = ?
                    """,
                    (campaign_id, kind, int(object_id)),
                )
                con.commit()
            finally:
                con.close()

    def reid_tactical(self, kind: str, old_id: int, new_id: int) -> bool:
        """Ré-id une ligne locale (convergence de jumeau uuid8) : old_id → new_id.

        Met à jour tactical_objects + tactical_ack + tactical_hidden (clés
        (campaign_id, kind, object_id)) pour la campagne active. False si la
        ligne source est absente ou si un conflit de clé empêchait la bascule.
        """
        old_id = int(old_id)
        new_id = int(new_id)
        if old_id == new_id:
            return False
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                source = con.execute(
                    "SELECT 1 FROM tactical_objects"
                    " WHERE campaign_id = ? AND kind = ? AND object_id = ?",
                    (campaign_id, kind, old_id),
                ).fetchone()
                if source is None:
                    return False
                conflict = con.execute(
                    "SELECT 1 FROM tactical_objects"
                    " WHERE campaign_id = ? AND kind = ? AND object_id = ?",
                    (campaign_id, kind, new_id),
                ).fetchone()
                if conflict is not None:
                    log.error(
                        "Re-id refused %s#%s → %s: target key already exists",
                        kind,
                        old_id,
                        new_id,
                    )
                    return False
                con.execute(
                    "UPDATE tactical_objects SET object_id = ?"
                    " WHERE campaign_id = ? AND kind = ? AND object_id = ?",
                    (new_id, campaign_id, kind, old_id),
                )
                for table in ("tactical_ack", "tactical_hidden"):
                    # Une entrée déjà présente sur la nouvelle clé est remplacé.
                    con.execute(
                        f"DELETE FROM {table}"
                        " WHERE campaign_id = ? AND kind = ? AND object_id = ?",
                        (campaign_id, kind, new_id),
                    )
                    con.execute(
                        f"UPDATE {table} SET object_id = ?"
                        " WHERE campaign_id = ? AND kind = ? AND object_id = ?",
                        (new_id, campaign_id, kind, old_id),
                    )
                con.commit()
                return True
            finally:
                con.close()

    def clear_hidden(self) -> None:
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                con.execute(
                    "DELETE FROM tactical_hidden WHERE campaign_id = ?",
                    (campaign_id,),
                )
                con.commit()
            finally:
                con.close()

    def purge_deleted(self) -> list[tuple[str, int]]:
        """Retire les tombstones locaux (campagne active). Pour Récupérer / LWW."""
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                rows = con.execute(
                    """
                    SELECT kind, object_id FROM tactical_objects
                    WHERE campaign_id = ? AND deleted != 0
                    """,
                    (campaign_id,),
                ).fetchall()
                keys = [(str(row["kind"]), int(row["object_id"])) for row in rows]
                if keys:
                    con.execute(
                        """
                        DELETE FROM tactical_objects
                        WHERE campaign_id = ? AND deleted != 0
                        """,
                        (campaign_id,),
                    )
                    con.commit()
            finally:
                con.close()
        return keys

    def tactical_objects(self) -> list[dict]:
        return [item for item in self.tactical_known() if not item.get("deleted")]

    def tactical_known(self) -> list[dict]:
        """Objets visibles et suppressions logiques de la campagne active."""
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                rows = con.execute(
                    """
                    SELECT kind, object_id, icon, points, source_id, direction, ts, note, author,
                           uuid, created_at, updated_at, deleted
                    FROM tactical_objects
                    WHERE campaign_id = ?
                    ORDER BY ts, kind, object_id
                    """,
                    (campaign_id,),
                ).fetchall()
            finally:
                con.close()
        found = []
        for row in rows:
            item = dict(row)
            try:
                item["points"] = json.loads(item["points"])
            except (TypeError, json.JSONDecodeError):
                item["points"] = []
            item["deleted"] = int(item.get("deleted") or 0)
            item["created_at"] = int(item.get("created_at") or 0)
            item["updated_at"] = int(item.get("updated_at") or 0)
            found.append(item)
        return found

    def merge_remote(self, obj: dict) -> bool:
        """Enregistre la révision reçue si elle est plus récente. False si elle est ignorée."""
        from meshfield.tactical import accept_revision

        kind = obj.get("kind") or ""
        object_id = int(obj.get("object_id") or 0)
        incoming = int(obj.get("updated_at") or 0)
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                current = con.execute(
                    """
                    SELECT updated_at, uuid FROM tactical_objects
                    WHERE campaign_id = ? AND kind = ? AND object_id = ?
                    """,
                    (campaign_id, kind, object_id),
                ).fetchone()
                if current is not None:
                    # Vraie collision d'id : uuid8 local non vide différent de
                    # l'uuid entrant → refus sans écriture (log détaillé dans
                    # _on_tactical côté UI). Les cas limites (uuid entrant vide)
                    # gardent le comportement CASE WHEN de la requête ci-dessous.
                    local_uuid = str(current["uuid"] or "").strip()
                    incoming_uuid = str(obj.get("uuid") or "").strip()
                    if local_uuid and incoming_uuid and local_uuid != incoming_uuid:
                        return False
                    if not accept_revision(int(current["updated_at"] or 0), incoming):
                        return False
                encoded = json.dumps(obj.get("points") or [], separators=(",", ":"))
                con.execute(
                    """
                    INSERT INTO tactical_objects
                        (campaign_id, kind, object_id, icon, points, source_id, direction, ts, note, author,
                         uuid, created_at, updated_at, deleted)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(campaign_id, kind, object_id) DO UPDATE SET
                        icon = excluded.icon,
                        points = excluded.points,
                        source_id = excluded.source_id,
                        direction = excluded.direction,
                        ts = excluded.ts,
                        note = excluded.note,
                        author = excluded.author,
                        uuid = CASE WHEN excluded.uuid = '' THEN tactical_objects.uuid ELSE excluded.uuid END,
                        created_at = CASE
                            WHEN tactical_objects.created_at > 0 THEN tactical_objects.created_at
                            ELSE excluded.created_at
                        END,
                        updated_at = excluded.updated_at,
                        deleted = excluded.deleted
                    """,
                    (
                        campaign_id,
                        kind,
                        object_id,
                        int(obj.get("icon") or 0),
                        encoded,
                        obj.get("source_id") or "",
                        obj.get("direction") or "in",
                        time.time(),
                        obj.get("note") or "",
                        obj.get("author") or "",
                        obj.get("uuid") or "",
                        int(obj.get("created_at") or 0),
                        incoming,
                        1 if obj.get("deleted") else 0,
                    ),
                )
                if incoming > 0:
                    previous = con.execute(
                        "SELECT value FROM app_meta WHERE key = 'last_sync'"
                    ).fetchone()
                    held = int(previous["value"]) if previous and str(previous["value"]).isdigit() else 0
                    if incoming > held:
                        con.execute(
                            """
                            INSERT INTO app_meta (key, value) VALUES ('last_sync', ?)
                            ON CONFLICT(key) DO UPDATE SET value = excluded.value
                            """,
                            (str(incoming),),
                        )
                con.commit()
            finally:
                con.close()
        return True

    def meta_int(self, key: str) -> int:
        with self._lock:
            con = self._connect()
            try:
                row = con.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
            finally:
                con.close()
        if row is None:
            return 0
        try:
            return int(row["value"])
        except (TypeError, ValueError):
            return 0

    def meta_get(self, key: str, default: str = "") -> str:
        with self._lock:
            con = self._connect()
            try:
                row = con.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
            finally:
                con.close()
        if row is None or row["value"] is None:
            return default
        return str(row["value"])

    def meta_set(self, key: str, value: str) -> None:
        with self._lock:
            con = self._connect()
            try:
                con.execute(
                    """
                    INSERT INTO app_meta (key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (key, str(value)),
                )
                con.commit()
            finally:
                con.close()

    def next_tactical_id(self, kind: str, node16: int) -> int:
        """Mint id3 = (node16 << 8) | counter, compteur persistant par campagne.

        ``kind`` reste accepté pour compatibilité : le compteur est par campagne
        (clé app_meta ``idcounter_<campaignId>``), incrémenté atomiquement sous
        le lock store dans une transaction. Compteur ∈ 1..0x7F ; au-delà, wrap
        à 1 + log error (limite documentée : 127 objets/appareil/campagne).
        L'octet bas ≤ 0x7F reste disjoint de l'espace « dérivé » (≥ 0x80).
        """
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                key = f"idcounter_{campaign_id}"
                row = con.execute(
                    "SELECT value FROM app_meta WHERE key = ?", (key,)
                ).fetchone()
                try:
                    counter = int(row["value"]) if row is not None else 0
                except (TypeError, ValueError):
                    counter = 0
                counter += 1
                if counter > 0x7F:
                    counter = 1
                    log.error(
                        "Tactical id counter wrapped for campaign %s (limit 127 objects/device/campaign)",
                        campaign_id[:8],
                    )
                con.execute(
                    """
                    INSERT INTO app_meta (key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (key, str(counter)),
                )
                con.commit()
            finally:
                con.close()
        return (int(node16) & 0xFFFF) << 8 | counter

    def ensure_default_campaign(self) -> dict:
        """Garantit une campagne active (création « Campagne 1 » si besoin)."""
        from meshfield.i18n import CAMPAIGN_DEFAULT as DEFAULT_CAMPAIGN_NAME
        from meshfield.tactical import new_campaign_id

        active = self.active_campaign()
        if active is not None:
            return active
        with self._lock:
            con = self._connect()
            try:
                row = con.execute("SELECT id, name FROM campaigns ORDER BY name, id LIMIT 1").fetchone()
                if row is None:
                    campaign_id = new_campaign_id()
                    name = DEFAULT_CAMPAIGN_NAME
                    con.execute(
                        "INSERT INTO campaigns (id, name) VALUES (?, ?)",
                        (campaign_id, name),
                    )
                else:
                    campaign_id = str(row["id"])
                    name = str(row["name"] or DEFAULT_CAMPAIGN_NAME)
                con.execute(
                    """
                    INSERT INTO app_meta (key, value) VALUES ('active_campaign', ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (campaign_id,),
                )
                con.commit()
            finally:
                con.close()
        return {"id": campaign_id, "name": name}

    def list_campaigns(self) -> list[dict]:
        self.ensure_default_campaign()
        with self._lock:
            con = self._connect()
            try:
                self._collapse_duplicate_campaign_names(con)
                rows = con.execute("SELECT id, name FROM campaigns ORDER BY name, id").fetchall()
                con.commit()
            finally:
                con.close()
        return [{"id": str(row["id"]), "name": str(row["name"] or "")} for row in rows]

    def active_campaign(self) -> dict | None:
        with self._lock:
            con = self._connect()
            try:
                meta = con.execute(
                    "SELECT value FROM app_meta WHERE key = 'active_campaign'"
                ).fetchone()
                if meta is None or not str(meta["value"] or "").strip():
                    return None
                campaign_id = str(meta["value"])
                row = con.execute(
                    "SELECT id, name FROM campaigns WHERE id = ?",
                    (campaign_id,),
                ).fetchone()
            finally:
                con.close()
        if row is None:
            return None
        return {"id": str(row["id"]), "name": str(row["name"] or "")}

    def upsert_campaign(self, campaign_id: str, name: str) -> dict:
        """Id d'abord ; si le nom existe déjà → réutiliser cette ligne (pas de doublon UI)."""
        from meshfield.i18n import CAMPAIGN_DEFAULT as DEFAULT_CAMPAIGN_NAME

        cid = str(campaign_id or "").strip()
        label = (name or "").strip() or DEFAULT_CAMPAIGN_NAME
        if not cid:
            raise ValueError("id de campagne requis")
        with self._lock:
            con = self._connect()
            try:
                by_id = con.execute(
                    "SELECT id, name FROM campaigns WHERE id = ?",
                    (cid,),
                ).fetchone()
                if by_id is not None:
                    if str(by_id["name"] or "") != label:
                        con.execute(
                            "UPDATE campaigns SET name = ? WHERE id = ?",
                            (label, cid),
                        )
                    con.commit()
                    return {"id": cid, "name": label}
                by_name = con.execute(
                    """
                    SELECT id, name FROM campaigns
                    WHERE lower(trim(name)) = lower(trim(?))
                    ORDER BY id
                    LIMIT 1
                    """,
                    (label,),
                ).fetchone()
                if by_name is not None:
                    existing_id = str(by_name["id"])
                    if str(by_name["name"] or "") != label:
                        con.execute(
                            "UPDATE campaigns SET name = ? WHERE id = ?",
                            (label, existing_id),
                        )
                        con.commit()
                    else:
                        con.commit()
                    return {"id": existing_id, "name": label}
                con.execute(
                    "INSERT INTO campaigns (id, name) VALUES (?, ?)",
                    (cid, label),
                )
                con.commit()
            finally:
                con.close()
        return {"id": cid, "name": label}

    def create_campaign(self, name: str) -> dict:
        """Crée toujours une nouvelle campagne (nom unique si collision).

        Contrairement à upsert mesh (réemploi par nom), le bouton « + » doit
        ajouter une ligne visible dans le combo.
        """
        from meshfield.i18n import CAMPAIGN_DEFAULT as DEFAULT_CAMPAIGN_NAME
        from meshfield.tactical import new_campaign_id

        base = (name or "").strip() or DEFAULT_CAMPAIGN_NAME
        with self._lock:
            con = self._connect()
            try:
                held = {
                    str(row["name"] or "").strip().casefold()
                    for row in con.execute("SELECT name FROM campaigns").fetchall()
                }
                label = base
                suffix = 2
                while label.casefold() in held:
                    label = f"{base} ({suffix})"
                    suffix += 1
                cid = new_campaign_id()
                con.execute(
                    "INSERT INTO campaigns (id, name) VALUES (?, ?)",
                    (cid, label),
                )
                con.commit()
            finally:
                con.close()
        return {"id": cid, "name": label}

    def _collapse_duplicate_campaign_names(self, con: sqlite3.Connection) -> None:
        """Fusionne les campagnes homonymes déjà en base (garde 1 id, migre objets)."""
        rows = con.execute("SELECT id, name FROM campaigns ORDER BY name, id").fetchall()
        if len(rows) < 2:
            return
        meta = con.execute(
            "SELECT value FROM app_meta WHERE key = 'active_campaign'"
        ).fetchone()
        active = str(meta["value"]) if meta and str(meta["value"] or "").strip() else ""
        groups: dict[str, list[tuple[str, str]]] = {}
        for row in rows:
            key = str(row["name"] or "").strip().casefold()
            groups.setdefault(key, []).append((str(row["id"]), str(row["name"] or "")))
        for _key, members in groups.items():
            if len(members) < 2:
                continue
            ids = [item[0] for item in members]
            keeper = active if active in ids else ids[0]
            for loser in ids:
                if loser == keeper:
                    continue
                con.execute(
                    """
                    UPDATE tactical_objects
                    SET campaign_id = ?
                    WHERE campaign_id = ?
                      AND NOT EXISTS (
                        SELECT 1 FROM tactical_objects AS other
                        WHERE other.campaign_id = ?
                          AND other.kind = tactical_objects.kind
                          AND other.object_id = tactical_objects.object_id
                      )
                    """,
                    (keeper, loser, keeper),
                )
                con.execute("DELETE FROM tactical_objects WHERE campaign_id = ?", (loser,))
                con.execute(
                    """
                    UPDATE tactical_hidden
                    SET campaign_id = ?
                    WHERE campaign_id = ?
                      AND NOT EXISTS (
                        SELECT 1 FROM tactical_hidden AS other
                        WHERE other.campaign_id = ?
                          AND other.kind = tactical_hidden.kind
                          AND other.object_id = tactical_hidden.object_id
                      )
                    """,
                    (keeper, loser, keeper),
                )
                con.execute("DELETE FROM tactical_hidden WHERE campaign_id = ?", (loser,))
                con.execute("DELETE FROM campaigns WHERE id = ?", (loser,))
                if active == loser:
                    con.execute(
                        """
                        INSERT INTO app_meta (key, value) VALUES ('active_campaign', ?)
                        ON CONFLICT(key) DO UPDATE SET value = excluded.value
                        """,
                        (keeper,),
                    )
                    active = keeper

    def set_active_campaign(
        self, campaign_id: str, *, name: str | None = None, raz: bool = True
    ) -> dict:
        """Active une campagne (filtre).

        Les objets restent stockés par campaign_id : basculer change seulement
        laquelle est visible / sync / TX. raz=True remet last_sync à 0 (file TX
        côté UI) sans supprimer les objets des autres campagnes.
        """
        label = name if name is not None else self._campaign_name(campaign_id)
        # Match par id d'abord ; ne pas écraser une autre campagne via le nom.
        cid = str(campaign_id or "").strip()
        if not cid:
            raise ValueError("id de campagne requis")
        with self._lock:
            con = self._connect()
            try:
                row = con.execute(
                    "SELECT id, name FROM campaigns WHERE id = ?",
                    (cid,),
                ).fetchone()
                if row is None:
                    con.execute(
                        "INSERT INTO campaigns (id, name) VALUES (?, ?)",
                        (cid, label),
                    )
                    campaign = {"id": cid, "name": label}
                else:
                    if label and label != str(row["name"] or ""):
                        con.execute(
                            "UPDATE campaigns SET name = ? WHERE id = ?",
                            (label, cid),
                        )
                    campaign = {"id": cid, "name": label or str(row["name"] or "")}
                if raz:
                    con.execute(
                        """
                        INSERT INTO app_meta (key, value) VALUES ('last_sync', '0')
                        ON CONFLICT(key) DO UPDATE SET value = '0'
                        """
                    )
                con.execute(
                    """
                    INSERT INTO app_meta (key, value) VALUES ('active_campaign', ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (campaign["id"],),
                )
                con.commit()
            finally:
                con.close()
        return campaign

    def delete_campaign(self, campaign_id: str) -> dict:
        """Efface une campagne + ses objets/hidden. Active une autre ou en crée une vide."""
        from meshfield.i18n import CAMPAIGN_DEFAULT as DEFAULT_CAMPAIGN_NAME
        from meshfield.tactical import new_campaign_id

        cid = str(campaign_id or "").strip()
        if not cid:
            raise ValueError("id de campagne requis")
        with self._lock:
            con = self._connect()
            try:
                con.execute("DELETE FROM tactical_objects WHERE campaign_id = ?", (cid,))
                con.execute("DELETE FROM tactical_hidden WHERE campaign_id = ?", (cid,))
                con.execute("DELETE FROM tactical_ack WHERE campaign_id = ?", (cid,))
                con.execute("DELETE FROM truth_snapshots WHERE campaign_id = ?", (cid,))
                con.execute("DELETE FROM campaigns WHERE id = ?", (cid,))
                nxt = con.execute(
                    "SELECT id, name FROM campaigns ORDER BY name, id LIMIT 1"
                ).fetchone()
                if nxt is None:
                    fresh_id = new_campaign_id()
                    con.execute(
                        "INSERT INTO campaigns (id, name) VALUES (?, ?)",
                        (fresh_id, DEFAULT_CAMPAIGN_NAME),
                    )
                    active = {"id": fresh_id, "name": DEFAULT_CAMPAIGN_NAME}
                else:
                    active = {"id": str(nxt["id"]), "name": str(nxt["name"] or DEFAULT_CAMPAIGN_NAME)}
                con.execute(
                    """
                    INSERT INTO app_meta (key, value) VALUES ('last_sync', '0')
                    ON CONFLICT(key) DO UPDATE SET value = '0'
                    """
                )
                con.execute(
                    """
                    INSERT INTO app_meta (key, value) VALUES ('active_campaign', ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (active["id"],),
                )
                con.commit()
            finally:
                con.close()
        return active

    def _campaign_name(self, campaign_id: str) -> str:
        from meshfield.i18n import CAMPAIGN_DEFAULT as DEFAULT_CAMPAIGN_NAME

        with self._lock:
            con = self._connect()
            try:
                row = con.execute(
                    "SELECT name FROM campaigns WHERE id = ?",
                    (str(campaign_id),),
                ).fetchone()
            finally:
                con.close()
        if row is None:
            return DEFAULT_CAMPAIGN_NAME
        return str(row["name"] or DEFAULT_CAMPAIGN_NAME)

    def save_truth_snapshot(self, campaign_id: str, set_crc: int, fingerprints) -> None:
        """Mémorise les empreintes vivantes pour un ``set_crc`` (LRU par campagne)."""
        from meshfield.tactical import (
            TRUTH_SNAPSHOT_MAX,
            pack_fingerprint_blob,
        )

        cid = str(campaign_id or "").strip()
        if not cid:
            return
        crc = int(set_crc) & 0xFFFFFFFF
        blob = pack_fingerprint_blob(fingerprints)
        now = int(time.time())
        with self._lock:
            con = self._connect()
            try:
                con.execute(
                    """
                    CREATE TABLE IF NOT EXISTS truth_snapshots (
                        campaign_id TEXT NOT NULL,
                        set_crc INTEGER NOT NULL,
                        fingerprints BLOB NOT NULL,
                        saved_at INTEGER NOT NULL,
                        PRIMARY KEY (campaign_id, set_crc)
                    )
                    """
                )
                con.execute(
                    """
                    INSERT INTO truth_snapshots (campaign_id, set_crc, fingerprints, saved_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(campaign_id, set_crc) DO UPDATE SET
                        fingerprints = excluded.fingerprints,
                        saved_at = excluded.saved_at
                    """,
                    (cid, crc, blob, now),
                )
                rows = con.execute(
                    """
                    SELECT set_crc FROM truth_snapshots
                    WHERE campaign_id = ?
                    ORDER BY saved_at DESC
                    """,
                    (cid,),
                ).fetchall()
                if len(rows) > TRUTH_SNAPSHOT_MAX:
                    drop = [int(r["set_crc"]) for r in rows[TRUTH_SNAPSHOT_MAX:]]
                    con.executemany(
                        "DELETE FROM truth_snapshots WHERE campaign_id = ? AND set_crc = ?",
                        [(cid, value) for value in drop],
                    )
                con.commit()
            finally:
                con.close()

    def load_truth_snapshot(self, campaign_id: str, set_crc: int) -> list[dict] | None:
        """Empreintes mémorisées pour ``set_crc``, ou None si inconnu / corrompu."""
        from meshfield.tactical import unpack_fingerprint_blob

        cid = str(campaign_id or "").strip()
        if not cid:
            return None
        crc = int(set_crc) & 0xFFFFFFFF
        with self._lock:
            con = self._connect()
            try:
                row = con.execute(
                    """
                    SELECT fingerprints FROM truth_snapshots
                    WHERE campaign_id = ? AND set_crc = ?
                    """,
                    (cid, crc),
                ).fetchone()
            finally:
                con.close()
        if row is None:
            return None
        return unpack_fingerprint_blob(bytes(row["fingerprints"] or b""))

    def objects_after_truth_crc(self, set_crc: int, objects) -> list[dict] | None:
        """Delta local vs snapshot ``set_crc`` : None si hash inconnu, sinon objets à soigner."""
        from meshfield.tactical import objects_absent_from_fingerprints

        active = self.active_campaign() or {}
        cid = str(active.get("id") or "").strip()
        if not cid:
            return None
        fingerprints = self.load_truth_snapshot(cid, set_crc)
        if fingerprints is None:
            return None
        return objects_absent_from_fingerprints(objects, fingerprints)

    def has_tactical_work(self) -> bool:
        """True s'il reste des objets (y compris deletes) sur la campagne active."""
        with self._lock:
            con = self._connect()
            try:
                campaign_id = self._active_campaign_id_locked(con)
                row = con.execute(
                    "SELECT 1 FROM tactical_objects WHERE campaign_id = ? LIMIT 1",
                    (campaign_id,),
                ).fetchone()
            finally:
                con.close()
        return row is not None
