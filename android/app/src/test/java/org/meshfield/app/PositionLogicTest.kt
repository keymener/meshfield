// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PositionLogicTest {
    private fun node(
        lat: Double? = null,
        lon: Double? = null,
        fixType: Int? = null,
    ) = MeshNode(
        num = 1,
        nodeId = "!abc",
        longName = "Self",
        shortName = "SLF",
        lat = lat,
        lon = lon,
        self = true,
        fixType = fixType,
    )

    @Test
    fun hasNodeGpsFix_rejectsMissingOrNullIslandOrNoFix() {
        assertFalse(PositionLogic.hasNodeGpsFix(null, null, null))
        assertFalse(PositionLogic.hasNodeGpsFix(0.0, 0.0, 3))
        assertFalse(PositionLogic.hasNodeGpsFix(48.0, 2.0, 1))
        assertTrue(PositionLogic.hasNodeGpsFix(48.0, 2.0, 3))
        assertTrue(PositionLogic.hasNodeGpsFix(48.0, 2.0, null))
    }

    @Test
    fun merge_prefersNodeOverPhone() {
        val radio = node(48.1, 2.1, fixType = 3)
        val phone = PhoneFix(45.0, 5.0)
        val merged = PositionLogic.mergeSelfPosition(radio, phone)
        assertEquals(48.1, merged.lat!!, 0.0)
        assertEquals(2.1, merged.lon!!, 0.0)
        assertEquals(PositionSource.Node, merged.positionSource)
    }

    @Test
    fun merge_usesPhoneWhenNodeHasNoFix() {
        val radio = node(fixType = 1)
        val phone = PhoneFix(45.5, 5.5, altitudeM = 120)
        val merged = PositionLogic.mergeSelfPosition(radio, phone)
        assertEquals(45.5, merged.lat!!, 0.0)
        assertEquals(5.5, merged.lon!!, 0.0)
        assertEquals(120, merged.altitudeM)
        assertEquals(PositionSource.Phone, merged.positionSource)
    }

    @Test
    fun merge_neverInventsWhenBothMissing() {
        val radio = node(lat = 1.0, lon = 2.0, fixType = 1)
        val merged = PositionLogic.mergeSelfPosition(radio, null)
        assertNull(merged.lat)
        assertNull(merged.lon)
        assertEquals(PositionSource.None, merged.positionSource)
    }
}
