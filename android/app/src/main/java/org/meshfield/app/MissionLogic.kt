// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import kotlin.math.asin
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.sqrt

/** Logique Mission carte (suivi, bounds, traces, alertes) — testable sans UI. */
object MissionLogic {
    const val EARTH_M = 6_371_000.0
    const val MARGIN_RATIO = 0.12
    const val MIN_SPAN_M = 90.0
    const val SAMPLE_MIN_M = 20.0
    const val FOLLOW_THROTTLE_MS = 1_500L
    const val PROXIMITY_M = 100.0
    const val RALLY_ICON = 2

    fun haversineM(lat1: Double, lon1: Double, lat2: Double, lon2: Double): Double {
        val phi1 = Math.toRadians(lat1)
        val phi2 = Math.toRadians(lat2)
        val dPhi = Math.toRadians(lat2 - lat1)
        val dLam = Math.toRadians(lon2 - lon1)
        val a = sin(dPhi / 2) * sin(dPhi / 2) +
            cos(phi1) * cos(phi2) * sin(dLam / 2) * sin(dLam / 2)
        return 2 * EARTH_M * asin(min(1.0, sqrt(a)))
    }

    fun metersToDegLat(meters: Double): Double = meters / 111_320.0

    fun metersToDegLon(meters: Double, lat: Double): Double {
        val scale = 111_320.0 * max(0.2, cos(Math.toRadians(lat)))
        return meters / scale
    }

    fun shouldSample(previous: LatLon?, lat: Double, lon: Double, minM: Double = SAMPLE_MIN_M): Boolean {
        if (previous == null) return true
        return haversineM(previous.lat, previous.lon, lat, lon) >= minM
    }

    fun pathLengthM(points: List<LatLon>): Double {
        if (points.size < 2) return 0.0
        var total = 0.0
        for (i in 1 until points.size) {
            total += haversineM(points[i - 1].lat, points[i - 1].lon, points[i].lat, points[i].lon)
        }
        return total
    }

    fun segmentLengthsM(points: List<LatLon>): List<Double> {
        if (points.size < 2) return emptyList()
        return (1 until points.size).map { i ->
            haversineM(points[i - 1].lat, points[i - 1].lon, points[i].lat, points[i].lon)
        }
    }

    /** Libellé FR : total (+ segments si peu nombreux). */
    fun pathDistanceLabel(points: List<LatLon>): String {
        val segs = segmentLengthsM(points)
        if (segs.isEmpty()) return ""
        val total = segs.sum()
        val label = formatDistanceM(total)
        if (segs.size == 1) return label
        if (segs.size <= 6) {
            return "$label (${segs.joinToString(" + ") { formatDistanceM(it) }})"
        }
        return "$label · ${segs.size} segments"
    }

    data class Bounds(val south: Double, val west: Double, val north: Double, val east: Double)

    fun expandBounds(
        points: List<LatLon>,
        marginRatio: Double = MARGIN_RATIO,
        minSpanM: Double = MIN_SPAN_M,
    ): Bounds? {
        if (points.isEmpty()) return null
        var south = points.minOf { it.lat }
        var north = points.maxOf { it.lat }
        var west = points.minOf { it.lon }
        var east = points.maxOf { it.lon }
        val midLat = (south + north) / 2.0
        val midLon = (west + east) / 2.0
        val heightM = max(haversineM(south, midLon, north, midLon), minSpanM)
        val widthM = max(haversineM(midLat, west, midLat, east), minSpanM)
        val padH = max(heightM * marginRatio, minSpanM * marginRatio)
        val padW = max(widthM * marginRatio, minSpanM * marginRatio)
        south -= metersToDegLat(padH)
        north += metersToDegLat(padH)
        west -= metersToDegLon(padW, midLat)
        east += metersToDegLon(padW, midLat)
        return Bounds(south, west, north, east)
    }

    /** True si aucun sommet n'est dans la fenêtre carte (objet hors vision). */
    fun pointsOutsideViewport(
        points: List<LatLon>,
        north: Double,
        east: Double,
        south: Double,
        west: Double,
    ): Boolean {
        if (points.isEmpty()) return true
        return points.none { pt ->
            pt.lat in south..north && pt.lon in west..east
        }
    }

    fun pointInPolygon(lat: Double, lon: Double, ring: List<LatLon>): Boolean {
        if (ring.size < 3) return false
        var inside = false
        var j = ring.lastIndex
        for (i in ring.indices) {
            val yi = ring[i].lat
            val xi = ring[i].lon
            val yj = ring[j].lat
            val xj = ring[j].lon
            if ((yi > lat) != (yj > lat) &&
                lon < (xj - xi) * (lat - yi) / ((yj - yi).takeIf { it != 0.0 } ?: 1e-15) + xi
            ) {
                inside = !inside
            }
            j = i
        }
        return inside
    }

    fun etaSeconds(distanceM: Double, speedMps: Double?): Double? {
        if (distanceM < 0) return null
        if (speedMps == null || speedMps < 0.3) return null
        return distanceM / speedMps
    }

    fun formatDistanceM(meters: Double): String {
        return if (meters < 1000) "${meters.toInt()} m" else "%.2f km".format(meters / 1000.0)
    }

