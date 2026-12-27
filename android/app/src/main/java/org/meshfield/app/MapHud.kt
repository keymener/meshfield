// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.sizeIn
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.wrapContentWidth
import androidx.compose.ui.graphics.Path
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.material3.DropdownMenu
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.annotation.StringRes
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay

private val HudInk = Color(0xE612160F)
private val HudPaper = Color(0xFFE7E1D1)
private val HudMuted = Color(0xFF9AA89C)
private val HudAmber = Color(0xFFF0A202)
private val HudGold = Color(0xFFE0B84A)
private val HudOrange = Color(0xFFE07A3A)
private val HudGreen = Color(0xFF3DDC6E)
private val HudCyan = Color(0xFF6EB6FF)
private val HudGlass = Color(0xE61C2218)

/** Portrait / largeur confortable vs paysage ultra-compact (carte dominante). */
enum class HudChipMode { Full, Compact }

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TopStatusChip(
    shortName: String,
    nodeId: String,
    connected: Boolean,
    connecting: Boolean = false,
    batteryText: String,
    channelText: String,
    campaignText: String,
    hardwareText: String,
    cacheText: String,
    meshAlignText: String,
    gpsLevel: GpsFixLevel,
    gpsSource: PositionSource,
    gpsLat: String,
    gpsLon: String,
    gpsAlt: String,
    gpsSats: String,
    gpsFix: String,
    gpsSpeed: String,
    onChannel: () -> Unit,
    onCampaign: () -> Unit,
    mode: HudChipMode = HudChipMode.Full,
    modifier: Modifier = Modifier,
) {
    if (mode == HudChipMode.Compact) {
        CompactStatusChip(
            shortName = shortName,
            connected = connected,
            connecting = connecting,
            nodeId = nodeId,
            hardwareText = hardwareText,
            batteryText = batteryText,
            channelText = channelText,
            campaignText = campaignText,
            cacheText = cacheText,
            meshAlignText = meshAlignText,
            gpsLevel = gpsLevel,
            gpsSource = gpsSource,
            gpsLat = gpsLat,
            gpsLon = gpsLon,
            gpsAlt = gpsAlt,
            gpsSats = gpsSats,
            gpsFix = gpsFix,
            gpsSpeed = gpsSpeed,
            onChannel = onChannel,
            onCampaign = onCampaign,
            modifier = modifier.fillMaxWidth(),
        )
        return
    }
    // Portrait : un seul FlowRow (identité + pastilles) pour éviter l’empilement vertical.
    FlowRow(
        modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(0.dp))
            .background(HudInk)
            .border(1.dp, Color(0xFF2A3830))
            .padding(horizontal = 6.dp, vertical = 2.dp),
        horizontalArrangement = Arrangement.spacedBy(4.dp),
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            Text(
                shortName.ifBlank { "—" },
                color = HudGreen,
                fontSize = 14.sp,
                fontFamily = FontFamily.Monospace,
                maxLines = 1,
            )
            ConnectionBadge(connected = connected, connecting = connecting)
        }
        NodeIdHardwareBadge(
            nodeId = nodeId,
            hardware = hardwareText,
        )
        GpsSatellitePill(
            level = gpsLevel,
            source = gpsSource,
            lat = gpsLat,
            lon = gpsLon,
            alt = gpsAlt,
            sats = gpsSats,
            fix = gpsFix,
            speed = gpsSpeed,
            compact = true,
        )
        ChipPill(
            kind = ChipIcon.Battery,
            text = batteryText,
            fg = HudGreen,
            edge = Color(0xFF2E6B45),
            bg = Color(0x332E6B45),
            compact = true,
            shrink = true,
        )
        ChipPill(
            kind = ChipIcon.Channel,
            text = channelText,
            fg = HudGold,
            edge = Color(0xFF8A7020),
            bg = Color(0x338A7020),
            dropdown = true,
            compact = true,
            shrink = true,
            wrap = false,
            onClick = onChannel,
        )
        ChipPill(
            kind = ChipIcon.Campaign,
            text = campaignText,
            fg = HudOrange,
            edge = Color(0xFF8A4A22),
            bg = Color(0x338A4A22),
            dropdown = true,
            compact = true,
            shrink = true,
            wrap = false,
            onClick = onCampaign,
        )
        MeshAlignPill(meshAlignText, compact = true)
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(3.dp),
        ) {
            ChipGlyph(ChipIcon.Cache, HudMuted)
            Text(
                cacheText,
                color = HudMuted,
                fontSize = 10.sp,
                fontFamily = FontFamily.Monospace,
                maxLines = 1,
            )
        }
    }
}

@Composable
private fun MeshAlignPill(text: String, compact: Boolean) {
    val ok = text.startsWith("●")
    val waiting = text.startsWith("◐") || text.contains("?")
    val syncing = text.startsWith("◐")
    val fg = when {
        ok -> HudGreen
        waiting -> HudAmber
        else -> HudMuted
    }
    val edge = when {
        ok -> Color(0xFF2E6B45)
        waiting -> Color(0xFF8A7020)
        else -> Color(0xFF3A4A40)
    }
    val bg = when {
        ok -> Color(0x332E6B45)
        waiting -> Color(0x338A7020)
        else -> Color(0x333A4A40)
    }
    // Sync in progress (◐): the whole pill pulses; aligned (●) stays steady green.
    val pillAlpha = pulseAlpha(syncing, minAlpha = 0.55f, periodMs = 1100)
    Box(Modifier.graphicsLayer { alpha = pillAlpha }) {
        ChipPill(
            kind = ChipIcon.Mesh,
            text = text,
            fg = fg,
            edge = edge,
            bg = bg,
            compact = compact,
            shrink = true,
            wrap = false,
        )
    }
}

