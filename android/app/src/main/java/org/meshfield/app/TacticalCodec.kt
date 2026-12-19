// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.UUID
import java.util.zip.CRC32
import kotlin.math.roundToInt

/**
 * Même trame que le poste PC (`tactical.py`) : petit-boutiste, port privé 256.
 * Point : 12 octets. Zone : 4 octets puis 8 octets par sommet, 28 sommets maximum.
 */
object TacticalCodec {
    const val PORT: Int = 256
    const val WAYPOINT: Int = 0x01
    const val POLYGON: Int = 0x02
    const val ACK: Int = 0x03
    const val INVENTORY: Int = 0x04
    const val OFFER: Int = 0x05
    const val ROUTE: Int = 0x06
    const val RECORD: Int = 0x07
    const val SYNC: Int = 0x08
    const val CAMPAIGN: Int = 0x09
    /** GPS + batterie du nœud (1 trame / minute, via le tic ~5 s). */
    const val NODE_STATUS: Int = 0x0A
    /** Digest d'inventaire campagne (probe avant inventaire multi-trames). */
    const val TRUTH: Int = 0x0B
    const val DATA_PAYLOAD_LEN: Int = 233
    const val CAMPAIGN_NAME_MAX: Int = 48
    const val DEFAULT_CAMPAIGN_NAME: String = SyncCodes.CAMPAIGN_DEFAULT
    const val MAX_VERTICES: Int = (DATA_PAYLOAD_LEN - 4) / 8
    const val MAX_RECORD_POINTS: Int = (DATA_PAYLOAD_LEN - 31) / 8
    const val MAX_INVENTORY: Int = (DATA_PAYLOAD_LEN - 2) / 7
    const val RETRY_AFTER_MS: Long = 20_000
    const val MAX_ATTEMPTS: Int = 3
    const val INVENTORY_EVERY_MS: Long = 180_000
    const val ACK_GAP_MS: Long = 15_000
    const val INVENTORY_HEAL_LIMIT: Int = 6
    /** Rafale immédiate max (heal / catch-up / inventaire) ; le tic ~5 s envoie la suite. */
    const val HEAL_IMMEDIATE: Int = 1
    const val HEAL_GAP_MS: Long = 15_000
    const val RESEND_COOLDOWN_MS: Long = 60_000
    /** Anti-rafale inventaire / push / pull après digest divergent. */
    const val TRUTH_MISMATCH_COOLDOWN_MS: Long = 60_000
    /** Offer voisin → s'abstenir de push catch-up. */
    const val TRUTH_FOREIGN_OFFER_SUPPRESS_MS: Long = 45_000
    /** Jitter max avant push riche (anti A+B simultanés). */
    const val TRUTH_PUSH_JITTER_MS: Long = 5_000
    /** Historique d'empreintes vivantes par set_crc (delta anti-entropy). */
    const val TRUTH_SNAPSHOT_MAX: Int = 32

    /** push = riche delta/full ; pull = pauvre inventaire ; inventory = tailles égales. */
    fun truthDivergenceAction(localAlive: Int, remoteAlive: Int): String {
        val localN = localAlive.coerceAtLeast(0)
        val remoteN = remoteAlive.coerceAtLeast(0)
        return when {
            localN > remoteN -> "push"
            localN < remoteN -> "pull"
            else -> "inventory"
        }
    }
    const val FETCH_REPEAT_MS: Long = 45_000
    const val FETCH_DEADLINE_MS: Long = 90_000
    const val FLAG_TRUTH_TOMB: Int = 0x01
    const val TRUTH_SIZE: Int = 34
    /** Repli hold si profil local pas encore lu (région/modem inconnus). */
    val DUTY_CYCLE_HOLD_MS: Long get() = RadioQuota.DEFAULT.dutyHoldMs
    /** Intervalle cible pour la diffusion télémétrie nœud (canal actif). */
    const val NODE_STATUS_EVERY_MS: Long = 60_000
    const val NOTE_MAX: Int = 80
    const val SHORT_MAX: Int = 4

    const val FLAG_LATLON: Int = 0x01
    const val FLAG_ALT: Int = 0x02
    const val FLAG_SATS: Int = 0x04
    const val FLAG_FIX: Int = 0x08
    const val FLAG_BATTERY: Int = 0x10
    const val FLAG_VOLTAGE: Int = 0x20
    const val NODE_STATUS_SIZE: Int = 19

    /** [key] = code canonique (clé de ressource i18n) ; l'UI réceptrice traduit, le message reste pour les logs. */
    class TacticalError(message: String, val key: String = "") : IllegalArgumentException(message)

