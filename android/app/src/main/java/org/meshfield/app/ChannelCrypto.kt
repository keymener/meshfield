// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import java.security.GeneralSecurityException
import javax.crypto.Cipher
import javax.crypto.spec.IvParameterSpec
import javax.crypto.spec.SecretKeySpec
import org.meshtastic.proto.Data
import org.meshtastic.proto.PortNum

/**
 * Déchiffrement canal Meshtastic (AES-CTR). Le nœud récent refuse d'ouvrir un
 * message direct chiffré seulement par la clé du canal, et le livre encore
 * chiffré. La clé est déjà dans la configuration reçue au branchement.
 */
data class ChannelKey(val hash: Int, val key: ByteArray?)

object ChannelCrypto {
    private val DEFAULT_KEY = byteArrayOf(
        0xd4.toByte(), 0xf1.toByte(), 0xbb.toByte(), 0x3a, 0x20, 0x29, 0x07, 0x59,
        0xf0.toByte(), 0xbc.toByte(), 0xff.toByte(), 0xab.toByte(), 0xcf.toByte(), 0x4e, 0x69, 0x01,
    )

    fun expand(psk: ByteArray): ByteArray? {
        if (psk.isEmpty() || (psk.size == 1 && psk[0] == 0.toByte())) return null
        if (psk.size == 1) {
            val index = psk[0].toInt() and 0xFF
            if (index == 0) return null
            val key = DEFAULT_KEY.copyOf()
            key[15] = (DEFAULT_KEY[15].toInt() + (index - 1)).toByte()
            return key
        }
        if (psk.size == 16 || psk.size == 32) return psk.copyOf()
        return null
    }

    /**
     * Hash canal Meshtastic (firmware `Channels::generateHash`) : XOR du nom UTF-8
     * puis XOR de la **clé étendue** (16/32 octets), pas du raccourci PSK 1 octet.
     * Un hash calculé sur le PSK brut ne matche pas `MeshPacket.channel` chiffré
     * et faisait jeter les objets reçus (filtre canal actif).
     */
    fun hash(name: String, rawPsk: ByteArray): Int {
        var code = 0
        for (byte in name.toByteArray(Charsets.UTF_8)) code = code xor (byte.toInt() and 0xFF)
        val key = expand(rawPsk)
        if (key != null) {
            for (byte in key) code = code xor (byte.toInt() and 0xFF)
        } else {
            for (byte in rawPsk) code = code xor (byte.toInt() and 0xFF)
        }
        return code and 0xFF
    }

    /**
     * Ramène `MeshPacket.channel` (hash RF **ou** index local) à un index connu.
     *
     * Le hash Primary défaut vaut souvent `2` : si on teste d'abord « raw ∈ indexes »
     * ou le repli `0..7`, un paquet Primary est lu comme canal 2 → filtre actif
     * (souvent 0) → drop **sans ACK** → le PC reste en retry.
     * Ordre : **hash connu d'abord**, puis index configuré, sinon −1.
     */
    fun resolveIndex(raw: Int, keys: Map<Int, ChannelKey>): Int {
        val hash = raw and 0xFF
        val byHash = keys.entries.firstOrNull { it.value.hash == hash }?.key
        if (byHash != null) return byHash
        if (raw in keys) return raw
        return -1
    }

    /**
     * Paquet déjà déchiffré par le nœud : `MeshPacket.channel` est l'index local,
     * pas le hash RF. Un hash qui vaut 0 ne doit pas voler le canal 0.
     */
    fun decodedIndex(raw: Int, keys: Map<Int, ChannelKey>): Int {
        if (raw in keys) return raw
        return resolveIndex(raw, keys)
    }

    fun open(cipher: ByteArray, from: Int, packetId: Int, keys: List<ByteArray?>): Data? {
        return openWithKey(cipher, from, packetId, keys)?.first
    }

    /** Comme [open], et renvoie aussi la clé qui a ouvert (pour retrouver l'index canal). */
    fun openWithKey(
        cipher: ByteArray,
        from: Int,
        packetId: Int,
        keys: List<ByteArray?>,
    ): Pair<Data, ByteArray?>? {
        if (cipher.isEmpty() || cipher.size > 255) return null
        for (key in keys) {
            val plain = if (key == null) cipher else decrypt(key, from, packetId, cipher) ?: continue
            val data = runCatching { Data.ADAPTER.decode(plain) }.getOrNull() ?: continue
            val port = data.portnum ?: continue
            if (port == PortNum.UNKNOWN_APP) continue
            if (data.payload == null) continue
            return data to key
        }
        return null
    }

    private fun decrypt(key: ByteArray, from: Int, packetId: Int, cipher: ByteArray): ByteArray? {
        return try {
            val aes = Cipher.getInstance("AES/CTR/NoPadding")
            aes.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), IvParameterSpec(nonce(from, packetId)))
            aes.doFinal(cipher)
        } catch (_: GeneralSecurityException) {
            null
        }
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
