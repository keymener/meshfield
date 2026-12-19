// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.Manifest
import android.content.res.Configuration
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.sizeIn
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.core.view.WindowCompat
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import android.provider.OpenableColumns
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.windowsizeclass.ExperimentalMaterial3WindowSizeClassApi
import androidx.compose.material3.windowsizeclass.WindowWidthSizeClass
import androidx.compose.material3.windowsizeclass.calculateWindowSizeClass
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.viewmodel.compose.viewModel

private enum class MapSheet { None, Mission, Pose, More, Node, Channel, Nodes }

class MainActivity : ComponentActivity() {
    @OptIn(ExperimentalMaterial3WindowSizeClassApi::class)
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        I18n.init(this)
        // Carte plein écran derrière les barres ; chrome Compose lit les insets (API 24-36).
        WindowCompat.setDecorFitsSystemWindows(window, false)
        enableEdgeToEdge(
            // Status transparente : le bandeau Ink opaque est dessiné dessous.
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            // Navigation opaque : barre système (3 boutons / gestes) reste visible, sans carte.
            navigationBarStyle = SystemBarStyle.dark(0xFF12160F.toInt()),
        )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            window.isStatusBarContrastEnforced = false
            window.isNavigationBarContrastEnforced = false
        }
        window.statusBarColor = android.graphics.Color.TRANSPARENT
        window.navigationBarColor = 0xFF12160F.toInt()
        setContent {
            val widthClass = calculateWindowSizeClass(this).widthSizeClass
            MaterialTheme(colorScheme = tacticalColors) {
                Box(Modifier.fillMaxSize()) {
                    TacticalRoot(widthClass = widthClass)
                }
            }
        }
    }
}

/** Insets chrome uniquement — pas de safeDrawing (évite bandes vides MIUI/Pixel). */
@Composable
private fun topChromeInsets(): WindowInsets =
    WindowInsets.statusBars
        .union(WindowInsets.displayCutout.only(WindowInsetsSides.Top + WindowInsetsSides.End))
        // Nav latérale paysage (Redmi 3 boutons à droite) : contenu à gauche de la barre.
        .union(WindowInsets.navigationBars.only(WindowInsetsSides.End))

@Composable
private fun bottomChromeInsets(): WindowInsets = WindowInsets.navigationBars

/** Rail droite : bas + bord final (nav paysage / gestes / encoche). */
@Composable
private fun railChromeInsets(): WindowInsets =
    WindowInsets.navigationBars.only(WindowInsetsSides.End + WindowInsetsSides.Bottom)
        .union(WindowInsets.displayCutout.only(WindowInsetsSides.End))

private val Ink = Color(0xFF12160F)
private val Paper = Color(0xFFE7E1D1)
private val Amber = Color(0xFFF0A202)
private val Green = Color(0xFF3DDC6E)

private val tacticalColors = darkColorScheme(
    primary = Green,
    onPrimary = Ink,
    secondary = Amber,
    background = Ink,
    surface = Color(0xFF1C2218),
    onBackground = Paper,
    onSurface = Paper,
)

@Composable
private fun TacticalRoot(
    widthClass: WindowWidthSizeClass,
    model: TacticalViewModel = viewModel(),
) {
    val link by model.radio.link.collectAsState()
    var mapOpen by remember { mutableStateOf(false) }
    var canReturnToTools by remember { mutableStateOf(false) }
    var openToolsOnMap by remember { mutableStateOf(false) }
    val context = androidx.compose.ui.platform.LocalContext.current
    var granted by remember { mutableStateOf(hasRadioPermission(context)) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
        granted = result.values.all { it }
        if (granted && model.radio.rememberedAddress != null && model.radio.bluetoothReady()) {
            model.radio.connectRemembered()
        }
    }
    val askNotify = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    androidx.compose.runtime.LaunchedEffect(Unit) {
        if (granted && model.radio.rememberedAddress != null && model.radio.bluetoothReady()) {
            model.radio.connectRemembered()
        } else if (!granted) {
            ask.launch(radioPermissions())
        }
    }
    androidx.compose.runtime.LaunchedEffect(granted) {
        if (!granted || Build.VERSION.SDK_INT < 33) return@LaunchedEffect
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) !=
            android.content.pm.PackageManager.PERMISSION_GRANTED
        ) {
            askNotify.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }
    androidx.compose.runtime.LaunchedEffect(link) {
        if (link is LinkState.Live) mapOpen = true
    }
    if (!granted) {
        NeedPermission { ask.launch(radioPermissions()) }
    } else if (mapOpen) {
        TacticalMap(model, widthClass, openTools = openToolsOnMap) {
            canReturnToTools = true
            mapOpen = false
        }
        if (openToolsOnMap) {
            SideEffect { openToolsOnMap = false }
        }
    } else {
        PairScreen(
            model,
            onBack = if (canReturnToTools) {
                {
                    openToolsOnMap = true
                    mapOpen = true
                }
            } else {
                null
            },
        )
    }
}

private fun radioPermissions(): Array<String> {
    // Localisation fine : scan BLE (API 24–30) + GPS téléphone repli (règle 13, toutes API).
    return if (Build.VERSION.SDK_INT >= 31) {
        arrayOf(
            Manifest.permission.BLUETOOTH_SCAN,
            Manifest.permission.BLUETOOTH_CONNECT,
            Manifest.permission.ACCESS_FINE_LOCATION,
        )
    } else {
        arrayOf(Manifest.permission.ACCESS_FINE_LOCATION)
    }
}

private fun hasRadioPermission(context: android.content.Context): Boolean {
    return radioPermissions().all {
        ContextCompat.checkSelfPermission(context, it) == android.content.pm.PackageManager.PERMISSION_GRANTED
    }
}

@Composable
private fun NeedPermission(onAsk: () -> Unit) {
    Column(
        Modifier
            .fillMaxSize()
            .windowInsetsPadding(topChromeInsets())
            .windowInsetsPadding(bottomChromeInsets())
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        PairIntro()
        val why = if (Build.VERSION.SDK_INT >= 31) {
            stringResource(R.string.pair_need_bluetooth)
        } else {
            stringResource(R.string.pair_need_location)
        }
        ToolsHelp(why)
        FieldButton(
            stringResource(R.string.action_allow),
            Modifier.fillMaxWidth(),
            onClick = onAsk,
        )
    }
}

@Composable
private fun PairIntro() {
    Text(stringResource(R.string.app_name), color = Green, fontSize = 22.sp, fontFamily = FontFamily.Monospace)
    ToolsHelp(stringResource(R.string.help_version, BuildConfig.VERSION_NAME))
    ToolsHelp(stringResource(R.string.pair_intro))
}

@Composable
private fun PairScreen(model: TacticalViewModel, onBack: (() -> Unit)? = null) {
    val found by model.radio.found.collectAsState()
    val link by model.radio.link.collectAsState()
    val notice by model.radio.notice.collectAsState()
    if (onBack != null) {
        BackHandler(onBack = onBack)
    }
    Column(
        Modifier
            .fillMaxSize()
            .windowInsetsPadding(topChromeInsets())
            .windowInsetsPadding(bottomChromeInsets())
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        if (onBack != null) {
            FieldButton(
                stringResource(R.string.action_back),
                Modifier.fillMaxWidth(),
                onClick = onBack,
            )
        }
        PairIntro()
        ToolsHelp(stringResource(R.string.pair_pick_node))
        Text(I18n.linkLabel(link), color = Amber, fontSize = 12.sp, fontFamily = FontFamily.Monospace)
        if (notice.isNotBlank()) ToolsHelp(notice)
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            FieldButton(
                stringResource(R.string.action_scan),
                Modifier.weight(1f),
                onClick = { model.radio.startScan() },
            )
            if (model.radio.rememberedAddress != null) {
                FieldButton(
                    stringResource(R.string.action_last),
                    Modifier.weight(1f),
                    onClick = { model.radio.connectRemembered() },
                )
            }
        }
        LazyColumn(
            Modifier.weight(1f),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            items(found, key = { it.address }) { radio ->
                FieldButton(
                    "${radio.name}  ${radio.rssi} dBm",
                    Modifier.fillMaxWidth(),
                    onClick = { model.radio.connect(radio.address, radio.name) },
                )
            }
        }
    }
}