    fun degToI(value: Double): Int = (value * 1e7).roundToInt()

    fun iToDeg(value: Int): Double = value / 1e7

    fun encodeWaypoint(
        objectId: Int,
        lat: Double,
        lon: Double,
        icon: Int,
        note: String = "",
        author: String = "",
    ): ByteArray {
        val (latitude, longitude) = checkedPair(lat, lon)
        val symbol = icon
        if (symbol !in 0..255) throw TacticalError("icône hors plage", "icon_range")
        val body = ByteBuffer.allocate(12).order(ByteOrder.LITTLE_ENDIAN).apply {
            put(WAYPOINT.toByte())
            putShort(checkedId(objectId).toShort())
            putInt(degToI(latitude))
            putInt(degToI(longitude))
            put(symbol.toByte())
        }.array()
        return withAuthor(withNote(body, note), author)
    }

    fun encodePolygon(objectId: Int, points: List<LatLon>, note: String = "", author: String = ""): ByteArray {
        if (points.size < 3) throw TacticalError("une zone a besoin d'au moins 3 sommets", "zone_min_vertices")
        if (points.size > MAX_VERTICES) {
            throw TacticalError("zone trop grande ($MAX_VERTICES sommets maximum)", "zone_too_large")
        }
        val body = ByteBuffer.allocate(4 + points.size * 8).order(ByteOrder.LITTLE_ENDIAN)
        body.put(POLYGON.toByte())
        body.putShort(checkedId(objectId).toShort())
        body.put(points.size.toByte())
        for (point in points) {
            val (latitude, longitude) = checkedPair(point.lat, point.lon)
            body.putInt(degToI(latitude))
            body.putInt(degToI(longitude))
        }
        val bytes = body.array()
        if (bytes.size > DATA_PAYLOAD_LEN) throw TacticalError("zone trop grande pour un paquet LoRa", "zone_payload")
        return withAuthor(withNote(bytes, note), author)
    }

    fun encodeRoute(objectId: Int, points: List<LatLon>, note: String = "", author: String = ""): ByteArray {
        if (points.size < 2) throw TacticalError("un cheminement a besoin d'au moins 2 étapes", "route_min_steps")
        if (points.size > MAX_VERTICES) {
            throw TacticalError("cheminement trop long ($MAX_VERTICES étapes maximum)", "route_too_long")
        }
        val body = ByteBuffer.allocate(4 + points.size * 8).order(ByteOrder.LITTLE_ENDIAN)
        body.put(ROUTE.toByte())
        body.putShort(checkedId(objectId).toShort())
        body.put(points.size.toByte())
        for (point in points) {
            val (latitude, longitude) = checkedPair(point.lat, point.lon)
            body.putInt(degToI(latitude))
            body.putInt(degToI(longitude))
        }
        val bytes = body.array()
        if (bytes.size > DATA_PAYLOAD_LEN) throw TacticalError("cheminement trop long pour un paquet LoRa", "route_payload")
        return withAuthor(withNote(bytes, note), author)
    }

    fun crc32(bytes: ByteArray): Long {
        val crc = CRC32()
        crc.update(bytes)
        return crc.value
    }

    fun acceptRevision(localUpdated: Long, incomingUpdated: Long): Boolean {
        if (incomingUpdated == 0L) return localUpdated == 0L
        return incomingUpdated > localUpdated
    }

    fun encodeSync(since: Long): ByteArray {
        val body = ByteBuffer.allocate(5).order(ByteOrder.LITTLE_ENDIAN)
        body.put(SYNC.toByte())
        body.putInt(since.toInt())
        return body.array()
    }

    fun encodeCampaign(campaignId: String, name: String): ByteArray {
        val uuid = runCatching { UUID.fromString(campaignId) }.getOrElse {
            throw TacticalError("id de campagne invalide", "campaign_id")
        }
        val label = name.trim().toByteArray(Charsets.UTF_8).let {
            if (it.size <= CAMPAIGN_NAME_MAX) it else it.copyOf(CAMPAIGN_NAME_MAX)
        }
        val body = ByteBuffer.allocate(18 + label.size).order(ByteOrder.LITTLE_ENDIAN)
        body.put(CAMPAIGN.toByte())
        body.put(uuidToBytes(uuid))
        body.put(label.size.toByte())
        body.put(label)
        return body.array()
    }

    fun newCampaignId(): String = UUID.randomUUID().toString()

