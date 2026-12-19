// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import java.io.File
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.cos
import kotlin.math.ln
import kotlin.math.tan
import org.json.JSONArray
import org.json.JSONObject
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

data class PrefetchProgress(
    val running: Boolean = false,
    val done: Int = 0,
    val total: Int = 0,
    val zoom: Int = 0,
    val message: String = "",
)

/**
 * Cache MBTiles local (schéma aligné Python [tiles.py]) — hors Compose.
 */
class TileCacheController(
    private val context: Context,
    private val prefsName: String = "tactique_tiles",
) : TilePort {
    init {
        I18n.init(context.applicationContext)
    }

    private val appPrefs = context.getSharedPreferences(prefsName, Context.MODE_PRIVATE)
    private val cancelled = AtomicBoolean(false)
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var prefetchJob: Job? = null
    private val store = MbTilesStore(planFile())
    private var eoxStore: MbTilesStore? = null
    private var orthoStore: MbTilesStore? = null
    private var activeBasemap: String = MapLayers.PROVIDER_IGN_PLAN
    private val overlayStores = LinkedHashMap<String, MbTilesStore>()
    private val _overlays = MutableStateFlow<List<MapOverlay>>(emptyList())
    override val overlays: StateFlow<List<MapOverlay>> = _overlays.asStateFlow()
    private val _hillshade = MutableStateFlow(readHillshade())
    override val hillshade: StateFlow<HillshadeState> = _hillshade.asStateFlow()
    private val _localBasemaps = MutableStateFlow<Set<String>>(emptySet())
    override val localBasemaps: StateFlow<Set<String>> = _localBasemaps.asStateFlow()
    private var terrariumStore: MbTilesStore? = null

    private val _usedBytes = MutableStateFlow(0L)
    override val usedBytes: StateFlow<Long> = _usedBytes.asStateFlow()

    private val _maxBytes = MutableStateFlow(readMaxBytes())
    override val maxBytes: StateFlow<Long> = _maxBytes.asStateFlow()

    init {
        store.setMaxBytes(ABSOLUTE_MAX_BYTES)
        store.sharedBudget = { peerStores() to _maxBytes.value }
        loadOverlays()
        _localBasemaps.value = setOf(
            MapLayers.PROVIDER_IGN_PLAN,
            MapLayers.PROVIDER_IGN_ORTHO,
            MapLayers.PROVIDER_EOX,
        ).filter { externalFile(mbtilesFile(it)) }.toSet()
        MapTileHttp.eoxTileWriter = { zoom, x, y, data ->
            eox().putTile(zoom, x, y, data)
        }
        MapTileHttp.terrariumTileWriter = { zoom, x, y, data ->
            terrarium().putTile(zoom, x, y, data)
        }
    }

    private val _prefetch = MutableStateFlow(PrefetchProgress())
    override val prefetch: StateFlow<PrefetchProgress> = _prefetch.asStateFlow()

    private val _toast = MutableStateFlow("")
    override val toast: StateFlow<String> = _toast.asStateFlow()

    override fun tileDir(): File = File(context.filesDir, "mbtiles")

    override fun mbtilesPath(plan: Boolean): File =
        if (plan) planFile() else File(tileDir(), "ortho.mbtiles")

    override fun mbtilesFile(basemapId: String): File = when (MapLayers.basemap(basemapId).id) {
        MapLayers.PROVIDER_IGN_ORTHO -> File(tileDir(), "ortho.mbtiles")
        MapLayers.PROVIDER_EOX -> File(tileDir(), "eox.mbtiles")
        MapLayers.PROVIDER_OPENFREEMAP -> File(tileDir(), "openfreemap.mbtiles")
        else -> planFile()
    }

    override fun payloadBytes(plan: Boolean): Long {
        val file = mbtilesPath(plan)
        if (!file.isFile || file.length() <= 0L) return 0L
        return if (plan) store.usedBytes() else MbTilesStore(file).usedBytes()
    }

    override fun storedBytes(layerId: String): Long {
        if (layerId == MapLayers.PROVIDER_TERRARIUM || layerId == MapLayers.HILLSHADE_ID) {
            return terrariumStore?.usedBytes() ?: filePayload(File(tileDir(), "terrarium.mbtiles"))
        }
        val overlay = synchronized(overlayStores) { overlayStores[layerId] }
        if (overlay != null) return overlay.usedBytes()
        return payloadBytesFor(layerId)
    }

    override fun payloadBytesFor(basemapId: String): Long {
        val known = MapLayers.basemap(basemapId).id
        if (known == MapLayers.PROVIDER_OPENFREEMAP) return 0L
        if (known == MapLayers.PROVIDER_IGN_PLAN) return store.usedBytes()
        if (known == MapLayers.PROVIDER_EOX) return eoxStore?.usedBytes() ?: filePayload(mbtilesFile(known))
        return filePayload(mbtilesFile(known))
    }

    override fun setActiveBasemap(basemapId: String) {
        activeBasemap = MapLayers.basemap(basemapId).id
    }

    private fun filePayload(file: File): Long {
        if (!file.isFile || file.length() <= 0L) return 0L
        return MbTilesStore(file).usedBytes()
    }

    private fun ortho(): MbTilesStore {
        val existing = orthoStore
        if (existing != null) return existing
        val created = MbTilesStore(File(tileDir(), "ortho.mbtiles"))
        created.setMaxBytes(ABSOLUTE_MAX_BYTES)
        created.sharedBudget = { peerStores() to _maxBytes.value }
        orthoStore = created
        return created
    }

    private fun prefetchStore(id: String): MbTilesStore = when (id) {
        MapLayers.PROVIDER_IGN_ORTHO -> ortho()
        MapLayers.PROVIDER_TERRARIUM -> terrarium()
        else -> store
    }

    private fun prefetchUrl(id: String): String = when (id) {
        MapLayers.PROVIDER_TERRARIUM -> MapLayers.TERRARIUM_URL
        else -> MapLayers.basemap(id).url
    }

    private fun eox(): MbTilesStore {
        val existing = eoxStore
        if (existing != null) return existing
        val created = MbTilesStore(File(tileDir(), "eox.mbtiles"))
        created.setMaxBytes(ABSOLUTE_MAX_BYTES)
        created.sharedBudget = { peerStores() to _maxBytes.value }
        eoxStore = created
        return created
    }

    private fun planFile(): File = File(tileDir(), "plan.mbtiles")

    override fun applyConfiguration() {
        tileDir().mkdirs()
        store.setMaxBytes(ABSOLUTE_MAX_BYTES)
        // Métadonnées MapLibre (format/scheme/type) pour mbtiles://
        store.ensureMapLibreMetadata()
        refreshUsed()
    }

    private fun peerStores(): List<MbTilesStore> {
        val peers = ArrayList<MbTilesStore>(2)
        peers.add(store)
        val heldOrtho = orthoStore
        if (heldOrtho != null) {
            peers.add(heldOrtho)
        } else {
            val ortho = File(tileDir(), "ortho.mbtiles")
            if (ortho.isFile && ortho.length() > 0L) {
                val extra = MbTilesStore(ortho)
                extra.setMaxBytes(ABSOLUTE_MAX_BYTES)
                peers.add(extra)
            }
        }
        val eox = eoxStore
        if (eox != null) peers.add(eox)
        synchronized(overlayStores) { peers.addAll(overlayStores.values) }
        terrariumStore?.let { peers.add(it) }
        return peers
    }

    override fun refreshUsed() {
        _usedBytes.value = measureUsedBytes()
    }

    override fun setMaxBytes(bytes: Long) {
        val clamped = bytes.coerceIn(MIN_MAX_BYTES, ABSOLUTE_MAX_BYTES)
        appPrefs.edit().putLong(KEY_MAX, clamped).apply()
        _maxBytes.value = clamped
        store.setMaxBytes(ABSOLUTE_MAX_BYTES)
        enforceLru()
        refreshUsed()
    }

    override fun enforceLru() {
        enforceSharedLru(peerStores(), _maxBytes.value)
        refreshUsed()
    }

    override suspend fun clear(): Long = withContext(Dispatchers.IO) {
        val before = measureUsedBytes()
        store.clear()
        File(tileDir(), "ortho.mbtiles").takeIf { it.isFile }?.delete()
        File(tileDir(), "eox.mbtiles").takeIf { it.isFile }?.delete()
        File(tileDir(), "terrarium.mbtiles").takeIf { it.isFile }?.delete()
        eoxStore = null
        terrariumStore = null
        _localBasemaps.value = emptySet()
        val after = measureUsedBytes()
        _usedBytes.value = after
        val freed = (before - after).coerceAtLeast(0L)
        _toast.value = I18n.t(R.string.tile_cache_cleared, TileCacheMath.formatBytes(freed))
        freed
    }

    override fun clearToast() {
        _toast.value = ""
    }

    override fun importOverlay(displayName: String, source: InputStream): Boolean {
        val id = java.util.UUID.randomUUID().toString().replace("-", "").take(12)
        val dest = File(overlayDir(), "$id.mbtiles")
        val temp = File(overlayDir(), "$id.src")
        dest.parentFile?.mkdirs()
        return try {
            copyArchive(source, temp)
            if (!materialize(temp, dest)) {
                dest.delete()
                false
            } else {
                val mb = MbTilesStore(dest)
                mb.setMaxBytes(ABSOLUTE_MAX_BYTES)
                mb.sharedBudget = { peerStores() to _maxBytes.value }
                if (mb.usedBytes() <= 0L) {
                    dest.delete()
                    toastArchive("map_import_refused")
                    false
                } else {
                    synchronized(overlayStores) { overlayStores[id] = mb }
                    _overlays.value = _overlays.value + MapOverlay(
                        id,
                        archiveStem(displayName),
                        true,
                        100,
                        dest,
                    )
                    saveOverlays()
                    enforceLru()
                    true
                }
            }
        } catch (exc: PmTiles.Failure) {
            dest.delete()
            toastArchive(exc.key)
            false
        } catch (_: Exception) {
            dest.delete()
            toastArchive("map_import_refused")
            false
        } finally {
            temp.delete()
        }
    }

    override fun importBasemap(displayName: String, source: InputStream): Boolean {
        val spec = MapLayers.basemap(activeBasemap)
        if (spec.type != "raster") {
            _toast.value = I18n.t(R.string.map_import_basemap_vector)
            return false
        }
        val dest = mbtilesFile(spec.id)
        val temp = File(tileDir(), "basemap.src")
        val writing = File(tileDir(), "basemap.writing.mbtiles")
        return try {
            copyArchive(source, temp)
            if (!materialize(temp, writing)) {
                false
            } else {
                replaceArchive(writing, dest)
                _localBasemaps.value = _localBasemaps.value + spec.id
                enforceLru()
                refreshUsed()
                _toast.value = I18n.t(R.string.map_import_basemap_done)
                true
            }
        } catch (exc: PmTiles.Failure) {
            toastArchive(exc.key)
            false
        } catch (_: Exception) {
            toastArchive("map_import_refused")
            false
        } finally {
            temp.delete()
            if (writing.exists()) writing.delete()
        }
    }

    private fun copyArchive(source: InputStream, dest: File) {
        dest.parentFile?.mkdirs()
        source.use { input -> dest.outputStream().use { input.copyTo(it) } }
    }

    private fun materialize(source: File, dest: File): Boolean {
        if (PmTiles.looksLike(source)) {
            writePmtiles(source, dest)
            return true
        }
        if (!acceptsMbtiles(source)) {
            toastArchive("map_import_refused")
            return false
        }
        if (dest.exists()) dest.delete()
        source.copyTo(dest, overwrite = true)
        return true
    }

    private fun writePmtiles(source: File, dest: File) {
        if (dest.exists() && !dest.delete()) {
            throw PmTiles.Failure("map_import_refused")
        }
        val header = PmTiles.header(source)
        val db = SQLiteDatabase.openDatabase(
            dest.absolutePath,
            null,
            SQLiteDatabase.OPEN_READWRITE or SQLiteDatabase.CREATE_IF_NECESSARY,
        )
        var failed: Exception? = null
        try {
            db.beginTransaction()
            db.execSQL("CREATE TABLE metadata (name TEXT PRIMARY KEY, value TEXT)")
            db.execSQL(
                """
                CREATE TABLE tiles (
                    zoom_level INTEGER,
                    tile_column INTEGER,
                    tile_row INTEGER,
                    tile_data BLOB,
                    accessed_at REAL,
                    PRIMARY KEY (zoom_level, tile_column, tile_row)
                )
                """.trimIndent(),
            )
            var count = 0
            var minZoom = 99
            var maxZoom = 0
            var format = "png"
            val now = System.currentTimeMillis() / 1000.0
            PmTiles.forEach(source) { zoom, x, y, data ->
                val rowY = TileCacheMath.xyzToTmsY(zoom, y)
                db.execSQL(
                    """
                    INSERT OR REPLACE INTO tiles
                        (zoom_level, tile_column, tile_row, tile_data, accessed_at)
                    VALUES (?, ?, ?, ?, ?)
                    """.trimIndent(),
                    arrayOf<Any>(zoom, x, rowY, data, now),
                )
                count += 1
                if (zoom < minZoom) minZoom = zoom
                if (zoom > maxZoom) maxZoom = zoom
                if (data.size >= 2 && data[0] == 0xFF.toByte() && data[1] == 0xD8.toByte()) {
                    format = "jpg"
                } else if (data.size >= 12 && data[8] == 'W'.code.toByte()) {
                    format = "webp"
                }
            }
            if (count <= 0) throw PmTiles.Failure("map_pmtiles_empty")
            val west = header.minLonE7 / 10_000_000.0
            val south = header.minLatE7 / 10_000_000.0
            val east = header.maxLonE7 / 10_000_000.0
            val north = header.maxLatE7 / 10_000_000.0
            listOf(
                "name" to "local",
                "format" to format,
                "scheme" to "tms",
                "type" to "baselayer",
                "tile_provider" to "external",
                "minzoom" to minZoom.toString(),
                "maxzoom" to maxZoom.toString(),
                "bounds" to "$west,$south,$east,$north",
            ).forEach { (name, value) ->
                db.execSQL(
                    "INSERT INTO metadata (name, value) VALUES (?, ?)",
                    arrayOf(name, value),
                )
            }
            db.setTransactionSuccessful()
        } catch (exc: Exception) {
            failed = exc
        } finally {
            db.endTransaction()
            db.close()
        }
        if (failed != null) {
            dest.delete()
            throw failed
        }
    }

    private fun replaceArchive(writing: File, dest: File) {
        File(dest.path + "-wal").delete()
        File(dest.path + "-shm").delete()
        if (dest.exists() && !dest.delete()) {
            writing.copyTo(dest, overwrite = true)
            return
        }
        if (!writing.renameTo(dest)) {
            writing.copyTo(dest, overwrite = true)
        }
    }

    private fun archiveStem(displayName: String): String {
        val base = displayName.substringAfterLast('/').substringAfterLast('\\').trim()
        val stem = base.replace(Regex("\\.(mbtiles|pmtiles)$", RegexOption.IGNORE_CASE), "")
        return stem.ifBlank { "local" }.take(80)
    }

    private fun toastArchive(key: String) {
        val res = when (key) {
            "map_pmtiles_not_image" -> R.string.map_pmtiles_not_image
            "map_pmtiles_unsupported" -> R.string.map_pmtiles_unsupported
            "map_pmtiles_empty" -> R.string.map_pmtiles_empty
            "map_import_basemap_vector" -> R.string.map_import_basemap_vector
            else -> R.string.map_import_refused
        }
        _toast.value = I18n.t(res)
    }

    private fun externalFile(file: File): Boolean {
        if (!file.isFile || file.length() < 16L || PmTiles.looksLike(file)) return false
        val db = try {
            SQLiteDatabase.openDatabase(file.absolutePath, null, SQLiteDatabase.OPEN_READONLY)
        } catch (_: Exception) {
            return false
        }
        return try {
            db.rawQuery(
                "SELECT value FROM metadata WHERE name = ?",
                arrayOf("tile_provider"),
            ).use { cursor ->
                cursor.moveToFirst() && cursor.getString(0) == "external"
            }
        } catch (_: Exception) {
            false
        } finally {
            db.close()
        }
    }

    override fun setOverlayVisible(id: String, visible: Boolean) {
        _overlays.value = _overlays.value.map { item ->
            if (item.id == id) item.copy(visible = visible) else item
        }
        saveOverlays()
    }

    override fun setHillshadeVisible(visible: Boolean) {
        _hillshade.value = _hillshade.value.copy(visible = visible)
        saveHillshade()
    }

    override fun setHillshadeOpacity(opacity: Int) {
        _hillshade.value = _hillshade.value.copy(opacity = opacity.coerceIn(0, 100))
        saveHillshade()
    }

    private fun readHillshade(): HillshadeState = HillshadeState(
        visible = appPrefs.getBoolean(KEY_HILL_VISIBLE, false),
        opacity = appPrefs.getInt(KEY_HILL_OPACITY, 50).coerceIn(0, 100),
    )

    private fun saveHillshade() {
        appPrefs.edit()
            .putBoolean(KEY_HILL_VISIBLE, _hillshade.value.visible)
            .putInt(KEY_HILL_OPACITY, _hillshade.value.opacity)
            .apply()
    }

    private fun terrarium(): MbTilesStore {
        val existing = terrariumStore
        if (existing != null) return existing
        val created = MbTilesStore(File(tileDir(), "terrarium.mbtiles"))
        created.setMaxBytes(ABSOLUTE_MAX_BYTES)
        created.sharedBudget = { peerStores() to _maxBytes.value }
        terrariumStore = created
        return created
    }

    override fun setOverlayOpacity(id: String, opacity: Int) {
        val clamped = opacity.coerceIn(0, 100)
        _overlays.value = _overlays.value.map { item ->
            if (item.id == id) item.copy(opacity = clamped) else item
        }
        saveOverlays()
    }

    private fun overlayDir(): File = File(tileDir(), "overlays")

    private fun overlayStateFile(): File = File(tileDir(), "overlays.json")

    private fun loadOverlays() {
        val file = overlayStateFile()
        if (!file.isFile) return
        val raw = runCatching { JSONArray(file.readText()) }.getOrNull() ?: return
        val loaded = ArrayList<MapOverlay>()
        for (index in 0 until raw.length()) {
            val item = raw.optJSONObject(index) ?: continue
            val id = item.optString("id")
            if (!id.matches(Regex("^[a-z0-9]{4,32}$"))) continue
            val path = File(overlayDir(), "$id.mbtiles")
            if (!path.isFile) continue
            val mb = runCatching { MbTilesStore(path) }.getOrNull() ?: continue
            mb.setMaxBytes(ABSOLUTE_MAX_BYTES)
            mb.sharedBudget = { peerStores() to _maxBytes.value }
            synchronized(overlayStores) { overlayStores[id] = mb }
            loaded.add(
                MapOverlay(
                    id = id,
                    name = item.optString("name").take(80),
                    visible = item.optBoolean("visible", true),
                    opacity = item.optInt("opacity", 100).coerceIn(0, 100),
                    file = path,
                ),
            )
        }
        _overlays.value = loaded
        refreshUsed()
    }

    private fun saveOverlays() {
        val array = JSONArray()
        _overlays.value.forEach { item ->
            array.put(
                JSONObject()
                    .put("id", item.id)
                    .put("name", item.name)
                    .put("visible", item.visible)
                    .put("opacity", item.opacity),
            )
        }
        runCatching { overlayStateFile().writeText(array.toString()) }
    }

    private fun acceptsMbtiles(file: File): Boolean {
        val db = SQLiteDatabase.openDatabase(
            file.absolutePath,
            null,
            SQLiteDatabase.OPEN_READONLY,
        )
        return try {
            val exists = db.rawQuery(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tiles'",
                null,
            ).use { it.moveToFirst() }
            if (!exists) return false
            val columns = db.rawQuery("PRAGMA table_info(tiles)", null).use { cursor ->
                buildSet {
                    val nameIdx = cursor.getColumnIndex("name")
                    while (cursor.moveToNext()) {
                        if (nameIdx >= 0) add(cursor.getString(nameIdx))
                    }
                }
            }
            listOf("zoom_level", "tile_column", "tile_row", "tile_data").all { it in columns }
        } finally {
            db.close()
        }
    }

    override fun isOnline(): Boolean {
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
            ?: return false
        val network = cm.activeNetwork ?: return false
        val caps = cm.getNetworkCapabilities(network) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    override fun cancelPrefetch() {
        cancelled.set(true)
        prefetchJob?.cancel()
        prefetchJob = null
        _prefetch.value = PrefetchProgress(message = I18n.t(R.string.tile_prefetch_cancelled))
        _toast.value = I18n.t(R.string.tile_prefetch_cancelled)
    }

    override fun prefetchVisible(
        north: Double,
        east: Double,
        south: Double,
        west: Double,
        zoom: Int,
        zoomDelta: Int,
    ) {
        val userFond = activeBasemap in _localBasemaps.value
        val visibleOverlays = _overlays.value.map {
            MapOverlaySpec(it.id, it.visible, it.opacity)
        }
        val plan = MapLayers.prefetchTargets(
            activeBasemap,
            visibleOverlays,
            _hillshade.value.visible,
            userFond,
        )
        if (plan.network.isEmpty()) {
            val kept = if (userFond && !_hillshade.value.visible) {
                R.string.map_pmtiles_keep
            } else {
                R.string.map_cache_live
            }
            _toast.value = I18n.t(kept)
            _prefetch.value = PrefetchProgress(message = I18n.t(kept))
            return
        }
        if (!isOnline()) {
            _toast.value = I18n.t(R.string.tile_offline_cache_only)
            return
        }
        cancelPrefetch()
        cancelled.set(false)
        val range = TileCacheMath.clampZoomRange(zoom, zoomDelta)
        val zone = TileCacheMath.countTiles(north, east, south, west, range.first, range.last)
        if (zone <= 0) {
            _toast.value = I18n.t(R.string.tile_nothing_prefetch)
            return
        }
        if (zone > MapLayers.MAX_PREFETCH_TILES) {
            _toast.value = I18n.t(R.string.tile_area_too_large, zone, MapLayers.MAX_PREFETCH_TILES)
            return
        }
        val total = zone * plan.network.size
        _prefetch.value = PrefetchProgress(
            running = true,
            done = 0,
            total = total,
            zoom = range.first,
            message = "0 / $total",
        )
        _toast.value = I18n.t(R.string.tile_prefetch_start, total, range.first, range.last)
        prefetchJob = scope.launch(Dispatchers.IO) {
            var done = 0
            var errors = 0
            try {
                val passesToRun = plan.network.map { id -> prefetchStore(id) to prefetchUrl(id) }
                for ((target, template) in passesToRun) {
                for ((z, x, y) in TileCacheMath.iterTiles(north, east, south, west, range.first, range.last)) {
                    if (!isActive || cancelled.get()) break
                    if (target.hasTile(z, x, y)) {
                        done++
                    } else {
                        val data = downloadTile(template, z, x, y)
                        if (data != null) {
                            target.putTile(z, x, y, data)
                            done++
                        } else {
                            errors++
                            done++
                        }
                        delay(PREFETCH_PACE_MS)
                    }
                    if (done % 5 == 0 || done == total) {
                        val msg = "$done / $total · z$z"
                        withContext(Dispatchers.Main) {
                            _prefetch.value = PrefetchProgress(
                                running = true,
                                done = done,
                                total = total,
                                zoom = z,
                                message = msg,
                            )
                        }
                    }
                }
                }
            } finally {
                enforceLru()
                withContext(Dispatchers.Main) {
                    refreshUsed()
                    prefetchJob = null
                    if (cancelled.get()) {
                        _prefetch.value = PrefetchProgress(message = I18n.t(R.string.tile_prefetch_cancelled))
                    } else if (errors > 0) {
                        _prefetch.value = PrefetchProgress(
                            running = false,
                            done = done,
                            total = total,
                            message = I18n.t(R.string.tile_prefetch_errors, errors),
                        )
                        _toast.value = I18n.t(R.string.tile_prefetch_incomplete, errors)
                    } else {
                        _prefetch.value = PrefetchProgress(
                            running = false,
                            done = total,
                            total = total,
                            message = I18n.t(R.string.fetch_complete),
                        )
                        _toast.value = I18n.t(R.string.tile_prefetch_done, TileCacheMath.formatBytes(_usedBytes.value))
                    }
                }
            }
        }
    }

    /**
     * Prefetch IGN uniquement (règle 12) — jamais tile.openstreetmap.org en masse.
     * TILEROW = Y XYZ (pas de flip TMS). UA explicite. Pas de cache si statut ≠ 200 / type invalide.
     */
    private fun downloadTile(template: String, zoom: Int, x: Int, y: Int): ByteArray? {
        if (!template.contains("{z}")) return null
        val url = URL(
            template
                .replace("{z}", zoom.toString())
                .replace("{x}", x.toString())
                .replace("{y}", y.toString()),
        )
        return try {
            val conn = (url.openConnection() as HttpURLConnection).apply {
                connectTimeout = 8_000
                readTimeout = 8_000
                setRequestProperty(
                    "User-Agent",
                    MapLayers.httpUserAgent(BuildConfig.VERSION_NAME),
                )
                setRequestProperty("Accept", "image/png,image/jpeg,image/webp,*/*")
                instanceFollowRedirects = true
            }
            val code = conn.responseCode
            if (code != HttpURLConnection.HTTP_OK) {
                conn.errorStream?.close()
                conn.disconnect()
                return null
            }
            val ctype = (conn.contentType ?: "").substringBefore(';').trim().lowercase()
            if (ctype.isNotEmpty() && ctype !in ALLOWED_CONTENT_TYPES) {
                conn.disconnect()
                return null
            }
            try {
                conn.inputStream.use { stream ->
                    validateTileBytes(stream.readBytes())
                }
            } finally {
                conn.disconnect()
            }
        } catch (_: Exception) {
            null
        }
    }

    private fun validateTileBytes(data: ByteArray): ByteArray? {
        if (data.size < 8 || data.size > 2_000_000) return null
        if (data[0] == '<'.code.toByte()) return null
        if (!data.hasPrefix(PNG_MAGIC) && !data.hasPrefix(JPEG_MAGIC) && !data.isWebp()) return null
        return data
    }

    private fun readMaxBytes(): Long =
        appPrefs.getLong(KEY_MAX, DEFAULT_MAX_BYTES).coerceIn(MIN_MAX_BYTES, ABSOLUTE_MAX_BYTES)

    private fun measureUsedBytes(): Long {
        val plan = store.usedBytes()
        val orthoFile = mbtilesPath(plan = false)
        val ortho = if (orthoFile.isFile) MbTilesStore(orthoFile).usedBytes() else 0L
        val eox = eoxStore?.usedBytes() ?: filePayload(File(tileDir(), "eox.mbtiles"))
        val overlayBytes = synchronized(overlayStores) {
            overlayStores.values.sumOf { runCatching { it.usedBytes() }.getOrDefault(0L) }
        }
        val dem = terrariumStore?.usedBytes() ?: filePayload(File(tileDir(), "terrarium.mbtiles"))
        return plan + ortho + eox + overlayBytes + dem
    }

    companion object {
        const val DEFAULT_MAX_BYTES = 300L * 1024 * 1024
        const val MIN_MAX_BYTES = 50L * 1024 * 1024
        const val ABSOLUTE_MAX_BYTES = 2L * 1024 * 1024 * 1024
        const val DEFAULT_ZOOM_DELTA = 2
        private const val KEY_MAX = "max_bytes"
        private const val KEY_HILL_VISIBLE = "hillshade_visible"
        private const val KEY_HILL_OPACITY = "hillshade_opacity"
        private const val PREFETCH_PACE_MS = 500L
        private val PNG_MAGIC = byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47)
        private val JPEG_MAGIC = byteArrayOf(0xFF.toByte(), 0xD8.toByte())
        private val ALLOWED_CONTENT_TYPES = setOf(
            "image/png",
            "image/jpeg",
            "image/jpg",
            "image/webp",
            "application/x-protobuf",
        )
    }
}

