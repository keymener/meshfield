// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AppLogTest {
    @Test
    fun redactMasksPskAndPassword() {
        val line = AppLog.redact("channel psk=deadbeef password: secret123 ok")
        assertTrue(line.contains("[redacted]"))
        assertFalse(line.contains("deadbeef"))
        assertFalse(line.contains("secret123"))
    }

    @Test
    fun previewTruncates() {
        assertEquals("abc", AppLog.preview("abc", 10))
        assertTrue(AppLog.preview("x".repeat(100), 20).endsWith("…"))
    }

    @Test
    fun summarizeTacticalIncludesKindCoordsAndInventory() {
        val point = TacticalFrame.Object(
            TacticalObject(
                kind = "waypoint",
                objectId = 12,
                icon = 1,
                points = listOf(LatLon(48.85, 2.35)),
                sourceId = "!a",
                direction = "out",
                note = "relais",
                author = "Ada",
            ),
            crc = 0xABCDL,
        )
        val info = AppLog.summarizeTactical(point, "RX", channel = 0, peer = "!ab", hop = 3)
        assertTrue(info.contains("waypoint#12"))
        assertTrue(info.contains("@48.85000,2.35000"))
        assertFalse(info.contains("note="))
        val debug = AppLog.summarizeTactical(point, "RX", verbose = true)
        assertTrue(debug.contains("by=Ada"))
        val inv = AppLog.summarizeTactical(
            TacticalFrame.Inventory(listOf(InventoryItem("waypoint", 1, 2))),
            verbose = true,
        )
        assertTrue(inv.contains("count=1"))
        assertTrue(inv.contains("waypoint#1"))
    }

    @Test
    fun meshFieldLogKeepsLegacyFileUntilNewLogExists() {
        assertEquals("MeshField", AppLog.TAG)
        val folder = java.nio.file.Files.createTempDirectory("meshfield-log").toFile()
        try {
            assertEquals("meshfield.log", AppLog.fileIn(folder).name)
            val legacy = java.io.File(folder, "tactique.log").apply { writeText("old") }
            assertEquals(legacy, AppLog.fileIn(folder))
            val current = java.io.File(folder, "meshfield.log").apply { writeText("new") }
            assertEquals(current, AppLog.fileIn(folder))
        } finally {
            folder.deleteRecursively()
        }
    }
}