@Composable
private fun TacticalMap(
    model: TacticalViewModel,
    widthClass: WindowWidthSizeClass,
    openTools: Boolean = false,
    onLeave: () -> Unit,
) {
    val nodes by model.radio.nodes.collectAsState()
    val objects by model.radio.objects.collectAsState()
    val objectFilter by model.objectFilter.collectAsState()
    val objectDetail by model.objectDetail.collectAsState()
    val channels by model.radio.channels.collectAsState()
    val link by model.radio.link.collectAsState()
    val mode by model.mode.collectAsState()
    val draft by model.draft.collectAsState()
    val seriesCount by model.seriesCount.collectAsState()
    val pointIcon by model.pointIcon.collectAsState()
    val routePick by model.routePick.collectAsState()
    val prompt by model.prompt.collectAsState()
    val channel by model.channel.collectAsState()
    val messages by model.radio.messages.collectAsState()
    val alertKey by model.radio.alertKey.collectAsState()
    val pulseNode by model.radio.pulseNode.collectAsState()
    val peerSent by model.radio.peerSent.collectAsState()
    val syncIgnore by model.radio.syncIgnore.collectAsState()
    val meshAlign by model.radio.meshAlign.collectAsState()
    val campaigns by model.radio.campaigns.collectAsState()
    val activeCampaign by model.radio.activeCampaign.collectAsState()
    val campaignPrompt by model.radio.campaignPrompt.collectAsState()
    val mission by model.mission.collectAsState()
    val hubNum by model.hubNum.collectAsState()
    val mapFocus by model.mapFocus.collectAsState()
    val picked by model.picked.collectAsState()
    val toast by model.toast.collectAsState()
    val seeBanner by model.seeBanner.collectAsState()
    val mapAction by model.mapAction.collectAsState()
    val viewport by model.viewport.collectAsState()
    val cacheUsed by model.tiles.usedBytes.collectAsState()
    val cacheMax by model.tiles.maxBytes.collectAsState()
    val overlays by model.tiles.overlays.collectAsState()
    val localBasemaps by model.tiles.localBasemaps.collectAsState()
    val hillshade by model.tiles.hillshade.collectAsState()
    val overlayScope = rememberCoroutineScope()
    val overlayContext = androidx.compose.ui.platform.LocalContext.current
    val pickOverlay = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        val resolver = overlayContext.contentResolver
        val name = resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) cursor.getString(0) else null
        } ?: "mbtiles"
        overlayScope.launch(kotlinx.coroutines.Dispatchers.IO) {
            resolver.openInputStream(uri)?.use { input ->
                model.tiles.importOverlay(name, input)
            }
        }
    }
    val pickBasemap = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        val resolver = overlayContext.contentResolver
        val name = resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) cursor.getString(0) else null
        } ?: "pmtiles"
        overlayScope.launch(kotlinx.coroutines.Dispatchers.IO) {
            resolver.openInputStream(uri)?.use { input ->
                model.tiles.importBasemap(name, input)
            }
        }
    }
    val prefetch by model.tiles.prefetch.collectAsState()
    var objectsOpen by remember { mutableStateOf(false) }
    val mapObjects = remember(objects, objectFilter) { model.mapObjects(objects) }
    var journalOpen by remember { mutableStateOf(false) }
    var journalSeenCount by remember { mutableStateOf(0) }
    var lastPresetSendMs by remember { mutableStateOf(0L) }
    var confirmWipe by remember { mutableStateOf(false) }
    var confirmCacheClear by remember { mutableStateOf(false) }
    var confirmDisconnect by remember { mutableStateOf(false) }
    var campaignCreateOpen by remember { mutableStateOf(false) }
    var campaignDeleteOpen by remember { mutableStateOf(false) }
    var campaignName by remember { mutableStateOf("") }
    var messageText by remember { mutableStateOf("") }
    var destNum by remember { mutableStateOf(0) }
    var destMenu by remember { mutableStateOf(false) }
    var sheet by remember { mutableStateOf(if (openTools) MapSheet.More else MapSheet.None) }
    var hubDm by remember { mutableStateOf("") }
    var basemapId by remember { mutableStateOf(MapLayers.PROVIDER_IGN_PLAN) }
    var basemapSheet by remember { mutableStateOf(false) }
    val self = nodes.firstOrNull { it.self }
    val channelLabel = channels.firstOrNull { it.index == channel }?.label ?: I18n.t(R.string.channel_word)
    val drawing = mode != DrawMode.None
    val big = mission.bigButtons
    val lastMessage = messages.lastOrNull()
    val config = LocalConfiguration.current
    val landscape = config.orientation == Configuration.ORIENTATION_LANDSCAPE
    val wide = widthClass != WindowWidthSizeClass.Compact
    val chipMode = if (landscape) HudChipMode.Compact else HudChipMode.Full
    val thinChrome = landscape || wide
    val shortName = self?.shortName?.takeIf { it.isNotBlank() }
        ?: (link as? LinkState.Live)?.label?.takeIf { it.isNotBlank() }
        ?: "—"
    val nodeIdLabel = self?.nodeId?.takeIf { it.isNotBlank() } ?: "—"
    val batteryFull = buildString {
        val pct = self?.battery
        if (pct != null) append("$pct%") else append("—%")
        val volts = self?.voltage
        if (volts != null) append(" (${"%.2f".format(volts)}V)")
    }
    val batteryCompact = self?.battery?.let { "$it%" } ?: "—%"
    val channelFull = channelGlance(channel, channelLabel)
    val channelCompact = channelGlance(channel, channelLabel, maxName = 12)
    val campaignFull = I18n.campaignLabel(activeCampaign.name).ifBlank { "—" }.uppercase()
    val campaignCompact = I18n.campaignLabel(activeCampaign.name).take(12).ifBlank { "—" }.uppercase()
    val hardwareText = self?.hwModel?.takeIf { it.isNotBlank() } ?: "—"
    val cacheOk = stringResource(R.string.nav_cache_ok)
    val cacheEmpty = stringResource(R.string.nav_cache_empty)
    val cacheText = when {
        cacheUsed > 0L -> cacheOk
        model.tiles.isOnline() -> cacheOk
        else -> cacheEmpty
    }
    var chipCampaignMenu by remember { mutableStateOf(false) }
    val maxMb = (cacheMax / (1024L * 1024L)).toInt().coerceAtLeast(50)
    LaunchedEffect(Unit) { model.refreshTileUsage() }
    LaunchedEffect(sheet) {
        if (sheet == MapSheet.More) model.refreshTileUsage()
    }

    val viewLat = viewport?.let { (it.north + it.south) / 2.0 } ?: 46.6
    val viewLon = viewport?.let { (it.east + it.west) / 2.0 } ?: 2.4
    val shownBasemap = MapLayers.displayedBasemap(basemapId, viewLat, viewLon)
    LaunchedEffect(shownBasemap) { model.tiles.setActiveBasemap(shownBasemap) }

    Box(Modifier.fillMaxSize().imePadding()) {
        MapPane(
            nodes = model.nodesOnMap(nodes, pulseNode),
            objects = mapObjects,
            draft = draft,
            drawing = drawing,
            placeAtFinger = mode == DrawMode.Point || mode == DrawMode.Route,
            numbered = mode == DrawMode.Route,
            draftDots = mode == DrawMode.Point,
            measuring = mode == DrawMode.Measure,
            routePick = routePick,
            basemapId = shownBasemap,
            overlays = overlays,
            hillshade = hillshade,
            alertKey = alertKey,
            pulseNode = pulseNode,
            mission = mission,
            mapFocus = mapFocus,
            mapAction = mapAction,
            tilePort = model.tiles,
            onMapActionConsumed = model::consumeMapAction,
            onViewport = model::updateViewport,
            onBearing = model::reportMapBearing,
            onMapReady = model::onMapReady,
            onTap = model::onMapTap,
            onDraftStep = model::onDraftStep,
            onNode = { num ->
                model.openNodeHub(num)
                if (nodes.none { it.num == num && it.self }) destNum = num
                hubDm = ""
                sheet = MapSheet.Node
            },
            onObject = model::openObjectDetail,
            onPan = model::pauseByPan,
            onUnlock = model::unlockLongPress,
            modifier = Modifier.fillMaxSize(),
        )

        val gpsSource = self?.positionSource ?: PositionSource.None
        val gpsLevel = self?.gpsFixLevel() ?: GpsFixLevel.None
        val gpsLat = self?.lat?.let { "%.5f".format(it) } ?: "—"
        val gpsLon = self?.lon?.let { "%.5f".format(it) } ?: "—"
        val gpsAlt = self?.altitudeM?.let { "${it} m" } ?: "—"
        val gpsSats = self?.satsInView?.toString() ?: "—"
        val gpsFix = self?.fixQuality?.toString() ?: "—"
        val gpsSpeed = self?.groundSpeedKmh?.let { "$it km/h" } ?: "—"
        androidx.compose.runtime.LaunchedEffect(Unit) {
            model.radio.ensurePhoneGps()
        }
        Box(
            Modifier
                .align(Alignment.TopCenter)
                .fillMaxWidth()
                // Fond opaque d'abord : couvre status/encoche ; contenu sous les insets.
                .background(Ink)
                .windowInsetsPadding(topChromeInsets()),
        ) {
            TopStatusChip(
                shortName = shortName.take(8),
                nodeId = nodeIdLabel.take(14),
                connected = link is LinkState.Live,
                // Portrait comme paysage : pastilles compactes pour rester sur 1–2 rangées.
                batteryText = batteryCompact,
                channelText = channelCompact,
                campaignText = campaignCompact,
                hardwareText = hardwareText,
                cacheText = cacheText,
                meshAlignText = meshAlign.first,
                gpsLevel = gpsLevel,
                gpsSource = gpsSource,
                gpsLat = gpsLat,
                gpsLon = gpsLon,
                gpsAlt = gpsAlt,
                gpsSats = gpsSats,
                gpsFix = gpsFix,
                gpsSpeed = gpsSpeed,
                mode = chipMode,
                onChannel = { sheet = MapSheet.Channel },
                onCampaign = { chipCampaignMenu = true },
                modifier = Modifier.fillMaxWidth(),
            )
            DropdownMenu(
                expanded = chipCampaignMenu,
                onDismissRequest = { chipCampaignMenu = false },
            ) {
                campaigns.forEach { item ->
                    DropdownMenuItem(
                        text = { Text(item.name, fontSize = 12.sp) },
                        onClick = {
                            model.radio.selectCampaign(item.id)
                            chipCampaignMenu = false
                        },
                    )
                }
            }
        }

        val bannerTop = if (chipMode == HudChipMode.Compact) 48.dp else 56.dp
        seeBanner?.let { banner ->
            TacticalSeeBannerBar(
                text = banner.label,
                onSee = model::openSeeBanner,
                onDismiss = model::dismissSeeBanner,
                modifier = Modifier
                    .align(Alignment.TopCenter)
                    .fillMaxWidth()
                    .padding(horizontal = 10.dp)
                    .padding(top = bannerTop),
            )
        }
        FloatingToast(
            text = toast,
            onDismiss = model::clearToast,
            modifier = Modifier
                .align(Alignment.TopCenter)
                .padding(
                    top = if (seeBanner != null) bannerTop + 56.dp else bannerTop,
                ),
        )

        val unreadMessages = (messages.size - journalSeenCount).coerceAtLeast(0)
        val mapBearing by model.mapBearing.collectAsState()
        RightThumbRail(
            measuring = mode == DrawMode.Measure,
            unreadMessages = unreadMessages,
            mapBearing = mapBearing,
            onResetNorth = { model.resetMapNorth() },
            onBasemap = { basemapSheet = true },
            onMeasure = model::toggleMeasure,
            onZoomIn = { model.requestMapAction(TacticalViewModel.MapAction.ZoomIn) },
            onZoomOut = { model.requestMapAction(TacticalViewModel.MapAction.ZoomOut) },
            onRecenter = { model.centerOnVisibleNode() },
            onJournal = {
                journalOpen = true
                journalSeenCount = messages.size
            },
            modifier = Modifier
                .align(Alignment.CenterEnd)
                .windowInsetsPadding(railChromeInsets())
                .padding(end = 8.dp, bottom = if (thinChrome) 64.dp else 120.dp),
        )

        Text(
            text = buildString {
                append(
                    stringResource(
                        if (shownBasemap in localBasemaps) {
                            R.string.map_attr_local
                        } else {
                            MapLayers.attributionRes(shownBasemap)
                        },
                    ),
                )
                if (overlays.any { it.visible } && shownBasemap !in localBasemaps) {
                    append(" · ")
                    append(stringResource(R.string.map_attr_local))
                }
                if (hillshade.visible) {
                    append(" · ")
                    append(stringResource(R.string.map_attr_hillshade))
                }
            },
            color = Paper.copy(alpha = 0.78f),
            fontSize = 9.sp,
            fontFamily = FontFamily.Monospace,
            maxLines = 4,
            modifier = Modifier
                .align(Alignment.BottomStart)
                .windowInsetsPadding(bottomChromeInsets())
                .padding(start = 8.dp, bottom = if (thinChrome) 56.dp else 108.dp)
                .background(Ink.copy(alpha = 0.55f), RoundedCornerShape(3.dp))
                .padding(horizontal = 6.dp, vertical = 2.dp),
        )

        Column(
            Modifier
                .align(Alignment.BottomCenter)
                .fillMaxWidth()
                // Fond opaque d'abord : pas de carte entre boutons et barre système.
                .background(Ink.copy(alpha = 0.96f))
                .windowInsetsPadding(bottomChromeInsets())
                .padding(horizontal = 6.dp, vertical = if (thinChrome) 3.dp else 6.dp),
            verticalArrangement = Arrangement.spacedBy(if (thinChrome) 2.dp else 4.dp),
        ) {
            if (drawing) {
                PoseTypeBar(
                    mode = mode,
                    draftCount = draft.size,
                    seriesCount = seriesCount,
                    pointIcon = pointIcon,
                    distanceLabel = MissionLogic.pathDistanceLabel(draft),
                    canFinish = (mode == DrawMode.Point && seriesCount >= 1) ||
                        (mode == DrawMode.Zone && draft.size >= 3) ||
                        (mode == DrawMode.Route && draft.size >= 2),
                    onPoint = model::armPoint,
                    onZone = model::armZone,
                    onRoute = model::armRoute,
                    onPointIcon = model::setPointIcon,
                    onValidate = {
                        when (mode) {
                            DrawMode.Point -> model.finishPointSeries()
                            DrawMode.Measure -> model.validateReticle()
                            DrawMode.Zone, DrawMode.Route -> model.finishZone()
                            DrawMode.None -> Unit
                        }
                    },
                    onCancel = model::cancelDraw,
                    onDrop = model::dropStep,
                )
            }
            if (lastMessage != null && !thinChrome) {
                Text(
                    chatLabel(lastMessage),
                    color = if (lastMessage.mine) Green else Paper,
                    fontSize = 11.sp,
                    maxLines = 1,
                    fontFamily = FontFamily.Monospace,
                )
            }
            if (thinChrome) {
                Row(
                    Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    CompactField(
                        messageText,
                        { messageText = it.take(200) },
                        stringResource(R.string.nav_text_hint),
                        Modifier.weight(1f).heightIn(min = 48.dp),
                    )
                    TinyButton(stringResource(R.string.nav_ok), Green, thumb = true) {
                        model.radio.sendText(messageText, channel, destNum)
                        messageText = ""
                    }
                    TinyButton(
                        stringResource(R.string.nav_pose),
                        Green,
                        active = sheet == MapSheet.Pose || mode != DrawMode.None,
                        thumb = true,
                    ) { sheet = if (sheet == MapSheet.Pose) MapSheet.None else MapSheet.Pose }
                    TinyButton(
                        stringResource(R.string.nav_mission),
                        Amber,
                        active = sheet == MapSheet.Mission || mission.followActive,
                        thumb = true,
                    ) { sheet = if (sheet == MapSheet.Mission) MapSheet.None else MapSheet.Mission }
                    TinyButton(
                        stringResource(R.string.nav_tools),
                        Paper,
                        active = sheet == MapSheet.More,
                        thumb = true,
                    ) { sheet = if (sheet == MapSheet.More) MapSheet.None else MapSheet.More }
                }
            } else {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    TinyButton(
                        if (destNum == 0) channelFull else {
                            nodes.firstOrNull { it.num == destNum }?.shortName ?: I18n.t(R.string.ble_node_default)
                        },
                        Amber,
                        thumb = true,
                    ) { destMenu = true }
                    DropdownMenu(expanded = destMenu, onDismissRequest = { destMenu = false }) {
                        DropdownMenuItem(
                            text = { Text(stringResource(R.string.chat_channel_label, channelFull), fontSize = 12.sp) },
                            onClick = {
                                destNum = 0
                                destMenu = false
                            },
                        )
                        nodes.filterNot { it.self }.forEach { node ->
                            DropdownMenuItem(text = { Text(node.shortName, fontSize = 12.sp) }, onClick = {
                                destNum = node.num
                                destMenu = false
                            })
                        }
                    }
                    CompactField(
                        messageText,
                        { messageText = it.take(200) },
                        stringResource(R.string.nav_text_hint),
                        Modifier.weight(1f).padding(horizontal = 4.dp).heightIn(min = 48.dp),
                    )
                    TinyButton(stringResource(R.string.nav_ok), Green, thumb = true) {
                        model.radio.sendText(messageText, channel, destNum)
                        messageText = ""
                    }
                }
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    TinyButton(
                        stringResource(R.string.nav_pose),
                        Green,
                        active = sheet == MapSheet.Pose || mode != DrawMode.None,
                        thumb = true,
                        modifier = Modifier.weight(1f),
                    ) { sheet = if (sheet == MapSheet.Pose) MapSheet.None else MapSheet.Pose }
                    TinyButton(
                        stringResource(R.string.nav_mission),
                        Amber,
                        active = sheet == MapSheet.Mission || mission.followActive,
                        thumb = true,
                        modifier = Modifier.weight(1f),
                    ) { sheet = if (sheet == MapSheet.Mission) MapSheet.None else MapSheet.Mission }
                    TinyButton(
                        stringResource(R.string.nav_tools),
                        Paper,
                        active = sheet == MapSheet.More,
                        thumb = true,
                        modifier = Modifier.weight(1f),
                    ) { sheet = if (sheet == MapSheet.More) MapSheet.None else MapSheet.More }
                }
            }
        }

        if (sheet != MapSheet.None) {
            val dismissSheet = {
                sheet = MapSheet.None
                model.closeNodeHub()
            }
            Box(
                Modifier
                    .fillMaxSize()
                    .background(Color(0x66000000))
                    .clickable { dismissSheet() },
            )
            val sheetMax = if (sheet == MapSheet.More) {
                (LocalConfiguration.current.screenHeightDp * 0.82f).dp
            } else {
                440.dp
            }
            Column(
                Modifier
                    .align(Alignment.BottomCenter)
                    .fillMaxWidth()
                    .windowInsetsPadding(bottomChromeInsets())
                    .heightIn(max = sheetMax)
                    .clip(RoundedCornerShape(topStart = 12.dp, topEnd = 12.dp))
                    .background(Color(0xFF1C2218))
                    .padding(10.dp)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                when (sheet) {
                    MapSheet.Pose -> PoseSheet(
                        big = big,
                        onPoint = {
                            model.armPoint()
                            dismissSheet()
                        },
                        onZone = {
                            model.armZone()
                            dismissSheet()
                        },
                        onRoute = {
                            model.armRoute()
                            dismissSheet()
                        },
                        onMeasure = {
                            model.toggleMeasure()
                            dismissSheet()
                        },
                        onClose = dismissSheet,
                    )
                    MapSheet.Mission -> MissionSheet(
                        mission = mission,
                        big = big,
                        onFollow = model::toggleFollow,
                        onResume = model::resumeFollow,
                        onTrace = model::toggleTrace,
                        onClearTrace = model::clearTrace,
                        onToRoute = {
                            model.convertTraceToRoute()
                            dismissSheet()
                        },
                        onMulti = model::toggleMulti,
                        onAlerts = model::toggleAlerts,
                        onRally = model::placeRally,
                        onNight = model::toggleNight,
                        onTiles = { model.prefetchMissionTiles() },
                        onReplay = model::toggleReplay,
                        onScrub = model::scrubReplay,
                        onLock = model::toggleLock,
                        onClose = dismissSheet,
                    )
                    MapSheet.More -> MoreSheet(
                        onCampaignNew = {
                            campaignName = ""
                            campaignCreateOpen = true
                            dismissSheet()
                        },
                        onCampaignShare = {
                            model.radio.announceCampaign()
                            dismissSheet()
                        },
                        onCampaignDelete = {
                            campaignDeleteOpen = true
                            dismissSheet()
                        },
                        onObjects = {
                            objectsOpen = true
                            dismissSheet()
                        },
                        onLeave = onLeave,
                        onNodesStatus = { sheet = MapSheet.Nodes },
                        onDisconnect = { confirmDisconnect = true },
                        cacheUsedLabel = TileCacheMath.formatBytes(cacheUsed),
                        cacheMaxMb = maxMb,
                        prefetchLabel = prefetch.message,
                        prefetchRunning = prefetch.running,
                        online = model.tiles.isOnline(),
                        onCacheMax = model::setTileCacheMaxMb,
                        onCacheClear = { confirmCacheClear = true },
                        onPrefetch = { model.prefetchVisibleTiles() },
                        onCancelPrefetch = model::cancelTilePrefetch,
                        onClose = dismissSheet,
                    )
                    MapSheet.Channel -> ChannelSheet(
                        channels = channels,
                        selected = channel,
                        onPick = {
                            model.selectChannel(it)
                            dismissSheet()
                        },
                        onClose = dismissSheet,
                    )
                    MapSheet.Nodes -> NodesStatusSheet(
                        nodes = nodes,
                        self = self,
                        picked = picked,
                        syncIgnore = syncIgnore,
                        peerSync = peerSent,
                        onMapPin = model::onMapPinClick,
                        onToggleSyncExpect = model.radio::toggleSyncExpect,
                        onDirectMessage = { num ->
                            if (nodes.none { it.num == num && it.self }) {
                                destNum = num
                                dismissSheet()
                            }
                        },
                        onOpen = { num ->
                            model.openNodeHub(num)
                            hubDm = ""
                            sheet = MapSheet.Node
                        },
                        onClose = dismissSheet,
                    )
                    MapSheet.Node -> {
                        val hub = nodes.firstOrNull { it.num == hubNum }
                        if (hub == null) {
                            dismissSheet()
                        } else {
                            NodeHubSheet(
                                node = hub,
                                self = self,
                                mission = mission,
                                picked = hub.num in picked,
                                channelLabel = channelLabel,
                                syncLabel = if (hub.self) {
                                    "—"
                                } else {
                                    peerSent[hub.nodeId]
                                        ?: I18n.t(R.string.peer_channel_sync_unknown)
                                },
                                messages = model.hubMessages(hub.num),
                                dm = hubDm,
                                onDm = { hubDm = it.take(200) },
                                big = big,
                                onFollow = { model.hubFollow(hub.num) },
                                onCenter = { model.centerOnVisibleNode() },
                                onTrace = { model.hubToggleTrace(hub.num) },
                                onClearTrace = model::clearTrace,
                                onToRoute = {
                                    model.convertTraceToRoute()
                                    dismissSheet()
                                },
                                onMulti = { model.hubToggleMulti(hub.num) },
                                onRally = { model.hubRally(hub.num) },
                                onWrite = {
                                    if (!hub.self) destNum = hub.num
                                    dismissSheet()
                                },
                                onSend = {
                                    model.hubSendDm(hub.num, hubDm)
                                    hubDm = ""
                                },
                                onClose = dismissSheet,
                            )
                        }
                    }
                    MapSheet.None -> Unit
                }
            }
        }
    }


    if (basemapSheet) {
        AlertDialog(
            onDismissRequest = { basemapSheet = false },
            title = { Text(stringResource(R.string.map_choose_basemap)) },
            text = {
                Column(
                    modifier = Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    MapLayers.catalogIds().forEach { id ->
                        val spec = MapLayers.basemap(id)
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable {
                                    basemapId = spec.id
                                    model.tiles.setActiveBasemap(spec.id)
                                },
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            RadioButton(
                                selected = basemapId == spec.id,
                                onClick = {
                                    basemapId = spec.id
                                    model.tiles.setActiveBasemap(spec.id)
                                },
                            )
                            Text(stringResource(MapLayers.labelRes(spec.labelKey)))
                        }
                    }
                    run {
                        val cacheLayers = buildList {
                            val external = shownBasemap in localBasemaps
                            val kind = MapLayers.basemapCacheKind(shownBasemap, external)
                            add(
                                CacheLayer(
                                    kind,
                                    model.tiles.storedBytes(shownBasemap),
                                    liveFills = kind == "prefetch" && !model.tiles.isOnline(),
                                ),
                            )
                            if (hillshade.visible) {
                                add(
                                    CacheLayer(
                                        "prefetch",
                                        model.tiles.storedBytes(MapLayers.PROVIDER_TERRARIUM),
                                        liveFills = true,
                                    ),
                                )
                            }
                            overlays.filter { it.visible }.forEach { ov ->
                                add(CacheLayer("local", model.tiles.storedBytes(ov.id)))
                            }
                        }
                        Text(
                            stringResource(
                                MapLayers.cacheStateRes(MapLayers.activeCacheKey(cacheLayers)),
                            ),
                        )
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Switch(
                            checked = hillshade.visible,
                            onCheckedChange = { model.tiles.setHillshadeVisible(it) },
                        )
                        Column(Modifier.weight(1f)) {
                            Text(stringResource(R.string.map_overlay_hillshade))
                            Text(stringResource(R.string.map_layer_opacity))
                            Slider(
                                value = hillshade.opacity.toFloat(),
                                onValueChange = { model.tiles.setHillshadeOpacity(it.toInt()) },
                                valueRange = 0f..100f,
                            )
                        }
                    }
                    Text(stringResource(R.string.map_overlay_contours))
                    Text(stringResource(R.string.map_overlay_pmtiles))
                    TextButton(onClick = { pickOverlay.launch("*/*") }) {
                        Text(stringResource(R.string.map_overlay_local))
                    }
                    TextButton(onClick = { pickBasemap.launch("*/*") }) {
                        Text(stringResource(R.string.map_import_basemap))
                    }
                    overlays.forEach { ov ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Switch(
                                checked = ov.visible,
                                onCheckedChange = { model.tiles.setOverlayVisible(ov.id, it) },
                            )
                            Column(Modifier.weight(1f)) {
                                Text(
                                    ov.name.ifBlank { stringResource(R.string.map_overlay_local) },
                                    maxLines = 1,
                                )
                                Text(stringResource(R.string.map_layer_opacity))
                                Slider(
                                    value = ov.opacity.toFloat(),
                                    onValueChange = { model.tiles.setOverlayOpacity(ov.id, it.toInt()) },
                                    valueRange = 0f..100f,
                                )
                            }
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { basemapSheet = false }) {
                    Text(stringResource(R.string.action_close))
                }
            },
        )
    }
    prompt?.let { pending -> PromptDialog(pending, model::dismissPrompt, model::confirmPrompt) }
    if (campaignPrompt != null) {
        val prompt = campaignPrompt!!
        AlertDialog(
            onDismissRequest = { model.radio.dismissCampaignPrompt() },
            title = { Text(stringResource(R.string.dialog_campaign_switch_title)) },
            text = {
                Text(
                    stringResource(
                        R.string.dialog_campaign_proposed,
                        prompt.from,
                        I18n.campaignLabel(prompt.campaign.name),
                    ) + "\n" + stringResource(R.string.dialog_campaign_switch_body),
                )
            },
            confirmButton = {
                TextButton(onClick = { model.radio.acceptCampaignPrompt() }) {
                    Text(stringResource(R.string.action_switch))
                }
            },
            dismissButton = {
                TextButton(onClick = { model.radio.dismissCampaignPrompt() }) {
                    Text(stringResource(R.string.action_keep))
                }
            },
        )
    }
    if (campaignCreateOpen) {
        AlertDialog(
            onDismissRequest = { campaignCreateOpen = false },
            title = { Text(stringResource(R.string.dialog_campaign_new_title)) },
            text = {
                androidx.compose.material3.OutlinedTextField(
                    value = campaignName,
                    onValueChange = { campaignName = it },
                    label = { Text(stringResource(R.string.field_name)) },
                    singleLine = true,
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        val label = campaignName.trim()
                        if (label.isNotEmpty()) {
                            model.radio.createCampaign(label)
                            campaignCreateOpen = false
                        }
                    },
                ) { Text(stringResource(R.string.action_create)) }
            },
            dismissButton = {
                TextButton(onClick = { campaignCreateOpen = false }) {
                    Text(stringResource(R.string.action_cancel))
                }
            },
        )
    }
    if (campaignDeleteOpen) {
        AlertDialog(
            onDismissRequest = { campaignDeleteOpen = false },
            title = { Text(stringResource(R.string.dialog_campaign_delete_title)) },
            text = {
                Text(
                    stringResource(
                        R.string.dialog_campaign_delete_body,
                        I18n.campaignLabel(activeCampaign.name),
                    ),
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        model.radio.deleteActiveCampaign()
                        campaignDeleteOpen = false
                    },
                ) { Text(stringResource(R.string.action_delete)) }
            },
            dismissButton = {
                TextButton(onClick = { campaignDeleteOpen = false }) {
                    Text(stringResource(R.string.action_cancel))
                }
            },
        )
    }
    if (objectsOpen) {
        ObjectsDialog(model, onClose = { objectsOpen = false }, onWipe = { confirmWipe = true })
    }
    objectDetail?.let { detail ->
        ObjectDetailDialog(
            item = detail,
            campaignName = I18n.campaignLabel(activeCampaign.name),
            onClose = model::closeObjectDetail,
            onHideOnMap = {
                model.toggleObjectOnMap(detail.kind, detail.objectId)
                model.closeObjectDetail()
            },
            onEdit = { model.editOwnObject(detail) },
        )
    }
    if (confirmWipe) {
        AlertDialog(
            onDismissRequest = { confirmWipe = false },
            title = { Text(stringResource(R.string.dialog_wipe_title)) },
            text = { Text(stringResource(R.string.dialog_wipe_body)) },
            confirmButton = {
                TextButton(onClick = {
                    model.radio.hideAll()
                    confirmWipe = false
                }) { Text(stringResource(R.string.action_wipe_all)) }
            },
            dismissButton = {
                TextButton(onClick = { confirmWipe = false }) {
                    Text(stringResource(R.string.action_cancel))
                }
            },
        )
    }
    if (confirmCacheClear) {
        AlertDialog(
            onDismissRequest = { confirmCacheClear = false },
            title = { Text(stringResource(R.string.dialog_cache_clear_title)) },
            text = { Text(stringResource(R.string.dialog_cache_clear_body)) },
            confirmButton = {
                TextButton(onClick = {
                    model.clearTileCache()
                    confirmCacheClear = false
                }) { Text(stringResource(R.string.action_clear)) }
            },
            dismissButton = {
                TextButton(onClick = { confirmCacheClear = false }) {
                    Text(stringResource(R.string.action_cancel))
                }
            },
        )
    }
    if (confirmDisconnect) {
        AlertDialog(
            onDismissRequest = { confirmDisconnect = false },
            title = { Text(stringResource(R.string.dialog_disconnect_title)) },
            text = { Text(stringResource(R.string.dialog_disconnect_body)) },
            confirmButton = {
                TextButton(onClick = {
                    model.radio.disconnect()
                    confirmDisconnect = false
                    sheet = MapSheet.None
                }) { Text(stringResource(R.string.action_disconnect)) }
            },
            dismissButton = {
                TextButton(onClick = { confirmDisconnect = false }) {
                    Text(stringResource(R.string.action_cancel))
                }
            },
        )
    }
    if (journalOpen) {
        RadioJournalSheet(
            channelGlance = channelGlance(channel, channelLabel),
            messages = messages,
            onPreset = { preset ->
                val now = System.currentTimeMillis()
                if (now - lastPresetSendMs < 5_000L) {
                    model.pushToast(I18n.t(R.string.toast_preset_throttle))
                } else {
                    lastPresetSendMs = now
                    model.radio.sendText(preset, channel, destNum)
                }
            },
            onClose = {
                journalOpen = false
                journalSeenCount = messages.size
            },
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun RadioJournalSheet(
    channelGlance: String,
    messages: List<ChatLine>,
    onPreset: (String) -> Unit,
    onClose: () -> Unit,
) {
    val radioPresets = listOf(
        stringResource(R.string.preset_position_reached),
        stringResource(R.string.preset_en_mouvement),
        stringResource(R.string.preset_test_radio),
        stringResource(R.string.preset_sur_zone),
        stringResource(R.string.preset_ok_recu),
        stringResource(R.string.preset_besoin_aide),
        stringResource(R.string.preset_retour_base),
    )
    val timeFmt = remember { SimpleDateFormat("HH:mm", Locale.getDefault()) }
    Box(Modifier.fillMaxSize()) {
        Box(
            Modifier
                .fillMaxSize()
                .background(Color(0x66000000))
                .clickable(onClick = onClose),
        )
        Column(
            Modifier
                .align(Alignment.BottomCenter)
                .fillMaxWidth()
                .windowInsetsPadding(bottomChromeInsets())
                .heightIn(max = 520.dp)
                .clip(RoundedCornerShape(topStart = 16.dp, topEnd = 16.dp))
                .background(Color(0xFF12160F))
                .padding(horizontal = 12.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Box(
                Modifier
                    .align(Alignment.CenterHorizontally)
                    .width(36.dp)
                    .height(4.dp)
                    .clip(RoundedCornerShape(2.dp))
                    .background(Color(0xFF4D6356)),
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(
                    Modifier
                        .size(36.dp)
                        .clip(RoundedCornerShape(50))
                        .background(Amber.copy(alpha = 0.25f))
                        .border(1.dp, Amber, RoundedCornerShape(50)),
                    contentAlignment = Alignment.Center,
                ) {
                    Text("✉", color = Amber, fontSize = 16.sp)
                }
                Text(
                    stringResource(R.string.journal_radio_title, channelGlance),
                    color = Paper,
                    fontSize = 16.sp,
                    fontFamily = FontFamily.Monospace,
                    modifier = Modifier.weight(1f).padding(horizontal = 10.dp),
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Box(
                    Modifier
                        .size(40.dp)
                        .clip(RoundedCornerShape(50))
                        .background(Color(0xFF24302A))
                        .clickable(onClick = onClose),
                    contentAlignment = Alignment.Center,
                ) {
                    Text("✕", color = Paper, fontSize = 16.sp)
                }
            }
            LazyColumn(
                Modifier
                    .fillMaxWidth()
                    .weight(1f, fill = false)
                    .heightIn(max = 280.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
                reverseLayout = false,
            ) {
                if (messages.isEmpty()) {
                    item {
                        Text(
                            stringResource(R.string.journal_empty),
                            color = Paper.copy(alpha = 0.7f),
                            fontSize = 12.sp,
                            fontFamily = FontFamily.Monospace,
                        )
                    }
                } else {
                    items(messages.takeLast(40), key = { "${it.atMs}:${it.who}:${it.text}" }) { line ->
                        Column(
                            Modifier
                                .fillMaxWidth()
                                .clip(RoundedCornerShape(12.dp))
                                .background(Color(0xFF1C2218))
                                .padding(horizontal = 12.dp, vertical = 10.dp),
                            verticalArrangement = Arrangement.spacedBy(4.dp),
                        ) {
                            Row(
                                Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Text(
                                    if (line.mine) stringResource(R.string.chat_mine_prefix, line.who) else line.who,
                                    color = Amber,
                                    fontSize = 13.sp,
                                    fontFamily = FontFamily.Monospace,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.weight(1f),
                                )
                                Text(
                                    timeFmt.format(Date(line.atMs)),
                                    color = Paper.copy(alpha = 0.55f),
                                    fontSize = 12.sp,
                                    fontFamily = FontFamily.Monospace,
                                )
                            }
                            Text(
                                line.text,
                                color = Paper,
                                fontSize = 13.sp,
                                fontFamily = FontFamily.Monospace,
                            )
                        }
                    }
                }
            }
            Text(
                stringResource(R.string.journal_presets_title),
                color = Paper.copy(alpha = 0.55f),
                fontSize = 11.sp,
                fontFamily = FontFamily.Monospace,
            )
            // Au-dessus de la barre système ; scroll si les chips dépassent (petit écran).
            Column(
                Modifier
                    .fillMaxWidth()
                    .heightIn(max = 168.dp)
                    .verticalScroll(rememberScrollState()),
            ) {
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    radioPresets.forEach { preset ->
                        Text(
                            preset,
                            color = Paper,
                            fontSize = 12.sp,
                            fontFamily = FontFamily.Monospace,
                            modifier = Modifier
                                .heightIn(min = 48.dp)
                                .clip(RoundedCornerShape(20.dp))
                                .background(Color(0xFF24302A))
                                .border(1.dp, Color(0xFF4D6356), RoundedCornerShape(20.dp))
                                .clickable { onPreset(preset) }
                                .padding(horizontal = 14.dp, vertical = 12.dp),
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun NodeHubSheet(
    node: MeshNode,
    self: MeshNode?,
    mission: MissionUiState,
    picked: Boolean,
    channelLabel: String,
    syncLabel: String,
    messages: List<ChatLine>,
    dm: String,
    onDm: (String) -> Unit,
    big: Boolean,
    onFollow: () -> Unit,
    onCenter: () -> Unit,
    onTrace: () -> Unit,
    onClearTrace: () -> Unit,
    onToRoute: () -> Unit,
    onMulti: () -> Unit,
    onRally: () -> Unit,
    onWrite: () -> Unit,
    onSend: () -> Unit,
    onClose: () -> Unit,
) {
    val title = if (node.longName.isNotBlank() && node.longName != node.shortName) {
        "${node.shortName} · ${node.longName}"
    } else {
        node.shortName
    }
    val following = mission.followActive && mission.followNum == node.num
    val tracing = mission.recordTrace && mission.followNum == node.num
    val meta = buildList {
        if (node.lastHeardMs > 0) {
            add(
                stringResource(
                    R.string.label_contact,
                    MissionLogic.formatAgeMs(System.currentTimeMillis() - node.lastHeardMs),
                ),
            )
        }
        node.battery?.let { add(stringResource(R.string.label_bat, it)) }
        node.snr?.let { add(stringResource(R.string.label_snr, "%.1f".format(it))) }
        if (node.lat != null && node.lon != null && self?.lat != null && self.lon != null) {
            add(MissionLogic.formatDistanceM(MissionLogic.haversineM(self.lat, self.lon, node.lat, node.lon)))
        } else if (node.lat == null || node.lon == null) {
            add(stringResource(R.string.label_no_gps))
        }
        if (!node.self) add(stringResource(R.string.label_sync, syncLabel))
        add(channelLabel.take(18))
    }.joinToString(" · ")
    SheetHeader(title, meta, onClose)
    HelpLine(stringResource(R.string.help_peer_sync))
    FlowActions(
        listOf(
            Triple(stringResource(R.string.mission_follow), following) { onFollow() },
            Triple(stringResource(R.string.action_center), false) { onCenter() },
            Triple(stringResource(R.string.mission_trace), tracing) { onTrace() },
            Triple(stringResource(R.string.action_delete), false) { onClearTrace() },
            Triple(stringResource(R.string.mission_to_path), false) { onToRoute() },
            Triple(stringResource(R.string.mission_multi), picked && mission.multiBreadcrumb) { onMulti() },
            Triple(stringResource(R.string.mission_rally), false) { onRally() },
            Triple(stringResource(R.string.action_write), false) { onWrite() },
        ),
        big = big,
        enabledFor = { true },
    )
    if (messages.isEmpty()) {
        HelpLine(stringResource(R.string.help_no_messages_node))
    } else {
        messages.takeLast(5).forEach { line ->
            Text(
                chatLabel(line),
                color = if (line.mine) Green else Paper,
                fontSize = 11.sp,
                maxLines = 1,
                fontFamily = FontFamily.Monospace,
            )
        }
    }
    if (!node.self) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            CompactField(dm, onDm, stringResource(R.string.nav_dm_hint), Modifier.weight(1f).padding(end = 4.dp))
            TinyButton(stringResource(R.string.nav_ok), Green, big = true, onClick = onSend)
        }
    }
}

@Composable
private fun PoseSheet(
    big: Boolean,
    onPoint: () -> Unit,
    onZone: () -> Unit,
    onRoute: () -> Unit,
    onMeasure: () -> Unit,
    onClose: () -> Unit,
) {
    SheetHeader(stringResource(R.string.sheet_pose), stringResource(R.string.help_pose_sheet), onClose)
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceEvenly) {
        TinyButton(stringResource(R.string.mode_point), Green, big = true, onClick = onPoint)
        TinyButton(stringResource(R.string.mode_zone), Green, big = true, onClick = onZone)
        TinyButton(stringResource(R.string.mode_path), Green, big = true, onClick = onRoute)
        TinyButton(stringResource(R.string.mode_measure), Amber, big = true, onClick = onMeasure)
    }
    HelpLine(stringResource(R.string.help_pose_rules))
}

@Composable
private fun MissionSheet(
    mission: MissionUiState,
    big: Boolean,
    onFollow: () -> Unit,
    onResume: () -> Unit,
    onTrace: () -> Unit,
    onClearTrace: () -> Unit,
    onToRoute: () -> Unit,
    onMulti: () -> Unit,
    onAlerts: () -> Unit,
    onRally: () -> Unit,
    onNight: () -> Unit,
    onTiles: () -> Unit,
    onReplay: () -> Unit,
    onScrub: (Float) -> Unit,
    onLock: () -> Unit,
    onClose: () -> Unit,
) {
    val resumeLabel = stringResource(R.string.mission_resume)
    SheetHeader(stringResource(R.string.sheet_mission), mission.banner, onClose)
    HelpLine(stringResource(R.string.help_mission_sheet))
    FlowActions(
        listOf(
            Triple(stringResource(R.string.mission_follow), mission.followActive) { onFollow() },
            Triple(resumeLabel, false) { onResume() },
            Triple(stringResource(R.string.mission_trace), mission.recordTrace) { onTrace() },
            Triple(stringResource(R.string.action_delete), false) { onClearTrace() },
            Triple(stringResource(R.string.mission_to_path), false) { onToRoute() },
            Triple(stringResource(R.string.mission_multi), mission.multiBreadcrumb) { onMulti() },
            Triple(stringResource(R.string.mission_alerts), mission.alertsOn) { onAlerts() },
            Triple(stringResource(R.string.mission_rally), false) { onRally() },
            Triple(stringResource(R.string.mission_night), mission.night) { onNight() },
            Triple(stringResource(R.string.mission_tiles), false) { onTiles() },
            Triple(stringResource(R.string.mission_replay), mission.replayOn) { onReplay() },
            Triple(stringResource(R.string.mission_lock), mission.lock) { onLock() },
        ),
        big = big,
        enabledFor = { label -> if (label == resumeLabel) mission.followPaused else true },
    )
    if (mission.replayOn) {
        HelpLine(stringResource(R.string.help_replay_scrub))
        Row(verticalAlignment = Alignment.CenterVertically) {
            listOf(0f, 0.25f, 0.5f, 0.75f, 1f).forEach { step ->
                TinyButton(
                    "${(step * 100).toInt()}%",
                    if (kotlin.math.abs(mission.replayRatio - step) < 0.01f) Green else Paper,
                    big = big,
                ) { onScrub(step) }
            }
        }
    }
}

@Composable
private fun MoreSheet(
    onCampaignNew: () -> Unit,
    onCampaignShare: () -> Unit,
    onCampaignDelete: () -> Unit,
    onObjects: () -> Unit,
    onLeave: () -> Unit,
    onNodesStatus: () -> Unit,
    onDisconnect: () -> Unit,
    cacheUsedLabel: String,
    cacheMaxMb: Int,
    prefetchLabel: String,
    prefetchRunning: Boolean,
    online: Boolean,
    onCacheMax: (Int) -> Unit,
    onCacheClear: () -> Unit,
    onPrefetch: () -> Unit,
    onCancelPrefetch: () -> Unit,
    onClose: () -> Unit,
) {
    Column(
        Modifier
            .fillMaxWidth()
            .padding(bottom = 8.dp),
        verticalArrangement = Arrangement.spacedBy(18.dp),
    ) {
        SheetHeader(stringResource(R.string.sheet_tools), "", onClose)
        ToolsBlock(stringResource(R.string.tools_section_campaign)) {
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                FieldButton(
                    stringResource(R.string.mission_objects),
                    Modifier.weight(1.3f),
                    onClick = onObjects,
                )
                FieldButton(
                    stringResource(R.string.action_campaign_new),
                    Modifier.weight(0.7f),
                    onClick = onCampaignNew,
                )
                FieldButton(
                    stringResource(R.string.action_share),
                    Modifier.weight(1.3f),
                    onClick = onCampaignShare,
                )
            }
        }
        ToolsBlock(stringResource(R.string.tools_section_radio)) {
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                FieldButton(stringResource(R.string.action_nodes), Modifier.weight(1f), onClick = onLeave)
                FieldButton(stringResource(R.string.action_status), Modifier.weight(1f), onClick = onNodesStatus)
            }
        }
        ToolsBlock(stringResource(R.string.tools_section_cache)) {
            CacheToolsBlock(
                usedLabel = cacheUsedLabel,
                maxMb = cacheMaxMb,
                prefetchLabel = prefetchLabel,
                prefetchRunning = prefetchRunning,
                online = online,
                onSetMax = onCacheMax,
                onPrefetch = onPrefetch,
                onCancelPrefetch = onCancelPrefetch,
            )
        }
        Column(
            Modifier
                .fillMaxWidth()
                .padding(top = 6.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Box(
                Modifier
                    .fillMaxWidth()
                    .height(1.dp)
                    .background(Color(0xFF5A3030)),
            )
            FieldButton(
                stringResource(R.string.dialog_campaign_delete_title),
                Modifier.fillMaxWidth(),
                danger = true,
                onClick = onCampaignDelete,
            )
            FieldButton(
                stringResource(R.string.action_cut_link),
                Modifier.fillMaxWidth(),
                danger = true,
                onClick = onDisconnect,
            )
            FieldButton(
                stringResource(R.string.action_clear_cache),
                Modifier.fillMaxWidth(),
                danger = true,
                onClick = onCacheClear,
            )
        }
        ToolsHelp(stringResource(R.string.help_campaign_tools))
        ToolsHelp(stringResource(R.string.help_version, BuildConfig.VERSION_NAME))
    }
}

@Composable
private fun ToolsBlock(title: String, content: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        ToolsSectionTitle(title)
        content()
    }
}

@Composable
private fun ChannelSheet(
    channels: List<RadioChannel>,
    selected: Int,
    onPick: (Int) -> Unit,
    onClose: () -> Unit,
) {
    SheetHeader(stringResource(R.string.sheet_channel), stringResource(R.string.help_channel_sheet), onClose)
    channels.forEach { item ->
        TinyButton(
            item.label,
            if (item.index == selected) Green else Amber,
            active = item.index == selected,
            big = true,
            onClick = { onPick(item.index) },
        )
    }
    if (channels.isEmpty()) {
        HelpLine(stringResource(R.string.help_no_channels))
    }
}

private val RedAlert = Color(0xFFFF5A5A)
private val FreshOkS = 60_000L
private val FreshWarnS = 300_000L

/** Liste canal : cartes visuelles (batterie, sync, fraîcheur). */
@Composable
private fun NodesStatusSheet(
    nodes: List<MeshNode>,
    self: MeshNode?,
    picked: Set<Int>,
    syncIgnore: Set<String>,
    peerSync: Map<String, String>,
    onMapPin: (Int) -> Unit,
    onToggleSyncExpect: (String) -> Unit,
    onDirectMessage: (Int) -> Unit,
    onOpen: (Int) -> Unit,
    onClose: () -> Unit,
) {
    val now = System.currentTimeMillis()
    SheetHeader(stringResource(R.string.sheet_nodes), stringResource(R.string.help_nodes_sheet), onClose)
    Row(
        Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            stringResource(R.string.nodes_title_count, nodes.size, nodes.size),
            color = Paper.copy(alpha = 0.85f),
            fontSize = 12.sp,
            fontFamily = FontFamily.Monospace,
            fontWeight = FontWeight.Bold,
        )
        Text(
            stringResource(R.string.node_freshness_header),
            color = Paper.copy(alpha = 0.45f),
            fontSize = 10.sp,
            fontFamily = FontFamily.Monospace,
            fontWeight = FontWeight.Bold,
        )
    }
    if (nodes.isEmpty()) {
        HelpLine(stringResource(R.string.help_no_nodes_channel))
        return
    }
    val badgeSync = stringResource(R.string.node_badge_sync)
    val badgeWait = stringResource(R.string.node_badge_sync_wait)
    val badgeUnknown = stringResource(R.string.node_badge_sync_unknown)
    val badgeLost = stringResource(R.string.node_badge_out_of_contact)
    val badgeIgnored = stringResource(R.string.node_badge_ignored)
    val roleLocal = stringResource(R.string.node_role_local)
    val rolePeer = stringResource(R.string.node_role_peer)
    val syncOkLabel = stringResource(R.string.peer_channel_sync_ok)
    val syncWaitLabel = stringResource(R.string.peer_channel_sync_wait)
    LazyColumn(
        Modifier
            .fillMaxWidth()
            .heightIn(max = 360.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        items(nodes, key = { it.num }) { node ->
            val onMap = node.self || node.num in picked
            val expected = node.self || node.nodeId !in syncIgnore
            val ignored = !node.self && node.nodeId in syncIgnore
            val ageMs = if (node.lastHeardMs > 0) (now - node.lastHeardMs).coerceAtLeast(0) else null
            val fresh = formatNodeFreshness(ageMs)
            val freshColor = when {
                ageMs == null -> Paper.copy(alpha = 0.45f)
                ageMs < FreshOkS -> Green
                ageMs < FreshWarnS -> Amber
                else -> RedAlert
            }
            val syncLabel = peerSync[node.nodeId]
            // Vert = sync ; orange = en cours ; neutre sans point = hors sync (pas de « ? »).
            val (badge, _, _) = when {
                node.self -> Triple("—", Paper.copy(alpha = 0.45f), Color(0xFF2A3230))
                ignored -> Triple(badgeIgnored, Paper.copy(alpha = 0.55f), Color(0xFF2A3230))
                ageMs == null || ageMs >= FreshWarnS ->
                    Triple(badgeLost, RedAlert, Color(0xFF5A1818))
                syncLabel == syncOkLabel -> Triple(badgeSync, Green, Color(0xFF145C32))
                syncLabel == syncWaitLabel -> Triple(badgeWait, Amber, Color(0xFF5A3A10))
                else -> Triple(badgeUnknown, Paper.copy(alpha = 0.45f), Color(0xFF2A3230))
            }
            val syncDot: Color? = when {
                node.self || ignored -> null
                ageMs == null || ageMs >= FreshWarnS -> null
                syncLabel == syncOkLabel -> Green
                syncLabel == syncWaitLabel -> Amber
                else -> null
            }
            val role = when {
                node.self -> {
                    val long = node.longName.ifBlank { node.shortName }
                    if (long.isBlank()) roleLocal else "$long · $roleLocal"
                }
                else -> node.longName.ifBlank { rolePeer }
            }
            val dist = nodeDistanceLabel(self, node)
            val batTone = when {
                node.battery == null -> Paper.copy(alpha = 0.45f)
                node.battery >= 70 || node.battery > 100 -> Green
                node.battery >= 30 -> Amber
                else -> RedAlert
            }
            Column(
                Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(if (onMap) Color(0xFF145C32) else Color(0xFF1A221C))
                    .border(1.dp, Color(0xFF2A3830), RoundedCornerShape(8.dp))
                    .clickable { onOpen(node.num) }
                    .padding(horizontal = 10.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(3.dp),
            ) {
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        node.shortName.ifBlank { "?" },
                        color = Paper,
                        fontSize = 14.sp,
                        fontFamily = FontFamily.Monospace,
                        fontWeight = FontWeight.Bold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f),
                    )
                    NodeBatteryGauge(
                        percent = node.battery,
                        voltage = node.voltage,
                        color = batTone,
                    )
                }
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        role,
                        color = Paper.copy(alpha = 0.55f),
                        fontSize = 11.sp,
                        fontFamily = FontFamily.Monospace,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f),
                    )
                    Text(
                        fresh,
                        color = freshColor,
                        fontSize = 11.sp,
                        fontFamily = FontFamily.Monospace,
                        fontWeight = FontWeight.Bold,
                    )
                }
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    NodeMapToggle(
                        active = onMap || node.self,
                        enabled = true,
                        onClick = { onMapPin(node.num) },
                    )
                    if (!node.self) {
                        NodeSyncToggle(
                            active = expected,
                            caption = when (badge) {
                                badgeLost -> stringResource(R.string.node_badge_out_of_contact_short)
                                badgeIgnored -> stringResource(R.string.node_badge_ignored_short)
                                badgeSync -> stringResource(R.string.node_badge_sync)
                                else -> "" // en cours / hors sync : le point suffit
                            },
                            color = MapOn,
                            background = Color(0xFF1A3A52),
                            statusDot = syncDot,
                            onClick = { onToggleSyncExpect(node.nodeId) },
                        )
                        NodeMsgButton(
                            onClick = { onDirectMessage(node.num) },
                        )
                    }
                    val meta = buildString {
                        if (dist != "—") append(dist)
                        node.snr?.let {
                            if (isNotEmpty()) append(" · ")
                            append(stringResource(R.string.label_snr_compact, "%.1f".format(java.util.Locale.US, it)))
                        }
                    }
                    if (meta.isNotEmpty()) {
                        Text(
                            meta,
                            color = Paper.copy(alpha = 0.45f),
                            fontSize = 10.sp,
                            fontFamily = FontFamily.Monospace,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f),
                        )
                    }
                }
            }
        }
    }
}