private fun ByteArray.isWebp(): Boolean =
    size >= 12 &&
        this[0] == 'R'.code.toByte() &&
        this[1] == 'I'.code.toByte() &&
        this[2] == 'F'.code.toByte() &&
        this[3] == 'F'.code.toByte() &&
        this[8] == 'W'.code.toByte() &&
        this[9] == 'E'.code.toByte() &&
        this[10] == 'B'.code.toByte() &&
        this[11] == 'P'.code.toByte()


internal class MbTilesStore(
    private val path: File,
) {
    @Volatile
    private var maxBytes: Long = TileCacheController.DEFAULT_MAX_BYTES

    internal var sharedBudget: (() -> Pair<List<MbTilesStore>, Long>)? = null

    fun setMaxBytes(bytes: Long) {
        maxBytes = bytes
    }

    init {
        path.parentFile?.mkdirs()
        ensureSchema()
    }

    private fun db(): SQLiteDatabase =
        SQLiteDatabase.openDatabase(path.absolutePath, null, SQLiteDatabase.OPEN_READWRITE or SQLiteDatabase.CREATE_IF_NECESSARY)

    private fun ensureSchema() {
        val con = db()
        try {
            con.execSQL(
                "CREATE TABLE IF NOT EXISTS metadata (name TEXT PRIMARY KEY, value TEXT)",
            )
            con.execSQL(
                """
                CREATE TABLE IF NOT EXISTS tiles (
                    zoom_level INTEGER,
                    tile_column INTEGER,
                    tile_row INTEGER,
                    tile_data BLOB,
                    accessed_at REAL,
                    PRIMARY KEY (zoom_level, tile_column, tile_row)
                )
                """.trimIndent(),
            )
            val columns = con.rawQuery("PRAGMA table_info(tiles)", null).use { cursor ->
                buildSet {
                    val nameIdx = cursor.getColumnIndex("name")
                    while (cursor.moveToNext()) {
                        if (nameIdx >= 0) add(cursor.getString(nameIdx))
                    }
                }
            }
            if ("accessed_at" !in columns) {
                con.execSQL("ALTER TABLE tiles ADD COLUMN accessed_at REAL")
            }
            ensureMapLibreMetadata(con)
            con.execSQL(
                """
                INSERT OR IGNORE INTO metadata (name, value) VALUES ('tile_provider', ?)
                """.trimIndent(),
                arrayOf(MapLayers.PROVIDER_IGN_PLAN),
            )
        } finally {
            con.close()
        }
    }

    fun ensureMapLibreMetadata() {
        val con = db()
        try {
            ensureMapLibreMetadata(con)
        } finally {
            con.close()
        }
    }

    private fun ensureMapLibreMetadata(con: SQLiteDatabase) {
        // Requis pour que MapLibre serve le raster via mbtiles:// (TileJSON interne).
        con.execSQL("INSERT OR IGNORE INTO metadata (name, value) VALUES ('name', 'plan')")
        con.execSQL("INSERT OR IGNORE INTO metadata (name, value) VALUES ('format', 'png')")
        con.execSQL("INSERT OR IGNORE INTO metadata (name, value) VALUES ('scheme', 'tms')")
        con.execSQL("INSERT OR IGNORE INTO metadata (name, value) VALUES ('type', 'baselayer')")
        con.execSQL("INSERT OR IGNORE INTO metadata (name, value) VALUES ('minzoom', '0')")
        con.execSQL("INSERT OR IGNORE INTO metadata (name, value) VALUES ('maxzoom', '19')")
    }

    fun hasTile(zoom: Int, x: Int, y: Int): Boolean = getTile(zoom, x, y) != null

    fun getTile(zoom: Int, x: Int, y: Int): ByteArray? {
        if (!TileCacheMath.validTileIndex(zoom, x, y)) return null
        val rowY = TileCacheMath.xyzToTmsY(zoom, y)
        val con = db()
        try {
            con.rawQuery(
                """
                SELECT tile_data FROM tiles
                WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?
                """.trimIndent(),
                arrayOf(zoom.toString(), x.toString(), rowY.toString()),
            ).use { cursor ->
                if (!cursor.moveToFirst()) return null
                val now = System.currentTimeMillis() / 1000.0
                con.execSQL(
                    """
                    UPDATE tiles SET accessed_at = ?
                    WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?
                    """.trimIndent(),
                    arrayOf<Any>(now, zoom, x, rowY),
                )
                return cursor.getBlob(0)
            }
        } finally {
            con.close()
        }
    }

    fun putTile(zoom: Int, x: Int, y: Int, data: ByteArray) {
        if (!TileCacheMath.validTileIndex(zoom, x, y) || data.isEmpty()) return
        val rowY = TileCacheMath.xyzToTmsY(zoom, y)
        val now = System.currentTimeMillis() / 1000.0
        val con = db()
        try {
            con.execSQL(
                """
                INSERT OR REPLACE INTO tiles
                    (zoom_level, tile_column, tile_row, tile_data, accessed_at)
                VALUES (?, ?, ?, ?, ?)
                """.trimIndent(),
                arrayOf<Any>(zoom, x, rowY, data, now),
            )
        } finally {
            con.close()
        }
        enforceLru()
        val budget = sharedBudget?.invoke()
        if (budget != null) {
            enforceSharedLru(budget.first, budget.second)
        }
    }

    fun usedBytes(): Long {
        if (!path.isFile) return 0L
        val con = db()
        try {
            con.rawQuery("SELECT COALESCE(SUM(LENGTH(tile_data)), 0) FROM tiles", null).use { cursor ->
                if (!cursor.moveToFirst()) return 0L
                return cursor.getLong(0)
            }
        } finally {
            con.close()
        }
    }

    fun clear() {
        if (!path.isFile) return
        val con = db()
        try {
            con.execSQL("DELETE FROM tiles")
            con.execSQL("VACUUM")
        } finally {
            con.close()
        }
    }

    fun enforceLru() {
        if (!path.isFile) return
        var con = db()
        try {
            while (true) {
                val used = con.rawQuery("SELECT COALESCE(SUM(LENGTH(tile_data)), 0) FROM tiles", null).use { c ->
                    if (c.moveToFirst()) c.getLong(0) else 0L
                }
                if (used <= maxBytes) break
                val victim = con.rawQuery(
                    """
                    SELECT zoom_level, tile_column, tile_row
                    FROM tiles
                    ORDER BY COALESCE(accessed_at, 0) ASC, rowid ASC
                    LIMIT 1
                    """.trimIndent(),
                    null,
                ).use { c ->
                    if (!c.moveToFirst()) return
                    Triple(c.getInt(0), c.getInt(1), c.getInt(2))
                }
                con.execSQL(
                    "DELETE FROM tiles WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?",
                    arrayOf(victim.first, victim.second, victim.third),
                )
            }
        } finally {
            con.close()
        }
    }

    fun peekOldest(): OldestTile? {
        if (!path.isFile) return null
        val con = db()
        try {
            con.rawQuery(
                """
                SELECT COALESCE(accessed_at, 0), zoom_level, tile_column, tile_row
                FROM tiles
                ORDER BY COALESCE(accessed_at, 0) ASC, rowid ASC
                LIMIT 1
                """.trimIndent(),
                null,
            ).use { cursor ->
                if (!cursor.moveToFirst()) return null
                return OldestTile(cursor.getDouble(0), cursor.getInt(1), cursor.getInt(2), cursor.getInt(3))
            }
        } finally {
            con.close()
        }
    }

    fun deleteTile(zoom: Int, column: Int, row: Int): Boolean {
        if (!path.isFile) return false
        val con = db()
        try {
            con.execSQL(
                "DELETE FROM tiles WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?",
                arrayOf(zoom, column, row),
            )
            return true
        } finally {
            con.close()
        }
    }
}