    fun formatAgeMs(ageMs: Long?): String {
        if (ageMs == null) return "—"
        val age = (ageMs / 1000).coerceAtLeast(0)
        return when {
            age < 60 -> "$age s"
            age < 3600 -> "${age / 60} min"
            else -> "${age / 3600} h"
        }
    }

    fun formatEta(seconds: Double?): String {
        if (seconds == null) return "—"
        val total = seconds.toInt().coerceAtLeast(0)
        return when {
            total < 60 -> "$total s"
            total < 3600 -> "${total / 60} min"
            else -> "${total / 3600} h ${(total % 3600) / 60}"
        }
    }

    /**
     * Cible du centrage carte : le nœud local s'il a une position,
     * sinon le premier nœud affiché qui en a une. Jamais un objet tactique.
     */
    fun centerNode(nodes: List<MeshNode>): MeshNode? {
        nodes.firstOrNull { it.self && it.lat != null && it.lon != null }?.let { return it }
        return nodes.firstOrNull { it.lat != null && it.lon != null }
    }
}

class TraceBuffer(private val minM: Double = MissionLogic.SAMPLE_MIN_M) {
    private val _points = ArrayList<LatLon>()
    private val stamps = ArrayList<Long>()
    val points: List<LatLon> get() = _points

    fun clear() {
        _points.clear()
        stamps.clear()
    }

    fun offer(lat: Double, lon: Double, atMs: Long = System.currentTimeMillis()): Boolean {
        val prev = _points.lastOrNull()
        if (!MissionLogic.shouldSample(prev, lat, lon, minM)) return false
        _points.add(LatLon(lat, lon))
        stamps.add(atMs)
        return true
    }

    fun lengthM(): Double = MissionLogic.pathLengthM(_points)

    fun recentSpeedMps(windowMs: Long = 120_000): Double? {
        if (_points.size < 2) return null
        val end = stamps.last()
        var startI = 0
        for (i in stamps.indices.reversed()) {
            if (end - stamps[i] > windowMs) {
                startI = i
                break
            }
        }
        if (startI >= _points.lastIndex) startI = (_points.size - 2).coerceAtLeast(0)
        val dist = MissionLogic.pathLengthM(_points.subList(startI, _points.size))
        val dt = (stamps.last() - stamps[startI]) / 1000.0
        if (dt < 1.0) return null
        return dist / dt
    }

    fun sampleAt(ratio: Double): LatLon? {
        if (_points.isEmpty()) return null
        if (_points.size == 1) return _points[0]
        val clamped = ratio.coerceIn(0.0, 1.0)
        val total = lengthM()
        if (total <= 0) return _points[0]
        val target = total * clamped
        var walked = 0.0
        for (i in 1 until _points.size) {
            val seg = MissionLogic.haversineM(
                _points[i - 1].lat, _points[i - 1].lon,
                _points[i].lat, _points[i].lon,
            )
            if (walked + seg >= target) {
                if (seg < 1e-6) return _points[i]
                val t = (target - walked) / seg
                return LatLon(
                    _points[i - 1].lat + t * (_points[i].lat - _points[i - 1].lat),
                    _points[i - 1].lon + t * (_points[i].lon - _points[i - 1].lon),
                )
            }
            walked += seg
        }
        return _points.last()
    }
}

/** Événement d'alerte géo : [kind] canonique, libellé traduit par l'UI (I18n.alertEventLabel). */
data class AlertEvent(val kind: String, val objectKey: String, val distanceM: Double? = null)

fun evaluateGeoAlerts(
    lat: Double,
    lon: Double,
    zones: List<Pair<String, List<LatLon>>>,
    points: List<Triple<String, Double, Double>>,
    inside: Set<String>,
    near: Set<String>,
    proximityM: Double = MissionLogic.PROXIMITY_M,
): Triple<List<AlertEvent>, Set<String>, Set<String>> {
    val events = ArrayList<AlertEvent>()
    val nowInside = HashSet<String>()
    for ((key, ring) in zones) {
        if (MissionLogic.pointInPolygon(lat, lon, ring)) {
            nowInside.add(key)
            if (key !in inside) events.add(AlertEvent("enter_zone", key))
        } else if (key in inside) {
            events.add(AlertEvent("leave_zone", key))
        }
    }
    val nowNear = HashSet<String>()
    for ((key, plat, plon) in points) {
        val dist = MissionLogic.haversineM(lat, lon, plat, plon)
        if (dist <= proximityM) {
            nowNear.add(key)
            if (key !in near) {
                events.add(AlertEvent("near_point", key, dist))
            }
        } else if (key in near) {
            events.add(AlertEvent("leave_point", key))
        }
    }
    return Triple(events, nowInside, nowNear)
}

data class MissionUiState(
    val followActive: Boolean = false,
    val followPaused: Boolean = false,
    val followNum: Int? = null,
    val recordTrace: Boolean = false,
    val multiBreadcrumb: Boolean = false,
    val alertsOn: Boolean = false,
    val night: Boolean = false,
    val lock: Boolean = false,
    val replayOn: Boolean = false,
    val replayRatio: Float = 0f,
    val banner: String = "",
    val notice: String = "",
    val primaryTrace: List<LatLon> = emptyList(),
    val crumbTraces: Map<Int, List<LatLon>> = emptyMap(),
    val replayPoint: LatLon? = null,
    val fitBounds: MissionLogic.Bounds? = null,
    val bigButtons: Boolean = false,
)
