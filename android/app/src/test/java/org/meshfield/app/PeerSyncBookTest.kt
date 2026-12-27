// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Test

class PeerSyncBookTest {
    @Test
    fun sentCountAccumulatesAcrossInventoryFramesAndAcks() {
        val first = outbound(7)
        val second = outbound(8)
        val local = listOf(first, second)
        val book = PeerSyncBook()
        book.noteAck("!p", "waypoint", 7, local)
        book.noteAck("!p", "waypoint", 8, local)
        assertEquals(2 to 2, book.counts("!p"))
        book.noteInventory("!p", listOf(fingerprint(first)), local)
        assertEquals(2 to 2, book.counts("!p"))
        book.noteInventory("!p", emptyList(), local)
        assertEquals(2 to 2, book.counts("!p"))

        val other = PeerSyncBook()
        other.noteInventory("!q", listOf(fingerprint(first)), local)
        assertEquals(1 to 2, other.counts("!q"))
        other.noteInventory("!q", listOf(fingerprint(second)), local)
        assertEquals(2 to 2, other.counts("!q"))
    }

    @Test
    fun meshAlignIgnoresPeersNotPassedIn() {
        val book = PeerSyncBook()
        // Liste vide (tous exclus via sync_ignore) → idle.
        assertEquals(SyncCodes.MESH_ALIGN_IDLE, book.meshAlignStatus(emptyList()))
        val digest = TruthDigest("camp", 0, 0, 0L, 0L, 0L)
        book.noteTruth("!aligned", digest, digest, emptyList())
        assertEquals(
            SyncCodes.MESH_ALIGN_ALIGNED,
            book.meshAlignStatus(listOf("!aligned")),
        )
        // Digest gagne même si file TX non vide.
        assertEquals(
            SyncCodes.MESH_ALIGN_ALIGNED,
            book.meshAlignStatus(listOf("!aligned"), hasOutbound = true),
        )
        // Offer / fetching stale : même verdict que la colonne Sync nœud.
        book.noteFetchStart(listOf("!aligned"))
        assertEquals(SyncCodes.MESH_ALIGN_ALIGNED, book.peerChannelSyncStatus("!aligned"))
        assertEquals(SyncCodes.MESH_ALIGN_ALIGNED, book.meshAlignStatus(listOf("!aligned")))
        book.noteTruth("!aligned", digest, digest, emptyList())
        assertEquals(false, book.isFetching("!aligned"))
        // Pair hors liste attendue : ne compte pas.
        book.noteTruth(
            "!ignored",
            TruthDigest("camp", 1, 0, 0L, 1L, 0L),
            digest,
            emptyList(),
        )
        assertEquals(
            SyncCodes.MESH_ALIGN_ALIGNED,
            book.meshAlignStatus(listOf("!aligned")),
        )
    }

    @Test
    fun truthDivergenceActionRichPoor() {
        assertEquals("push", TacticalCodec.truthDivergenceAction(10, 0))
        assertEquals("pull", TacticalCodec.truthDivergenceAction(0, 10))
        assertEquals("inventory", TacticalCodec.truthDivergenceAction(5, 5))
    }

    @Test
    fun receivedCountTracksObjectsOutsideFetch() {
        val book = PeerSyncBook()
        assertEquals("—", book.receivedCompact("!b"))
        book.noteReceived("!b", "waypoint", 1)
        assertEquals("1/1", book.receivedCompact("!b"))
        book.noteReceived("!b", "waypoint", 2)
        assertEquals("2/2", book.receivedCompact("!b"))
        book.noteReceived("!b", "waypoint", 2)
        assertEquals("2/2", book.receivedCompact("!b"))
        book.noteOffer("!b", sending = 4, got = 2)
        assertEquals("2/4", book.receivedCompact("!b"))
        book.noteFetchDone()
        assertEquals("2/4", book.receivedCompact("!b"))
        book.noteReceived("!b", "waypoint", 1, deleted = true)
        assertEquals("1/4", book.receivedCompact("!b"))
        assertEquals(0 to 0, book.counts("!b"))
    }

    private fun outbound(objectId: Int) = TacticalObject(
        kind = "waypoint",
        objectId = objectId,
        icon = 0,
        points = listOf(LatLon(48.0, 2.0)),
        sourceId = "!me",
        direction = "out",
        uuid = "%016x".format(objectId),
        createdAt = 1,
        updatedAt = 1,
    )

    private fun fingerprint(obj: TacticalObject): InventoryItem {
        val payload = TacticalCodec.encodeStored(obj)
        // A remote inventory frame carries crc24, not the full crc32.
        return InventoryItem(obj.kind, obj.objectId, TacticalCodec.crc24(TacticalCodec.crc32(payload)))
    }
}
