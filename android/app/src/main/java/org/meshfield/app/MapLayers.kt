// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

/**
 * Contrat de couches carte partagé avec Python (`map_layers.py`).
 * Fournisseur de tuiles interchangeable — hors de ces IDs métier GeoJSON.
 * Règle 12 : pas de prefetch / live massif vers tile.openstreetmap.org.
 */
object MapLayers {
    const val LAYER_NODES = "layer_nodes"
    const val LAYER_TELEMETRY = "layer_telemetry"
    const val LAYER_WAYPOINTS = "layer_waypoints"
    const val LAYER_ZONES = "layer_zones"
    const val LAYER_ROUTES = "layer_routes"
    const val LAYER_DRAFT = "layer_draft"
    const val LAYER_MEASURE = "layer_measure"
    const val LAYER_TRACES = "layer_traces"

    const val SOURCE_NODES = "source_nodes"
    const val SOURCE_TELEMETRY = "source_telemetry"
    const val SOURCE_WAYPOINTS = "source_waypoints"
    const val SOURCE_ZONES = "source_zones"
    const val SOURCE_ROUTES = "source_routes"
    const val SOURCE_DRAFT = "source_draft"
    const val SOURCE_MEASURE = "source_measure"
    const val SOURCE_TRACES = "source_traces"

    const val ATTR_IGN = "© IGN · Licence Ouverte 2.0"
    const val ATTR_DEFAULT = ATTR_IGN

    const val PROVIDER_IGN_PLAN = "ign-plan"
    const val PROVIDER_IGN_ORTHO = "ign-ortho"
    const val PROVIDER_EOX = "eox-cloudless"
    const val PROVIDER_OPENFREEMAP = "openfreemap"
    const val PROVIDER_TERRARIUM = "terrarium"
    const val HILLSHADE_ID = "hillshade"
    const val TERRARIUM_URL =
        "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"

    /** Style MapLibre public figé. Pas le PNG natural-earth. */
    const val OPENFREEMAP_STYLE = "https://tiles.openfreemap.org/styles/liberty"

    /**
     * WMTS IGN Géoplateforme — XYZ : TILEROW={y} / TILECOL={x} tels que MapLibre/Leaflet
     * (pas de flip TMS). Fond live ; MBTiles = repli hors-ligne.
     */
    const val IGN_PLAN_URL =
        "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0" +
            "&LAYER=GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2&STYLE=normal&FORMAT=image/png" +
            "&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}"

    const val IGN_ORTHO_URL =
        "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0" +
            "&LAYER=ORTHOIMAGERY.ORTHOPHOTOS&STYLE=normal&FORMAT=image/jpeg" +
            "&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}"

    /**
     * EOx Cloudless 2020, WMTS GoogleMapsCompatible : {z}/{y}/{x} XYZ, sans flip TMS.
     * Le lot de zone n'est pas autorisé sur cet hôte public.
     */
    const val EOX_CLOUDLESS_URL =
        "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2020_3857/default/" +
            "GoogleMapsCompatible/{z}/{y}/{x}.jpg"

    fun httpUserAgent(versionName: String): String =
        "MeshField/$versionName (Android; cache MBTiles local; MapLibre)"

    /** Fond. Raster IGN / EOx, ou style vecteur OpenFreeMap. Pas de repli automatique. */
    data class BasemapSpec(
        val id: String,
        val role: String,
        val type: String,
        val url: String,
        val attributionKey: String,
        val labelKey: String,
    )

    private val catalog = listOf(
        BasemapSpec(
            PROVIDER_IGN_PLAN,
            "basemap",
            "raster",
            IGN_PLAN_URL,
            "map_attr_ign",
            "map_source_ign_plan",
        ),
        BasemapSpec(
            PROVIDER_IGN_ORTHO,
            "basemap",
            "raster",
            IGN_ORTHO_URL,
            "map_attr_ign",
            "map_source_ign_ortho",
        ),
        BasemapSpec(
            PROVIDER_EOX,
            "basemap",
            "raster",
            EOX_CLOUDLESS_URL,
            "map_attr_eox",
            "map_source_eox",
        ),
        BasemapSpec(
            PROVIDER_OPENFREEMAP,
            "basemap",
            "vector",
            OPENFREEMAP_STYLE,
            "map_attr_openfreemap",
            "map_source_openfreemap",
        ),
    )

    /** Un id hors catalogue retombe sur le plan IGN. */
    fun basemap(id: String): BasemapSpec = catalog.firstOrNull { it.id == id } ?: catalog.first()

    fun catalogIds(): List<String> = catalog.map { it.id }

    fun toggleBasemap(id: String): String =
        if (basemap(id).id == PROVIDER_IGN_ORTHO) PROVIDER_IGN_PLAN else PROVIDER_IGN_ORTHO

    /** Lot de zone : les deux IGN seulement. EOx et OpenFreeMap restent en direct. */
    fun bulkOk(id: String): Boolean {
        val known = basemap(id).id
        return known == PROVIDER_IGN_PLAN || known == PROVIDER_IGN_ORTHO
    }

    /**
     * Fond dessiné. Repli EOx seulement si le choix est un IGN et le point est hors emprise.
     * Un choix EOx ou OpenFreeMap n'est pas écrasé.
     */
    fun displayedBasemap(chosenId: String, lat: Double, lon: Double): String {
        val chosen = basemap(chosenId).id
        if ((chosen == PROVIDER_IGN_PLAN || chosen == PROVIDER_IGN_ORTHO) && !IgnCoverage.covers(lat, lon)) {
            return PROVIDER_EOX
        }
        return chosen
    }

