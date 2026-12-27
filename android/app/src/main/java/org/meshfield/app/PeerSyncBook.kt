// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

/**
 * Statut sync objets tactiques (et Mission liée) par nœud distant.
 *
 * Envoyé = ce que le voisin a confirmé de *mes* objets.
 * Reçu = ce que j'attends / reçois de lui (récupération).
 */
class PeerSyncBook {
    private val status = HashMap<String, String>()
    private val matched = HashMap<String, Int>()
    private val total = HashMap<String, Int>()
    /** Objets émis déjà confirmés par ce voisin (ACK ou inventaire). Cumul, pas la dernière trame. */
    private val confirmed = HashMap<String, MutableSet<Pair<String, Int>>>()
    private val fetching = HashSet<String>()
    private val inboundGot = HashMap<String, Int>()
    private val inboundTotal = HashMap<String, Int>()
    private val inboundAnnounced = HashMap<String, Int>()
    private val inboundKeys = HashMap<String, MutableSet<Pair<String, Int>>>()
    private val truth = HashMap<String, String>()

    fun clear() {
        status.clear()
        matched.clear()
        total.clear()
        confirmed.clear()
        fetching.clear()
        inboundGot.clear()
        inboundTotal.clear()
        inboundAnnounced.clear()
        inboundKeys.clear()
        truth.clear()
    }

    fun counts(nodeId: String): Pair<Int, Int> = (matched[nodeId] ?: 0) to (total[nodeId] ?: 0)

    /** Statut Envoyé uniquement. */
    fun statusOf(nodeId: String): String = status[nodeId] ?: SyncCodes.UNKNOWN

    fun isFetching(nodeId: String): Boolean = nodeId in fetching

    fun sentLabel(nodeId: String): String {
        val state = statusOf(nodeId)
        val glyph = SYNC_GLYPH[state] ?: "·"
        return when (state) {
            SyncCodes.UNKNOWN -> I18n.t(R.string.peer_glyph_unknown, glyph)
            SyncCodes.IN_PROGRESS -> I18n.t(R.string.peer_sent_pending_qual, glyph)
            SyncCodes.COMPLETE -> I18n.t(R.string.peer_sent_complete_qual, glyph)
            else -> I18n.t(R.string.peer_glyph_partial, glyph)
        }
    }

    fun sentCompact(nodeId: String): String = sentLabel(nodeId)

    fun receivedCompact(nodeId: String): String {
        if (truthStatus(nodeId) == SyncCodes.TRUTH_ALIGNED) {
            return I18n.t(R.string.peer_recv_complete_qual, "●")
        }
        if (nodeId in fetching) {
            return I18n.t(R.string.peer_recv_pending_qual, "…")
        }
        val got = inboundGot[nodeId] ?: 0
        val want = inboundTotal[nodeId] ?: 0
        if (got <= 0 && want <= 0) return "—"
        return if (want > 0 && got >= want) {
            I18n.t(R.string.peer_recv_complete_qual, "●")
        } else {
            I18n.t(R.string.peer_recv_partial_qual, "◐")
        }
    }

    fun inboundCounts(nodeId: String): Pair<Int, Int> =
        (inboundGot[nodeId] ?: 0) to (inboundTotal[nodeId] ?: 0)

    fun sentTip(nodeId: String): String {
        val state = statusOf(nodeId)
        val got = matched[nodeId] ?: 0
        val all = total[nodeId] ?: 0
        return when (state) {
            SyncCodes.UNKNOWN -> I18n.t(R.string.peer_sent_inventory_missing)
            SyncCodes.IN_PROGRESS -> I18n.t(R.string.peer_sent_resend)
            SyncCodes.COMPLETE -> if (all == 0) {
                I18n.t(R.string.peer_sent_empty_store)
            } else {
                I18n.t(R.string.peer_sent_complete_tip)
            }
            else -> if (all > 0) {
                I18n.t(R.string.peer_sent_partial_count, got, all)
            } else {
                I18n.t(R.string.peer_sent_incomplete)
            }
        }
    }