private fun formatNodeFreshness(ageMs: Long?): String {
    if (ageMs == null) return "—"
    val age = (ageMs / 1000).coerceAtLeast(0)
    return when {
        age < 60 -> "${age}s"
        age < 3600 -> {
            val minutes = age / 60
            val seconds = age % 60
            if (seconds > 0) "$minutes min ${seconds.toString().padStart(2, '0')}" else "$minutes min"
        }
        else -> {
            val hours = age / 3600
            val minutes = (age % 3600) / 60
            if (minutes > 0) "$hours h ${minutes.toString().padStart(2, '0')}" else "$hours h"
        }
    }
}

private val MapOn = Color(0xFF5DADE2)
private val MapIcon = Color(0xFF1A5276)
private val MapOff = Color(0xFF3A4540)

@Composable
private fun NodeMapToggle(
    active: Boolean,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    val bg = if (active) MapOn else MapOff
    val fg = if (active) MapIcon else Paper.copy(alpha = 0.45f)
    Box(
        Modifier
            .size(34.dp)
            .clip(RoundedCornerShape(8.dp))
            .background(bg)
            .clickable(enabled = enabled, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        androidx.compose.foundation.Canvas(Modifier.size(18.dp)) {
            val cx = size.width / 2f
            val path = Path().apply {
                moveTo(cx, size.height * 0.92f)
                cubicTo(
                    cx - size.width * 0.42f, size.height * 0.55f,
                    cx - size.width * 0.42f, size.height * 0.12f,
                    cx, size.height * 0.12f,
                )
                cubicTo(
                    cx + size.width * 0.42f, size.height * 0.12f,
                    cx + size.width * 0.42f, size.height * 0.55f,
                    cx, size.height * 0.92f,
                )
                close()
            }
            drawPath(path, color = fg)
            drawCircle(
                color = if (active) Color(0xFFEAF6FF) else Color(0xFF1A221C),
                radius = size.minDimension * 0.14f,
                center = Offset(cx, size.height * 0.38f),
            )
        }
    }
}

@Composable
private fun NodeMsgButton(onClick: () -> Unit) {
    val bg = Color(0xFF3A2A12)
    val fg = Amber
    Box(
        Modifier
            .size(34.dp)
            .clip(RoundedCornerShape(8.dp))
            .background(bg)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        androidx.compose.foundation.Canvas(Modifier.size(18.dp)) {
            val bubble = androidx.compose.ui.geometry.Rect(
                Offset(2.dp.toPx(), 3.dp.toPx()),
                Size(14.dp.toPx(), 9.dp.toPx()),
            )
            drawRoundRect(
                color = fg,
                topLeft = Offset(bubble.left, bubble.top),
                size = Size(bubble.width, bubble.height),
                cornerRadius = androidx.compose.ui.geometry.CornerRadius(2.dp.toPx()),
            )
            val tip = Path().apply {
                moveTo(bubble.left + 3.dp.toPx(), bubble.bottom)
                lineTo(bubble.left + 7.dp.toPx(), bubble.bottom)
                lineTo(bubble.left + 2.dp.toPx(), bubble.bottom + 4.dp.toPx())
                close()
            }
            drawPath(tip, color = fg)
            val stroke = Stroke(width = 1.4.dp.toPx(), cap = StrokeCap.Round)
            val y1 = bubble.top + 3.dp.toPx()
            drawLine(bg, Offset(bubble.left + 3.dp.toPx(), y1), Offset(bubble.right - 3.dp.toPx(), y1), stroke.width)
            drawLine(bg, Offset(bubble.left + 3.dp.toPx(), y1 + 2.5.dp.toPx()), Offset(bubble.right - 5.dp.toPx(), y1 + 2.5.dp.toPx()), stroke.width)
        }
    }
}

@Composable
private fun NodeSyncToggle(
    active: Boolean,
    caption: String,
    color: Color,
    background: Color,
    statusDot: Color? = null,
    onClick: () -> Unit,
) {
    val fg = if (active) color else Paper.copy(alpha = 0.45f)
    val bg = if (active) background else Color(0xFF2A3230)
    Column(
        Modifier
            .size(width = 42.dp, height = 38.dp)
            .clip(RoundedCornerShape(8.dp))
            .background(bg)
            .clickable(onClick = onClick)
            .padding(top = 3.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(0.dp),
    ) {
        Box(Modifier.size(18.dp, 14.dp)) {
            androidx.compose.foundation.Canvas(Modifier.fillMaxSize()) {
                val stroke = Stroke(width = 2.2.dp.toPx(), cap = StrokeCap.Round)
                drawArc(
                    color = fg,
                    startAngle = -40f,
                    sweepAngle = -260f,
                    useCenter = false,
                    topLeft = Offset(2.dp.toPx(), 1.dp.toPx()),
                    size = Size(size.width - 4.dp.toPx(), size.height - 2.dp.toPx()),
                    style = stroke,
                )
                val tip = Path().apply {
                    moveTo(size.width * 0.78f, size.height * 0.15f)
                    lineTo(size.width * 0.98f, size.height * 0.42f)
                    lineTo(size.width * 0.55f, size.height * 0.42f)
                    close()
                }
                drawPath(tip, color = fg)
                // Point : vert = sync, orange = en cours, absent = hors sync.
                if (active && statusDot != null) {
                    drawCircle(
                        color = statusDot,
                        radius = 2.8.dp.toPx(),
                        center = Offset(size.width - 1.dp.toPx(), 2.dp.toPx()),
                    )
                }
            }
        }
        if (caption.isNotEmpty()) {
            Text(
                caption,
                color = fg,
                fontSize = 7.sp,
                fontFamily = FontFamily.Monospace,
                fontWeight = FontWeight.Bold,
                maxLines = 1,
            )
        }
    }
}

@Composable
private fun NodeBatteryGauge(
    percent: Int?,
    voltage: Float?,
    color: Color,
) {
    val usbPowered = percent != null && percent > 100
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        androidx.compose.foundation.Canvas(Modifier.size(22.dp, 12.dp)) {
            val stroke = androidx.compose.ui.graphics.drawscope.Stroke(
                width = 1.4.dp.toPx(),
                cap = androidx.compose.ui.graphics.StrokeCap.Round,
            )
            if (usbPowered) {
                // Prise USB : nœud alimenté sur USB, sans batterie (pct > 100).
                val iconColor = color
                drawLine(iconColor, Offset(8.dp.toPx(), 0f), Offset(8.dp.toPx(), 4.dp.toPx()), strokeWidth = 1.4.dp.toPx(), cap = StrokeCap.Round)
                drawLine(iconColor, Offset(14.dp.toPx(), 0f), Offset(14.dp.toPx(), 4.dp.toPx()), strokeWidth = 1.4.dp.toPx(), cap = StrokeCap.Round)
                drawRoundRect(
                    color = iconColor,
                    topLeft = Offset(5.dp.toPx(), 4.dp.toPx()),
                    size = Size(12.dp.toPx(), 6.dp.toPx()),
                    cornerRadius = androidx.compose.ui.geometry.CornerRadius(2.dp.toPx()),
                    style = stroke,
                )
                drawLine(iconColor, Offset(11.dp.toPx(), 10.dp.toPx()), Offset(11.dp.toPx(), 12.dp.toPx()), strokeWidth = 1.4.dp.toPx(), cap = StrokeCap.Round)
            } else {
                drawRoundRect(
                    color = Paper,
                    topLeft = androidx.compose.ui.geometry.Offset(0f, 1.dp.toPx()),
                    size = androidx.compose.ui.geometry.Size(18.dp.toPx(), 10.dp.toPx()),
                    cornerRadius = androidx.compose.ui.geometry.CornerRadius(2.dp.toPx()),
                    style = stroke,
                )
                drawRoundRect(
                    color = Paper,
                    topLeft = androidx.compose.ui.geometry.Offset(18.dp.toPx(), 3.5.dp.toPx()),
                    size = androidx.compose.ui.geometry.Size(3.dp.toPx(), 5.dp.toPx()),
                    cornerRadius = androidx.compose.ui.geometry.CornerRadius(1.dp.toPx()),
                )
                if (percent != null) {
                    val level = percent.coerceIn(0, 100) / 100f
                    val innerW = (14.dp.toPx() * level).coerceAtLeast(0f)
                    drawRoundRect(
                        color = color,
                        topLeft = androidx.compose.ui.geometry.Offset(2.dp.toPx(), 3.dp.toPx()),
                        size = androidx.compose.ui.geometry.Size(innerW, 6.dp.toPx()),
                        cornerRadius = androidx.compose.ui.geometry.CornerRadius(1.dp.toPx()),
                    )
                }
            }
        }
        val label = buildString {
            append(
                when {
                    percent == null -> "—%"
                    usbPowered -> stringResource(R.string.battery_usb)
                    else -> "$percent%"
                }
            )
            if (voltage != null && voltage > 0f) {
                append(" ")
                append(String.format(java.util.Locale.US, "%.2fV", voltage))
            }
        }
        Text(
            label,
            color = color,
            fontSize = 10.sp,
            fontFamily = FontFamily.Monospace,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
        )
    }
}

private fun nodeDistanceLabel(self: MeshNode?, node: MeshNode): String {
    if (node.self) return "—"
    val sLat = self?.lat
    val sLon = self?.lon
    val nLat = node.lat
    val nLon = node.lon
    if (sLat == null || sLon == null || nLat == null || nLon == null) return "—"
    return MissionLogic.formatDistanceM(MissionLogic.haversineM(sLat, sLon, nLat, nLon))
}

private fun channelGlance(index: Int, label: String, maxName: Int? = null): String {
    val name = label.substringAfter('·', "").trim().ifBlank {
        label.substringAfter(' ', label).trim()
    }
    val cleaned = name
        .removePrefix(I18n.t(R.string.channel_word))
        .trim()
        .ifBlank { I18n.t(R.string.channel_glance_fallback) }
    val shown = if (maxName != null) cleaned.take(maxName) else cleaned
    return "$index · $shown"
}

private fun shortChannelGlance(index: Int, label: String): String = channelGlance(index, label, maxName = 10)

@Composable
private fun ChannelGlance(label: String, onClick: () -> Unit) {
    Text(
        label,
        color = Amber,
        fontSize = 10.sp,
        maxLines = 1,
        overflow = TextOverflow.Ellipsis,
        fontFamily = FontFamily.Monospace,
        modifier = Modifier
            .clip(RoundedCornerShape(4.dp))
            .background(Color(0xFF24302A))
            .border(1.dp, Amber, RoundedCornerShape(4.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 6.dp, vertical = 2.dp),
    )
}

@Composable
private fun SheetHeader(title: String, subtitle: String, onClose: () -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(title, color = Amber, fontSize = 14.sp, fontFamily = FontFamily.Monospace)
            if (subtitle.isNotBlank()) {
                Text(subtitle, color = Paper, fontSize = 11.sp, maxLines = 2, fontFamily = FontFamily.Monospace)
            }
        }
        TinyButton(stringResource(R.string.action_close), Paper, big = true, onClick = onClose)
    }
}