    fun encodeNodeStatus(
        lat: Double? = null,
        lon: Double? = null,
        altitudeM: Int? = null,
        satsInView: Int? = null,
        fixType: Int? = null,
        battery: Int? = null,
        voltage: Float? = null,
    ): ByteArray {
        var flags = 0
        var latI = 0
        var lonI = 0
        var altI = 0
        var sats = 0
        var fix = 0
        var bat = 0
        var voltageMv = 0
        if (lat != null && lon != null) {
            val pair = checkedPair(lat, lon)
            flags = flags or FLAG_LATLON
            latI = degToI(pair.first)
            lonI = degToI(pair.second)
        }
        if (altitudeM != null) {
            flags = flags or FLAG_ALT
            altI = altitudeM
        }
        if (satsInView != null && satsInView in 0..254) {
            flags = flags or FLAG_SATS
            sats = satsInView
        }
        if (fixType != null && fixType in 0..255) {
            flags = flags or FLAG_FIX
            fix = fixType
        }
        if (battery != null && battery in 0..100) {
            flags = flags or FLAG_BATTERY
            bat = battery
        }
        if (voltage != null && voltage > 0f) {
            val mv = (voltage * 1000f).roundToInt().coerceIn(1, 65535)
            flags = flags or FLAG_VOLTAGE
            voltageMv = mv
        }
        if (flags == 0) throw TacticalError("aucune télémétrie à envoyer", "telemetry_empty")
        val body = ByteBuffer.allocate(NODE_STATUS_SIZE).order(ByteOrder.LITTLE_ENDIAN)
        body.put(NODE_STATUS.toByte())
        body.put(flags.toByte())
        body.putInt(latI)
        body.putInt(lonI)
        body.putInt(altI)
        body.put(sats.toByte())
        body.put(fix.toByte())
        body.put(bat.toByte())
        body.putShort(voltageMv.toShort())
        return body.array()
    }

    fun nodeStatusSignature(
        lat: Double? = null,
        lon: Double? = null,
        altitudeM: Int? = null,
        satsInView: Int? = null,
        fixType: Int? = null,
        battery: Int? = null,
        voltage: Float? = null,
    ): String {
        val latI = if (lat != null && lon != null) degToI(lat) else null
        val lonI = if (lat != null && lon != null) degToI(lon) else null
        val mv = voltage?.takeIf { it > 0f }?.let { (it * 1000f).roundToInt() }
        return listOf(latI, lonI, altitudeM, satsInView, fixType, battery, mv).joinToString("|")
    }

    private fun uuidToBytes(value: UUID): ByteArray {
        val buffer = ByteBuffer.allocate(16).order(ByteOrder.BIG_ENDIAN)
        buffer.putLong(value.mostSignificantBits)
        buffer.putLong(value.leastSignificantBits)
        return buffer.array()
    }

    private fun uuidFromBytes(raw: ByteArray): String {
        val buffer = ByteBuffer.wrap(raw).order(ByteOrder.BIG_ENDIAN)
        return UUID(buffer.long, buffer.long).toString()
    }

    fun encodeObject(
        kind: String,
        objectId: Int,
        icon: Int,
        points: List<LatLon>,
        note: String = "",
        author: String = "",
        uuid: String = "",
        createdAt: Long = 0,
        updatedAt: Long = 0,
        deleted: Boolean = false,
    ): ByteArray {
        if (uuid.isNotBlank() || deleted || createdAt != 0L || updatedAt != 0L) {
            return encodeRecord(kind, objectId, icon, points, note, author, uuid, createdAt, updatedAt, deleted)
        }
        if (kind == "polygon") return encodePolygon(objectId, points, note, author)
        if (kind == "route") return encodeRoute(objectId, points, note, author)
        val point = points.firstOrNull() ?: throw TacticalError("point sans coordonnée", "point_no_coord")
        return encodeWaypoint(objectId, point.lat, point.lon, icon, note, author)
    }

    fun encodeStored(item: TacticalObject): ByteArray {
        return encodeObject(
            item.kind,
            item.objectId,
            item.icon,
            item.points,
            item.note,
            item.author,
            item.uuid,
            item.createdAt,
            item.updatedAt,
            item.deleted,
        )
    }

