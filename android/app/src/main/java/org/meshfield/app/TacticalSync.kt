// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.os.SystemClock

/**
 * Même cadence que le poste PC : trois essais espacés de 20 s,
 * puis rattrapage quand l'autre poste envoie son inventaire.
 *
 * Invariant : jamais de rafale mesh — au plus [TacticalCodec.HEAL_IMMEDIATE]
 * paquet(s) immédiat(s) ; le reste de heal/catch est espacé par [TacticalCodec.HEAL_GAP_MS]
 * (vivants avant tombstones).
 */
class TacticalSync {
    private data class Pending(
        val payload: ByteArray,
        val crc: Long,
        val channel: Int,
        var attempts: Int,
        var acked: Boolean,
        var nextAt: Long,
    )

    private data class Gap(val payload: ByteArray, val channel: Int, val key: Pair<String, Int>)

    private val pending = HashMap<Pair<String, Int>, Pending>()
    private val ackSent = HashMap<Triple<String, Int, Long>, Long>()
    private val sentAt = HashMap<Pair<String, Int>, Long>()
    private val heal = ArrayList<Gap>()
    private var healAt = 0L
    private val catchUp = ArrayList<Gap>()
    private var catchAt = 0L
    private var lastOffer: ByteArray? = null
    private var inventoryAt = 0L
    private var channel = 0
    private var txHoldUntil = 0L
    private var nextTxAt = 0L
    private var profile: RadioProfile = RadioQuota.DEFAULT

    /** Applique région + modem lus sur le nœud local (pas le pair). */
    fun setLocalRadio(region: String?, modem: String?): RadioProfile {
        profile = RadioQuota.resolveProfile(region, modem)
        return profile
    }

    fun radioProfile(): RadioProfile = profile

    fun noteTx(now: Long) {
        nextTxAt = now + profile.minTxIntervalMs
    }

    /**
     * Pause TX après DUTY_CYCLE_LIMIT ; durée = hold du profil local.
     * Chaque appel réarme depuis *maintenant*.
     */
    fun noteDutyCycle(now: Long): Long {
        val until = now + profile.dutyHoldMs
        txHoldUntil = until
        nextTxAt = maxOf(nextTxAt, until)
        for (item in pending.values) {
            if (item.acked) continue
            if (item.nextAt < until) item.nextAt = until
        }
        if (healAt < until) healAt = until
        if (catchAt < until) catchAt = until
        if (inventoryAt < until) inventoryAt = until
        lastOffer = null
        return until
    }

    fun txHeld(now: Long): Boolean = now < txHoldUntil

    fun txHoldRemaining(now: Long): Long = maxOf(0L, txHoldUntil - now)

    fun txIntervalRemaining(now: Long): Long = maxOf(0L, nextTxAt - now)

    fun canEmit(now: Long): Boolean {
        if (now < txHoldUntil) return false
        return now >= nextTxAt
    }

    fun saturationState(now: Long): String = when {
        now < txHoldUntil -> RadioQuota.SATURATION_HELD
        now < nextTxAt -> RadioQuota.SATURATION_DEFERRED
        else -> RadioQuota.SATURATION_OK
    }

    fun track(kind: String, objectId: Int, payload: ByteArray, channel: Int, sent: Boolean, now: Long) {
        this.channel = channel
        val readyAt = if (sent) now else maxOf(now, txHoldUntil, nextTxAt)
        pending[kind to objectId] = Pending(
            payload = payload,
            crc = TacticalCodec.crc32(payload),
            channel = channel,
            attempts = if (sent) 1 else 0,
            acked = false,
            nextAt = readyAt + if (sent) TacticalCodec.RETRY_AFTER_MS else 0L,
        )
    }

    fun status(kind: String, objectId: Int, now: Long): String {
        val item = pending[kind to objectId] ?: return ""
        if (item.acked) return SyncCodes.DISPLAYED
        if (item.attempts >= TacticalCodec.MAX_ATTEMPTS) return SyncCodes.UNCONFIRMED
        if (saturationState(now) != RadioQuota.SATURATION_OK && item.attempts == 0) {
            return SyncCodes.QUOTA
        }
        if (txHeld(now)) return SyncCodes.QUOTA
        return SyncCodes.PENDING
    }

