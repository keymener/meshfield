// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat

/**
 * Service de premier plan typé (API 34+ : connectedDevice) pour garder BLE + trames
 * tactiques vivants écran verrouillé. Notif persistante de lien radio.
 */
class RadioLinkService : Service() {
    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            return START_NOT_STICKY
        }
        I18n.init(applicationContext)
        val label = intent?.getStringExtra(EXTRA_LABEL).orEmpty().ifBlank { I18n.t(R.string.ble_node_default) }
        ensureChannel()
        val notification = buildNotification(label)
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE,
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
        return START_STICKY
    }

    private fun ensureChannel() {
        if (Build.VERSION.SDK_INT < 26) return
        val manager = getSystemService(NotificationManager::class.java) ?: return
        val channel = NotificationChannel(
            CHANNEL_ID,
            I18n.t(R.string.link_radio_title),
            NotificationManager.IMPORTANCE_LOW,
        )
        channel.description = I18n.t(R.string.link_radio_channel_desc)
        manager.createNotificationChannel(channel)
    }

    private fun buildNotification(label: String): Notification {
        val open = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_alert)
            .setContentTitle(I18n.t(R.string.link_radio_active))
            .setContentText(label)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(open)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
    }

    companion object {
        const val CHANNEL_ID = "radio_link"
        const val NOTIFICATION_ID = 42
        const val EXTRA_LABEL = "label"
        const val ACTION_STOP = "org.meshfield.app.STOP_RADIO_LINK"

        fun start(context: Context, label: String) {
            val intent = Intent(context, RadioLinkService::class.java)
                .putExtra(EXTRA_LABEL, label)
            ContextCompat.startForegroundService(context, intent)
        }

        fun stop(context: Context) {
            val intent = Intent(context, RadioLinkService::class.java).setAction(ACTION_STOP)
            context.startService(intent)
        }
    }
}
