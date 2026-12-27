// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.app.Application
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.SystemClock
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch

enum class DrawMode { None, Point, Zone, Route, Measure }

data class ObjectPrompt(
    val kind: String,
    val points: List<LatLon>,
    val suggestedId: Int,
    val note: String = "",
    val icon: Int = 0,
    val editing: Boolean = false,
    val uuid: String = "",
    /** Objet reçu (mesh) : object_id figé — clé sync kind+object_id. */
    val lockId: Boolean = false,
)

class TacticalViewModel(app: Application) : AndroidViewModel(app) {

    val radio = RadioClient(app)
    val tiles: TilePort = TileCacheController(app)
    /** Ports règle 8 : UI / métier sans dépendre du BLE ni de Compose. */
    val telemetry: TelemetryPort get() = radio
    val acks: AckPort get() = radio
    val tilePort: TilePort get() = tiles

    private val _mode = MutableStateFlow(DrawMode.None)
    val mode: StateFlow<DrawMode> = _mode.asStateFlow()

    private var series = PointSeries()
    private val _seriesCount = MutableStateFlow(0)
    val seriesCount: StateFlow<Int> = _seriesCount.asStateFlow()
    private val _pointIcon = MutableStateFlow(0)
    val pointIcon: StateFlow<Int> = _pointIcon.asStateFlow()

    data class Viewport(
        val north: Double,
        val east: Double,
        val south: Double,
        val west: Double,
        val zoom: Int,
    )

    private val _viewport = MutableStateFlow<Viewport?>(null)
    val viewport: StateFlow<Viewport?> = _viewport.asStateFlow()
    private val _mapReady = MutableStateFlow(false)
    val mapReady: StateFlow<Boolean> = _mapReady.asStateFlow()

    private val _mapAction = MutableStateFlow<MapAction?>(null)
    val mapAction: StateFlow<MapAction?> = _mapAction.asStateFlow()

    private val _mapBearing = MutableStateFlow(0f)
    val mapBearing: StateFlow<Float> = _mapBearing.asStateFlow()

    sealed class MapAction {
        data object ZoomIn : MapAction()
        data object ZoomOut : MapAction()
        data object Recenter : MapAction()
        data object ResetNorth : MapAction()
        data class FitBounds(
            val north: Double,
            val east: Double,
            val south: Double,
            val west: Double,
        ) : MapAction()
    }

    data class TacticalSeeBanner(
        val kind: String,
        val objectId: Int,
        val label: String,
        val token: Long,
    )

    fun resetMapNorth() {
        _mapAction.value = MapAction.ResetNorth
    }

    fun reportMapBearing(degrees: Float) {
        val next = ((degrees % 360f) + 360f) % 360f
        if (kotlin.math.abs(next - _mapBearing.value) >= 0.5f || (next == 0f && _mapBearing.value != 0f)) {
            _mapBearing.value = next
        }
    }

    private val _toast = MutableStateFlow("")
    val toast: StateFlow<String> = _toast.asStateFlow()

    private val _draft = MutableStateFlow<List<LatLon>>(emptyList())
    private val _routePick = MutableStateFlow<Int?>(null)
    val routePick: StateFlow<Int?> = _routePick.asStateFlow()
    private var routeEditId: Int? = null
    private var routeEditNote: String = ""
    private var routeEditUuid: String = ""
    private var routeEditLockId: Boolean = false
    val draft: StateFlow<List<LatLon>> = _draft.asStateFlow()

    private val _prompt = MutableStateFlow<ObjectPrompt?>(null)
    val prompt: StateFlow<ObjectPrompt?> = _prompt.asStateFlow()

    private val _channel = MutableStateFlow(0)
    val channel: StateFlow<Int> = _channel.asStateFlow()
    /** Dernier canal primaire appliqué (index, libellé). Null après une reconnexion. */
    private var followedPrimary: Pair<Int, String>? = null

    private val _hint = MutableStateFlow("")
    val hint: StateFlow<String> = _hint.asStateFlow()

    private val _selectedNum = MutableStateFlow<Int?>(null)
    val selectedNum: StateFlow<Int?> = _selectedNum.asStateFlow()

    private val _hubNum = MutableStateFlow<Int?>(null)
    val hubNum: StateFlow<Int?> = _hubNum.asStateFlow()

    private val _picked = MutableStateFlow<Set<Int>>(emptySet())
    val picked: StateFlow<Set<Int>> = _picked.asStateFlow()
    /** Nœuds déjà initialisés pour l'épingle carte (évite de réactiver après masquage). */
    private val mapPickKnown = mutableSetOf<Int>()

    private val _objectFilter = MutableStateFlow(ObjectMapFilter())
    val objectFilter: StateFlow<ObjectMapFilter> = _objectFilter.asStateFlow()

    private val _objectDetail = MutableStateFlow<TacticalObject?>(null)
    val objectDetail: StateFlow<TacticalObject?> = _objectDetail.asStateFlow()

    private val _mission = MutableStateFlow(MissionUiState())
    val mission: StateFlow<MissionUiState> = _mission.asStateFlow()

