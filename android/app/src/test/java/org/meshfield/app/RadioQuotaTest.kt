// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RadioQuotaTest {
    @Test
    fun eu868LongFastIsDutyLimitedSlowerThanUs() {
        val eu = RadioQuota.resolveProfile("EU_868", "LONG_FAST")
        val us = RadioQuota.resolveProfile("US", "LONG_FAST")
        assertTrue(eu.dutyLimited)
        assertFalse(us.dutyLimited)
        assertTrue(eu.minTxIntervalMs > us.minTxIntervalMs)
        assertTrue(eu.dutyHoldMs > us.dutyHoldMs)
        assertEquals("EU_868/LONG_FAST", eu.label)
    }

    @Test
    fun unknownRegionIsPrudent() {
        val unknown = RadioQuota.resolveProfile(null, "LONG_FAST")
        val us = RadioQuota.resolveProfile("US", "LONG_FAST")
        assertTrue(unknown.dutyLimited)
        assertTrue(unknown.minTxIntervalMs >= us.minTxIntervalMs)
    }

    @Test
    fun syncUsesLocalProfileHold() {
        val sync = TacticalSync()
        sync.setLocalRadio("US", "LONG_FAST")
        val until = sync.noteDutyCycle(0L)
        assertEquals(RadioQuota.resolveProfile("US", "LONG_FAST").dutyHoldMs, until)
        assertTrue(sync.txHeld(0L))
        assertFalse(sync.txHeld(until))
    }
}
