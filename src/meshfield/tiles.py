# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cache MBTiles, téléchargement borné et serveur de tuiles sur 127.0.0.1."""

from __future__ import annotations

import math
import os
import shutil
import sqlite3
import struct
import threading
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable, Iterable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from meshfield.map_layers import MAX_PREFETCH_TILES
from meshfield.pmtiles_local import (
    LocalArchiveError,
    convert_pmtiles_to_mbtiles,
    is_pmtiles,
)
from urllib.parse import unquote, urlparse

MAX_PRELOAD_TILES = MAX_PREFETCH_TILES
DEFAULT_MAX_BYTES = 400 * 1024 * 1024
MIN_MAX_BYTES = 50 * 1024 * 1024
ABSOLUTE_MAX_BYTES = 2 * 1024 * 1024 * 1024
def _app_version() -> str:
    try:
        from meshfield import __version__

        return str(__version__)
    except Exception:
        return "0.0.0"


USER_AGENT = (
    f"MeshField/{_app_version()} "
    "(PC desktop; cache MBTiles local; +https://github.com/meshtastic)"
)
# Préchargement de zone : IGN seulement.
# EOx (tiles.maps.eox.at) : affichage live cadencé, pas de lot.
# Le FAQ public demande d'étaler les requêtes et réserve les packs hors ligne
# à la licence commerciale. https://cloudless.eox.at/documentation/faq
# OpenFreeMap (https://openfreemap.org/tos/ , 14 oct. 2026) autorise un
# téléchargement demandé par l'utilisateur : au plus 3 000 tuiles ou 50 Mo,
# 4 requêtes en parallèle, User-Agent de l'application. Le fond rue n'est pas
# une tuile image : c'est le style MapLibre liberty (vecteur, sprites, glyphes).
# Ce lot-ci écrit un MBTiles image et refuse le PBF. Pas de prefetch OpenFreeMap.
TILE_PROVIDER = "ign-plan"
# Terrarium (s3://elevation-tiles-prod) : la licence du registre AWS Open Data
# est docs/attribution.md. Elle exige le crédit, elle n'interdit pas la copie.
# joerd#223 : pas de quota. joerd#228 (27 oct. 2026) : l'attribution est complète.
# SRTM, ETOPO1, GMTED et 3DEP sont du domaine public US, crédit demandé.
# Le PNG d'altitude n'est pas affiché : il alimente le hillshade. Cadence 0,5 s.
BULK_OK_PROVIDERS = frozenset({"ign-plan", "ign-ortho", "terrarium"})
LIVE_OK_PROVIDERS = frozenset({"ign-plan", "ign-ortho", "eox-cloudless", "terrarium"})
OSM_BULK_HOST = "tile.openstreetmap.org"
EOX_PROVIDER = "eox-cloudless"
OPENFREEMAP_PROVIDER = "openfreemap"
OVERLAY_PROVIDER = "overlay-local"
TERRARIUM_PROVIDER = "terrarium"
TERRARIUM_URL = (
    "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
)


def format_bytes(nbytes: int | float) -> str:
    value = max(0, int(nbytes))
    if value < 1024:
        return f"{value} o"
    kb = value / 1024.0
    if kb < 1024:
        return f"{kb:.0f} Ko"
    mb = kb / 1024.0
    if mb < 1024:
        return f"{mb:.1f} Mo"
    return f"{mb / 1024.0:.2f} Go"


def clamp_max_bytes(nbytes: int | float) -> int:
    return int(max(MIN_MAX_BYTES, min(ABSOLUTE_MAX_BYTES, int(nbytes))))


def bulk_download_allowed(provider: str, tile_url: str = "") -> bool:
    """False pour EOx, OpenFreeMap et tile.openstreetmap.org : pas de lot image."""
    if OSM_BULK_HOST in (tile_url or ""):
        return False
    if provider == OPENFREEMAP_PROVIDER:
        return False
    return provider in BULK_OK_PROVIDERS


def live_download_allowed(provider: str, tile_url: str = "") -> bool:
    """Une tuile à la fois. EOx oui, OSM en masse non."""
    if OSM_BULK_HOST in (tile_url or ""):
        return False
    return provider in LIVE_OK_PROVIDERS