    private val _mapFocus = MutableStateFlow<MapFocus?>(null)
    val mapFocus: StateFlow<MapFocus?> = _mapFocus.asStateFlow()

    private val _seeBanner = MutableStateFlow<TacticalSeeBanner?>(null)
    val seeBanner: StateFlow<TacticalSeeBanner?> = _seeBanner.asStateFlow()

    data class MapFocus(val lat: Double, val lon: Double, val token: Long)

    private val primaryTrace = TraceBuffer()
    private val crumbs = HashMap<Int, TraceBuffer>()
    private var alertInside = emptySet<String>()
    private var alertNear = emptySet<String>()
    private var lastFitAt = 0L
    private var tone: ToneGenerator? = null

    init {
        I18n.init(app)
        _mission.value = _mission.value.copy(banner = I18n.t(R.string.mission_ready))
        _hint.value = I18n.t(R.string.hint_pair_default)
        tiles.applyConfiguration()
        viewModelScope.launch {
            while (true) {
                delay(MissionLogic.FOLLOW_THROTTLE_MS)
                tickMission()
            }
        }
        viewModelScope.launch {
            combine(radio.nodes, radio.objects) { nodes, objects -> nodes to objects }.collect { (nodes, objects) ->
                seedDefaultMapPicks(nodes)
                ingestPositions(nodes)
                if (_mission.value.alertsOn) checkAlerts(nodes, objects)
                refreshMissionBanner(nodes, objects)
            }
        }
        viewModelScope.launch {
            tiles.toast.collect { text -> if (text.isNotBlank()) _toast.value = text }
        }
        viewModelScope.launch {
            radio.notice.collect { text -> if (text.isNotBlank()) _toast.value = text }
        }
        viewModelScope.launch {
            var previous = ""
            hint.collect { text ->
                if (text.isNotBlank() && text != previous) _toast.value = text
                previous = text
            }
        }
        viewModelScope.launch {
            radio.link.collect { state ->
                when (state) {
                    is LinkState.Connecting, LinkState.Off, is LinkState.Failed -> followedPrimary = null
                    is LinkState.Live -> adoptPrimary(radio.channels.value)
                    LinkState.Scanning -> Unit
                }
            }
        }
        viewModelScope.launch {
            radio.channels.collect { adoptPrimary(it) }
        }
        viewModelScope.launch {
            radio.inboundAlert.collect { alert ->
                if (alert == null) return@collect
                offerSeeBanner(alert)
            }
        }
    }

    private fun offerSeeBanner(alert: InboundTacticalAlert) {
        val item = radio.objects.value.firstOrNull {
            it.kind == alert.kind && it.objectId == alert.objectId && !it.deleted
        } ?: return
        val vp = _viewport.value
        if (vp != null &&
            !MissionLogic.pointsOutsideViewport(item.points, vp.north, vp.east, vp.south, vp.west)
        ) {
            return
        }
        val word = I18n.kindLabel(alert.kind)
        val accord = if (alert.kind == "polygon") {
            I18n.t(R.string.kind_received_f)
        } else {
            I18n.t(R.string.kind_received_m)
        }
        val who = alert.author.ifBlank { I18n.t(R.string.banner_tactical_someone) }
        val note = alert.note.trim().replace(Regex("\\s+"), " ")
        val label = if (note.isEmpty()) {
            I18n.t(R.string.banner_tactical_received, word, alert.objectId, accord, who)
        } else {
            val clipped = if (note.length > 72) note.take(69) + "…" else note
            I18n.t(R.string.banner_tactical_received_note, word, alert.objectId, accord, who, clipped)
        }
        _seeBanner.value = TacticalSeeBanner(alert.kind, alert.objectId, label, alert.token)
    }

    fun dismissSeeBanner() {
        _seeBanner.value = null
    }

    /** Comme PC « Voir » : recentre sur l'objet reçu (pause le suivi si besoin). */
    fun openSeeBanner() {
        val banner = _seeBanner.value ?: return
        _seeBanner.value = null
        val item = radio.objects.value.firstOrNull {
            it.kind == banner.kind && it.objectId == banner.objectId && !it.deleted
        }
        if (item == null || item.points.isEmpty()) {
            _hint.value = I18n.t(R.string.hint_tactical_no_position)
            return
        }
        val current = _mission.value
        if (current.followActive && !current.followPaused) {
            _mission.value = current.copy(followPaused = true, fitBounds = null)
        } else if (current.fitBounds != null) {
            _mission.value = current.copy(fitBounds = null)
        }
        val bounds = MissionLogic.expandBounds(item.points)
        if (bounds != null && item.points.size >= 2) {
            _mapAction.value = MapAction.FitBounds(bounds.north, bounds.east, bounds.south, bounds.west)
        } else {
            val tip = item.points.first()
            _mapFocus.value = MapFocus(tip.lat, tip.lon, SystemClock.elapsedRealtime())
        }
    }

    fun updateViewport(north: Double, east: Double, south: Double, west: Double, zoom: Int) {
        _viewport.value = Viewport(north, east, south, west, zoom)
    }

    fun requestMapAction(action: MapAction) {
        _mapAction.value = action
    }

