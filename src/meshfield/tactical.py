# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Points et zones tactiques, en binaire compact sur le port privé 256.

Un accusé (type 3) confirme que l'autre poste a enregistré l'objet.
Un inventaire (type 4) liste les empreintes connues pour renvoyer ce qui manque.
"""

from __future__ import annotations

import struct
import time
import uuid
import zlib
from typing import Any

TACTICAL_PORT_NUM = 256
MSG_WAYPOINT = 0x01
MSG_POLYGON = 0x02
MSG_ACK = 0x03
MSG_INVENTORY = 0x04
MSG_OFFER = 0x05
MSG_ROUTE = 0x06
MSG_RECORD = 0x07
MSG_SYNC = 0x08
MSG_CAMPAIGN = 0x09
MSG_NODE_STATUS = 0x0A
# Empreinte courte de l'inventaire campagne (probe LoRa avant inventaire multi-trames).
MSG_TRUTH = 0x0B
DATA_PAYLOAD_LEN = 233
CAMPAIGN_NAME_MAX = 48
from meshfield.i18n import (  # noqa: E402
    CAMPAIGN_DEFAULT as DEFAULT_CAMPAIGN_NAME,
    SYNC_COMPLETE,
    SYNC_DISPLAYED,
    SYNC_IN_PROGRESS,
    SYNC_PARTIAL,
    SYNC_PENDING as OUTBOUND_SYNC_PENDING,
    SYNC_UNKNOWN,
    SYNC_UNCONFIRMED,
    MESH_ALIGN_ALIGNED,
    MESH_ALIGN_IDLE,
    MESH_ALIGN_UNKNOWN,
    MESH_ALIGN_WAITING,
    TRUTH_ALIGNED,
    TRUTH_DIVERGED,
    TRUTH_UNKNOWN,
    t,
)
from meshfield.radio_quota import (  # noqa: E402
    DEFAULT_PROFILE,
    SATURATION_DEFERRED,
    SATURATION_HELD,
    SATURATION_OK,
    RadioProfile,
    resolve_profile,
)

SYNC_PENDING = SYNC_IN_PROGRESS
RETRY_AFTER_S = 20.0
MAX_ATTEMPTS = 3
INVENTORY_EVERY_S = 180.0
ACK_GAP_S = 15.0
INVENTORY_HEAL_LIMIT = 6
# Rafale immédiate max pour heal/catch-up (le flush PC/Android ~5 s envoie la suite).
HEAL_IMMEDIATE = 1
HEAL_GAP_S = 15.0
RESEND_COOLDOWN_S = 60.0
# Anti-rafale inventaire / push / pull après digest divergent (un pair).
TRUTH_MISMATCH_COOLDOWN_S = 60.0
# Autre nœud a déjà annoncé un offer → on s'abstient de push catch-up.
TRUTH_FOREIGN_OFFER_SUPPRESS_S = 45.0
# Jitter max avant push riche (évite A+B simultanés).
TRUTH_PUSH_JITTER_S = 5.0


def truth_divergence_action(local_alive: int, remote_alive: int) -> str:
    """Réaction après digest divergent : push (riche) / pull (pauvre) / inventory.

    - remote plus petit → le riche pousse (delta si ``set_crc`` pair connu, sinon full).
    - local plus petit → le pauvre envoie son inventaire (empreintes) pour heal ciblé.
    - même taille, CRC ≠ → inventaire (empreintes nécessaires).
    """
    local_n = max(0, int(local_alive or 0))
    remote_n = max(0, int(remote_alive or 0))
    if local_n > remote_n:
        return "push"
    if local_n < remote_n:
        return "pull"
    return "inventory"


# Historique d'empreintes vivantes par set_crc (delta anti-entropy).
TRUTH_SNAPSHOT_MAX = 32
FETCH_REPEAT_S = 45.0
FETCH_DEADLINE_S = 90.0
# Truth digest 0x0B : toujours avec tomb_crc.
FLAG_TRUTH_TOMB = 0x01
# Repli hold si profil non encore lu (région/modem locaux inconnus).
DUTY_CYCLE_HOLD_S = DEFAULT_PROFILE.duty_hold_s
# Télémétrie nœud (GPS + batterie) : 1 paquet / minute, via le tic ~5 s (pas de rafale).
NODE_STATUS_EVERY_S = 60.0
SHORT_MAX = 4
# Code sync : objet en file à cause du quota radio local.
SYNC_QUOTA = "quota_wait"

FLAG_LATLON = 0x01
FLAG_ALT = 0x02
FLAG_SATS = 0x04
FLAG_FIX = 0x08
FLAG_BATTERY = 0x10
FLAG_VOLTAGE = 0x20

_WAYPOINT = struct.Struct("<BHiiB")
_POLYGON_HEAD = struct.Struct("<BHB")
_POINT = struct.Struct("<ii")
_ACK = struct.Struct("<BBHI")
_INVENTORY_HEAD = struct.Struct("<BB")
_INVENTORY_ITEM = struct.Struct("<BHI")
# type, flags, campaign_uuid, alive, tomb, max_updated, set_crc, tomb_crc
_TRUTH = struct.Struct("<BB16sHHIII")
_RECORD_HEAD = struct.Struct("<BBBBHB16sII")
_NODE_STATUS = struct.Struct("<BBiiiBBBH")
MAX_VERTICES = (DATA_PAYLOAD_LEN - _POLYGON_HEAD.size) // _POINT.size
MAX_RECORD_POINTS = (DATA_PAYLOAD_LEN - _RECORD_HEAD.size) // _POINT.size
MAX_INVENTORY = (DATA_PAYLOAD_LEN - _INVENTORY_HEAD.size) // _INVENTORY_ITEM.size
_KIND_CODE = {"waypoint": 1, "polygon": 2, "route": 3}
_CODE_KIND = {1: "waypoint", 2: "polygon", 3: "route"}


class TacticalError(ValueError):
    """Trame refusée ; ``key`` canonique pour la traduction UI, message pour les logs."""

    def __init__(self, message: str, key: str = "", **format_kwargs: object) -> None:
        super().__init__(message)
        self.key = key
        self.format_kwargs = format_kwargs


def deg_to_i(value: float) -> int:
    """Degrés décimaux vers l'entier Meshtastic (1e7)."""
    return int(round(float(value) * 1e7))


def i_to_deg(value: int) -> float:
    """Entier 1e7 vers degrés décimaux."""
    return int(value) / 1e7


def _object_id(value) -> int:
    number = int(value)
    if not 0 <= number <= 65535:
        raise TacticalError("identifiant hors plage", "id_range")
    return number


def _checked_pair(lat, lon) -> tuple[float, float]:
    latitude = float(lat)
    longitude = float(lon)
    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        raise TacticalError("coordonnée hors plage", "coord_range")
    return latitude, longitude


NOTE_MAX = 80


def _note_bytes(note: str) -> bytes:
    text = " ".join(str(note or "").split())
    raw = text.encode("utf-8")
    while raw and len(raw) > NOTE_MAX:
        text = text[:-1].rstrip()
        raw = text.encode("utf-8")
    return raw


def _with_note(body: bytes, note: str) -> bytes:
    raw = _note_bytes(note)
    room = DATA_PAYLOAD_LEN - len(body) - 1
    if not raw or room <= 0:
        return body
    if len(raw) > room:
        raw = raw[:room].decode("utf-8", "ignore").encode("utf-8")
    if not raw:
        return body
    return body + bytes((len(raw),)) + raw


def _read_note(payload: bytes | bytearray, offset: int) -> tuple[int, str]:
    """Fin de la trame utile, et le commentaire s'il est présent."""
    if len(payload) <= offset:
        return offset, ""
    size = int(payload[offset])
    end = offset + 1 + size
    if size == 0 or end > len(payload):
        return offset, ""
    note = bytes(payload[offset + 1 : end]).decode("utf-8", "replace")
    return end, note


def _author_bytes(author: str) -> bytes:
    text = " ".join(str(author or "").split())
    chars = list(text)[:SHORT_MAX]
    raw = "".join(chars).encode("utf-8")
    while chars and len(raw) > 16:
        chars.pop()
        raw = "".join(chars).encode("utf-8")
    return raw


def _with_author(body: bytes, author: str) -> bytes:
    raw = _author_bytes(author)
    if not raw or len(body) + 2 + len(raw) > DATA_PAYLOAD_LEN:
        return body
    return body + bytes((0, len(raw))) + raw


def _read_author(payload: bytes | bytearray, offset: int) -> tuple[int, str]:
    if len(payload) < offset + 2 or payload[offset] != 0:
        return offset, ""
    size = int(payload[offset + 1])
    end = offset + 2 + size
    if size == 0 or size > 16 or end > len(payload):
        return offset, ""
    name = bytes(payload[offset + 2 : end]).decode("utf-8", "replace")
    if len(name) > SHORT_MAX:
        return offset, ""
    return end, name[:SHORT_MAX]


def new_uuid() -> str:
    """Identifiant immuable, généré une seule fois à la création."""
    return str(uuid.uuid4())


def _uuid_bytes(value: str) -> bytes:
    try:
        return uuid.UUID(str(value).strip()).bytes
    except (ValueError, AttributeError) as exc:
        raise TacticalError("identifiant uuid illisible", "uuid_unreadable") from exc


def accept_revision(local_updated: int, incoming_updated: int) -> bool:
    """Le plus récent gagne. Une trame sans horloge ne remplace pas une révision datée."""
    local = int(local_updated or 0)
    incoming = int(incoming_updated or 0)
    if incoming == 0:
        return local == 0
    return incoming > local


def encode_sync_req(since: int) -> bytes:
    """Demande les objets modifiés après cet horodatage Unix. Zéro redemande tout."""
    return struct.pack("<BI", MSG_SYNC, int(since) & 0xFFFFFFFF)


def encode_campaign(campaign_id: str, name: str) -> bytes:
    """Annonce la campagne active (id UUID + nom) sur PRIVATE_APP."""
    try:
        raw = uuid.UUID(str(campaign_id)).bytes
    except (TypeError, ValueError) as exc:
        raise TacticalError("id de campagne invalide", "campaign_id") from exc
    label = (name or "").strip().encode("utf-8")[:CAMPAIGN_NAME_MAX]
    return bytes((MSG_CAMPAIGN,)) + raw + bytes((len(label),)) + label


def new_campaign_id() -> str:
    return str(uuid.uuid4())


