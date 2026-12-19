// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path

/** Couleur et remplissage d'acquittement. Le rôle du point est la forme, pas la teinte. */
internal data class SyncPaint(
    val color: String,
    val opacity: Float,
    val hollow: Boolean,
    val dash: Boolean,
    val thick: Boolean,
)

internal fun syncPaint(code: String): SyncPaint = when (code) {
    SyncCodes.DISPLAYED -> SyncPaint("#3DDC6E", 1f, hollow = false, dash = false, thick = false)
    SyncCodes.PENDING, SyncCodes.QUOTA -> SyncPaint("#F0A202", 0.55f, hollow = false, dash = true, thick = false)
    SyncCodes.UNCONFIRMED -> SyncPaint("#FF5A5A", 1f, hollow = true, dash = false, thick = true)
    SyncCodes.RECEIVED -> SyncPaint("#00C2FF", 1f, hollow = false, dash = false, thick = false)
    else -> SyncPaint("#D7E6DA", 1f, hollow = false, dash = false, thick = false)
}

internal fun glyphName(icon: Int): String = when (icon) {
    1 -> "triangle"
    2 -> "diamond"
    3 -> "cross"
    else -> "disk"
}

internal fun glyphImage(icon: Int, hollow: Boolean): String =
    "glyph-${glyphName(icon)}${if (hollow) "-hollow" else ""}"

/** Encre du mot d’acquittement, même teintes que la pastille PC. */
internal fun syncInk(code: String): String = when (code) {
    SyncCodes.DISPLAYED -> "#8DFFB0"
    SyncCodes.PENDING, SyncCodes.QUOTA -> "#FFC14D"
    SyncCodes.UNCONFIRMED -> "#FF8D8D"
    SyncCodes.RECEIVED -> "#7AF0FF"
    else -> "#C5D0C8"
}

/** Barre gauche de la pastille. Opaque, lisible au soleil. */
internal fun chipBarColor(code: String): Int = when (code) {
    SyncCodes.DISPLAYED -> 0xFF3DDC6E.toInt()
    SyncCodes.PENDING, SyncCodes.QUOTA -> 0xFFF0A202.toInt()
    SyncCodes.UNCONFIRMED -> 0xFFFF5A5A.toInt()
    SyncCodes.RECEIVED -> 0xFF00C2FF.toInt()
    else -> 0xFF9AA89E.toInt()
}

internal fun chipImageName(code: String): String = "chip-" + when (code) {
    SyncCodes.DISPLAYED -> SyncCodes.DISPLAYED
    SyncCodes.PENDING -> SyncCodes.PENDING
    SyncCodes.QUOTA -> SyncCodes.QUOTA
    SyncCodes.UNCONFIRMED -> SyncCodes.UNCONFIRMED
    SyncCodes.RECEIVED -> SyncCodes.RECEIVED
    else -> SyncCodes.STORED
}

private const val GLYPH_PX = 64

/** Masque SDF 64 px. Même tracé que `traceGlyph` côté carte PC. */
internal fun drawGlyph(name: String, hollow: Boolean): Bitmap {
    val bitmap = Bitmap.createBitmap(GLYPH_PX, GLYPH_PX, Bitmap.Config.ARGB_8888)
    bitmap.density = 160
    val canvas = Canvas(bitmap)
    val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        style = if (hollow) Paint.Style.STROKE else Paint.Style.FILL
        strokeWidth = 8f
        strokeJoin = Paint.Join.ROUND
        strokeCap = Paint.Cap.ROUND
    }
    canvas.drawPath(glyphPath(name), paint)
    return bitmap
}

private fun glyphPath(name: String): Path = Path().apply {
    when (name) {
        "triangle" -> {
            moveTo(32f, 8f)
            lineTo(56f, 54f)
            lineTo(8f, 54f)
            close()
        }
        "diamond" -> {
            moveTo(32f, 6f)
            lineTo(58f, 32f)
            lineTo(32f, 58f)
            lineTo(6f, 32f)
            close()
        }
        "cross" -> {
            val c = 32f
            val t = 9f
            val r = 26f
            moveTo(c - t, c - r)
            lineTo(c + t, c - r)
            lineTo(c + t, c - t)
            lineTo(c + r, c - t)
            lineTo(c + r, c + t)
            lineTo(c + t, c + t)
            lineTo(c + t, c + r)
            lineTo(c - t, c + r)
            lineTo(c - t, c + t)
            lineTo(c - r, c + t)
            lineTo(c - r, c - t)
            lineTo(c - t, c - t)
            close()
        }
        else -> addCircle(32f, 32f, 22f, Path.Direction.CW)
    }
}