    fun consumeMapAction() {
        _mapAction.value = null
    }

    fun clearToast() {
        _toast.value = ""
        tiles.clearToast()
    }

    fun clearTileCache() {
        viewModelScope.launch {
            tiles.clear()
        }
    }

    fun setTileCacheMaxMb(mb: Int) {
        tiles.setMaxBytes(mb.toLong() * 1024L * 1024L)
        pushToast(I18n.t(R.string.toast_cache_cap, mb))
    }

    fun refreshTileUsage() {
        tiles.refreshUsed()
    }

    fun cancelTilePrefetch() {
        tiles.cancelPrefetch()
    }

    fun pushToast(text: String) {
        if (text.isNotBlank()) _toast.value = text
    }

    fun selectChannel(index: Int) {
        _channel.value = index
        radio.setActiveChannel(index)
    }

    private fun adoptPrimary(list: List<RadioChannel>) {
        val primary = list.firstOrNull { it.primary } ?: return
        val signature = primary.index to primary.label
        if (signature == followedPrimary) return
        followedPrimary = signature
        selectChannel(primary.index)
    }

    fun selectNode(num: Int) {
        _selectedNum.value = num
        if (_mission.value.followActive) {
            startFollow(num)
        }
    }

    fun openNodeHub(num: Int) {
        _selectedNum.value = num
        _hubNum.value = num
    }

    fun closeNodeHub() {
        _hubNum.value = null
    }

    fun hubFollow(num: Int) {
        startFollow(num)
    }

    /** Viseur du rail et Centrer de la fiche : nœud local, sinon nœud affiché. */
    fun centerOnVisibleNode() {
        val node = MissionLogic.centerNode(radio.nodes.value)
        if (node?.lat == null || node.lon == null) {
            _hint.value = I18n.t(R.string.hint_node_no_position)
            return
        }
        val current = _mission.value
        if (current.followActive && !current.followPaused) {
            _mission.value = current.copy(followPaused = true, fitBounds = null)
        } else if (current.fitBounds != null) {
            _mission.value = current.copy(fitBounds = null)
        }
        _mapFocus.value = MapFocus(node.lat, node.lon, SystemClock.elapsedRealtime())
        _hint.value = I18n.t(R.string.hint_map_centered)
    }

    fun hubToggleTrace(num: Int) {
        val following = _mission.value.followActive && _mission.value.followNum == num
        if (!following) startFollow(num)
        val on = !(_mission.value.recordTrace && _mission.value.followNum == num)
        _mission.value = _mission.value.copy(
            followNum = num,
            recordTrace = on,
            notice = if (on) I18n.t(R.string.mission_trace_on) else I18n.t(R.string.mission_trace_off),
        )
        publishMissionUi()
    }

    fun hubToggleMulti(num: Int) {
        if (!_mission.value.multiBreadcrumb) {
            _mission.value = _mission.value.copy(multiBreadcrumb = true, notice = I18n.t(R.string.notice_multi_on))
        }
        togglePicked(num)
    }

    fun hubRally(num: Int) {
        val node = radio.nodes.value.firstOrNull { it.num == num }
        if (node?.lat == null || node.lon == null) {
            _hint.value = I18n.t(R.string.hint_no_rally_position)
            return
        }
        radio.publish(
            "waypoint",
            radio.nextId("waypoint"),
            MissionLogic.RALLY_ICON,
            listOf(LatLon(node.lat, node.lon)),
            _channel.value,
            I18n.t(R.string.banner_rally, node.shortName),
        )
        _mission.value = _mission.value.copy(notice = I18n.t(R.string.notice_rally_to_node, node.shortName))
    }

    fun hubMessages(num: Int): List<ChatLine> {
        return radio.messages.value.filter { it.fromNum == num || (it.mine && it.fromNum == num) }
            .takeLast(8)
    }

    fun hubSendDm(num: Int, text: String) {
        val body = text.trim()
        if (body.isEmpty()) return
        radio.sendText(body, _channel.value, num)
    }

    fun togglePicked(num: Int) {
        val next = _picked.value.toMutableSet()
        if (!next.add(num)) next.remove(num)
        mapPickKnown.add(num)
        _picked.value = next
        _mission.value = _mission.value.copy(
            notice = if (num in next) I18n.t(R.string.notice_multi_node_on) else I18n.t(R.string.notice_multi_node_off),
        )
    }

    /** Épingle : 1er tap = afficher+centrer ; 2e tap = masquer (locale = centrer seulement). */
    fun onMapPinClick(num: Int) {
        val node = radio.nodes.value.firstOrNull { it.num == num } ?: return
        if (node.self) {
            focusNodeOnMap(num)
            return
        }
        if (num in _picked.value) {
            hideNodeOnMap(num)
        } else {
            focusNodeOnMap(num)
        }
    }