def encode_node_status(
    *,
    latitude: float | None = None,
    longitude: float | None = None,
    altitude: int | None = None,
    sats_in_view: int | None = None,
    fix_type: int | None = None,
    battery: int | None = None,
    voltage: float | None = None,
) -> bytes:
    """GPS + batterie du nœud local, une trame PRIVATE_APP (port 256)."""
    flags = 0
    lat_i = 0
    lon_i = 0
    alt_i = 0
    sats = 0
    fix = 0
    bat = 0
    voltage_mv = 0
    if latitude is not None and longitude is not None:
        lat, lon = _checked_pair(latitude, longitude)
        flags |= FLAG_LATLON
        lat_i = deg_to_i(lat)
        lon_i = deg_to_i(lon)
    if altitude is not None:
        flags |= FLAG_ALT
        alt_i = int(altitude)
    if sats_in_view is not None and 0 <= int(sats_in_view) <= 254:
        flags |= FLAG_SATS
        sats = int(sats_in_view)
    if fix_type is not None and 0 <= int(fix_type) <= 255:
        flags |= FLAG_FIX
        fix = int(fix_type)
    if battery is not None and 0 <= int(battery) <= 100:
        flags |= FLAG_BATTERY
        bat = int(battery)
    if voltage is not None:
        try:
            mv = int(round(float(voltage) * 1000.0))
        except (TypeError, ValueError) as exc:
            raise TacticalError("tension invalide", "voltage_invalid") from exc
        if mv > 0:
            flags |= FLAG_VOLTAGE
            voltage_mv = min(mv, 65535)
    if flags == 0:
        raise TacticalError("aucune télémétrie à envoyer", "telemetry_empty")
    return _NODE_STATUS.pack(
        MSG_NODE_STATUS,
        flags,
        lat_i,
        lon_i,
        alt_i,
        sats,
        fix,
        bat,
        voltage_mv,
    )


def node_status_signature(
    *,
    latitude: float | None = None,
    longitude: float | None = None,
    altitude: int | None = None,
    sats_in_view: int | None = None,
    fix_type: int | None = None,
    battery: int | None = None,
    voltage: float | None = None,
) -> str:
    """Empreinte pour sauter un tic si rien n'a changé depuis le dernier envoi."""
    lat_i = deg_to_i(latitude) if latitude is not None and longitude is not None else None
    lon_i = deg_to_i(longitude) if latitude is not None and longitude is not None else None
    mv = None
    if voltage is not None:
        try:
            raw = int(round(float(voltage) * 1000.0))
            if raw > 0:
                mv = raw
        except (TypeError, ValueError):
            mv = None
    return "|".join(
        str(part)
        for part in (
            lat_i,
            lon_i,
            None if altitude is None else int(altitude),
            None if sats_in_view is None else int(sats_in_view),
            None if fix_type is None else int(fix_type),
            None if battery is None else int(battery),
            mv,
        )
    )


def decode_node_status(payload: bytes | bytearray) -> dict | None:
    """Champs présents uniquement (flags). None si trame invalide."""
    if not isinstance(payload, (bytes, bytearray)) or len(payload) < _NODE_STATUS.size:
        return None
    if payload[0] != MSG_NODE_STATUS:
        return None
    try:
        _msg, flags, lat_i, lon_i, alt_i, sats, fix, bat, voltage_mv = _NODE_STATUS.unpack_from(
            payload
        )
    except struct.error:
        return None
    flags = int(flags)
    found: dict = {"frame": "node_status"}
    if flags & FLAG_LATLON:
        lat = i_to_deg(int(lat_i))
        lon = i_to_deg(int(lon_i))
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            return None
        found["latitude"] = lat
        found["longitude"] = lon
    if flags & FLAG_ALT:
        found["altitude"] = int(alt_i)
    if flags & FLAG_SATS:
        found["sats_in_view"] = int(sats)
    if flags & FLAG_FIX:
        found["fix_type"] = int(fix)
    if flags & FLAG_BATTERY and 0 <= int(bat) <= 100:
        found["battery"] = int(bat)
    if flags & FLAG_VOLTAGE and int(voltage_mv) > 0:
        found["voltage"] = int(voltage_mv) / 1000.0
    if len(found) <= 1:
        return None
    return found


def encode_record(
    kind: str,
    object_id,
    icon,
    points,
    note: str = "",
    author: str = "",
    uuid_value: str = "",
    created_at: int = 0,
    updated_at: int = 0,
    deleted: bool = False,
) -> bytes:
    """Objet daté, sous 233 octets. Le json n'entre pas dans un paquet LoRa."""
    code = _KIND_CODE.get(kind)
    if code is None:
        raise TacticalError("type d'objet inconnu", "unknown_type")
    vertices = list(points or [])
    if not deleted:
        minimum = 1 if kind == "waypoint" else 3 if kind == "polygon" else 2
        if len(vertices) < minimum:
            raise TacticalError("géométrie incomplète", "geometry_incomplete")
        vertices = vertices[:1] if kind == "waypoint" else vertices
    if len(vertices) > MAX_RECORD_POINTS:
        raise TacticalError(f"trop de points pour un paquet ({MAX_RECORD_POINTS} maximum)", "too_many_points", max=MAX_RECORD_POINTS)
    symbol = int(icon or 0)
    if not 0 <= symbol <= 255:
        raise TacticalError("icône hors plage", "icon_range")
    body = bytearray(
        _RECORD_HEAD.pack(
            MSG_RECORD,
            code,
            1 if deleted else 0,
            symbol,
            _object_id(object_id),
            len(vertices),
            _uuid_bytes(uuid_value),
            int(created_at) & 0xFFFFFFFF,
            int(updated_at) & 0xFFFFFFFF,
        )
    )
    for lat, lon in vertices:
        latitude, longitude = _checked_pair(lat, lon)
        body += _POINT.pack(deg_to_i(latitude), deg_to_i(longitude))
    if len(body) > DATA_PAYLOAD_LEN:
        raise TacticalError("objet trop grand pour un paquet LoRa", "object_too_large")
    return _with_author(_with_note(bytes(body), note), author)


def encode_waypoint(wp_id, lat, lon, icon, note: str = "", author: str = "") -> bytes:
    latitude, longitude = _checked_pair(lat, lon)
    symbol = int(icon)
    if not 0 <= symbol <= 255:
        raise TacticalError("icône hors plage", "icon_range")
    body = _WAYPOINT.pack(
        MSG_WAYPOINT,
        _object_id(wp_id),
        deg_to_i(latitude),
        deg_to_i(longitude),
        symbol,
    )
    return _with_author(_with_note(body, note), author)


def encode_polygon(poly_id, points, note: str = "", author: str = "") -> bytes:
    vertices = list(points or [])
    if len(vertices) < 3:
        raise TacticalError("une zone a besoin d'au moins 3 sommets", "zone_min_vertices")
    if len(vertices) > MAX_VERTICES:
        raise TacticalError(f"zone trop grande ({MAX_VERTICES} sommets maximum)", "zone_too_large", max=MAX_VERTICES)
    body = bytearray(
        _POLYGON_HEAD.pack(MSG_POLYGON, _object_id(poly_id), len(vertices))
    )
    for lat, lon in vertices:
        latitude, longitude = _checked_pair(lat, lon)
        body += _POINT.pack(deg_to_i(latitude), deg_to_i(longitude))
    if len(body) > DATA_PAYLOAD_LEN:
        raise TacticalError("zone trop grande pour un paquet LoRa", "zone_payload")
    return _with_author(_with_note(bytes(body), note), author)


def encode_route(route_id, points, note: str = "", author: str = "") -> bytes:
    """Cheminement : étapes dans l'ordre, deux au minimum."""
    steps = list(points or [])
    if len(steps) < 2:
        raise TacticalError("un cheminement a besoin d'au moins 2 étapes", "route_min_steps")
    if len(steps) > MAX_VERTICES:
        raise TacticalError(f"cheminement trop long ({MAX_VERTICES} étapes maximum)", "route_too_long", max=MAX_VERTICES)
    body = bytearray(_POLYGON_HEAD.pack(MSG_ROUTE, _object_id(route_id), len(steps)))
    for lat, lon in steps:
        latitude, longitude = _checked_pair(lat, lon)
        body += _POINT.pack(deg_to_i(latitude), deg_to_i(longitude))
    if len(body) > DATA_PAYLOAD_LEN:
        raise TacticalError("cheminement trop long pour un paquet LoRa", "route_payload")
    return _with_author(_with_note(bytes(body), note), author)


def decode_payload(payload: bytes | bytearray | None) -> dict | None:
    """Retourne un objet, ou None si la trame est inexploitable."""
    if not isinstance(payload, (bytes, bytearray)) or not payload:
        return None
    kind = payload[0]
    try:
        if kind == MSG_WAYPOINT:
            if len(payload) < _WAYPOINT.size:
                return None
            _msg, wp_id, lat_i, lon_i, icon = _WAYPOINT.unpack_from(payload)
            latitude, longitude = i_to_deg(lat_i), i_to_deg(lon_i)
            if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
                return None
            end, note = _read_note(payload, _WAYPOINT.size)
            _full, author = _read_author(payload, end)
            return {
                "kind": "waypoint",
                "object_id": int(wp_id),
                "icon": int(icon),
                "points": [[latitude, longitude]],
                "note": note,
                "author": author,
            }
        if kind == MSG_POLYGON:
            if len(payload) < _POLYGON_HEAD.size:
                return None
            _msg, poly_id, count = _POLYGON_HEAD.unpack_from(payload)
            count = int(count)
            need = _POLYGON_HEAD.size + count * _POINT.size
            if count < 3 or count > MAX_VERTICES or len(payload) < need:
                return None
            points = []
            offset = _POLYGON_HEAD.size
            for _index in range(count):
                lat_i, lon_i = _POINT.unpack_from(payload, offset)
                offset += _POINT.size
                latitude, longitude = i_to_deg(lat_i), i_to_deg(lon_i)
                if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
                    return None
                points.append([latitude, longitude])
            end, note = _read_note(payload, need)
            _full, author = _read_author(payload, end)
            return {
                "kind": "polygon",
                "object_id": int(poly_id),
                "icon": 0,
                "points": points,
                "note": note,
                "author": author,
            }
        if kind == MSG_ROUTE:
            if len(payload) < _POLYGON_HEAD.size:
                return None
            _msg, route_id, count = _POLYGON_HEAD.unpack_from(payload)
            count = int(count)
            need = _POLYGON_HEAD.size + count * _POINT.size
            if count < 2 or count > MAX_VERTICES or len(payload) < need:
                return None
            points = []
            offset = _POLYGON_HEAD.size
            for _index in range(count):
                lat_i, lon_i = _POINT.unpack_from(payload, offset)
                offset += _POINT.size
                latitude, longitude = i_to_deg(lat_i), i_to_deg(lon_i)
                if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
                    return None
                points.append([latitude, longitude])
            end, note = _read_note(payload, need)
            _full, author = _read_author(payload, end)
            return {
                "kind": "route",
                "object_id": int(route_id),
                "icon": 0,
                "points": points,
                "note": note,
                "author": author,
            }
        if kind == MSG_RECORD:
            if len(payload) < _RECORD_HEAD.size:
                return None
            (
                _msg,
                code,
                flags,
                icon,
                object_id,
                count,
                raw_uuid,
                created_at,
                updated_at,
            ) = _RECORD_HEAD.unpack_from(payload)
            name = _CODE_KIND.get(int(code))
            count = int(count)
            deleted = bool(int(flags) & 1)
            minimum = 0 if deleted else 1 if name == "waypoint" else 3 if name == "polygon" else 2
            need = _RECORD_HEAD.size + count * _POINT.size
            if name is None or count > MAX_RECORD_POINTS or count < minimum or len(payload) < need:
                return None
            points = []
            offset = _RECORD_HEAD.size
            for _index in range(count):
                lat_i, lon_i = _POINT.unpack_from(payload, offset)
                offset += _POINT.size
                latitude, longitude = i_to_deg(lat_i), i_to_deg(lon_i)
                if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
                    return None
                points.append([latitude, longitude])
            if name == "waypoint" and len(points) > 1:
                points = points[:1]
            end, note = _read_note(payload, need)
            _full, author = _read_author(payload, end)
            return {
                "kind": name,
                "object_id": int(object_id),
                "icon": int(icon),
                "points": points,
                "note": note,
                "author": author,
                "uuid": str(uuid.UUID(bytes=bytes(raw_uuid))),
                "created_at": int(created_at),
                "updated_at": int(updated_at),
                "deleted": deleted,
            }
    except (struct.error, TypeError, ValueError):
        return None
    return None