    /**
     * Voisin vivant : rend dus les pending non ACK.
     * Aucun TX ici — le tic (~5 s) envoie au plus 1 paquet (`due(limit=1)`).
     */
    fun nudgeUnacked(now: Long): Int {
        val target = maxOf(now, txHoldUntil, nextTxAt)
        var count = 0
        for (item in pending.values) {
            if (item.acked) continue
            item.nextAt = target
            count += 1
        }
        return count
    }

    fun due(now: Long, limit: Int? = null): List<Pair<ByteArray, Int>> {
        if (!canEmit(now)) return emptyList()
        val ready = ArrayList<Pair<ByteArray, Int>>()
        val rows = pending.values.sortedBy { if (payloadDeleted(it.payload)) 1 else 0 }
        for (item in rows) {
            if (limit != null && ready.size >= limit) break
            if (item.acked) continue
            if (item.nextAt > now) continue
            if (item.attempts >= TacticalCodec.MAX_ATTEMPTS) {
                item.nextAt = now + TacticalCodec.RESEND_COOLDOWN_MS
                ready.add(item.payload to item.channel)
                continue
            }
            item.attempts += 1
            item.nextAt = now + TacticalCodec.RETRY_AFTER_MS
            ready.add(item.payload to item.channel)
        }
        return ready
    }

    fun onAck(kind: String, objectId: Int, crc: Long): Boolean {
        val item = pending[kind to objectId] ?: return false
        if (item.acked || item.crc != crc) return false
        item.acked = true
        return true
    }

    /** Objets de la file déjà acquittés : kind, id, crc. */
    fun ackedMarks(): List<Triple<String, Int, Long>> = pending.mapNotNull { (key, item) ->
        if (!item.acked) null else Triple(key.first, key.second, item.crc)
    }

    /** Digest aligné : stop retry ACK (le set est déjà chez le pair). */
    fun confirmAllPending(): Int {
        var count = 0
        for (item in pending.values) {
            if (item.acked) continue
            item.acked = true
            count += 1
        }
        return count
    }

    fun ackFor(kind: String, objectId: Int, crc: Long, now: Long): ByteArray? {
        val key = Triple(kind, objectId, crc)
        val last = ackSent[key]
        if (last != null && now - last < TacticalCodec.ACK_GAP_MS) return null
        ackSent[key] = now
        return TacticalCodec.encodeAck(kind, objectId, crc)
    }

    fun armInventory(now: Long, delayMs: Long) {
        inventoryAt = now + delayMs
    }

    fun inventoryDue(now: Long): Boolean {
        if (!canEmit(now)) return false
        if (now < inventoryAt) return false
        inventoryAt = now + TacticalCodec.INVENTORY_EVERY_MS
        return true
    }

    fun drop(kind: String, objectId: Int) {
        val key = kind to objectId
        pending.remove(key)
        heal.removeAll { it.key == key }
        catchUp.removeAll { it.key == key }
    }

    fun clearOutbound() {
        pending.clear()
        heal.clear()
        catchUp.clear()
        sentAt.clear()
        ackSent.clear()
        lastOffer = null
        healAt = 0L
        catchAt = 0L
        txHoldUntil = 0L
        nextTxAt = 0L
        inventoryAt = SystemClock.elapsedRealtime() + 30_000L
    }

    /**
     * Travail d'envoi réel : pending **non acquittés** + files heal/catch-up.
     * Les objets acquittés restent dans pending pour le statut UI « Envoyé » mais
     * ne doivent plus bloquer les poussées automatiques (bug : push jamais tiré).
     */
    fun hasOutbound(): Boolean = pending.values.any { !it.acked } || heal.isNotEmpty() || catchUp.isNotEmpty()

    /** Heal / catch-up encore en file (ignore les seuls pending ACK). */
    fun hasCatchupInFlight(): Boolean = heal.isNotEmpty() || catchUp.isNotEmpty()

