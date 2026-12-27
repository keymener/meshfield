// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothProfile
import android.content.Context
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import java.util.UUID
import java.util.ArrayDeque

/**
 * Client GATT du nœud : service Meshtastic, lecture FromRadio, écriture ToRadio
 * avec réponse (le firmware ignore l'écriture sans réponse), et want_config_id.
 */
@SuppressLint("MissingPermission")
class BleSession(
    context: Context,
    private val onFrame: (ByteArray) -> Unit,
    private val onState: (LinkState) -> Unit,
    private val onWriteResult: (Boolean) -> Unit = {},
) {
    private val appContext = context.applicationContext
    private val thread = HandlerThread("ble-tactique").also { it.start() }
    private val handler = Handler(thread.looper)
    private val ops = ArrayDeque<() -> Unit>()
    private var busy = false
    private var gatt: BluetoothGatt? = null
    private var toRadio: BluetoothGattCharacteristic? = null
    private var fromRadio: BluetoothGattCharacteristic? = null
    private var stage = 0
    private var nonce1 = 0
    private var nonce2 = 0
    private var label = ""
    private var closed = false
    private var writeAwaitingCallback = false
    private var pendingReport = false
    private var writeEpoch = 0
    private var readToken = 0
    private var readOpen = false
    private var drainWanted = false
    private var heartbeatArmed = false
    private var drainArmed = false
    private var lastDevice: BluetoothDevice? = null
    private var reconnectAttempt = 0
    private var reconnectScheduled = false
    private var allowReconnect = true

    fun connect(device: BluetoothDevice, shownName: String) {
        handler.post {
            allowReconnect = true
            lastDevice = device
            reconnectAttempt = 0
            reconnectScheduled = false
            closeGatt(keepClosed = false)
            closed = false
            label = shownName.ifBlank { device.address }
            stage = 0
            onState(LinkState.Connecting(label))
            gatt = openGatt(device)
        }
    }

    fun write(bytes: ByteArray) {
        handler.post { enqueue { writeToRadio(bytes, report = true) } }
    }

    /** Prioritaire (ACK d'affichage) : passe devant heartbeat / inventaire en file. */
    fun writeUrgent(bytes: ByteArray) {
        handler.post {
            ops.addFirst { writeToRadio(bytes, report = true) }
            pump()
        }
    }

    fun disconnect() {
        handler.post {
            allowReconnect = false
            reconnectScheduled = false
            val radio = toRadio
            val link = gatt
            if (radio != null && link != null && stage == 3) {
                enqueue {
                    writeToRadio(MeshFrames.disconnect(), report = false)
                }
            }
            enqueue {
                closeGatt(keepClosed = true)
                onState(LinkState.Off)
                finish()
            }
        }
    }

    fun close() {
        handler.post {
            closeGatt()
            thread.quitSafely()
        }
    }

    private val callback = object : BluetoothGattCallback() {
        override fun onConnectionStateChange(gatt: BluetoothGatt, status: Int, newState: Int) {
            if (gatt !== this@BleSession.gatt) return
            if (newState == BluetoothProfile.STATE_CONNECTED && status == BluetoothGatt.GATT_SUCCESS) {
                gatt.requestMtu(512)
                handler.postDelayed({
                    if (this@BleSession.gatt === gatt && toRadio == null) gatt.discoverServices()
                }, 2_000)
            } else if (newState == BluetoothProfile.STATE_DISCONNECTED) {
                busy = false
                ops.clear()
                val wasLive = stage >= 1
                val reason = if (status == 0) {
                    I18n.t(R.string.ble_disconnected)
                } else {
                    I18n.t(R.string.ble_connection_lost, status)
                }
                closeGatt(keepClosed = !allowReconnect || !wasLive)
                // Retry borné : perte d'un lien Live OU échec de la connexion
                // initiale (status GATT type 133 fréquent sur Pixel) — sans quoi
                // l'utilisateur reste bloqué sur la page BLE en Failed définitif.
                if (allowReconnect && lastDevice != null && reconnectAttempt < MAX_RECONNECT_ATTEMPTS) {
                    onState(LinkState.Connecting(I18n.t(R.string.status_mesh_resuming, label)))
                    scheduleReconnect()
                } else {
                    onState(LinkState.Failed(reason))
                }
            }
        }

        override fun onMtuChanged(gatt: BluetoothGatt, mtu: Int, status: Int) {
            if (gatt !== this@BleSession.gatt) return
            gatt.discoverServices()
        }

        override fun onServicesDiscovered(gatt: BluetoothGatt, status: Int) {
            if (gatt !== this@BleSession.gatt) return
            if (status != BluetoothGatt.GATT_SUCCESS) {
                onState(LinkState.Failed(I18n.t(R.string.ble_services_missing)))
                return
            }
            val service = gatt.getService(SERVICE)
            val radio = service?.getCharacteristic(TO_RADIO)
            val incoming = service?.getCharacteristic(FROM_RADIO)
            val fromNum = service?.getCharacteristic(FROM_NUM)
            if (radio == null || incoming == null || fromNum == null) {
                onState(LinkState.Failed(I18n.t(R.string.ble_not_meshtastic)))
                return
            }
            toRadio = radio
            fromRadio = incoming
            gatt.requestConnectionPriority(BluetoothGatt.CONNECTION_PRIORITY_HIGH)
            enableNotify(gatt, fromNum)
        }

        override fun onDescriptorWrite(gatt: BluetoothGatt, descriptor: BluetoothGattDescriptor, status: Int) {
            if (gatt !== this@BleSession.gatt) return
            finish()
            if (status == BluetoothGatt.GATT_SUCCESS && descriptor.characteristic.uuid == FROM_NUM) {
                handler.postDelayed({ startConfig() }, 300)
            } else if (status != BluetoothGatt.GATT_SUCCESS) {
                onState(LinkState.Failed(I18n.t(R.string.ble_notification_denied)))
            }
        }

        override fun onCharacteristicChanged(
            gatt: BluetoothGatt,
            characteristic: BluetoothGattCharacteristic,
            value: ByteArray,
        ) {
            if (gatt !== this@BleSession.gatt) return
            if (characteristic.uuid == FROM_NUM) requestDrain()
        }

        @Deprecated("API 32")
        override fun onCharacteristicChanged(gatt: BluetoothGatt, characteristic: BluetoothGattCharacteristic) {
            if (Build.VERSION.SDK_INT >= 33) return
            if (gatt !== this@BleSession.gatt) return
            if (characteristic.uuid == FROM_NUM) requestDrain()
        }

        override fun onCharacteristicRead(
            gatt: BluetoothGatt,
            characteristic: BluetoothGattCharacteristic,
            value: ByteArray,
            status: Int,
        ) {
            if (gatt !== this@BleSession.gatt) return
            val bytes = if (value.isNotEmpty()) value else held(characteristic)
            onRead(bytes, status)
        }

        @Deprecated("API 32")
        override fun onCharacteristicRead(
            gatt: BluetoothGatt,
            characteristic: BluetoothGattCharacteristic,
            status: Int,
        ) {
            if (Build.VERSION.SDK_INT >= 33 || gatt !== this@BleSession.gatt) return
            onRead(held(characteristic), status)
        }

        override fun onCharacteristicWrite(
            gatt: BluetoothGatt,
            characteristic: BluetoothGattCharacteristic,
            status: Int,
        ) {
            if (gatt !== this@BleSession.gatt || !writeAwaitingCallback) return
            writeAwaitingCallback = false
            writeEpoch += 1
            val report = pendingReport
            pendingReport = false
            if (report) onWriteResult(status == BluetoothGatt.GATT_SUCCESS)
            // Après ToRadio (ACK inclus) : vider FromRadio pour ne pas rater la suite.
            requestDrain()
            finish()
        }
    }

    private fun enableNotify(gatt: BluetoothGatt, fromNum: BluetoothGattCharacteristic) {
        enqueue {
            val ok = gatt.setCharacteristicNotification(fromNum, true)
            val descriptor = fromNum.getDescriptor(CCCD)
            if (!ok || descriptor == null) {
                onState(LinkState.Failed(I18n.t(R.string.ble_notification_failed)))
                finish()
                return@enqueue
            }
            val started = if (Build.VERSION.SDK_INT >= 33) {
                gatt.writeDescriptor(descriptor, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE) == BluetoothGatt.GATT_SUCCESS
            } else {
                @Suppress("DEPRECATION")
                descriptor.value = BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
                @Suppress("DEPRECATION")
                gatt.writeDescriptor(descriptor)
            }
            if (!started) {
                onState(LinkState.Failed(I18n.t(R.string.ble_notification_failed)))
                finish()
            }
        }
    }

    private fun startConfig() {
        nonce1 = (1..999_999).random()
        nonce2 = nonce1 + 1
        stage = 1
        enqueue { writeToRadio(MeshFrames.wantConfig(nonce1), report = false) }
        enqueue { readFromRadio() }
    }

    fun onConfigComplete(id: Int) {
        handler.post {
            when {
                stage == 1 && id == nonce1 -> {
                    stage = 2
                    enqueue { writeToRadio(MeshFrames.heartbeat(), report = false) }
                    enqueue { writeToRadio(MeshFrames.wantConfig(nonce2), report = false) }
                    enqueue { readFromRadio() }
                }
                stage == 2 && id == nonce2 -> {
                    stage = 3
                    reconnectAttempt = 0
                    onState(LinkState.Live(label, ""))
                    armHeartbeat()
                    armDrain()
                    requestDrain()
                }
            }
        }
    }

    fun rename(nodeId: String, longName: String) {
        handler.post {
            if (longName.isNotBlank()) label = longName
            if (stage == 3) onState(LinkState.Live(label, nodeId))
        }
    }

    private fun onRead(value: ByteArray, status: Int) {
        val bytes = value.copyOf()
        if (!readOpen) {
            if (status == BluetoothGatt.GATT_SUCCESS && bytes.isNotEmpty()) {
                deliver(bytes)
                requestDrain()
            }
            return
        }
        readOpen = false
        readToken += 1
        finish()
        if (status != BluetoothGatt.GATT_SUCCESS) {
            handler.postDelayed({ if (!closed) requestDrain() }, 250)
            return
        }
        if (bytes.isEmpty()) return
        deliver(bytes)
        requestDrain()
    }

    private fun deliver(bytes: ByteArray) {
        try {
            onFrame(bytes)
        } catch (_: RuntimeException) {
        }
    }

    @Suppress("DEPRECATION")
    private fun held(characteristic: BluetoothGattCharacteristic): ByteArray {
        return characteristic.value?.copyOf() ?: ByteArray(0)
    }

    private fun readFromRadio() {
        val link = gatt
        val incoming = fromRadio
        if (link == null || incoming == null || closed) {
            finish()
            return
        }
        val token = readToken + 1
        readToken = token
        readOpen = true
        @Suppress("DEPRECATION")
        val started = link.readCharacteristic(incoming)
        if (!started) {
            readOpen = false
            finish()
            handler.postDelayed({ if (!closed) requestDrain() }, 250)
            return
        }
        handler.postDelayed({
            if (readToken != token || !readOpen) return@postDelayed
            readOpen = false
            finish()
            handler.postDelayed({ if (!closed) requestDrain() }, 400)
        }, 1_200)
    }

    private fun requestDrain() {
        if (closed || fromRadio == null) return
        drainWanted = true
        if (!busy) {
            drainWanted = false
            ops.addFirst { readFromRadio() }
            pump()
        }
    }

    private fun armDrain() {
        if (drainArmed) return
        drainArmed = true
        handler.postDelayed(drainTick, 400)
    }

    private val drainTick = object : Runnable {
        override fun run() {
            if (closed || stage != 3) {
                drainArmed = false
                return
            }
            requestDrain()
            // Plus serré que 1 s : les ACK PC↔Android passent par FromRadio.
            handler.postDelayed(this, 500)
        }
    }

    private fun scheduleReconnect() {
        if (reconnectScheduled || !allowReconnect || lastDevice == null) return
        reconnectScheduled = true
        val delay = (1_000L shl reconnectAttempt.coerceIn(0, 4)).coerceAtMost(20_000L)
        reconnectAttempt += 1
        handler.postDelayed({
            reconnectScheduled = false
            if (!allowReconnect) return@postDelayed
            val device = lastDevice ?: return@postDelayed
            closed = false
            stage = 0
            toRadio = null
            fromRadio = null
            busy = false
            ops.clear()
            onState(LinkState.Connecting(I18n.t(R.string.status_mesh_resuming, label)))
            gatt = openGatt(device)
        }, delay)
    }

    /** API 26+ : PHY + handler ; API 24–25 : transport LE seulement. */
    private fun openGatt(device: BluetoothDevice): BluetoothGatt {
        return if (Build.VERSION.SDK_INT >= 26) {
            device.connectGatt(
                appContext,
                false,
                callback,
                BluetoothDevice.TRANSPORT_LE,
                BluetoothDevice.PHY_LE_1M,
                handler,
            )
        } else {
            device.connectGatt(
                appContext,
                false,
                callback,
                BluetoothDevice.TRANSPORT_LE,
            )
        }
    }

    private fun writeToRadio(bytes: ByteArray, report: Boolean, attempt: Int = 0) {
        val link = gatt
        val radio = toRadio
        if (link == null || radio == null) {
            if (report) onWriteResult(false)
            finish()
            return
        }
        val epoch = writeEpoch + 1
        writeEpoch = epoch
        writeAwaitingCallback = true
        pendingReport = report
        val started = if (Build.VERSION.SDK_INT >= 33) {
            link.writeCharacteristic(
                radio,
                bytes,
                BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT,
            ) == BluetoothGatt.GATT_SUCCESS
        } else {
            @Suppress("DEPRECATION")
            radio.writeType = BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
            @Suppress("DEPRECATION")
            radio.value = bytes
            @Suppress("DEPRECATION")
            link.writeCharacteristic(radio)
        }
        if (!started) {
            writeAwaitingCallback = false
            if (attempt < 3 && !closed && gatt != null) {
                finish()
                handler.postDelayed({ enqueue { writeToRadio(bytes, report, attempt + 1) } }, 80)
            } else {
                if (report) onWriteResult(false)
                finish()
            }
            return
        }
        handler.postDelayed({
            if (writeEpoch != epoch || !writeAwaitingCallback) return@postDelayed
            writeAwaitingCallback = false
            if (pendingReport) onWriteResult(false)
            pendingReport = false
            finish()
        }, 1_500)
    }

    private fun armHeartbeat() {
        if (heartbeatArmed) return
        heartbeatArmed = true
        handler.postDelayed(heartbeatTick, 15_000)
    }

    private val heartbeatTick = object : Runnable {
        override fun run() {
            if (closed || stage != 3) {
                heartbeatArmed = false
                return
            }
            enqueue { writeToRadio(MeshFrames.heartbeat(), report = false) }
            handler.postDelayed(this, 15_000)
        }
    }

    private fun enqueue(op: () -> Unit) {
        ops.addLast(op)
        pump()
    }

    private fun pump() {
        if (busy) return
        val op = if (ops.isEmpty()) null else ops.removeFirst()
        if (op == null) return
        busy = true
        op()
    }

    private fun finish() {
        busy = false
        if (drainWanted && !closed && fromRadio != null && !readOpen) {
            drainWanted = false
            ops.addFirst { readFromRadio() }
        }
        pump()
    }

    private fun closeGatt(keepClosed: Boolean = true) {
        if (keepClosed) closed = true
        busy = false
        writeAwaitingCallback = false
        pendingReport = false
        writeEpoch += 1
        readOpen = false
        readToken += 1
        drainWanted = false
        heartbeatArmed = false
        drainArmed = false
        ops.clear()
        stage = 0
        val link = gatt
        gatt = null
        toRadio = null
        fromRadio = null
        runCatching { link?.close() }
    }

    private companion object {
        /** Retries BLE bornés (backoff 1/2/4/8 s) avant un Failed définitif. */
        const val MAX_RECONNECT_ATTEMPTS = 4
        val SERVICE: UUID = UUID.fromString("6ba1b218-15a8-461f-9fa8-5dcae273eafd")
        val FROM_RADIO: UUID = UUID.fromString("2c55e69e-4993-11ed-b878-0242ac120002")
        val TO_RADIO: UUID = UUID.fromString("f75c76d2-129e-4dad-a1dd-7866124401e7")
        val FROM_NUM: UUID = UUID.fromString("ed9da18c-a800-4f66-a670-aa7547e34453")
        val CCCD: UUID = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")
    }
}