def payload_is_deleted(payload: bytes | bytearray | None) -> bool:
    """True si la trame est un tombstone (objet deleted)."""
    if not payload:
        return False
    seen = inspect_payload(payload)
    return bool(seen and seen.get("deleted"))


def payload_crc(payload: bytes) -> int:
    """Empreinte CRC-32 des octets exacts de l'objet, sur 32 bits."""
    return zlib.crc32(bytes(payload)) & 0xFFFFFFFF


def encode_object(
    kind: str,
    object_id,
    icon,
    points,
    note: str = "",
    author: str = "",
    uuid_value: str = "",
    created_at: int = 0,
    updated_at: int = 0,
    deleted: bool = False,
) -> bytes:
    if uuid_value or deleted or created_at or updated_at:
        return encode_record(
            kind,
            object_id,
            icon,
            points,
            note,
            author,
            uuid_value,
            created_at,
            updated_at,
            deleted,
        )
    if kind == "polygon":
        return encode_polygon(object_id, points, note, author)
    if kind == "route":
        return encode_route(object_id, points, note, author)
    if not points:
        raise TacticalError("point sans coordonnée", "point_no_coord")
    lat, lon = points[0]
    return encode_waypoint(object_id, lat, lon, icon, note, author)


def encode_stored(obj: dict) -> bytes:
    """Même octets que l'émission, pour que l'empreinte reste comparable."""
    return encode_object(
        obj.get("kind") or "",
        obj.get("object_id"),
        obj.get("icon") or 0,
        obj.get("points") or [],
        obj.get("note") or "",
        obj.get("author") or "",
        obj.get("uuid") or "",
        int(obj.get("created_at") or 0),
        int(obj.get("updated_at") or 0),
        bool(obj.get("deleted")),
    )


def canonical_bytes(payload: bytes | bytearray | None) -> bytes | None:
    """Tranche exacte d'un point ou d'une zone, commentaire compris."""
    if not isinstance(payload, (bytes, bytearray)) or not payload:
        return None
    kind = payload[0]
    end = 0
    if kind == MSG_WAYPOINT and len(payload) >= _WAYPOINT.size:
        end = _WAYPOINT.size
    elif kind == MSG_POLYGON and len(payload) >= _POLYGON_HEAD.size:
        count = int(payload[3])
        need = _POLYGON_HEAD.size + count * _POINT.size
        if 3 <= count <= MAX_VERTICES and len(payload) >= need:
            end = need
    elif kind == MSG_ROUTE and len(payload) >= _POLYGON_HEAD.size:
        count = int(payload[3])
        need = _POLYGON_HEAD.size + count * _POINT.size
        if 2 <= count <= MAX_VERTICES and len(payload) >= need:
            end = need
    elif kind == MSG_RECORD and len(payload) >= _RECORD_HEAD.size:
        count = int(payload[6])
        need = _RECORD_HEAD.size + count * _POINT.size
        if 0 <= count <= MAX_RECORD_POINTS and len(payload) >= need:
            end = need
    if not end:
        return None
    full, _note = _read_note(payload, end)
    full, _author = _read_author(payload, full)
    return bytes(payload[:full])


def encode_ack(kind: str, object_id, crc: int) -> bytes:
    code = _KIND_CODE.get(kind)
    if code is None:
        raise TacticalError("type d'objet inconnu", "unknown_type")
    return _ACK.pack(MSG_ACK, code, _object_id(object_id), int(crc) & 0xFFFFFFFF)


def encode_inventory(items) -> list[bytes]:
    """Une ou plusieurs trames. Une liste vide occupe quand même une trame."""
    rows = []
    for item in items or []:
        code = _KIND_CODE.get(item.get("kind") or "")
        if code is None:
            continue
        rows.append(
            (
                code,
                _object_id(item.get("object_id")),
                int(item.get("crc") or 0) & 0xFFFFFFFF,
            )
        )
    if not rows:
        return [_INVENTORY_HEAD.pack(MSG_INVENTORY, 0)]
    frames = []
    for start in range(0, len(rows), MAX_INVENTORY):
        chunk = rows[start : start + MAX_INVENTORY]
        body = bytearray(_INVENTORY_HEAD.pack(MSG_INVENTORY, len(chunk)))
        for code, object_id, crc in chunk:
            body += _INVENTORY_ITEM.pack(code, object_id, crc)
        frames.append(bytes(body))
    return frames


def encode_offer(sending: int, total: int) -> bytes:
    """Annonce courte : combien partent, combien ce nœud possède."""
    return bytes((MSG_OFFER, max(0, min(int(sending), 255)), max(0, min(int(total), 255))))


def fingerprints_crc(items) -> int:
    """CRC32 canonique des empreintes (kind|id|crc) triées — même ordre PC/Android."""
    rows: list[tuple[int, int, int]] = []
    for item in items or []:
        code = _KIND_CODE.get(str(item.get("kind") or ""))
        if code is None:
            continue
        rows.append(
            (
                code,
                _object_id(item.get("object_id")),
                int(item.get("crc") or 0) & 0xFFFFFFFF,
            )
        )
    rows.sort()
    acc = 0
    for code, object_id, crc in rows:
        acc = zlib.crc32(_INVENTORY_ITEM.pack(code, object_id, crc), acc)
    return acc & 0xFFFFFFFF


def living_fingerprints(objects) -> list[dict]:
    """Empreintes vivantes (kind, object_id, crc) pour snapshot / set_crc."""
    found: list[dict] = []
    for obj in objects or []:
        if obj.get("deleted"):
            continue
        kind = str(obj.get("kind") or "")
        if kind not in _KIND_CODE:
            continue
        try:
            payload = encode_stored(obj)
        except (TacticalError, TypeError, ValueError):
            continue
        found.append(
            {
                "kind": kind,
                "object_id": int(obj.get("object_id") or 0),
                "crc": payload_crc(payload),
            }
        )
    return found


def pack_fingerprint_blob(items) -> bytes:
    """BLOB compact : u16 count + N × (kind_code, object_id, crc)."""
    rows: list[tuple[int, int, int]] = []
    for item in items or []:
        code = _KIND_CODE.get(str(item.get("kind") or ""))
        if code is None:
            continue
        rows.append(
            (
                code,
                _object_id(item.get("object_id")),
                int(item.get("crc") or 0) & 0xFFFFFFFF,
            )
        )
    rows.sort()
    body = bytearray(struct.pack("<H", len(rows)))
    for code, object_id, crc in rows:
        body += _INVENTORY_ITEM.pack(code, object_id, crc)
    return bytes(body)


def unpack_fingerprint_blob(blob: bytes) -> list[dict] | None:
    """Inverse de [pack_fingerprint_blob] ; None si tronqué / invalide."""
    raw = bytes(blob or b"")
    if len(raw) < 2:
        return None
    (count,) = struct.unpack_from("<H", raw, 0)
    need = 2 + count * _INVENTORY_ITEM.size
    if count > 4096 or len(raw) < need:
        return None
    items: list[dict] = []
    offset = 2
    for _ in range(count):
        code, object_id, crc = _INVENTORY_ITEM.unpack_from(raw, offset)
        offset += _INVENTORY_ITEM.size
        name = _CODE_KIND.get(int(code))
        if name is None:
            return None
        items.append(
            {
                "kind": name,
                "object_id": int(object_id),
                "crc": int(crc) & 0xFFFFFFFF,
            }
        )
    return items


def objects_absent_from_fingerprints(objects, fingerprints) -> list[dict]:
    """Objets locaux absents (ou CRC ≠) de l'ensemble d'empreintes snapshot."""
    remote = {
        (str(item.get("kind") or ""), int(item.get("object_id") or 0)): int(item.get("crc") or 0)
        & 0xFFFFFFFF
        for item in fingerprints or []
    }
    gap: list[dict] = []
    for obj in objects or []:
        kind = str(obj.get("kind") or "")
        if kind not in _KIND_CODE:
            continue
        try:
            payload = encode_stored(obj)
        except (TacticalError, TypeError, ValueError):
            continue
        key = (kind, int(obj.get("object_id") or 0))
        crc = payload_crc(payload)
        if remote.get(key) == crc:
            continue
        gap.append(obj)
    return gap