@Composable
private fun NodeIdHardwareBadge(
    nodeId: String,
    hardware: String,
) {
    val id = nodeId.trim().ifBlank { "—" }
    val brand = hardware.trim().takeIf { it.isNotEmpty() && it != "—" }
    val label = if (brand != null) {
        stringResource(R.string.hud_node_id_hardware, id, brand)
    } else {
        id
    }
    Text(
        label,
        color = HudPaper,
        fontSize = 10.sp,
        fontFamily = FontFamily.Monospace,
        maxLines = 1,
        overflow = TextOverflow.Ellipsis,
        modifier = Modifier
            .clip(RoundedCornerShape(6.dp))
            .background(Color(0xFF1A221C))
            .border(1.dp, Color(0xFF2A3830), RoundedCornerShape(6.dp))
            .padding(horizontal = 6.dp, vertical = 2.dp),
    )
}

@Composable
private fun CompactStatusChip(
    shortName: String,
    connected: Boolean,
    connecting: Boolean = false,
    nodeId: String,
    hardwareText: String,
    batteryText: String,
    channelText: String,
    campaignText: String,
    cacheText: String,
    meshAlignText: String,
    gpsLevel: GpsFixLevel,
    gpsSource: PositionSource,
    gpsLat: String,
    gpsLon: String,
    gpsAlt: String,
    gpsSats: String,
    gpsFix: String,
    gpsSpeed: String,
    onChannel: () -> Unit,
    onCampaign: () -> Unit,
    modifier: Modifier = Modifier,
) {
    // Paysage : une rangée horizontale (pas d’empilement portrait).
    Row(
        modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(0.dp))
            .background(HudInk)
            .border(1.dp, Color(0xFF2A3830))
            .padding(horizontal = 5.dp, vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(3.dp),
    ) {
        Text(
            shortName.ifBlank { "—" },
            color = HudGreen,
            fontSize = 12.sp,
            fontFamily = FontFamily.Monospace,
            maxLines = 1,
        )
        ConnectionBadge(connected = connected, connecting = connecting)
        NodeIdHardwareBadge(
            nodeId = nodeId,
            hardware = hardwareText,
        )
        GpsSatellitePill(
            level = gpsLevel,
            source = gpsSource,
            lat = gpsLat,
            lon = gpsLon,
            alt = gpsAlt,
            sats = gpsSats,
            fix = gpsFix,
            speed = gpsSpeed,
            compact = true,
        )
        ChipPill(
            kind = ChipIcon.Battery,
            text = batteryText,
            fg = HudGreen,
            edge = Color(0xFF2E6B45),
            bg = Color(0x332E6B45),
            compact = true,
            shrink = true,
        )
        ChipPill(
            kind = ChipIcon.Channel,
            text = channelText,
            fg = HudGold,
            edge = Color(0xFF8A7020),
            bg = Color(0x338A7020),
            dropdown = true,
            compact = true,
            shrink = true,
            onClick = onChannel,
        )
        ChipPill(
            kind = ChipIcon.Campaign,
            text = campaignText,
            fg = HudOrange,
            edge = Color(0xFF8A4A22),
            bg = Color(0x338A4A22),
            dropdown = true,
            compact = true,
            shrink = true,
            onClick = onCampaign,
        )
        MeshAlignPill(meshAlignText, compact = true)
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(3.dp),
        ) {
            ChipGlyph(ChipIcon.Cache, HudMuted)
            Text(
                cacheText,
                color = HudMuted,
                fontSize = 10.sp,
                fontFamily = FontFamily.Monospace,
                maxLines = 1,
            )
        }
    }
}

@Composable
private fun GpsSatellitePill(
    level: GpsFixLevel,
    source: PositionSource,
    lat: String,
    lon: String,
    alt: String,
    sats: String,
    fix: String,
    speed: String,
    compact: Boolean = false,
) {
    var open by remember { mutableStateOf(false) }
    val tint = gpsSourceTint(source, level)
    val detailDesc = stringResource(R.string.a11y_gps_detail)
    val shortLabel = when (source) {
        PositionSource.Node -> stringResource(R.string.hud_gps_source_node)
        PositionSource.Phone -> stringResource(R.string.hud_gps_source_phone)
        PositionSource.None -> stringResource(R.string.hud_gps_source_none)
    }
    val title = when (source) {
        PositionSource.Node -> stringResource(R.string.hud_gps_title_node)
        PositionSource.Phone -> stringResource(R.string.hud_gps_title_phone)
        PositionSource.None -> stringResource(R.string.hud_gps_title_none)
    }
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(3.dp),
    ) {
        Box {
            Box(
                Modifier
                    .size(if (compact) 28.dp else 32.dp)
                    .clip(RoundedCornerShape(6.dp))
                    .background(tint.copy(alpha = 0.14f))
                    .border(1.dp, tint.copy(alpha = 0.6f), RoundedCornerShape(6.dp))
                    .semantics { contentDescription = detailDesc }
                    .clickable { open = true },
                contentAlignment = Alignment.Center,
            ) {
                GpsSatelliteGlyph(tint, sizeDp = if (compact) 15.dp else 17.dp)
            }
            DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                Column(
                    Modifier
                        .widthIn(min = 180.dp, max = 260.dp)
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Text(title, color = tint, fontSize = 12.sp, fontFamily = FontFamily.Monospace)
                    GpsDetailLine(stringResource(R.string.hud_gps_lat), lat)
                    GpsDetailLine(stringResource(R.string.hud_gps_lon), lon)
                    GpsDetailLine(stringResource(R.string.hud_gps_alt), alt)
                    GpsDetailLine(stringResource(R.string.hud_gps_sats), sats)
                    GpsDetailLine(stringResource(R.string.hud_gps_fix), fix)
                    GpsDetailLine(stringResource(R.string.hud_gps_speed), speed)
                }
            }
        }
        Text(
            shortLabel,
            color = tint,
            fontSize = if (compact) 10.sp else 11.sp,
            fontFamily = FontFamily.Monospace,
            maxLines = 1,
        )
    }
}