internal data class OldestTile(
    val accessedAt: Double,
    val zoom: Int,
    val column: Int,
    val row: Int,
)

internal object SharedTileLru {
    /** Index du fichier dont la tuile la plus ancienne part. -1 si la somme tient. */
    fun victimIndex(accessedAt: List<Double?>, usedBytes: List<Long>, maxBytes: Long): Int {
        if (usedBytes.sum() <= maxBytes) return -1
        var best = -1
        var bestAt = Double.POSITIVE_INFINITY
        for (index in accessedAt.indices) {
            val at = accessedAt[index] ?: continue
            if (at < bestAt) {
                bestAt = at
                best = index
            }
        }
        return best
    }
}

internal fun enforceSharedLru(stores: List<MbTilesStore>, maxBytes: Long) {
    val cap = maxBytes.coerceAtLeast(0L)
    repeat(100_000) {
        val used = stores.map { it.usedBytes() }
        val times = stores.map { it.peekOldest()?.accessedAt }
        val index = SharedTileLru.victimIndex(times, used, cap)
        if (index < 0) return
        val victim = stores[index].peekOldest() ?: return
        if (!stores[index].deleteTile(victim.zoom, victim.column, victim.row)) return
    }
}

private fun ByteArray.hasPrefix(prefix: ByteArray): Boolean {
    if (size < prefix.size) return false
    for (i in prefix.indices) {
        if (this[i] != prefix[i]) return false
    }
    return true
}