@Composable
private fun HelpLine(text: String) {
    Text(text, color = Paper.copy(alpha = 0.75f), fontSize = 11.sp, fontFamily = FontFamily.Monospace)
}

@Composable
private fun FlowActions(
    actions: List<Triple<String, Boolean, () -> Unit>>,
    big: Boolean,
    enabledFor: (String) -> Boolean,
) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        actions.chunked(3).forEach { row ->
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                row.forEach { (label, active, onClick) ->
                    TinyButton(
                        label,
                        if (active) Green else Amber,
                        enabled = enabledFor(label),
                        active = active,
                        big = big,
                        onClick = onClick,
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ObjectsDialog(model: TacticalViewModel, onClose: () -> Unit, onWipe: () -> Unit) {
    val objects by model.radio.objects.collectAsState()
    val filter by model.objectFilter.collectAsState()
    val campaign by model.radio.activeCampaign.collectAsState()
    val progress by model.radio.fetchLine.collectAsState()
    val campaignLabel = I18n.campaignLabel(campaign.name)
    val live = objects.filterNot { it.deleted }
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text(stringResource(R.string.dialog_objects_title)) },
        text = {
            Column(Modifier.fillMaxWidth()) {
                Text(
                    progress.ifBlank { stringResource(R.string.fetch_none) },
                    fontSize = 12.sp,
                    fontFamily = FontFamily.Monospace,
                )
                FlowRow(
                    Modifier.padding(top = 4.dp),
                    horizontalArrangement = Arrangement.spacedBy(3.dp),
                    verticalArrangement = Arrangement.spacedBy(2.dp),
                ) {
                    listOf("waypoint", "polygon", "route").forEach { kind ->
                        val on = kind !in filter.hiddenKinds
                        Text(
                            kindWord(kind),
                            color = if (on) Green else Paper.copy(alpha = 0.45f),
                            fontSize = 11.sp,
                            fontFamily = FontFamily.Monospace,
                            modifier = Modifier
                                .clip(RoundedCornerShape(4.dp))
                                .background(if (on) Color(0x332E6B45) else Color(0x3324302A))
                                .border(1.dp, if (on) Green else Color(0xFF4D6356), RoundedCornerShape(4.dp))
                                .clickable { model.toggleKindOnMap(kind) }
                                .padding(horizontal = 6.dp, vertical = 3.dp),
                        )
                    }
                    TextButton(
                        onClick = model::showAllObjectsOnMap,
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp),
                    ) {
                        Text(stringResource(R.string.objects_show_all), fontSize = 11.sp)
                    }
                }
                Row(
                    Modifier.fillMaxWidth().padding(top = 4.dp),
                    horizontalArrangement = Arrangement.spacedBy(2.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(stringResource(R.string.objects_col_show), Modifier.width(36.dp), fontSize = 9.sp, color = Paper.copy(alpha = 0.7f))
                    Text(stringResource(R.string.objects_col_name), Modifier.weight(1.2f), fontSize = 9.sp, color = Paper.copy(alpha = 0.7f))
                    Text(stringResource(R.string.objects_col_type), Modifier.weight(0.7f), fontSize = 9.sp, color = Paper.copy(alpha = 0.7f))
                    Text(stringResource(R.string.objects_col_position), Modifier.weight(1.1f), fontSize = 9.sp, color = Paper.copy(alpha = 0.7f))
                }
                if (live.isEmpty()) {
                    Text(
                        stringResource(R.string.objects_empty),
                        Modifier.padding(top = 8.dp),
                        fontSize = 12.sp,
                        color = Paper.copy(alpha = 0.6f),
                    )
                } else {
                    LazyColumn(
                        Modifier.height(260.dp).padding(top = 2.dp),
                        verticalArrangement = Arrangement.spacedBy(0.dp),
                    ) {
                        items(live, key = { "${it.kind}:${it.objectId}" }) { item ->
                            val visible = filter.isVisible(item)
                            Row(
                                Modifier
                                    .fillMaxWidth()
                                    .heightIn(min = 36.dp)
                                    .clickable { model.openObjectDetail(item.kind, item.objectId) },
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(2.dp),
                            ) {
                                Checkbox(
                                    checked = visible,
                                    onCheckedChange = { model.toggleObjectOnMap(item.kind, item.objectId) },
                                    modifier = Modifier.size(36.dp),
                                )
                                Column(Modifier.weight(1.2f)) {
                                    Text(
                                        tacticalShortLabel(item, ::kindWord),
                                        fontSize = 11.sp,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                        lineHeight = 12.sp,
                                    )
                                    Text(
                                        campaignLabel,
                                        fontSize = 8.sp,
                                        color = Paper.copy(alpha = 0.5f),
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                        lineHeight = 9.sp,
                                    )
                                }
                                Text(
                                    kindWord(item.kind),
                                    Modifier.weight(0.7f),
                                    fontSize = 10.sp,
                                    maxLines = 1,
                                    lineHeight = 11.sp,
                                )
                                Text(
                                    tacticalPositionSummary(item),
                                    Modifier.weight(1.1f),
                                    fontSize = 10.sp,
                                    fontFamily = FontFamily.Monospace,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    lineHeight = 11.sp,
                                )
                            }
                        }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = { model.radio.recover() }) { Text(stringResource(R.string.action_recover)) }
        },
        dismissButton = {
            Row {
                TextButton(onClick = onWipe) { Text(stringResource(R.string.action_wipe_all)) }
                TextButton(onClick = onClose) { Text(stringResource(R.string.action_close)) }
            }
        },
    )
}

@Composable
private fun ObjectDetailDialog(
    item: TacticalObject,
    campaignName: String,
    onClose: () -> Unit,
    onHideOnMap: () -> Unit,
    onEdit: () -> Unit,
) {
    val word = kindWord(item.kind)
    val dist = if (item.kind == "route") MissionLogic.pathDistanceLabel(item.points) else ""
    val canEdit = !item.deleted
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text(stringResource(R.string.dialog_object_detail_title)) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("$word ${item.objectId}", fontSize = 14.sp, fontFamily = FontFamily.Monospace, color = Green)
                Text(
                    tacticalShortLabel(item, ::kindWord),
                    fontSize = 13.sp,
                    maxLines = 3,
                )
                Text(
                    "${stringResource(R.string.objects_col_campaign)} · $campaignName",
                    fontSize = 12.sp,
                    color = Paper.copy(alpha = 0.75f),
                )
                Text(
                    "${stringResource(R.string.objects_col_position)} · ${tacticalPositionSummary(item)}",
                    fontSize = 12.sp,
                    fontFamily = FontFamily.Monospace,
                )
                if (dist.isNotBlank()) {
                    Text(dist, fontSize = 12.sp, fontFamily = FontFamily.Monospace)
                }
                val author = item.author.ifBlank { item.sourceId }.ifBlank { "—" }
                Text(author, fontSize = 11.sp, color = Paper.copy(alpha = 0.6f))
                if (item.note.isNotBlank()) {
                    Text(item.note, fontSize = 12.sp)
                }
                if (item.sync.isNotBlank()) {
                    Text(
                        I18n.syncLabel(item.sync),
                        fontSize = 12.sp,
                        color = Paper.copy(alpha = 0.85f),
                    )
                }
            }
        },
        confirmButton = {
            Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                if (canEdit) {
                    TextButton(onClick = onEdit) {
                        Text(stringResource(R.string.action_edit), color = Green)
                    }
                }
                TextButton(onClick = onClose) { Text(stringResource(R.string.action_close)) }
            }
        },
        dismissButton = {
            TextButton(onClick = onHideOnMap) { Text(stringResource(R.string.objects_hide_on_map)) }
        },
    )
}