    fun receivedTip(nodeId: String): String {
        if (truthStatus(nodeId) == SyncCodes.TRUTH_ALIGNED) {
            return I18n.t(R.string.peer_recv_complete_tip)
        }
        if (nodeId in fetching) {
            return I18n.t(R.string.peer_recv_waiting)
        }
        val got = inboundGot[nodeId] ?: 0
        val want = inboundTotal[nodeId] ?: 0
        if (got <= 0 && want <= 0) {
            return I18n.t(R.string.peer_recv_idle)
        }
        return if (want > 0 && got >= want) {
            I18n.t(R.string.peer_recv_complete_tip)
        } else {
            I18n.t(R.string.peer_recv_partial_tip)
        }
    }

    /** Rétrocompat hub : libellé Envoyé. */
    fun label(nodeId: String): String = sentLabel(nodeId)

    fun tip(nodeId: String): String = sentTip(nodeId)

    fun truthStatus(nodeId: String): String = truth[nodeId] ?: SyncCodes.TRUTH_UNKNOWN

    fun truthLabel(nodeId: String): String = when (truthStatus(nodeId)) {
        SyncCodes.TRUTH_ALIGNED -> I18n.t(R.string.peer_truth_aligned)
        SyncCodes.TRUTH_DIVERGED -> I18n.t(R.string.peer_truth_diverged)
        else -> I18n.t(R.string.peer_truth_unknown)
    }

    fun truthTip(nodeId: String): String = when (truthStatus(nodeId)) {
        SyncCodes.TRUTH_ALIGNED -> I18n.t(R.string.peer_truth_aligned_tip)
        SyncCodes.TRUTH_DIVERGED -> I18n.t(R.string.peer_truth_diverged_tip)
        else -> I18n.t(R.string.peer_truth_unknown_tip)
    }

    fun wipeTruth() {
        // Digest périmé + invalide COMPLETE d'un ancien digest / set vide.
        truth.clear()
        for ((nid, state) in status.entries.toList()) {
            if (state == SyncCodes.COMPLETE) status[nid] = SyncCodes.UNKNOWN
        }
    }

    fun meshAlignStatus(
        peerIds: Iterable<String>,
        hasOutbound: Boolean = false,
        transferInFlight: Boolean = false,
    ): String {
        val peers = peerIds.map { it.trim() }.filter { it.isNotBlank() }
        if (peers.isEmpty()) return SyncCodes.MESH_ALIGN_IDLE
        val truths = peers.map { truthStatus(it) }
        val statuses = peers.map { statusOf(it) }
        if (truths.any { it == SyncCodes.TRUTH_DIVERGED }) return SyncCodes.MESH_ALIGN_WAITING
        if (transferInFlight) return SyncCodes.MESH_ALIGN_WAITING
        // Comme colonne Sync nœud : digest frais gagne sur fetching stale (offer).
        if (truths.all { it == SyncCodes.TRUTH_ALIGNED }) return SyncCodes.MESH_ALIGN_ALIGNED
        if (peers.any { it in fetching }) return SyncCodes.MESH_ALIGN_WAITING
        if (hasOutbound) return SyncCodes.MESH_ALIGN_WAITING
        if (statuses.any { it == SyncCodes.IN_PROGRESS }) return SyncCodes.MESH_ALIGN_WAITING
        if (statuses.any { it == SyncCodes.PARTIAL }) return SyncCodes.MESH_ALIGN_WAITING
        if (statuses.all { it == SyncCodes.COMPLETE }) return SyncCodes.MESH_ALIGN_ALIGNED
        if (truths.zip(statuses).all { (tr, st) ->
                tr == SyncCodes.TRUTH_UNKNOWN && st == SyncCodes.UNKNOWN
            }
        ) {
            return SyncCodes.MESH_ALIGN_UNKNOWN
        }
        return SyncCodes.MESH_ALIGN_WAITING
    }