object TileCacheMath {
    fun clampZoomRange(current: Int, delta: Int, minZoom: Int = 0, maxZoom: Int = 19): IntRange {
        val lo = current.coerceIn(minZoom, maxZoom)
        val hi = (lo + delta.coerceAtLeast(0)).coerceAtMost(maxZoom)
        return lo..hi
    }

    fun formatBytes(bytes: Long): String {
        if (bytes < 1024) return "$bytes o"
        val kb = bytes / 1024.0
        if (kb < 1024) return String.format("%.0f Ko", kb)
        val mb = kb / 1024.0
        if (mb < 1024) return String.format("%.1f Mo", mb)
        return String.format("%.2f Go", mb / 1024.0)
    }

    fun directorySize(root: File): Long {
        if (!root.exists()) return 0L
        var total = 0L
        root.walkTopDown().forEach { if (it.isFile) total += it.length() }
        return total
    }

    fun xyzToTmsY(zoom: Int, y: Int): Int = (1 shl zoom) - 1 - y

    fun validTileIndex(zoom: Int, x: Int, y: Int): Boolean {
        if (zoom < 0 || zoom > 22) return false
        val span = 1 shl zoom
        return x in 0 until span && y in 0 until span
    }

    fun lonToTileX(lon: Double, zoom: Int): Int {
        val span = 1 shl zoom
        val x = ((lon + 180.0) / 360.0 * span).toInt()
        return x.coerceIn(0, span - 1)
    }

