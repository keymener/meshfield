// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.PointF
import android.graphics.RectF
import android.os.SystemClock
import android.view.ViewGroup
import androidx.core.view.ViewCompat
import android.widget.FrameLayout
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color as ComposeColor
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import kotlinx.coroutines.delay
import org.json.JSONArray
import org.json.JSONObject
import org.maplibre.android.MapLibre
import org.maplibre.android.camera.CameraPosition
import org.maplibre.android.camera.CameraUpdateFactory
import org.maplibre.android.geometry.LatLng
import org.maplibre.android.geometry.LatLngBounds
import org.maplibre.android.maps.ImageContent
import org.maplibre.android.maps.ImageStretches
import org.maplibre.android.maps.MapLibreMap
import org.maplibre.android.maps.MapView
import org.maplibre.android.maps.Style
import org.maplibre.geojson.Point as GeoPoint
import org.maplibre.android.style.expressions.Expression
import org.maplibre.android.style.layers.CircleLayer
import org.maplibre.android.style.layers.FillLayer
import org.maplibre.android.style.layers.HillshadeLayer
import org.maplibre.android.style.layers.LineLayer
import org.maplibre.android.style.layers.PropertyFactory
import org.maplibre.android.style.layers.RasterLayer
import org.maplibre.android.style.layers.SymbolLayer
import org.maplibre.android.style.sources.GeoJsonSource
import org.maplibre.android.style.sources.RasterDemSource
import org.maplibre.android.style.sources.RasterSource
import org.maplibre.android.style.sources.TileSet
import androidx.compose.runtime.collectAsState
import java.io.File

private val crumbColors = intArrayOf(
    0xFF6EB6FF.toInt(),
    0xFFF0A202.toInt(),
    0xFFFF5A5A.toInt(),
    0xFFC084FC.toInt(),
    0xFF34D399.toInt(),
    0xFFFB7185.toInt(),
)

private const val SOURCE_BASEMAP_OFFLINE = "basemap_offline"
private const val SOURCE_BASEMAP_LIVE = "basemap_live"
private const val LAYER_BASEMAP_OFFLINE = "layer_basemap_offline"
private const val LAYER_BASEMAP_LIVE = "layer_basemap_live"

