// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class TacticalMarkTest {
    @Test
    fun chipShowsIdentityStatusAuthorAndNote() {
        val item = TacticalObject(
            kind = "waypoint",
            objectId = 12,
            icon = 0,
            points = emptyList(),
            sourceId = "!a",
            direction = "out",
            note = "ravitaillement",
            author = "Léa",
            sync = "displayed",
        )
        assertEquals(
            "Point 12\naffiché · Léa\nravitaillement",
            tacticalChip(item, { "Point" }, { "affiché" }),
        )
        val parts = tacticalChipParts(item, { "Point" }, { "affiché" })
        assertEquals("Point 12", parts.title)
        assertEquals("affiché", parts.sync)
        assertEquals(" · Léa", parts.whoTail)
        assertEquals("\nravitaillement", parts.noteLine)
        assertEquals("#8DFFB0", syncInk(item.sync))
        assertEquals("chip-displayed", chipImageName(item.sync))
        assertEquals("#7AF0FF", syncInk(SyncCodes.RECEIVED))
        assertEquals("chip-stored", chipImageName("absent"))
    }

    @Test
    fun shapesFollowRoleNotColor() {
        assertEquals("disk", glyphName(0))
        assertEquals("triangle", glyphName(1))
        assertEquals("diamond", glyphName(2))
        assertEquals("cross", glyphName(3))
        assertEquals("glyph-cross", glyphImage(3, hollow = false))
        assertEquals("glyph-disk-hollow", glyphImage(0, hollow = true))
    }

    @Test
    fun ackPaintMatchesCanonicalCodes() {
        val shown = syncPaint(SyncCodes.DISPLAYED)
        assertEquals("#3DDC6E", shown.color)
        assertFalse(shown.hollow)
        assertFalse(shown.dash)

        val waiting = syncPaint(SyncCodes.PENDING)
        assertEquals("#F0A202", waiting.color)
        assertEquals(0.55f, waiting.opacity)
        assertTrue(waiting.dash)

        val quota = syncPaint(SyncCodes.QUOTA)
        assertEquals(waiting, quota)

        val lost = syncPaint(SyncCodes.UNCONFIRMED)
        assertEquals("#FF5A5A", lost.color)
        assertTrue(lost.hollow)
        assertTrue(lost.thick)
        assertFalse(lost.dash)

        val stored = syncPaint(SyncCodes.STORED)
        val received = syncPaint(SyncCodes.RECEIVED)
        assertEquals("#D7E6DA", stored.color)
        assertFalse(stored.hollow)
        assertEquals("#00C2FF", received.color)
        assertEquals(SyncCodes.DISPLAYED, rememberedSync("", 7L, 7L))
        assertEquals(SyncCodes.STORED, rememberedSync("", 7L, 8L))
        assertEquals(SyncCodes.PENDING, rememberedSync(SyncCodes.PENDING, 7L, 7L))
        assertFalse(received.hollow)
        assertEquals(1f, received.opacity)
    }
}
