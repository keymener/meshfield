// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TacticalCodecTest {

    @Test
    fun recordRoundTripMatchesV2LittleEndianLayout() {
        val uuid = "0000000000000040"
        val payload = TacticalCodec.encodeRecord(
            "waypoint", 0x65D107, 3, listOf(LatLon(48.0, 2.0)), "", "", uuid, 1000L, 2000L, false,
        )
        // head: type kind deleted icon id3(LE) count uuid8 created(LE) updated(LE), then one point.
        val expected =
            "0c" + "01" + "00" + "03" + "07d165" + "01" + "0000000000000040" +
                "e8030000" + "d0070000" + "00389c1c" + "002d3101"
        assertEquals(expected, hexText(payload))
        assertEquals(TacticalCodec.RECORD_HEAD_SIZE + 8, payload.size)

        val found = TacticalCodec.decode(payload)
        assertEquals("waypoint", found?.kind)
        assertEquals(0x65D107, found?.objectId)
        assertEquals(3, found?.icon)
        assertEquals(uuid, found?.uuid)
        assertEquals(1000L, found?.createdAt)
        assertEquals(2000L, found?.updatedAt)
        assertEquals(false, found?.deleted)
        assertEquals(48.0, found!!.points[0].lat, 0.0000001)
        assertEquals(2.0, found.points[0].lon, 0.0000001)
    }

    @Test
    fun recordNoteAuthorAndTombstoneRoundTrip() {
        val uuid = "0123456789abcdef"
        val noted = TacticalCodec.encodeRecord(
            "waypoint", 7, 1, listOf(LatLon(48.1, 2.2)), "relais nord", "6tm2", uuid, 1L, 2L, false,
        )
        val found = TacticalCodec.decode(noted)
        assertEquals("relais nord", found?.note)
        assertEquals("6tm2", found?.author)
        assertEquals(uuid, found?.uuid)

        val tomb = TacticalCodec.encodeRecord(
            "waypoint", 7, 1, emptyList(), "", "", uuid, 1L, 3L, true,
        )
        val gone = TacticalCodec.decode(tomb)
        assertEquals(true, gone?.deleted)
        assertEquals(0, gone?.points?.size)
        assertTrue(TacticalCodec.acceptRevision(2000L, 3000L))
        assertTrue(!TacticalCodec.acceptRevision(3000L, 0L))
    }

    @Test
    fun polygonAndRouteUseTheRecordFrame() {
        val zone = listOf(LatLon(48.0, 2.0), LatLon(48.1, 2.1), LatLon(48.2, 2.0))
        val polygon = TacticalCodec.decode(
            TacticalCodec.encodeRecord("polygon", 3, 0, zone, "", "", "0000000000000003", 1L, 1L, false),
        )
        assertEquals("polygon", polygon?.kind)
        assertEquals(3, polygon?.points?.size)

        val steps = listOf(LatLon(48.0, 2.0), LatLon(48.1, 2.1))
        val route = TacticalCodec.decode(
            TacticalCodec.encodeRecord("route", 4, 0, steps, "nord", "6tm2", "0000000000000004", 1L, 1L, false),
        )
        assertEquals("route", route?.kind)
        assertEquals(48.0, route!!.points[0].lat, 0.00001)
        assertEquals(2.1, route.points[1].lon, 0.00001)
        assertEquals("nord", route.note)
        assertEquals("6tm2", route.author)
    }

    @Test
    fun ackMatchesV2Layout() {
        val crc = 0xAABBCCDDL
        val ack = TacticalCodec.encodeAck("waypoint", 0x65D107, crc)
        assertEquals(9, ack.size)
        assertEquals(0x0E, ack[0].toInt() and 0xFF)
        assertEquals(0x01, ack[1].toInt() and 0xFF)
        assertEquals(0x07, ack[2].toInt() and 0xFF)
        assertEquals(0xD1, ack[3].toInt() and 0xFF)
        assertEquals(0x65, ack[4].toInt() and 0xFF)
        val back = TacticalCodec.inspect(ack) as TacticalFrame.Ack
        assertEquals("waypoint", back.kind)
        assertEquals(0x65D107, back.objectId)
        assertEquals(crc, back.crc)
        assertNull(TacticalCodec.decode(ack))
    }

    @Test
    fun inventoryCarriesCrc24AndFitsOneFrameFor30Objects() {
        assertArrayEquals(byteArrayOf(0x0D, 0), TacticalCodec.encodeInventory(emptyList()).single())
        val crc = 0xAABBCCDDL
        val listed = TacticalCodec.inspect(
            TacticalCodec.encodeInventory(listOf(InventoryItem("waypoint", 0x65D107, crc))).single(),
        ) as TacticalFrame.Inventory
        assertEquals(0x65D107, listed.items[0].objectId)
        // The wire keeps only 24 bits: the low byte of the crc32 is dropped.
        assertEquals(TacticalCodec.crc24(crc), listed.items[0].crc)
        assertEquals(0xAABBCCL, listed.items[0].crc)

        val thirty = (1..30).map { InventoryItem("waypoint", it, 0x12345678L + it) }
        val frames = TacticalCodec.encodeInventory(thirty)
        assertEquals(1, frames.size)
        assertEquals(2 + 30 * 7, frames[0].size)
        assertTrue(frames[0].size <= TacticalCodec.DATA_PAYLOAD_LEN)
        val back = TacticalCodec.inspect(frames[0]) as TacticalFrame.Inventory
        assertEquals(30, back.items.size)
    }

    @Test
    fun truthRoundTripKeepsFullCampaignUuid() {
        val campaignId = TacticalCodec.newCampaignId()
        val digest = TruthDigest(campaignId, 15, 2, 1234L, 0x11223344L, 0x55667788L)
        val payload = TacticalCodec.encodeTruthDigest(digest)
        assertEquals(TacticalCodec.TRUTH_SIZE, payload.size)
        assertEquals(0x0F, payload[0].toInt() and 0xFF)
        val back = TacticalCodec.inspect(payload) as TacticalFrame.Truth
        assertEquals(campaignId, back.digest.campaignId)
        assertEquals(15, back.digest.aliveCount)
        assertEquals(2, back.digest.tombCount)
        assertEquals(0x11223344L, back.digest.setCrc)
        assertEquals(0x55667788L, back.digest.tombCrc)
    }

    @Test
    fun legacyV1FramesAreRejected() {
        // v1 waypoint frame (type 0x01) and v1 record (type 0x07) must not decode.
        assertNull(TacticalCodec.decode(hex("010700407aab1c80b14f0101000436746d32")))
        assertNull(TacticalCodec.decode(hex("0701000304000100000000000040008000000000000001e8030000d007000000389c1c002d3101")))
        assertNull(TacticalCodec.inspect(hex("03010700000000"))) // v1 ack (type 0x03)
        assertNull(TacticalCodec.inspect(hex("04010701000000"))) // v1 inventory (type 0x04)
        assertNull(TacticalCodec.decode("bonjour".toByteArray()))
    }

    @Test
    fun crc24DropsTheLowByte() {
        assertEquals(0xAABBCCL, TacticalCodec.crc24(0xAABBCCDDL))
        assertEquals(0L, TacticalCodec.crc24(0xFFL))
        assertEquals(0xFFFFFFL, TacticalCodec.crc24(0xFFFFFFFFL))
    }

    @Test
    fun mintedIdsUseNode16AndCounterBelow80() {
        assertEquals(0x65D107, TacticalCodec.mintId(0x65D1, 7))
        assertEquals(0x327C01, TacticalCodec.mintId(0x327C, 1))
        assertEquals(0x327C7F, TacticalCodec.mintId(0x327C, 0x7F))
        // Minted ids never enter the derived space (low byte >= 0x80).
        assertTrue(TacticalCodec.mintId(0x327C, 0x7F) and 0xFF < 0x80)
    }

    @Test
    fun migratedIdsAreDeterministicAndMarked() {
        val uuid = "00112233-4455-6677-8899-aabbccddeeff"
        val first = TacticalCodec.migratedId(uuid)
        val second = TacticalCodec.migratedId(uuid)
        assertEquals(first, second)
        // First 3 bytes 00 11 22, low byte forced >= 0x80.
        assertEquals(0x001122 or 0x80, first)
        assertTrue(first and 0xFF >= 0x80)
        // Same uuid on another device yields the same id (cross-device determinism).
        assertEquals(first, TacticalCodec.migratedId(uuid.uppercase()))
    }

    @Test
    fun uuid8HexNormalizesV1AndV2Uuids() {
        assertEquals(
            "00112233445566 77".replace(" ", ""),
            TacticalCodec.uuid8Hex("00112233-4455-6677-8899-aabbccddeeff"),
        )
        assertEquals("0011223344556677", TacticalCodec.uuid8Hex("0011223344556677"))
        assertEquals("0011223344556677", TacticalCodec.uuid8Hex("00112233-4455-6677")) // 8 octets exactement
        assertEquals("", TacticalCodec.uuid8Hex("00112233-4455")) // trop court (< 8 octets)
        assertEquals("", TacticalCodec.uuid8Hex(""))
        assertEquals("", TacticalCodec.uuid8Hex("pas-un-uuid"))
        assertEquals(16, TacticalCodec.newUuid8().length)
        assertTrue(TacticalCodec.newUuid8() != TacticalCodec.newUuid8())
    }

    @Test
    fun fingerprintBlobRoundTripUses8ByteRows() {
        val items = listOf(
            InventoryItem("waypoint", 0x65D107, 0xAABBCCDDL),
            InventoryItem("polygon", 5, 0x11223344L),
        )
        val blob = TacticalCodec.packFingerprintBlob(items)
        assertEquals(2 + 2 * 8, blob.size)
        val back = TacticalCodec.unpackFingerprintBlob(blob)!!
        assertEquals(2, back.size)
        assertEquals(0x65D107, back[0].objectId)
        assertEquals(0xAABBCCDDL, back[0].crc)
        assertNull(TacticalCodec.unpackFingerprintBlob(blob.copyOf(blob.size - 1)))
    }

    @Test
    fun fullV2IdRangeRoundTrips() {
        // Regression: UI dialogs must accept the whole 24-bit range (v1 limited them to 65535).
        assertEquals(0xFFFFFF, TacticalCodec.MAX_OBJECT_ID)
        for (id in listOf(0, 1, 65535, 65536, 0x65D107, 0xFFFFFF)) {
            val payload = TacticalCodec.encodeRecord(
                "waypoint", id, 0, listOf(LatLon(48.0, 2.0)), "", "", "0000000000000001", 1L, 1L, false,
            )
            assertEquals(id, TacticalCodec.decode(payload)?.objectId)
        }
    }

    @Test
    fun offerAndSyncFramesAreUnchanged() {
        val offer = TacticalCodec.inspect(TacticalCodec.encodeOffer(8, 8)) as TacticalFrame.Offer
        assertEquals(8, offer.sending)
        assertEquals(8, offer.total)
        val asked = TacticalCodec.inspect(TacticalCodec.encodeSync(2000)) as TacticalFrame.Sync
        assertEquals(2000L, asked.since)
    }

    private fun hexText(bytes: ByteArray): String {
        return bytes.joinToString("") { "%02x".format(it.toInt() and 0xFF) }
    }

    private fun hex(text: String): ByteArray {
        return ByteArray(text.length / 2) { index ->
            text.substring(index * 2, index * 2 + 2).toInt(16).toByte()
        }
    }
}
