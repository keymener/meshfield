// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import java.nio.ByteBuffer
import java.nio.ByteOrder
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TacticalCodecTest {
    @Test
    fun waypointRoundTripMatchesLittleEndianLayout() {
        val payload = TacticalCodec.encodeWaypoint(7, 48.1, 2.2, 1)
        assertEquals(12, payload.size)
        assertEquals(1, payload[0].toInt() and 0xFF)
        assertEquals(7, payload[1].toInt() and 0xFF)
        assertEquals(0, payload[2].toInt() and 0xFF)
        val lat = ByteBuffer.allocate(4).order(ByteOrder.LITTLE_ENDIAN)
            .putInt(TacticalCodec.degToI(48.1)).array()
        val lon = ByteBuffer.allocate(4).order(ByteOrder.LITTLE_ENDIAN)
            .putInt(TacticalCodec.degToI(2.2)).array()
        assertArrayEquals(lat, payload.copyOfRange(3, 7))
        assertArrayEquals(lon, payload.copyOfRange(7, 11))
        assertEquals(1, payload[11].toInt() and 0xFF)

        val decoded = TacticalCodec.decode(payload)
        assertEquals("waypoint", decoded?.kind)
        assertEquals(7, decoded?.objectId)
        assertEquals(1, decoded?.icon)
        assertEquals(48.1, decoded!!.points[0].lat, 0.00001)
        assertEquals(2.2, decoded.points[0].lon, 0.00001)
    }

    @Test
    fun polygonRoundTripAndLimits() {
        val points = listOf(LatLon(48.0, 2.0), LatLon(48.1, 2.1), LatLon(48.2, 2.0))
        val zone = TacticalCodec.decode(TacticalCodec.encodePolygon(3, points))
        assertEquals("polygon", zone?.kind)
        assertEquals(3, zone?.objectId)
        assertEquals(3, zone?.points?.size)
        assertNull(TacticalCodec.decode("bonjour".toByteArray()))
        assertNull(TacticalCodec.decode(TacticalCodec.encodeWaypoint(7, 48.1, 2.2, 1).copyOf(4)))

        try {
            TacticalCodec.encodePolygon(1, points.take(2))
            error("devait refuser une zone trop courte")
        } catch (_: TacticalCodec.TacticalError) {
        }
        try {
            TacticalCodec.encodePolygon(1, List(TacticalCodec.MAX_VERTICES + 1) { LatLon(48.0, 2.0) })
            error("devait refuser une zone trop grande")
        } catch (_: TacticalCodec.TacticalError) {
        }
        val full = List(TacticalCodec.MAX_VERTICES) { index ->
            LatLon(48.0, 2.0 + index * 0.01)
        }
        assertEquals(4 + TacticalCodec.MAX_VERTICES * 8, TacticalCodec.encodePolygon(1, full).size)
    }

    @Test
    fun ackAndInventoryMatchPcLayout() {
        val payload = TacticalCodec.encodeWaypoint(7, 48.1, 2.2, 1)
        val crc = TacticalCodec.crc32(payload)
        val ack = TacticalCodec.encodeAck("waypoint", 7, crc)
        assertEquals(8, ack.size)
        assertEquals(0x03, ack[0].toInt() and 0xFF)
        assertEquals(0x01, ack[1].toInt() and 0xFF)
        assertEquals(7, ack[2].toInt() and 0xFF)
        assertEquals(0, ack[3].toInt() and 0xFF)
        val back = TacticalCodec.inspect(ack) as TacticalFrame.Ack
        assertEquals("waypoint", back.kind)
        assertEquals(7, back.objectId)
        assertEquals(crc, back.crc)
        assertArrayEquals(byteArrayOf(4, 0), TacticalCodec.encodeInventory(emptyList()).single())
        val listed = TacticalCodec.inspect(
            TacticalCodec.encodeInventory(listOf(InventoryItem("waypoint", 7, crc))).single(),
        ) as TacticalFrame.Inventory
        assertEquals(7, listed.items[0].objectId)
        assertEquals(crc, listed.items[0].crc)
        assertNull(TacticalCodec.decode(ack))
        val noted = TacticalCodec.encodeWaypoint(7, 48.1, 2.2, 1, "relais nord")
        assertEquals(12 + 1 + "relais nord".toByteArray().size, noted.size)
        assertEquals("relais nord", TacticalCodec.decode(noted)?.note)
        assertEquals("", TacticalCodec.decode(payload)?.note)
        assertEquals("", TacticalCodec.decode(noted)?.author)
        val signed = TacticalCodec.encodeWaypoint(7, 48.1, 2.2, 1, "relais nord", "6tm2")
        assertEquals("6tm2", TacticalCodec.decode(signed)?.author)
        assertEquals("relais nord", TacticalCodec.decode(signed)?.note)
        assertEquals(0, signed[signed.size - 6].toInt() and 0xFF)
        assertEquals(4, signed[signed.size - 5].toInt() and 0xFF)
        val offer = TacticalCodec.encodeOffer(8, 8)
        val seen = TacticalCodec.inspect(offer) as TacticalFrame.Offer
        assertEquals(8, seen.sending)
        assertEquals(8, seen.total)
    }

    @Test
    fun decodesTheBytesThePcActuallySends() {
        val bare = hex("010700407aab1c80b14f0101000436746d32")
        val noted = hex("010700407aab1c80b14f01010b72656c616973206e6f7264000436746d32")
        val point = TacticalCodec.decode(bare)
        assertEquals("6tm2", point?.author)
        assertEquals("", point?.note)
        assertEquals(7, point?.objectId)
        val withNote = TacticalCodec.decode(noted)
        assertEquals("relais nord", withNote?.note)
        assertEquals("6tm2", withNote?.author)
    }

    @Test
    fun datedRecordMatchesThePcBytesAndRejectsAnOlderRevision() {
        val ident = "00000000-0000-4000-8000-000000000001"
        val payload = TacticalCodec.encodeObject(
            "waypoint", 4, 3, listOf(LatLon(48.0, 2.0)), "", "", ident, 1000, 2000, false,
        )
        assertTrue(payload.size <= 200)
        assertEquals(
            "0701000304000100000000000040008000000000000001e8030000d007000000389c1c002d3101",
            hexText(payload),
        )
        val found = TacticalCodec.decode(payload)
        assertEquals(ident, found?.uuid)
        assertEquals(2000L, found?.updatedAt)
        assertEquals(false, found?.deleted)
        assertEquals(48.0, found?.points?.first()?.lat ?: 0.0, 0.0000001)
        val tomb = TacticalCodec.encodeObject(
            "waypoint", 4, 3, emptyList(), "", "", ident, 1000, 3000, true,
        )
        val gone = TacticalCodec.decode(tomb)
        assertEquals(true, gone?.deleted)
        assertEquals(0, gone?.points?.size)
        assertTrue(TacticalCodec.acceptRevision(2000, 3000))
        assertTrue(!TacticalCodec.acceptRevision(3000, 0))
        val asked = TacticalCodec.inspect(TacticalCodec.encodeSync(2000)) as TacticalFrame.Sync
        assertEquals(2000L, asked.since)
    }

    @Test
    fun routeKeepsStepOrderAndMatchesThePcBytes() {
        val steps = listOf(LatLon(48.0, 2.0), LatLon(48.1, 2.1))
        val payload = TacticalCodec.encodeRoute(4, steps)
        assertEquals("0604000200389c1c002d3101407aab1c406f4001", hexText(payload))
        assertTrue(payload.contentEquals(TacticalCodec.encodeObject("route", 4, 9, steps)))
        val decoded = TacticalCodec.decode(payload)
        assertEquals("route", decoded?.kind)
        assertEquals(4, decoded?.objectId)
        assertEquals(48.0, decoded!!.points[0].lat, 0.00001)
        assertEquals(2.1, decoded.points[1].lon, 0.00001)
        val signed = TacticalCodec.encodeRoute(4, steps, "nord", "6tm2")
        val found = TacticalCodec.decode(signed)
        assertEquals("nord", found?.note)
        assertEquals("6tm2", found?.author)
        assertNull(TacticalCodec.decode(payload.copyOf(payload.size - 1)))
        try {
            TacticalCodec.encodeRoute(4, listOf(LatLon(48.0, 2.0)))
            error("devait refuser une seule étape")
        } catch (_: TacticalCodec.TacticalError) {
        }
        try {
            TacticalCodec.encodeRoute(4, List(TacticalCodec.MAX_VERTICES + 1) { LatLon(48.0, 2.0) })
            error("devait refuser un cheminement trop long")
        } catch (_: TacticalCodec.TacticalError) {
        }
        val ack = TacticalCodec.encodeAck("route", 4, TacticalCodec.crc32(payload))
        val seen = TacticalCodec.inspect(ack) as TacticalFrame.Ack
        assertEquals("route", seen.kind)
        assertEquals(3, ack[1].toInt() and 0xFF)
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