def truth_digest_from_objects(campaign_id: str, objects) -> dict:
    """Empreinte partagée de la campagne : vivants + tombstones (pas les masques locaux)."""
    living: list[dict] = []
    tombs: list[dict] = []
    max_updated = 0
    for obj in objects or []:
        try:
            payload = encode_stored(obj)
        except (TacticalError, TypeError, ValueError):
            continue
        kind = str(obj.get("kind") or "")
        if kind not in _KIND_CODE:
            continue
        row = {
            "kind": kind,
            "object_id": int(obj.get("object_id") or 0),
            "crc": payload_crc(payload),
        }
        max_updated = max(max_updated, int(obj.get("updated_at") or 0) & 0xFFFFFFFF)
        if obj.get("deleted"):
            tombs.append(row)
        else:
            living.append(row)
    return {
        "campaign_id": str(campaign_id or "").strip(),
        "alive_count": len(living),
        "tomb_count": len(tombs),
        "max_updated_at": max_updated,
        "set_crc": fingerprints_crc(living),
        "tomb_crc": fingerprints_crc(tombs),
    }


def encode_truth_digest(digest: dict) -> bytes:
    """Trame 0x0B (~34 B) : probe d'alignement avant inventaire multi-trames."""
    try:
        raw = uuid.UUID(str(digest.get("campaign_id") or "")).bytes
    except (TypeError, ValueError) as exc:
        raise TacticalError("id de campagne invalide", "campaign_id") from exc
    return _TRUTH.pack(
        MSG_TRUTH,
        FLAG_TRUTH_TOMB,
        raw,
        max(0, min(int(digest.get("alive_count") or 0), 65535)),
        max(0, min(int(digest.get("tomb_count") or 0), 65535)),
        int(digest.get("max_updated_at") or 0) & 0xFFFFFFFF,
        int(digest.get("set_crc") or 0) & 0xFFFFFFFF,
        int(digest.get("tomb_crc") or 0) & 0xFFFFFFFF,
    )


def inventory_items(objects, hidden=None) -> list[dict]:
    """Empreintes enregistrées, plus celles effacées ici pour ne pas les redemander."""
    found = []
    seen = set()
    for obj in objects or []:
        try:
            payload = encode_stored(obj)
        except (TacticalError, TypeError, ValueError):
            continue
        key = (obj.get("kind"), int(obj.get("object_id")))
        seen.add(key)
        found.append(
            {
                "kind": obj.get("kind"),
                "object_id": int(obj.get("object_id")),
                "crc": payload_crc(payload),
            }
        )
    for row in hidden or []:
        key = (row.get("kind"), int(row.get("object_id") or 0))
        if key in seen or not key[0]:
            continue
        seen.add(key)
        found.append(
            {
                "kind": key[0],
                "object_id": key[1],
                "crc": int(row.get("crc") or 0) & 0xFFFFFFFF,
            }
        )
    return found


def inspect_payload(payload: bytes | bytearray | None) -> dict | None:
    """Objet, accusé ou inventaire. None si la trame est inexploitable."""
    if not isinstance(payload, (bytes, bytearray)) or not payload:
        return None
    kind = payload[0]
    try:
        if kind == MSG_ACK:
            if len(payload) < _ACK.size:
                return None
            _msg, code, object_id, crc = _ACK.unpack_from(payload)
            name = _CODE_KIND.get(int(code))
            if name is None:
                return None
            return {
                "frame": "ack",
                "kind": name,
                "object_id": int(object_id),
                "crc": int(crc) & 0xFFFFFFFF,
            }
        if kind == MSG_INVENTORY:
            if len(payload) < _INVENTORY_HEAD.size:
                return None
            _msg, count = _INVENTORY_HEAD.unpack_from(payload)
            count = int(count)
            need = _INVENTORY_HEAD.size + count * _INVENTORY_ITEM.size
            if count > MAX_INVENTORY or len(payload) < need:
                return None
            items = []
            offset = _INVENTORY_HEAD.size
            for _index in range(count):
                code, object_id, crc = _INVENTORY_ITEM.unpack_from(payload, offset)
                offset += _INVENTORY_ITEM.size
                name = _CODE_KIND.get(int(code))
                if name is None:
                    return None
                items.append(
                    {
                        "kind": name,
                        "object_id": int(object_id),
                        "crc": int(crc) & 0xFFFFFFFF,
                    }
                )
            return {"frame": "inventory", "items": items}
        if kind == MSG_OFFER and len(payload) >= 3:
            return {
                "frame": "offer",
                "sending": int(payload[1]),
                "total": int(payload[2]),
            }
        if kind == MSG_SYNC and len(payload) >= 5:
            (since,) = struct.unpack_from("<I", payload, 1)
            return {"frame": "sync", "since": int(since)}
        if kind == MSG_CAMPAIGN and len(payload) >= 18:
            raw = bytes(payload[1:17])
            name_len = int(payload[17])
            if name_len > CAMPAIGN_NAME_MAX or len(payload) < 18 + name_len:
                return None
            campaign_id = str(uuid.UUID(bytes=raw))
            name = bytes(payload[18 : 18 + name_len]).decode("utf-8", errors="replace").strip()
            return {
                "frame": "campaign",
                "campaign_id": campaign_id,
                "name": name or DEFAULT_CAMPAIGN_NAME,
            }
        if kind == MSG_NODE_STATUS:
            return decode_node_status(payload)
        if kind == MSG_TRUTH:
            if len(payload) < _TRUTH.size:
                return None
            (
                _msg,
                flags,
                raw,
                alive,
                tombs,
                max_upd,
                set_crc,
                tomb_crc,
            ) = _TRUTH.unpack_from(payload)
            if not (int(flags) & FLAG_TRUTH_TOMB):
                return None
            campaign_id = str(uuid.UUID(bytes=bytes(raw)))
            return {
                "frame": "truth",
                "campaign_id": campaign_id,
                "alive_count": int(alive),
                "tomb_count": int(tombs),
                "max_updated_at": int(max_upd) & 0xFFFFFFFF,
                "set_crc": int(set_crc) & 0xFFFFFFFF,
                "tomb_crc": int(tomb_crc) & 0xFFFFFFFF,
            }
    except (struct.error, TypeError, ValueError):
        return None
    found = decode_payload(payload)
    raw = canonical_bytes(payload)
    if found is None or raw is None:
        return None
    found["frame"] = "object"
    found["crc"] = payload_crc(raw)
    return found