    /** Afficher + centrer la carte sur ce nœud. */
    fun focusNodeOnMap(num: Int) {
        val node = radio.nodes.value.firstOrNull { it.num == num }
        if (node == null) return
        if (!node.self) {
            val next = _picked.value.toMutableSet()
            next.add(num)
            mapPickKnown.add(num)
            _picked.value = next
        }
        if (node.lat == null || node.lon == null) {
            _hint.value = I18n.t(R.string.hint_node_no_position)
            return
        }
        val current = _mission.value
        if (current.followActive && !current.followPaused) {
            _mission.value = current.copy(followPaused = true, fitBounds = null)
        } else if (current.fitBounds != null) {
            _mission.value = current.copy(fitBounds = null)
        }
        _mapFocus.value = MapFocus(node.lat, node.lon, SystemClock.elapsedRealtime())
        _hint.value = I18n.t(R.string.node_map_centered, node.shortName.ifBlank { node.nodeId })
    }

    /** Masquer le nœud sur la carte (pas la radio locale). */
    fun hideNodeOnMap(num: Int) {
        val node = radio.nodes.value.firstOrNull { it.num == num } ?: return
        if (node.self) return
        val next = _picked.value.toMutableSet()
        next.remove(num)
        mapPickKnown.add(num)
        _picked.value = next
    }

    /** Première vue d'un pair → épingle ON (masquage = choix explicite). */
    private fun seedDefaultMapPicks(nodes: List<MeshNode>) {
        val next = _picked.value.toMutableSet()
        var changed = false
        for (node in nodes) {
            if (node.self || node.num in mapPickKnown) continue
            mapPickKnown.add(node.num)
            if (next.add(node.num)) changed = true
        }
        if (changed) _picked.value = next
    }

    fun nodesOnMap(nodes: List<MeshNode>, pulseNode: Int? = null): List<MeshNode> {
        val picks = _picked.value
        return nodes.filter { it.self || it.num in picks || (pulseNode != null && it.num == pulseNode) }
    }

    fun armPoint() {
        if (_mode.value == DrawMode.Point) {
            finishPointSeries()
            return
        }
        leavePointSeries()
        series = series.opened()
        syncSeries()
        _mode.value = DrawMode.Point
        _draft.value = emptyList()
        _routePick.value = null
        _hint.value = I18n.t(R.string.hint_tap_point)
    }

    fun setPointIcon(icon: Int) {
        series = series.withIcon(icon)
        syncSeries()
    }

    /** Terminer : envoie les brouillons sur le mesh (1 immédiat, suite via quota/tic), puis ferme. */
    fun finishPointSeries() {
        val drops = series.pending
        if (drops.isEmpty()) {
            cancelDraw()
            return
        }
        var sent = 0
        for (drop in drops) {
            val stored = radio.publish(
                "waypoint",
                radio.nextId("waypoint"),
                drop.icon,
                listOf(LatLon(drop.lat, drop.lon)),
                _channel.value,
                "",
            )
            if (stored) sent += 1
        }
        leavePointSeries()
        routeEditId = null
        routeEditNote = ""
        routeEditUuid = ""
        routeEditLockId = false
        _mode.value = DrawMode.None
        _draft.value = emptyList()
        _routePick.value = null
        _hint.value = if (sent > 0) {
            I18n.t(R.string.hint_point_series_sent, sent)
        } else {
            I18n.t(R.string.hint_point_series_closed)
        }
    }

    fun armZone() {
        leavePointSeries()
        _mode.value = DrawMode.Zone
        _draft.value = emptyList()
        _routePick.value = null
        _hint.value = I18n.t(R.string.hint_tap_zone)
    }

    fun armRoute() {
        leavePointSeries()
        routeEditId = null
        routeEditNote = ""
        routeEditUuid = ""
        routeEditLockId = false
        _mode.value = DrawMode.Route
        _draft.value = emptyList()
        _routePick.value = null
        _hint.value = I18n.t(R.string.hint_tap_route)
    }

    fun armMeasure() {
        leavePointSeries()
        routeEditId = null
        routeEditNote = ""
        routeEditUuid = ""
        routeEditLockId = false
        _mode.value = DrawMode.Measure
        _draft.value = emptyList()
        _routePick.value = null
        _hint.value = I18n.t(R.string.hint_measure_free)
    }

    /** Bascule mesure depuis le rail (local, sans TX). */
    fun toggleMeasure() {
        if (_mode.value == DrawMode.Measure) {
            cancelDraw()
        } else {
            armMeasure()
        }
    }

    /** Édite un objet (local ou reçu mesh) — uuid conservé, republish mesh. */
    fun editOwnObject(item: TacticalObject) {
        if (item.deleted) {
            _hint.value = I18n.t(R.string.hint_edit_deleted)
            return
        }
        closeObjectDetail()
        when (item.kind) {
            "route" -> editOwnRoute(item)
            "waypoint", "polygon" -> {
                _prompt.value = ObjectPrompt(
                    kind = item.kind,
                    points = item.points,
                    suggestedId = item.objectId,
                    note = item.note,
                    icon = item.icon,
                    editing = true,
                    uuid = item.uuid,
                    lockId = item.direction != "out",
                )
            }
            else -> _hint.value = I18n.t(R.string.hint_edit_deleted)
        }
    }