    fun latToTileY(lat: Double, zoom: Int): Int {
        val span = 1 shl zoom
        val clampedLat = lat.coerceIn(-85.05112878, 85.05112878)
        val rad = Math.toRadians(clampedLat)
        val y = ((1.0 - ln(tan(rad) + 1.0 / cos(rad)) / Math.PI) / 2.0 * span).toInt()
        return y.coerceIn(0, span - 1)
    }

    fun countTiles(
        north: Double,
        east: Double,
        south: Double,
        west: Double,
        zoomMin: Int,
        zoomMax: Int,
    ): Int = iterTiles(north, east, south, west, zoomMin, zoomMax).count()

    fun iterTiles(
        north: Double,
        east: Double,
        south: Double,
        west: Double,
        zoomMin: Int,
        zoomMax: Int,
    ): Sequence<Triple<Int, Int, Int>> = sequence {
        var zMin = zoomMin.coerceIn(0, 19)
        var zMax = zoomMax.coerceIn(0, 19)
        if (zMin > zMax) {
            zMin = zMax.also { zMax = zMin }
        }
        var latSouth = south
        var latNorth = north
        if (latSouth > latNorth) {
            latSouth = latNorth.also { latNorth = latSouth }
        }
        for (zoom in zMin..zMax) {
            val yMin = latToTileY(latNorth, zoom)
            val yMax = latToTileY(latSouth, zoom)
            val xRanges = if (west <= east) {
                listOf(lonToTileX(west, zoom) to lonToTileX(east, zoom))
            } else {
                listOf(lonToTileX(west, zoom) to (1 shl zoom) - 1, 0 to lonToTileX(east, zoom))
            }
            for (y in yMin..yMax) {
                for ((xMin, xMax) in xRanges) {
                    for (x in xMin..xMax) {
                        yield(Triple(zoom, x, y))
                    }
                }
            }
        }
    }
}