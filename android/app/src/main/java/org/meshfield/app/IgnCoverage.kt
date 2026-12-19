// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

/**
 * Emprise IGN servie par la Géoplateforme (PLAN IGN v2 : FXX + DROM).
 * Mêmes rectangles que `src/meshfield/ign_coverage.json`.
 * Pas un cadre métropole seul, pas une sonde tuile par tuile.
 */
object IgnCoverage {
    data class Area(
        val id: String,
        val west: Double,
        val south: Double,
        val east: Double,
        val north: Double,
    )

    val areas: List<Area> = listOf(
        Area("metropole", -5.15, 41.32, 9.57, 51.1),
        Area("guadeloupe", -61.82, 15.82, -60.99, 16.52),
        Area("martinique", -61.24, 14.38, -60.8, 14.89),
        Area("guyane", -54.61, 2.1, -51.61, 5.76),
        Area("reunion", 55.21, -21.4, 55.85, -20.86),
        Area("mayotte", 45.01, -13.02, 45.31, -12.63),
    )

    fun covers(lat: Double, lon: Double): Boolean =
        areas.any { lat in it.south..it.north && lon in it.west..it.east }
}
