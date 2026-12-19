// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.RandomAccessFile
import java.util.zip.GZIPInputStream

/**
 * Lecteur PMTiles v3 raster, aligné sur `pmtiles_local.py`.
 * Pas de protocole : l'import convertit en MBTiles. Pas de source réseau.
 */
internal object PmTiles {
    const val HEADER_LEN = 127
    private const val MAX_TILES = 200_000
    private const val MAX_TILE_BYTES = 2_000_000
    private const val MAX_DIRECTORY_BYTES = 8_000_000
    private const val MAX_ARCHIVE_BYTES = 2L * 1024 * 1024 * 1024
    private const val MAX_ZOOM = 26
    private const val COMPRESSION_NONE = 1
    private const val COMPRESSION_GZIP = 2
    private val RASTER_TYPES = setOf(2, 3, 4)
    private val REFUSED_TYPES = setOf(1, 5, 6)

    class Failure(val key: String) : Exception(key)

    class RasterTile(val z: Int, val x: Int, val y: Int, val data: ByteArray)

    class Header(
        val leafOffset: Long,
        val tileOffset: Long,
        val internalCompression: Int,
        val tileCompression: Int,
        val minLonE7: Int,
        val minLatE7: Int,
        val maxLonE7: Int,
        val maxLatE7: Int,
        val rootOffset: Long,
        val rootLength: Long,
    )

    fun looksLike(file: File): Boolean {
        if (!file.isFile || file.length() < 7L) return false
        return try {
            RandomAccessFile(file, "r").use { raf ->
                val magic = ByteArray(7)
                raf.readFully(magic)
                magic.decodeToString() == "PMTiles"
            }
        } catch (_: Exception) {
            false
        }
    }

    fun read(file: File): List<RasterTile> {
        val tiles = ArrayList<RasterTile>()
        forEach(file) { z, x, y, data -> tiles.add(RasterTile(z, x, y, data)) }
        if (tiles.isEmpty()) throw Failure("map_pmtiles_empty")
        return tiles
    }

    fun header(file: File): Header = RandomAccessFile(file, "r").use { readHeader(it) }

    fun forEach(file: File, accept: (Int, Int, Int, ByteArray) -> Unit) {
        if (!file.isFile || file.length() < HEADER_LEN || file.length() > MAX_ARCHIVE_BYTES) {
            throw Failure("map_import_refused")
        }
        RandomAccessFile(file, "r").use { raf ->
            val parsed = readHeader(raf)
            val produced = intArrayOf(0)
            walk(raf, parsed, parsed.rootOffset, parsed.rootLength, 0, produced, accept)
            if (produced[0] == 0) throw Failure("map_pmtiles_empty")
        }
    }

    private fun readHeader(raf: RandomAccessFile): Header {
        if (raf.length() < HEADER_LEN) throw Failure("map_import_refused")
        raf.seek(0)
        val buf = ByteArray(HEADER_LEN)
        raf.readFully(buf)
        if (buf.decodeToString(0, 7) != "PMTiles") throw Failure("map_import_refused")
        if (buf[7].toInt() != 3) throw Failure("map_pmtiles_unsupported")
        val tileType = buf[99].toInt() and 0xFF
        val tileCompression = buf[98].toInt() and 0xFF
        val internal = buf[97].toInt() and 0xFF
        if (tileType in REFUSED_TYPES || (tileType !in RASTER_TYPES && tileType != 0)) {
            throw Failure("map_pmtiles_not_image")
        }
        if (tileCompression != COMPRESSION_NONE && tileCompression != COMPRESSION_GZIP) {
            throw Failure("map_pmtiles_unsupported")
        }
        if (internal != COMPRESSION_NONE && internal != COMPRESSION_GZIP) {
            throw Failure("map_pmtiles_unsupported")
        }
        return Header(
            leafOffset = u64(buf, 40),
            tileOffset = u64(buf, 56),
            internalCompression = internal,
            tileCompression = tileCompression,
            minLonE7 = i32(buf, 102),
            minLatE7 = i32(buf, 106),
            maxLonE7 = i32(buf, 110),
            maxLatE7 = i32(buf, 114),
            rootOffset = u64(buf, 8),
            rootLength = u64(buf, 16),
        )
    }

    private fun walk(
        raf: RandomAccessFile,
        header: Header,
        offset: Long,
        length: Long,
        depth: Int,
        produced: IntArray,
        accept: (Int, Int, Int, ByteArray) -> Unit,
    ) {
        if (depth > 4 || length <= 0L || offset < 0L) throw Failure("map_import_refused")
        var raw = readAt(raf, offset, length)
        if (header.internalCompression == COMPRESSION_GZIP) {
            raw = gunzip(raw, MAX_DIRECTORY_BYTES)
        }
        for (entry in parseDirectory(raw)) {
            if (entry.runLength == 0L) {
                walk(
                    raf,
                    header,
                    header.leafOffset + entry.offset,
                    entry.length,
                    depth + 1,
                    produced,
                    accept,
                )
                continue
            }
            if (entry.runLength < 0L || produced[0] + entry.runLength > MAX_TILES) {
                throw Failure("map_pmtiles_unsupported")
            }
            var blob = readAt(raf, header.tileOffset + entry.offset, entry.length)
            if (header.tileCompression == COMPRESSION_GZIP) {
                blob = gunzip(blob, MAX_TILE_BYTES)
            }
            if (!isRaster(blob)) throw Failure("map_pmtiles_not_image")
            var step = 0L
            while (step < entry.runLength) {
                val zxy = tileIdToZxy(entry.tileId + step)
                accept(zxy[0], zxy[1], zxy[2], blob)
                produced[0] += 1
                step += 1
            }
        }
    }