@Composable
fun MapPane(
    nodes: List<MeshNode>,
    objects: List<TacticalObject>,
    draft: List<LatLon>,
    drawing: Boolean,
    placeAtFinger: Boolean = false,
    numbered: Boolean,
    /** Points brouillon (série) : marqueurs sans trait de liaison. */
    draftDots: Boolean = false,
    measuring: Boolean = false,
    routePick: Int?,
    basemapId: String,
    overlays: List<MapOverlay> = emptyList(),
    hillshade: HillshadeState = HillshadeState(),
    alertKey: String?,
    pulseNode: Int?,
    mission: MissionUiState,
    mapFocus: TacticalViewModel.MapFocus? = null,
    mapAction: TacticalViewModel.MapAction? = null,
    tilePort: TilePort,
    onMapActionConsumed: () -> Unit = {},
    onViewport: (Double, Double, Double, Double, Int) -> Unit = { _, _, _, _, _ -> },
    onBearing: (Float) -> Unit = {},
    onMapReady: () -> Unit = {},
    onTap: (Double, Double) -> Unit,
    onDraftStep: (Int) -> Unit,
    onNode: (Int) -> Unit,
    onObject: (String, Int) -> Unit = { _, _ -> },
    onPan: () -> Unit,
    onUnlock: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tap by rememberUpdatedState(onTap)
    val stepTap by rememberUpdatedState(onDraftStep)
    val nodeTap by rememberUpdatedState(onNode)
    val objectTap by rememberUpdatedState(onObject)
    val pan by rememberUpdatedState(onPan)
    val unlock by rememberUpdatedState(onUnlock)
    val viewportCb by rememberUpdatedState(onViewport)
    val bearingCb by rememberUpdatedState(onBearing)
    val actionConsumed by rememberUpdatedState(onMapActionConsumed)
    val mapReadyCb by rememberUpdatedState(onMapReady)
    val interaction = remember {
        object {
            var drawing = false
            var placeAtFinger = false
            var lock = false
        }
    }
    var phase by remember { mutableStateOf(false) }
    LaunchedEffect(alertKey) {
        if (alertKey.isNullOrBlank()) {
            phase = false
            return@LaunchedEffect
        }
        val start = SystemClock.elapsedRealtime()
        while (SystemClock.elapsedRealtime() - start < 9_000) {
            phase = !phase
            delay(350)
        }
        phase = false
    }
    val centered = remember { booleanArrayOf(false) }
    val appliedFocus = remember { longArrayOf(Long.MIN_VALUE) }
    val mapHolder = remember { mutableStateOf<MapLibreMap?>(null) }
    val mapViewHolder = remember { mutableStateOf<MapView?>(null) }
    val applyCamera = remember { booleanArrayOf(true) }
    var centerRev by remember { mutableLongStateOf(0L) }
    val bumpCenter by rememberUpdatedState { centerRev += 1L }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val neon = "#39FF14"
    var basemapKey by remember { mutableStateOf("") }
    val opacitySig = overlays.joinToString("|") { "${it.id}:${it.opacity}:${it.visible}" } +
        "|h:${hillshade.opacity}:${hillshade.visible}"
    LaunchedEffect(opacitySig) {
        val style = mapHolder.value?.style ?: return@LaunchedEffect
        applyOverlayOpacity(style, overlays, hillshade)
    }
    val cacheUsed by tilePort.usedBytes.collectAsState()
    val localBasemaps by tilePort.localBasemaps.collectAsState()
    val userBasemap = basemapId in localBasemaps
    Box(modifier = modifier) {
        @Suppress("UNUSED_EXPRESSION")
        centerRev
        // Force la re-évaluation du style quand le cache MBTiles change (après Prefetch).
        @Suppress("UNUSED_EXPRESSION")
        cacheUsed
        AndroidView(
            modifier = Modifier.fillMaxSize(),
            factory = { ctx ->
                MapTileHttp.install(ctx)
                val mapView = MapView(ctx)
                mapView.layoutParams = FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT,
                )
                // Carte plein écran : ne pas appliquer les insets système au MapView.
                mapView.fitsSystemWindows = false
                ViewCompat.setOnApplyWindowInsetsListener(mapView) { v, insets ->
                    if (v.paddingLeft != 0 || v.paddingTop != 0 ||
                        v.paddingRight != 0 || v.paddingBottom != 0
                    ) {
                        v.setPadding(0, 0, 0, 0)
                    }
                    insets
                }
                // Attribution IGN : Compose (MainActivity) avec insets navigation — pas ici.
                mapView.getMapAsync { map ->
                    map.uiSettings.isAttributionEnabled = false
                    map.uiSettings.isLogoEnabled = false
                    map.setMinZoomPreference(2.0)
                    map.setMaxZoomPreference(19.0)
                    mapHolder.value = map
                    basemapKey = styleCacheKey(basemapId, tilePort, overlays, hillshade, userBasemap)
                    loadBasemap(map, basemapId, tilePort, overlays, hillshade, userBasemap) { style ->
                        ensureHillshade(style, hillshade, tilePort)
                        ensureRasterOverlays(style, overlays)
                        ensureGeoLayers(style)
                        map.addOnMapClickListener { point ->
                            if (interaction.lock) return@addOnMapClickListener false
                            if (interaction.drawing) {
                                val at = if (interaction.placeAtFinger) {
                                    point
                                } else {
                                    map.cameraPosition.target ?: point
                                }
                                tap(at.latitude, at.longitude)
                                return@addOnMapClickListener true
                            }
                            val screen = map.projection.toScreenLocation(point)
                            val density = mapView.resources.displayMetrics.density
                            val objectHit = pickObjectFeature(map, screen, density)
                            val kind = objectHit?.getStringProperty("kind")
                            val objectId = objectHit?.getNumberProperty("objectId")?.toDouble()?.toInt()
                            if (kind != null && objectId != null) {
                                objectTap(kind, objectId)
                                return@addOnMapClickListener true
                            }
                            val hits = map.queryRenderedFeatures(
                                screen,
                                MapLayers.LAYER_NODES,
                                "${MapLayers.LAYER_NODES}-labels",
                            )
                            val num = hits.firstOrNull()?.getNumberProperty("num")?.toDouble()?.toInt()
                            if (num != null) {
                                nodeTap(num)
                                return@addOnMapClickListener true
                            }
                            val steps = map.queryRenderedFeatures(screen, "${MapLayers.LAYER_DRAFT}-symbols")
                            val step = steps.firstOrNull()?.getNumberProperty("index")?.toDouble()?.toInt()
                            if (step != null) {
                                stepTap(step)
                                return@addOnMapClickListener true
                            }
                            false
                        }
                        map.addOnCameraMoveListener {
                            bearingCb(map.cameraPosition.bearing.toFloat())
                        }
                        map.addOnCameraIdleListener {
                            if (!applyCamera[0]) pan()
                            reportViewport(map, viewportCb)
                            bearingCb(map.cameraPosition.bearing.toFloat())
                            bumpCenter()
                        }
                        mapReadyCb()
                        mapView.post {
                            reportViewport(map, viewportCb)
                            bearingCb(map.cameraPosition.bearing.toFloat())
                        }
                    }
                }
                mapViewHolder.value = mapView
                mapView
            },
            update = { mapView ->
                interaction.drawing = drawing
                interaction.placeAtFinger = placeAtFinger
                interaction.lock = mission.lock
                val map = mapHolder.value ?: return@AndroidView
                val wantKey = styleCacheKey(basemapId, tilePort, overlays, hillshade, userBasemap)
                if (wantKey != basemapKey) {
                    basemapKey = wantKey
                    loadBasemap(map, basemapId, tilePort, overlays, hillshade, userBasemap) { style ->
                        ensureHillshade(style, hillshade, tilePort)
                        ensureRasterOverlays(style, overlays)
                        ensureGeoLayers(style)
                        refreshGeoJson(
                            map, style, nodes, objects, draft, measuring, numbered, draftDots,
                            routePick, mission, alertKey, pulseNode, phase, neon,
                        )
                    }
                    return@AndroidView
                }
                map.uiSettings.setAllGesturesEnabled(!mission.lock)
                if (!mission.lock) {
                    map.uiSettings.isRotateGesturesEnabled = true
                }
                if (!centered[0]) {
                    val self = MissionLogic.centerNode(nodes)
                    if (self?.lat != null && self.lon != null) {
                        map.cameraPosition = CameraPosition.Builder()
                            .target(LatLng(self.lat, self.lon))
                            .zoom(14.0)
                            .build()
                        centered[0] = true
                    }
                }
                val focus = mapFocus
                if (focus != null && focus.token != appliedFocus[0]) {
                    appliedFocus[0] = focus.token
                    applyCamera[0] = true
                    val zoom = map.cameraPosition.zoom.coerceAtLeast(15.0)
                    map.animateCamera(
                        CameraUpdateFactory.newLatLngZoom(LatLng(focus.lat, focus.lon), zoom),
                    )
                    mapView.postDelayed({ applyCamera[0] = false }, 400)
                } else {
                    val bounds = mission.fitBounds
                    if (bounds != null && mission.followActive && !mission.followPaused) {
                        applyCamera[0] = true
                        val llb = LatLngBounds.Builder()
                            .include(LatLng(bounds.north, bounds.west))
                            .include(LatLng(bounds.south, bounds.east))
                            .build()
                        map.animateCamera(CameraUpdateFactory.newLatLngBounds(llb, 48))
                        mapView.postDelayed({ applyCamera[0] = false }, 400)
                    }
                }
                mapAction?.let { action ->
                    when (action) {
                        TacticalViewModel.MapAction.ZoomIn -> map.animateCamera(CameraUpdateFactory.zoomIn())
                        TacticalViewModel.MapAction.ZoomOut -> map.animateCamera(CameraUpdateFactory.zoomOut())
                        TacticalViewModel.MapAction.Recenter -> {
                            val target = MissionLogic.centerNode(nodes)
                            if (target?.lat != null && target.lon != null) {
                                map.animateCamera(
                                    CameraUpdateFactory.newLatLng(LatLng(target.lat, target.lon)),
                                )
                            }
                        }
                        TacticalViewModel.MapAction.ResetNorth -> {
                            val cam = map.cameraPosition
                            map.animateCamera(
                                CameraUpdateFactory.newCameraPosition(
                                    CameraPosition.Builder(cam).bearing(0.0).tilt(0.0).build(),
                                ),
                            )
                        }
                        is TacticalViewModel.MapAction.FitBounds -> {
                            applyCamera[0] = true
                            val llb = LatLngBounds.Builder()
                                .include(LatLng(action.north, action.west))
                                .include(LatLng(action.south, action.east))
                                .build()
                            map.animateCamera(CameraUpdateFactory.newLatLngBounds(llb, 64))
                            mapView.postDelayed({ applyCamera[0] = false }, 400)
                        }
                    }
                    actionConsumed()
                }
                map.style?.let { style ->
                    refreshGeoJson(
                        map, style, nodes, objects, draft, measuring, numbered, draftDots,
                        routePick, mission, alertKey, pulseNode, phase, neon,
                    )
                }
            },
        )
        if (drawing && !placeAtFinger) {
            PoseReticle(
                fluorescent = measuring,
                modifier = Modifier.align(Alignment.Center),
            )
        }
        if (measuring && draft.isNotEmpty()) {
            val map = mapHolder.value
            val end = map?.cameraPosition?.target
            val livePts = if (end != null) {
                draft + LatLon(end.latitude, end.longitude)
            } else {
                draft
            }
            val liveDist = MissionLogic.pathDistanceLabel(livePts)
            if (liveDist.isNotBlank()) {
                Text(
                    liveDist,
                    color = ComposeColor(0xFF39FF14),
                    fontSize = 16.sp,
                    fontFamily = FontFamily.Monospace,
                    modifier = Modifier
                        .align(Alignment.Center)
                        .padding(top = 64.dp)
                        .background(ComposeColor(0xCC12160F))
                        .padding(horizontal = 10.dp, vertical = 4.dp),
                )
            }
        }
        if (mission.night) {
            Box(Modifier.fillMaxSize().background(ComposeColor(0x55000000)))
        }
        MapViewLifecycle(mapViewHolder.value, lifecycle)
        if (mission.lock) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(ComposeColor(0x44000000))
                    .pointerInput(Unit) {
                        detectTapGestures(onLongPress = { unlock() })
                    },
                contentAlignment = Alignment.BottomCenter,
            ) {
                Text(
                    stringResource(R.string.map_lock_hint),
                    color = ComposeColor(0xFFE7E1D1),
                    fontSize = 12.sp,
                    modifier = Modifier
                        .padding(10.dp)
                        .background(ComposeColor(0xFF12160F))
                        .padding(horizontal = 10.dp, vertical = 6.dp),
                )
            }
        }
    }
}