@Composable
private fun TinyButton(
    label: String,
    color: Color,
    enabled: Boolean = true,
    active: Boolean = false,
    big: Boolean = false,
    thumb: Boolean = false,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val minTouch = if (thumb || big) 48.dp else 36.dp
    Text(
        label,
        color = if (enabled) color else color.copy(alpha = 0.35f),
        fontSize = when {
            thumb -> 12.sp
            big -> 13.sp
            else -> 11.sp
        },
        maxLines = 1,
        fontFamily = FontFamily.Monospace,
        modifier = modifier
            .padding(horizontal = 1.dp, vertical = 1.dp)
            .sizeIn(minWidth = minTouch, minHeight = minTouch)
            .clip(RoundedCornerShape(6.dp))
            .background(if (active) Color(0xFF1F7A45) else Color(0xFF24302A))
            .border(1.dp, if (active) Green else Color(0xFF4D6356), RoundedCornerShape(6.dp))
            .clickable(enabled = enabled, onClick = onClick)
            .padding(
                horizontal = if (thumb || big) 8.dp else 6.dp,
                vertical = if (thumb || big) 8.dp else 2.dp,
            ),
    )
}

@Composable
private fun CompactField(
    value: String,
    onValue: (String) -> Unit,
    placeholder: String,
    modifier: Modifier,
) {
    BasicTextField(
        value = value,
        onValueChange = onValue,
        singleLine = true,
        textStyle = TextStyle(color = Paper, fontSize = 13.sp, fontFamily = FontFamily.Monospace),
        modifier = modifier
            .heightIn(min = 48.dp)
            .border(1.dp, Color(0xFF4D6356), RoundedCornerShape(6.dp))
            .padding(horizontal = 8.dp, vertical = 10.dp),
        decorationBox = { inner ->
            Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterStart) {
                if (value.isEmpty()) Text(placeholder, color = Paper.copy(alpha = 0.45f), fontSize = 12.sp)
                inner()
            }
        },
    )
}

