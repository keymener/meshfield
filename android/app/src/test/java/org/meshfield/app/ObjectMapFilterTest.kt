// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ObjectMapFilterTest {
    private fun item(kind: String, id: Int, deleted: Boolean = false) = TacticalObject(
        kind = kind,
        objectId = id,
        icon = 0,
        points = listOf(LatLon(48.0, 2.0)),
        sourceId = "",
        direction = "out",
        note = "Alpha$id",
        deleted = deleted,
    )

    @Test
    fun hidesByKeyAndKind() {
        val items = listOf(item("waypoint", 1), item("polygon", 2), item("route", 3))
        var filter = ObjectMapFilter()
        assertEquals(3, filter.visible(items).size)
        filter = filter.toggleKey("waypoint", 1)
        assertFalse(filter.isVisible(items[0]))
        assertEquals(2, filter.visible(items).size)
        filter = filter.toggleKind("route")
        assertEquals(1, filter.visible(items).size)
        assertTrue(filter.isVisible(items[1]))
        filter = filter.showAll()
        assertEquals(3, filter.visible(items).size)
    }

    @Test
    fun skipsDeleted() {
        val filter = ObjectMapFilter()
        assertTrue(filter.visible(listOf(item("waypoint", 1, deleted = true))).isEmpty())
    }

    @Test
    fun shortLabelPrefersNote() {
        val labeled = item("waypoint", 9).copy(note = "Rally nord")
        assertEquals("Rally nord", tacticalShortLabel(labeled) { "Point" })
        val bare = item("waypoint", 9).copy(note = "")
        assertEquals("Point 9", tacticalShortLabel(bare) { "Point" })
    }
}