/** Holder pour relier le cycle de vie au MapView MapLibre. */
@Composable
private fun MapViewLifecycle(mapView: MapView?, lifecycle: Lifecycle) {
    DisposableEffect(lifecycle, mapView) {
        if (mapView == null) {
            onDispose { }
        } else {
            val observer = LifecycleEventObserver { _, event ->
                when (event) {
                    Lifecycle.Event.ON_START -> mapView.onStart()
                    Lifecycle.Event.ON_RESUME -> mapView.onResume()
                    Lifecycle.Event.ON_PAUSE -> mapView.onPause()
                    Lifecycle.Event.ON_STOP -> mapView.onStop()
                    Lifecycle.Event.ON_DESTROY -> mapView.onDestroy()
                    else -> Unit
                }
            }
            lifecycle.addObserver(observer)
            mapView.onStart()
            mapView.onResume()
            onDispose {
                lifecycle.removeObserver(observer)
                mapView.onPause()
                mapView.onStop()
            }
        }
    }
}

@Composable
private fun PoseReticle(
    fluorescent: Boolean = false,
    modifier: Modifier = Modifier,
) {
    val ink = if (fluorescent) ComposeColor(0xFF39FF14) else ComposeColor(0xFFE7E1D1)
    val core = if (fluorescent) ComposeColor(0xFF39FF14) else ComposeColor(0xFFF0A202)
    androidx.compose.foundation.Canvas(modifier = modifier.size(56.dp)) {
        val stroke = Stroke(width = if (fluorescent) 3.5.dp.toPx() else 2.5.dp.toPx())
        val r = size.minDimension * 0.42f
        drawCircle(color = ink, radius = r, style = stroke)
        val mid = Offset(size.width / 2f, size.height / 2f)
        val arm = size.minDimension * 0.28f
        drawLine(ink, Offset(mid.x - arm, mid.y), Offset(mid.x + arm, mid.y), strokeWidth = stroke.width)
        drawLine(ink, Offset(mid.x, mid.y - arm), Offset(mid.x, mid.y + arm), strokeWidth = stroke.width)
        drawCircle(color = core, radius = if (fluorescent) 4.dp.toPx() else 3.dp.toPx())
    }
}

private fun styleCacheKey(
    basemapId: String,
    tilePort: TilePort,
    overlays: List<MapOverlay>,
    hillshade: HillshadeState,
    userBasemap: Boolean,
): String {
    // payloadBytes (pas file.length) : le schéma SQLite vide ne doit pas figer un fond mort.
    val spec = MapLayers.basemap(basemapId)
    val overlayPart = overlays.joinToString(";") {
        "${it.id}:${if (it.visible) 1 else 0}:${it.file.length()}"
    }
    return buildString {
        append(spec.id)
        append("|")
        append(if (tilePort.isOnline()) "on" else "off")
        append("|")
        append(tilePort.payloadBytesFor(spec.id))
        append("|")
        append(overlayPart)
        append("|")
        append(if (hillshade.visible) "h1" else "h0")
        append(if (userBasemap) "|L" else "|C")
    }
}

/** mbtiles:// + chemin absolu → trois slashes (ex. mbtiles:///data/.../plan.mbtiles). */
internal fun mbtilesRasterUri(path: String): String {
    val abs = path.replace('\\', '/')
    // Éviter mbtiles:////data/... (quatre slashes) qui empêche MapLibre d'ouvrir le fichier.
    return if (abs.startsWith("/")) "mbtiles://$abs" else "mbtiles:///$abs"
}

internal fun mbtilesRasterUri(file: File): String = mbtilesRasterUri(file.absolutePath)

private fun loadBasemap(
    map: MapLibreMap,
    basemapId: String,
    tilePort: TilePort,
    overlays: List<MapOverlay>,
    hillshade: HillshadeState,
    userBasemap: Boolean,
    onLoaded: (Style) -> Unit,
) {
    val spec = MapLayers.basemap(basemapId)
    val builder = if (spec.type == "vector") {
        if (tilePort.isOnline()) {
            Style.Builder().fromUri(spec.url)
        } else {
            Style.Builder().fromJson(blankMapStyle())
        }
    } else {
        Style.Builder().fromJson(
            basemapStyleJson(basemapId, tilePort, overlays, hillshade, userBasemap),
        )
    }
    map.setStyle(builder, onLoaded)
}

/** Fond vide hors ligne pour la rue : pas de repli IGN, pas de MBTiles image. */
private fun blankMapStyle(): String =
    JSONObject()
        .put("version", 8)
        .put("glyphs", "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf")
        .put("sources", JSONObject())
        .put(
            "layers",
            JSONArray().put(
                JSONObject()
                    .put("id", "background")
                    .put("type", "background")
                    .put("paint", JSONObject().put("background-color", "#121816")),
            ),
        )
        .toString()