# Sources ouvertes seulement (règle 11). IGN Géoplateforme WMTS PM : XYZ (TILEROW=y Leaflet/MapLibre).
# OSM est listé pour être refusé en lot. Le rue OpenFreeMap n'est pas une tuile PNG.
TILE_PROVIDERS = {
    "openstreetmap": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    "ign-plan": (
        "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0"
        "&LAYER=GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2&STYLE=normal&FORMAT=image/png"
        "&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}"
    ),
    "ign-ortho": (
        "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0"
        "&LAYER=ORTHOIMAGERY.ORTHOPHOTOS&STYLE=normal&FORMAT=image/jpeg"
        "&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}"
    ),
    # WMTS GoogleMapsCompatible : {z}/{y}/{x} = TileMatrix/TileRow/TileCol, XYZ, sans flip TMS.
    # JPEG ou PNG selon le palier (lu en 2020).
    "eox-cloudless": (
        "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2020_3857/default/"
        "GoogleMapsCompatible/{z}/{y}/{x}.jpg"
    ),
    "terrarium": TERRARIUM_URL,
}
# Plus de flip TMS sur IGN : TILEROW/TILECOL = Y/X XYZ tels que donnés par la carte.
TILE_TMS_PROVIDERS: frozenset[str] = frozenset()
TILE_URL = TILE_PROVIDERS[TILE_PROVIDER]
TILE_ATTRIBUTION = {
    "openstreetmap": "© OpenStreetMap",
    "ign-plan": "© IGN · Licence Ouverte 2.0",
    "ign-ortho": "© IGN · Licence Ouverte 2.0",
    "eox-cloudless": "EOxCloudless · EOX · Copernicus Sentinel 2020",
}
ALLOWED_TILE_TYPES = frozenset({
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
    "application/x-protobuf",
})


def _validate_tile_bytes(data: bytes | None) -> bytes | None:
    """Refuse HTML / erreurs / tailles absurdes — ne pas contaminer le cache."""
    if not data or len(data) < 8 or len(data) > 2_000_000:
        return None
    if data[:1] == b"<" or data[:5].lower() == b"<html":
        return None
    if b"Access blocked" in data or b"tile usage policy" in data:
        return None
    if data.startswith(b"\x89PNG") or data.startswith(b"\xff\xd8"):
        return data
    if data.startswith(b"RIFF") and b"WEBP" in data[:16]:
        return data
    return None


# Glyphes 5x7. « é » porte l'accent sur les deux premières lignes.
_GLYPHS = {
    " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "a": ["00000", "00000", "01110", "00001", "01111", "10001", "01111"],
    "c": ["00000", "00000", "01110", "10000", "10000", "10001", "01110"],
    "e": ["00000", "00000", "01110", "10001", "11111", "10000", "01110"],
    "g": ["00000", "01111", "10001", "10001", "01111", "00001", "01110"],
    "h": ["10000", "10000", "11110", "10001", "10001", "10001", "10001"],
    "l": ["01100", "00100", "00100", "00100", "00100", "00100", "01110"],
    "n": ["00000", "00000", "11110", "10001", "10001", "10001", "10001"],
    "o": ["00000", "00000", "01110", "10001", "10001", "10001", "01110"],
    "r": ["00000", "00000", "10110", "11001", "10000", "10000", "10000"],
    "t": ["00100", "01110", "00100", "00100", "00100", "00100", "00011"],
    "é": ["00100", "00010", "01110", "10001", "11111", "10000", "01110"],
}


def lon_to_tile_x(lon: float, zoom: int) -> int:
    span = 2**zoom
    x = int((lon + 180.0) / 360.0 * span)
    return max(0, min(span - 1, x))


def lat_to_tile_y(lat: float, zoom: int) -> int:
    span = 2**zoom
    lat = max(min(lat, 85.05112878), -85.05112878)
    rad = math.radians(lat)
    y = int((1.0 - math.log(math.tan(rad) + 1.0 / math.cos(rad)) / math.pi) / 2.0 * span)
    return max(0, min(span - 1, y))


def xyz_to_tms_y(zoom: int, y: int) -> int:
    """MBTiles range les lignes à l'envers de la numérotation XYZ d'OSM."""
    return (2**zoom - 1) - y


def iter_tiles(
    south: float,
    west: float,
    north: float,
    east: float,
    zoom_min: int,
    zoom_max: int,
):
    if south > north:
        south, north = north, south
    zoom_min = max(0, min(19, zoom_min))
    zoom_max = max(0, min(19, zoom_max))
    if zoom_min > zoom_max:
        zoom_min, zoom_max = zoom_max, zoom_min
    for zoom in range(zoom_min, zoom_max + 1):
        y_min = lat_to_tile_y(north, zoom)
        y_max = lat_to_tile_y(south, zoom)
        if west <= east:
            x_ranges = [(lon_to_tile_x(west, zoom), lon_to_tile_x(east, zoom))]
        else:
            x_ranges = [
                (lon_to_tile_x(west, zoom), 2**zoom - 1),
                (0, lon_to_tile_x(east, zoom)),
            ]
        for y in range(y_min, y_max + 1):
            for x_min, x_max in x_ranges:
                for x in range(x_min, x_max + 1):
                    yield zoom, x, y


def count_tiles(
    south: float,
    west: float,
    north: float,
    east: float,
    zoom_min: int,
    zoom_max: int,
    cap: int | None = None,
) -> int:
    total = 0
    for _tile in iter_tiles(south, west, north, east, zoom_min, zoom_max):
        total += 1
        if cap is not None and total >= cap:
            return total
    return total