class TacticalSync:
    """Renvois espacés, accusés d'affichage, et rattrapage par inventaire."""

    def __init__(self, clock=None) -> None:
        self._clock = clock or time.monotonic
        self._pending: dict[tuple[str, int], dict] = {}
        self._ack_sent: dict[tuple[str, int, int], float] = {}
        self._inventory_at = 0.0
        self._channel = 0
        self._heal: list[tuple[bytes, int, tuple[str, int]]] = []
        self._heal_at = 0.0
        self._catch: list[tuple[bytes, int, tuple[str, int]]] = []
        self._catch_at = 0.0
        self._sent_at: dict[tuple[str, int], float] = {}
        self._last_offer: bytes | None = None
        self._tx_hold_until = 0.0
        self._next_tx_at = 0.0
        self._profile: RadioProfile = DEFAULT_PROFILE

    def _moment(self, now: float | None) -> float:
        return self._clock() if now is None else float(now)

    def set_local_radio(self, region=None, modem=None) -> RadioProfile:
        """Applique région + modem lus sur le nœud local (pas le pair)."""
        self._profile = resolve_profile(region, modem)
        return self._profile

    def radio_profile(self) -> RadioProfile:
        return self._profile

    def note_tx(self, now=None) -> None:
        """Enregistre une émission réussie pour respecter ``min_tx_interval_s``."""
        moment = self._moment(now)
        self._next_tx_at = moment + float(self._profile.min_tx_interval_s)

    def note_duty_cycle(self, now=None) -> float:
        """Pause TX après DUTY_CYCLE_LIMIT ; durée = hold du profil local.

        Ne contourne pas le quota : chaque appel réarme depuis *maintenant*.
        """
        moment = self._moment(now)
        hold = float(self._profile.duty_hold_s) if self._profile else DUTY_CYCLE_HOLD_S
        until = moment + hold
        self._tx_hold_until = until
        self._next_tx_at = max(float(self._next_tx_at), until)
        for item in self._pending.values():
            if item["acked"]:
                continue
            if float(item["next_at"]) < until:
                item["next_at"] = until
        self._heal_at = max(float(self._heal_at), until)
        self._catch_at = max(float(self._catch_at), until)
        self._inventory_at = max(float(self._inventory_at), until)
        self._last_offer = None
        return until

    def tx_held(self, now=None) -> bool:
        return self._moment(now) < self._tx_hold_until

    def tx_hold_remaining(self, now=None) -> float:
        return max(0.0, self._tx_hold_until - self._moment(now))

    def tx_interval_remaining(self, now=None) -> float:
        return max(0.0, self._next_tx_at - self._moment(now))

    def can_emit(self, now=None) -> bool:
        moment = self._moment(now)
        if moment < self._tx_hold_until:
            return False
        return moment >= self._next_tx_at

    def saturation_state(self, now=None) -> str:
        moment = self._moment(now)
        if moment < self._tx_hold_until:
            return SATURATION_HELD
        if moment < self._next_tx_at:
            return SATURATION_DEFERRED
        return SATURATION_OK

    def track(self, kind: str, object_id, payload: bytes, channel: int, sent: bool, now=None) -> None:
        moment = self._moment(now)
        number = int(object_id)
        self._channel = int(channel)
        ready_at = moment
        if not sent:
            ready_at = max(moment, self._tx_hold_until, self._next_tx_at)
        self._pending[(kind, number)] = {
            "payload": bytes(payload),
            "crc": payload_crc(payload),
            "channel": int(channel),
            "attempts": 1 if sent else 0,
            "acked": False,
            "next_at": ready_at + (RETRY_AFTER_S if sent else 0.0),
        }

    def status(self, kind: str, object_id, now=None) -> str:
        item = self._pending.get((kind, int(object_id)))
        if item is None:
            return ""
        if item["acked"]:
            return SYNC_DISPLAYED
        if int(item["attempts"]) >= MAX_ATTEMPTS:
            return SYNC_UNCONFIRMED
        if self.saturation_state(now) != SATURATION_OK and int(item["attempts"]) == 0:
            return SYNC_QUOTA
        if self.tx_held(now):
            return SYNC_QUOTA
        return OUTBOUND_SYNC_PENDING

    def nudge_unacked(self, now=None) -> int:
        """Voisin vivant : rend dus les pending non ACK (la suite passe par due(limit=1)).

        Ne renvoie aucun paquet ici — pas de rafale ; le flush (~5 s) envoie 1/tic.
        Respecte hold + intervalle profil (ne pas avancer ``next_at`` trop tôt).
        """
        moment = self._moment(now)
        target = max(moment, self._tx_hold_until, self._next_tx_at)
        count = 0
        for item in self._pending.values():
            if item["acked"]:
                continue
            item["next_at"] = target
            count += 1
        return count

    def due(self, now=None, limit: int | None = None) -> list[tuple[bytes, int]]:
        """Renvois rapides (RETRY_AFTER_S) puis, après MAX_ATTEMPTS, renvois lents (RESEND_COOLDOWN_S).

        Le wipe / mark_empty PeerSyncBook ne touche pas cette file : un nouvel objet
        track()'é reste éligible. Canal = celui enregistré à l'émission.
        ``limit`` borne le nombre de paquets mutés/renvoyés (anti-bouchon radio PC).
        """
        moment = self._moment(now)
        if not self.can_emit(now):
            return []
        ready = []
        # Vivants d'abord : sous congestion (limit=1), les tombstones attendent.
        pending_rows = sorted(
            self._pending.values(),
            key=lambda item: (1 if payload_is_deleted(item.get("payload")) else 0),
        )
        for item in pending_rows:
            if limit is not None and len(ready) >= limit:
                break
            if item["acked"]:
                continue
            if item["next_at"] > moment:
                continue
            if int(item["attempts"]) >= MAX_ATTEMPTS:
                # Toujours renvoyer (lent) tant qu'aucun ACK d'affichage.
                item["next_at"] = moment + RESEND_COOLDOWN_S
                ready.append((item["payload"], int(item["channel"])))
                continue
            item["attempts"] += 1
            item["next_at"] = moment + RETRY_AFTER_S
            ready.append((item["payload"], int(item["channel"])))
        return ready

    def on_ack(self, kind: str, object_id, crc: int) -> bool:
        item = self._pending.get((str(kind), int(object_id)))
        if item is None or item["acked"]:
            return False
        if int(item["crc"]) & 0xFFFFFFFF != int(crc) & 0xFFFFFFFF:
            return False
        item["acked"] = True
        return True

    def acked_marks(self) -> list[tuple[str, int, int]]:
        """Objets de la file déjà acquittés : (kind, id, crc)."""
        marks = []
        for (kind, object_id), item in self._pending.items():
            if not item.get("acked"):
                continue
            marks.append((str(kind), int(object_id), int(item["crc"]) & 0xFFFFFFFF))
        return marks

    def confirm_all_pending(self) -> int:
        """Digest aligné : plus de retry ACK — le set est déjà chez le pair."""
        count = 0
        for item in self._pending.values():
            if item.get("acked"):
                continue
            item["acked"] = True
            count += 1
        return count

    def ack_reject_reason(self, kind: str, object_id, crc: int) -> str:
        """Pourquoi un ACK n'a pas confirmé (journal). Chaîne vide si OK / déjà acké."""
        item = self._pending.get((str(kind), int(object_id)))
        if item is None:
            return "unknown_object"
        if item["acked"]:
            return "already"
        if int(item["crc"]) & 0xFFFFFFFF != int(crc) & 0xFFFFFFFF:
            return (
                f"crc_mismatch have={int(item['crc']) & 0xFFFFFFFF:08x} "
                f"got={int(crc) & 0xFFFFFFFF:08x}"
            )
        return ""

    def ack_for(self, kind: str, object_id, crc: int, now=None) -> bytes | None:
        moment = self._moment(now)
        key = (kind, int(object_id), int(crc) & 0xFFFFFFFF)
        last = self._ack_sent.get(key)
        if last is not None and moment - last < ACK_GAP_S:
            return None
        self._ack_sent[key] = moment
        return encode_ack(kind, object_id, key[2])

    def arm_inventory(self, delay: float, now=None) -> None:
        self._inventory_at = self._moment(now) + float(delay)

    def inventory_due(self, now=None) -> bool:
        moment = self._moment(now)
        if not self.can_emit(now):
            return False
        if moment < self._inventory_at:
            return False
        self._inventory_at = moment + INVENTORY_EVERY_S
        return True

    def drop(self, kind: str, object_id) -> None:
        key = (kind, int(object_id))
        self._pending.pop(key, None)
        self._heal = [item for item in self._heal if item[2] != key]
        self._catch = [item for item in self._catch if item[2] != key]

    def clear_outbound(self) -> None:
        """RAZ file TX (pending / heal / catch) — ex. changement de campagne."""
        self._pending.clear()
        self._heal.clear()
        self._catch.clear()
        self._sent_at.clear()
        self._ack_sent.clear()
        self._last_offer = None
        self._heal_at = 0.0
        self._catch_at = 0.0
        self._tx_hold_until = 0.0
        self._next_tx_at = 0.0
        # Empêche un inventaire « dû » immédiat avec l’ancien jeu d’objets.
        self._inventory_at = self._moment(None) + 30.0

    def has_outbound(self) -> bool:
        return bool(self._pending or self._heal or self._catch)

    def has_catchup_in_flight(self) -> bool:
        """Heal / catch-up encore en file (ignore les seuls pending ACK).

        Sert à ne pas réécrire ``_catch`` sur un sync_req pendant un transfert.
        """
        return bool(self._heal or self._catch)

    def take_offer(self) -> bytes | None:
        offer = self._last_offer
        self._last_offer = None
        return offer

    def _tombstone_already_confirmed(self, key: tuple[str, int], crc: int) -> bool:
        """Ne pas re-heal un tombstone déjà confirmé (ACK affichage / inventaire)."""
        pending = self._pending.get(key)
        if pending is None or not pending.get("acked"):
            return False
        return int(pending.get("crc") or 0) & 0xFFFFFFFF == int(crc) & 0xFFFFFFFF

    def catch_up(self, since: int, local_objects, channel: int | None = None, now=None) -> list[tuple[bytes, int]]:
        """Répond à un sync_req : 1 immédiat, le reste au rythme du flush (~5 s)."""
        moment = self._moment(now)
        used = self._channel if channel is None else int(channel)
        cutoff = int(since or 0) & 0xFFFFFFFF
        living: list[tuple[bytes, int, tuple[str, int]]] = []
        tombs: list[tuple[bytes, int, tuple[str, int]]] = []
        for obj in local_objects or []:
            updated = int(obj.get("updated_at") or 0)
            if cutoff and (updated == 0 or updated <= cutoff):
                continue
            try:
                payload = encode_stored(obj)
            except (TacticalError, TypeError, ValueError):
                continue
            key = (obj.get("kind") or "", int(obj.get("object_id") or 0))
            crc = payload_crc(payload)
            deleted = bool(obj.get("deleted"))
            if deleted and self._tombstone_already_confirmed(key, crc):
                continue
            row = (payload, used, key)
            (tombs if deleted else living).append(row)
        gap = living + tombs
        immediate = gap[:HEAL_IMMEDIATE]
        self._catch = gap[HEAL_IMMEDIATE:]
        # Suite résiduelle : pause HEAL_GAP (pas de rafale au rythme du seul tic 5 s).
        self._catch_at = moment + HEAL_GAP_S
        self._last_offer = encode_offer(len(gap), len(gap))
        return [(payload, item_channel) for payload, item_channel, _key in immediate]

    def defer_heal(self, pieces, now=None) -> None:
        """Réinjecte des heals différés (ex. après offer) dans la file unique ``_heal``.

        Évite une seconde file UI (``heal_rest``) qui doublonnait le pacing.
        """
        moment = self._moment(now)
        rows: list[tuple[bytes, int, tuple[str, int]]] = []
        for item in pieces or []:
            try:
                payload, channel = item[0], int(item[1])
            except (TypeError, ValueError, IndexError):
                continue
            payload = bytes(payload)
            found = inspect_payload(payload)
            if not isinstance(found, dict) or found.get("frame") != "object":
                continue
            kind = str(found.get("kind") or "")
            try:
                object_id = int(found.get("object_id") or 0)
            except (TypeError, ValueError):
                continue
            if not kind:
                continue
            rows.append((payload, channel, (kind, object_id)))
        if not rows:
            return
        self._heal = rows + self._heal
        # Dispo au prochain heal_due (sous can_emit / tic), sans attendre HEAL_GAP.
        self._heal_at = min(float(self._heal_at), moment) if self._heal_at else moment

    def heal_due(self, now=None, limit: int | None = None) -> list[tuple[bytes, int]]:
        moment = self._moment(now)
        if not self.can_emit(now):
            return []
        from_catch = False
        queue = self._heal
        if not queue or moment < self._heal_at:
            queue = self._catch if moment >= self._catch_at else []
            from_catch = bool(queue)
        if not queue:
            return []
        # Vivants avant tombstones dans la file.
        queue.sort(key=lambda item: (1 if payload_is_deleted(item[0]) else 0))
        if from_catch:
            self._catch = queue
        else:
            self._heal = queue
        default_cap = HEAL_IMMEDIATE
        cap = default_cap if limit is None else max(0, min(int(limit), INVENTORY_HEAL_LIMIT))
        if cap <= 0:
            return []
        batch = queue[:cap]
        if from_catch:
            self._catch = queue[cap:]
            self._catch_at = moment + HEAL_GAP_S
        else:
            self._heal = queue[cap:]
            self._heal_at = moment + HEAL_GAP_S
        ready = []
        for payload, channel, key in batch:
            crc = payload_crc(payload)
            if payload_is_deleted(payload) and self._tombstone_already_confirmed(key, crc):
                continue
            self._sent_at[key] = moment
            existing = self._pending.get(key)
            # catch-up (sync_req) : renvoyer même si un ACK passé — le demandeur a perdu l'objet.
            if (
                not from_catch
                and existing is not None
                and existing.get("acked")
                and int(existing.get("crc") or 0) == crc
            ):
                continue
            self._pending[key] = {
                "payload": payload,
                "crc": crc,
                "channel": channel,
                "attempts": 1,
                "acked": False,
                "next_at": moment + RETRY_AFTER_S,
            }
            ready.append((payload, channel))
        return ready

    def missing(self, remote_items, local_objects, now=None) -> tuple[list[tuple[bytes, int]], list[tuple[str, int]]]:
        """Objets absents de l'inventaire reçu (vivants in/out + tombstones out)."""
        moment = self._moment(now)
        remote = {
            (item.get("kind"), int(item.get("object_id"))): int(item.get("crc") or 0) & 0xFFFFFFFF
            for item in remote_items or []
        }
        resend: list[tuple[bytes, int]] = []
        confirmed: list[tuple[str, int]] = []
        living: list[tuple[bytes, int, tuple[str, int]]] = []
        tombs: list[tuple[bytes, int, tuple[str, int]]] = []
        authored = 0
        for obj in local_objects or []:
            # Vivants out *et* in (copie reçue) — sinon Récupérer ne soigne rien
            # quand le pair n'a que des direction=in. Tombstones : seulement les nôtres.
            if obj.get("direction") != "out" and bool(obj.get("deleted")):
                continue
            kind = obj.get("kind") or ""
            try:
                payload = encode_stored(obj)
            except (TacticalError, TypeError, ValueError):
                continue
            authored += 1
            crc = payload_crc(payload)
            key = (kind, int(obj.get("object_id")))
            if remote.get(key) == crc:
                pending = self._pending.get(key)
                if pending is None or pending["crc"] != crc:
                    self._pending[key] = {
                        "payload": payload,
                        "crc": crc,
                        "channel": self._channel,
                        "attempts": 1,
                        "acked": True,
                        "next_at": moment,
                    }
                    confirmed.append(key)
                elif not pending["acked"]:
                    pending["acked"] = True
                    confirmed.append(key)
                # Tombstone confirmé : retirer d'éventuelles files heal/catch.
                if bool(obj.get("deleted")):
                    self._heal = [item for item in self._heal if item[2] != key]
                    self._catch = [item for item in self._catch if item[2] != key]
                continue
            if bool(obj.get("deleted")) and self._tombstone_already_confirmed(key, crc):
                continue
            pending = self._pending.get(key)
            channel = int(pending["channel"]) if pending is not None else self._channel
            row = (payload, channel, key)
            (tombs if bool(obj.get("deleted")) else living).append(row)
        gap = living + tombs
        immediate = gap[:HEAL_IMMEDIATE]
        self._heal = gap[HEAL_IMMEDIATE:]
        # Suite résiduelle espacée (HEAL_GAP) ; l'immédiat part via TX ou defer_heal.
        self._heal_at = moment + HEAL_GAP_S
        self._last_offer = encode_offer(len(gap), authored)
        for payload, channel, key in immediate:
            pending = self._pending.get(key)
            if pending is None or pending["crc"] != payload_crc(payload):
                self._pending[key] = {
                    "payload": payload,
                    "crc": payload_crc(payload),
                    "channel": channel,
                    "attempts": 1,
                    "acked": False,
                    "next_at": moment + RETRY_AFTER_S,
                }
            else:
                pending["next_at"] = moment + RETRY_AFTER_S
                if pending["attempts"] < MAX_ATTEMPTS:
                    pending["attempts"] += 1
            self._sent_at[key] = moment
            resend.append((payload, channel))
        return resend, confirmed


