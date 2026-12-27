// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TacticalSyncDutyCycleTest {

    /** v2 record payload for a waypoint (valid 16-hex uuid required by the codec). */
    private fun record(id: Int) = TacticalCodec.encodeRecord(
        "waypoint", id, 0, listOf(LatLon(48.0, 2.0)), "", "", "%016x".format(id), 1L, 1L, false,
    )

    private fun local(id: Int) = TacticalObject(
        kind = "waypoint",
        objectId = id,
        icon = 0,
        points = listOf(LatLon(48.0, 2.0)),
        sourceId = "!me",
        direction = "out",
        uuid = "%016x".format(id),
        createdAt = 1L,
        updatedAt = 1L,
    )

    @Test
    fun dutyCycleHoldBlocksRetryHealInventoryThenResumesOne() {
        val sync = TacticalSync()
        val payload = record(6)
        sync.track("waypoint", 6, payload, 0, sent = true, now = 0L)
        sync.armInventory(0L, 0L)
        val (resend, _) = sync.missing(emptyList(), listOf(local(7)), now = 10_000L)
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
        // No burst: a single packet per call (2nd pending on the next tick).
        val second = sync.due(after, limit = 1)
        assertEquals(1, second.size)
        assertTrue(first[0].first.toList() != second[0].first.toList())
        assertTrue(sync.due(after, limit = 1).isEmpty())
    }

    @Test
    fun healGapSpacesResidualAndDeferHealRequeues() {
        val sync = TacticalSync()
        val locals = (1..4).map { id -> local(id) }
        val (immediate, _) = sync.missing(emptyList(), locals, now = 0L)
        assertEquals(1, immediate.size)
        assertTrue(sync.healDue(0L, limit = 1).isEmpty())
        assertTrue(sync.healDue(TacticalCodec.HEAL_GAP_MS - 1L, limit = 1).isEmpty())
        assertEquals(1, sync.healDue(TacticalCodec.HEAL_GAP_MS, limit = 1).size)

        val deferred = TacticalSync()
        val payload = record(42)
        deferred.deferHeal(listOf(payload to 1), now = 0L)
        val batch = deferred.healDue(0L, limit = 1)
        assertEquals(1, batch.size)
        assertEquals(1, batch[0].second)
        assertTrue(deferred.healDue(1L, limit = 1).isEmpty())
    }

    @Test
    fun missingConfirmsViaCrc24AndHealsOnMismatch() {
        val sync = TacticalSync()
        val mine = local(9)
        val payload = TacticalCodec.encodeStored(mine)
        val fullCrc = TacticalCodec.crc32(payload)
        // Remote inventory frame carries crc24: a matching crc24 confirms the object.
        val matching = listOf(InventoryItem("waypoint", 9, TacticalCodec.crc24(fullCrc)))
        val (_, confirmed) = sync.missing(matching, listOf(mine), now = 0L)
        assertEquals(listOf("waypoint" to 9), confirmed)

        val other = TacticalSync()
        val divergent = listOf(InventoryItem("waypoint", 9, TacticalCodec.crc24(fullCrc) xor 1L))
        val (resend, confirmedDiff) = other.missing(divergent, listOf(mine), now = 0L)
        assertEquals(1, resend.size)
        assertTrue(confirmedDiff.isEmpty())
    }
}
