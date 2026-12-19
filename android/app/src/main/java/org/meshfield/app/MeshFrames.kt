// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import okio.ByteString.Companion.toByteString
import org.meshtastic.proto.Data
import org.meshtastic.proto.FromRadio
import org.meshtastic.proto.Heartbeat
import org.meshtastic.proto.MeshPacket
import org.meshtastic.proto.NodeInfo
import org.meshtastic.proto.PortNum
import org.meshtastic.proto.Position
import org.meshtastic.proto.ToRadio
import org.meshtastic.proto.User
import kotlin.random.Random

/** Octets ToRadio + id mesh (wantAck) pour corréler les ACK/NAK ROUTING. */
data class MeshOut(val bytes: ByteArray, val packetId: Int)

/** Trames Phone API. Le canal d'un paquet décodé est l'index : le nœud calcule le hash. */
object MeshFrames {
    private const val BROADCAST: Int = -1

    fun wantConfig(nonce: Int): ByteArray {
        return ToRadio.ADAPTER.encode(ToRadio.Builder().want_config_id(nonce).build())
    }

    fun heartbeat(): ByteArray {
        return ToRadio.ADAPTER.encode(ToRadio.Builder().heartbeat(Heartbeat.Builder().build()).build())
    }

    fun disconnect(): ByteArray {
        return ToRadio.ADAPTER.encode(ToRadio.Builder().disconnect(true).build())
    }

    fun tactical(payload: ByteArray, channelIndex: Int, wantAck: Boolean = true): MeshOut {
        return dataPacket(PortNum.PRIVATE_APP, payload, channelIndex, BROADCAST, wantAck)
    }

    fun text(message: String, channelIndex: Int, destination: Int): MeshOut {
        return dataPacket(
            PortNum.TEXT_MESSAGE_APP,
            message.encodeToByteArray(),
            channelIndex,
            destination,
            wantAck = true,
        )
    }

    private fun dataPacket(
        port: PortNum,
        payload: ByteArray,
        channelIndex: Int,
        destination: Int,
        wantAck: Boolean,
    ): MeshOut {
        // Le nœud remplit from et hop_start. Les poser ici fait traiter le paquet
        // comme déjà relayé : il n'est pas mis sur l'air, alors que la lecture marche.
        val packetId = Random.nextInt(1, Int.MAX_VALUE)
        val data = Data.Builder()
            .portnum(port)
            .payload(payload.toByteString())
            .build()
        val priority = if (wantAck) MeshPacket.Priority.RELIABLE else MeshPacket.Priority.DEFAULT
        val packet = MeshPacket.Builder()
            .to(destination)
            .channel(channelIndex)
            .decoded(data)
            .id(packetId)
            .want_ack(wantAck)
            .hop_limit(3)
            .priority(priority)
            .build()
        val bytes = ToRadio.ADAPTER.encode(ToRadio.Builder().packet(packet).build())
        return MeshOut(bytes, packetId)
    }

    fun parse(frame: ByteArray): FromRadio = FromRadio.ADAPTER.decode(frame)

    data class ParsedPosition(
        val lat: Double?,
        val lon: Double?,
        val altitudeM: Int?,
        val satsInView: Int?,
        val fixQuality: Int?,
        val fixType: Int?,
        val groundSpeedKmh: Int?,
    )

    fun positionOf(payload: ByteArray): Pair<Double, Double>? {
        val parsed = parsePosition(payload) ?: return null
        val lat = parsed.lat ?: return null
        val lon = parsed.lon ?: return null
        return lat to lon
    }

    fun parsePosition(payload: ByteArray): ParsedPosition? {
        val position = runCatching { Position.ADAPTER.decode(payload) }.getOrNull() ?: return null
        return parsePosition(position)
    }

    fun parsePosition(position: Position): ParsedPosition {
        val latI = position.latitude_i
        val lonI = position.longitude_i
        val lat = latI?.toDouble()?.div(1e7)
        val lon = lonI?.toDouble()?.div(1e7)
        val placed = lat != null && lon != null &&
            !(lat == 0.0 && lon == 0.0) &&
            lat in -90.0..90.0 && lon in -180.0..180.0
        return ParsedPosition(
            lat = if (placed) lat else null,
            lon = if (placed) lon else null,
            altitudeM = position.altitude,
            satsInView = position.sats_in_view.takeIf { it > 0 },
            fixQuality = position.fix_quality.takeIf { it > 0 },
            fixType = position.fix_type.takeIf { it > 0 },
            groundSpeedKmh = position.ground_speed?.takeIf { it >= 0 },
        )
    }

    fun userOf(payload: ByteArray): User? = runCatching { User.ADAPTER.decode(payload) }.getOrNull()

    /**
     * Canal où ce nœud a été entendu.
     * Le firmware laisse `NodeInfo.channel` à 0 (champ omis) quand c'est le canal
     * par défaut, l'index 0. Une valeur > 0 est l'index local de l'autre canal.
     * Null pour le nœud local : il est toujours listé à part.
     *
     * Attention : après un swap primary/secondary, un index > 0 du NodeDB peut
     * être périmé — ne l'utiliser pour ensemencer la liste que si == 0
     * (voir RadioClient.node_info).
     */
    fun heardChannel(channelField: Int, num: Int, selfNum: Int): Int? {
        if (num == 0 || (selfNum != 0 && num == selfNum)) return null
        return channelField.coerceAtLeast(0)
    }

    fun nodeFrom(info: NodeInfo, selfNum: Int): MeshNode {
        val user = info.user
        val gps = info.position?.let { parsePosition(it) }
        val num = info.num
        val metrics = info.device_metrics
        val battery = metrics?.battery_level?.takeIf { it in 0..100 }
        val voltage = metrics?.voltage?.takeIf { it > 0f }
        val snr = info.snr
        return MeshNode(
            num = num,
            nodeId = user?.id?.ifBlank { null } ?: nodeIdOf(num),
            longName = user?.long_name?.ifBlank { null } ?: nodeIdOf(num),
            shortName = user?.short_name?.ifBlank { null } ?: nodeIdOf(num).takeLast(4),
            lat = gps?.lat,
            lon = gps?.lon,
            self = num == selfNum && selfNum != 0,
            lastHeardMs = System.currentTimeMillis(),
            battery = battery,
            snr = snr,
            voltage = voltage,
            hwModel = hardwareLabel(user?.hw_model),
            altitudeM = gps?.altitudeM,
            satsInView = gps?.satsInView,
            fixQuality = gps?.fixQuality,
            fixType = gps?.fixType,
            groundSpeedKmh = gps?.groundSpeedKmh,
        )
    }

    fun hardwareLabel(model: org.meshtastic.proto.HardwareModel?): String? {
        if (model == null || model == org.meshtastic.proto.HardwareModel.UNSET) return null
        val name = model.name
        return when {
            name.startsWith("SEEED") -> "SEEED"
            "XIAO" in name -> "XIAO"
            "T1000" in name -> "T1000"
            else -> name.replace('_', ' ').take(12)
        }
    }
}