private fun gpsSourceTint(source: PositionSource, level: GpsFixLevel): Color = when (source) {
    PositionSource.Phone -> HudCyan
    PositionSource.Node -> when (level) {
        GpsFixLevel.Good -> HudGreen
        GpsFixLevel.Weak -> HudAmber
        GpsFixLevel.None -> HudMuted
    }
    PositionSource.None -> HudMuted
}

@Composable
private fun GpsDetailLine(label: String, value: String) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        Text(label, color = HudMuted, fontSize = 11.sp, fontFamily = FontFamily.Monospace)
        Text(value, color = HudPaper, fontSize = 11.sp, fontFamily = FontFamily.Monospace)
    }
}

@Composable
private fun GpsSatelliteGlyph(tint: Color, sizeDp: androidx.compose.ui.unit.Dp) {
    Canvas(Modifier.size(sizeDp)) {
        val stroke = (1.3.dp.toPx()).coerceAtLeast(1f)
        val body = Rect(
            size.width * 0.36f,
            size.height * 0.34f,
            size.width * 0.64f,
            size.height * 0.66f,
        )
        // Corps central.
        drawRoundRect(
            color = tint,
            topLeft = body.topLeft,
            size = body.size,
            cornerRadius = CornerRadius(1.5.dp.toPx()),
        )
        // Panneaux solaires.
        drawRoundRect(
            color = tint,
            topLeft = Offset(size.width * 0.06f, size.height * 0.40f),
            size = Size(size.width * 0.26f, size.height * 0.20f),
            cornerRadius = CornerRadius(1.dp.toPx()),
            style = Stroke(stroke),
        )
        drawRoundRect(
            color = tint,
            topLeft = Offset(size.width * 0.68f, size.height * 0.40f),
            size = Size(size.width * 0.26f, size.height * 0.20f),
            cornerRadius = CornerRadius(1.dp.toPx()),
            style = Stroke(stroke),
        )
        drawLine(
            tint,
            Offset(size.width * 0.32f, size.height * 0.50f),
            Offset(size.width * 0.36f, size.height * 0.50f),
            stroke,
        )
        drawLine(
            tint,
            Offset(size.width * 0.64f, size.height * 0.50f),
            Offset(size.width * 0.68f, size.height * 0.50f),
            stroke,
        )
        // Antenne + dish.
        drawLine(
            tint,
            Offset(size.width * 0.50f, size.height * 0.34f),
            Offset(size.width * 0.50f, size.height * 0.14f),
            stroke,
        )
        drawCircle(
            color = tint,
            radius = size.minDimension * 0.08f,
            center = Offset(size.width * 0.50f, size.height * 0.12f),
        )
        drawLine(
            tint,
            Offset(size.width * 0.42f, size.height * 0.66f),
            Offset(size.width * 0.38f, size.height * 0.88f),
            stroke,
        )
        drawLine(
            tint,
            Offset(size.width * 0.58f, size.height * 0.66f),
            Offset(size.width * 0.62f, size.height * 0.88f),
            stroke,
        )
    }
}

/**
 * Pulsing alpha (1f ↔ [minAlpha], reverse repeat) while [active]; steady 1f otherwise.
 * Used for "work in progress" indicators of the top status band.
 */
@Composable
internal fun pulseAlpha(active: Boolean, minAlpha: Float = 0.35f, periodMs: Int = 900): Float {
    if (!active) return 1f
    val transition = rememberInfiniteTransition(label = "hudPulse")
    val alpha by transition.animateFloat(
        initialValue = 1f,
        targetValue = minAlpha,
        animationSpec = infiniteRepeatable(
            animation = tween(periodMs, easing = LinearEasing),
            repeatMode = RepeatMode.Reverse,
        ),
        label = "hudPulseAlpha",
    )
    return alpha
}

/**
 * Link badge of the top band: steady green ON when the BLE link is live, steady
 * amber OFF when down, pulsing amber ellipsis while a connection is in progress
 * (scanning or connecting). TalkBack gets an explicit description while connecting.
 */
@Composable
private fun ConnectionBadge(connected: Boolean, connecting: Boolean) {
    val pulse = pulseAlpha(connecting)
    val connectingDesc = stringResource(R.string.a11y_link_connecting)
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(4.dp),
        modifier = if (connecting) {
            Modifier.semantics { contentDescription = connectingDesc }
        } else {
            Modifier
        },
    ) {
        Box(
            Modifier
                .size(6.dp)
                .graphicsLayer { alpha = pulse }
                .clip(RoundedCornerShape(50))
                .background(if (connected) HudGreen else HudAmber),
        )
        Text(
            stringResource(
                when {
                    connecting -> R.string.hud_link_connecting
                    connected -> R.string.nav_on
                    else -> R.string.nav_off
                },
            ),
            color = if (connected) HudGreen else HudAmber,
            fontSize = 10.sp,
            fontFamily = FontFamily.Monospace,
            maxLines = 1,
            modifier = Modifier.graphicsLayer { alpha = pulse },
        )
    }
}