    fun editOwnRoute(item: TacticalObject) {
        if (item.kind != "route" || item.points.size < 2) {
            _hint.value = I18n.t(R.string.hint_edit_route_only)
            return
        }
        if (item.deleted) {
            _hint.value = I18n.t(R.string.hint_edit_deleted)
            return
        }
        leavePointSeries()
        routeEditId = item.objectId
        routeEditNote = item.note
        routeEditUuid = item.uuid
        routeEditLockId = item.direction != "out"
        _mode.value = DrawMode.Route
        _draft.value = item.points
        _routePick.value = null
        _hint.value = I18n.t(R.string.hint_steps_reloaded)
    }

    /** Valide le centre viewport (réticule) pour la mesure. */
    fun validateReticle() {
        val vp = _viewport.value
        if (vp == null) {
            _hint.value = I18n.t(R.string.hint_map_not_ready)
            return
        }
        val lat = (vp.north + vp.south) / 2.0
        val lon = (vp.east + vp.west) / 2.0
        onMapTap(lat, lon)
    }

    fun cancelDraw() {
        val placed = series.placed
        val wasPoint = series.open || _mode.value == DrawMode.Point
        leavePointSeries()
        routeEditId = null
        routeEditNote = ""
        routeEditUuid = ""
        routeEditLockId = false
        _mode.value = DrawMode.None
        _draft.value = emptyList()
        _routePick.value = null
        _hint.value = if (wasPoint && placed > 0) {
            I18n.t(R.string.hint_point_series_closed)
        } else {
            I18n.t(R.string.hint_input_cancelled)
        }
    }

    private fun leavePointSeries() {
        if (!series.open && series.placed == 0) return
        series = series.finish()
        syncSeries()
    }

    private fun syncSeries() {
        _seriesCount.value = series.placed
        _pointIcon.value = series.icon
    }

    private fun placeSeriesPoint(lat: Double, lon: Double) {
        val drop = PointSeries.drop(series.icon, lat, lon)
        if (drop == null) {
            _hint.value = I18n.t(R.string.hint_object_rejected)
            return
        }
        if (!series.open) series = series.opened()
        // Brouillon local uniquement — TX au Terminer (évite d'émettre avant validation).
        series = series.placedOne(drop)
        _draft.value = series.pending.map { LatLon(it.lat, it.lon) }
        syncSeries()
        _hint.value = I18n.t(R.string.hint_point_series_draft, series.placed)
    }

    fun onMapTap(lat: Double, lon: Double) {
        if (_mission.value.lock) return
        when (_mode.value) {
            DrawMode.Point -> placeSeriesPoint(lat, lon)
            DrawMode.Zone -> {
                if (_draft.value.size >= TacticalCodec.MAX_RECORD_POINTS) {
                    _hint.value = I18n.t(R.string.hint_max_vertices, TacticalCodec.MAX_RECORD_POINTS)
                } else {
                    _draft.value = _draft.value + LatLon(lat, lon)
                    _hint.value = I18n.t(R.string.hint_vertex_count, _draft.value.size)
                }
            }
            DrawMode.Route -> {
                if (_draft.value.size >= TacticalCodec.MAX_RECORD_POINTS) {
                    _hint.value = I18n.t(R.string.hint_max_steps, TacticalCodec.MAX_RECORD_POINTS)
                } else {
                    _draft.value = _draft.value + LatLon(lat, lon)
                    _routePick.value = null
                    val missing = (2 - _draft.value.size).coerceAtLeast(0)
                    val dist = MissionLogic.pathDistanceLabel(_draft.value)
                    val distBit = if (dist.isNotBlank()) " · $dist" else ""
                    val size = _draft.value.size
                    _hint.value = if (missing > 0) {
                        I18n.t(R.string.hint_route_need_more, size, missing, distBit)
                    } else {
                        I18n.t(R.string.hint_route_finish, size, distBit)
                    }
                }
            }
            DrawMode.Measure -> {
                if (_draft.value.size >= TacticalCodec.MAX_RECORD_POINTS) {
                    _hint.value = I18n.t(R.string.hint_max_points, TacticalCodec.MAX_RECORD_POINTS)
                } else {
                    _draft.value = _draft.value + LatLon(lat, lon)
                    val dist = MissionLogic.pathDistanceLabel(_draft.value)
                    val count = _draft.value.size
                    _hint.value = when {
                        count == 1 -> I18n.t(R.string.hint_measure_start)
                        dist.isBlank() -> I18n.t(R.string.hint_measure_n_points, count)
                        else -> I18n.t(R.string.hint_measure_dist_pts, dist, count)
                    }
                }
            }
            DrawMode.None -> Unit
        }
    }

    fun mapObjects(all: List<TacticalObject>): List<TacticalObject> =
        _objectFilter.value.visible(all)

    fun toggleObjectOnMap(kind: String, objectId: Int) {
        _objectFilter.value = _objectFilter.value.toggleKey(kind, objectId)
    }

    fun toggleKindOnMap(kind: String) {
        _objectFilter.value = _objectFilter.value.toggleKind(kind)
    }

    fun showAllObjectsOnMap() {
        _objectFilter.value = _objectFilter.value.showAll()
    }

