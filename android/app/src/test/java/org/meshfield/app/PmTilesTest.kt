// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PmTilesTest {
    @Test
    fun fixtureConvertsToRasterTiles() {
        val tiles = PmTiles.read(fixture("raster.pmtiles")).sortedBy { it.z * 10 + it.x + it.y }
        assertEquals(3, tiles.size)
        assertEquals(0, tiles[0].z)
        assertEquals(0, tiles[0].x)
        assertEquals(0, tiles[0].y)
        assertTrue(tiles[0].data.contentEquals(png("A")))
        assertTrue(tiles[1].data.contentEquals(png("B")))
        assertEquals(1, tiles[1].z)
        assertEquals(0, tiles[1].y)
        assertEquals(1, TileCacheMath.xyzToTmsY(1, 0))
        assertTrue(tiles[2].data.contentEquals(png("C")))
        val gzip = PmTiles.read(fixture("raster-gzip.pmtiles"))
        assertEquals(1, gzip.size)
        assertEquals(2, gzip[0].z)
        assertEquals(1, gzip[0].x)
        assertTrue(gzip[0].data.contentEquals(png("A")))
        val leaf = PmTiles.read(fixture("raster-leaf.pmtiles"))
        assertEquals(setOf(0 to 0, 1 to 0, 1 to 1), leaf.map { it.z to it.x }.toSet())
        val stack = MapLayers.overlayStack(
            listOf(MapOverlaySpec(id = "pm", visible = true, opacity = 60)),
        )
        assertTrue(stack.order.indexOf("overlay-pm") < stack.order.indexOf(MapLayers.LAYER_WAYPOINTS))
        assertEquals("raster", stack.layers.first { it.id == "overlay-pm" }.type)
        assertEquals(0.6f, stack.layers.first { it.id == "overlay-pm" }.rasterOpacity)
    }

    @Test
    fun invalidArchiveIsRefused() {
        val missing = File.createTempFile("short", ".pmtiles")
        missing.writeBytes("PMTiles".encodeToByteArray() + ByteArray(20))
        assertTrue(PmTiles.looksLike(missing))
        assertKey("map_import_refused") { PmTiles.read(missing) }
        val sqlite = File.createTempFile("sqlite", ".mbtiles")
        sqlite.writeBytes("SQLite format 3".encodeToByteArray())
        assertFalse(PmTiles.looksLike(sqlite))
        val mvt = fixture("raster.pmtiles")
        val bytes = mvt.readBytes()
        bytes[99] = 1
        mvt.writeBytes(bytes)
        assertKey("map_pmtiles_not_image") { PmTiles.read(mvt) }
        val brotli = fixture("raster.pmtiles")
        val raw = brotli.readBytes()
        raw[98] = 3
        brotli.writeBytes(raw)
        assertKey("map_pmtiles_unsupported") { PmTiles.read(brotli) }
    }

    private fun assertKey(key: String, block: () -> Unit) {
        try {
            block()
        } catch (exc: PmTiles.Failure) {
            assertEquals(key, exc.key)
            return
        }
        throw AssertionError(key)
    }

    private fun fixture(name: String): File {
        val stream = javaClass.getResourceAsStream("/$name") ?: error(name)
        val file = File.createTempFile(name, ".bin")
        file.writeBytes(stream.readBytes())
        stream.close()
        return file
    }

    private fun png(mark: String): ByteArray = byteArrayOf(
        0x89.toByte(), 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, mark[0].code.toByte(),
    )
}