def describe_preload(count: int, cap: int = MAX_PRELOAD_TILES) -> str | None:
    """None si le téléchargement peut démarrer."""
    from meshfield.i18n import t

    if count > cap:
        return t("error_preload_too_many", cap=cap)
    if count == 0:
        return t("error_preload_no_tiles")
    return None


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def encode_png(pixels: list[list[tuple[int, int, int]]]) -> bytes:
    height = len(pixels)
    width = len(pixels[0]) if height else 0
    raw = bytearray()
    for row in pixels:
        raw.append(0)
        for red, green, blue in row:
            raw.extend((red, green, blue))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + _chunk(b"IEND", b"")
    )


def _blit(
    pixels: list[list[tuple[int, int, int]]],
    glyph: list[str],
    origin_x: int,
    origin_y: int,
    scale: int,
    color: tuple[int, int, int],
) -> None:
    height = len(pixels)
    width = len(pixels[0])
    for gy, row in enumerate(glyph):
        for gx, bit in enumerate(row):
            if bit != "1":
                continue
            for sy in range(scale):
                for sx in range(scale):
                    px = origin_x + gx * scale + sx
                    py = origin_y + gy * scale + sy
                    if 0 <= px < width and 0 <= py < height:
                        pixels[py][px] = color


def _draw_text(
    pixels: list[list[tuple[int, int, int]]],
    text: str,
    top: int,
    scale: int,
    color: tuple[int, int, int],
) -> None:
    advance = 6 * scale
    width = max(0, len(text) * advance - scale)
    x = (len(pixels[0]) - width) // 2
    for char in text:
        _blit(pixels, _GLYPHS.get(char, _GLYPHS[" "]), x, top, scale, color)
        x += advance


def placeholder_png(size: int = 256) -> bytes:
    """Tuile grise indiquant qu'aucune image n'est disponible hors ligne."""
    background = (214, 216, 214)
    pixels = [[background for _ in range(size)] for _ in range(size)]
    border = (168, 172, 168)
    for index in range(size):
        for thickness in range(3):
            pixels[thickness][index] = border
            pixels[size - 1 - thickness][index] = border
            pixels[index][thickness] = border
            pixels[index][size - 1 - thickness] = border
    ink = (55, 62, 58)
    scale = 3
    line = 7 * scale
    block = line * 2 + 10
    top = (size - block) // 2
    _draw_text(pixels, "Non", top, scale, ink)
    _draw_text(pixels, "téléchargée", top + line + 10, scale, ink)
    return encode_png(pixels)


def png_size(data: bytes) -> tuple[int, int]:
    if data[12:16] != b"IHDR":
        raise ValueError("PNG sans en-tête IHDR")
    return struct.unpack(">II", data[16:24])


def enforce_shared_lru(stores: Iterable[TileStore], max_bytes: int) -> int:
    """Évince la tuile la plus ancienne, tous fichiers confondus, jusqu'à somme <= max_bytes.

    Le plafond n'est pas clampé : un test peut passer un petit nombre d'octets.
    À accès égal, le fichier le plus tôt dans ``stores`` perd sa tuile.
    """
    ordered = [store for store in stores if store is not None]
    cap = max(0, int(max_bytes))
    freed = 0
    for _ in range(100_000):
        if sum(store.used_bytes() for store in ordered) <= cap:
            return freed
        best_key: tuple[float, int, int] | None = None
        best_store: TileStore | None = None
        best_row: tuple[float, int, int, int, int, int] | None = None
        for index, store in enumerate(ordered):
            row = store.peek_oldest()
            if row is None:
                continue
            key = (row[0], index, row[1])
            if best_key is None or key < best_key:
                best_key = key
                best_store = store
                best_row = row
        if best_store is None or best_row is None:
            return freed
        dropped = best_store.delete_at(best_row[2], best_row[3], best_row[4])
        if dropped <= 0:
            return freed
        freed += dropped
    return freed