private fun basemapStyleJson(
    basemapId: String,
    tilePort: TilePort,
    overlays: List<MapOverlay>,
    hillshade: HillshadeState,
    userBasemap: Boolean,
): String {
    val spec = MapLayers.basemap(basemapId)
    if (spec.type == "vector") return blankMapStyle()
    val credit = if (userBasemap) {
        I18n.t(R.string.map_attr_local)
    } else {
        I18n.t(MapLayers.attributionRes(spec.id))
    }
    val offline = if (tilePort.payloadBytesFor(spec.id) > 0L) tilePort.mbtilesFile(spec.id) else null
    val online = tilePort.isOnline() && !userBasemap
    val sources = JSONObject()
    val layers = JSONArray()

    // Repli hors-ligne (sous le live) — overlays tactiques ajoutés ensuite au-dessus.
    if (offline != null) {
        sources.put(
            SOURCE_BASEMAP_OFFLINE,
            JSONObject()
                .put("type", "raster")
                .put("url", mbtilesRasterUri(offline))
                .put("tileSize", 256)
                .put("attribution", credit),
        )
        layers.put(
            JSONObject()
                .put("id", LAYER_BASEMAP_OFFLINE)
                .put("type", "raster")
                .put("source", SOURCE_BASEMAP_OFFLINE),
        )
    }

    // Fond live du catalogue (XYZ, sans flip TMS). Pas d’OSM.
    if (online) {
        sources.put(
            SOURCE_BASEMAP_LIVE,
            JSONObject()
                .put("type", "raster")
                .put("tiles", JSONArray().put(spec.url))
                .put("tileSize", 256)
                .put("maxzoom", 19)
                .put("attribution", credit),
        )
        layers.put(
            JSONObject()
                .put("id", LAYER_BASEMAP_LIVE)
                .put("type", "raster")
                .put("source", SOURCE_BASEMAP_LIVE),
        )
    }

    if (hillshade.visible) {
        appendHillshadeJson(sources, layers, tilePort, hillshade)
    }

    val creditLocal = I18n.t(R.string.map_attr_local)
    overlays.filter { it.visible && it.file.isFile }.forEach { ov ->
        val id = MapLayers.overlayLayerId(ov.id)
        sources.put(
            id,
            JSONObject()
                .put("type", "raster")
                .put("url", mbtilesRasterUri(ov.file))
                .put("tileSize", 256)
                .put("attribution", creditLocal),
        )
        layers.put(
            JSONObject()
                .put("id", id)
                .put("type", "raster")
                .put("source", id)
                .put(
                    "paint",
                    JSONObject().put("raster-opacity", MapLayers.rasterOpacity(ov.opacity).toDouble()),
                ),
        )
    }

    // Glyphs distants : libellés SymbolLayer (nœuds / objets). Cercles restent hors-ligne.
    return JSONObject()
        .put("version", 8)
        .put("glyphs", "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf")
        .put("sources", sources)
        .put("layers", layers)
        .toString()
}

private const val LAYER_HILLSHADE = "overlay-hillshade"

private fun appendHillshadeJson(
    sources: JSONObject,
    layers: JSONArray,
    tilePort: TilePort,
    hillshade: HillshadeState,
) {
    val file = File(tilePort.tileDir(), "terrarium.mbtiles")
    val source = JSONObject()
        .put("type", "raster-dem")
        .put("encoding", "terrarium")
        .put("tileSize", 256)
        .put("maxzoom", 15)
        .put("attribution", I18n.t(R.string.map_attr_hillshade))
    if (tilePort.isOnline()) {
        source.put("tiles", JSONArray().put(MapLayers.TERRARIUM_URL))
    } else if (file.isFile && file.length() > 0L) {
        source.put("url", mbtilesRasterUri(file))
    } else {
        return
    }
    sources.put(LAYER_HILLSHADE, source)
    layers.put(
        JSONObject()
            .put("id", LAYER_HILLSHADE)
            .put("type", "hillshade")
            .put("source", LAYER_HILLSHADE)
            .put(
                "paint",
                JSONObject().put(
                    "hillshade-exaggeration",
                    MapLayers.rasterOpacity(hillshade.opacity).toDouble(),
                ),
            ),
    )
}

private fun ensureHillshade(style: Style, hillshade: HillshadeState, tilePort: TilePort) {
    if (!hillshade.visible) {
        style.getLayer(LAYER_HILLSHADE)?.let { style.removeLayer(it) }
        return
    }
    if (style.getSource(LAYER_HILLSHADE) == null) {
        val file = File(tilePort.tileDir(), "terrarium.mbtiles")
        val endpoint = when {
            tilePort.isOnline() -> MapLayers.TERRARIUM_URL
            file.isFile && file.length() > 0L -> mbtilesRasterUri(file)
            else -> return
        }
        val tiles = TileSet("2.1.0", endpoint)
        tiles.encoding = "terrarium"
        tiles.maxZoom = 15f
        style.addSource(RasterDemSource(LAYER_HILLSHADE, tiles, 256))
    }
    if (style.getLayer(LAYER_HILLSHADE) == null) {
        val layer = HillshadeLayer(LAYER_HILLSHADE, LAYER_HILLSHADE).withProperties(
            PropertyFactory.hillshadeExaggeration(MapLayers.rasterOpacity(hillshade.opacity)),
        )
        val anchor = MapLayers.LAYER_ZONES
        if (style.getLayer(anchor) != null) style.addLayerBelow(layer, anchor)
        else style.addLayer(layer)
    }
}

private fun ensureRasterOverlays(style: Style, overlays: List<MapOverlay>) {
    overlays.filter { it.visible && it.file.isFile }.forEach { ov ->
        val id = MapLayers.overlayLayerId(ov.id)
        if (style.getSource(id) == null) {
            style.addSource(RasterSource(id, mbtilesRasterUri(ov.file), 256))
        }
        if (style.getLayer(id) == null) {
            val layer = RasterLayer(id, id).withProperties(
                PropertyFactory.rasterOpacity(MapLayers.rasterOpacity(ov.opacity)),
            )
            val anchor = MapLayers.LAYER_ZONES
            if (style.getLayer(anchor) != null) style.addLayerBelow(layer, anchor)
            else style.addLayer(layer)
        }
    }
}

private fun applyOverlayOpacity(
    style: Style,
    overlays: List<MapOverlay>,
    hillshade: HillshadeState,
) {
    overlays.forEach { ov ->
        val layer = style.getLayer(MapLayers.overlayLayerId(ov.id)) as? RasterLayer ?: return@forEach
        layer.setProperties(PropertyFactory.rasterOpacity(MapLayers.rasterOpacity(ov.opacity)))
    }
    val hill = style.getLayer(LAYER_HILLSHADE) as? HillshadeLayer ?: return
    hill.setProperties(PropertyFactory.hillshadeExaggeration(MapLayers.rasterOpacity(hillshade.opacity)))
}