    fun encodeRecord(
        kind: String,
        objectId: Int,
        icon: Int,
        points: List<LatLon>,
        note: String,
        author: String,
        uuid: String,
        createdAt: Long,
        updatedAt: Long,
        deleted: Boolean,
    ): ByteArray {
        val vertices = if (!deleted && kind == "waypoint") points.take(1) else points
        val minimum = if (deleted) 0 else when (kind) {
            "polygon" -> 3
            "route" -> 2
            else -> 1
        }
        if (vertices.size < minimum) throw TacticalError("géométrie incomplète", "geometry_incomplete")
        if (vertices.size > MAX_RECORD_POINTS) {
            throw TacticalError("trop de points pour un paquet ($MAX_RECORD_POINTS maximum)", "too_many_points")
        }
        val head = ByteBuffer.allocate(31).order(ByteOrder.LITTLE_ENDIAN)
        head.put(RECORD.toByte())
        head.put(kindCode(kind).toByte())
        head.put(if (deleted) 1 else 0)
        head.put((icon and 0xFF).toByte())
        head.putShort(checkedId(objectId).toShort())
        head.put(vertices.size.toByte())
        head.put(uuidBytes(uuid))
        head.putInt(createdAt.toInt())
        head.putInt(updatedAt.toInt())
        val body = ByteBuffer.allocate(31 + vertices.size * 8).order(ByteOrder.LITTLE_ENDIAN)
        body.put(head.array())
        for (point in vertices) {
            val (lat, lon) = checkedPair(point.lat, point.lon)
            body.putInt(degToI(lat))
            body.putInt(degToI(lon))
        }
        if (body.position() > DATA_PAYLOAD_LEN) throw TacticalError("objet trop grand pour un paquet LoRa", "object_too_large")
        return withAuthor(withNote(body.array(), note), author)
    }

    fun encodeOffer(sending: Int, total: Int): ByteArray {
        return byteArrayOf(OFFER.toByte(), sending.coerceIn(0, 255).toByte(), total.coerceIn(0, 255).toByte())
    }

    fun encodeAck(kind: String, objectId: Int, crc: Long): ByteArray {
        val body = ByteBuffer.allocate(8).order(ByteOrder.LITTLE_ENDIAN)
        body.put(ACK.toByte())
        body.put(kindCode(kind).toByte())
        body.putShort(checkedId(objectId).toShort())
        body.putInt((crc and 0xffffffffL).toInt())
        return body.array()
    }

    fun encodeInventory(items: List<InventoryItem>): List<ByteArray> {
        if (items.isEmpty()) return listOf(byteArrayOf(INVENTORY.toByte(), 0))
        val frames = ArrayList<ByteArray>()
        var start = 0
        while (start < items.size) {
            val end = minOf(start + MAX_INVENTORY, items.size)
            val chunk = items.subList(start, end)
            val body = ByteBuffer.allocate(2 + chunk.size * 7).order(ByteOrder.LITTLE_ENDIAN)
            body.put(INVENTORY.toByte())
            body.put(chunk.size.toByte())
            for (item in chunk) {
                body.put(kindCode(item.kind).toByte())
                body.putShort(checkedId(item.objectId).toShort())
                body.putInt((item.crc and 0xffffffffL).toInt())
            }
            frames.add(body.array())
            start = end
        }
        return frames
    }

    fun livingFingerprints(objects: List<TacticalObject>): List<InventoryItem> {
        val found = ArrayList<InventoryItem>()
        for (item in objects) {
            if (item.deleted) continue
            if (runCatching { kindCode(item.kind) }.getOrNull() == null) continue
            val payload = runCatching { encodeStored(item) }.getOrNull() ?: continue
            found.add(InventoryItem(item.kind, item.objectId, crc32(payload)))
        }
        return found
    }

    fun packFingerprintBlob(items: List<InventoryItem>): ByteArray {
        val rows = ArrayList<Triple<Int, Int, Long>>()
        for (item in items) {
            val code = runCatching { kindCode(item.kind) }.getOrNull() ?: continue
            rows.add(Triple(code, item.objectId and 0xFFFF, item.crc and 0xffffffffL))
        }
        rows.sortWith(compareBy({ it.first }, { it.second }, { it.third }))
        val body = ByteBuffer.allocate(2 + rows.size * 7).order(ByteOrder.LITTLE_ENDIAN)
        body.putShort(rows.size.toShort())
        for ((code, objectId, crc) in rows) {
            body.put(code.toByte())
            body.putShort(objectId.toShort())
            body.putInt(crc.toInt())
        }
        return body.array()
    }