private enum class ChipIcon { Battery, Channel, Campaign, Cache, Mesh }

@Composable
private fun ChipPill(
    kind: ChipIcon,
    text: String,
    fg: Color,
    edge: Color,
    bg: Color,
    dropdown: Boolean = false,
    compact: Boolean = false,
    shrink: Boolean = false,
    wrap: Boolean = false,
    onClick: (() -> Unit)? = null,
) {
    val fontSize: TextUnit = when {
        compact -> 10.sp
        shrink -> 11.sp
        else -> 11.sp
    }
    Row(
        Modifier
            .heightIn(min = when {
                compact -> 26.dp
                onClick != null -> 36.dp
                else -> 30.dp
            })
            .clip(RoundedCornerShape(6.dp))
            .background(bg)
            .border(1.dp, edge, RoundedCornerShape(6.dp))
            .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
            .padding(horizontal = if (compact) 4.dp else 6.dp, vertical = if (compact) 1.dp else 3.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(3.dp),
    ) {
        ChipGlyph(kind, fg)
        Text(
            text,
            color = fg,
            fontSize = fontSize,
            fontFamily = FontFamily.Monospace,
            maxLines = if (wrap) 2 else 1,
            softWrap = wrap,
            overflow = if (wrap) TextOverflow.Clip else TextOverflow.Visible,
        )
        if (dropdown) {
            Text("▾", color = fg, fontSize = 10.sp, fontFamily = FontFamily.Monospace)
        }
    }
}

@Composable
private fun ChipGlyph(kind: ChipIcon, tint: Color) {
    Canvas(Modifier.size(12.dp)) {
        val stroke = (1.2.dp.toPx()).coerceAtLeast(1f)
        when (kind) {
            ChipIcon.Battery -> {
                val body = Rect(0f, size.height * 0.22f, size.width * 0.78f, size.height * 0.78f)
                drawRoundRect(
                    color = tint,
                    topLeft = body.topLeft,
                    size = body.size,
                    cornerRadius = CornerRadius(2.dp.toPx()),
                    style = Stroke(stroke),
                )
                drawRect(
                    color = tint,
                    topLeft = Offset(size.width * 0.82f, size.height * 0.38f),
                    size = Size(size.width * 0.12f, size.height * 0.24f),
                )
                drawRoundRect(
                    color = tint,
                    topLeft = Offset(body.left + stroke * 1.5f, body.top + stroke * 1.5f),
                    size = Size(body.width * 0.62f, body.height - stroke * 3f),
                    cornerRadius = CornerRadius(1.dp.toPx()),
                )
            }
            ChipIcon.Channel -> {
                drawCircle(
                    color = tint,
                    radius = size.minDimension * 0.18f,
                    center = Offset(size.width * 0.28f, size.height * 0.55f),
                )
                drawArc(
                    color = tint,
                    startAngle = -55f,
                    sweepAngle = 110f,
                    useCenter = false,
                    topLeft = Offset(size.width * 0.18f, size.height * 0.18f),
                    size = Size(size.width * 0.7f, size.height * 0.7f),
                    style = Stroke(stroke),
                )
                drawArc(
                    color = tint,
                    startAngle = -55f,
                    sweepAngle = 110f,
                    useCenter = false,
                    topLeft = Offset(size.width * 0.02f, size.height * 0.02f),
                    size = Size(size.width * 0.96f, size.height * 0.96f),
                    style = Stroke(stroke),
                )
            }
            ChipIcon.Campaign -> {
                val c = center
                val r = size.minDimension * 0.42f
                drawCircle(color = tint, radius = r, style = Stroke(stroke))
                drawCircle(color = tint, radius = r * 0.22f)
                drawLine(tint, Offset(c.x, c.y - r), Offset(c.x, c.y - r * 0.45f), stroke)
                drawLine(tint, Offset(c.x, c.y + r * 0.45f), Offset(c.x, c.y + r), stroke)
                drawLine(tint, Offset(c.x - r, c.y), Offset(c.x - r * 0.45f, c.y), stroke)
                drawLine(tint, Offset(c.x + r * 0.45f, c.y), Offset(c.x + r, c.y), stroke)
            }
            ChipIcon.Cache -> {
                drawRoundRect(
                    color = tint,
                    topLeft = Offset(size.width * 0.12f, size.height * 0.18f),
                    size = Size(size.width * 0.76f, size.height * 0.64f),
                    cornerRadius = CornerRadius(1.5.dp.toPx()),
                    style = Stroke(stroke),
                )
                drawLine(
                    tint,
                    Offset(size.width * 0.12f, size.height * 0.42f),
                    Offset(size.width * 0.88f, size.height * 0.42f),
                    stroke,
                )
            }
            ChipIcon.Mesh -> {
                val c = center
                val r = size.minDimension * 0.18f
                drawCircle(color = tint, radius = r, center = Offset(c.x, c.y - r * 1.4f))
                drawCircle(color = tint, radius = r, center = Offset(c.x - r * 1.5f, c.y + r))
                drawCircle(color = tint, radius = r, center = Offset(c.x + r * 1.5f, c.y + r))
                drawLine(
                    tint,
                    Offset(c.x, c.y - r * 1.4f),
                    Offset(c.x - r * 1.5f, c.y + r),
                    stroke,
                )
                drawLine(
                    tint,
                    Offset(c.x, c.y - r * 1.4f),
                    Offset(c.x + r * 1.5f, c.y + r),
                    stroke,
                )
                drawLine(
                    tint,
                    Offset(c.x - r * 1.5f, c.y + r),
                    Offset(c.x + r * 1.5f, c.y + r),
                    stroke,
                )
            }
        }
    }
}

@Composable
fun FloatingToast(
    text: String,
    onDismiss: () -> Unit,
    modifier: Modifier = Modifier,
) {
    if (text.isBlank()) return
    LaunchedEffect(text) {
        delay(2_800)
        onDismiss()
    }
    Box(
        modifier
            .clip(RoundedCornerShape(8.dp))
            .background(HudGlass)
            .border(1.dp, Color(0xFF4D6356), RoundedCornerShape(8.dp))
            .padding(horizontal = 12.dp, vertical = 8.dp),
    ) {
        Text(
            text,
            color = HudPaper,
            fontSize = 12.sp,
            fontFamily = FontFamily.Monospace,
            maxLines = 3,
        )
    }
}

/** Bandeau ambre type PC : objet reçu hors viewport + bouton Voir. */
@Composable
fun TacticalSeeBannerBar(
    text: String,
    onSee: () -> Unit,
    onDismiss: () -> Unit,
    modifier: Modifier = Modifier,
) {
    if (text.isBlank()) return
    val dismissDesc = stringResource(R.string.a11y_dismiss)
    Row(
        modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .background(HudMsgOrange)
            .padding(horizontal = 10.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(
            text,
            color = Color(0xFF1A1408),
            fontSize = 12.sp,
            fontFamily = FontFamily.Monospace,
            maxLines = 3,
            modifier = Modifier.weight(1f),
        )
        Text(
            stringResource(R.string.action_view),
            color = Color(0xFF1A1408),
            fontSize = 13.sp,
            fontFamily = FontFamily.Monospace,
            modifier = Modifier
                .clip(RoundedCornerShape(6.dp))
                .background(Color(0xFF1A1408).copy(alpha = 0.12f))
                .border(1.dp, Color(0xFF1A1408), RoundedCornerShape(6.dp))
                .clickable(onClick = onSee)
                .padding(horizontal = 12.dp, vertical = 8.dp),
        )
        Text(
            "✕",
            color = Color(0xFF1A1408),
            fontSize = 14.sp,
            modifier = Modifier
                .clip(RoundedCornerShape(6.dp))
                .semantics { contentDescription = dismissDesc }
                .clickable(onClick = onDismiss)
                .padding(horizontal = 8.dp, vertical = 6.dp),
        )
    }
}

private val HudBlue = Color(0xFF4AA3FF)
private val HudMsgOrange = Color(0xFFF0A202)

@Composable
fun RightThumbRail(
    measuring: Boolean,
    unreadMessages: Int,
    mapBearing: Float = 0f,
    onResetNorth: () -> Unit = {},
    onBasemap: () -> Unit,
    onMeasure: () -> Unit,
    onZoomIn: () -> Unit,
    onZoomOut: () -> Unit,
    onRecenter: () -> Unit,
    onJournal: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier = modifier,
        verticalArrangement = Arrangement.spacedBy(8.dp),
        horizontalAlignment = Alignment.End,
    ) {
        RailIconBtn(
            onClick = onResetNorth,
            round = true,
            contentDescription = stringResource(R.string.a11y_reset_north),
        ) {
            RailGlyph.CompassNorth(bearing = mapBearing)
        }
        RailIconBtn(
            onClick = onBasemap,
            contentDescription = stringResource(R.string.a11y_basemap),
        ) {
            RailGlyph.Layers(HudPaper)
        }
        RailIconBtn(
            onClick = onMeasure,
            active = measuring,
            activeTint = Color(0xFF39FF14),
            contentDescription = stringResource(R.string.a11y_measure),
        ) {
            RailGlyph.Ruler(if (measuring) Color(0xFF39FF14) else HudPaper)
        }
        ZoomPill(onZoomIn = onZoomIn, onZoomOut = onZoomOut)
        RailIconBtn(
            onClick = onRecenter,
            contentDescription = stringResource(R.string.a11y_recenter),
        ) {
            RailGlyph.RecenterTarget(HudPaper)
        }
        Box {
            RailIconBtn(
                onClick = onJournal,
                contentDescription = stringResource(R.string.a11y_journal),
            ) {
                RailGlyph.MessageBubble(if (unreadMessages > 0) HudMsgOrange else HudMuted)
            }
            if (unreadMessages > 0) {
                Box(
                    Modifier
                        .align(Alignment.TopEnd)
                        .padding(2.dp)
                        .sizeIn(minWidth = 18.dp, minHeight = 18.dp)
                        .clip(RoundedCornerShape(50))
                        .background(HudMsgOrange)
                        .padding(horizontal = 4.dp, vertical = 1.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    Text(
                        if (unreadMessages > 9) "9+" else unreadMessages.toString(),
                        color = Color.Black,
                        fontSize = 10.sp,
                        fontFamily = FontFamily.Monospace,
                        maxLines = 1,
                    )
                }
            }
        }
    }
}

@Composable
private fun ZoomPill(onZoomIn: () -> Unit, onZoomOut: () -> Unit) {
    val zoomInDesc = stringResource(R.string.a11y_zoom_in)
    val zoomOutDesc = stringResource(R.string.a11y_zoom_out)
    Column(
        Modifier
            .width(48.dp)
            .clip(RoundedCornerShape(24.dp))
            .background(HudInk)
            .border(1.dp, Color(0xFF4D6356), RoundedCornerShape(24.dp)),
    ) {
        Box(
            Modifier
                .fillMaxWidth()
                .heightIn(min = 48.dp)
                .semantics { contentDescription = zoomInDesc }
                .clickable(onClick = onZoomIn)
                .padding(vertical = 10.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text("+", color = HudPaper, fontSize = 22.sp, fontFamily = FontFamily.Monospace)
        }
        Box(
            Modifier
                .fillMaxWidth()
                .height(1.dp)
                .background(Color(0xFF4D6356)),
        )
        Box(
            Modifier
                .fillMaxWidth()
                .heightIn(min = 48.dp)
                .semantics { contentDescription = zoomOutDesc }
                .clickable(onClick = onZoomOut)
                .padding(vertical = 10.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text("−", color = HudPaper, fontSize = 22.sp, fontFamily = FontFamily.Monospace)
        }
    }
}

@Composable
private fun RailIconBtn(
    onClick: () -> Unit,
    active: Boolean = false,
    activeTint: Color = HudGreen,
    round: Boolean = false,
    contentDescription: String? = null,
    content: @Composable () -> Unit,
) {
    val shape = if (round) RoundedCornerShape(50) else RoundedCornerShape(10.dp)
    Box(
        Modifier
            .size(48.dp)
            .clip(shape)
            .background(if (active) activeTint.copy(alpha = 0.18f) else HudInk)
            .border(1.dp, if (active) activeTint else Color(0xFF4D6356), shape)
            .semantics {
                contentDescription?.let { this.contentDescription = it }
            }
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        content()
    }
}

private object RailGlyph {
    @Composable
    fun Layers(tint: Color) {
        Canvas(Modifier.size(22.dp)) {
            val stroke = 1.6.dp.toPx()
            fun diamond(cy: Float, alpha: Float) {
                val w = size.width * 0.78f
                val h = size.height * 0.34f
                val cx = size.width / 2f
                val path = Path().apply {
                    moveTo(cx, cy - h / 2f)
                    lineTo(cx + w / 2f, cy)
                    lineTo(cx, cy + h / 2f)
                    lineTo(cx - w / 2f, cy)
                    close()
                }
                drawPath(path, tint.copy(alpha = alpha), style = Stroke(stroke))
            }
            diamond(size.height * 0.32f, 0.55f)
            diamond(size.height * 0.50f, 0.8f)
            diamond(size.height * 0.68f, 1f)
        }
    }

    @Composable
    fun Satellite(tint: Color) {
        Canvas(Modifier.size(22.dp)) {
            val stroke = 1.6.dp.toPx()
            drawCircle(tint, radius = size.minDimension * 0.16f, center = Offset(size.width * 0.32f, size.height * 0.32f))
            drawCircle(tint, radius = size.minDimension * 0.16f, center = Offset(size.width * 0.68f, size.height * 0.68f))
            drawLine(
                tint,
                Offset(size.width * 0.40f, size.height * 0.40f),
                Offset(size.width * 0.60f, size.height * 0.60f),
                stroke,
            )
            drawLine(
                tint,
                Offset(size.width * 0.18f, size.height * 0.55f),
                Offset(size.width * 0.45f, size.height * 0.28f),
                stroke,
            )
            drawLine(
                tint,
                Offset(size.width * 0.55f, size.height * 0.72f),
                Offset(size.width * 0.82f, size.height * 0.45f),
                stroke,
            )
        }
    }

    @Composable
    fun RecenterTarget(tint: Color) {
        Canvas(Modifier.size(22.dp)) {
            val stroke = 1.7.dp.toPx()
            val cx = size.width / 2f
            val cy = size.height / 2f
            val r = size.minDimension * 0.28f
            drawCircle(tint, radius = size.minDimension * 0.07f, center = Offset(cx, cy))
            drawCircle(tint, radius = r, center = Offset(cx, cy), style = Stroke(stroke))
            val tick = size.minDimension * 0.14f
            val gap = r + 1.5.dp.toPx()
            drawLine(tint, Offset(cx, cy - gap - tick), Offset(cx, cy - gap), stroke)
            drawLine(tint, Offset(cx, cy + gap), Offset(cx, cy + gap + tick), stroke)
            drawLine(tint, Offset(cx - gap - tick, cy), Offset(cx - gap, cy), stroke)
            drawLine(tint, Offset(cx + gap, cy), Offset(cx + gap + tick, cy), stroke)
        }
    }

    @Composable
    fun CompassNorth(bearing: Float) {
        val dial = Color(0xFF1A1E1C)
        val ring = Color(0xFFB8C0B8)
        val north = Color(0xFFE53935)
        Box(
            Modifier
                .size(36.dp)
                .graphicsLayer { rotationZ = -bearing },
            contentAlignment = Alignment.Center,
        ) {
            Canvas(Modifier.fillMaxWidth().height(36.dp)) {
                val cx = size.width / 2f
                val cy = size.height / 2f
                val r = size.minDimension * 0.46f
                drawCircle(dial, radius = r, center = Offset(cx, cy))
                drawCircle(ring, radius = r, center = Offset(cx, cy), style = Stroke(1.4.dp.toPx()))
                for (i in 0 until 12) {
                    val ang = Math.toRadians(i * 30.0 - 90.0)
                    val outer = r * 0.88f
                    val inner = if (i % 3 == 0) r * 0.72f else r * 0.80f
                    val cos = kotlin.math.cos(ang).toFloat()
                    val sin = kotlin.math.sin(ang).toFloat()
                    // Tick nord remplacé par le N rouge.
                    if (i == 0) continue
                    drawLine(
                        HudPaper.copy(alpha = if (i % 3 == 0) 0.95f else 0.55f),
                        Offset(cx + cos * inner, cy + sin * inner),
                        Offset(cx + cos * outer, cy + sin * outer),
                        if (i % 3 == 0) 1.6.dp.toPx() else 1.0.dp.toPx(),
                    )
                }
                val arrow = Path().apply {
                    moveTo(cx, cy - r * 0.42f)
                    lineTo(cx + r * 0.20f, cy + r * 0.22f)
                    lineTo(cx, cy + r * 0.06f)
                    lineTo(cx - r * 0.20f, cy + r * 0.22f)
                    close()
                }
                drawPath(arrow, HudPaper)
            }
            Text(
                text = stringResource(R.string.map_north_reset),
                color = north,
                fontSize = 8.sp,
                fontFamily = FontFamily.Monospace,
                maxLines = 1,
                modifier = Modifier
                    .align(Alignment.TopCenter)
                    .padding(top = 2.dp),
            )
        }
    }

    @Composable
    fun Ruler(tint: Color) {
        Canvas(Modifier.size(22.dp)) {
            val stroke = 1.8.dp.toPx()
            val tick = 1.2.dp.toPx()
            drawLine(
                tint,
                Offset(size.width * 0.18f, size.height * 0.78f),
                Offset(size.width * 0.82f, size.height * 0.22f),
                stroke,
            )
            fun tickAt(t: Float, long: Boolean) {
                val x = size.width * (0.18f + t * 0.64f)
                val y = size.height * (0.78f - t * 0.56f)
                val nx = -0.56f
                val ny = -0.64f
                val len = if (long) size.minDimension * 0.22f else size.minDimension * 0.12f
                drawLine(
                    tint,
                    Offset(x, y),
                    Offset(x + nx * len, y + ny * len),
                    tick,
                )
            }
            tickAt(0.15f, true)
            tickAt(0.35f, false)
            tickAt(0.55f, true)
            tickAt(0.75f, false)
            tickAt(0.95f, true)
        }
    }

    @Composable
    fun MessageBubble(tint: Color) {
        Canvas(Modifier.size(22.dp)) {
            val stroke = 1.7.dp.toPx()
            drawRoundRect(
                color = tint,
                topLeft = Offset(size.width * 0.12f, size.height * 0.12f),
                size = Size(size.width * 0.76f, size.height * 0.58f),
                cornerRadius = CornerRadius(4.dp.toPx()),
                style = Stroke(stroke),
            )
            drawLine(tint, Offset(size.width * 0.28f, size.height * 0.70f), Offset(size.width * 0.22f, size.height * 0.88f), stroke)
            drawLine(tint, Offset(size.width * 0.28f, size.height * 0.70f), Offset(size.width * 0.42f, size.height * 0.70f), stroke)
            drawLine(tint, Offset(size.width * 0.28f, size.height * 0.32f), Offset(size.width * 0.72f, size.height * 0.32f), stroke)
            drawLine(tint, Offset(size.width * 0.28f, size.height * 0.46f), Offset(size.width * 0.62f, size.height * 0.46f), stroke)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PoseTypeBar(
    mode: DrawMode,
    draftCount: Int,
    seriesCount: Int,
    pointIcon: Int,
    distanceLabel: String,
    canFinish: Boolean,
    onPoint: () -> Unit,
    onZone: () -> Unit,
    onRoute: () -> Unit,
    onPointIcon: (Int) -> Unit,
    onValidate: () -> Unit,
    onCancel: () -> Unit,
    onDrop: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .background(HudInk)
            .padding(8.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (mode != DrawMode.Measure) {
                ModeChip(stringResource(R.string.mode_point), mode == DrawMode.Point, onPoint)
                ModeChip(stringResource(R.string.mode_zone), mode == DrawMode.Zone, onZone)
                ModeChip(stringResource(R.string.mode_path), mode == DrawMode.Route, onRoute)
            }
        }
        if (mode == DrawMode.Point) {
            FlowRow(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(4.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                listOf(0, 1, 2, 3).forEach { choice ->
                    ModeChip(
                        stringResource(tacticalIconLabel(choice)),
                        pointIcon == choice,
                        onClick = { onPointIcon(choice) },
                    )
                }
            }
        }
        Row(
            Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            val status = when (mode) {
                DrawMode.Point -> pluralStringResource(
                    R.plurals.hud_point_series_count,
                    seriesCount,
                    seriesCount,
                )
                DrawMode.Zone -> stringResource(R.string.hud_mode_zone_count, draftCount)
                DrawMode.Route -> if (distanceLabel.isBlank()) {
                    stringResource(R.string.hud_mode_path_count, draftCount)
                } else {
                    stringResource(R.string.hud_mode_path_count_dist, draftCount, distanceLabel)
                }
                DrawMode.Measure -> if (distanceLabel.isBlank()) {
                    stringResource(R.string.hud_mode_measure_hint)
                } else {
                    stringResource(R.string.hud_mode_measure_dist, distanceLabel)
                }
                DrawMode.None -> ""
            }
            Text(
                status,
                color = HudGreen,
                fontSize = 11.sp,
                fontFamily = FontFamily.Monospace,
                modifier = Modifier.weight(1f),
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            if (mode == DrawMode.Route) {
                ModeChip("−", false, onDrop)
            }
            val okEnabled = when (mode) {
                DrawMode.Measure -> true
                DrawMode.Point, DrawMode.Zone, DrawMode.Route -> canFinish
                DrawMode.None -> false
            }
            val finishLabel = if (mode == DrawMode.Point) {
                stringResource(R.string.action_finish)
            } else {
                stringResource(R.string.nav_ok)
            }
            ModeChip(finishLabel, okEnabled, onValidate, accent = true)
            ModeChip(stringResource(R.string.action_cancel), true, onCancel)
        }
    }
}

@StringRes
internal fun tacticalIconLabel(icon: Int): Int = when (icon) {
    1 -> R.string.icon_danger
    2 -> R.string.icon_rally
    3 -> R.string.icon_health
    else -> R.string.icon_generic
}

@Composable
private fun ModeChip(label: String, active: Boolean, onClick: () -> Unit, accent: Boolean = false) {
    Text(
        label,
        color = when {
            accent && active -> HudGreen
            accent && !active -> HudAmber.copy(alpha = 0.35f)
            active -> HudGreen
            else -> HudAmber
        },
        fontSize = 12.sp,
        fontFamily = FontFamily.Monospace,
        modifier = Modifier
            .heightIn(min = 48.dp)
            .sizeIn(minWidth = 48.dp)
            .clip(RoundedCornerShape(6.dp))
            .background(if (active) Color(0xFF1F7A45) else Color(0xFF24302A))
            .border(1.dp, if (active) HudGreen else Color(0xFF4D6356), RoundedCornerShape(6.dp))
            .clickable(enabled = if (accent) active else true, onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 10.dp),
    )
}

@Composable
fun CacheToolsBlock(
    usedLabel: String,
    maxMb: Int,
    prefetchLabel: String,
    prefetchRunning: Boolean,
    online: Boolean,
    onSetMax: (Int) -> Unit,
    onPrefetch: () -> Unit,
    onCancelPrefetch: () -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(
            if (online) {
                stringResource(R.string.tiles_usage_online, usedLabel, maxMb)
            } else {
                stringResource(R.string.tiles_usage_offline, usedLabel, maxMb)
            },
            color = HudPaper,
            fontSize = 14.sp,
            lineHeight = 18.sp,
            softWrap = true,
            fontFamily = FontFamily.Monospace,
        )
        CacheLimitSegments(maxMb, onSetMax)
        if (prefetchRunning) {
            FieldButton(
                stringResource(R.string.action_cancel_prefetch),
                Modifier.fillMaxWidth(),
                onClick = onCancelPrefetch,
            )
        } else {
            FieldButton(
                stringResource(R.string.action_prefetch),
                Modifier.fillMaxWidth(),
                onClick = onPrefetch,
            )
        }
        if (prefetchLabel.isNotBlank()) {
            Text(
                prefetchLabel,
                color = HudAmber,
                fontSize = 13.sp,
                lineHeight = 18.sp,
                softWrap = true,
                fontFamily = FontFamily.Monospace,
            )
        }
    }
}

@Composable
private fun CacheLimitSegments(maxMb: Int, onSetMax: (Int) -> Unit) {
    val options = listOf(
        200 to R.string.tiles_cap_200,
        300 to R.string.tiles_cap_300,
        500 to R.string.tiles_cap_500,
    )
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .border(1.dp, Color(0xFF4D6356), RoundedCornerShape(8.dp)),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        options.forEachIndexed { index, (mb, label) ->
            val selected = maxMb == mb
            Box(
                Modifier
                    .weight(1f)
                    .heightIn(min = 48.dp)
                    .background(Color(0xFF4D6356))
                    .padding(start = if (index > 0) 1.dp else 0.dp)
                    .background(if (selected) HudAmber else Color(0xFF1C2218))
                    .clickable { onSetMax(mb) }
                    .padding(horizontal = 6.dp, vertical = 12.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    stringResource(label),
                    color = if (selected) Color(0xFF1A1200) else HudPaper,
                    fontSize = 14.sp,
                    lineHeight = 18.sp,
                    textAlign = TextAlign.Center,
                    softWrap = true,
                    maxLines = 2,
                )
            }
        }
    }
}

@Composable
fun FieldButton(
    label: String,
    modifier: Modifier = Modifier,
    danger: Boolean = false,
    onClick: () -> Unit,
) {
    val red = Color(0xFFD35A5A)
    Box(
        modifier
            .heightIn(min = 48.dp)
            .clip(RoundedCornerShape(8.dp))
            .background(if (danger) Color.Transparent else Color(0xFF24302A))
            .border(
                1.dp,
                if (danger) red.copy(alpha = 0.9f) else Color(0xFF4D6356),
                RoundedCornerShape(8.dp),
            )
            .clickable(onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 12.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            label,
            color = if (danger) red else HudPaper,
            fontSize = 14.sp,
            lineHeight = 18.sp,
            textAlign = TextAlign.Center,
            softWrap = true,
            maxLines = 2,
        )
    }
}

@Composable
fun ToolsSectionTitle(title: String) {
    Text(
        title,
        color = HudMuted,
        fontSize = 11.sp,
        letterSpacing = 0.4.sp,
        softWrap = true,
        modifier = Modifier.fillMaxWidth(),
    )
}

@Composable
fun ToolsHelp(text: String) {
    Text(
        text,
        color = HudPaper.copy(alpha = 0.78f),
        fontSize = 13.sp,
        lineHeight = 18.sp,
        softWrap = true,
        overflow = TextOverflow.Visible,
        modifier = Modifier.fillMaxWidth(),
    )
}
