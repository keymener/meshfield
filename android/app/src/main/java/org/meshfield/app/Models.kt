// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

data class LatLon(val lat: Double, val lon: Double)

data class TacticalObject(
    val kind: String,
    val objectId: Int,
    val icon: Int,
    val points: List<LatLon>,
    val sourceId: String,
    val direction: String,
    val note: String = "",
    val author: String = "",
    val sync: String = "",
    val uuid: String = "",
    val createdAt: Long = 0,
    val updatedAt: Long = 0,
    val deleted: Boolean = false,
)

data class InventoryItem(
    val kind: String,
    val objectId: Int,
    val crc: Long,
)

/** Empreinte campagne partagée (trame 0x0B). */
data class TruthDigest(
    val campaignId: String,
    val aliveCount: Int,
    val tombCount: Int,
    val maxUpdatedAt: Long,
    val setCrc: Long,
    val tombCrc: Long,
)

data class HiddenMark(
    val kind: String,
    val objectId: Int,
    val crc: Long,
)

/** Alerte inbound (objet reçu / révisé) — pour bandeau « Voir » hors viewport. */
data class InboundTacticalAlert(
    val kind: String,
    val objectId: Int,
    val author: String,
    val note: String,
    val token: Long,
)

sealed interface TacticalFrame {
    data class Object(val item: TacticalObject, val crc: Long) : TacticalFrame
    data class Ack(val kind: String, val objectId: Int, val crc: Long) : TacticalFrame
    data class Inventory(val items: List<InventoryItem>) : TacticalFrame
    data class Offer(val sending: Int, val total: Int) : TacticalFrame
    data class Sync(val since: Long) : TacticalFrame
    data class Campaign(val campaignId: String, val name: String) : TacticalFrame
    data class NodeStatus(
        val lat: Double? = null,
        val lon: Double? = null,
        val altitudeM: Int? = null,
        val satsInView: Int? = null,
        val fixType: Int? = null,
        val battery: Int? = null,
        val voltage: Float? = null,
    ) : TacticalFrame
    data class Truth(val digest: TruthDigest) : TacticalFrame
}

data class Campaign(
    val id: String,
    val name: String,
)

data class CampaignPrompt(
    val campaign: Campaign,
    val from: String,
)

/** Origine de la position affichée (règle 13). */
enum class PositionSource { None, Node, Phone }

data class MeshNode(
    val num: Int,
    val nodeId: String,
    val longName: String,
    val shortName: String,
    val lat: Double?,
    val lon: Double?,
    val self: Boolean,
    val lastHeardMs: Long = 0,
    val battery: Int? = null,
    val snr: Float? = null,
    val voltage: Float? = null,
    val hwModel: String? = null,
    /** Altitude MSL (m), depuis Position. */
    val altitudeM: Int? = null,
    /** Satellites in view (Position.sats_in_view), null si non envoyé. */
    val satsInView: Int? = null,
    /** Qualité de fix NMEA (0 = absent / invalide non distinguable). */
    val fixQuality: Int? = null,
    /** Vitesse sol km/h (Position.ground_speed). */
    val groundSpeedKmh: Int? = null,
    /** Type de fix 2D/3D (1=aucun, 2=2D, 3=3D), null si absent. */
    val fixType: Int? = null,
    /** Source de lat/lon pour le bandeau (nœud vs téléphone). */
    val positionSource: PositionSource = PositionSource.None,
)

/** État GPS pour la pastille chip. */
enum class GpsFixLevel { None, Weak, Good }

fun MeshNode.gpsFixLevel(): GpsFixLevel {
    if (lat == null || lon == null || positionSource == PositionSource.None) return GpsFixLevel.None
    if (positionSource == PositionSource.Phone) return GpsFixLevel.Good
    val weakSats = satsInView != null && satsInView in 1..3
    val weak2d = fixType == 2
    val noFix = fixType == 1
    return if (weakSats || weak2d || noFix) GpsFixLevel.Weak else GpsFixLevel.Good
}

/** Fix radio nœud utilisable (pas inventé, pas fixType=1). */
fun MeshNode.hasNodeGpsFix(): Boolean = PositionLogic.hasNodeGpsFix(this)

data class RadioChannel(
    val index: Int,
    val label: String,
    val primary: Boolean = false,
)

data class ChatLine(
    val mine: Boolean,
    val who: String,
    val text: String,
    val fromNum: Int = 0,
    val atMs: Long = System.currentTimeMillis(),
)

fun chatLabel(line: ChatLine): String {
    val arrow = if (line.mine) "→" else "←"
    return "$arrow ${line.who}  ${line.text}"
}

data class FoundRadio(
    val name: String,
    val address: String,
    val rssi: Int,
)

sealed interface LinkState {
    data object Off : LinkState
    data object Scanning : LinkState
    data class Connecting(val label: String) : LinkState
    data class Live(val label: String, val nodeId: String) : LinkState
    data class Failed(val reason: String) : LinkState
}

fun nodeIdOf(num: Int): String = "!%08x".format(num.toLong() and 0xffffffffL)

fun iconLabel(icon: Int): String = when (icon) {
    1 -> I18n.t(R.string.icon_danger)
    2 -> I18n.t(R.string.icon_rally)
    3 -> I18n.t(R.string.icon_health)
    else -> I18n.t(R.string.icon_generic)
}