    fun meshAlignLabel(
        peerIds: Iterable<String>,
        hasOutbound: Boolean = false,
        transferInFlight: Boolean = false,
    ): String =
        when (meshAlignStatus(peerIds, hasOutbound, transferInFlight)) {
            SyncCodes.MESH_ALIGN_ALIGNED -> I18n.t(R.string.mesh_align_ok)
            SyncCodes.MESH_ALIGN_WAITING -> I18n.t(R.string.mesh_align_wait)
            SyncCodes.MESH_ALIGN_UNKNOWN -> I18n.t(R.string.mesh_align_unknown)
            else -> I18n.t(R.string.mesh_align_idle)
        }

    fun meshAlignTip(
        peerIds: Iterable<String>,
        hasOutbound: Boolean = false,
        transferInFlight: Boolean = false,
    ): String =
        when (meshAlignStatus(peerIds, hasOutbound, transferInFlight)) {
            SyncCodes.MESH_ALIGN_ALIGNED -> I18n.t(R.string.mesh_align_ok_tip)
            SyncCodes.MESH_ALIGN_WAITING -> I18n.t(R.string.mesh_align_wait_tip)
            SyncCodes.MESH_ALIGN_UNKNOWN -> I18n.t(R.string.mesh_align_unknown_tip)
            else -> I18n.t(R.string.mesh_align_idle_tip)
        }

    fun peerChannelSyncStatus(nodeId: String): String {
        if (nodeId.isBlank()) return SyncCodes.MESH_ALIGN_UNKNOWN
        val truth = truthStatus(nodeId)
        val state = statusOf(nodeId)
        if (truth == SyncCodes.TRUTH_ALIGNED) return SyncCodes.MESH_ALIGN_ALIGNED
        if (truth == SyncCodes.TRUTH_DIVERGED) return SyncCodes.MESH_ALIGN_WAITING
        if (nodeId in fetching) return SyncCodes.MESH_ALIGN_WAITING
        if (state == SyncCodes.IN_PROGRESS || state == SyncCodes.PARTIAL) return SyncCodes.MESH_ALIGN_WAITING
        if (state == SyncCodes.COMPLETE) return SyncCodes.MESH_ALIGN_ALIGNED
        return SyncCodes.MESH_ALIGN_UNKNOWN
    }

    fun peerChannelSyncLabel(nodeId: String): String = when (peerChannelSyncStatus(nodeId)) {
        SyncCodes.MESH_ALIGN_ALIGNED -> I18n.t(R.string.peer_channel_sync_ok)
        SyncCodes.MESH_ALIGN_WAITING -> I18n.t(R.string.peer_channel_sync_wait)
        else -> I18n.t(R.string.peer_channel_sync_unknown)
    }

    fun peerChannelSyncTip(nodeId: String): String = when (peerChannelSyncStatus(nodeId)) {
        SyncCodes.MESH_ALIGN_ALIGNED -> I18n.t(R.string.peer_channel_sync_ok_tip)
        SyncCodes.MESH_ALIGN_WAITING -> I18n.t(R.string.peer_channel_sync_wait_tip)
        else -> I18n.t(R.string.peer_channel_sync_unknown_tip)
    }

    fun noteTruth(
        nodeId: String,
        remote: TruthDigest,
        local: TruthDigest,
        localObjects: List<TacticalObject>,
    ): String {
        if (nodeId.isBlank()) return SyncCodes.TRUTH_UNKNOWN
        if (remote.campaignId.isBlank() || local.campaignId.isBlank() || remote.campaignId != local.campaignId) {
            return SyncCodes.TRUTH_UNKNOWN
        }
        val same = remote.setCrc == local.setCrc &&
            remote.tombCrc == local.tombCrc &&
            remote.aliveCount == local.aliveCount &&
            remote.tombCount == local.tombCount
        if (same) {
            truth[nodeId] = SyncCodes.TRUTH_ALIGNED
            // Set identique → fin de récupération pour ce pair (offer stale).
            fetching.remove(nodeId)
            val match = authoredInventoryMatch(emptyList(), localObjects)
            if (match.all == 0) {
                confirmed[nodeId] = HashSet()
                applyOutbound(nodeId, SyncCodes.COMPLETE, 0, 0)
            } else {
                confirmed[nodeId] = HashSet(match.keysLive)
                applyOutbound(nodeId, SyncCodes.COMPLETE, match.all, match.all)
            }
            return SyncCodes.TRUTH_ALIGNED
        }
        truth[nodeId] = SyncCodes.TRUTH_DIVERGED
        return SyncCodes.TRUTH_DIVERGED
    }