    fun unpackFingerprintBlob(blob: ByteArray): List<InventoryItem>? {
        if (blob.size < 2) return null
        val buffer = ByteBuffer.wrap(blob).order(ByteOrder.LITTLE_ENDIAN)
        val count = buffer.short.toInt() and 0xFFFF
        if (count > 4096 || blob.size < 2 + count * 7) return null
        val items = ArrayList<InventoryItem>(count)
        repeat(count) {
            val kind = kindName(buffer.get().toInt() and 0xFF) ?: return null
            val objectId = buffer.short.toInt() and 0xFFFF
            val crc = buffer.int.toLong() and 0xffffffffL
            items.add(InventoryItem(kind, objectId, crc))
        }
        return items
    }

    fun objectsAbsentFromFingerprints(
        objects: List<TacticalObject>,
        fingerprints: List<InventoryItem>,
    ): List<TacticalObject> {
        val remote = fingerprints.associate { (it.kind to it.objectId) to (it.crc and 0xffffffffL) }
        val gap = ArrayList<TacticalObject>()
        for (item in objects) {
            if (runCatching { kindCode(item.kind) }.getOrNull() == null) continue
            val payload = runCatching { encodeStored(item) }.getOrNull() ?: continue
            val crc = crc32(payload)
            val key = item.kind to item.objectId
            if (remote[key] == crc) continue
            gap.add(item)
        }
        return gap
    }

    fun fingerprintsCrc(items: List<InventoryItem>): Long {
        val rows = ArrayList<Triple<Int, Int, Long>>()
        for (item in items) {
            val code = runCatching { kindCode(item.kind) }.getOrNull() ?: continue
            rows.add(Triple(code, checkedId(item.objectId), item.crc and 0xffffffffL))
        }
        rows.sortWith(compareBy({ it.first }, { it.second }, { it.third }))
        val crc = CRC32()
        val scratch = ByteBuffer.allocate(7).order(ByteOrder.LITTLE_ENDIAN)
        for ((code, objectId, itemCrc) in rows) {
            scratch.clear()
            scratch.put(code.toByte())
            scratch.putShort(objectId.toShort())
            scratch.putInt(itemCrc.toInt())
            crc.update(scratch.array())
        }
        return crc.value and 0xffffffffL
    }

    fun truthDigestFromObjects(campaignId: String, objects: List<TacticalObject>): TruthDigest {
        val living = ArrayList<InventoryItem>()
        val tombs = ArrayList<InventoryItem>()
        var maxUpdated = 0L
        for (item in objects) {
            val payload = runCatching { encodeStored(item) }.getOrNull() ?: continue
            if (runCatching { kindCode(item.kind) }.getOrNull() == null) continue
            val row = InventoryItem(item.kind, item.objectId, crc32(payload))
            maxUpdated = maxOf(maxUpdated, item.updatedAt and 0xffffffffL)
            if (item.deleted) tombs.add(row) else living.add(row)
        }
        return TruthDigest(
            campaignId = campaignId.trim(),
            aliveCount = living.size,
            tombCount = tombs.size,
            maxUpdatedAt = maxUpdated,
            setCrc = fingerprintsCrc(living),
            tombCrc = fingerprintsCrc(tombs),
        )
    }

    fun encodeTruthDigest(digest: TruthDigest): ByteArray {
        val raw = uuidBytes(digest.campaignId)
        val body = ByteBuffer.allocate(TRUTH_SIZE).order(ByteOrder.LITTLE_ENDIAN)
        body.put(TRUTH.toByte())
        body.put(FLAG_TRUTH_TOMB.toByte())
        body.put(raw)
        body.putShort(digest.aliveCount.coerceIn(0, 65535).toShort())
        body.putShort(digest.tombCount.coerceIn(0, 65535).toShort())
        body.putInt((digest.maxUpdatedAt and 0xffffffffL).toInt())
        body.putInt((digest.setCrc and 0xffffffffL).toInt())
        body.putInt((digest.tombCrc and 0xffffffffL).toInt())
        return body.array()
    }

    fun inventoryItems(objects: List<TacticalObject>, hidden: List<HiddenMark> = emptyList()): List<InventoryItem> {
        val found = ArrayList<InventoryItem>()
        val seen = HashSet<Pair<String, Int>>()
        for (item in objects) {
            val payload = runCatching { encodeStored(item) }.getOrNull() ?: continue
            seen.add(item.kind to item.objectId)
            found.add(InventoryItem(item.kind, item.objectId, crc32(payload)))
        }
        for (mark in hidden) {
            if (!seen.add(mark.kind to mark.objectId)) continue
            found.add(InventoryItem(mark.kind, mark.objectId, mark.crc))
        }
        return found
    }