private fun ensureGeoLayers(style: Style) {
    val empty = geoJson(emptyList())
    listOf(
        MapLayers.SOURCE_TRACES,
        MapLayers.SOURCE_ROUTES,
        MapLayers.SOURCE_ZONES,
        MapLayers.SOURCE_WAYPOINTS,
        MapLayers.SOURCE_DRAFT,
        MapLayers.SOURCE_NODES,
    ).forEach { id ->
        if (style.getSource(id) == null) {
            style.addSource(GeoJsonSource(id, empty))
        }
    }
    if (style.getLayer(MapLayers.LAYER_ZONES) == null) {
        style.addLayer(
            FillLayer(MapLayers.LAYER_ZONES, MapLayers.SOURCE_ZONES)
                .withProperties(
                    PropertyFactory.fillColor(Expression.get("fillColor")),
                    PropertyFactory.fillOpacity(
                        Expression.coalesce(Expression.get("fillOpacity"), Expression.literal(0.16f)),
                    ),
                ),
        )
        style.addLayer(
            LineLayer("${MapLayers.LAYER_ZONES}-case", MapLayers.SOURCE_ZONES)
                .withProperties(
                    PropertyFactory.lineColor("#0A0E0C"),
                    PropertyFactory.lineOpacity(0.9f),
                    PropertyFactory.lineWidth(
                        Expression.sum(Expression.get("lineWidth"), Expression.literal(2f)),
                    ),
                ),
        )
        style.addLayer(
            LineLayer("${MapLayers.LAYER_ZONES}-outline", MapLayers.SOURCE_ZONES)
                .withFilter(dashFilter(dashed = false))
                .withProperties(
                    PropertyFactory.lineColor(Expression.get("lineColor")),
                    PropertyFactory.lineWidth(Expression.get("lineWidth")),
                ),
        )
        style.addLayer(
            LineLayer("${MapLayers.LAYER_ZONES}-outline-dash", MapLayers.SOURCE_ZONES)
                .withFilter(dashFilter(dashed = true))
                .withProperties(
                    PropertyFactory.lineColor(Expression.get("lineColor")),
                    PropertyFactory.lineWidth(Expression.get("lineWidth")),
                    PropertyFactory.lineDasharray(arrayOf(2f, 1f)),
                ),
        )
    }
    if (style.getLayer(MapLayers.LAYER_TRACES) == null) {
        style.addLayer(
            LineLayer(MapLayers.LAYER_TRACES, MapLayers.SOURCE_TRACES)
                .withProperties(
                    PropertyFactory.lineColor(Expression.get("color")),
                    PropertyFactory.lineWidth(Expression.get("width")),
                ),
        )
    }
    if (style.getLayer(MapLayers.LAYER_ROUTES) == null) {
        style.addLayer(
            LineLayer("${MapLayers.LAYER_ROUTES}-case", MapLayers.SOURCE_ROUTES)
                .withProperties(
                    PropertyFactory.lineColor("#0A0E0C"),
                    PropertyFactory.lineOpacity(0.9f),
                    PropertyFactory.lineWidth(
                        Expression.sum(Expression.get("width"), Expression.literal(2f)),
                    ),
                ),
        )
        style.addLayer(
            LineLayer(MapLayers.LAYER_ROUTES, MapLayers.SOURCE_ROUTES)
                .withFilter(dashFilter(dashed = false))
                .withProperties(
                    PropertyFactory.lineColor(Expression.get("color")),
                    PropertyFactory.lineWidth(Expression.get("width")),
                ),
        )
        style.addLayer(
            LineLayer("${MapLayers.LAYER_ROUTES}-dash", MapLayers.SOURCE_ROUTES)
                .withFilter(dashFilter(dashed = true))
                .withProperties(
                    PropertyFactory.lineColor(Expression.get("color")),
                    PropertyFactory.lineWidth(Expression.get("width")),
                    PropertyFactory.lineDasharray(arrayOf(2f, 1f)),
                ),
        )
    }
    if (style.getLayer(MapLayers.LAYER_DRAFT) == null) {
        style.addLayer(
            LineLayer(MapLayers.LAYER_DRAFT, MapLayers.SOURCE_DRAFT)
                .withProperties(
                    PropertyFactory.lineColor(Expression.get("color")),
                    PropertyFactory.lineWidth(Expression.get("width")),
                ),
        )
        style.addLayer(
            CircleLayer("${MapLayers.LAYER_DRAFT}-symbols", MapLayers.SOURCE_DRAFT)
                .withProperties(
                    PropertyFactory.circleRadius(8f),
                    PropertyFactory.circleColor(Expression.get("color")),
                    PropertyFactory.circleStrokeColor("#FFFFFF"),
                    PropertyFactory.circleStrokeWidth(1.5f),
                ),
        )
    }
    ensureGlyphs(style)
    if (style.getLayer(MapLayers.LAYER_WAYPOINTS) == null) {
        style.addLayer(
            CircleLayer("${MapLayers.LAYER_WAYPOINTS}-steps", MapLayers.SOURCE_WAYPOINTS)
                .withFilter(Expression.eq(Expression.get("marker"), Expression.literal("step")))
                .withProperties(
                    PropertyFactory.circleRadius(Expression.get("radius")),
                    PropertyFactory.circleColor(Expression.get("color")),
                    PropertyFactory.circleStrokeColor("#0A0E0C"),
                    PropertyFactory.circleStrokeWidth(2.5f),
                ),
        )
        style.addLayer(
            SymbolLayer("${MapLayers.LAYER_WAYPOINTS}-shadow", MapLayers.SOURCE_WAYPOINTS)
                .withFilter(Expression.eq(Expression.get("marker"), Expression.literal("role")))
                .withProperties(
                    PropertyFactory.iconImage(Expression.get("iconImage")),
                    PropertyFactory.iconSize(
                        Expression.product(Expression.get("iconSize"), Expression.literal(1.08f)),
                    ),
                    PropertyFactory.iconColor("#0A0E0C"),
                    PropertyFactory.iconOpacity(0.9f),
                    PropertyFactory.iconHaloColor("#0A0E0C"),
                    PropertyFactory.iconHaloWidth(1.3f),
                    PropertyFactory.iconHaloBlur(0.25f),
                    PropertyFactory.iconAllowOverlap(true),
                    PropertyFactory.iconIgnorePlacement(true),
                ),
        )
        style.addLayer(
            SymbolLayer(MapLayers.LAYER_WAYPOINTS, MapLayers.SOURCE_WAYPOINTS)
                .withFilter(Expression.eq(Expression.get("marker"), Expression.literal("role")))
                .withProperties(
                    PropertyFactory.iconImage(Expression.get("iconImage")),
                    PropertyFactory.iconSize(Expression.get("iconSize")),
                    PropertyFactory.iconColor(Expression.get("iconColor")),
                    PropertyFactory.iconOpacity(Expression.get("iconOpacity")),
                    PropertyFactory.iconHaloColor("#F7FFF8"),
                    PropertyFactory.iconHaloWidth(1f),
                    PropertyFactory.iconAllowOverlap(true),
                    PropertyFactory.iconIgnorePlacement(true),
                ),
        )
        style.addLayer(
            SymbolLayer("${MapLayers.LAYER_WAYPOINTS}-labels", MapLayers.SOURCE_WAYPOINTS)
                .withFilter(
                    Expression.any(
                        Expression.eq(Expression.get("marker"), Expression.literal("role")),
                        Expression.eq(Expression.get("chip"), Expression.literal(1)),
                    ),
                )
                .withProperties(*mapChipTextProps()),
        )
        style.addLayer(
            SymbolLayer("${MapLayers.LAYER_WAYPOINTS}-steps-labels", MapLayers.SOURCE_WAYPOINTS)
                .withFilter(
                    Expression.all(
                        Expression.eq(Expression.get("marker"), Expression.literal("step")),
                        Expression.neq(Expression.get("chip"), Expression.literal(1)),
                    ),
                )
                .withProperties(*mapLabelTextProps("#F7FFF8")),
        )
    }
    if (style.getLayer("${MapLayers.LAYER_ZONES}-labels") == null) {
        style.addLayer(
            SymbolLayer("${MapLayers.LAYER_ZONES}-labels", MapLayers.SOURCE_ZONES)
                .withProperties(*mapChipTextProps()),
        )
    }
    if (style.getLayer(MapLayers.LAYER_NODES) == null) {
        style.addLayer(
            CircleLayer(MapLayers.LAYER_NODES, MapLayers.SOURCE_NODES)
                .withProperties(
                    PropertyFactory.circleRadius(Expression.get("radius")),
                    PropertyFactory.circleColor(Expression.get("color")),
                    PropertyFactory.circleStrokeColor("#FFFFFF"),
                    PropertyFactory.circleStrokeWidth(Expression.get("stroke")),
                ),
        )
        style.addLayer(
            SymbolLayer("${MapLayers.LAYER_NODES}-labels", MapLayers.SOURCE_NODES)
                .withProperties(*mapLabelTextProps("#E7E1D1")),
        )
    }
}