    fun noteInventory(nodeId: String, remoteItems: List<InventoryItem>, localObjects: List<TacticalObject>): String {
        if (nodeId.isBlank()) return SyncCodes.UNKNOWN
        val match = authoredInventoryMatch(remoteItems, localObjects)
        if (match.all == 0) {
            confirmed[nodeId] = HashSet()
            applyOutbound(nodeId, SyncCodes.COMPLETE, 0, 0)
            return SyncCodes.COMPLETE
        }
        confirmed.getOrPut(nodeId) { HashSet() }.addAll(match.keys)
        val state = recompute(nodeId, localObjects)
        if (state == SyncCodes.UNKNOWN) {
            applyOutbound(nodeId, SyncCodes.PARTIAL, 0, match.all)
            return SyncCodes.PARTIAL
        }
        return state
    }

    /** Un ACK affichage confirme un objet émis. Il s'ajoute au cumul. */
    fun noteAck(nodeId: String, kind: String, objectId: Int, localObjects: List<TacticalObject>): String {
        if (nodeId.isBlank() || kind.isBlank()) return SyncCodes.UNKNOWN
        if (authoredInventoryMatch(emptyList(), localObjects).all == 0) {
            confirmed[nodeId] = HashSet()
            applyOutbound(nodeId, SyncCodes.COMPLETE, 0, 0)
            return SyncCodes.COMPLETE
        }
        confirmed.getOrPut(nodeId) { HashSet() }.add(kind to objectId)
        return recompute(nodeId, localObjects)
    }

    fun noteHeal(nodeId: String) {
        if (nodeId.isBlank()) return
        val all = total[nodeId] ?: 0
        if (all <= 0 && statusOf(nodeId) == SyncCodes.COMPLETE) return
        if (statusOf(nodeId) == SyncCodes.PARTIAL || statusOf(nodeId) == SyncCodes.UNKNOWN) {
            status[nodeId] = SyncCodes.IN_PROGRESS
        }
    }

    /** Objet reçu de ce voisin. Un tombstone le retire. Hors récupération, Reçu bouge quand même. */
    fun noteReceived(nodeId: String, kind: String, objectId: Int, deleted: Boolean = false) {
        if (nodeId.isBlank() || kind.isBlank()) return
        val keys = inboundKeys.getOrPut(nodeId) { HashSet() }
        val key = kind to objectId
        if (deleted) keys.remove(key) else keys.add(key)
        publishInbound(nodeId, keys.size)
    }

    fun noteOffer(nodeId: String, sending: Int, got: Int = 0) {
        if (nodeId.isBlank()) return
        val stored = inboundKeys[nodeId]?.size ?: 0
        val have = maxOf(got.coerceAtLeast(0), stored)
        val announced = maxOf(sending.coerceAtLeast(0), have)
        inboundAnnounced[nodeId] = announced
        inboundGot[nodeId] = have
        inboundTotal[nodeId] = announced
        if (nodeId in fetching || announced > have) {
            fetching.add(nodeId)
            return
        }
        if (statusOf(nodeId) == SyncCodes.UNKNOWN) {
            applyOutbound(nodeId, SyncCodes.COMPLETE, 0, 0)
        }
    }