    fun decode(payload: ByteArray?): TacticalObject? {
        val frame = inspect(payload)
        return (frame as? TacticalFrame.Object)?.item
    }

    fun inspect(payload: ByteArray?): TacticalFrame? {
        if (payload == null || payload.isEmpty()) return null
        return try {
            val buffer = ByteBuffer.wrap(payload).order(ByteOrder.LITTLE_ENDIAN)
            when (buffer.get().toInt() and 0xFF) {
                WAYPOINT -> {
                    val item = decodeWaypoint(buffer) ?: return null
                    TacticalFrame.Object(item, crc32(payload.copyOf(buffer.position())))
                }
                POLYGON -> {
                    val item = decodePolygon(buffer) ?: return null
                    TacticalFrame.Object(item, crc32(payload.copyOf(buffer.position())))
                }
                ROUTE -> {
                    val item = decodeRoute(buffer) ?: return null
                    TacticalFrame.Object(item, crc32(payload.copyOf(buffer.position())))
                }
                RECORD -> {
                    val item = decodeRecord(buffer) ?: return null
                    TacticalFrame.Object(item, crc32(payload.copyOf(buffer.position())))
                }
                SYNC -> {
                    if (buffer.remaining() < 4) return null
                    TacticalFrame.Sync(buffer.int.toLong() and 0xffffffffL)
                }
                CAMPAIGN -> decodeCampaign(buffer)
                NODE_STATUS -> decodeNodeStatus(buffer)
                TRUTH -> decodeTruth(buffer)
                ACK -> decodeAck(buffer)
                INVENTORY -> decodeInventory(buffer)
                OFFER -> decodeOffer(buffer)
                else -> null
            }
        } catch (_: RuntimeException) {
            null
        }
    }

    private fun decodeNodeStatus(buffer: ByteBuffer): TacticalFrame.NodeStatus? {
        if (buffer.remaining() < NODE_STATUS_SIZE - 1) return null
        val flags = buffer.get().toInt() and 0xFF
        val latI = buffer.int
        val lonI = buffer.int
        val altI = buffer.int
        val sats = buffer.get().toInt() and 0xFF
        val fix = buffer.get().toInt() and 0xFF
        val bat = buffer.get().toInt() and 0xFF
        val voltageMv = buffer.short.toInt() and 0xFFFF
        var lat: Double? = null
        var lon: Double? = null
        if (flags and FLAG_LATLON != 0) {
            val latitude = iToDeg(latI)
            val longitude = iToDeg(lonI)
            if (!valid(latitude, longitude)) return null
            lat = latitude
            lon = longitude
        }
        val altitude = if (flags and FLAG_ALT != 0) altI else null
        val satsInView = if (flags and FLAG_SATS != 0) sats else null
        val fixType = if (flags and FLAG_FIX != 0) fix else null
        val battery = if (flags and FLAG_BATTERY != 0 && bat in 0..100) bat else null
        val voltage = if (flags and FLAG_VOLTAGE != 0 && voltageMv > 0) voltageMv / 1000f else null
        if (lat == null && lon == null && altitude == null && satsInView == null &&
            fixType == null && battery == null && voltage == null
        ) {
            return null
        }
        return TacticalFrame.NodeStatus(lat, lon, altitude, satsInView, fixType, battery, voltage)
    }

    private fun decodeCampaign(buffer: ByteBuffer): TacticalFrame.Campaign? {
        if (buffer.remaining() < 17) return null
        val raw = ByteArray(16)
        buffer.get(raw)
        val nameLen = buffer.get().toInt() and 0xFF
        if (nameLen > CAMPAIGN_NAME_MAX || buffer.remaining() < nameLen) return null
        val labelBytes = ByteArray(nameLen)
        if (nameLen > 0) buffer.get(labelBytes)
        val id = runCatching { uuidFromBytes(raw) }.getOrNull() ?: return null
        val name = labelBytes.toString(Charsets.UTF_8).trim().ifBlank { DEFAULT_CAMPAIGN_NAME }
        return TacticalFrame.Campaign(id, name)
    }

    private fun decodeWaypoint(buffer: ByteBuffer): TacticalObject? {
        if (buffer.remaining() < 11) return null
        val objectId = buffer.short.toInt() and 0xFFFF
        val lat = iToDeg(buffer.int)
        val lon = iToDeg(buffer.int)
        val icon = buffer.get().toInt() and 0xFF
        if (!valid(lat, lon)) return null
        val note = readNote(buffer)
        return TacticalObject(
            "waypoint",
            objectId,
            icon,
            listOf(LatLon(lat, lon)),
            "",
            "",
            note,
            readAuthor(buffer),
        )
    }

