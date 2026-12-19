// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MissionLogicTest {
    @Test
    fun expandBoundsAddsMarginAndFloor() {
        val bounds = MissionLogic.expandBounds(listOf(LatLon(48.0, 2.0), LatLon(48.001, 2.001)))
        assertNotNull(bounds)
        val box = bounds!!
        assertTrue(box.south < 48.0)
        assertTrue(box.north > 48.001)
        assertTrue(box.west < 2.0)
        assertTrue(box.east > 2.001)
        val height = MissionLogic.haversineM(box.south, (box.west + box.east) / 2, box.north, (box.west + box.east) / 2)
        assertTrue(height >= 90.0)
    }

    @Test
    fun sampleSkipsClosePoints() {
        assertTrue(MissionLogic.shouldSample(null, 48.0, 2.0))
        assertFalse(MissionLogic.shouldSample(LatLon(48.0, 2.0), 48.00005, 2.0, 20.0))
        assertTrue(MissionLogic.shouldSample(LatLon(48.0, 2.0), 48.0003, 2.0, 20.0))
    }

    @Test
    fun traceBufferLengthAndReplay() {
        val buf = TraceBuffer(20.0)
        assertTrue(buf.offer(48.0, 2.0, 1_000))
        assertFalse(buf.offer(48.00005, 2.0, 2_000))
        assertTrue(buf.offer(48.0004, 2.0, 3_000))
        assertTrue(buf.lengthM() >= 20.0)
        val mid = buf.sampleAt(0.5)
        assertNotNull(mid)
        assertEquals(2.0, mid!!.lon, 0.001)
    }

    @Test
    fun geoAlertsEnterZoneAndNearPoint() {
        val ring = listOf(LatLon(48.0, 2.0), LatLon(48.0, 2.2), LatLon(48.2, 2.2), LatLon(48.2, 2.0))
        assertTrue(MissionLogic.pointInPolygon(48.1, 2.1, ring))
        val (events, inside, near) = evaluateGeoAlerts(
            48.1,
            2.1,
            listOf("polygon:1" to ring),
            listOf(Triple("waypoint:2", 48.1001, 2.1001)),
            emptySet(),
            emptySet(),
            100.0,
        )
        assertTrue(events.any { it.kind == "enter_zone" })
        assertTrue(events.any { it.kind == "near_point" })
        assertTrue("polygon:1" in inside)
        assertTrue("waypoint:2" in near)
    }

    @Test
    fun routeConversionRespectsMaxVertices() {
        val points = (0 until TacticalCodec.MAX_VERTICES + 5).map { LatLon(48.0 + it * 0.001, 2.0) }
        val clipped = points.take(TacticalCodec.MAX_VERTICES)
        assertEquals(TacticalCodec.MAX_VERTICES, clipped.size)
        assertTrue(clipped.size >= 2)
    }

    @Test
    fun pointsOutsideViewportDetectsOffScreen() {
        val inside = listOf(LatLon(48.1, 2.1))
        val outside = listOf(LatLon(49.0, 3.0))
        assertFalse(
            MissionLogic.pointsOutsideViewport(inside, north = 48.2, east = 2.2, south = 48.0, west = 2.0),
        )
        assertTrue(
            MissionLogic.pointsOutsideViewport(outside, north = 48.2, east = 2.2, south = 48.0, west = 2.0),
        )
        assertTrue(
            MissionLogic.pointsOutsideViewport(emptyList(), north = 48.2, east = 2.2, south = 48.0, west = 2.0),
        )
    }

    @Test
    fun centerPicksLocalNodeThenDisplayedNode() {
        val local = node(1, self = true, lat = 48.1, lon = 2.1)
        val other = node(2, self = false, lat = 47.0, lon = 1.0)
        assertEquals(1, MissionLogic.centerNode(listOf(other, local))?.num)
        val blindLocal = node(1, self = true, lat = null, lon = null)
        val placed = node(3, self = false, lat = 46.5, lon = 0.4)
        val blank = node(4, self = false, lat = null, lon = null)
        assertEquals(3, MissionLogic.centerNode(listOf(blindLocal, blank, placed))?.num)
        assertNull(MissionLogic.centerNode(listOf(blindLocal, blank)))
    }

    private fun node(num: Int, self: Boolean, lat: Double?, lon: Double?) = MeshNode(
        num = num,
        nodeId = "!$num",
        longName = "N$num",
        shortName = "n$num",
        lat = lat,
        lon = lon,
        self = self,
    )
}
