// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.meshtastic.proto.PortNum
import org.meshtastic.proto.ToRadio

class MeshFramesTest {
    @Test
    fun nodeInfoOnTheDefaultChannelIsHeardOnIndexZero() {
        assertEquals(0, MeshFrames.heardChannel(0, num = 42, selfNum = 7))
        assertEquals(2, MeshFrames.heardChannel(2, num = 42, selfNum = 7))
        assertNull(MeshFrames.heardChannel(0, num = 7, selfNum = 7))
        assertNull(MeshFrames.heardChannel(0, num = 0, selfNum = 7))
    }

    @Test
    fun outboundPacketLetsTheNodeFillSourceAndHopStart() {
        val out = MeshFrames.text("nord", 0, -1)
        val frame = ToRadio.ADAPTER.decode(out.bytes)
        val packet = frame.packet
        assertEquals(-1, packet?.to)
        assertEquals(0, packet?.channel)
        assertEquals(0, packet?.from)
        assertEquals(0, packet?.hop_start)
        assertEquals(3, packet?.hop_limit)
        assertEquals(PortNum.TEXT_MESSAGE_APP, packet?.decoded?.portnum)
        assertEquals("nord", packet?.decoded?.payload?.utf8())
        assertEquals(true, packet?.want_ack)
        assertEquals(out.packetId, packet?.id)
        assertTrue(out.packetId > 0)
        assertNull(frame.want_config_id)
    }

    @Test
    fun tacticalPacketUsesThePrivatePortAndTheChannelIndex() {
        val payload = byteArrayOf(0x06, 0x04, 0x00)
        val out = MeshFrames.tactical(payload, 0)
        val frame = ToRadio.ADAPTER.decode(out.bytes)
        val packet = frame.packet
        assertEquals(PortNum.PRIVATE_APP, packet?.decoded?.portnum)
        assertEquals(0, packet?.channel)
        assertEquals(0, packet?.from)
        assertEquals(0, packet?.hop_start)
        assertEquals(out.packetId, packet?.id)
        assertEquals(true, packet?.want_ack)
    }

    @Test
    fun telemetryBroadcastCanSkipMeshWantAck() {
        val payload = byteArrayOf(0x0A)
        val out = MeshFrames.tactical(payload, 1, wantAck = false)
        val packet = ToRadio.ADAPTER.decode(out.bytes).packet
        assertEquals(false, packet?.want_ack)
        assertEquals(1, packet?.channel)
    }
}
