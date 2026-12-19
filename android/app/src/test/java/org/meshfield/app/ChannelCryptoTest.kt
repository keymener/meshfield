// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import javax.crypto.Cipher
import javax.crypto.spec.IvParameterSpec
import javax.crypto.spec.SecretKeySpec
import okio.ByteString.Companion.toByteString
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import org.meshtastic.proto.Data
import org.meshtastic.proto.PortNum

class ChannelCryptoTest {
    @Test
    fun defaultChannelKeyAndHashMatchTheFirmware() {
        val key = ChannelCrypto.expand(byteArrayOf(1))
        assertEquals(16, key?.size)
        assertEquals(0x01, key!![15].toInt() and 0xFF)
        // Firmware xor de la clé étendue (pas du raccourci 0x01) → hash 2 pour Primary sans nom.
        assertEquals(2, ChannelCrypto.hash("", byteArrayOf(1)))
        val shifted = ChannelCrypto.expand(byteArrayOf(2))
        assertEquals(0x02, shifted!![15].toInt() and 0xFF)
        assertEquals(1, ChannelCrypto.hash("", byteArrayOf(2))) // last byte 0x02 → hash 1
        assertEquals(8, ChannelCrypto.hash("LongFast", byteArrayOf(1)))
        assertNull(ChannelCrypto.expand(byteArrayOf(0)))
    }

    @Test
    fun resolveIndexPrefersHashOverNumericCollision() {
        // Primary index 0, hash firmware = 2. Un canal 2 peut aussi exister.
        val keys = mapOf(
            0 to ChannelKey(hash = 2, key = ChannelCrypto.expand(byteArrayOf(1))),
            2 to ChannelKey(hash = 8, key = ChannelCrypto.expand(byteArrayOf(1))),
        )
        // Paquet RF avec channel=hash Primary → index 0, pas le canal 2.
        assertEquals(0, ChannelCrypto.resolveIndex(2, keys))
        assertEquals(2, ChannelCrypto.resolveIndex(8, keys))
        assertEquals(0, ChannelCrypto.resolveIndex(0, keys))
        assertEquals(-1, ChannelCrypto.resolveIndex(5, keys))
        assertEquals(-1, ChannelCrypto.resolveIndex(5, emptyMap()))
    }

    @Test
    fun decodedPacketKeepsChannelIndexWhenAHashIsZero() {
        val keys = mapOf(
            0 to ChannelKey(hash = 2, key = ChannelCrypto.expand(byteArrayOf(1))),
            3 to ChannelKey(hash = 0, key = byteArrayOf(9)),
        )
        assertEquals(3, ChannelCrypto.resolveIndex(0, keys))
        assertEquals(0, ChannelCrypto.decodedIndex(0, keys))
        assertEquals(0, ChannelCrypto.decodedIndex(2, keys))
    }

    @Test
    fun opensADirectMessageTheNodeLeftEncrypted() {
        val key = ChannelCrypto.expand(byteArrayOf(1))!!
        val from = 0x12abcdef
        val packetId = 0x01020304
        val plain = Data.ADAPTER.encode(
            Data.Builder()
                .portnum(PortNum.TEXT_MESSAGE_APP)
                .payload("nord".encodeToByteArray().toByteString())
                .build(),
        )
        val cipher = Cipher.getInstance("AES/CTR/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"), IvParameterSpec(nonce(from, packetId)))
        val sealed = cipher.doFinal(plain)
        val opened = ChannelCrypto.open(sealed, from, packetId, listOf(key))
        assertEquals(PortNum.TEXT_MESSAGE_APP, opened?.portnum)
        assertEquals("nord", opened?.payload?.utf8())
        assertNull(ChannelCrypto.open(sealed, from, packetId, listOf(ChannelCrypto.expand(byteArrayOf(3)))))
    }

    private fun nonce(from: Int, packetId: Int): ByteArray {
        val out = ByteArray(16)
        val id = packetId.toLong() and 0xffffffffL
        val sender = from.toLong() and 0xffffffffL
        for (shift in 0..3) {
            out[shift] = ((id shr (8 * shift)) and 0xff).toByte()
            out[8 + shift] = ((sender shr (8 * shift)) and 0xff).toByte()
        }
        return out
    }
}