    private fun decodePolygon(buffer: ByteBuffer): TacticalObject? {
        if (buffer.remaining() < 3) return null
        val objectId = buffer.short.toInt() and 0xFFFF
        val count = buffer.get().toInt() and 0xFF
        if (count < 3 || count > MAX_VERTICES || buffer.remaining() < count * 8) return null
        val points = ArrayList<LatLon>(count)
        repeat(count) {
            val lat = iToDeg(buffer.int)
            val lon = iToDeg(buffer.int)
            if (!valid(lat, lon)) return null
            points.add(LatLon(lat, lon))
        }
        val note = readNote(buffer)
        return TacticalObject("polygon", objectId, 0, points, "", "", note, readAuthor(buffer))
    }

    private fun decodeRoute(buffer: ByteBuffer): TacticalObject? {
        if (buffer.remaining() < 3) return null
        val objectId = buffer.short.toInt() and 0xFFFF
        val count = buffer.get().toInt() and 0xFF
        if (count < 2 || count > MAX_VERTICES || buffer.remaining() < count * 8) return null
        val points = ArrayList<LatLon>(count)
        repeat(count) {
            val lat = iToDeg(buffer.int)
            val lon = iToDeg(buffer.int)
            if (!valid(lat, lon)) return null
            points.add(LatLon(lat, lon))
        }
        val note = readNote(buffer)
        return TacticalObject("route", objectId, 0, points, "", "", note, readAuthor(buffer))
    }

    private fun decodeRecord(buffer: ByteBuffer): TacticalObject? {
        if (buffer.remaining() < 30) return null
        val kind = kindName(buffer.get().toInt() and 0xFF) ?: return null
        val flags = buffer.get().toInt() and 0xFF
        val icon = buffer.get().toInt() and 0xFF
        val objectId = buffer.short.toInt() and 0xFFFF
        val count = buffer.get().toInt() and 0xFF
        if (buffer.remaining() < 24) return null
        val raw = ByteArray(16)
        buffer.get(raw)
        val createdAt = buffer.int.toLong() and 0xffffffffL
        val updatedAt = buffer.int.toLong() and 0xffffffffL
        val deleted = flags and 1 != 0
        val minimum = if (deleted) 0 else when (kind) {
            "polygon" -> 3
            "route" -> 2
            else -> 1
        }
        if (count < minimum || count > MAX_RECORD_POINTS || buffer.remaining() < count * 8) return null
        val points = ArrayList<LatLon>(count)
        repeat(count) {
            val lat = iToDeg(buffer.int)
            val lon = iToDeg(buffer.int)
            if (!valid(lat, lon)) return null
            points.add(LatLon(lat, lon))
        }
        return TacticalObject(
            kind = kind,
            objectId = objectId,
            icon = icon,
            points = if (kind == "waypoint") points.take(1) else points,
            sourceId = "",
            direction = "",
            note = readNote(buffer),
            author = readAuthor(buffer),
            uuid = uuidText(raw),
            createdAt = createdAt,
            updatedAt = updatedAt,
            deleted = deleted,
        )
    }

    private fun uuidBytes(text: String): ByteArray {
        val id = runCatching { UUID.fromString(text.trim()) }.getOrNull()
            ?: throw TacticalError("identifiant uuid illisible", "uuid_unreadable")
        val raw = ByteBuffer.allocate(16)
        raw.putLong(id.mostSignificantBits)
        raw.putLong(id.leastSignificantBits)
        return raw.array()
    }

    private fun uuidText(raw: ByteArray): String {
        val buffer = ByteBuffer.wrap(raw)
        return UUID(buffer.long, buffer.long).toString()
    }

    private fun withNote(body: ByteArray, note: String): ByteArray {
        var text = note.trim().replace(Regex("\\s+"), " ")
        var raw = text.toByteArray(Charsets.UTF_8)
        val room = DATA_PAYLOAD_LEN - body.size - 1
        while (raw.isNotEmpty() && (raw.size > NOTE_MAX || raw.size > room)) {
            text = text.dropLast(1)
            raw = text.toByteArray(Charsets.UTF_8)
        }
        if (raw.isEmpty() || room <= 0) return body
        return body + byteArrayOf(raw.size.toByte()) + raw
    }