private fun mapChipTextProps() = arrayOf(
    PropertyFactory.iconImage(Expression.get("chipImage")),
    PropertyFactory.iconTextFit("both"),
    PropertyFactory.iconTextFitPadding(arrayOf(5f, 8f, 5f, 3f)),
    PropertyFactory.textField(
        Expression.format(
            Expression.formatEntry(Expression.get("chipTitle")),
            Expression.formatEntry(
                Expression.get("chipBreak"),
                Expression.FormatOption.formatFontScale(0.92),
            ),
            Expression.formatEntry(
                Expression.get("chipSync"),
                Expression.FormatOption.formatFontScale(0.92),
                Expression.FormatOption.formatTextColor(
                    Expression.toColor(Expression.get("syncInk")),
                ),
            ),
            Expression.formatEntry(
                Expression.get("chipWho"),
                Expression.FormatOption.formatFontScale(0.92),
            ),
            Expression.formatEntry(
                Expression.get("chipNote"),
                Expression.FormatOption.formatFontScale(0.88),
            ),
        ),
    ),
    PropertyFactory.textSize(13f),
    PropertyFactory.textColor("#F7FFF8"),
    PropertyFactory.textHaloWidth(0f),
    PropertyFactory.textLineHeight(1.25f),
    PropertyFactory.textMaxWidth(11f),
    PropertyFactory.textJustify("left"),
    PropertyFactory.textOffset(arrayOf(0f, 1.7f)),
    PropertyFactory.textAnchor("top"),
    PropertyFactory.textPadding(8f),
    PropertyFactory.textAllowOverlap(false),
    PropertyFactory.textIgnorePlacement(false),
    PropertyFactory.textOptional(false),
)

/** Libellé sous le point : texte fin + halo sombre (pas de pavé), collision MapLibre. */
private fun mapLabelTextProps(color: String) = arrayOf(
    PropertyFactory.textField(Expression.get("label")),
    PropertyFactory.textSize(11f),
    PropertyFactory.textColor(color),
    PropertyFactory.textHaloColor("#0A0E0C"),
    PropertyFactory.textHaloWidth(1.8f),
    PropertyFactory.textHaloBlur(0.6f),
    PropertyFactory.textOffset(arrayOf(0f, 1.2f)),
    PropertyFactory.textAnchor("top"),
    PropertyFactory.textAllowOverlap(false),
    PropertyFactory.textIgnorePlacement(false),
    PropertyFactory.textOptional(true),
)

