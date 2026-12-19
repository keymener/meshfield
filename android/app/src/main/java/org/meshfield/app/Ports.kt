// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import java.io.File
import java.io.InputStream
import kotlinx.coroutines.flow.StateFlow

/**
 * Contrats courts (règle 8) : UI / métier parlent à ces ports, pas au BLE ni à Compose.
 * Implémentations actuelles : [RadioClient], [TileCacheController].
 */
data class HillshadeState(
    val visible: Boolean = false,
    val opacity: Int = 50,
)

data class MapOverlay(
    val id: String,
    val name: String,
    val visible: Boolean,
    val opacity: Int,
    val file: File,
)

interface TelemetryPort {
    /** Trame `node_status` locale si GPS/batterie frais et signature changée ; sinon null. */
    fun encodeSelfStatusOrNull(): ByteArray?

    /** Applique une télémétrie pair (GPS/batterie) sans toucher l'UI directement. */
    fun applyPeerStatus(from: Int, status: TacticalFrame.NodeStatus)
}

interface AckPort {
    /** ACK d'affichage anti-rafale ; null si trop tôt. */
    fun buildDisplayAck(kind: String, objectId: Int, crc: Long, nowMs: Long): ByteArray?

    /** File 1 paquet / tic (~5 s). */
    fun enqueueDisplayAck(payload: ByteArray, channel: Int)

    /** ACK reçu d'un pair : marque l'objet affiché. */
    fun notePeerDisplayAck(kind: String, objectId: Int, crc: Long): Boolean

    /** Prochain ACK à émettre, ou null. */
    fun pollQueuedAck(): Pair<ByteArray, Int>?
}

interface TilePort {
    val usedBytes: StateFlow<Long>
    val maxBytes: StateFlow<Long>
    val prefetch: StateFlow<PrefetchProgress>
    val toast: StateFlow<String>
    val overlays: StateFlow<List<MapOverlay>>
    val hillshade: StateFlow<HillshadeState>
    /** Fonds raster remplacés par un fichier local (MBTiles ou PMTiles converti). */
    val localBasemaps: StateFlow<Set<String>>

    fun tileDir(): File
    fun mbtilesPath(plan: Boolean): File
    fun mbtilesFile(basemapId: String): File
    /** Octets de tuiles utiles (0 = MBTiles vide / schéma seul). */
    fun payloadBytes(plan: Boolean): Long
    fun payloadBytesFor(basemapId: String): Long

    /** Octets de tuiles d'une couche : fond, terrarium, ou surcouche locale. */
    fun storedBytes(layerId: String): Long
    fun setActiveBasemap(basemapId: String)
    fun applyConfiguration()
    fun refreshUsed()
    fun setMaxBytes(bytes: Long)
    fun enforceLru()
    suspend fun clear(): Long
    fun clearToast()
    fun isOnline(): Boolean
    /** Copie un MBTiles raster, ou convertit un PMTiles, comme surcouche. Hors thread UI. */
    fun importOverlay(displayName: String, source: InputStream): Boolean

    /** Remplace le fond raster courant. Un PMTiles est converti, jamais ouvert comme MBTiles. */
    fun importBasemap(displayName: String, source: InputStream): Boolean

    fun setOverlayVisible(id: String, visible: Boolean)

    fun setOverlayOpacity(id: String, opacity: Int)

    fun setHillshadeVisible(visible: Boolean)

    fun setHillshadeOpacity(opacity: Int)

    fun cancelPrefetch()
    fun prefetchVisible(
        north: Double,
        east: Double,
        south: Double,
        west: Double,
        zoom: Int,
        zoomDelta: Int = TileCacheController.DEFAULT_ZOOM_DELTA,
    )
}