class FetchSession:
    """Bilan d'une récupération : reçu contre annoncé, puis Complet ou Partiel."""

    def __init__(self, known, now: float) -> None:
        self.known = [(str(node_id), str(short or "")[:SHORT_MAX]) for node_id, short in known if node_id]
        self.started = float(now)
        self.deadline = self.started + FETCH_DEADLINE_S
        self.repeat_at = self.started + FETCH_REPEAT_S
        self.repeated = False
        self.offers: dict[str, dict] = {}
        self._early: dict[str, int] = {}

    def on_offer(self, node_id: str, short: str, sending: int, total: int | None = None) -> None:
        node_id = str(node_id)
        known_ids = {known_id for known_id, _short in self.known}
        # Ignore les nœuds hors liste attendue (hors canal actif).
        if known_ids and node_id not in known_ids:
            return
        current = self.offers.get(node_id)
        got = int(current["got"]) if current else int(self._early.pop(node_id, 0))
        label = str(short or "")[:SHORT_MAX]
        if not label:
            for known_id, known_short in self.known:
                if known_id == node_id:
                    label = known_short
                    break
        sending = max(0, int(sending))
        possessed = sending if total is None else max(0, int(total))
        self.offers[str(node_id)] = {
            "short": label or str(node_id)[-SHORT_MAX:],
            "sending": sending,
            "total": possessed,
            "got": min(got, sending),
        }

    def on_object(self, node_id: str) -> None:
        node_id = str(node_id)
        known_ids = {known_id for known_id, _short in self.known}
        if known_ids and node_id not in known_ids:
            return
        item = self.offers.get(node_id)
        if item is None:
            self._early[node_id] = self._early.get(node_id, 0) + 1
            return
        if item["got"] >= item["sending"]:
            return
        item["got"] += 1

    def repeat_due(self, now: float) -> bool:
        if self.repeated or float(now) < self.repeat_at:
            return False
        self.repeated = True
        return True

    def line(self) -> str:
        if not self.offers:
            return t("fetch_waiting_nodes")
        announced = sum(int(item["sending"]) for item in self.offers.values())
        got = sum(int(item["got"]) for item in self.offers.values())
        parts = [t("fetch_objects_received", got=got, announced=announced)]
        for node_id, short in self.known:
            item = self.offers.get(node_id)
            if item is None:
                continue
            label = item["short"] or short or node_id[-SHORT_MAX:]
            left = int(item["sending"]) - int(item["got"])
            parts.append(
                t("fetch_node_up_to_date", label=label)
                if left <= 0
                else t("fetch_node_remaining", label=label, left=left)
            )
        return " · ".join(parts)

    def verdict(self, now: float) -> str | None:
        known_ids = {node_id for node_id, _short in self.known}
        missing = [short or node_id[-SHORT_MAX:] for node_id, short in self.known if node_id not in self.offers]
        behind = [
            str(item["short"])
            for node_id, item in self.offers.items()
            if node_id in known_ids and int(item["got"]) < int(item["sending"])
        ]
        if not missing and not behind and (self.known or self.offers):
            return t("fetch_complete")
        if float(now) < self.deadline:
            return None
        if not missing and not behind:
            return t("fetch_complete")
        names = []
        for name in missing + behind:
            if name and name not in names:
                names.append(name)
        if not names:
            return t("fetch_partial")
        return t("fetch_partial_named", status=t("fetch_partial"), names=", ".join(names))


class JoinCatchup:
    """Rejoindre une campagne : une annonce, puis la récupération, un paquet à la fois.

    ``on_accept`` ne lance pas le sync dans le même geste que l'annonce.
    Si le quota bloque, le résultat est ``deferred`` : rien n'est « lancé ».
    """

    def __init__(self) -> None:
        self.announce_pending = False
        self.recover_pending = False

    def clear(self) -> None:
        self.announce_pending = False
        self.recover_pending = False

    def on_accept(self, *, linked: bool, can_emit: bool) -> str:
        self.announce_pending = True
        self.recover_pending = True
        if not linked:
            return "offline"
        if not can_emit:
            return "deferred"
        self.announce_pending = False
        return "announced"

    def take_next(self, *, can_emit: bool) -> str | None:
        """Un seul pas : ``announce``, ``recover``, ou rien si le quota bloque."""
        if not can_emit:
            return None
        if self.announce_pending:
            self.announce_pending = False
            return "announce"
        if self.recover_pending:
            self.recover_pending = False
            return "recover"
        return None

    def reopen_announce(self) -> None:
        self.announce_pending = True

    def defer_recover(self) -> None:
        self.recover_pending = True

    def note_recover_sent(self) -> None:
        self.recover_pending = False


def recovery_notice(*, sent: bool, blocked: str) -> str:
    """Clé i18n : lancé seulement si le sync_req est parti."""
    if sent:
        return "notice_recover_started"
    return blocked or "notice_quota_deferred"


_SYNC_GLYPH = {
    SYNC_COMPLETE: "●",
    SYNC_PARTIAL: "◐",
    SYNC_PENDING: "…",
    SYNC_UNKNOWN: "·",
}


def _is_live_outbound(obj: dict) -> bool:
    """Objet émis encore visible (les tombstones ne comptent pas pour la pastille)."""
    if obj.get("direction") != "out":
        return False
    if obj.get("deleted"):
        return False
    return True


def authored_keys(local_objects) -> list[tuple[str, int]]:
    """Clés (kind, id) de nos objets émis vivants encore encodables."""
    keys: list[tuple[str, int]] = []
    for obj in local_objects or []:
        if not _is_live_outbound(obj):
            continue
        try:
            encode_stored(obj)
        except (TacticalError, TypeError, ValueError):
            continue
        keys.append((obj.get("kind") or "", int(obj.get("object_id") or 0)))
    return keys


def authored_inventory_match(remote_items, local_objects) -> tuple[str, int, int, set[tuple[str, int]]]:
    """Compare l'inventaire distant à nos objets émis vivants. (statut, confirmés, émis, clés ok)."""
    remote = {
        (item.get("kind"), int(item.get("object_id"))): int(item.get("crc") or 0) & 0xFFFFFFFF
        for item in remote_items or []
    }
    matched_keys: set[tuple[str, int]] = set()
    authored = 0
    for obj in local_objects or []:
        if not _is_live_outbound(obj):
            continue
        try:
            payload = encode_stored(obj)
        except (TacticalError, TypeError, ValueError):
            continue
        authored += 1
        kind = obj.get("kind") or ""
        key = (kind, int(obj.get("object_id") or 0))
        if remote.get(key) == payload_crc(payload):
            matched_keys.add(key)
    matched = len(matched_keys)
    if authored == 0:
        return SYNC_COMPLETE, 0, 0, set()
    if matched >= authored:
        return SYNC_COMPLETE, matched, authored, matched_keys
    return SYNC_PARTIAL, matched, authored, matched_keys


