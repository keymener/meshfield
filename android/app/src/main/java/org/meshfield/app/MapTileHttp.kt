// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.content.Context
import android.os.SystemClock
import java.util.concurrent.Semaphore
import okhttp3.Interceptor
import okhttp3.OkHttpClient
import okhttp3.ResponseBody.Companion.toResponseBody
import org.maplibre.android.MapLibre
import org.maplibre.android.module.http.HttpRequestUtil

/**
 * Installe un client OkHttp MapLibre avec User-Agent règle 12
 * (`MeshField/<version>`).
 */
object MapTileHttp {
    @Volatile
    private var installed = false

    /** Tuile EOx déjà validée : le cache MBTiles dédié, sous le plafond partagé. */
    @Volatile
    var eoxTileWriter: ((Int, Int, Int, ByteArray) -> Unit)? = null

    /** PNG Terrarium validé : cache MBTiles, jamais affiché comme image. */
    @Volatile
    var terrariumTileWriter: ((Int, Int, Int, ByteArray) -> Unit)? = null

    private val eoxPace = Any()
    private var eoxNextAt = 0L
    private val demPace = Any()
    private var demNextAt = 0L
    private val liveSlots = Semaphore(MapLayers.LIVE_HOST_CONCURRENCY)

    fun install(context: Context) {
        if (installed) return
        synchronized(this) {
            if (installed) return
            MapLibre.getInstance(context.applicationContext)
            val ua = MapLayers.httpUserAgent(BuildConfig.VERSION_NAME)
            val client = OkHttpClient.Builder()
                .addInterceptor(
                    Interceptor { chain ->
                        val req = chain.request().newBuilder()
                            .header("User-Agent", ua)
                            .header("Accept", "image/png,image/jpeg,image/webp,*/*")
                            .build()
                        val limited = MapLayers.limitsLiveHost(req.url.host)
                        if (limited) liveSlots.acquire()
                        try {
                        val eox = req.url.host == "tiles.maps.eox.at"
                        val dem = req.url.host == "s3.amazonaws.com" &&
                            req.url.encodedPath.contains("/terrarium/")
                        if (eox || dem) {
                            val pace = if (dem) demPace else eoxPace
                            synchronized(pace) {
                                val nextAt = if (dem) demNextAt else eoxNextAt
                                val wait = nextAt - SystemClock.elapsedRealtime()
                                if (wait > 0) Thread.sleep(wait)
                                val scheduled = SystemClock.elapsedRealtime() + 500L
                                if (dem) demNextAt = scheduled else eoxNextAt = scheduled
                            }
                        }
                        val response = chain.proceed(req)
                        if (!eox && !dem) return@Interceptor response
                        val media = response.body?.contentType()
                        val bytes = response.body?.bytes() ?: ByteArray(0)
                        val ctype = (response.header("Content-Type") ?: "")
                            .substringBefore(';')
                            .trim()
                            .lowercase()
                        val image = response.code == 200 && validEoxTile(ctype, bytes)
                        if (!image) {
                            response.close()
                            return@Interceptor response.newBuilder()
                                .code(404)
                                .message("rejected")
                                .body(ByteArray(0).toResponseBody(null))
                                .build()
                        }
                        if (dem) storeTerrariumTile(req.url.encodedPath, bytes)
                        else storeEoxTile(req.url.encodedPath, bytes)
                        response.newBuilder()
                            .body(bytes.toResponseBody(media))
                            .build()
                        } finally {
                            if (limited) liveSlots.release()
                        }
                    },
                )
                .build()
            HttpRequestUtil.setOkHttpClient(client)
            installed = true
        }
    }

    /** Pour les tests : réinitialiser l’état d’install. */
    internal fun resetForTests() {
        installed = false
        eoxTileWriter = null
        terrariumTileWriter = null
        HttpRequestUtil.setOkHttpClient(null)
    }

    private fun validEoxTile(contentType: String, data: ByteArray): Boolean {
        if (data.size < 8 || data.size > 2_000_000) return false
        if (data[0] == '<'.code.toByte()) return false
        val png = data[0] == 0x89.toByte() && data[1] == 0x50.toByte()
        val jpeg = data[0] == 0xFF.toByte() && data[1] == 0xD8.toByte()
        val webp = data.size >= 12 && data[0] == 'R'.code.toByte() && data[8] == 'W'.code.toByte()
        if (!png && !jpeg && !webp) return false
        if (contentType.isEmpty()) return true
        return contentType == "image/png" ||
            contentType == "image/jpeg" ||
            contentType == "image/jpg" ||
            contentType == "image/webp"
    }

    private fun storeTerrariumTile(path: String, data: ByteArray) {
        val parts = path.split('/').filter { it.isNotEmpty() }
        if (parts.size < 3) return
        val zoom = parts[parts.size - 3].toIntOrNull() ?: return
        val x = parts[parts.size - 2].toIntOrNull() ?: return
        val y = parts[parts.size - 1].substringBefore('.').toIntOrNull() ?: return
        try {
            terrariumTileWriter?.invoke(zoom, x, y, data)
        } catch (_: Exception) {
            // Le hillshade ne dépend pas de l'écriture du cache.
        }
    }

    private fun storeEoxTile(path: String, data: ByteArray) {
        val parts = path.split('/').filter { it.isNotEmpty() }
        if (parts.size < 3) return
        val zoom = parts[parts.size - 3].toIntOrNull() ?: return
        val y = parts[parts.size - 2].toIntOrNull() ?: return
        val x = parts[parts.size - 1].substringBefore('.').toIntOrNull() ?: return
        try {
            eoxTileWriter?.invoke(zoom, x, y, data)
        } catch (_: Exception) {
            // L'affichage live ne dépend pas de l'écriture du cache.
        }
    }
}
