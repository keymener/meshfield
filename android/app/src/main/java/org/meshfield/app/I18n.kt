// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.content.Context
import androidx.annotation.StringRes

/** Codes canoniques partagés Android ↔ Python (pas de mots de langue). */
object SyncCodes {
    const val DISPLAYED = "displayed"
    const val PENDING = "pending"
    const val UNCONFIRMED = "unconfirmed"
    const val QUOTA = "quota_wait"
    const val STORED = "stored"
    const val RECEIVED = "received"
    const val COMPLETE = "complete"
    const val PARTIAL = "partial"
    const val UNKNOWN = "unknown"
    const val IN_PROGRESS = "in_progress"
    const val CAMPAIGN_DEFAULT = "campaign_default"
    /** Digest campagne 0x0B. */
    const val TRUTH_ALIGNED = "aligned"
    const val TRUTH_DIVERGED = "diverged"
    const val TRUTH_UNKNOWN = "unknown"
    const val MESH_ALIGN_IDLE = "idle"
    const val MESH_ALIGN_ALIGNED = "aligned"
    const val MESH_ALIGN_WAITING = "waiting"
    const val MESH_ALIGN_UNKNOWN = "unknown"
}

object I18n {
    private lateinit var app: Context

    fun init(context: Context) {
        app = context.applicationContext
    }

    private fun ctx(): Context = if (::app.isInitialized) app else error("I18n.init missing")

    fun t(@StringRes resId: Int): String = ctx().getString(resId)

    fun t(@StringRes resId: Int, vararg args: Any): String = ctx().getString(resId, *args)

    fun kindLabel(kind: String): String = when (kind) {
        "polygon" -> t(R.string.kind_zone)
        "route" -> t(R.string.kind_path)
        else -> t(R.string.kind_point)
    }

    /** Anciennes campagnes stockées avant le code canonique, dans les deux langues. */
    fun isDefaultCampaignName(raw: String?, localized: String): Boolean {
        val name = raw?.trim().orEmpty()
        return name.isEmpty() ||
            name == SyncCodes.CAMPAIGN_DEFAULT ||
            name == "Campagne 1" ||
            name == "Campaign 1" ||
            name == localized
    }

    fun campaignLabel(raw: String?): String {
        val name = raw?.trim().orEmpty()
        val localized = t(R.string.campaign_default_label)
        return if (isDefaultCampaignName(name, localized)) localized else name
    }

    fun syncLabel(code: String): String = when (code) {
        SyncCodes.DISPLAYED -> t(R.string.ack_displayed)
        SyncCodes.PENDING -> t(R.string.ack_pending)
        SyncCodes.UNCONFIRMED -> t(R.string.ack_unconfirmed)
        SyncCodes.QUOTA -> t(R.string.ack_quota_wait)
        SyncCodes.STORED -> t(R.string.ack_stored)
        SyncCodes.RECEIVED -> t(R.string.ack_received)
        else -> code
    }

    fun linkLabel(link: LinkState): String = when (link) {
        LinkState.Off -> t(R.string.status_mesh_off)
        LinkState.Scanning -> t(R.string.status_mesh_scanning)
        is LinkState.Connecting -> t(R.string.status_mesh_connecting, link.label)
        is LinkState.Live -> link.label.ifBlank { t(R.string.status_mesh_connected) }
        is LinkState.Failed -> link.reason
    }

    /** Libellé d'alerte géo : le codec métier ne porte que des codes canoniques, l'UI traduit. */
    fun alertEventLabel(event: AlertEvent): String = when (event.kind) {
        "enter_zone" -> t(R.string.alert_enter_zone, event.objectKey)
        "leave_zone" -> t(R.string.alert_leave_zone, event.objectKey)
        "near_point" -> t(
            R.string.alert_near_point,
            event.objectKey,
            MissionLogic.formatDistanceM(event.distanceM ?: 0.0),
        )
        "leave_point" -> t(R.string.alert_leave_point, event.objectKey)
        else -> event.objectKey
    }

    /**
     * Traduit une erreur de codec via son code canonique [TacticalCodec.TacticalError.key].
     * Sans code connu : repli sur le message d'origine (logs) puis sur [fallbackRes].
     */
    fun tacticalErrorLabel(error: Throwable, @StringRes fallbackRes: Int): String {
        val key = (error as? TacticalCodec.TacticalError)?.key.orEmpty()
        return when (key) {
            "icon_range" -> t(R.string.error_icon_range)
            "zone_min_vertices" -> t(R.string.hint_zone_min_vertices)
            "zone_too_large" -> t(R.string.error_zone_too_large, TacticalCodec.MAX_RECORD_POINTS)
            "zone_payload" -> t(R.string.error_zone_payload)
            "route_min_steps" -> t(R.string.hint_route_min_steps)
            "route_too_long" -> t(R.string.error_route_too_long, TacticalCodec.MAX_RECORD_POINTS)
            "route_payload" -> t(R.string.error_route_payload)
            "campaign_id" -> t(R.string.error_campaign_id)
            "telemetry_empty" -> t(R.string.error_telemetry_empty)
            "point_no_coord" -> t(R.string.error_point_no_coord)
            "geometry_incomplete" -> t(R.string.error_geometry_incomplete)
            "too_many_points" -> t(R.string.error_too_many_points, TacticalCodec.MAX_RECORD_POINTS)
            "object_too_large" -> t(R.string.notice_object_too_large)
            "uuid_unreadable" -> t(R.string.error_uuid_unreadable)
            "unknown_type" -> t(R.string.error_unknown_type)
            "id_range" -> t(R.string.error_id_range)
            "coord_range" -> t(R.string.error_coord_range)
            else -> error.message ?: t(fallbackRes)
        }
    }
}

fun kindWord(kind: String): String = I18n.kindLabel(kind)
