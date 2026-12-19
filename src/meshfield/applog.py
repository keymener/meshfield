# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Journal applicatif PC : fichier rotatif sous data/logs, sans secrets (PSK)."""

from __future__ import annotations

import io
import logging
import os
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from meshfield.paths import data_dir


def ensure_stdio() -> None:
    """Remplace stdout/stderr absents (exe PyInstaller windowed).

    La lib meshtastic appelle ``sys.stdout.flush()`` pendant le scan BLE ;
    sous ``--windowed`` ces flux sont ``None`` et le scan plante.
    """
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is not None and callable(getattr(stream, "flush", None)):
            continue
        try:
            replacement: object = open(os.devnull, "w", encoding="utf-8", errors="replace")
        except OSError:
            replacement = io.StringIO()
        setattr(sys, name, replacement)

LOGGER_NAME = "meshfield"
_DEFAULT_LEVEL = "INFO"
_MAX_BYTES = 1_000_000
_BACKUP_COUNT = 5
_configured = False

# Ne jamais écrire de PSK / clés brutes dans le journal.
_SECRET_RE = re.compile(
    r"(?i)\b(psk|private[_ ]?key|public[_ ]?key|secret|password|pin)\b\s*[:=]\s*\S+"
)


def log_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_file() -> Path:
    override = (
        os.environ.get("MESHFIELD_LOG_FILE")
        or os.environ.get("MESHTASTIC_LOG_FILE")
        or ""
    ).strip()
    if override:
        path = Path(override)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    folder = log_dir()
    current = folder / "meshfield.log"
    legacy = folder / "meshtastic-offline.log"
    if not current.exists() and legacy.is_file():
        return legacy
    return current


def resolve_level(name: str | None = None) -> int:
    raw = (
        name
        or os.environ.get("MESHFIELD_LOG_LEVEL")
        or os.environ.get("MESHTASTIC_LOG_LEVEL")
        or _DEFAULT_LEVEL
    ).strip().upper()
    return getattr(logging, raw, logging.INFO)


def redact(text: object) -> str:
    """Masque les motifs type psk=… / password:… dans une ligne de log."""
    value = "" if text is None else str(text)
    return _SECRET_RE.sub(r"\1=[redacted]", value)


def preview_text(text: str, limit: int = 80) -> str:
    """Aperçu texte pour journal (tronqué, une ligne)."""
    cleaned = " ".join(str(text or "").split())
    if len(cleaned) > limit:
        return cleaned[: limit - 1] + "…"
    return cleaned


def _fmt_point(points) -> str:
    if not points:
        return ""
    try:
        first = points[0]
        lat = float(first[0] if not isinstance(first, dict) else first.get("lat"))
        lon = float(first[1] if not isinstance(first, dict) else first.get("lon"))
    except (TypeError, ValueError, IndexError, KeyError):
        return ""
    return f"@{lat:.5f},{lon:.5f}"