private fun refreshGeoJson(
    map: MapLibreMap,
    style: Style,
    nodes: List<MeshNode>,
    objects: List<TacticalObject>,
    draft: List<LatLon>,
    measuring: Boolean,
    numbered: Boolean,
    draftDots: Boolean,
    routePick: Int?,
    mission: MissionUiState,
    alertKey: String?,
    pulseNode: Int?,
    phase: Boolean,
    neon: String,
) {
    val traces = JSONArray()
    mission.crumbTraces.entries.forEachIndexed { index, entry ->
        val pts = entry.value
        if (pts.size >= 2) {
            traces.put(lineFeature(pts, colorHex(crumbColors[index % crumbColors.size]), 3.0))
        }
    }
    if (mission.primaryTrace.size >= 2) {
        traces.put(lineFeature(mission.primaryTrace, "#3DDC6E", 4.0))
    }
    mission.replayPoint?.let { point ->
        traces.put(pointFeature(point.lat, point.lon, "#F0A202", 12.0, 2f))
    }
    (style.getSourceAs<GeoJsonSource>(MapLayers.SOURCE_TRACES))?.setGeoJson(
        geoJson(traces.toFeatureList()),
    )

    val routes = JSONArray()
    val waypoints = JSONArray()
    val zones = JSONArray()
    for (item in objects) {
        val hot = alertKey == "${item.kind}:${item.objectId}"
        val flash = if (phase) "#FF5A5A" else "#F0A202"
        val idProps = chipFields(item)
        val mark = syncPaint(item.sync)
        val dash = if (!hot && mark.dash) 1 else 0
        when {
            item.kind == "polygon" && item.points.size >= 3 -> {
                val fill = when {
                    hot && phase -> "#FF5A5A"
                    hot -> "#F0A202"
                    else -> "#C5D0C8"
                }
                zones.put(
                    polygonFeature(
                        item.points,
                        fillColor = fill,
                        lineColor = if (hot) flash else mark.color,
                        lineWidth = if (hot) 8.0 else if (mark.thick) 6.0 else 4.0,
                        fillOpacity = if (hot) 0.62 else 0.34,
                        dash = dash,
                        props = idProps,
                    ),
                )
            }
            item.kind == "route" && item.points.size >= 2 -> {
                val lineColor = if (hot) flash else mark.color
                routes.put(
                    lineFeature(
                        item.points,
                        lineColor,
                        if (hot) 8.0 else if (mark.thick) 6.0 else 3.0,
                        props = idProps + mapOf("dash" to dash),
                    ),
                )
                // Libellé au premier point + pastilles d’étapes (pas le rôle du point).
                val tip = item.points.first()
                waypoints.put(
                    pointFeature(
                        tip.lat,
                        tip.lon,
                        lineColor,
                        if (hot) 12.0 else 8.0,
                        2f,
                        props = idProps + mapOf("marker" to "step", "chip" to 1),
                    ),
                )
                item.points.drop(1).forEachIndexed { index, point ->
                    waypoints.put(
                        pointFeature(
                            point.lat,
                            point.lon,
                            lineColor,
                            8.0,
                            2f,
                            props = idProps + mapOf(
                                "label" to (index + 2).toString(),
                                "marker" to "step",
                            ),
                        ),
                    )
                }
            }
            item.points.isNotEmpty() -> {
                val point = item.points.first()
                val hollow = !hot && mark.hollow
                waypoints.put(
                    pointFeature(
                        point.lat,
                        point.lon,
                        if (hot) flash else mark.color,
                        if (hot) 14.0 else 9.0,
                        if (hot) 3f else 2f,
                        props = idProps + mapOf(
                            "marker" to "role",
                            "iconImage" to glyphImage(item.icon, hollow),
                            "iconColor" to if (hot) flash else mark.color,
                            "iconOpacity" to if (hot) 1.0 else mark.opacity.toDouble(),
                            "iconSize" to if (hot) 0.46 else 0.36,
                            "iconHalo" to when {
                                hot -> 1.6
                                mark.dash -> 1.8
                                hollow -> 1.2
                                else -> 0.6
                            },
                        ),
                    ),
                )
            }
        }
    }
    (style.getSourceAs<GeoJsonSource>(MapLayers.SOURCE_ROUTES))?.setGeoJson(geoJson(routes.toFeatureList()))
    (style.getSourceAs<GeoJsonSource>(MapLayers.SOURCE_WAYPOINTS))?.setGeoJson(geoJson(waypoints.toFeatureList()))
    (style.getSourceAs<GeoJsonSource>(MapLayers.SOURCE_ZONES))?.setGeoJson(geoJson(zones.toFeatureList()))

    val draftFeatures = JSONArray()
    if (draft.isNotEmpty()) {
        val pts = draft.toMutableList()
        if (measuring) {
            map.cameraPosition.target?.let { c -> pts.add(LatLon(c.latitude, c.longitude)) }
        }
        // Série de points : marqueurs seuls (pas de trait). Zone/chemin/mesure : trait.
        if (pts.size >= 2 && !draftDots) {
            val color = when {
                measuring -> neon
                numbered -> "#6EB6FF"
                else -> "#F0A202"
            }
            val width = if (measuring) 5.0 else 2.0
            draftFeatures.put(lineFeature(pts, color, width))
        }
        if (numbered || draftDots) {
            draft.forEachIndexed { index, point ->
                val picked = numbered && index == routePick
                draftFeatures.put(
                    pointFeature(
                        point.lat,
                        point.lon,
                        if (picked) "#F0A202" else if (draftDots) "#F0A202" else "#0B3D91",
                        10.0,
                        2f,
                        props = mapOf("index" to index),
                    ),
                )
            }
        }
    }
    (style.getSourceAs<GeoJsonSource>(MapLayers.SOURCE_DRAFT))?.setGeoJson(geoJson(draftFeatures.toFeatureList()))

    val nodeFeatures = JSONArray()
    for (node in nodes) {
        val lat = node.lat ?: continue
        val lon = node.lon ?: continue
        val hot = pulseNode != null && node.num == pulseNode
        val color = when {
            hot && phase -> "#FF5A5A"
            hot -> "#F0A202"
            node.self -> "#0B3D91"
            else -> "#1F6B4A"
        }
        val name = node.shortName.trim().ifBlank { node.longName.trim() }.ifBlank { node.nodeId.takeLast(4) }
        nodeFeatures.put(
            JSONObject()
                .put("type", "Feature")
                .put(
                    "geometry",
                    JSONObject()
                        .put("type", "Point")
                        .put("coordinates", JSONArray().put(lon).put(lat)),
                )
                .put(
                    "properties",
                    JSONObject()
                        .put("num", node.num)
                        .put("label", name.take(10))
                        .put("color", color)
                        .put("radius", if (hot) 14.0 else if (node.self) 11.0 else 10.0)
                        .put("stroke", if (hot) 3.0 else 2.0),
                ),
        )
    }
    (style.getSourceAs<GeoJsonSource>(MapLayers.SOURCE_NODES))?.setGeoJson(geoJson(nodeFeatures.toFeatureList()))
}

private fun JSONArray.toFeatureList(): List<JSONObject> = buildList {
    for (i in 0 until length()) add(getJSONObject(i))
}

private fun geoJson(features: List<JSONObject>): String =
    JSONObject()
        .put("type", "FeatureCollection")
        .put("features", JSONArray(features))
        .toString()

private fun geoJson(features: JSONArray): String = geoJson(features.toFeatureList())

private fun lineFeature(
    points: List<LatLon>,
    color: String,
    width: Double,
    props: Map<String, Any> = emptyMap(),
): JSONObject {
    val coords = JSONArray()
    points.forEach { coords.put(JSONArray().put(it.lon).put(it.lat)) }
    val properties = JSONObject().put("color", color).put("width", width)
    props.forEach { (k, v) -> properties.put(k, v) }
    return JSONObject()
        .put("type", "Feature")
        .put("geometry", JSONObject().put("type", "LineString").put("coordinates", coords))
        .put("properties", properties)
}

