// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

/**
 * Règle 13 : nœud avec fix → position nœud ; sinon GPS téléphone ; jamais inventer.
 */
object PositionLogic {
    fun hasNodeGpsFix(
        lat: Double?,
        lon: Double?,
        fixType: Int?,
    ): Boolean {
        if (lat == null || lon == null) return false
        if (fixType == 1) return false
        if (lat == 0.0 && lon == 0.0) return false
        return true
    }

    fun hasNodeGpsFix(node: MeshNode): Boolean =
        hasNodeGpsFix(node.lat, node.lon, node.fixType)

    /**
     * Fusionne la position radio du nœud local avec un fix téléphone éventuel.
     * Ne fabrique jamais de coordonnées.
     */
    fun mergeSelfPosition(radioSelf: MeshNode, phone: PhoneFix?): MeshNode {
        if (hasNodeGpsFix(radioSelf)) {
            return radioSelf.copy(positionSource = PositionSource.Node)
        }
        if (phone != null) {
            return radioSelf.copy(
                lat = phone.lat,
                lon = phone.lon,
                altitudeM = phone.altitudeM ?: radioSelf.altitudeM,
                satsInView = null,
                fixQuality = null,
                fixType = null,
                groundSpeedKmh = null,
                positionSource = PositionSource.Phone,
            )
        }
        return radioSelf.copy(
            lat = null,
            lon = null,
            positionSource = PositionSource.None,
        )
    }
}

/** Fix GPS du smartphone (jamais synthétique). */
data class PhoneFix(
    val lat: Double,
    val lon: Double,
    val altitudeM: Int? = null,
    val accuracyM: Float? = null,
    val atMs: Long = System.currentTimeMillis(),
)