    /**
     * Aligne tous les renvois en file sur le canal actif : après un changement de
     * canal, plus aucun renvoi ne part sur l'ancien canal (paquets invisibles pour
     * les pairs restés sur le nouveau, acquittements jamais reçus, file jamais vide).
     */
    fun remapChannel(newChannel: Int) {
        channel = newChannel
        for (entry in pending.entries) {
            if (entry.value.channel != newChannel) {
                entry.setValue(entry.value.copy(channel = newChannel))
            }
        }
        remapGaps(heal, newChannel)
        remapGaps(catchUp, newChannel)
    }

    private fun remapGaps(queue: ArrayList<Gap>, newChannel: Int) {
        for (i in queue.indices) {
            val gap = queue[i]
            if (gap.channel != newChannel) queue[i] = gap.copy(channel = newChannel)
        }
    }

    private fun tombstoneConfirmed(key: Pair<String, Int>, crc: Long): Boolean {
        val item = pending[key] ?: return false
        return item.acked && item.crc == crc
    }

    private fun payloadDeleted(payload: ByteArray): Boolean {
        val frame = TacticalCodec.inspect(payload)
        return frame is TacticalFrame.Object && frame.item.deleted
    }

    fun catchUp(since: Long, localObjects: List<TacticalObject>, channel: Int, now: Long): List<Pair<ByteArray, Int>> {
        val cutoff = since and 0xffffffffL
        val living = ArrayList<Gap>()
        val tombs = ArrayList<Gap>()
        for (obj in localObjects) {
            if (cutoff != 0L && (obj.updatedAt == 0L || obj.updatedAt <= cutoff)) continue
            val payload = runCatching { TacticalCodec.encodeStored(obj) }.getOrNull() ?: continue
            val key = obj.kind to obj.objectId
            val crc = TacticalCodec.crc32(payload)
            if (obj.deleted && tombstoneConfirmed(key, crc)) continue
            val gap = Gap(payload, channel, key)
            if (obj.deleted) tombs.add(gap) else living.add(gap)
        }
        val gap = living + tombs
        lastOffer = TacticalCodec.encodeOffer(gap.size, gap.size)
        catchUp.clear()
        catchUp.addAll(gap.drop(TacticalCodec.HEAL_IMMEDIATE))
        // Suite résiduelle : pause HEAL_GAP (pas de rafale au rythme du seul tic 5 s).
        catchAt = now + TacticalCodec.HEAL_GAP_MS
        return gap.take(TacticalCodec.HEAL_IMMEDIATE).map { it.payload to it.channel }
    }

    fun takeOffer(): ByteArray? {
        val offer = lastOffer
        lastOffer = null
        return offer
    }

    /**
     * Réinjecte des heals différés (ex. après offer) dans la file unique [heal].
     * Évite une seconde file UI (`healRest`) qui doublonnait le pacing.
     */
    fun deferHeal(pieces: List<Pair<ByteArray, Int>>, now: Long) {
        val rows = ArrayList<Gap>()
        for ((payload, channel) in pieces) {
            val frame = TacticalCodec.inspect(payload) as? TacticalFrame.Object ?: continue
            rows.add(Gap(payload, channel, frame.item.kind to frame.item.objectId))
        }
        if (rows.isEmpty()) return
        heal.addAll(0, rows)
        // Dispo au prochain healDue (sous canEmit / tic), sans attendre HEAL_GAP.
        healAt = if (healAt == 0L) now else minOf(healAt, now)
    }

    fun healDue(now: Long, limit: Int? = null): List<Pair<ByteArray, Int>> {
        if (!canEmit(now)) return emptyList()
        val queue = when {
            heal.isNotEmpty() && now >= healAt -> heal
            catchUp.isNotEmpty() && now >= catchAt -> catchUp
            else -> return emptyList()
        }
        queue.sortBy { if (payloadDeleted(it.payload)) 1 else 0 }
        val cap = when (limit) {
            null -> TacticalCodec.HEAL_IMMEDIATE
            else -> limit.coerceIn(0, TacticalCodec.INVENTORY_HEAL_LIMIT)
        }
        if (cap <= 0) return emptyList()
        val batch = queue.take(cap)
        repeat(batch.size) { queue.removeAt(0) }
        if (queue === heal) {
            healAt = now + TacticalCodec.HEAL_GAP_MS
        } else {
            catchAt = now + TacticalCodec.HEAL_GAP_MS
        }
        val ready = ArrayList<Pair<ByteArray, Int>>()
        for (gap in batch) {
            val crc = TacticalCodec.crc32(gap.payload)
            if (payloadDeleted(gap.payload) && tombstoneConfirmed(gap.key, crc)) continue
            val existing = pending[gap.key]
            // catch-up (sync_req) : renvoyer même si un ACK passé — le demandeur a perdu l'objet.
            if (queue !== catchUp && existing != null && existing.acked && existing.crc == crc) continue
            sentAt[gap.key] = now
            pending[gap.key] = Pending(
                gap.payload,
                crc,
                gap.channel,
                1,
                false,
                now + TacticalCodec.RETRY_AFTER_MS,
            )
            ready.add(gap.payload to gap.channel)
        }
        return ready
    }

