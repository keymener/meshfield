// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

/**
 * Série de points : le mode reste ouvert, chaque pose est un brouillon local
 * (icône figée au tap). L'envoi mesh n'a lieu qu'à [finish] / Terminer.
 */
data class PointSeries(
    val open: Boolean = false,
    val icon: Int = 0,
    val placed: Int = 0,
    val pending: List<SeriesDrop> = emptyList(),
) {
    fun opened(): PointSeries = copy(open = true, placed = 0, pending = emptyList())

    fun withIcon(raw: Int): PointSeries = copy(icon = raw.coerceIn(0, ICON_MAX))

    fun placedOne(drop: SeriesDrop): PointSeries =
        if (open) copy(placed = placed + 1, pending = pending + drop) else this

    fun finish(): PointSeries = copy(open = false, placed = 0, pending = emptyList())

    companion object {
        const val ICON_MAX = 3

        fun drop(icon: Int, lat: Double, lon: Double): SeriesDrop? {
            if (lat.isNaN() || lon.isNaN() || lat.isInfinite() || lon.isInfinite()) return null
            if (lat !in -90.0..90.0 || lon !in -180.0..180.0) return null
            return SeriesDrop(icon.coerceIn(0, ICON_MAX), lat, lon)
        }
    }
}

data class SeriesDrop(val icon: Int, val lat: Double, val lon: Double)
