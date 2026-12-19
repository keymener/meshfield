// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TacticalSyncDutyCycleTest {
    @Test
    fun dutyCycleHoldBlocksRetryHealInventoryThenResumesOne() {
        val sync = TacticalSync()
        val payload = TacticalCodec.encodeWaypoint(6, 49.2, 2.2, 0)
        sync.track("waypoint", 6, payload, 0, sent = true, now = 0L)
        sync.armInventory(0L, 0L)
        val local = TacticalObject(
            kind = "waypoint",
            objectId = 7,
            icon = 0,
            points = listOf(LatLon(49.2, 2.2)),
            sourceId = "!me",
            direction = "out",
        )
        val (resend, _) = sync.missing(emptyList(), listOf(local), now = 10_000L)
        assertEquals(1, resend.size)
        assertTrue(sync.takeOffer() != null)

        sync.setLocalRadio("EU_868", "LONG_FAST")
        val hold = sync.radioProfile().dutyHoldMs
        val until = sync.noteDutyCycle(10_000L)
        assertEquals(10_000L + hold, until)
        assertTrue(sync.txHeld(10_000L))
        assertTrue(sync.due(10_000L, limit = 1).isEmpty())
        assertTrue(sync.healDue(10_000L, limit = 1).isEmpty())
        assertFalse(sync.inventoryDue(10_000L))
        assertNull(sync.takeOffer())

        sync.nudgeUnacked(15_000L)
        assertTrue(sync.due(15_000L, limit = 1).isEmpty())

        val after = 10_000L + hold
        assertFalse(sync.txHeld(after))
        val first = sync.due(after, limit = 1)
        assertEquals(1, first.size)
        // Pas de rafale : un seul paquet par appel (2ᵉ pending au tic suivant).
        val second = sync.due(after, limit = 1)
        assertEquals(1, second.size)
        assertTrue(first[0].first.toList() != second[0].first.toList())
        assertTrue(sync.due(after, limit = 1).isEmpty())
    }

    @Test
    fun healGapSpacesResidualAndDeferHealRequeues() {
        val sync = TacticalSync()
        val locals = (1..4).map { id ->
            TacticalObject(
                kind = "waypoint",
                objectId = id,
                icon = 0,
                points = listOf(LatLon(48.0, 2.0)),
                sourceId = "!me",
                direction = "out",
            )
        }
        val (immediate, _) = sync.missing(emptyList(), locals, now = 0L)
        assertEquals(1, immediate.size)
        assertTrue(sync.healDue(0L, limit = 1).isEmpty())
        assertTrue(sync.healDue(TacticalCodec.HEAL_GAP_MS - 1L, limit = 1).isEmpty())
        assertEquals(1, sync.healDue(TacticalCodec.HEAL_GAP_MS, limit = 1).size)

        val deferred = TacticalSync()
        val payload = TacticalCodec.encodeWaypoint(42, 48.0, 2.0, 0)
        deferred.deferHeal(listOf(payload to 1), now = 0L)
        val batch = deferred.healDue(0L, limit = 1)
        assertEquals(1, batch.size)
        assertEquals(1, batch[0].second)
        assertTrue(deferred.healDue(1L, limit = 1).isEmpty())
    }
}