    fun noteFetchStart(nodeIds: Iterable<String>) {
        for (raw in nodeIds) {
            if (raw.isBlank()) continue
            fetching.add(raw)
            inboundGot.putIfAbsent(raw, 0)
            inboundTotal.putIfAbsent(raw, 0)
        }
    }

    fun noteFetchDone() {
        fetching.clear()
    }

    fun markEmpty() {
        val ids = status.keys.toList()
        confirmed.clear()
        fetching.clear()
        inboundGot.clear()
        inboundTotal.clear()
        inboundAnnounced.clear()
        inboundKeys.clear()
        truth.clear()
        for (nid in ids) {
            applyOutbound(nid, SyncCodes.COMPLETE, 0, 0)
        }
    }

    /** Après émission : réaligne Envoyé sur les objets vivants, sans oublier les ACK déjà reçus. */
    fun realignOutbound(localObjects: List<TacticalObject>) {
        if (authoredInventoryMatch(emptyList(), localObjects).all == 0) {
            markEmpty()
            return
        }
        for (nid in status.keys.toList()) {
            recompute(nid, localObjects)
        }
    }

    private fun recompute(nodeId: String, localObjects: List<TacticalObject>): String {
        val match = authoredInventoryMatch(emptyList(), localObjects)
        if (match.all == 0) {
            confirmed[nodeId] = HashSet()
            applyOutbound(nodeId, SyncCodes.COMPLETE, 0, 0)
            return SyncCodes.COMPLETE
        }
        val held = confirmed[nodeId].orEmpty()
        val got = match.keysLive.count { it in held }
        val state = when {
            got >= match.all -> SyncCodes.COMPLETE
            got > 0 -> SyncCodes.PARTIAL
            statusOf(nodeId) != SyncCodes.UNKNOWN -> SyncCodes.PARTIAL
            else -> SyncCodes.UNKNOWN
        }
        applyOutbound(nodeId, state, got, match.all)
        return state
    }

    private fun applyOutbound(nodeId: String, state: String, got: Int, all: Int) {
        status[nodeId] = state
        matched[nodeId] = got
        total[nodeId] = all
    }

    private fun publishInbound(nodeId: String, got: Int) {
        val announced = inboundAnnounced[nodeId] ?: 0
        inboundGot[nodeId] = got
        inboundTotal[nodeId] = maxOf(announced, got)
    }

    companion object {
        private val SYNC_GLYPH = mapOf(
            SyncCodes.COMPLETE to "●",
            SyncCodes.PARTIAL to "◐",
            SyncCodes.IN_PROGRESS to "…",
            SyncCodes.UNKNOWN to "·",
        )

        data class OutboundMatch(
            val state: String,
            val got: Int,
            val all: Int,
            val keys: Set<Pair<String, Int>>,
            val keysLive: Set<Pair<String, Int>>,
        )

        fun authoredInventoryMatch(
            remoteItems: List<InventoryItem>,
            localObjects: List<TacticalObject>,
        ): OutboundMatch {
            val remote = remoteItems.associate { (it.kind to it.objectId) to (it.crc and 0xFFFFFFFFL) }
            val matched = HashSet<Pair<String, Int>>()
            val live = HashSet<Pair<String, Int>>()
            for (obj in localObjects) {
                if (obj.direction != "out" || obj.deleted) continue
                val payload = runCatching { TacticalCodec.encodeStored(obj) }.getOrNull() ?: continue
                val key = obj.kind to obj.objectId
                live.add(key)
                // Inventory frames carry crc24: compare against the truncated local crc.
                if (remote[key] == TacticalCodec.crc24(TacticalCodec.crc32(payload))) {
                    matched.add(key)
                }
            }
            val authored = live.size
            val got = matched.size
            val state = when {
                authored == 0 -> SyncCodes.COMPLETE
                got >= authored -> SyncCodes.COMPLETE
                else -> SyncCodes.PARTIAL
            }
            return OutboundMatch(state, got, authored, matched, live)
        }
    }
}