    fun missing(
        remoteItems: List<InventoryItem>,
        localObjects: List<TacticalObject>,
        now: Long,
    ): Pair<List<Pair<ByteArray, Int>>, List<Pair<String, Int>>> {
        val remote = remoteItems.associate { (it.kind to it.objectId) to it.crc }
        val resend = ArrayList<Pair<ByteArray, Int>>()
        val confirmed = ArrayList<Pair<String, Int>>()
        val living = ArrayList<Gap>()
        val tombs = ArrayList<Gap>()
        var authored = 0
        for (obj in localObjects) {
            // Vivants : out *et* in (copie reçue) — sinon Récupérer ne soigne rien
            // quand le pair n'a que des direction=in. Tombstones : seulement les nôtres.
            if (obj.direction != "out" && obj.deleted) continue
            val payload = runCatching { TacticalCodec.encodeStored(obj) }.getOrNull() ?: continue
            authored += 1
            val crc = TacticalCodec.crc32(payload)
            val key = obj.kind to obj.objectId
            // Inventory frames carry crc24: compare against the truncated local crc.
            if (remote[key] == TacticalCodec.crc24(crc)) {
                val item = pending[key]
                if (item == null || item.crc != crc) {
                    pending[key] = Pending(payload, crc, channel, 1, true, now)
                    confirmed.add(key)
                } else if (!item.acked) {
                    item.acked = true
                    confirmed.add(key)
                }
                if (obj.deleted) {
                    heal.removeAll { it.key == key }
                    catchUp.removeAll { it.key == key }
                }
                continue
            }
            if (obj.deleted && tombstoneConfirmed(key, crc)) continue
            val item = pending[key]
            val gap = Gap(payload, item?.channel ?: channel, key)
            if (obj.deleted) tombs.add(gap) else living.add(gap)
        }
        val gap = living + tombs
        heal.clear()
        heal.addAll(gap.drop(TacticalCodec.HEAL_IMMEDIATE))
        // Suite résiduelle espacée (HEAL_GAP) ; l'immédiat part via TX ou deferHeal.
        healAt = now + TacticalCodec.HEAL_GAP_MS
        lastOffer = TacticalCodec.encodeOffer(gap.size, authored)
        for (piece in gap.take(TacticalCodec.HEAL_IMMEDIATE)) {
            val crc = TacticalCodec.crc32(piece.payload)
            val item = pending[piece.key]
            if (item == null || item.crc != crc) {
                pending[piece.key] = Pending(
                    piece.payload,
                    crc,
                    piece.channel,
                    1,
                    false,
                    now + TacticalCodec.RETRY_AFTER_MS,
                )
            } else {
                item.nextAt = now + TacticalCodec.RETRY_AFTER_MS
                if (item.attempts < TacticalCodec.MAX_ATTEMPTS) item.attempts += 1
            }
            sentAt[piece.key] = now
            resend.add(piece.payload to piece.channel)
        }
        return resend to confirmed
    }
}

/** File radio d'abord. Sinon l'ACK disque si l'empreinte de l'objet n'a pas changé. */
fun rememberedSync(live: String, savedCrc: Long?, currentCrc: Long?): String {
    if (live.isNotEmpty()) return live
    if (
        savedCrc != null &&
        currentCrc != null &&
        (savedCrc and 0xFFFFFFFFL) == (currentCrc and 0xFFFFFFFFL)
    ) {
        return SyncCodes.DISPLAYED
    }
    return SyncCodes.STORED
}
