// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

/**
 * Profil de pacing TX selon région + modem du nœud local.
 * Miroir de `radio_quota.py` — aucune région codée en dur comme unique.
 */
data class RadioProfile(
    val region: String,
    val modem: String,
    val dutyLimited: Boolean,
    val minTxIntervalMs: Long,
    val dutyHoldMs: Long,
) {
    val label: String get() = "$region/$modem"
}

object RadioQuota {
    const val SATURATION_OK = "ok"
    const val SATURATION_DEFERRED = "deferred"
    const val SATURATION_HELD = "held"

    private val dutyLimitedRegions = setOf(
        "EU_433", "EU_868", "UA_433", "UA_868", "NZ_865",
        "MY_433", "MY_919", "SG_923", "IN", "RU", "TH",
        "NP_865", "PH_868", "PH_915", "KZ_433", "KZ_863",
    )

    private val modemAirtime = mapOf(
        "SHORT_TURBO" to 0.7,
        "SHORT_FAST" to 0.85,
        "MEDIUM_FAST" to 0.95,
        "LONG_FAST" to 1.0,
        "LONG_MODERATE" to 1.25,
        "MEDIUM_SLOW" to 1.35,
        "LONG_SLOW" to 1.5,
        "SHORT_SLOW" to 1.2,
        "VERY_LONG_SLOW" to 2.0,
        "LONG_TURBO" to 0.9,
        "LITE_FAST" to 1.0,
        "LITE_SLOW" to 1.3,
        "NARROW_FAST" to 1.2,
        "NARROW_SLOW" to 1.4,
        "TINY_FAST" to 1.5,
        "TINY_SLOW" to 1.8,
    )

    private const val BASE_INTERVAL_OPEN_MS = 5_000L
    private const val BASE_INTERVAL_DUTY_MS = 10_000L
    private const val BASE_INTERVAL_UNKNOWN_MS = 10_000L
    private const val HOLD_OPEN_MS = 30_000L
    private const val HOLD_DUTY_MS = 90_000L
    private const val HOLD_UNKNOWN_MS = 90_000L

    fun normalizeToken(raw: String?): String {
        var text = raw?.trim().orEmpty()
        if (text.isEmpty()) return ""
        if ('.' in text) text = text.substringAfterLast('.')
        return text.replace('-', '_').replace(' ', '_').uppercase()
    }

    fun resolveProfile(region: String? = null, modem: String? = null): RadioProfile {
        var regionKey = normalizeToken(region).ifBlank { "UNSET" }
        val modemKey = normalizeToken(modem).ifBlank { "LONG_FAST" }
        val dutyLimited: Boolean
        val base: Long
        val hold: Long
        when {
            regionKey in setOf("UNSET", "NONE", "UNKNOWN") || regionKey.isEmpty() -> {
                dutyLimited = true
                base = BASE_INTERVAL_UNKNOWN_MS
                hold = HOLD_UNKNOWN_MS
                regionKey = "UNSET"
            }
            regionKey in dutyLimitedRegions -> {
                dutyLimited = true
                base = BASE_INTERVAL_DUTY_MS
                hold = HOLD_DUTY_MS
            }
            else -> {
                dutyLimited = false
                base = BASE_INTERVAL_OPEN_MS
                hold = HOLD_OPEN_MS
            }
        }
        val factor = modemAirtime[modemKey] ?: 1.15
        val interval = maxOf(5_000L, (base * factor).toLong())
        return RadioProfile(regionKey, modemKey, dutyLimited, interval, hold)
    }

    val DEFAULT: RadioProfile = resolveProfile(null, null)
}
