// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Bundle
import android.os.Looper
import androidx.core.content.ContextCompat
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * GPS téléphone via [LocationManager] (API 24+, sans Play Services).
 * Ne produit un fix que depuis le matériel / réseau — jamais inventé.
 */
class PhoneGps(
    context: Context,
    private val onUpdated: () -> Unit = {},
) {
    private val app = context.applicationContext
    private val running = AtomicBoolean(false)
    private val _fix = MutableStateFlow<PhoneFix?>(null)
    val fix: StateFlow<PhoneFix?> = _fix.asStateFlow()

    private val listener = object : LocationListener {
        override fun onLocationChanged(location: Location) {
            accept(location)
        }

        @Deprecated("Deprecated in Java")
        override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) = Unit

        override fun onProviderEnabled(provider: String) = Unit

        override fun onProviderDisabled(provider: String) = Unit
    }

    fun latest(): PhoneFix? = _fix.value

    fun hasPermission(): Boolean =
        ContextCompat.checkSelfPermission(app, Manifest.permission.ACCESS_FINE_LOCATION) ==
            PackageManager.PERMISSION_GRANTED

    @SuppressLint("MissingPermission")
    fun start() {
        if (!hasPermission()) return
        if (!running.compareAndSet(false, true)) return
        val lm = app.getSystemService(LocationManager::class.java) ?: run {
            running.set(false)
            return
        }
        try {
            seedLastKnown(lm)
            if (lm.isProviderEnabled(LocationManager.GPS_PROVIDER)) {
                lm.requestLocationUpdates(
                    LocationManager.GPS_PROVIDER,
                    MIN_INTERVAL_MS,
                    MIN_DISTANCE_M,
                    listener,
                    Looper.getMainLooper(),
                )
            }
            if (lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER)) {
                lm.requestLocationUpdates(
                    LocationManager.NETWORK_PROVIDER,
                    NETWORK_INTERVAL_MS,
                    MIN_DISTANCE_M,
                    listener,
                    Looper.getMainLooper(),
                )
            }
        } catch (_: SecurityException) {
            running.set(false)
        } catch (_: IllegalArgumentException) {
            running.set(false)
        }
    }

    fun stop() {
        if (!running.compareAndSet(true, false)) return
        val lm = app.getSystemService(LocationManager::class.java) ?: return
        runCatching { lm.removeUpdates(listener) }
    }

    @SuppressLint("MissingPermission")
    private fun seedLastKnown(lm: LocationManager) {
        if (!hasPermission()) return
        val candidates = listOfNotNull(
            runCatching { lm.getLastKnownLocation(LocationManager.GPS_PROVIDER) }.getOrNull(),
            runCatching { lm.getLastKnownLocation(LocationManager.NETWORK_PROVIDER) }.getOrNull(),
        )
        val best = candidates.minByOrNull { it.accuracy.takeIf { a -> a > 0f } ?: 1_000f } ?: return
        // Last-known trop vieux : ignorer (ne pas afficher une position fantôme).
        if (System.currentTimeMillis() - best.time > MAX_LAST_KNOWN_AGE_MS) return
        accept(best)
    }

    private fun accept(location: Location) {
        if (!location.hasAccuracy() && location.latitude == 0.0 && location.longitude == 0.0) return
        if (location.latitude == 0.0 && location.longitude == 0.0) return
        val alt = if (location.hasAltitude()) location.altitude.toInt() else null
        val acc = if (location.hasAccuracy()) location.accuracy else null
        _fix.value = PhoneFix(
            lat = location.latitude,
            lon = location.longitude,
            altitudeM = alt,
            accuracyM = acc,
            atMs = location.time.takeIf { it > 0L } ?: System.currentTimeMillis(),
        )
        onUpdated()
    }

    companion object {
        private const val MIN_INTERVAL_MS = 2_000L
        private const val NETWORK_INTERVAL_MS = 5_000L
        private const val MIN_DISTANCE_M = 5f
        private const val MAX_LAST_KNOWN_AGE_MS = 5 * 60_000L
    }
}