class TileStore:
    """Fichier MBTiles. Les coordonnées publiques sont en XYZ."""

    def __init__(
        self,
        path: Path,
        opener=None,
        min_interval: float = 0.5,
        provider: str = TILE_PROVIDER,
        max_bytes: int = DEFAULT_MAX_BYTES,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if provider == OPENFREEMAP_PROVIDER:
            # Pas d'URL XYZ : le rue est un style vecteur, pas une tuile image.
            self.provider = OPENFREEMAP_PROVIDER
            self.tile_url = ""
        elif provider == OVERLAY_PROVIDER:
            # Fichier local déjà importé. Pas de téléchargement.
            self.provider = OVERLAY_PROVIDER
            self.tile_url = ""
        else:
            self.provider = provider if provider in TILE_PROVIDERS else TILE_PROVIDER
            self.tile_url = TILE_PROVIDERS[self.provider]
        self.max_bytes = clamp_max_bytes(max_bytes)
        self._opener = opener or urllib.request.urlopen
        self._min_interval = min_interval
        self._lock = threading.Lock()
        self._net_lock = threading.Lock()
        self._next_at = 0.0
        self._down_until = 0.0
        self._down_reason = ""
        self._row_mode: str | None = None  # "tms" | "xyz" | None (= essayer les deux)
        self._shared_stores: Callable[[], Iterable[TileStore]] | None = None
        self._shared_cap: Callable[[], int] | None = None
        self._ensure_schema()
        self._refresh_row_mode()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=30)
        con.execute("PRAGMA busy_timeout=5000")
        con.execute("PRAGMA journal_mode=DELETE")
        return con

    def is_external(self) -> bool:
        """Vrai si le fichier a été importé (PMTiles converti ou MBTiles déposé)."""
        try:
            return (self._meta_value("tile_provider") or "") == "external"
        except sqlite3.Error:
            return False

    def _meta_value(self, name: str) -> str | None:
        with self._lock:
            con = self._connect()
            try:
                row = con.execute(
                    "SELECT value FROM metadata WHERE name = ?",
                    (name,),
                ).fetchone()
            finally:
                con.close()
        if row is None or row[0] is None:
            return None
        return str(row[0]).strip()

    def _refresh_row_mode(self) -> None:
        """Lit metadata.scheme (tms|xyz). None → essai dual à la lecture."""
        raw = (self._meta_value("scheme") or "").lower()
        if raw in {"tms", "xyz"}:
            self._row_mode = raw
        else:
            self._row_mode = None

    def _row_candidates(self, zoom: int, y: int) -> list[int]:
        tms = xyz_to_tms_y(zoom, y)
        if self._row_mode == "xyz":
            order = [y, tms]
        elif self._row_mode == "tms":
            order = [tms, y]
        else:
            order = [tms, y]
        out: list[int] = []
        for row in order:
            if row not in out:
                out.append(row)
        return out

    def basemap_focus(self) -> dict | None:
        """Bounds / zooms pour recentrer la carte après import (metadata MBTiles)."""
        bounds_raw = self._meta_value("bounds")
        min_z = self._meta_value("minzoom")
        max_z = self._meta_value("maxzoom")
        info: dict = {"tile_count": self.tile_count()}
        if bounds_raw:
            parts = [p.strip() for p in bounds_raw.split(",")]
            if len(parts) == 4:
                try:
                    west, south, east, north = (float(p) for p in parts)
                    info["bounds"] = {
                        "west": west,
                        "south": south,
                        "east": east,
                        "north": north,
                    }
                except ValueError:
                    pass
        try:
            if min_z is not None:
                info["minzoom"] = int(float(min_z))
            if max_z is not None:
                info["maxzoom"] = int(float(max_z))
        except ValueError:
            pass
        return info if info.get("tile_count", 0) > 0 or "bounds" in info else None

    def _ensure_schema(self) -> None:
        with self._lock:
            con = self._connect()
            try:
                con.execute(
                    "CREATE TABLE IF NOT EXISTS metadata (name TEXT PRIMARY KEY, value TEXT)"
                )
                con.execute(
                    """
                    CREATE TABLE IF NOT EXISTS tiles (
                        zoom_level INTEGER,
                        tile_column INTEGER,
                        tile_row INTEGER,
                        tile_data BLOB,
                        accessed_at REAL,
                        PRIMARY KEY (zoom_level, tile_column, tile_row)
                    )
                    """
                )
                columns = {
                    row[1] for row in con.execute("PRAGMA table_info(tiles)").fetchall()
                }
                if "accessed_at" not in columns:
                    con.execute("ALTER TABLE tiles ADD COLUMN accessed_at REAL")
                stored = con.execute(
                    "SELECT value FROM metadata WHERE name = 'tile_provider'"
                ).fetchone()
                provider = stored[0] if stored else None
                # Ne pas forcer scheme=tms sur un MBTiles importé (souvent XYZ).
                if provider != "external":
                    con.execute(
                        "INSERT OR IGNORE INTO metadata (name, value) VALUES ('format', 'png')"
                    )
                    con.execute(
                        "INSERT OR IGNORE INTO metadata (name, value) VALUES ('scheme', 'tms')"
                    )
                if provider != "external" and provider != self.provider:
                    con.execute("DELETE FROM tiles")
                    con.execute(
                        """
                        INSERT INTO metadata (name, value) VALUES ('tile_provider', ?)
                        ON CONFLICT(name) DO UPDATE SET value = excluded.value
                        """,
                        (self.provider,),
                    )
                con.commit()
            finally:
                con.close()

    def get_tile(self, zoom: int, x: int, y: int) -> bytes | None:
        if not _valid_index(zoom, x, y):
            return None
        now = time.time()
        found = None
        used_row: int | None = None
        with self._lock:
            con = self._connect()
            try:
                for row_y in self._row_candidates(zoom, y):
                    found = con.execute(
                        """
                        SELECT tile_data FROM tiles
                        WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?
                        """,
                        (zoom, x, row_y),
                    ).fetchone()
                    if found is not None:
                        used_row = row_y
                        con.execute(
                            """
                            UPDATE tiles SET accessed_at = ?
                            WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?
                            """,
                            (now, zoom, x, row_y),
                        )
                        con.commit()
                        break
            finally:
                con.close()
        if found is None or used_row is None:
            return None
        # Mémoriser le schéma qui a marché (import XYZ vs TMS).
        tms = xyz_to_tms_y(zoom, y)
        if self._row_mode is None:
            self._row_mode = "tms" if used_row == tms else "xyz"
        return bytes(found[0])

    def put_tile(self, zoom: int, x: int, y: int, data: bytes) -> None:
        if not _valid_index(zoom, x, y) or not data:
            return
        row_y = xyz_to_tms_y(zoom, y)
        now = time.time()
        with self._lock:
            con = self._connect()
            try:
                con.execute(
                    """
                    INSERT OR REPLACE INTO tiles
                        (zoom_level, tile_column, tile_row, tile_data, accessed_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (zoom, x, row_y, data, now),
                )
                con.commit()
            finally:
                con.close()
        self.enforce_lru()
        self._enforce_shared()

    def bind_shared_budget(
        self,
        stores_fn: Callable[[], Iterable[TileStore]],
        cap_fn: Callable[[], int],
    ) -> None:
        """Le plafond affiché borne la somme des fichiers, pas chacun."""
        self._shared_stores = stores_fn
        self._shared_cap = cap_fn

    def set_max_bytes(self, nbytes: int) -> None:
        self.max_bytes = clamp_max_bytes(nbytes)
        self.enforce_lru()

    def used_bytes(self) -> int:
        with self._lock:
            con = self._connect()
            try:
                row = con.execute(
                    "SELECT COALESCE(SUM(LENGTH(tile_data)), 0) FROM tiles"
                ).fetchone()
            finally:
                con.close()
        return int(row[0] if row else 0)

    def tile_count(self) -> int:
        with self._lock:
            con = self._connect()
            try:
                row = con.execute("SELECT COUNT(*) FROM tiles").fetchone()
            finally:
                con.close()
        return int(row[0] if row else 0)

    def clear(self) -> int:
        """Vide le cache. Retourne les octets libérés."""
        before = self.used_bytes()
        with self._lock:
            con = self._connect()
            try:
                con.execute("DELETE FROM tiles")
                con.commit()
                con.execute("VACUUM")
            finally:
                con.close()
        return max(0, before - self.used_bytes())

    def enforce_lru(self) -> int:
        """Évince les tuiles les moins récemment utilisées si used > max. Retourne octets libérés."""
        freed = 0
        with self._lock:
            con = self._connect()
            try:
                while True:
                    row = con.execute(
                        "SELECT COALESCE(SUM(LENGTH(tile_data)), 0) FROM tiles"
                    ).fetchone()
                    used = int(row[0] if row else 0)
                    if used <= self.max_bytes:
                        break
                    victim = con.execute(
                        """
                        SELECT zoom_level, tile_column, tile_row, LENGTH(tile_data)
                        FROM tiles
                        ORDER BY COALESCE(accessed_at, 0) ASC, rowid ASC
                        LIMIT 1
                        """
                    ).fetchone()
                    if victim is None:
                        break
                    con.execute(
                        """
                        DELETE FROM tiles
                        WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?
                        """,
                        (victim[0], victim[1], victim[2]),
                    )
                    freed += int(victim[3] or 0)
                if freed:
                    con.commit()
            finally:
                con.close()
        return freed

    def peek_oldest(self) -> tuple[float, int, int, int, int, int] | None:
        """(accessed_at, rowid, zoom, colonne, ligne TMS, octets) de la tuile la plus ancienne."""
        with self._lock:
            con = self._connect()
            try:
                row = con.execute(
                    """
                    SELECT COALESCE(accessed_at, 0), rowid, zoom_level, tile_column, tile_row,
                           LENGTH(tile_data)
                    FROM tiles
                    ORDER BY COALESCE(accessed_at, 0) ASC, rowid ASC
                    LIMIT 1
                    """
                ).fetchone()
            finally:
                con.close()
        if row is None:
            return None
        return (
            float(row[0]),
            int(row[1]),
            int(row[2]),
            int(row[3]),
            int(row[4]),
            int(row[5] or 0),
        )

    def delete_at(self, zoom: int, column: int, row: int) -> int:
        """Supprime une tuile. Retourne les octets de payload libérés."""
        with self._lock:
            con = self._connect()
            try:
                found = con.execute(
                    """
                    SELECT LENGTH(tile_data) FROM tiles
                    WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?
                    """,
                    (zoom, column, row),
                ).fetchone()
                con.execute(
                    """
                    DELETE FROM tiles
                    WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?
                    """,
                    (zoom, column, row),
                )
                con.commit()
            finally:
                con.close()
        if found is None:
            return 0
        return int(found[0] or 0)

    def _enforce_shared(self) -> int:
        stores_fn = self._shared_stores
        cap_fn = self._shared_cap
        if stores_fn is None or cap_fn is None:
            return 0
        return enforce_shared_lru(stores_fn(), int(cap_fn()))

    def network_block_reason(self) -> str | None:
        if time.monotonic() < self._down_until:
            return self._down_reason or "internet"
        return None

    def fetch_and_store(self, zoom: int, x: int, y: int, paced: bool = True) -> bytes | None:
        cached = self.get_tile(zoom, x, y)
        if cached is not None:
            return cached
        if not _valid_index(zoom, x, y):
            return None
        if time.monotonic() < self._down_until:
            return None
        try:
            if paced:
                with self._net_lock:
                    if time.monotonic() < self._down_until:
                        return None
                    self._pace()
                    data = self._download(zoom, x, y)
            else:
                data = self._download(zoom, x, y)
        except _RateLimit:
            self._down_until = time.monotonic() + 30
            self._down_reason = "limite"
            return None
        except _Offline:
            self._down_until = time.monotonic() + 20
            self._down_reason = "internet"
            return None
        if data:
            self.put_tile(zoom, x, y, data)
        return data

    def _pace(self) -> None:
        wait = self._next_at - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._next_at = time.monotonic() + self._min_interval

    def _download(self, zoom: int, x: int, y: int) -> bytes | None:
        if not live_download_allowed(self.provider, self.tile_url):
            # Pas de fetch vers tile.openstreetmap.org. EOx : une tuile live, pas un lot.
            return None
        # IGN WMTS PM : pas de flip — TILEROW = y XYZ (identique Leaflet / MapLibre).
        row = xyz_to_tms_y(zoom, y) if self.provider in TILE_TMS_PROVIDERS else y
        url = self.tile_url.format(z=zoom, x=x, y=row)
        request = urllib.request.Request(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "image/png,image/jpeg,image/webp,*/*"},
        )
        try:
            with self._opener(request, timeout=4) as response:
                status = getattr(response, "status", 200) or 200
                if status != 200:
                    if status in (429, 503):
                        raise _RateLimit()
                    # 403/4xx/5xx : ne jamais écrire au cache.
                    return None
                headers = getattr(response, "headers", None)
                raw_ctype = ""
                if headers is not None:
                    raw_ctype = headers.get("Content-Type") or headers.get("content-type") or ""
                ctype = str(raw_ctype).split(";")[0].strip().lower()
                if ctype and ctype not in ALLOWED_TILE_TYPES:
                    return None
                data = response.read(2_000_001)
        except _RateLimit:
            raise
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 503):
                raise _RateLimit() from exc
            return None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise _Offline() from exc
        return _validate_tile_bytes(data)

    def replace_with(self, source: Path) -> None:
        source = Path(source)
        if not source.is_file():
            raise LocalArchiveError("map_import_file_not_found", "Fichier introuvable.")
        if is_pmtiles(source):
            temporary = self.path.with_suffix(".mbtiles.importing")
            try:
                convert_pmtiles_to_mbtiles(source, temporary)
            except LocalArchiveError:
                temporary.unlink(missing_ok=True)
                raise
            with self._lock:
                for extra in (
                    Path(str(self.path) + "-wal"),
                    Path(str(self.path) + "-shm"),
                ):
                    extra.unlink(missing_ok=True)
                os.replace(temporary, self.path)
            self._row_mode = None
            self._refresh_row_mode()
            return
        _validate_mbtiles(source)
        try:
            source_con = sqlite3.connect(source)
            try:
                source_con.execute("PRAGMA wal_checkpoint(FULL)")
            finally:
                source_con.close()
        except sqlite3.Error:
            pass
        temporary = self.path.with_suffix(".mbtiles.importing")
        shutil.copyfile(source, temporary)
        with self._lock:
            for extra in (
                Path(str(self.path) + "-wal"),
                Path(str(self.path) + "-shm"),
            ):
                extra.unlink(missing_ok=True)
            os.replace(temporary, self.path)
            con = self._connect()
            try:
                con.execute(
                    "CREATE TABLE IF NOT EXISTS metadata (name TEXT PRIMARY KEY, value TEXT)"
                )
                columns = {
                    row[1] for row in con.execute("PRAGMA table_info(tiles)").fetchall()
                }
                if "accessed_at" not in columns:
                    con.execute("ALTER TABLE tiles ADD COLUMN accessed_at REAL")
                # Ne pas écraser scheme/bounds du fichier importé — juste marquer externe
                # pour éviter qu'_ensure_schema ne vide les tuiles.
                con.execute(
                    """
                    INSERT INTO metadata (name, value) VALUES ('tile_provider', 'external')
                    ON CONFLICT(name) DO UPDATE SET value = excluded.value
                    """
                )
                # Si scheme absent, laisser None → get_tile essaie TMS puis XYZ.
                count = con.execute("SELECT COUNT(*) FROM tiles").fetchone()
                if not count or int(count[0]) <= 0:
                    raise LocalArchiveError("map_mbtiles_empty", "Ce MBTiles ne contient aucune tuile.")
                con.commit()
            finally:
                con.close()
        self._row_mode = None
        self._refresh_row_mode()


def _valid_index(zoom: int, x: int, y: int) -> bool:
    if zoom < 0 or zoom > 22:
        return False
    span = 2**zoom
    return 0 <= x < span and 0 <= y < span


def _validate_mbtiles(path: Path) -> None:
    try:
        con = sqlite3.connect(path)
    except sqlite3.Error as exc:
        raise LocalArchiveError("map_mbtiles_invalid", "Ce fichier n'est pas une base MBTiles (table tiles absente).") from exc
    try:
        try:
            found = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tiles'"
            ).fetchone()
        except sqlite3.Error as exc:
            raise LocalArchiveError("map_mbtiles_invalid", "Ce fichier n'est pas une base MBTiles (table tiles absente).") from exc
        if found is None:
            raise LocalArchiveError("map_mbtiles_invalid", "Ce fichier n'est pas une base MBTiles (table tiles absente).")
        columns = [row[1] for row in con.execute("PRAGMA table_info(tiles)")]
        for needed in ("zoom_level", "tile_column", "tile_row", "tile_data"):
            if needed not in columns:
                raise LocalArchiveError("map_mbtiles_schema", "La table tiles ne suit pas le format MBTiles.")
    finally:
        con.close()


class _Offline(Exception):
    pass


class _RateLimit(Exception):
    pass


def download_tiles(store: TileStore, coords, cancel: threading.Event, on_progress) -> tuple[bool, str]:
    from meshfield.i18n import t

    if not bulk_download_allowed(store.provider, store.tile_url):
        if store.provider in {EOX_PROVIDER, OPENFREEMAP_PROVIDER}:
            return False, "map_cache_live"
        return False, t("error_preload_refused")
    coords = list(coords)
    total = len(coords)
    downloaded = 0
    cached = 0
    failed = 0
    if total == 0:
        return True, t("error_preload_no_tiles")
    for index, (zoom, x, y) in enumerate(coords, start=1):
        if cancel.is_set():
            on_progress(index - 1, total)
            return False, t("error_preload_cancelled")
        if store.get_tile(zoom, x, y) is not None:
            cached += 1
        else:
            data = store.fetch_and_store(zoom, x, y)
            if data is None:
                failed += 1
                reason = store.network_block_reason()
                on_progress(index, total)
                if reason == "limite":
                    return False, t("error_preload_rate_limit")
                if reason == "internet":
                    return False, t("error_preload_offline")
            else:
                downloaded += 1
        on_progress(index, total)
    return True, t(
        "preload_complete",
        downloaded=downloaded,
        cached=cached,
        failed=failed,
    )


class _TileHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self) -> None:
        try:
            self._dispatch()
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return

    def _dispatch(self) -> None:
        path = unquote(urlparse(self.path).path)
        server: LocalTileServer = self.server.context  # type: ignore[attr-defined]
        if path in ("/", "/map.html"):
            html = server.map_html().encode("utf-8")
            self._send(200, "text/html; charset=utf-8", html, cache=False)
            return
        if path == "/missing.png":
            self._send(200, "image/png", server.placeholder, cache=False)
            return
        if path.startswith("/maplibre/"):
            self._send_asset(server, path[len("/maplibre/") :])
            return
        parts = path.strip("/").split("/")
        if parts and parts[0] == "overlay":
            self._send_overlay(server, parts)
            return
        if (
            len(parts) == 5
            and parts[0] == "v2"
            and parts[1] == "hill"
            and parts[4].endswith(".png")
        ):
            self._send_dem(server, parts)
            return
        if parts and parts[0] == "v2":
            parts = parts[1:]
        if len(parts) == 4 and parts[0] in ("plan", "sat", "eox"):
            parts = parts[1:]
        if len(parts) == 3 and parts[2].endswith(".png"):
            try:
                zoom = int(parts[0])
                x = int(parts[1])
                y = int(parts[2][: -len(".png")])
            except ValueError:
                self._send(404, "text/plain", b"", cache=False)
                return
            self._send_tile(server, zoom, x, y)
            return
        self._send(404, "text/plain", b"", cache=False)

    def _send_asset(self, server: LocalTileServer, relative: str) -> None:
        root = server.maplibre_dir.resolve()
        target = (root / relative).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            self._send(404, "text/plain", b"", cache=False)
            return
        if not target.is_file():
            self._send(404, "text/plain", b"", cache=False)
            return
        kind = {
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".png": "image/png",
            ".txt": "text/plain; charset=utf-8",
        }.get(target.suffix.lower(), "application/octet-stream")
        # Assets locaux de l'app : jamais mis en cache (itération UI sans rebuild).
        self._send(200, kind, target.read_bytes(), cache=False)

    def _send_overlay(self, server: LocalTileServer, parts: list[str]) -> None:
        """Tuile d'une surcouche déjà ouverte. Même serveur, pas de réseau."""
        if len(parts) != 5 or not parts[4].endswith(".png"):
            self._send(404, "text/plain", b"", cache=False)
            return
        overlay_id = parts[1]
        if not overlay_id.isalnum() or not overlay_id.isascii() or overlay_id.lower() != overlay_id:
            self._send(404, "text/plain", b"", cache=False)
            return
        try:
            zoom = int(parts[2])
            x = int(parts[3])
            y = int(parts[4][: -len(".png")])
        except ValueError:
            self._send(404, "text/plain", b"", cache=False)
            return
        store = server.overlay_stores.get(overlay_id)
        if store is None:
            self._send(404, "text/plain", b"", cache=False)
            return
        data = store.get_tile(zoom, x, y)
        if data is None:
            self._send(404, "text/plain", b"", cache=False)
            return
        kind = "image/jpeg" if data.startswith(b"\xff\xd8") else "image/png"
        self._send(200, kind, data, cache=True)

    def _send_dem(self, server: LocalTileServer, parts: list[str]) -> None:
        """PNG d'altitude Terrarium. Le style le décode en hillshade, pas en image."""
        try:
            zoom = int(parts[2])
            x = int(parts[3])
            y = int(parts[4][: -len(".png")])
        except ValueError:
            self._send(404, "text/plain", b"", cache=False)
            return
        store = server.dem_store
        if store is None:
            self._send(404, "text/plain", b"", cache=False)
            return
        data = store.get_tile(zoom, x, y)
        if data is None and server.allow_network:
            data = store.fetch_and_store(zoom, x, y, paced=True)
        if data is None:
            self._send(404, "text/plain", b"", cache=False)
            return
        self._send(200, "image/png", data, cache=True)

    def _send_tile(self, server: LocalTileServer, zoom: int, x: int, y: int) -> None:
        data = server.store.get_tile(zoom, x, y)
        if data is None and server.allow_network and not server.store.is_external():
            # IGN : le live historique n'attend pas. EOx : une tuile à la fois (0,5 s).
            paced = server.store.provider in {EOX_PROVIDER, TERRARIUM_PROVIDER}
            data = server.store.fetch_and_store(zoom, x, y, paced=paced)
        if data is None:
            self._send(404, "text/plain", b"", cache=False)
            return
        kind = "image/jpeg" if data.startswith(b"\xff\xd8") else "image/png"
        self._send(200, kind, data, cache=True)

    def _send(self, status: int, content_type: str, body: bytes, cache: bool) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header(
            "Cache-Control",
            "public, max-age=604800" if cache else "no-store",
        )
        self.end_headers()
        self.wfile.write(body)


class LocalTileServer:
    """Sert la carte et les tuiles uniquement sur la machine locale."""

    def __init__(
        self,
        store: TileStore,
        assets: Path,
        placeholder: bytes,
        allow_network: bool = True,
    ) -> None:
        self.store = store
        self.overlay_stores: dict[str, TileStore] = {}
        self.dem_store: TileStore | None = None
        self.assets = Path(assets)
        self.maplibre_dir = self.assets / "maplibre"
        self.placeholder = placeholder
        self.allow_network = allow_network
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _TileHandler)
        self.httpd.context = self  # type: ignore[attr-defined]
        self.port = self.httpd.server_address[1]
        self._started = threading.Event()
        self._thread = threading.Thread(
            target=self._serve,
            name="tuiles-locales",
            daemon=True,
        )
        self._thread.start()

    def _serve(self) -> None:
        self._started.set()
        self.httpd.serve_forever(poll_interval=0.2)

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def map_url(self) -> str:
        return f"{self.origin}/map.html"

    def map_html(self) -> str:
        import json as _json

        from meshfield.i18n import catalog_dict

        template = (self.assets / "map.html").read_text(encoding="utf-8")
        catalog_json = _json.dumps(catalog_dict(), ensure_ascii=True)
        return template.replace("__TILE_ORIGIN__", self.origin).replace(
            "__I18N_CATALOG__", catalog_json
        )

    def close(self) -> None:
        self._started.wait(timeout=2)
        self.httpd.shutdown()
        self.httpd.server_close()
        self._thread.join(timeout=2)