    private fun withAuthor(body: ByteArray, author: String): ByteArray {
        val raw = author.trim().replace(Regex("\\s+"), " ").take(SHORT_MAX).toByteArray(Charsets.UTF_8)
        if (raw.isEmpty() || raw.size > 16 || body.size + 2 + raw.size > DATA_PAYLOAD_LEN) return body
        return body + byteArrayOf(0, raw.size.toByte()) + raw
    }

    private fun readAuthor(buffer: ByteBuffer): String {
        if (buffer.remaining() < 2) return ""
        buffer.mark()
        val mark = buffer.get().toInt() and 0xFF
        val size = buffer.get().toInt() and 0xFF
        if (mark != 0 || size == 0 || size > 16 || buffer.remaining() < size) {
            buffer.reset()
            return ""
        }
        val bytes = ByteArray(size)
        buffer.get(bytes)
        val name = bytes.toString(Charsets.UTF_8)
        if (name.length > SHORT_MAX) {
            buffer.reset()
            return ""
        }
        return name
    }

    private fun readNote(buffer: ByteBuffer): String {
        if (buffer.remaining() < 1) return ""
        buffer.mark()
        val size = buffer.get().toInt() and 0xFF
        if (size == 0 || buffer.remaining() < size) {
            buffer.reset()
            return ""
        }
        val bytes = ByteArray(size)
        buffer.get(bytes)
        return bytes.toString(Charsets.UTF_8)
    }

    private fun decodeAck(buffer: ByteBuffer): TacticalFrame.Ack? {
        if (buffer.remaining() < 7) return null
        val kind = kindName(buffer.get().toInt() and 0xFF) ?: return null
        val objectId = buffer.short.toInt() and 0xFFFF
        val crc = buffer.int.toLong() and 0xffffffffL
        return TacticalFrame.Ack(kind, objectId, crc)
    }

    private fun decodeInventory(buffer: ByteBuffer): TacticalFrame.Inventory? {
        if (buffer.remaining() < 1) return null
        val count = buffer.get().toInt() and 0xFF
        if (count > MAX_INVENTORY || buffer.remaining() < count * 7) return null
        val items = ArrayList<InventoryItem>(count)
        repeat(count) {
            val kind = kindName(buffer.get().toInt() and 0xFF) ?: return null
            val objectId = buffer.short.toInt() and 0xFFFF
            val crc = buffer.int.toLong() and 0xffffffffL
            items.add(InventoryItem(kind, objectId, crc))
        }
        return TacticalFrame.Inventory(items)
    }

    private fun decodeOffer(buffer: ByteBuffer): TacticalFrame.Offer? {
        if (buffer.remaining() < 2) return null
        return TacticalFrame.Offer(buffer.get().toInt() and 0xFF, buffer.get().toInt() and 0xFF)
    }

    private fun decodeTruth(buffer: ByteBuffer): TacticalFrame.Truth? {
        // Byte déjà consommé (type) ; reste = flags + uuid + counts + crcs (33).
        if (buffer.remaining() < TRUTH_SIZE - 1) return null
        val flags = buffer.get().toInt() and 0xFF
        if (flags and FLAG_TRUTH_TOMB == 0) return null
        val raw = ByteArray(16)
        buffer.get(raw)
        val alive = buffer.short.toInt() and 0xFFFF
        val tombs = buffer.short.toInt() and 0xFFFF
        val maxUpdated = buffer.int.toLong() and 0xffffffffL
        val setCrc = buffer.int.toLong() and 0xffffffffL
        val tombCrc = buffer.int.toLong() and 0xffffffffL
        val campaignId = runCatching { uuidFromBytes(raw) }.getOrNull() ?: return null
        return TacticalFrame.Truth(
            TruthDigest(campaignId, alive, tombs, maxUpdated, setCrc, tombCrc),
        )
    }

    private fun kindCode(kind: String): Int = when (kind) {
        "waypoint" -> 1
        "polygon" -> 2
        "route" -> 3
        else -> throw TacticalError("type d'objet inconnu", "unknown_type")
    }

    private fun kindName(code: Int): String? = when (code) {
        1 -> "waypoint"
        2 -> "polygon"
        3 -> "route"
        else -> null
    }

    private fun checkedId(value: Int): Int {
        if (value !in 0..65535) throw TacticalError("identifiant hors plage", "id_range")
        return value
    }

    private fun checkedPair(lat: Double, lon: Double): Pair<Double, Double> {
        if (!valid(lat, lon)) throw TacticalError("coordonnée hors plage", "coord_range")
        return lat to lon
    }

    private fun valid(lat: Double, lon: Double): Boolean {
        return lat in -90.0..90.0 && lon in -180.0..180.0
    }
}