private fun dashFilter(dashed: Boolean): Expression {
    val waiting = Expression.eq(Expression.get("dash"), Expression.literal(1))
    return if (dashed) waiting else Expression.not(waiting)
}

private fun ensureGlyphs(style: Style) {
    listOf("disk", "triangle", "diamond", "cross").forEach { name ->
        listOf(false, true).forEach { hollow ->
            val id = "glyph-$name${if (hollow) "-hollow" else ""}"
            if (style.getImage(id) == null) {
                style.addImage(id, drawGlyph(name, hollow), true)
            }
        }
    }
    listOf(
        SyncCodes.DISPLAYED,
        SyncCodes.PENDING,
        SyncCodes.QUOTA,
        SyncCodes.UNCONFIRMED,
        SyncCodes.RECEIVED,
        SyncCodes.STORED,
    ).forEach { code ->
        val id = chipImageName(code)
        if (style.getImage(id) == null) {
            style.addImage(
                id,
                chipPlate(chipBarColor(code)),
                listOf(ImageStretches(8f, 28f)),
                listOf(ImageStretches(4f, 16f)),
                ImageContent(6f, 2f, 30f, 18f),
            )
        }
    }
}

/** Fond clair, barre d’acquittement fixe à gauche (le milieu s’étire avec le texte). */
private fun chipPlate(barColor: Int): Bitmap {
    val bitmap = Bitmap.createBitmap(32, 20, Bitmap.Config.ARGB_8888)
    bitmap.density = 160
    val canvas = Canvas(bitmap)
    val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xE03E4E44.toInt() }
    canvas.drawRoundRect(0f, 0f, 32f, 20f, 4f, 4f, fill)
    canvas.save()
    canvas.clipRect(0f, 0f, 4f, 20f)
    val bar = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = barColor }
    canvas.drawRoundRect(0f, 0f, 32f, 20f, 4f, 4f, bar)
    canvas.restore()
    return bitmap
}

private fun chipFields(item: TacticalObject): Map<String, Any> {
    val parts = tacticalChipParts(item, ::kindWord, I18n::syncLabel)
    return mapOf(
        "kind" to item.kind,
        "objectId" to item.objectId,
        "chipTitle" to parts.title,
        "chipBreak" to parts.breakBeforeMeta,
        "chipSync" to parts.sync,
        "chipWho" to parts.whoTail,
        "chipNote" to parts.noteLine,
        "syncInk" to syncInk(item.sync),
        "chipImage" to chipImageName(item.sync),
    )
}

private val OBJECT_QUERY_LAYERS = arrayOf(
    "${MapLayers.LAYER_WAYPOINTS}-shadow",
    MapLayers.LAYER_WAYPOINTS,
    "${MapLayers.LAYER_WAYPOINTS}-steps",
    "${MapLayers.LAYER_WAYPOINTS}-labels",
    MapLayers.LAYER_ZONES,
    "${MapLayers.LAYER_ZONES}-labels",
    "${MapLayers.LAYER_ZONES}-case",
    "${MapLayers.LAYER_ZONES}-outline",
    "${MapLayers.LAYER_ZONES}-outline-dash",
    "${MapLayers.LAYER_ROUTES}-case",
    MapLayers.LAYER_ROUTES,
    "${MapLayers.LAYER_ROUTES}-dash",
)

/** Toucher élargi (~48 dp) : le symbole reste petit, le doigt le trouve quand même. */
private fun pickObjectFeature(map: MapLibreMap, screen: PointF, density: Float): org.maplibre.geojson.Feature? {
    val exact = map.queryRenderedFeatures(screen, *OBJECT_QUERY_LAYERS).firstOrNull()
    if (exact != null) return exact
    val slop = 24f * density
    val box = RectF(screen.x - slop, screen.y - slop, screen.x + slop, screen.y + slop)
    val hits = map.queryRenderedFeatures(box, *OBJECT_QUERY_LAYERS)
    val nearestPoint = hits
        .filter { it.geometry() is GeoPoint }
        .minByOrNull { pointScreenDistance(map, it, screen) }
    if (nearestPoint != null && pointScreenDistance(map, nearestPoint, screen) <= slop) {
        return nearestPoint
    }
    return hits.firstOrNull { it.geometry() !is GeoPoint }
}

private fun pointScreenDistance(
    map: MapLibreMap,
    feature: org.maplibre.geojson.Feature,
    tap: PointF,
): Float {
    val point = feature.geometry() as? GeoPoint ?: return Float.MAX_VALUE
    val at = map.projection.toScreenLocation(LatLng(point.latitude(), point.longitude()))
    return kotlin.math.hypot(at.x - tap.x, at.y - tap.y)
}

private fun polygonFeature(
    points: List<LatLon>,
    fillColor: String,
    lineColor: String,
    lineWidth: Double,
    fillOpacity: Double = 0.16,
    dash: Int = 0,
    props: Map<String, Any> = emptyMap(),
): JSONObject {
    val ring = JSONArray()
    points.forEach { ring.put(JSONArray().put(it.lon).put(it.lat)) }
    if (points.isNotEmpty()) {
        val first = points.first()
        ring.put(JSONArray().put(first.lon).put(first.lat))
    }
    val coords = JSONArray().put(ring)
    val properties = JSONObject()
        .put("fillColor", fillColor)
        .put("lineColor", lineColor)
        .put("lineWidth", lineWidth)
        .put("fillOpacity", fillOpacity)
        .put("dash", dash)
    props.forEach { (k, v) -> properties.put(k, v) }
    return JSONObject()
        .put("type", "Feature")
        .put("geometry", JSONObject().put("type", "Polygon").put("coordinates", coords))
        .put("properties", properties)
}

private fun pointFeature(
    lat: Double,
    lon: Double,
    color: String,
    radius: Double,
    stroke: Float,
    props: Map<String, Any> = emptyMap(),
): JSONObject {
    val properties = JSONObject().put("color", color).put("radius", radius).put("stroke", stroke)
    props.forEach { (k, v) -> properties.put(k, v) }
    return JSONObject()
        .put("type", "Feature")
        .put(
            "geometry",
            JSONObject()
                .put("type", "Point")
                .put("coordinates", JSONArray().put(lon).put(lat)),
        )
        .put("properties", properties)
}

private fun colorHex(color: Int): String = String.format("#%06X", 0xFFFFFF and color)

private fun reportViewport(
    map: MapLibreMap,
    cb: (Double, Double, Double, Double, Int) -> Unit,
) {
    val bounds = map.projection.visibleRegion.latLngBounds
    cb(
        bounds.latitudeNorth,
        bounds.longitudeEast,
        bounds.latitudeSouth,
        bounds.longitudeWest,
        map.cameraPosition.zoom.toInt(),
    )
}