    fun openObjectDetail(kind: String, objectId: Int) {
        val item = radio.objects.value.firstOrNull {
            it.kind == kind && it.objectId == objectId && !it.deleted
        } ?: return
        _objectDetail.value = item
        val tip = item.points.firstOrNull()
        if (tip != null) {
            _mapFocus.value = MapFocus(tip.lat, tip.lon, SystemClock.elapsedRealtime())
        }
    }

    fun closeObjectDetail() {
        _objectDetail.value = null
    }

    fun onDraftStep(index: Int) {
        if (_mode.value != DrawMode.Route || index !in _draft.value.indices) return
        _routePick.value = index
        _hint.value = I18n.t(R.string.hint_step_n, index + 1)
    }

    fun dropStep() {
        if (_mode.value != DrawMode.Route || _draft.value.isEmpty()) return
        val index = _routePick.value ?: _draft.value.lastIndex
        val next = _draft.value.toMutableList()
        if (index !in next.indices) return
        next.removeAt(index)
        _draft.value = next
        _routePick.value = null
        _hint.value = I18n.t(R.string.hint_step_count, next.size)
    }

    fun shiftStep(delta: Int) {
        val index = _routePick.value ?: return
        val target = index + delta
        if (_mode.value != DrawMode.Route || target !in _draft.value.indices) return
        val next = _draft.value.toMutableList()
        val step = next.removeAt(index)
        next.add(target, step)
        _draft.value = next
        _routePick.value = target
        _hint.value = I18n.t(R.string.hint_step_n, target + 1)
    }

    fun finishZone() {
        if (_mode.value == DrawMode.Route) {
            if (_draft.value.size < 2) {
                _hint.value = I18n.t(R.string.hint_route_min_steps)
                return
            }
            val editing = routeEditId
            _prompt.value = ObjectPrompt(
                kind = "route",
                points = _draft.value,
                suggestedId = editing ?: radio.nextId("route"),
                note = if (editing != null) routeEditNote else "",
                editing = editing != null,
                uuid = if (editing != null) routeEditUuid else "",
                lockId = editing != null && routeEditLockId,
            )
            return
        }
        if (_mode.value != DrawMode.Zone || _draft.value.size < 3) {
            _hint.value = I18n.t(R.string.hint_zone_min_vertices)
            return
        }
        _prompt.value = ObjectPrompt("polygon", _draft.value, radio.nextId("polygon"))
    }

    fun dismissPrompt() {
        _prompt.value = null
    }

    fun confirmPrompt(objectId: Int, icon: Int, note: String) {
        val pending = _prompt.value ?: return
        val id = if (pending.lockId) pending.suggestedId else objectId
        try {
            radio.publish(
                pending.kind,
                id,
                icon,
                pending.points,
                _channel.value,
                note,
                uuidHint = pending.uuid,
            )
            leavePointSeries()
            _prompt.value = null
            _mode.value = DrawMode.None
            _draft.value = emptyList()
            _routePick.value = null
            routeEditId = null
            routeEditNote = ""
            routeEditUuid = ""
            routeEditLockId = false
        } catch (error: TacticalCodec.TacticalError) {
            _hint.value = I18n.tacticalErrorLabel(error, R.string.hint_object_rejected)
        }
    }

    fun toggleFollow() {
        val current = _mission.value
        if (current.followActive) {
            _mission.value = current.copy(
                followActive = false,
                followPaused = false,
                fitBounds = null,
                notice = I18n.t(R.string.notice_follow_stopped),
            )
            return
        }
        val num = _selectedNum.value ?: radio.nodes.value.firstOrNull { it.self }?.num
        startFollow(num)
    }

    private fun startFollow(num: Int?) {
        val node = radio.nodes.value.firstOrNull { it.num == num }
        if (node == null) {
            _mission.value = _mission.value.copy(notice = I18n.t(R.string.notice_follow_choose))
            return
        }
        if (node.lat == null || node.lon == null) {
            _mission.value = _mission.value.copy(
                followNum = num,
                followActive = false,
                notice = I18n.t(R.string.notice_follow_no_gps),
            )
            return
        }
        _selectedNum.value = num
        _mission.value = _mission.value.copy(
            followNum = num,
            followActive = true,
            followPaused = false,
            notice = I18n.t(R.string.notice_follow_active),
        )
        tickMission(force = true)
    }

    fun resumeFollow() {
        if (!_mission.value.followActive) return
        _mission.value = _mission.value.copy(followPaused = false, notice = I18n.t(R.string.notice_follow_resumed))
        tickMission(force = true)
    }

    fun pauseByPan() {
        val current = _mission.value
        if (current.followActive && !current.followPaused) {
            _mission.value = current.copy(followPaused = true, notice = I18n.t(R.string.notice_follow_paused))
        }
    }

    fun toggleTrace() {
        val on = !_mission.value.recordTrace
        _mission.value = _mission.value.copy(
            recordTrace = on,
            notice = if (on) I18n.t(R.string.mission_trace_on) else I18n.t(R.string.mission_trace_off),
        )
        publishMissionUi()
    }