@Composable
private fun PromptDialog(
    prompt: ObjectPrompt,
    onDismiss: () -> Unit,
    onConfirm: (Int, Int, String) -> Unit,
) {
    var idText by remember(prompt) { mutableStateOf(prompt.suggestedId.toString()) }
    var icon by remember(prompt) { mutableStateOf(prompt.icon) }
    var note by remember(prompt) { mutableStateOf(prompt.note) }
    val title = buildString {
        if (prompt.editing) {
            append(stringResource(R.string.action_edit))
            append(' ')
        }
        append(kindWord(prompt.kind))
        append(' ')
        append(prompt.suggestedId)
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Color(0xFF1C2218),
        title = {
            Text(title, color = Green, fontFamily = FontFamily.Monospace)
        },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = idText,
                    onValueChange = {
                        if (!prompt.lockId) idText = it.filter(Char::isDigit).take(5)
                    },
                    label = { Text(stringResource(R.string.field_id)) },
                    singleLine = true,
                    enabled = !prompt.lockId,
                    readOnly = prompt.lockId,
                )
                OutlinedTextField(
                    value = note,
                    onValueChange = { note = it.take(80) },
                    label = { Text(stringResource(R.string.field_comment)) },
                    singleLine = true,
                )
                if (prompt.kind == "waypoint") {
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        listOf(0, 1, 2, 3).forEach { choice ->
                            TextButton(onClick = { icon = choice }) {
                                Text(
                                    stringResource(iconLabelRes(choice)),
                                    color = if (icon == choice) Green else Paper,
                                    fontSize = 11.sp,
                                )
                            }
                        }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = {
                val id = idText.toIntOrNull()
                if (id != null && id in 0..65535) onConfirm(id, icon, note)
            }) {
                Text(
                    stringResource(if (prompt.editing) R.string.action_save else R.string.action_emit),
                    color = Green,
                )
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text(stringResource(R.string.action_cancel), color = Paper) }
        },
    )
}

@androidx.annotation.StringRes
private fun iconLabelRes(icon: Int): Int = tacticalIconLabel(icon)

