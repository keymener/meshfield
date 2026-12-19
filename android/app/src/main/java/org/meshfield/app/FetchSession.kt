// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

/** Bilan d'une récupération : reçu contre annoncé, puis Complet ou Partiel. */
class FetchSession(known: List<Pair<String, String>>, now: Long) {
    val known = known.map { it.first to it.second.take(TacticalCodec.SHORT_MAX) }
    private val deadline = now + TacticalCodec.FETCH_DEADLINE_MS
    private val repeatAt = now + TacticalCodec.FETCH_REPEAT_MS
    private var repeated = false
    val offers = HashMap<String, OfferState>()
    private val early = HashMap<String, Int>()

    data class OfferState(val short: String, val sending: Int, var got: Int)

    fun onOffer(nodeId: String, short: String, sending: Int) {
        val knownIds = known.map { it.first }.toSet()
        if (knownIds.isNotEmpty() && nodeId !in knownIds) return
        val current = offers[nodeId]
        val got = current?.got ?: early.remove(nodeId) ?: 0
        var label = short.take(TacticalCodec.SHORT_MAX)
        if (label.isBlank()) label = known.firstOrNull { it.first == nodeId }?.second.orEmpty()
        val count = sending.coerceAtLeast(0)
        offers[nodeId] = OfferState(
            short = label.ifBlank { nodeId.takeLast(TacticalCodec.SHORT_MAX) },
            sending = count,
            got = got.coerceAtMost(count),
        )
    }

    fun onObject(nodeId: String) {
        val knownIds = known.map { it.first }.toSet()
        if (knownIds.isNotEmpty() && nodeId !in knownIds) return
        val item = offers[nodeId]
        if (item == null) {
            early[nodeId] = (early[nodeId] ?: 0) + 1
            return
        }
        if (item.got < item.sending) item.got += 1
    }

    fun repeatDue(now: Long): Boolean {
        if (repeated || now < repeatAt) return false
        repeated = true
        return true
    }

    fun line(): String {
        if (offers.isEmpty()) return I18n.t(R.string.fetch_waiting_nodes)
        val announced = offers.values.sumOf { it.sending }
        val got = offers.values.sumOf { it.got }
        val parts = ArrayList<String>()
        parts.add(I18n.t(R.string.fetch_objects_received, got, announced))
        for ((nodeId, short) in known) {
            val item = offers[nodeId] ?: continue
            val label = item.short.ifBlank { short.ifBlank { nodeId.takeLast(TacticalCodec.SHORT_MAX) } }
            val left = item.sending - item.got
            parts.add(
                if (left <= 0) I18n.t(R.string.fetch_node_up_to_date, label)
                else I18n.t(R.string.fetch_node_remaining, label, left)
            )
        }
        return parts.joinToString(" · ")
    }

    fun verdict(now: Long): String? {
        val knownIds = known.map { it.first }.toSet()
        val missing = known.filter { it.first !in offers }.map { it.second.ifBlank { it.first.takeLast(4) } }
        val behind = offers.entries
            .filter { it.key in knownIds && it.value.got < it.value.sending }
            .map { it.value.short }
        if (missing.isEmpty() && behind.isEmpty() && (known.isNotEmpty() || offers.isNotEmpty())) {
            return I18n.t(R.string.fetch_complete)
        }
        if (now < deadline) return null
        if (missing.isEmpty() && behind.isEmpty()) return I18n.t(R.string.fetch_complete)
        val names = LinkedHashSet<String>()
        names.addAll(missing)
        names.addAll(behind)
        names.remove("")
        return if (names.isEmpty()) {
            I18n.t(R.string.fetch_partial)
        } else {
            I18n.t(R.string.fetch_partial_named, I18n.t(R.string.fetch_partial), names.joinToString(", "))
        }
    }
}