    fun clearTrace() {
        primaryTrace.clear()
        _mission.value = _mission.value.copy(
            notice = I18n.t(R.string.notice_trace_cleared),
            primaryTrace = emptyList(),
            replayPoint = null,
        )
        publishMissionUi()
    }

    fun convertTraceToRoute() {
        val points = primaryTrace.points
        if (points.size < 2) {
            _hint.value = I18n.t(R.string.hint_trace_too_short)
            return
        }
        val clipped = points.take(TacticalCodec.MAX_RECORD_POINTS)
        _prompt.value = ObjectPrompt("route", clipped, radio.nextId("route"), I18n.t(R.string.note_trace_mission))
    }

    fun toggleMulti() {
        val on = !_mission.value.multiBreadcrumb
        if (!on) crumbs.clear()
        _mission.value = _mission.value.copy(
            multiBreadcrumb = on,
            crumbTraces = if (on) crumbs.mapValues { it.value.points } else emptyMap(),
            notice = if (on) I18n.t(R.string.notice_multi_traces_on) else I18n.t(R.string.notice_multi_traces_off),
        )
    }

    fun toggleAlerts() {
        val on = !_mission.value.alertsOn
        alertInside = emptySet()
        alertNear = emptySet()
        _mission.value = _mission.value.copy(
            alertsOn = on,
            notice = if (on) I18n.t(R.string.notice_alerts_on) else I18n.t(R.string.notice_alerts_off),
        )
    }

    fun placeRally() {
        val node = radio.nodes.value.firstOrNull { it.num == (_selectedNum.value ?: -1) }
            ?: radio.nodes.value.firstOrNull { it.self }
        if (node?.lat == null || node.lon == null) {
            _hint.value = I18n.t(R.string.hint_no_rally_position)
            return
        }
        radio.publish(
            "waypoint",
            radio.nextId("waypoint"),
            MissionLogic.RALLY_ICON,
            listOf(LatLon(node.lat, node.lon)),
            _channel.value,
            I18n.t(R.string.note_rally),
        )
        _mission.value = _mission.value.copy(notice = I18n.t(R.string.notice_rally_emitted))
    }

    fun toggleNight() {
        val on = !_mission.value.night
        _mission.value = _mission.value.copy(
            night = on,
            bigButtons = on,
            notice = if (on) I18n.t(R.string.notice_night_on) else I18n.t(R.string.notice_night_off),
        )
    }

    fun toggleLock() {
        val on = !_mission.value.lock
        _mission.value = _mission.value.copy(
            lock = on,
            notice = if (on) I18n.t(R.string.notice_lock_on) else I18n.t(R.string.notice_lock_off),
        )
    }

    fun unlockLongPress() {
        if (_mission.value.lock) {
            _mission.value = _mission.value.copy(lock = false, notice = I18n.t(R.string.notice_lock_off))
        }
    }

    fun toggleReplay() {
        val on = !_mission.value.replayOn
        if (on && primaryTrace.points.isEmpty()) {
            _hint.value = I18n.t(R.string.hint_no_trace_replay)
            return
        }
        _mission.value = _mission.value.copy(
            replayOn = on,
            replayPoint = if (on) primaryTrace.sampleAt(_mission.value.replayRatio.toDouble()) else null,
            notice = if (on) I18n.t(R.string.notice_replay_on) else I18n.t(R.string.notice_replay_off),
        )
    }

    fun scrubReplay(ratio: Float) {
        val clamped = ratio.coerceIn(0f, 1f)
        _mission.value = _mission.value.copy(
            replayRatio = clamped,
            replayPoint = if (_mission.value.replayOn) primaryTrace.sampleAt(clamped.toDouble()) else null,
        )
    }

    fun requestTileSnapshot(): MissionLogic.Bounds? {
        return computeBounds(radio.nodes.value, radio.objects.value)
    }

    fun onMapReady() {
        _mapReady.value = true
    }

    /** Prefetch zone visible (dernier viewport [updateViewport]). */
    fun prefetchVisibleTiles() {
        val vp = _viewport.value
        if (vp == null) {
            pushToast(I18n.t(R.string.toast_map_not_ready))
            return
        }
        tiles.prefetchVisible(vp.north, vp.east, vp.south, vp.west, vp.zoom)
    }

    fun prefetchMissionTiles() {
        val bounds = requestTileSnapshot()
        if (bounds == null) {
            pushToast(I18n.t(R.string.toast_no_mission_bbox))
            return
        }
        val zoom = _viewport.value?.zoom ?: 14
        tiles.prefetchVisible(bounds.north, bounds.east, bounds.south, bounds.west, zoom)
    }

    private fun ingestPositions(nodes: List<MeshNode>) {
        val state = _mission.value
        for (node in nodes) {
            val lat = node.lat ?: continue
            val lon = node.lon ?: continue
            if (state.recordTrace && node.num == state.followNum) {
                primaryTrace.offer(lat, lon)
            }
            if (state.multiBreadcrumb && node.num in _picked.value && node.num != state.followNum) {
                crumbs.getOrPut(node.num) { TraceBuffer() }.offer(lat, lon)
            }
        }
        publishMissionUi()
    }

