// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.content.Context
import android.util.Log
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

/**
 * Journal applicatif Android : Logcat tag [TAG] + fichier rotatif sous filesDir/logs.
 * Pas de PSK / secrets dans les messages.
 */
object AppLog {
    const val TAG = "MeshField"
    private const val FILE_NAME = "meshfield.log"
    private const val LEGACY_FILE_NAME = "tactique.log"
    private const val MAX_BYTES = 512_000L
    private const val KEEP = 2

    private val lock = ReentrantLock()
    private val stamp = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US)
    private var dir: File? = null
    private val secretRe =
        Regex("""(?i)\b(psk|private[_\s]?key|public[_\s]?key|secret|password|pin)\b\s*[:=]\s*\S+""")

    fun init(context: Context) {
        lock.withLock {
            if (dir != null) return
            val folder = File(context.applicationContext.filesDir, "logs").apply { mkdirs() }
            dir = folder
            i("app", "Journal démarré → ${fileIn(folder).absolutePath}")
        }
    }

    fun file(context: Context? = null): File {
        val folder = dir ?: context?.applicationContext?.let {
            File(it.filesDir, "logs").also { f ->
                f.mkdirs()
                dir = f
            }
        } ?: error("AppLog.init(context) requis")
        return fileIn(folder)
    }

    internal fun fileIn(folder: File): File {
        val current = File(folder, FILE_NAME)
        val legacy = File(folder, LEGACY_FILE_NAME)
        return if (!current.exists() && legacy.isFile) legacy else current
    }

    fun d(scope: String, message: String) = write(Log.DEBUG, scope, message)
    fun i(scope: String, message: String) = write(Log.INFO, scope, message)
    fun w(scope: String, message: String) = write(Log.WARN, scope, message)
    fun e(scope: String, message: String, error: Throwable? = null) =
        write(Log.ERROR, scope, message, error)

    fun preview(text: String, limit: Int = 80): String {
        val cleaned = text.replace(Regex("\\s+"), " ").trim()
        return if (cleaned.length > limit) cleaned.take(limit - 1) + "…" else cleaned
    }

    fun redact(text: String): String = secretRe.replace(text) { "${it.groupValues[1]}=[redacted]" }

    /** Résumé INFO d'une trame tactique (sans PSK). */
    fun summarizeTactical(
        frame: TacticalFrame?,
        direction: String = "",
        channel: Int? = null,
        peer: String = "",
        bytes: Int? = null,
        hop: Int? = null,
        reason: String = "",
        verbose: Boolean = false,
    ): String {
        val parts = mutableListOf<String>()
        if (direction.isNotBlank()) parts += direction
        when (frame) {
            is TacticalFrame.Object -> {
                val item = frame.item
                parts += "tactique object ${item.kind}#${item.objectId}"
                if (item.kind == "waypoint" && item.points.isNotEmpty()) {
                    val p = item.points[0]
                    parts += "@${"%.5f".format(Locale.US, p.lat)},${"%.5f".format(Locale.US, p.lon)}"
                } else if (item.points.isNotEmpty()) {
                    parts += "pts=${item.points.size}"
                }
                if (item.deleted) parts += "deleted"
                if (verbose && item.author.isNotBlank()) parts += "by=${item.author}"
                if (verbose && item.note.isNotBlank()) parts += "note=«${preview(item.note, 40)}»"
                if (verbose) parts += "crc=${frame.crc.toString(16)}"
            }
            is TacticalFrame.Ack -> {
                parts += "tactique ack ${frame.kind}#${frame.objectId}"
                if (verbose) parts += "crc=${frame.crc.toString(16)}"
            }
            is TacticalFrame.Inventory -> {
                parts += "tactique inventory count=${frame.items.size}"
                if (verbose && frame.items.isNotEmpty()) {
                    val previewItems = frame.items.take(8).joinToString(",") { "${it.kind}#${it.objectId}" }
                    val more = if (frame.items.size > 8) ",…" else ""
                    parts += "items=[$previewItems$more]"
                }
            }
            is TacticalFrame.Truth -> {
                val d = frame.digest
                parts += "tactique truth alive=${d.aliveCount} tomb=${d.tombCount}"
                parts += "crc=${d.setCrc.toString(16).padStart(8, '0')}"
                if (d.campaignId.isNotBlank()) parts += "id=${d.campaignId.take(8)}…"
            }
            is TacticalFrame.Offer -> parts += "tactique offer sending=${frame.sending} total=${frame.total}"
            is TacticalFrame.Sync -> parts += "tactique sync since=${frame.since}"
            is TacticalFrame.Campaign -> {
                parts += "tactique campaign id=${frame.campaignId.take(8)}…"
                if (frame.name.isNotBlank()) parts += "«${frame.name}»"
            }
            is TacticalFrame.NodeStatus -> {
                parts += "tactique node_status"
                if (frame.lat != null && frame.lon != null) {
                    parts += "@${"%.5f".format(frame.lat)},${"%.5f".format(frame.lon)}"
                }
                frame.battery?.let { parts += "bat=$it%" }
                if (verbose) {
                    frame.voltage?.let { parts += "v=${"%.2f".format(it)}" }
                    frame.altitudeM?.let { parts += "alt=${it}m" }
                    frame.satsInView?.let { parts += "sats=$it" }
                }
            }
            null -> parts += "tactique ?"
        }
        if (channel != null) parts += "ch=$channel"
        if (peer.isNotBlank()) parts += "peer=$peer"
        if (hop != null) parts += "hop=$hop"
        if (bytes != null) parts += "bytes=$bytes"
        if (reason.isNotBlank()) parts += "why=$reason"
        return parts.joinToString(" ")
    }

    fun tail(lines: Int = 80, context: Context? = null): String {
        val target = runCatching { file(context) }.getOrNull() ?: return "(aucun journal)"
        if (!target.isFile) return "(aucun journal encore)"
        return runCatching {
            target.readLines().takeLast(lines.coerceAtLeast(1)).joinToString("\n")
        }.getOrElse { "(lecture impossible : ${it.message})" }
    }

    private fun write(level: Int, scope: String, message: String, error: Throwable? = null) {
        val safe = redact(message)
        val line = "[$scope] $safe"
        when (level) {
            Log.DEBUG -> if (error != null) Log.d(TAG, line, error) else Log.d(TAG, line)
            Log.WARN -> if (error != null) Log.w(TAG, line, error) else Log.w(TAG, line)
            Log.ERROR -> if (error != null) Log.e(TAG, line, error) else Log.e(TAG, line)
            else -> if (error != null) Log.i(TAG, line, error) else Log.i(TAG, line)
        }
        val folder = dir ?: return
        lock.withLock {
            val target = fileIn(folder)
            rotateIfNeeded(target)
            val stampLine = "${stamp.format(Date())} ${levelName(level)} $line"
            val extra = error?.let { " | ${it.javaClass.simpleName}: ${it.message}" }.orEmpty()
            runCatching { target.appendText(stampLine + extra + "\n", Charsets.UTF_8) }
        }
    }

    private fun levelName(level: Int): String = when (level) {
        Log.DEBUG -> "DEBUG"
        Log.WARN -> "WARN"
        Log.ERROR -> "ERROR"
        else -> "INFO"
    }

    private fun rotateIfNeeded(target: File) {
        if (!target.isFile || target.length() < MAX_BYTES) return
        for (index in KEEP downTo 1) {
            val newer = if (index == 1) target else File(target.parentFile, "${target.name}.${index - 1}")
            val older = File(target.parentFile, "${target.name}.$index")
            if (newer.exists()) {
                older.delete()
                newer.renameTo(older)
            }
        }
        target.writeText("")
    }
}