class PeerSyncBook:
    """Statut sync objets tactiques (et Mission liée) par nœud distant.

    Deux axes distincts :
    - *Envoyé* (outbound) : ce que le voisin a confirmé de *mes* objets vivants.
    - *Reçu* (inbound / fetch) : ce que j'attends ou reçois de ce voisin.
    Une offre inbound n'écrase jamais le bilan Envoyé.
    """

    def __init__(self) -> None:
        self._status: dict[str, str] = {}
        self._matched: dict[str, int] = {}
        self._total: dict[str, int] = {}
        self._confirmed: dict[str, set[tuple[str, int]]] = {}
        self._fetching: set[str] = set()
        self._inbound_got: dict[str, int] = {}
        self._inbound_total: dict[str, int] = {}
        self._inbound_announced: dict[str, int] = {}
        self._inbound_keys: dict[str, set[tuple[str, int]]] = {}
        # Empreintes annoncées par l'inventaire (cumul des trames, pas le dernier lot).
        self._inventory_announced: dict[str, set[tuple[str, int]]] = {}
        self._offer_total: dict[str, int] = {}
        self._offer_sending: dict[str, int] = {}
        # Digest 0x0B : aligned / diverged / unknown par nœud.
        self._truth: dict[str, str] = {}

    def clear(self) -> None:
        self._status.clear()
        self._matched.clear()
        self._total.clear()
        self._confirmed.clear()
        self._fetching.clear()
        self._inbound_got.clear()
        self._inbound_total.clear()
        self._inbound_announced.clear()
        self._inbound_keys.clear()
        self._inventory_announced.clear()
        self._offer_total.clear()
        self._offer_sending.clear()
        self._truth.clear()

    def status(self, node_id: str) -> str:
        """Statut *Envoyé* uniquement (jamais pollué par la récupération)."""
        return self._status.get(str(node_id), SYNC_UNKNOWN)

    def counts(self, node_id: str) -> tuple[int, int]:
        """Compteurs *Envoyé* (confirmés / émis vivants)."""
        nid = str(node_id)
        return int(self._matched.get(nid, 0)), int(self._total.get(nid, 0))

    def inbound_counts(self, node_id: str) -> tuple[int, int]:
        nid = str(node_id)
        return int(self._inbound_got.get(nid, 0)), int(self._inbound_total.get(nid, 0))

    def is_fetching(self, node_id: str) -> bool:
        return str(node_id) in self._fetching

    def sent_label(self, node_id: str) -> str:
        """Libellé Envoyé : complet / partiel / en cours / inconnu (sans ratio)."""
        nid = str(node_id)
        status = self._status.get(nid, SYNC_UNKNOWN)
        glyph = _SYNC_GLYPH.get(status, "·")
        if status == SYNC_UNKNOWN:
            return t("peer_glyph_unknown", glyph=glyph)
        if status == SYNC_IN_PROGRESS:
            return t("peer_sent_pending_qual", glyph=glyph)
        if status == SYNC_COMPLETE:
            return t("peer_sent_complete_qual", glyph=glyph)
        return t("peer_glyph_partial", glyph=glyph)

    def received_label(self, node_id: str) -> str:
        """Libellé Reçu qualitatif ; digest aligné = complet (résiste à une coupure session)."""
        nid = str(node_id)
        if self._truth.get(nid) == TRUTH_ALIGNED:
            return t("peer_recv_complete_qual", glyph="●")
        if nid in self._fetching:
            return t("peer_recv_pending_qual", glyph="…")
        got, want = self.inbound_counts(nid)
        if got <= 0 and want <= 0:
            return "—"
        if want > 0 and got >= want:
            return t("peer_recv_complete_qual", glyph="●")
        return t("peer_recv_partial_qual", glyph="◐")

    def label(self, node_id: str) -> str:
        """Rétrocompat : résumé Envoyé (sans mélange récupération)."""
        return self.sent_label(node_id)

    def sent_compact(self, node_id: str) -> str:
        """Pastille courte Envoyé (liste) — glyph + mot court, jamais N/M."""
        return self.sent_label(node_id)

    def received_compact(self, node_id: str) -> str:
        """Pastille Reçu qualitative."""
        return self.received_label(node_id)

    def compact_label(self, node_id: str) -> str:
        """Rétrocompat : pastille Envoyé seule."""
        return self.sent_compact(node_id)

    def sent_tip(self, node_id: str) -> str:
        nid = str(node_id)
        status = self._status.get(nid, SYNC_UNKNOWN)
        matched, total = self.counts(nid)
        if status == SYNC_UNKNOWN:
            return t("peer_sent_inventory_missing")
        if status == SYNC_IN_PROGRESS:
            return t("peer_sent_resend")
        if status == SYNC_COMPLETE:
            if total == 0:
                return t("peer_sent_empty_store")
            return t("peer_sent_complete_tip")
        if total:
            return t("peer_sent_partial_count", got=matched, all=total)
        return t("peer_sent_incomplete")

    def received_tip(self, node_id: str) -> str:
        nid = str(node_id)
        if self._truth.get(nid) == TRUTH_ALIGNED:
            return t("peer_recv_complete_tip")
        if nid in self._fetching:
            return t("peer_recv_waiting")
        got, want = self.inbound_counts(nid)
        if got <= 0 and want <= 0:
            return t("peer_recv_idle")
        if want > 0 and got >= want:
            return t("peer_recv_complete_tip")
        return t("peer_recv_partial_tip")

    def tip(self, node_id: str) -> str:
        """Rétrocompat : tooltip Envoyé (sans « Récupération »)."""
        return self.sent_tip(node_id)

    def truth_status(self, node_id: str) -> str:
        return self._truth.get(str(node_id), TRUTH_UNKNOWN)

    def truth_label(self, node_id: str) -> str:
        state = self.truth_status(node_id)
        if state == TRUTH_ALIGNED:
            return t("peer_truth_aligned")
        if state == TRUTH_DIVERGED:
            return t("peer_truth_diverged")
        return t("peer_truth_unknown")

    def truth_tip(self, node_id: str) -> str:
        state = self.truth_status(node_id)
        if state == TRUTH_ALIGNED:
            return t("peer_truth_aligned_tip")
        if state == TRUTH_DIVERGED:
            return t("peer_truth_diverged_tip")
        return t("peer_truth_unknown_tip")

    def wipe_truth(self) -> None:
        """Digest périmé (TX/RX/set changé) jusqu'au prochain truth.

        Invalide aussi un ``SYNC_COMPLETE`` issu d'un ancien digest / set vide,
        sinon la pastille reste « sync canal » pendant un transfert entrant.
        """
        self._truth.clear()
        for nid, status in list(self._status.items()):
            if status == SYNC_COMPLETE:
                self._status[nid] = SYNC_UNKNOWN

    def mesh_align_status(
        self,
        peer_ids,
        *,
        has_outbound: bool = False,
        transfer_in_flight: bool = False,
    ) -> str:
        """Verdict global pour le bandeau : idle / aligned / waiting / unknown.

        Même priorité que la colonne Sync nœud : digest aligné → OK
        (ignore un ``fetching`` stale après offer). Catch-up/heal local
        et retries ACK : heal bloque, pending ACK seul non.
        """
        peers = [str(p) for p in (peer_ids or []) if str(p or "").strip()]
        if not peers:
            return MESH_ALIGN_IDLE
        truths = [self.truth_status(nid) for nid in peers]
        statuses = [self.status(nid) for nid in peers]
        if any(code == TRUTH_DIVERGED for code in truths):
            return MESH_ALIGN_WAITING
        if transfer_in_flight:
            return MESH_ALIGN_WAITING
        # Comme peer_channel_sync : digest frais gagne sur fetching stale.
        if all(code == TRUTH_ALIGNED for code in truths):
            return MESH_ALIGN_ALIGNED
        if any(self.is_fetching(nid) for nid in peers):
            return MESH_ALIGN_WAITING
        if has_outbound:
            return MESH_ALIGN_WAITING
        if any(code == SYNC_IN_PROGRESS for code in statuses):
            return MESH_ALIGN_WAITING
        if any(code == SYNC_PARTIAL for code in statuses):
            return MESH_ALIGN_WAITING
        if all(code == SYNC_COMPLETE for code in statuses):
            return MESH_ALIGN_ALIGNED
        if all(
            truth == TRUTH_UNKNOWN and status == SYNC_UNKNOWN
            for truth, status in zip(truths, statuses)
        ):
            return MESH_ALIGN_UNKNOWN
        return MESH_ALIGN_WAITING

    def mesh_align_label(
        self,
        peer_ids,
        *,
        has_outbound: bool = False,
        transfer_in_flight: bool = False,
    ) -> str:
        code = self.mesh_align_status(
            peer_ids,
            has_outbound=has_outbound,
            transfer_in_flight=transfer_in_flight,
        )
        if code == MESH_ALIGN_ALIGNED:
            return t("mesh_align_ok")
        if code == MESH_ALIGN_WAITING:
            return t("mesh_align_wait")
        if code == MESH_ALIGN_UNKNOWN:
            return t("mesh_align_unknown")
        return t("mesh_align_idle")

    def mesh_align_tip(
        self,
        peer_ids,
        *,
        has_outbound: bool = False,
        transfer_in_flight: bool = False,
    ) -> str:
        code = self.mesh_align_status(
            peer_ids,
            has_outbound=has_outbound,
            transfer_in_flight=transfer_in_flight,
        )
        if code == MESH_ALIGN_ALIGNED:
            return t("mesh_align_ok_tip")
        if code == MESH_ALIGN_WAITING:
            return t("mesh_align_wait_tip")
        if code == MESH_ALIGN_UNKNOWN:
            return t("mesh_align_unknown_tip")
        return t("mesh_align_idle_tip")

    def peer_channel_sync_status(self, node_id: str) -> str:
        """Un seul verdict par voisin : sync canal / en cours / inconnu."""
        nid = str(node_id or "")
        if not nid:
            return MESH_ALIGN_UNKNOWN
        truth = self.truth_status(nid)
        status = self.status(nid)
        if truth == TRUTH_ALIGNED:
            return MESH_ALIGN_ALIGNED
        if truth == TRUTH_DIVERGED:
            return MESH_ALIGN_WAITING
        if self.is_fetching(nid):
            return MESH_ALIGN_WAITING
        if status in {SYNC_IN_PROGRESS, SYNC_PARTIAL}:
            return MESH_ALIGN_WAITING
        if status == SYNC_COMPLETE:
            return MESH_ALIGN_ALIGNED
        return MESH_ALIGN_UNKNOWN

    def peer_channel_sync_label(self, node_id: str) -> str:
        code = self.peer_channel_sync_status(node_id)
        if code == MESH_ALIGN_ALIGNED:
            return t("peer_channel_sync_ok")
        if code == MESH_ALIGN_WAITING:
            return t("peer_channel_sync_wait")
        return t("peer_channel_sync_unknown")

    def peer_channel_sync_tip(self, node_id: str) -> str:
        code = self.peer_channel_sync_status(node_id)
        if code == MESH_ALIGN_ALIGNED:
            return t("peer_channel_sync_ok_tip")
        if code == MESH_ALIGN_WAITING:
            return t("peer_channel_sync_wait_tip")
        return t("peer_channel_sync_unknown_tip")

    def note_truth(
        self,
        node_id: str,
        remote: dict,
        local: dict,
        local_objects,
    ) -> str:
        """Compare digests campagne. Aligné → Envoyé complet si même set."""
        nid = str(node_id or "")
        if not nid:
            return TRUTH_UNKNOWN
        remote_id = str(remote.get("campaign_id") or "")
        local_id = str(local.get("campaign_id") or "")
        if not remote_id or not local_id or remote_id != local_id:
            return TRUTH_UNKNOWN
        same = (
            int(remote.get("set_crc") or 0) & 0xFFFFFFFF
            == int(local.get("set_crc") or 0) & 0xFFFFFFFF
            and int(remote.get("tomb_crc") or 0) & 0xFFFFFFFF
            == int(local.get("tomb_crc") or 0) & 0xFFFFFFFF
            and int(remote.get("alive_count") or 0) == int(local.get("alive_count") or 0)
            and int(remote.get("tomb_count") or 0) == int(local.get("tomb_count") or 0)
        )
        if same:
            self._truth[nid] = TRUTH_ALIGNED
            # Set identique → fin de récupération pour ce pair (offer stale).
            self._fetching.discard(nid)
            keys = authored_keys(local_objects)
            if not keys:
                self._apply_outbound(nid, SYNC_COMPLETE, 0, 0)
            else:
                self._confirmed[nid] = set(keys)
                self._apply_outbound(nid, SYNC_COMPLETE, len(keys), len(keys))
            return TRUTH_ALIGNED
        self._truth[nid] = TRUTH_DIVERGED
        return TRUTH_DIVERGED

    def note_inventory(self, node_id: str, remote_items, local_objects) -> str:
        """Une trame d'inventaire s'ajoute au cumul. Elle ne le remplace pas.

        L'inventaire est découpé (plusieurs trames, une par tic). Remplacer le
        bilan par la seule trame reçue faisait redescendre Envoyé.
        """
        if not node_id:
            return SYNC_UNKNOWN
        nid = str(node_id)
        self._absorb_inventory(nid, remote_items)
        _status, _matched, total, keys = authored_inventory_match(remote_items, local_objects)
        if total == 0:
            self._confirmed[nid] = set()
            self._apply_outbound(nid, SYNC_COMPLETE, 0, 0)
            return SYNC_COMPLETE
        self._confirmed.setdefault(nid, set()).update(keys)
        status = self._recompute_outbound(nid, local_objects)
        if status == SYNC_UNKNOWN:
            self._apply_outbound(nid, SYNC_PARTIAL, 0, total)
            return SYNC_PARTIAL
        return status

    def note_ack(self, node_id: str, kind: str, object_id, local_objects) -> str:
        """Un ACK `0x03` de ce nœud confirme un objet émis."""
        nid = str(node_id or "")
        if not nid or not kind:
            return SYNC_UNKNOWN
        if not authored_keys(local_objects):
            return self.mark_empty_for(nid)
        key = (str(kind), int(object_id))
        self._confirmed.setdefault(nid, set()).add(key)
        return self._recompute_outbound(nid, local_objects)

    def note_heal(self, node_id: str) -> None:
        nid = str(node_id or "")
        if not nid:
            return
        # Rien à renvoyer si store vide : rester 0/0, pas « en cours ».
        if int(self._total.get(nid, 0)) <= 0 and self._status.get(nid) == SYNC_COMPLETE:
            return
        if self._status.get(nid, SYNC_UNKNOWN) in {SYNC_PARTIAL, SYNC_UNKNOWN}:
            self._status[nid] = SYNC_IN_PROGRESS

    def note_received(self, node_id: str, kind: str, object_id, deleted: bool = False) -> None:
        """Un objet reçu de ce voisin entre dans Reçu. Un tombstone l'en retire."""
        nid = str(node_id or "")
        if not nid or not kind:
            return
        keys = self._inbound_keys.setdefault(nid, set())
        key = (str(kind), int(object_id))
        if deleted:
            keys.discard(key)
        else:
            keys.add(key)
        self._publish_inbound(nid, len(keys))

    def note_offer(self, node_id: str, sending: int, got: int = 0, total: int | None = None) -> None:
        """Offre inbound — n'écrase jamais le bilan Envoyé ni les objets déjà reçus.

        Le dénominateur Reçu est le total de campagne (inventaire ou ``total``
        de l'offre), pas ``sending`` (taille du lot qui part).
        """
        nid = str(node_id or "")
        if not nid:
            return
        sending = max(0, int(sending))
        stored = len(self._inbound_keys.get(nid, ()))
        got = max(0, int(got), stored)
        possessed = int(total) if total is not None else 0
        if possessed > 0:
            self._offer_total[nid] = max(int(self._offer_total.get(nid, 0)), possessed)
        else:
            self._offer_sending[nid] = sending
        self._recompute_inbound(nid, got)
        announced = int(self._inbound_announced.get(nid, 0))
        # Pendant une FetchSession le nœud reste « en récup » jusqu'à note_fetch_done.
        if nid in self._fetching or announced > got:
            self._fetching.add(nid)
            return
        if nid not in self._status:
            self._apply_outbound(nid, SYNC_COMPLETE, 0, 0)

    def note_fetch_start(self, node_ids) -> None:
        for raw in node_ids or []:
            nid = str(raw or "")
            if not nid:
                continue
            self._fetching.add(nid)
            self._inbound_got.setdefault(nid, 0)
            self._inbound_total.setdefault(nid, 0)

    def note_fetch_done(self) -> None:
        """Fin de FetchSession : on quitte l'attente. Le cumul Reçu reste affiché."""
        self._fetching.clear()

    def _absorb_inventory(self, node_id: str, remote_items) -> None:
        """Cumule les empreintes annoncées. Une trame suivante ne réduit pas le total."""
        keys = self._inventory_announced.setdefault(node_id, set())
        for item in remote_items or []:
            kind = str(item.get("kind") or "")
            if not kind:
                continue
            keys.add((kind, int(item.get("object_id") or 0)))
        if not keys:
            return
        self._recompute_inbound(node_id, len(self._inbound_keys.get(node_id, ())))

    def _recompute_inbound(self, node_id: str, got: int) -> None:
        """Dénominateur = inventaire cumulé ou total d'offre, jamais le dernier lot seul."""
        got = max(0, int(got))
        inventory = len(self._inventory_announced.get(node_id, ()))
        possessed = int(self._offer_total.get(node_id, 0))
        if possessed > 0:
            announced = max(inventory, possessed, got)
        else:
            sending = int(self._offer_sending.get(node_id, 0))
            announced = max(inventory, sending, got)
        self._inbound_announced[node_id] = announced
        self._inbound_got[node_id] = got
        self._inbound_total[node_id] = announced

    def _publish_inbound(self, node_id: str, got: int) -> None:
        self._recompute_inbound(node_id, got)

    def mark_empty(self) -> None:
        """Après tout effacer : Envoyé 0/0, Reçu au repos."""
        self._confirmed.clear()
        self._fetching.clear()
        self._inbound_got.clear()
        self._inbound_total.clear()
        self._inbound_announced.clear()
        self._inbound_keys.clear()
        self._inventory_announced.clear()
        self._offer_total.clear()
        self._offer_sending.clear()
        self._truth.clear()
        for nid in list(self._status.keys()):
            self._apply_outbound(nid, SYNC_COMPLETE, 0, 0)

    def realign_outbound(self, local_objects) -> None:
        """Après émission / wipe : réaligne Envoyé sur les objets vivants (évite un faux 0/0)."""
        if not authored_keys(local_objects):
            self.mark_empty()
            return
        peers = list(self._status.keys())
        if not peers:
            return
        for nid in peers:
            self._recompute_outbound(nid, local_objects)

    def mark_empty_for(self, node_id: str) -> str:
        nid = str(node_id or "")
        if not nid:
            return SYNC_UNKNOWN
        self._confirmed[nid] = set()
        self._fetching.discard(nid)
        self._inbound_got.pop(nid, None)
        self._inbound_total.pop(nid, None)
        self._inbound_announced.pop(nid, None)
        self._inbound_keys.pop(nid, None)
        self._inventory_announced.pop(nid, None)
        self._offer_total.pop(nid, None)
        self._offer_sending.pop(nid, None)
        self._truth.pop(nid, None)
        self._apply_outbound(nid, SYNC_COMPLETE, 0, 0)
        return SYNC_COMPLETE

    def _recompute_outbound(self, node_id: str, local_objects) -> str:
        keys = authored_keys(local_objects)
        total = len(keys)
        if total == 0:
            self._confirmed[node_id] = set()
            self._apply_outbound(node_id, SYNC_COMPLETE, 0, 0)
            return SYNC_COMPLETE
        confirmed = self._confirmed.get(node_id, set())
        matched = sum(1 for key in keys if key in confirmed)
        if matched >= total:
            status = SYNC_COMPLETE
        elif matched > 0:
            status = SYNC_PARTIAL
        elif node_id in self._status and self._status[node_id] != SYNC_UNKNOWN:
            status = SYNC_PARTIAL
        else:
            status = SYNC_UNKNOWN
        self._apply_outbound(node_id, status, matched, total)
        return status

    def _apply_outbound(self, node_id: str, status: str, matched: int, total: int) -> None:
        self._status[node_id] = status
        self._matched[node_id] = int(matched)
        self._total[node_id] = int(total)


