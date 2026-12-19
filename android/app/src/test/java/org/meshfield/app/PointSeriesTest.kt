// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PointSeriesTest {
    @Test
    fun seriesStaysOpenAndReusesIcon() {
        val armed = PointSeries(icon = 2).opened()
        assertTrue(armed.open)
        assertEquals(0, armed.placed)
        assertEquals(2, armed.icon)
        assertTrue(armed.pending.isEmpty())

        val dropA = PointSeries.drop(2, 48.1, 2.2)!!
        val dropB = PointSeries.drop(2, 48.2, 2.3)!!
        val once = armed.placedOne(dropA)
        val twice = once.placedOne(dropB)
        assertTrue(twice.open)
        assertEquals(2, twice.placed)
        assertEquals(2, twice.icon)
        assertEquals(2, twice.pending.size)
        assertEquals(dropA, twice.pending[0])

        val closed = twice.finish()
        assertFalse(closed.open)
        assertEquals(0, closed.placed)
        assertEquals(2, closed.icon)
        assertTrue(closed.pending.isEmpty())
    }

    @Test
    fun iconStaysInRangeAndClosedSeriesDoesNotCount() {
        val clamped = PointSeries().withIcon(9)
        assertEquals(PointSeries.ICON_MAX, clamped.icon)
        val drop = PointSeries.drop(0, 48.0, 2.0)!!
        assertEquals(0, clamped.placedOne(drop).placed)
    }

    @Test
    fun eachDropIsOnePointWithTheCurrentIcon() {
        val danger = PointSeries.drop(1, 48.1, 2.2)
        val rally = PointSeries.drop(2, 48.2, 2.3)
        assertEquals(1, danger!!.icon)
        assertEquals(48.1, danger.lat, 0.0)
        assertEquals(2.2, danger.lon, 0.0)
        assertEquals(2, rally!!.icon)
        assertFalse(danger.lat == rally.lat && danger.lon == rally.lon)
    }

    @Test
    fun dropRejectsBadCoordinates() {
        assertNull(PointSeries.drop(0, 91.0, 0.0))
        assertNull(PointSeries.drop(0, 0.0, 181.0))
        assertNull(PointSeries.drop(0, Double.NaN, 0.0))
        assertNull(PointSeries.drop(0, Double.POSITIVE_INFINITY, 1.0))
    }
}