    private fun checkAlerts(nodes: List<MeshNode>, objects: List<TacticalObject>) {
        val follow = nodes.firstOrNull { it.num == _mission.value.followNum }
            ?: nodes.firstOrNull { it.self }
        val lat = follow?.lat ?: return
        val lon = follow.lon ?: return
        val zones = objects.filter { it.kind == "polygon" && it.points.size >= 3 && !it.deleted }
            .map { "${it.kind}:${it.objectId}" to it.points }
        val points = objects.filter { it.kind == "waypoint" && it.points.isNotEmpty() && !it.deleted }
            .map { Triple("${it.kind}:${it.objectId}", it.points[0].lat, it.points[0].lon) }
        val (events, inside, near) = evaluateGeoAlerts(lat, lon, zones, points, alertInside, alertNear)
        alertInside = inside
        alertNear = near
        for (event in events) {
            radioNotice(I18n.alertEventLabel(event))
            beep()
        }
    }

    private fun radioNotice(text: String) {
        // notice is owned by RadioClient; surface via hint for Mission events
        _hint.value = text
        _mission.value = _mission.value.copy(notice = text)
    }

    private fun beep() {
        runCatching {
            val generator = tone ?: ToneGenerator(AudioManager.STREAM_NOTIFICATION, 80).also { tone = it }
            generator.startTone(ToneGenerator.TONE_PROP_BEEP, 180)
        }
    }

    private fun tickMission(force: Boolean = false) {
        val state = _mission.value
        if (!state.followActive || state.followPaused) {
            refreshMissionBanner(radio.nodes.value, radio.objects.value)
            return
        }
        val now = SystemClock.elapsedRealtime()
        if (!force && now - lastFitAt < MissionLogic.FOLLOW_THROTTLE_MS) return
        lastFitAt = now
        val bounds = computeBounds(radio.nodes.value, radio.objects.value)
        _mission.value = state.copy(fitBounds = bounds)
        refreshMissionBanner(radio.nodes.value, radio.objects.value)
    }

    private fun computeBounds(nodes: List<MeshNode>, objects: List<TacticalObject>): MissionLogic.Bounds? {
        val followNum = _mission.value.followNum
        val follow = nodes.firstOrNull { it.num == followNum }
        val followPoint = if (follow?.lat != null && follow.lon != null) LatLon(follow.lat, follow.lon) else null
        val nodePoints = nodes.mapNotNull { n ->
            if (n.lat != null && n.lon != null) LatLon(n.lat, n.lon) else null
        }
        val tactical = objects.filterNot { it.deleted }.flatMap { it.points }
        val packed = buildList {
            if (followPoint != null) add(followPoint)
            addAll(nodePoints)
            addAll(tactical)
        }
        return MissionLogic.expandBounds(packed)
    }

    private fun publishMissionUi() {
        val state = _mission.value
        _mission.value = state.copy(
            primaryTrace = primaryTrace.points.toList(),
            crumbTraces = crumbs.mapValues { it.value.points.toList() },
            replayPoint = if (state.replayOn) primaryTrace.sampleAt(state.replayRatio.toDouble()) else null,
        )
    }

    private fun refreshMissionBanner(nodes: List<MeshNode>, objects: List<TacticalObject>) {
        val state = _mission.value
        val follow = nodes.firstOrNull { it.num == state.followNum }
        val age = follow?.lastHeardMs?.takeIf { it > 0 }?.let { System.currentTimeMillis() - it }
        val speed = primaryTrace.recentSpeedMps()
        var rallyDist: Double? = null
        if (follow?.lat != null && follow.lon != null) {
            val rally = objects.firstOrNull { !it.deleted && it.icon == MissionLogic.RALLY_ICON && it.points.isNotEmpty() }
            if (rally != null) {
                rallyDist = MissionLogic.haversineM(follow.lat, follow.lon, rally.points[0].lat, rally.points[0].lon)
            }
        }
        val parts = mutableListOf(
            I18n.t(R.string.banner_trace, MissionLogic.formatDistanceM(primaryTrace.lengthM())),
            I18n.t(R.string.banner_contact, MissionLogic.formatAgeMs(age)),
        )
        if (rallyDist != null) {
            parts += I18n.t(R.string.banner_rally, MissionLogic.formatDistanceM(rallyDist))
            parts += I18n.t(
                R.string.banner_eta,
                MissionLogic.formatEta(MissionLogic.etaSeconds(rallyDist, speed)),
            )
        }
        when {
            state.followPaused -> parts += I18n.t(R.string.banner_pause)
            state.followActive -> parts += I18n.t(R.string.banner_follow)
        }
        if (state.lock) parts += I18n.t(R.string.banner_lock)
        if (state.night) parts += I18n.t(R.string.banner_night)
        val banner = parts.joinToString(" · ")
        val withNotice = if (state.notice.isBlank()) banner else "$banner · ${state.notice}"
        if (withNotice != state.banner) {
            _mission.value = state.copy(banner = withNotice)
        }
    }

    override fun onCleared() {
        tone?.release()
        tone = null
        radio.close()
    }
}