    fun ignLiveUrl(id: String): String = basemap(id).url

    fun attributionRes(id: String): Int = when (basemap(id).attributionKey) {
        "map_attr_eox" -> R.string.map_attr_eox
        "map_attr_openfreemap" -> R.string.map_attr_openfreemap
        else -> R.string.map_attr_ign
    }

    fun labelRes(key: String): Int = when (key) {
        "map_source_ign_ortho" -> R.string.map_source_ign_ortho
        "map_source_eox" -> R.string.map_source_eox
        "map_source_openfreemap" -> R.string.map_source_openfreemap
        else -> R.string.map_source_ign_plan
    }

    /**
     * Le lot Terrarium est autorisé : la licence du registre AWS Open Data est
     * l’attribution Tilezen, sans interdiction de copie (joerd#223, joerd#228).
     */
    fun terrariumBulkOk(): Boolean = true

    fun overlayLayerId(id: String): String = "overlay-$id"

    /** Curseur 0–100 → raster-opacity MapLibre. */
    fun rasterOpacity(percent: Int): Float = percent.coerceIn(0, 100) / 100f

    /**
     * Surcouches visibles, dans l'ordre, sous [LAYER_WAYPOINTS].
     * Une ligne masquée n'entre pas dans le style.
     */
    fun overlayStack(overlays: List<MapOverlaySpec>): OverlayStack {
        val layers = ArrayList<OverlayLayerSpec>()
        for (item in overlays) {
            if (!item.visible) continue
            val id = overlayLayerId(item.id)
            val type = if (item.kind == "hillshade") "hillshade" else "raster"
            layers.add(OverlayLayerSpec(id, type, rasterOpacity(item.opacity)))
        }
        val order = ArrayList<String>(layers.size + 2)
        order.add("basemap")
        layers.forEach { order.add(it.id) }
        order.add(LAYER_WAYPOINTS)
        return OverlayStack(layers, order)
    }

    /** Plafond de zone, le même que Python `MAX_PREFETCH_TILES`. */
    const val MAX_PREFETCH_TILES = 2000

    /** Requêtes live simultanées pour un hôte autre qu'IGN. */
    const val LIVE_HOST_CONCURRENCY = 2

    const val IGN_HOST = "data.geopf.fr"

    fun limitsLiveHost(host: String): Boolean = host != IGN_HOST

    data class PrefetchPlan(val network: List<String>, val local: List<String>)

    /**
     * Fond visible + surcouches cochées. EOx et OpenFreeMap ne sont pas
     * téléchargés. Un MBTiles local coché est listé, pas récupéré sur le réseau.
     */
    fun prefetchTargets(
        basemapId: String,
        overlays: List<MapOverlaySpec>,
        hillshadeVisible: Boolean,
        externalBasemap: Boolean,
    ): PrefetchPlan {
        val network = ArrayList<String>(2)
        val shown = basemap(basemapId).id
        if ((shown == PROVIDER_IGN_PLAN || shown == PROVIDER_IGN_ORTHO) && !externalBasemap) {
            network.add(shown)
        }
        val local = ArrayList<String>()
        for (item in overlays) {
            if (!item.visible || item.id.isBlank()) continue
            local.add(item.id)
        }
        if (hillshadeVisible) network.add(PROVIDER_TERRARIUM)
        return PrefetchPlan(network, local)
    }

    fun layerCacheKey(kind: String, storedBytes: Long, liveFills: Boolean = false): String {
        val nbytes = storedBytes.coerceAtLeast(0L)
        if (kind == "live") return "map_cache_live"
        if (kind == "local") return if (nbytes > 0L) "map_cache_ready" else "map_cache_partial"
        if (nbytes <= 0L) return if (liveFills) "map_cache_partial" else "map_cache_live"
        return if (liveFills) "map_cache_ready" else "map_cache_partial"
    }

    fun activeCacheKey(layers: List<CacheLayer>): String {
        if (layers.isEmpty()) return "map_cache_partial"
        val keys = layers.map { layerCacheKey(it.kind, it.bytes, it.liveFills) }
        val first = keys.first()
        return if (keys.all { it == first }) first else "map_cache_partial"
    }

    fun basemapCacheKind(basemapId: String, external: Boolean = false): String {
        if (external) return "local"
        val shown = basemap(basemapId).id
        if (shown == PROVIDER_EOX || shown == PROVIDER_OPENFREEMAP) return "live"
        if (shown == PROVIDER_IGN_PLAN || shown == PROVIDER_IGN_ORTHO) return "prefetch"
        return "live"
    }

    fun cacheStateRes(key: String): Int = when (key) {
        "map_cache_ready" -> R.string.map_cache_ready
        "map_cache_partial" -> R.string.map_cache_partial
        else -> R.string.map_cache_live
    }
}

data class CacheLayer(
    val kind: String,
    val bytes: Long,
    val liveFills: Boolean = false,
)

data class MapOverlaySpec(
    val id: String,
    val visible: Boolean,
    val opacity: Int,
    val kind: String = "raster",
)

data class OverlayLayerSpec(
    val id: String,
    val type: String,
    val rasterOpacity: Float,
)

data class OverlayStack(
    val layers: List<OverlayLayerSpec>,
    val order: List<String>,
)