    private class Entry(val tileId: Long, val offset: Long, val length: Long, val runLength: Long)

    private fun parseDirectory(raw: ByteArray): List<Entry> {
        val cursor = Cursor(raw)
        val count = cursor.varint()
        if (count < 0L || count > MAX_TILES) throw Failure("map_pmtiles_unsupported")
        val ids = LongArray(count.toInt())
        var last = 0L
        for (index in ids.indices) {
            last += cursor.varint()
            ids[index] = last
        }
        val runs = LongArray(ids.size) { cursor.varint() }
        val lengths = LongArray(ids.size) { cursor.varint() }
        val offsets = LongArray(ids.size)
        for (index in ids.indices) {
            val value = cursor.varint()
            offsets[index] = if (index > 0 && value == 0L) {
                offsets[index - 1] + lengths[index - 1]
            } else {
                value - 1
            }
        }
        return List(ids.size) { index ->
            Entry(ids[index], offsets[index], lengths[index], runs[index])
        }
    }

    internal fun tileIdToZxy(tileId: Long): IntArray {
        if (tileId < 0L) throw Failure("map_import_refused")
        val z = (bitLength(3L * tileId + 1L) - 1) / 2
        if (z > MAX_ZOOM) throw Failure("map_pmtiles_unsupported")
        val acc = ((1L shl (z * 2)) - 1L) / 3L
        var pos = tileId - acc
        var x = 0L
        var y = 0L
        var s = 1L
        val n = 1L shl z
        while (s < n) {
            val rx = (pos / 2L) and s
            val ry = (pos xor rx) and s
            val rotated = rotate(s, x, y, rx, ry)
            x = rotated[0] + rx
            y = rotated[1] + ry
            pos = pos ushr 1
            s = s shl 1
        }
        return intArrayOf(z, x.toInt(), y.toInt())
    }

    private fun rotate(n: Long, x: Long, y: Long, rx: Long, ry: Long): LongArray {
        var cx = x
        var cy = y
        if (ry == 0L) {
            if (rx != 0L) {
                cx = n - 1L - cx
                cy = n - 1L - cy
            }
            val swap = cx
            cx = cy
            cy = swap
        }
        return longArrayOf(cx, cy)
    }

    private fun bitLength(value: Long): Int {
        if (value <= 0L) return 0
        return 64 - java.lang.Long.numberOfLeadingZeros(value)
    }

    private fun readAt(raf: RandomAccessFile, offset: Long, length: Long): ByteArray {
        if (offset < 0L || length < 0L || length > MAX_ARCHIVE_BYTES) {
            throw Failure("map_import_refused")
        }
        raf.seek(offset)
        val blob = ByteArray(length.toInt())
        raf.readFully(blob)
        return blob
    }

    private fun gunzip(data: ByteArray, limit: Int): ByteArray {
        try {
            GZIPInputStream(ByteArrayInputStream(data)).use { input ->
                val out = ByteArrayOutputStream()
                val buf = ByteArray(8192)
                var total = 0
                while (true) {
                    val n = input.read(buf)
                    if (n < 0) break
                    total += n
                    if (total > limit) throw Failure("map_pmtiles_unsupported")
                    out.write(buf, 0, n)
                }
                return out.toByteArray()
            }
        } catch (exc: Failure) {
            throw exc
        } catch (_: Exception) {
            throw Failure("map_import_refused")
        }
    }

    private fun isRaster(data: ByteArray): Boolean {
        if (data.size < 8 || data.size > MAX_TILE_BYTES) return false
        if (data.size >= 8 &&
            data[0] == 0x89.toByte() && data[1] == 0x50.toByte() &&
            data[2] == 0x4E.toByte() && data[3] == 0x47.toByte()
        ) {
            return true
        }
        if (data[0] == 0xFF.toByte() && data[1] == 0xD8.toByte()) return true
        return data.size >= 12 &&
            data[0] == 'R'.code.toByte() && data[1] == 'I'.code.toByte() &&
            data[2] == 'F'.code.toByte() && data[3] == 'F'.code.toByte() &&
            data[8] == 'W'.code.toByte() && data[9] == 'E'.code.toByte() &&
            data[10] == 'B'.code.toByte() && data[11] == 'P'.code.toByte()
    }

    private fun u64(buf: ByteArray, pos: Int): Long {
        var value = 0L
        for (index in 0 until 8) {
            value = value or ((buf[pos + index].toLong() and 0xFF) shl (8 * index))
        }
        return value
    }

    private fun i32(buf: ByteArray, pos: Int): Int {
        val unsigned = (buf[pos].toInt() and 0xFF) or
            ((buf[pos + 1].toInt() and 0xFF) shl 8) or
            ((buf[pos + 2].toInt() and 0xFF) shl 16) or
            ((buf[pos + 3].toInt() and 0xFF) shl 24)
        return unsigned
    }

    private class Cursor(val data: ByteArray) {
        var index = 0

        fun varint(): Long {
            var shift = 0
            var result = 0L
            repeat(10) {
                if (index >= data.size) throw Failure("map_import_refused")
                val byte = data[index++].toInt() and 0xFF
                result = result or ((byte and 0x7F).toLong() shl shift)
                if (byte and 0x80 == 0) return result
                shift += 7
            }
            throw Failure("map_import_refused")
        }
    }
}
