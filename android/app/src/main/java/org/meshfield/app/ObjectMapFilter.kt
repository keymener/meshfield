// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

/**
 * Filtre d’affichage carte des objets de la campagne active.
 * Caché = retiré de la carte (pas une suppression store).
 */
data class ObjectMapFilter(
    /** Clés `kind:objectId` masquées une à une. */
    val hiddenKeys: Set<String> = emptySet(),
    /** Types masqués en bloc (`waypoint`, `polygon`, `route`). */
    val hiddenKinds: Set<String> = emptySet(),
) {
    fun keyOf(kind: String, objectId: Int): String = "$kind:$objectId"

    fun keyOf(item: TacticalObject): String = keyOf(item.kind, item.objectId)

    fun isVisible(item: TacticalObject): Boolean {
        if (item.deleted) return false
        if (item.kind in hiddenKinds) return false
        if (keyOf(item) in hiddenKeys) return false
        return true
    }

    fun visible(items: List<TacticalObject>): List<TacticalObject> =
        items.filter(::isVisible)

    fun toggleKey(kind: String, objectId: Int): ObjectMapFilter {
        val key = keyOf(kind, objectId)
        return copy(
            hiddenKeys = if (key in hiddenKeys) hiddenKeys - key else hiddenKeys + key,
        )
    }

    fun toggleKind(kind: String): ObjectMapFilter {
        return copy(
            hiddenKinds = if (kind in hiddenKinds) hiddenKinds - kind else hiddenKinds + kind,
        )
    }

    fun showAll(): ObjectMapFilter = ObjectMapFilter()
}

/** Lignes de la pastille. Le mot d’acquittement est séparé pour pouvoir le colorer. */
data class TacticalChipParts(
    val title: String,
    val sync: String,
    val whoTail: String,
    val noteLine: String,
    val breakBeforeMeta: String,
) {
    fun plain(): String {
        val lines = ArrayList<String>(3)
        lines.add(title)
        val meta = (sync + whoTail).trim()
        if (meta.isNotEmpty()) lines.add(meta)
        val note = noteLine.removePrefix("\n")
        if (note.isNotEmpty()) lines.add(note)
        return lines.joinToString("\n")
    }
}

/** Pastille carte : type+id, acquittement, auteur, note. */
fun tacticalChipParts(
    item: TacticalObject,
    kindWord: (String) -> String,
    syncWord: (String) -> String,
): TacticalChipParts {
    val title = "${kindWord(item.kind)} ${item.objectId}"
    val sync = item.sync.trim().let { if (it.isEmpty()) "" else syncWord(it) }
    val who = item.author.trim().replace(Regex("\\s+"), " ").take(18)
    val note = item.note.trim().replace(Regex("\\s+"), " ")
    val noteShown = if (note.isNotEmpty() && note != title) note.take(32) else ""
    val whoTail = when {
        who.isEmpty() -> ""
        sync.isEmpty() -> who
        else -> " · $who"
    }
    val hasMeta = sync.isNotEmpty() || who.isNotEmpty()
    return TacticalChipParts(
        title = title,
        sync = sync,
        whoTail = whoTail,
        noteLine = if (noteShown.isEmpty()) "" else "\n$noteShown",
        breakBeforeMeta = if (hasMeta) "\n" else "",
    )
}

fun tacticalChip(
    item: TacticalObject,
    kindWord: (String) -> String,
    syncWord: (String) -> String,
): String = tacticalChipParts(item, kindWord, syncWord).plain()

/** Libellé court carte (note tronquée, sinon type+id). */
fun tacticalShortLabel(item: TacticalObject, kindWord: (String) -> String): String {
    val note = item.note.trim().replace(Regex("\\s+"), " ")
    if (note.isNotEmpty()) return note.take(18)
    return "${kindWord(item.kind)} ${item.objectId}".take(18)
}

fun tacticalPositionSummary(item: TacticalObject): String {
    val pts = item.points
    if (pts.isEmpty()) return "—"
    val p = when (item.kind) {
        "polygon", "route" -> pts[pts.size / 2]
        else -> pts.first()
    }
    return String.format("%.4f, %.4f", p.lat, p.lon)
}