def send_waypoint(interface, wp_id, lat, lon, icon, channel: int = 0, on_response=None) -> Any:
    """Diffuse un point sur le port privé."""
    payload = encode_waypoint(wp_id, lat, lon, icon)
    return _send(interface, payload, channel, on_response)


def send_polygon(interface, poly_id, points, channel: int = 0, on_response=None) -> Any:
    """Diffuse une zone sur le port privé."""
    payload = encode_polygon(poly_id, points)
    return _send(interface, payload, channel, on_response)


def send_payload(
    interface,
    payload: bytes,
    channel: int = 0,
    on_response=None,
    *,
    want_ack: bool = True,
):
    """Émet des octets déjà codés : objet, accusé ou inventaire."""
    return _send(interface, bytes(payload), channel, on_response, want_ack=want_ack)


def _send(interface, payload: bytes, channel: int, on_response, *, want_ack: bool = True) -> Any:
    kwargs = {
        "portNum": TACTICAL_PORT_NUM,
        "wantAck": bool(want_ack),
        "channelIndex": int(channel),
        # Même plafond que l'app Android : évite un hop_limit nul / trop bas sur certains liens.
        "hopLimit": 3,
    }
    if on_response is not None and want_ack:
        kwargs["onResponse"] = on_response
    return interface.sendData(payload, **kwargs)
