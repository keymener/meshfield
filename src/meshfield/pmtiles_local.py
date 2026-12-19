# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""PMTiles v3 local → MBTiles raster.

Pas de protocole réseau et pas de lecture en place : MapLibre Android du dépôt
n'a pas pmtiles://. Les deux clients convertissent à l'import. Le résultat a
une table ``tiles`` (schéma TMS) ; le fichier source n'est jamais présenté
comme un MBTiles.

Spec : PMTiles v3 (magic, Hilbert, annuaire varint). Compression interne gzip
ou aucune. Tuiles PNG, JPEG ou WebP, brutes ou gzip. MVT, AVIF, Brotli et Zstd
sont refusés.
"""

from __future__ import annotations

import gzip
import io
import sqlite3
import time
import zlib
from collections.abc import Iterator
from pathlib import Path

MAGIC = b"PMTiles"
HEADER_LEN = 127
MAX_TILES = 200_000
MAX_TILE_BYTES = 2_000_000
MAX_DIRECTORY_BYTES = 8_000_000
MAX_ARCHIVE_BYTES = 2 * 1024 * 1024 * 1024
MAX_ZOOM = 26

COMPRESSION_NONE = 1
COMPRESSION_GZIP = 2
TILE_MVT = 1
TILE_PNG = 2
TILE_JPEG = 3
TILE_WEBP = 4
TILE_AVIF = 5
_RASTER_TYPES = {TILE_PNG, TILE_JPEG, TILE_WEBP}
_REFUSED_TYPES = {TILE_MVT, TILE_AVIF, 6}


class LocalArchiveError(ValueError):
    """Refus visible : ``key`` pour l'UI, message technique facultatif pour les logs."""

    def __init__(self, key: str, message: str | None = None) -> None:
        self.key = key
        super().__init__(message or key)


def is_pmtiles(path: Path) -> bool:
    try:
        with Path(path).open("rb") as handle:
            return handle.read(len(MAGIC)) == MAGIC
    except OSError:
        return False


def build_raster_pmtiles(
    tiles: list[tuple[int, int, int, bytes]],
    *,
    tile_compression: int = COMPRESSION_NONE,
    tile_type: int = TILE_PNG,
    leaf: bool = False,
) -> bytes:
    """Archive de test (et seulement de test) : tuiles triées, annuaire gzip."""
    prepared: list[tuple[int, bytes, int]] = []
    for z, x, y, raw in tiles:
        blob = gzip.compress(raw, mtime=0) if tile_compression == COMPRESSION_GZIP else raw
        prepared.append((zxy_to_tileid(z, x, y), blob, z))
    prepared.sort(key=lambda item: item[0])
    blobs = bytearray()
    entries: list[tuple[int, int, int, int]] = []
    for tile_id, blob, _zoom in prepared:
        entries.append((tile_id, len(blobs), len(blob), 1))
        blobs += blob
    zooms = [item[2] for item in prepared] or [0]
    if leaf and entries:
        leaf_blob = _serialize_directory(entries)
        root_blob = _serialize_directory([(entries[0][0], 0, len(leaf_blob), 0)])
    else:
        leaf_blob = b""
        root_blob = _serialize_directory(entries)
    metadata = gzip.compress(b"{}", mtime=0)
    root_offset = HEADER_LEN
    metadata_offset = root_offset + len(root_blob)
    leaf_offset = metadata_offset + len(metadata)
    tile_offset = leaf_offset + len(leaf_blob)
    header = _pack_header(
        root_offset=root_offset,
        root_length=len(root_blob),
        metadata_offset=metadata_offset,
        metadata_length=len(metadata),
        leaf_offset=leaf_offset if leaf_blob else 0,
        leaf_length=len(leaf_blob),
        tile_offset=tile_offset,
        tile_length=len(blobs),
        addressed=len(entries),
        entry_count=len(entries),
        contents=len(entries),
        tile_compression=tile_compression,
        tile_type=tile_type,
        min_zoom=min(zooms),
        max_zoom=max(zooms),
    )
    return header + root_blob + metadata + leaf_blob + bytes(blobs)