def summarize_tactical(
    seen: dict | None,
    *,
    direction: str = "",
    channel: int | None = None,
    peer: str = "",
    bytes_len: int | None = None,
    hop: int | None = None,
    hop_start: int | None = None,
    reason: str = "",
    verbose: bool = False,
) -> str:
    """Résumé lisible d'une trame tactique (sans PSK).

    INFO : frame, kind#id, canal, hop, taille, coords point, counts inventaire.
    DEBUG (verbose) : auteur, note, crc, sommets, liste inventaire, deleted.
    """
    parts: list[str] = []
    if direction:
        parts.append(direction)
    frame = "?"
    if isinstance(seen, dict):
        frame = str(seen.get("frame") or "?")
    parts.append(f"tactique {frame}")
    if isinstance(seen, dict):
        kind = str(seen.get("kind") or "").strip()
        object_id = seen.get("object_id")
        if kind and object_id is not None:
            # Pour ACK : kind#id = objet ciblé (ack target).
            parts.append(f"{kind}#{object_id}")
        elif kind:
            parts.append(kind)
        if frame == "inventory":
            items = seen.get("items") or []
            parts.append(f"count={len(items)}")
        if frame == "truth":
            parts.append(f"alive={seen.get('alive_count')} tomb={seen.get('tomb_count')}")
            parts.append(f"crc={int(seen.get('set_crc') or 0):08x}")
            cid = str(seen.get("campaign_id") or "")
            if cid:
                parts.append(f"id={cid[:8]}…")
        if frame == "offer":
            parts.append(f"sending={seen.get('sending')} total={seen.get('total')}")
        if frame == "sync":
            parts.append(f"since={seen.get('since')}")
        if frame == "campaign":
            parts.append(f"id={(seen.get('campaign_id') or '')[:8]}…")
            cname = str(seen.get("name") or "").strip()
            if cname:
                parts.append(f"«{cname}»")
        if frame == "node_status":
            if seen.get("latitude") is not None and seen.get("longitude") is not None:
                where = _fmt_point(
                    [{"lat": seen.get("latitude"), "lon": seen.get("longitude")}]
                )
                if where:
                    parts.append(where)
            if seen.get("battery") is not None:
                parts.append(f"bat={int(seen['battery'])}%")
            if seen.get("voltage") is not None and verbose:
                parts.append(f"v={float(seen['voltage']):.2f}")
            if seen.get("altitude") is not None and verbose:
                parts.append(f"alt={int(seen['altitude'])}m")
            if seen.get("sats_in_view") is not None and verbose:
                parts.append(f"sats={int(seen['sats_in_view'])}")
        if frame == "object":
            points = seen.get("points") or []
            if kind == "waypoint":
                where = _fmt_point(points)
                if where:
                    parts.append(where)
            elif points:
                parts.append(f"pts={len(points)}")
            if seen.get("deleted"):
                parts.append("deleted")
            author = str(seen.get("author") or "").strip()
            if author and verbose:
                parts.append(f"by={author}")
    if channel is not None:
        parts.append(f"ch={channel}")
    if peer:
        parts.append(f"peer={peer}")
    if hop is not None and hop_start is not None:
        parts.append(f"hop={hop}/{hop_start}")
    elif hop is not None:
        parts.append(f"hop={hop}")
    elif hop_start is not None:
        parts.append(f"hop_start={hop_start}")
    if bytes_len is not None:
        parts.append(f"bytes={bytes_len}")
    if reason:
        parts.append(f"why={reason}")
    if verbose and isinstance(seen, dict):
        if seen.get("frame") == "object":
            note = preview_text(seen.get("note") or "", 40)
            if note:
                parts.append(f"note=«{note}»")
            if seen.get("crc") is not None:
                parts.append(f"crc={int(seen['crc']) & 0xFFFFFFFF:08x}")
        if seen.get("frame") == "ack" and seen.get("crc") is not None:
            parts.append(f"crc={int(seen['crc']) & 0xFFFFFFFF:08x}")
        if seen.get("frame") == "inventory":
            items = seen.get("items") or []
            if items:
                preview = ",".join(
                    f"{item.get('kind')}#{item.get('object_id')}" for item in items[:8]
                )
                if len(items) > 8:
                    preview += ",…"
                parts.append(f"items=[{preview}]")
    return " ".join(parts)


def packet_hop(packet: dict | None) -> tuple[int | None, int | None]:
    """Extrait (hop_limit restant, hop_start) d'un paquet mesh dict."""
    if not isinstance(packet, dict):
        return (None, None)

    def _read(source: dict, *keys: str) -> int | None:
        for key in keys:
            if source.get(key) is None:
                continue
            try:
                return int(source[key])
            except (TypeError, ValueError):
                continue
        return None

    hop = _read(packet, "hopLimit", "hop_limit")
    start = _read(packet, "hopStart", "hop_start")
    decoded = packet.get("decoded")
    if isinstance(decoded, dict):
        if hop is None:
            hop = _read(decoded, "hopLimit", "hop_limit")
        if start is None:
            start = _read(decoded, "hopStart", "hop_start")
    return (hop, start)


def get_logger(name: str | None = None) -> logging.Logger:
    setup_logging()
    if name:
        return logging.getLogger(f"{LOGGER_NAME}.{name}")
    return logging.getLogger(LOGGER_NAME)


class _RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        safe = redact(message)
        if safe != message:
            record.msg = safe
            record.args = ()
        return True


def setup_logging(level: str | None = None, *, force: bool = False) -> Path:
    """Configure le logger racine applicatif (idempotent). Retourne le fichier."""
    global _configured
    ensure_stdio()
    path = log_file()
    root = logging.getLogger(LOGGER_NAME)
    if _configured and not force:
        return path
    for handler in list(root.handlers):
        try:
            handler.close()
        except Exception:
            pass
        root.removeHandler(handler)
    root.setLevel(resolve_level(level))
    root.propagate = False
    formatter = logging.Formatter(
        fmt="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = RotatingFileHandler(
        path,
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(_RedactFilter())
    root.addHandler(file_handler)
    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(formatter)
    stream.addFilter(_RedactFilter())
    # Console : WARNING par défaut pour ne pas noyer lancer.bat ; fichier = niveau demandé.
    stream.setLevel(logging.WARNING)
    root.addHandler(stream)
    _configured = True
    root.info("Journal démarré → %s (niveau %s)", path, logging.getLevelName(root.level))
    return path


def tail_log(lines: int = 80) -> str:
    from meshfield.i18n import t

    path = log_file()
    if not path.is_file():
        return t("log_empty")
    try:
        raw = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return t("log_read_error", detail=exc)
    return "\n".join(raw[-max(1, int(lines)) :])


def open_log_folder() -> Path:
    """Ouvre le dossier des journaux dans l'explorateur (Windows / fallback)."""
    folder = log_dir()
    try:
        if sys.platform.startswith("win"):
            os.startfile(folder)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            import subprocess

            subprocess.Popen(["open", str(folder)])
        else:
            import subprocess

            subprocess.Popen(["xdg-open", str(folder)])
    except OSError:
        pass
    return folder