def iter_raster_tiles(path: Path) -> Iterator[tuple[int, int, int, bytes]]:
    """Parcourt les tuiles image. Lève ``LocalArchiveError`` si le fichier est refusé."""
    source = Path(path)
    try:
        size = source.stat().st_size
    except OSError as exc:
        raise LocalArchiveError("map_import_refused") from exc
    if size < HEADER_LEN or size > MAX_ARCHIVE_BYTES:
        raise LocalArchiveError("map_import_refused")
    with source.open("rb") as handle:
        header = _read_header(handle.read(HEADER_LEN))
        yield from _walk(handle, header, header["root_offset"], header["root_length"], 0, [0])


def convert_pmtiles_to_mbtiles(source: Path, dest: Path) -> int:
    """Écrit un MBTiles TMS. Le PMTiles n'est pas copié tel quel."""
    destination = Path(dest)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".mbtiles.writing")
    if temporary.exists():
        temporary.unlink()
    count = 0
    min_zoom = 99
    max_zoom = 0
    connection = sqlite3.connect(temporary)
    try:
        connection.execute(
            "CREATE TABLE metadata (name TEXT PRIMARY KEY, value TEXT)"
        )
        connection.execute(
            """
            CREATE TABLE tiles (
                zoom_level INTEGER,
                tile_column INTEGER,
                tile_row INTEGER,
                tile_data BLOB,
                accessed_at REAL,
                PRIMARY KEY (zoom_level, tile_column, tile_row)
            )
            """
        )
        now = time.time()
        seen_format = "png"
        for zoom, x, y, data in iter_raster_tiles(source):
            row_y = (1 << zoom) - 1 - y
            connection.execute(
                """
                INSERT OR REPLACE INTO tiles
                    (zoom_level, tile_column, tile_row, tile_data, accessed_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (zoom, x, row_y, data, now),
            )
            count += 1
            min_zoom = min(min_zoom, zoom)
            max_zoom = max(max_zoom, zoom)
            if data.startswith(b"\xff\xd8"):
                seen_format = "jpg"
            elif len(data) >= 12 and data[8:12] == b"WEBP":
                seen_format = "webp"
        if count <= 0:
            raise LocalArchiveError("map_pmtiles_empty")
        header = _header_of(source)
        west = header["min_lon_e7"] / 10_000_000
        south = header["min_lat_e7"] / 10_000_000
        east = header["max_lon_e7"] / 10_000_000
        north = header["max_lat_e7"] / 10_000_000
        meta = {
            "name": "local",
            "format": seen_format,
            "scheme": "tms",
            "type": "baselayer",
            "tile_provider": "external",
            "minzoom": str(min_zoom),
            "maxzoom": str(max_zoom),
            "bounds": f"{west},{south},{east},{north}",
        }
        connection.executemany(
            "INSERT INTO metadata (name, value) VALUES (?, ?)",
            list(meta.items()),
        )
        connection.commit()
    except Exception:
        connection.close()
        temporary.unlink(missing_ok=True)
        raise
    connection.close()
    temporary.replace(destination)
    return count


def zxy_to_tileid(z: int, x: int, y: int) -> int:
    if z > 31:
        raise LocalArchiveError("map_pmtiles_unsupported")
    if x > (1 << z) - 1 or y > (1 << z) - 1 or x < 0 or y < 0:
        raise LocalArchiveError("map_import_refused")
    acc = ((1 << (z * 2)) - 1) // 3
    a = z - 1
    while a >= 0:
        s = 1 << a
        rx = s & x
        ry = s & y
        acc += ((3 * rx) ^ ry) << a
        x, y = _rotate(s, x, y, rx, ry)
        a -= 1
    return acc


def tileid_to_zxy(tile_id: int) -> tuple[int, int, int]:
    if tile_id < 0:
        raise LocalArchiveError("map_import_refused")
    z = ((3 * tile_id + 1).bit_length() - 1) // 2
    if z > MAX_ZOOM:
        raise LocalArchiveError("map_pmtiles_unsupported")
    acc = ((1 << (z * 2)) - 1) // 3
    pos = tile_id - acc
    x = 0
    y = 0
    s = 1
    n = 1 << z
    while s < n:
        rx = (pos // 2) & s
        ry = (pos ^ rx) & s
        x, y = _rotate(s, x, y, rx, ry)
        x += rx
        y += ry
        pos >>= 1
        s <<= 1
    return z, x, y


def _rotate(n: int, x: int, y: int, rx: int, ry: int) -> tuple[int, int]:
    if ry == 0:
        if rx != 0:
            x = n - 1 - x
            y = n - 1 - y
        x, y = y, x
    return x, y


def _read_header(buf: bytes) -> dict:
    if len(buf) < HEADER_LEN or buf[0:7] != MAGIC:
        raise LocalArchiveError("map_import_refused")
    if buf[7] != 3:
        raise LocalArchiveError("map_pmtiles_unsupported")

    def u64(pos: int) -> int:
        return int.from_bytes(buf[pos : pos + 8], "little")

    def i32(pos: int) -> int:
        return int.from_bytes(buf[pos : pos + 4], "little", signed=True)

    header = {
        "root_offset": u64(8),
        "root_length": u64(16),
        "metadata_offset": u64(24),
        "metadata_length": u64(32),
        "leaf_offset": u64(40),
        "leaf_length": u64(48),
        "tile_offset": u64(56),
        "tile_length": u64(64),
        "internal_compression": buf[97],
        "tile_compression": buf[98],
        "tile_type": buf[99],
        "min_lon_e7": i32(102),
        "min_lat_e7": i32(106),
        "max_lon_e7": i32(110),
        "max_lat_e7": i32(114),
    }
    if header["tile_type"] in _REFUSED_TYPES:
        raise LocalArchiveError("map_pmtiles_not_image")
    if header["tile_type"] not in _RASTER_TYPES and header["tile_type"] != 0:
        raise LocalArchiveError("map_pmtiles_not_image")
    if header["tile_compression"] not in {COMPRESSION_NONE, COMPRESSION_GZIP}:
        raise LocalArchiveError("map_pmtiles_unsupported")
    if header["internal_compression"] not in {COMPRESSION_NONE, COMPRESSION_GZIP}:
        raise LocalArchiveError("map_pmtiles_unsupported")
    return header


def _header_of(path: Path) -> dict:
    with Path(path).open("rb") as handle:
        return _read_header(handle.read(HEADER_LEN))


def _walk(handle, header: dict, offset: int, length: int, depth: int, produced: list[int]) -> Iterator[tuple[int, int, int, bytes]]:
    if depth > 4 or length <= 0 or offset < 0:
        raise LocalArchiveError("map_import_refused")
    raw = _read_at(handle, offset, length)
    if header["internal_compression"] == COMPRESSION_GZIP:
        raw = _gunzip(raw, MAX_DIRECTORY_BYTES)
    entries = _parse_directory(raw)
    for tile_id, entry_offset, entry_length, run_length in entries:
        if run_length == 0:
            yield from _walk(
                handle,
                header,
                header["leaf_offset"] + entry_offset,
                entry_length,
                depth + 1,
                produced,
            )
            continue
        if run_length < 0 or produced[0] + run_length > MAX_TILES:
            raise LocalArchiveError("map_pmtiles_unsupported")
        blob = _read_at(handle, header["tile_offset"] + entry_offset, entry_length)
        if header["tile_compression"] == COMPRESSION_GZIP:
            blob = _gunzip(blob, MAX_TILE_BYTES)
        if not _is_raster(blob):
            raise LocalArchiveError("map_pmtiles_not_image")
        for step in range(run_length):
            zoom, x, y = tileid_to_zxy(tile_id + step)
            yield zoom, x, y, blob
            produced[0] += 1


def _parse_directory(raw: bytes) -> list[tuple[int, int, int, int]]:
    cursor = io.BytesIO(raw)
    count = _read_varint(cursor)
    if count < 0 or count > MAX_TILES:
        raise LocalArchiveError("map_pmtiles_unsupported")
    entries: list[list[int]] = []
    last = 0
    for _ in range(count):
        last += _read_varint(cursor)
        entries.append([last, 0, 0, 0])
    for entry in entries:
        entry[3] = _read_varint(cursor)
    for entry in entries:
        entry[2] = _read_varint(cursor)
    for index, entry in enumerate(entries):
        value = _read_varint(cursor)
        if index > 0 and value == 0:
            previous = entries[index - 1]
            entry[1] = previous[1] + previous[2]
        else:
            entry[1] = value - 1
    return [(item[0], item[1], item[2], item[3]) for item in entries]


def _serialize_directory(entries: list[tuple[int, int, int, int]]) -> bytes:
    cursor = io.BytesIO()
    _write_varint(cursor, len(entries))
    last = 0
    for tile_id, _offset, _length, _run in entries:
        _write_varint(cursor, tile_id - last)
        last = tile_id
    for _tile_id, _offset, _length, run in entries:
        _write_varint(cursor, run)
    for _tile_id, _offset, length, _run in entries:
        _write_varint(cursor, length)
    for index, (_tile_id, offset, length, _run) in enumerate(entries):
        if index > 0 and offset == entries[index - 1][1] + entries[index - 1][2]:
            _write_varint(cursor, 0)
        else:
            _write_varint(cursor, offset + 1)
    return gzip.compress(cursor.getvalue(), mtime=0)


def _pack_header(
    *,
    root_offset: int,
    root_length: int,
    metadata_offset: int,
    metadata_length: int,
    leaf_offset: int,
    leaf_length: int,
    tile_offset: int,
    tile_length: int,
    addressed: int,
    entry_count: int,
    contents: int,
    tile_compression: int,
    tile_type: int,
    min_zoom: int,
    max_zoom: int,
) -> bytes:
    out = bytearray()
    out += MAGIC
    out += bytes([3])
    for value in (
        root_offset,
        root_length,
        metadata_offset,
        metadata_length,
        leaf_offset,
        leaf_length,
        tile_offset,
        tile_length,
        addressed,
        entry_count,
        contents,
    ):
        out += int(value).to_bytes(8, "little")
    out += bytes(
        [
            1,
            COMPRESSION_GZIP,
            tile_compression,
            tile_type,
            min_zoom,
            max_zoom,
        ]
    )
    for value in (0, 0, 10_000_000, 10_000_000):
        out += int(value).to_bytes(4, "little", signed=True)
    out += bytes([min_zoom])
    out += int(5_000_000).to_bytes(4, "little", signed=True)
    out += int(5_000_000).to_bytes(4, "little", signed=True)
    if len(out) != HEADER_LEN:
        raise LocalArchiveError("map_import_refused")
    return bytes(out)


def _read_at(handle, offset: int, length: int) -> bytes:
    if offset < 0 or length < 0 or length > MAX_ARCHIVE_BYTES:
        raise LocalArchiveError("map_import_refused")
    handle.seek(offset)
    blob = handle.read(length)
    if len(blob) != length:
        raise LocalArchiveError("map_import_refused")
    return blob


def _gunzip(data: bytes, limit: int) -> bytes:
    try:
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        out = decoder.decompress(data, limit)
        if decoder.unconsumed_tail or not decoder.eof:
            raise LocalArchiveError("map_pmtiles_unsupported")
    except LocalArchiveError:
        raise
    except (zlib.error, EOFError) as exc:
        raise LocalArchiveError("map_import_refused") from exc
    if len(out) > limit:
        raise LocalArchiveError("map_pmtiles_unsupported")
    return out


def _is_raster(data: bytes) -> bool:
    if len(data) < 8 or len(data) > MAX_TILE_BYTES:
        return False
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if data.startswith(b"\xff\xd8"):
        return True
    return len(data) >= 12 and data[0:4] == b"RIFF" and data[8:12] == b"WEBP"


def _read_varint(cursor: io.BytesIO) -> int:
    shift = 0
    result = 0
    for _ in range(10):
        raw = cursor.read(1)
        if raw == b"":
            raise LocalArchiveError("map_import_refused")
        byte = raw[0]
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result
        shift += 7
    raise LocalArchiveError("map_import_refused")


def _write_varint(cursor: io.BytesIO, value: int) -> None:
    if value < 0:
        raise LocalArchiveError("map_import_refused")
    while True:
        piece = value & 0x7F
        value >>= 7
        if value:
            cursor.write(bytes([piece | 0x80]))
        else:
            cursor.write(bytes([piece]))
            return
