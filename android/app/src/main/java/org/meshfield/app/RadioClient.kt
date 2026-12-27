// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.annotation.SuppressLint
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.bluetooth.BluetoothManager
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.meshtastic.proto.Channel
import org.meshtastic.proto.FromRadio
import org.meshtastic.proto.MeshPacket
import org.meshtastic.proto.PortNum
import org.meshtastic.proto.Routing

/** Nœud appairé en BLE, et objets tactiques du port 256. */
@SuppressLint("MissingPermission")
class RadioClient(context: Context) : TelemetryPort, AckPort, InboundFrameListener {
    /** Contexte RX pour [InboundFrames.dispatch] (canal / expéditeur). */
    private var rxChannel = 0
    private var rxFrom = 0
    private var rxPeer = ""
    private var rxPeerId = ""

    private val appContext = context.applicationContext.also { AppLog.init(it) }
    private val prefs = appContext.getSharedPreferences("tactique", Context.MODE_PRIVATE)
    private val store = TacticalStore(appContext)
    private val main = Handler(Looper.getMainLooper())
    private val adapter = appContext.getSystemService(BluetoothManager::class.java)?.adapter
    private val nodesByNum = LinkedHashMap<Int, MeshNode>()
    private val channelsByIndex = LinkedHashMap<Int, RadioChannel>()
    private val channelKeys = LinkedHashMap<Int, ChannelKey>()
    private var selfNum = 0
    private var selfId = ""
    private var tacticalChannel = 0
    private val sync = TacticalSync()
    private val peers = PeerSyncBook()
    private val channelHearers = HashMap<Int, HashSet<Int>>()

    private val _found = MutableStateFlow<List<FoundRadio>>(emptyList())
    private val _link = MutableStateFlow<LinkState>(LinkState.Off)
    private val _nodes = MutableStateFlow<List<MeshNode>>(emptyList())
    private val _channels = MutableStateFlow<List<RadioChannel>>(emptyList())
    private val _objects = MutableStateFlow(store.all())
    private val _notice = MutableStateFlow("")
    private val _messages = MutableStateFlow<List<ChatLine>>(emptyList())
    private val _alertKey = MutableStateFlow<String?>(null)
    private val _inboundAlert = MutableStateFlow<InboundTacticalAlert?>(null)
    private val _pulseNode = MutableStateFlow<Int?>(null)
    private val _fetchLine = MutableStateFlow("")
    private val _peerSent = MutableStateFlow<Map<String, String>>(emptyMap())
    private val _peerReceived = MutableStateFlow<Map<String, String>>(emptyMap())
    private val _campaigns = MutableStateFlow<List<Campaign>>(emptyList())
    private val _activeCampaign = MutableStateFlow(store.ensureDefaultCampaign())
    private val _campaignPrompt = MutableStateFlow<CampaignPrompt?>(null)
    private var fetch: FetchSession? = null
    private val join = JoinCatchup()
    private var joinPayload: ByteArray? = null
    private val clearAlert = Runnable { _alertKey.value = null }
    private val clearPulse = Runnable { _pulseNode.value = null }
    /** wantAck mesh : id paquet → libellé TX (corrélation ACK/NAK ROUTING). */
    private val awaitingMesh = LinkedHashMap<Int, String>()
    /** Dédup RX mesh (PRIVATE_APP / texte) : id paquet → ordre d'arrivée. */
    private val seenMesh = LinkedHashMap<Int, Boolean>()
    /** Frames inventaire restantes (1 par tic ~5 s). */
    private val inventoryRest = ArrayDeque<ByteArray>()
    /** ACK applicatifs en file (1 par tic — pas de rafale LoRa). */
    private val ackRest = ArrayDeque<Pair<ByteArray, Int>>()
    /**
     * Annonce campagne `0x09` en attente (quota) — prioritaire sur inventaire.
     * Sans ça le pair garde un mapping périmé et accepte nos objets à tort.
     */
    private var pendingCampaignAnnounce: ByteArray? = null
    /** Digest/inventaire à envoyer dès que l'annonce campagne a réussi. */
    private var pendingInventoryAfterAnnounce = false
    /** Inventaire issu d'une divergence truth (pauvre), à rejouer si quota au moment du pull. */
    private var pendingTruthPull = false
    /** Offer 0x05 à rejouer si quota au moment du TX. */
    private var pendingOfferPayload: ByteArray? = null
    private var pendingOfferChannel: Int = 0
    private var pendingOfferReason: String = "offer"
    /** Demande de sync explicite (since, canal) reçue pendant un transfert — traitée au prochain tic libre. */
    private var pendingSyncReq: Pair<Long, Int>? = null
    /** Dernière campagne annoncée par nœud (id mesh string). */
    private val peerCampaign = HashMap<String, String>()
    /** Anti-rafale inventaire / push / pull après digest divergent (elapsedRealtime par pair). */
    private val truthMismatchAt = HashMap<String, Long>()
    /** Offer voisin → s'abstenir de push catch-up jusqu'à cette échéance. */
    private var foreignOfferUntil = 0L
    private val truthPushRunnable = Runnable {
        runTruthPushCatchup(pendingTruthPushPeer, pendingTruthPushRemoteCrc)
    }
    private var pendingTruthPushPeer = ""
    private var pendingTruthPushRemoteCrc = 0L
    private var truthPushRetries = 0
    /** Inventaire de divergence (tailles égales, CRC ≠) différé sur quota — retenté au tic. */
    private var pendingInventoryMismatch = false
    /** Prochain créneau télémétrie nœud (elapsedRealtime). */
    private var nextNodeStatusAt = 0L
    /** Empreinte du dernier node_status émis (skip si inchangé). */
    private var lastNodeStatusSig = ""
    private val phoneGps = PhoneGps(appContext) {
        main.post { refreshNodes() }
    }

    val found: StateFlow<List<FoundRadio>> = _found.asStateFlow()
    val link: StateFlow<LinkState> = _link.asStateFlow()
    val nodes: StateFlow<List<MeshNode>> = _nodes.asStateFlow()
    val channels: StateFlow<List<RadioChannel>> = _channels.asStateFlow()
    val objects: StateFlow<List<TacticalObject>> = _objects.asStateFlow()
    val notice: StateFlow<String> = _notice.asStateFlow()
    val messages: StateFlow<List<ChatLine>> = _messages.asStateFlow()
    val alertKey: StateFlow<String?> = _alertKey.asStateFlow()
    val inboundAlert: StateFlow<InboundTacticalAlert?> = _inboundAlert.asStateFlow()
    val pulseNode: StateFlow<Int?> = _pulseNode.asStateFlow()
    val fetchLine: StateFlow<String> = _fetchLine.asStateFlow()
    val peerSent: StateFlow<Map<String, String>> = _peerSent.asStateFlow()
    val peerReceived: StateFlow<Map<String, String>> = _peerReceived.asStateFlow()
    private val _peerTruth = MutableStateFlow<Map<String, String>>(emptyMap())
    val peerTruth: StateFlow<Map<String, String>> = _peerTruth.asStateFlow()
    private val _meshAlign = MutableStateFlow("" to "")
    /** Libellé + tooltip bandeau : alignement mesh global. */
    val meshAlign: StateFlow<Pair<String, String>> = _meshAlign.asStateFlow()
    private val _syncIgnore = MutableStateFlow(store.syncIgnore())
    /** Nœuds exclus du verdict sync canal (éteints / hors mission). */
    val syncIgnore: StateFlow<Set<String>> = _syncIgnore.asStateFlow()
    val campaigns: StateFlow<List<Campaign>> = _campaigns.asStateFlow()
    val activeCampaign: StateFlow<Campaign> = _activeCampaign.asStateFlow()
    val campaignPrompt: StateFlow<CampaignPrompt?> = _campaignPrompt.asStateFlow()
    /** Rétrocompat : Envoyé seul. */
    val peerSync: StateFlow<Map<String, String>> = peerSent
    val rememberedAddress: String? get() = prefs.getString(KEY_ADDRESS, null)

    init {
        I18n.init(appContext)
        // Libellés localisés posés après I18n.init (les initialiseurs de propriétés tournent avant).
        _channels.value = listOf(RadioChannel(0, I18n.t(R.string.channel_label_primary, 0)))
        _meshAlign.value = I18n.t(R.string.mesh_align_idle) to ""
        // Mapping pair → campagne persisté : sans lui, le filtre RX strict jetterait
        // les objets reçus après un redémarrage (campagne pair « inconnue »).
        prefs.getStringSet(KEY_PEER_CAMPAIGNS, emptySet())?.forEach { entry ->
            val sep = entry.indexOf('=')
            if (sep > 0) peerCampaign[entry.substring(0, sep)] = entry.substring(sep + 1)
        }
        refreshCampaigns()
    }

    /** Mémorise le mapping pair → campagne en mémoire + prefs (survit au restart). */
    private fun putPeerCampaign(nodeId: String, campaignId: String) {
        if (nodeId.isEmpty() || campaignId.isEmpty()) return
        peerCampaign[nodeId] = campaignId
        val entries = prefs.getStringSet(KEY_PEER_CAMPAIGNS, emptySet())?.toMutableSet() ?: mutableSetOf()
        entries.removeAll { it.substringBefore('=') == nodeId }
        entries.add("$nodeId=$campaignId")
        prefs.edit().putStringSet(KEY_PEER_CAMPAIGNS, entries).apply()
    }

    /** Oui = compte pour pastille sync canal ; Non = ignoré. */
    fun setSyncExpect(nodeId: String, expected: Boolean) {
        val id = nodeId.trim()
        if (id.isEmpty()) return
        val ignored = !expected
        store.setSyncIgnore(id, ignored)
        val next = _syncIgnore.value.toMutableSet()
        if (ignored) next.add(id) else next.remove(id)
        _syncIgnore.value = next
        publishPeerSync()
    }

    fun toggleSyncExpect(nodeId: String) {
        val id = nodeId.trim()
        if (id.isEmpty()) return
        // Si ignoré → réactiver (attendu) ; sinon → ignorer.
        setSyncExpect(id, expected = id in _syncIgnore.value)
    }

    private val session = BleSession(
        appContext,
        onFrame = ::onFrame,
        onState = { state -> main.post { publishLink(state) } },
        onWriteResult = { ok ->
            main.post {
                if (!ok) {
                    AppLog.w("ble", "Écriture ToRadio refusée / timeout (ACK ou objet peut être perdu)")
                    _notice.value = I18n.t(R.string.notice_tx_rejected)
                }
            }
        },
    )

    fun bluetoothReady(): Boolean = adapter?.isEnabled == true

    fun startScan() {
        val scanner = adapter?.bluetoothLeScanner
        if (scanner == null) {
            _notice.value = I18n.t(R.string.notice_bluetooth_enable)
            return
        }
        // API 24–30 : le scan BLE exige la localisation système active.
        if (Build.VERSION.SDK_INT < 31 && !isSystemLocationEnabled()) {
            _notice.value = I18n.t(R.string.notice_location_for_ble)
            return
        }
        _found.value = emptyList()
        _link.value = LinkState.Scanning
        val settings = ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build()
        runCatching { scanner.startScan(null, settings, scanCallback) }
            .onFailure { _notice.value = I18n.t(R.string.notice_scan_failed) }
        main.postDelayed({
            runCatching { scanner.stopScan(scanCallback) }
            if (_link.value is LinkState.Scanning) _link.value = LinkState.Off
        }, 12_000)
    }

    /** Localisation appareil (pas permission app) — requise pour le scan BLE avant API 31. */
    fun isSystemLocationEnabled(): Boolean {
        val manager = appContext.getSystemService(android.location.LocationManager::class.java)
            ?: return false
        return if (Build.VERSION.SDK_INT >= 28) {
            manager.isLocationEnabled
        } else {
            @Suppress("DEPRECATION")
            android.provider.Settings.Secure.getInt(
                appContext.contentResolver,
                android.provider.Settings.Secure.LOCATION_MODE,
                android.provider.Settings.Secure.LOCATION_MODE_OFF,
            ) != android.provider.Settings.Secure.LOCATION_MODE_OFF
        }
    }

    fun stopScan() {
        runCatching { adapter?.bluetoothLeScanner?.stopScan(scanCallback) }
        if (_link.value is LinkState.Scanning) _link.value = LinkState.Off
    }

    fun connect(address: String, name: String) {
        val device = runCatching { adapter?.getRemoteDevice(address) }.getOrNull()
        if (device == null) {
            AppLog.w("link", "Connexion BLE impossible : nœud introuvable ($address)")
            _notice.value = I18n.t(R.string.notice_node_not_found)
            return
        }
        stopScan()
        nodesByNum.clear()
        channelsByIndex.clear()
        channelKeys.clear()
        channelHearers.clear()
        peers.clear()
        selfNum = 0
        selfId = ""
        _nodes.value = emptyList()
        _peerSent.value = emptyMap()
        _peerReceived.value = emptyMap()
        _peerTruth.value = emptyMap()
        _meshAlign.value = I18n.t(R.string.mesh_align_idle) to ""
        truthMismatchAt.clear()
        foreignOfferUntil = 0L
        main.removeCallbacks(truthPushRunnable)
        pendingTruthPushPeer = ""
        pendingTruthPushRemoteCrc = 0L
        prefs.edit().putString(KEY_ADDRESS, address).putString(KEY_NAME, name).apply()
        AppLog.i("link", "Connexion BLE → $address (${name.ifBlank { "?" }})")
        session.connect(device, name)
    }

    fun setActiveChannel(index: Int) {
        tacticalChannel = index.coerceAtLeast(0)
        // Les renvois en file suivent le canal actif (plus de renvois sur l'ancien canal).
        sync.remapChannel(tacticalChannel)
        main.post { refreshNodes() }
    }

    fun connectRemembered() {
        val address = rememberedAddress ?: return
        // Ne pas casser un lien déjà établi ou en cours (recréation d'activité au
        // retour d'une autre app) : connect() réinitialiserait tout l'état de sync.
        val state = _link.value
        if (state is LinkState.Live || state is LinkState.Connecting) return
        connect(address, prefs.getString(KEY_NAME, "").orEmpty())
    }

    fun disconnect() {
        AppLog.i("link", "Déconnexion BLE demandée")
        session.disconnect()
    }

    fun close() {
        main.removeCallbacks(syncTick)
        main.removeCallbacks(clearAlert)
        main.removeCallbacks(clearPulse)
        phoneGps.stop()
        session.disconnect()
        session.close()
        RadioLinkService.stop(appContext)
    }

    /** Démarre le GPS téléphone (repli règle 13) si la permission fine est accordée. */
    fun ensurePhoneGps() {
        phoneGps.start()
        refreshNodes()
    }

    private fun raiseAlert(item: TacticalObject, from: Int, notify: Boolean) {
        _alertKey.value = "${item.kind}:${item.objectId}"
        main.removeCallbacks(clearAlert)
        main.postDelayed(clearAlert, 9_000)
        if (!notify) return
        val who = item.author.ifBlank { nodesByNum[from]?.shortName ?: nodeIdOf(from) }
        _inboundAlert.value = InboundTacticalAlert(
            kind = item.kind,
            objectId = item.objectId,
            author = who,
            note = item.note,
            token = SystemClock.elapsedRealtime(),
        )
        notifyArrival(item, from)
    }

    private fun notifyArrival(item: TacticalObject, from: Int) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(appContext, android.Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            return
        }
        val manager = appContext.getSystemService(NotificationManager::class.java) ?: return
        if (Build.VERSION.SDK_INT >= 26) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                I18n.t(R.string.notification_channel_positions),
                NotificationManager.IMPORTANCE_HIGH,
            )
            channel.description = I18n.t(R.string.notification_channel_positions_desc)
            manager.createNotificationChannel(channel)
        }
        val word = kindWord(item.kind)
        val who = item.author.ifBlank { nodesByNum[from]?.shortName ?: nodeIdOf(from) }
        val detail = listOf(who, item.note).filter { it.isNotBlank() }.joinToString(" · ")
        val open = PendingIntent.getActivity(
            appContext,
            0,
            Intent(appContext, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = NotificationCompat.Builder(appContext, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_alert)
            .setContentTitle(I18n.t(R.string.notification_position_title, word, item.objectId))
            .setContentText(detail.ifBlank { I18n.t(R.string.notification_position_default) })
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(open)
            .build()
        manager.notify((item.kind.hashCode() * 31) xor item.objectId, notification)
    }

    private fun notifyMessage(who: String, text: String) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(appContext, android.Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            return
        }
        val manager = appContext.getSystemService(NotificationManager::class.java) ?: return
        if (Build.VERSION.SDK_INT >= 26) {
            val channel = NotificationChannel(
                MESSAGE_CHANNEL,
                I18n.t(R.string.notification_channel_messages),
                NotificationManager.IMPORTANCE_HIGH,
            )
            channel.description = I18n.t(R.string.notification_channel_messages_desc)
            manager.createNotificationChannel(channel)
        }
        val open = PendingIntent.getActivity(
            appContext,
            1,
            Intent(appContext, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = NotificationCompat.Builder(appContext, MESSAGE_CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_alert)
            .setContentTitle(who)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(open)
            .build()
        manager.notify(who.hashCode() xor text.hashCode(), notification)
    }

    /**
     * Mint a v2 object id (node16 << 8 | counter, counter persisted per campaign).
     * Uses the live node number when known, else the persisted last-known one,
     * else a persisted random prefix until the first connection.
     */
    fun nextId(kind: String): Int = store.mintId(currentNode16())

    private fun currentNode16(): Int {
        if (selfNum != 0) return selfNum and 0xFFFF
        var last = prefs.getInt(KEY_LAST_NODE16, 0)
        if (last == 0) {
            last = kotlin.random.Random.Default.nextInt(1, 0x10000)
            prefs.edit().putInt(KEY_LAST_NODE16, last).apply()
            AppLog.w("sync", "Node number unknown — minting ids with random prefix $last until first connection")
        }
        return last
    }

    private fun refreshCampaigns() {
        val active = store.ensureDefaultCampaign()
        _activeCampaign.value = active
        _campaigns.value = store.listCampaigns()
    }

    fun createCampaign(name: String) {
        val created = store.createCampaign(name)
        activateCampaign(created.id, created.name, announce = true)
    }

    fun selectCampaign(id: String) {
        val row = _campaigns.value.firstOrNull { it.id == id } ?: return
        if (row.id == _activeCampaign.value.id) return
        activateCampaign(row.id, row.name, announce = true)
    }

    fun announceCampaign() {
        val active = store.ensureDefaultCampaign()
        if (_link.value !is LinkState.Live) {
            _notice.value = I18n.t(R.string.notice_share_campaign)
            return
        }
        queueCampaignAnnounce(
            TacticalCodec.encodeCampaign(active.id, active.name),
            inventoryAfter = false,
        )
        _notice.value = I18n.t(R.string.notice_campaign_announced, I18n.campaignLabel(active.name))
    }

    fun deleteActiveCampaign() {
        val active = _activeCampaign.value
        val removedName = active.name
        val removedId = active.id
        inventoryRest.clear()
        awaitingMesh.clear()
        sync.clearOutbound()
        fetch = null
        peers.markEmpty()
        join.clear()
        joinPayload = null
        val next = store.deleteCampaign(removedId)
        refreshCampaigns()
        refreshObjects()
        publishPeerSync()
        _fetchLine.value = ""
        _notice.value = I18n.t(
            R.string.notice_campaign_deleted,
            I18n.campaignLabel(removedName),
            I18n.campaignLabel(next.name),
        )
        AppLog.i("sync", "Campagne effacée $removedName ($removedId) → ${next.name} (${next.id})")
        if (_link.value is LinkState.Live) {
            sync.armInventory(SystemClock.elapsedRealtime(), 20_000L)
            queueCampaignAnnounce(
                TacticalCodec.encodeCampaign(next.id, next.name),
                inventoryAfter = true,
            )
        }
    }

    fun acceptCampaignPrompt() {
        val prompt = _campaignPrompt.value ?: return
        _campaignPrompt.value = null
        activateCampaign(prompt.campaign.id, prompt.campaign.name, announce = false, joinRecover = true)
    }

    fun dismissCampaignPrompt() {
        _campaignPrompt.value = null
    }

    private fun activateCampaign(id: String, name: String, announce: Boolean, joinRecover: Boolean = false) {
        // Stop TX de la vue précédente — objets des autres campagnes restent en base.
        inventoryRest.clear()
        awaitingMesh.clear()
        sync.clearOutbound()
        fetch = null
        peers.markEmpty()
        join.clear()
        joinPayload = null
        val switched = store.setActiveCampaign(id, name, raz = true)
        refreshCampaigns()
        refreshObjects()
        publishPeerSync()
        _fetchLine.value = ""
        val shown = _objects.value.size
        _notice.value = I18n.t(
            R.string.notice_campaign_active,
            I18n.campaignLabel(switched.name),
            shown,
        )
        AppLog.i("sync", "Campagne active → ${switched.name} (${switched.id}) objets=$shown")
        if (joinRecover) {
            scheduleJoinRecovery(switched.id, switched.name)
        } else if (_link.value is LinkState.Live) {
            sync.armInventory(SystemClock.elapsedRealtime(), 20_000L)
            if (announce) {
                // Annonce AVANT inventaire : sinon quota mange le 0x09 et le pair
                // garde l'ancienne campagne → accepte nos objets à tort.
                queueCampaignAnnounce(
                    TacticalCodec.encodeCampaign(switched.id, switched.name),
                    inventoryAfter = true,
                )
            } else {
                sendTruth(reason = "campaign_switch")
            }
        }
    }

    /**
     * Tente l'annonce campagne immédiatement ; si quota → file prioritaire au tic.
     * @param inventoryAfter enchaîner un digest (puis inventaire si divergence) dès l'annonce.
     */
    private fun queueCampaignAnnounce(payload: ByteArray, inventoryAfter: Boolean) {
        pendingInventoryAfterAnnounce = inventoryAfter || pendingInventoryAfterAnnounce
        val now = SystemClock.elapsedRealtime()
        if (_link.value is LinkState.Live && sync.canEmit(now)) {
            if (emitTactical(payload, tacticalChannel, reason = "campaign_switch")) {
                pendingCampaignAnnounce = null
                if (pendingInventoryAfterAnnounce) {
                    pendingInventoryAfterAnnounce = false
                    // Inventaire au prochain créneau quota (noteTx vient d'être posé).
                    sync.armInventory(now, 0L)
                }
                return
            }
        }
        pendingCampaignAnnounce = payload
        AppLog.i("sync", "Annonce campagne différée (quota) — prioritaire au prochain tic")
    }

    private fun txBlockNotice(): String {
        val now = SystemClock.elapsedRealtime()
        val state = sync.saturationState(now)
        val rem = (
            if (state == RadioQuota.SATURATION_HELD) sync.txHoldRemaining(now)
            else sync.txIntervalRemaining(now)
            ) / 1000L
        return if (state == RadioQuota.SATURATION_HELD) {
            I18n.t(R.string.notice_duty_cycle_hold, rem.toInt())
        } else {
            I18n.t(R.string.notice_quota_deferred, rem.toInt())
        }
    }

    /** Annonce (pour que le pair accepte le sync), puis récupération au tic suivant. */
    private fun scheduleJoinRecovery(campaignId: String, name: String) {
        sync.armInventory(SystemClock.elapsedRealtime(), 20_000L)
        joinPayload = TacticalCodec.encodeCampaign(campaignId, name)
        val decision = join.onAccept(_link.value is LinkState.Live, sync.canEmit(SystemClock.elapsedRealtime()))
        if (decision == "offline") {
            val notice = I18n.t(R.string.notice_fetch_impossible)
            _fetchLine.value = notice
            _notice.value = notice
            AppLog.i("sync", "Rejoindre : récupération impossible, radio coupée")
            return
        }
        if (decision == "deferred") {
            val notice = txBlockNotice()
            _fetchLine.value = notice
            _notice.value = notice
            AppLog.i("sync", "Rejoindre : annonce différée (quota) — $notice")
            return
        }
        if (!emitTactical(joinPayload!!, tacticalChannel, reason = "campaign_join")) {
            join.reopenAnnounce()
            val notice = txBlockNotice()
            _fetchLine.value = notice
            _notice.value = notice
            AppLog.i("sync", "Rejoindre : annonce refusée (quota) — $notice")
            return
        }
        AppLog.i("sync", "Rejoindre : annonce envoyée, récupération au prochain tic")
    }

    /**
     * @param allowUnknown campagne pas encore annoncée → sync_req seulement.
     * Inventaire heal et objets : strict (connue + identique). Mapping via 0x09
     * ou truth concordant (évite de jeter les objets si l'annonce a sauté le quota).
     */
    private fun peerOnActiveCampaign(nodeId: String, allowUnknown: Boolean = false): Boolean {
        val activeId = _activeCampaign.value.id
        if (activeId.isEmpty() || nodeId.isEmpty()) return false
        val known = peerCampaign[nodeId] ?: return allowUnknown
        return known == activeId
    }

    fun hide(kind: String, objectId: Int) {
        val item = store.all(true).firstOrNull { it.kind == kind && it.objectId == objectId && !it.deleted } ?: return
        val crc = runCatching { TacticalCodec.crc32(TacticalCodec.encodeStored(item)) }.getOrNull() ?: return
        store.hide(listOf(HiddenMark(kind, objectId, crc)))
        broadcastTombstone(kind, objectId, immediate = true)
        peers.wipeTruth()
        peers.realignOutbound(store.all(true))
        publishPeerSync()
        refreshObjects()
    }

    fun hideAll() {
        val rows = store.all().mapNotNull { item ->
            val crc = runCatching { TacticalCodec.crc32(TacticalCodec.encodeStored(item)) }.getOrNull() ?: return@mapNotNull null
            HiddenMark(item.kind, item.objectId, crc)
        }
        if (rows.isNotEmpty()) store.hide(rows)
        // Pas de rafale : 1er tombstone tout de suite, le reste via le tic retry (~5 s).
        rows.forEachIndexed { index, row ->
            broadcastTombstone(row.kind, row.objectId, immediate = index == 0)
        }
        peers.markEmpty()
        publishPeerSync()
        refreshObjects()
    }

    private fun broadcastTombstone(kind: String, objectId: Int, immediate: Boolean = true) {
        val tomb = store.all(true).firstOrNull { it.kind == kind && it.objectId == objectId && it.deleted } ?: return
        val payload = runCatching { TacticalCodec.encodeStored(tomb) }.getOrNull() ?: return
        sync.drop(kind, objectId)
        val now = SystemClock.elapsedRealtime()
        val live = _link.value is LinkState.Live
        val sendNow = live && immediate && sync.canEmit(now)
        sync.track(kind, objectId, payload, tacticalChannel, sendNow, now)
        if (sendNow) emitTactical(payload, tacticalChannel, reason = "tombstone")
    }

    fun recover() {
        if (_link.value !is LinkState.Live) {
            join.noteRecoverSent()
            val notice = I18n.t(R.string.notice_fetch_impossible)
            _fetchLine.value = notice
            _notice.value = notice
            return
        }
        val now = SystemClock.elapsedRealtime()
        if (!sync.canEmit(now)) {
            join.deferRecover()
            val notice = txBlockNotice()
            _fetchLine.value = notice
            _notice.value = notice
            AppLog.i("sync", "Récupérer refusé (quota) — $notice")
            return
        }
        // 1) Lever masques + ôter tombstones locaux (sinon LWW refuse le vivant du pair).
        // 2) sync_req(0) = tout redemander (last_sync coupe le catch-up).
        // 3) Inventaire au prochain tic (~5 s) — un seul paquet immédiat.
        store.clearHidden()
        for ((kind, objectId) in store.purgeDeleted()) {
            sync.drop(kind, objectId)
        }
        val sent = emitTactical(TacticalCodec.encodeSync(0), tacticalChannel, reason = "recover_sync")
        if (!sent) {
            join.deferRecover()
            val notice = txBlockNotice()
            _fetchLine.value = notice
            _notice.value = notice
            AppLog.i("sync", "Récupérer refusé (quota) — $notice")
            return
        }
        join.noteRecoverSent()
        val peersKnown = knownPeers()
        fetch = FetchSession(peersKnown, SystemClock.elapsedRealtime())
        peers.noteFetchStart(peersKnown.map { it.first })
        publishPeerSync()
        sync.armInventory(SystemClock.elapsedRealtime(), 5_000)
        refreshObjects()
        refreshFetch()
        _notice.value = I18n.t(R.string.notice_recover_started)
        AppLog.i("sync", "Récupérer → sync_req since=0 + inventaire dans 5 s")
    }

    private fun myShort(): String {
        return nodesByNum[selfNum]?.shortName?.take(TacticalCodec.SHORT_MAX).orEmpty()
    }

    private fun noteChannelPresence(channel: Int, from: Int) {
        if (from == 0 || (selfNum != 0 && from == selfNum)) return
        channelHearers.getOrPut(channel) { HashSet() }.add(from)
    }

    private fun onActiveChannel(channel: Int): Boolean = channel == tacticalChannel

    /**
     * `MeshPacket.channel` = hash RF (souvent) ou index local. Voir [ChannelCrypto.resolveIndex].
     */
    private fun channelIndexOf(raw: Int): Int = ChannelCrypto.resolveIndex(raw, channelKeys)

    private fun knownPeers(): List<Pair<String, String>> {
        val members = channelHearers[tacticalChannel].orEmpty()
        return nodesByNum.values
            .filter { !it.self && it.nodeId.isNotBlank() && it.nodeId != selfId }
            .filter { it.num in members }
            .map { it.nodeId to it.shortName.take(TacticalCodec.SHORT_MAX) }
    }

    private fun localTruthDigest(): TruthDigest? {
        val campaignId = _activeCampaign.value.id.trim()
        if (campaignId.isBlank()) return null
        return runCatching {
            TacticalCodec.truthDigestFromObjects(campaignId, store.all(true))
        }.getOrNull()
    }

    private fun sendTruth(reason: String = "truth_probe") {
        if (_link.value !is LinkState.Live) return
        val now = SystemClock.elapsedRealtime()
        if (!sync.canEmit(now)) {
            val state = sync.saturationState(now)
            val rem = (
                if (state == RadioQuota.SATURATION_HELD) sync.txHoldRemaining(now)
                else sync.txIntervalRemaining(now)
                ) / 1000L
            val why = if (state == RadioQuota.SATURATION_HELD) "duty_hold" else "quota_wait"
            AppLog.i(
                "sync",
                "TX truth omis ($why remaining=${rem}s profile=${sync.radioProfile().label}) why=$reason",
            )
            return
        }
        val digest = localTruthDigest() ?: return
        rememberTruthSnapshot(digest)
        val payload = runCatching { TacticalCodec.encodeTruthDigest(digest) }.getOrNull() ?: return
        AppLog.i(
            "sync",
            "TX tactique truth alive=${digest.aliveCount} tomb=${digest.tombCount} " +
                "crc=${digest.setCrc.toString(16).padStart(8, '0')} why=$reason ch=$tacticalChannel",
        )
        emitTactical(payload, tacticalChannel, reason = reason)
    }

    private fun rememberTruthSnapshot(digest: TruthDigest? = null) {
        val dig = digest ?: localTruthDigest() ?: return
        val campaignId = dig.campaignId.trim()
        if (campaignId.isEmpty()) return
        val fps = runCatching { TacticalCodec.livingFingerprints(store.all(true)) }.getOrNull() ?: return
        store.saveTruthSnapshot(campaignId, dig.setCrc, fps)
    }

    private fun truthMismatchReady(peer: String, action: String): Boolean {
        val now = SystemClock.elapsedRealtime()
        val last = truthMismatchAt[peer] ?: 0L
        if (peer.isNotBlank() && now - last < TacticalCodec.TRUTH_MISMATCH_COOLDOWN_MS) {
            AppLog.i("sync", "Truth $action omis (truth_mismatch_cooldown peer=$peer)")
            return false
        }
        if (peer.isNotBlank()) truthMismatchAt[peer] = now
        return true
    }

    private fun reactTruthDiverged(peer: String, remote: TruthDigest, local: TruthDigest) {
        val action = TacticalCodec.truthDivergenceAction(local.aliveCount, remote.aliveCount)
        AppLog.i(
            "sync",
            "Truth diverged peer=$peer action=$action alive local/remote=${local.aliveCount}/${remote.aliveCount}",
        )
        when (action) {
            "push" -> pushCatchupAfterTruth(peer, remote.setCrc and 0xffffffffL)
            "pull" -> pullSyncAfterTruth(peer)
            else -> escalateInventoryAfterTruth(peer)
        }
    }

    private fun pushJitterMs(): Long {
        val seed = selfId.ifBlank { "local" }
        val slot = seed.hashCode().toLong() and 0xffffffffL
        return slot % TacticalCodec.TRUTH_PUSH_JITTER_MS
    }

    private fun pushCatchupAfterTruth(peer: String, remoteCrc: Long = 0L) {
        if (!truthMismatchReady(peer, "push")) return
        // On planifie toujours : la file catch-up/heal en cours est protégée dans
        // runTruthPushCatchup (replanification bornée), plus de push abandonné ici.
        val delay = pushJitterMs()
        val crc = remoteCrc and 0xffffffffL
        AppLog.i(
            "sync",
            "Truth push catch-up peer=$peer jitter=${delay}ms remote_crc=${crc.toString(16).padStart(8, '0')}",
        )
        pendingTruthPushPeer = peer
        pendingTruthPushRemoteCrc = crc
        truthPushRetries = 0
        main.removeCallbacks(truthPushRunnable)
        main.postDelayed(truthPushRunnable, delay)
    }

    /** Replanifie le push truth en cours (peer/crc dans pendingTruthPush*) avec plafond d'essais. */
    private fun scheduleTruthPushRetry(delayMs: Long) {
        if (truthPushRetries >= MAX_TRUTH_PUSH_RETRIES) {
            AppLog.i("sync", "Truth push abandonné peer=$pendingTruthPushPeer (trop d'essais)")
            return
        }
        truthPushRetries += 1
        AppLog.i(
            "sync",
            "Truth push replanifié peer=$pendingTruthPushPeer essai=$truthPushRetries/$MAX_TRUTH_PUSH_RETRIES dans ${delayMs / 1000}s",
        )
        main.removeCallbacks(truthPushRunnable)
        main.postDelayed(truthPushRunnable, delayMs.coerceAtLeast(500))
    }

    private fun runTruthPushCatchup(peer: String, remoteCrc: Long = 0L) {
        if (_link.value !is LinkState.Live) return
        val now = SystemClock.elapsedRealtime()
        // File catch-up/heal en cours : ne pas la réinitialiser (starvation des derniers
        // objets) — replanification bornée au lieu d'abandonner le push.
        if (sync.hasCatchupInFlight()) {
            AppLog.i("sync", "Truth push différé peer=$peer (transfert en cours)")
            scheduleTruthPushRetry(15_000)
            return
        }
        if (now < foreignOfferUntil) {
            AppLog.i("sync", "Truth push différé peer=$peer (offer voisin pendant jitter)")
            scheduleTruthPushRetry(foreignOfferUntil - now + 1_000)
            return
        }
        truthPushRetries = 0
        val known = store.all(true)
        var source = known
        var mode = "full"
        val crc = remoteCrc and 0xffffffffL
        if (crc != 0L) {
            val delta = store.objectsAfterTruthCrc(crc, known)
            if (delta != null) {
                if (delta.isEmpty()) {
                    AppLog.i(
                        "sync",
                        "Truth push peer=$peer mode=delta gap=0 (snapshot ${crc.toString(16).padStart(8, '0')} déjà couvert)",
                    )
                    publishPeerSync()
                    return
                }
                source = delta
                mode = "delta"
            }
        }
        val replies = sync.catchUp(0L, source, tacticalChannel, now)
        val offer = sync.takeOffer()
        AppLog.i(
            "sync",
            "Truth push peer=$peer mode=$mode gap=${if (mode == "delta") source.size else "all"} " +
                "offer=${offer != null} immédiat=${replies.size} catch-up fileté",
        )
        if (offer != null) {
            if (!emitTactical(offer, tacticalChannel, reason = "truth_push_offer")) {
                pendingOfferPayload = offer
                pendingOfferChannel = tacticalChannel
                pendingOfferReason = "truth_push_offer"
            }
            sync.deferHeal(replies, now)
        } else if (replies.isNotEmpty()) {
            emitTactical(replies[0].first, replies[0].second, reason = "truth_push")
            if (replies.size > 1) sync.deferHeal(replies.drop(1), now)
        }
        publishPeerSync()
    }

    private fun pullSyncAfterTruth(peer: String) {
        if (_link.value !is LinkState.Live) return
        val now = SystemClock.elapsedRealtime()
        // Offer voisin = transfert déjà en cours → ne pas relancer.
        if (now < foreignOfferUntil) {
            AppLog.i(
                "sync",
                "Truth pull omis peer=$peer (offer voisin actif encore ${(foreignOfferUntil - now) / 1000}s)",
            )
            return
        }
        if (!truthMismatchReady(peer, "pull")) return
        AppLog.i("sync", "Truth pull inventory peer=$peer (empreintes → heal riche)")
        if (!sync.canEmit(now)) {
            pendingTruthPull = true
            AppLog.i("sync", "Truth pull inventaire différé (quota) peer=$peer")
            return
        }
        sendInventory(reason = "truth_pull_inventory", pace = true)
    }

    private fun escalateInventoryAfterTruth(peer: String) {
        if (!truthMismatchReady(peer, "inventory")) return
        if (!sync.canEmit(SystemClock.elapsedRealtime())) {
            // Ne pas perdre la réaction de divergence sur quota : différée au prochain tic libre.
            pendingInventoryMismatch = true
            AppLog.i("sync", "Inventaire divergence différé (quota) peer=$peer")
            return
        }
        sendInventory(reason = "truth_mismatch", pace = true)
    }

    private fun sendInventory(reason: String = "inventory", pace: Boolean = true) {
        if (_link.value !is LinkState.Live) return
        val now = SystemClock.elapsedRealtime()
        if (!sync.canEmit(now)) {
            val state = sync.saturationState(now)
            val rem = (
                if (state == RadioQuota.SATURATION_HELD) sync.txHoldRemaining(now)
                else sync.txIntervalRemaining(now)
                ) / 1000L
            val why = if (state == RadioQuota.SATURATION_HELD) "duty_hold" else "quota_wait"
            AppLog.i(
                "sync",
                "TX inventaire omis ($why remaining=${rem}s profile=${sync.radioProfile().label}) why=$reason",
            )
            return
        }
        val items = TacticalCodec.inventoryItems(store.all(true), store.hidden())
        val frames = TacticalCodec.encodeInventory(items)
        AppLog.i(
            "sync",
            "TX tactique inventory count=${items.size} frames=${frames.size} why=$reason ch=$tacticalChannel hop=3",
        )
        if (frames.isEmpty()) return
        if (pace) {
            emitTactical(frames[0], tacticalChannel, reason = reason)
            inventoryRest.clear()
            if (frames.size > 1) inventoryRest.addAll(frames.drop(1))
            return
        }
        for (frame in frames) {
            emitTactical(frame, tacticalChannel, reason = reason)
        }
    }

    private fun rememberMeshTx(packetId: Int, label: String) {
        if (packetId == 0) return
        awaitingMesh[packetId] = label
        while (awaitingMesh.size > 64) {
            val oldest = awaitingMesh.keys.firstOrNull() ?: break
            awaitingMesh.remove(oldest)
        }
    }

    /** True si nouveau ; False si doublon LoRa déjà traité. */
    private fun rememberMeshRx(packetId: Int): Boolean {
        if (packetId == 0) return true
        if (seenMesh.containsKey(packetId)) return false
        seenMesh[packetId] = true
        while (seenMesh.size > 256) {
            val oldest = seenMesh.keys.firstOrNull() ?: break
            seenMesh.remove(oldest)
        }
        return true
    }

    override fun buildDisplayAck(kind: String, objectId: Int, crc: Long, nowMs: Long): ByteArray? {
        return sync.ackFor(kind, objectId, crc, nowMs)
    }

    /**
     * ACK applicatif : émission immédiate (GATT urgent) si le quota le permet,
     * sinon file 1/tic — pas de rafale LoRa sous saturation.
     */
    override fun enqueueDisplayAck(payload: ByteArray, channel: Int) {
        val now = SystemClock.elapsedRealtime()
        if (_link.value is LinkState.Live && sync.canEmit(now) && ackRest.isEmpty()) {
            if (emitTactical(payload, channel, reason = "ack_reply", urgent = true)) {
                return
            }
        }
        // Dédup : même ACK déjà en file → ne pas saturer le tic EU.
        if (ackRest.any { it.first.contentEquals(payload) }) return
        ackRest.addLast(payload to channel)
        while (ackRest.size > 32) ackRest.removeFirst()
    }

    override fun notePeerDisplayAck(kind: String, objectId: Int, crc: Long): Boolean {
        val accepted = sync.onAck(kind, objectId, crc)
        if (accepted) store.rememberDisplay(listOf(Triple(kind, objectId, crc)))
        if (rxPeerId.isNotBlank()) {
            peers.noteAck(rxPeerId, kind, objectId, store.all(true))
            publishPeerSync()
        }
        return accepted
    }

    override fun pollQueuedAck(): Pair<ByteArray, Int>? {
        if (ackRest.isEmpty()) return null
        return ackRest.removeFirst()
    }

    /**
     * Écrit un paquet tactique. Télémétrie `node_status` et ACK affichage :
     * pas de wantAck mesh (évite tempête d'ACK/NAK radio sur EU_868).
     */
    private fun emitTactical(payload: ByteArray, channel: Int, reason: String = "", urgent: Boolean = false): Boolean {
        val now = SystemClock.elapsedRealtime()
        val state = sync.saturationState(now)
        if (state != RadioQuota.SATURATION_OK) {
            val rem = (
                if (state == RadioQuota.SATURATION_HELD) sync.txHoldRemaining(now)
                else sync.txIntervalRemaining(now)
                ) / 1000L
            val why = if (state == RadioQuota.SATURATION_HELD) "duty_hold" else "quota_wait"
            AppLog.i(
                "tx",
                "TX tactique omis ($why remaining=${rem}s profile=${sync.radioProfile().label}) " +
                    "why=${reason.ifBlank { "?" }}",
            )
            return false
        }
        val frame = TacticalCodec.inspect(payload)
        val meshAck = frame !is TacticalFrame.NodeStatus &&
            frame !is TacticalFrame.Ack &&
            reason != "node_status" &&
            reason != "ack_reply"
        val out = MeshFrames.tactical(payload, channel, wantAck = meshAck)
        if (urgent) session.writeUrgent(out.bytes) else session.write(out.bytes)
        sync.noteTx(now)
        val line = AppLog.summarizeTactical(frame, "TX", channel, bytes = payload.size, hop = 3, reason = reason)
        if (meshAck) rememberMeshTx(out.packetId, line)
        val ackLabel = if (meshAck) "wantAck=1" else "wantAck=0"
        AppLog.i("tx", "$line mesh_id=${out.packetId} $ackLabel")
        AppLog.d(
            "tx",
            AppLog.summarizeTactical(frame, "TX", channel, bytes = payload.size, hop = 3, reason = reason, verbose = true) +
                " mesh_id=${out.packetId} $ackLabel",
        )
        return true
    }

    private fun refreshFetch() {
        val session = fetch ?: return
        for ((nodeId, _) in session.known) {
            val offer = session.offers[nodeId] ?: continue
            peers.noteOffer(nodeId, offer.sending, offer.got)
        }
        publishPeerSync()
        val verdict = session.verdict(SystemClock.elapsedRealtime())
        val shown = if (verdict == null) session.line() else "${session.line()} · $verdict"
        _fetchLine.value = shown
        if (verdict != null) {
            fetch = null
            peers.noteFetchDone()
            publishPeerSync()
        }
    }

    fun publish(
        kind: String,
        objectId: Int,
        icon: Int,
        points: List<LatLon>,
        channelIndex: Int,
        note: String,
        uuidHint: String = "",
    ): Boolean {
        val now = System.currentTimeMillis() / 1000
        val previous = store.all(true).firstOrNull { it.kind == kind && it.objectId == objectId }
        val byUuid = uuidHint.trim().takeIf { it.isNotEmpty() }?.let { want ->
            store.all(true).firstOrNull { it.uuid == want }
        }
        val source = previous ?: byUuid
        val ident = uuidHint.trim().ifBlank { null }
            ?: source?.uuid?.ifBlank { null }
            ?: TacticalCodec.newUuid8()
        val created = source?.createdAt?.takeIf { it > 0 } ?: now
        val item = TacticalObject(
            kind, objectId, icon, points, selfId, "out", note.trim(), myShort(),
            uuid = ident, createdAt = created, updatedAt = now, deleted = false,
        )
        val payload = runCatching { TacticalCodec.encodeStored(item) }.getOrElse { error ->
            _notice.value = I18n.tacticalErrorLabel(error, R.string.notice_object_too_large)
            return false
        }
        store.upsert(item)
        tacticalChannel = channelIndex
        sync.remapChannel(channelIndex)
        val mono = SystemClock.elapsedRealtime()
        val blocked = _link.value is LinkState.Live && !sync.canEmit(mono)
        val live = _link.value is LinkState.Live && !blocked
        sync.track(kind, objectId, payload, channelIndex, live, mono)
        peers.wipeTruth()
        peers.realignOutbound(store.all(true))
        publishPeerSync()
        refreshObjects()
        if (!live) {
            _notice.value = if (blocked) {
                val state = sync.saturationState(mono)
                val rem = (
                    if (state == RadioQuota.SATURATION_HELD) sync.txHoldRemaining(mono)
                    else sync.txIntervalRemaining(mono)
                    ) / 1000L
                if (state == RadioQuota.SATURATION_HELD) {
                    I18n.t(R.string.notice_duty_cycle_hold, rem.toInt())
                } else {
                    I18n.t(R.string.notice_quota_deferred, rem.toInt())
                }
            } else {
                I18n.t(R.string.notice_object_saved)
            }
            return true
        }
        emitTactical(payload, channelIndex, reason = "publish")
        _notice.value = I18n.t(R.string.notice_object_pending)
        return true
    }

    fun sendText(text: String, channelIndex: Int, toNum: Int) {
        val body = text.trim()
        if (body.isEmpty()) return
        if (_link.value !is LinkState.Live) {
            _notice.value = I18n.t(R.string.notice_connect_radio_write)
            return
        }
        val direct = toNum != 0
        val destination = if (direct) toNum else 0xffffffff.toInt()
        val channel = if (direct) 0 else channelIndex
        val out = MeshFrames.text(body, channel, destination)
        session.write(out.bytes)
        val destLabel = if (direct) nodeIdOf(toNum) else "^all"
        val label =
            "TX Texte ch=$channel dest=$destLabel " +
                "len=${body.toByteArray(Charsets.UTF_8).size} «${AppLog.preview(body)}»"
        rememberMeshTx(out.packetId, label)
        AppLog.i("tx", "$label mesh_id=${out.packetId} wantAck=1")
        val who = if (direct) {
            nodesByNum[toNum]?.shortName ?: nodeIdOf(toNum)
        } else {
            I18n.t(R.string.chat_who_channel, channel)
        }
        rememberLine(ChatLine(mine = true, who = who, text = body, fromNum = if (direct) toNum else 0))
    }

    private fun publishLink(state: LinkState) {
        val current = _link.value
        if (state is LinkState.Live && state.nodeId.isBlank() && current is LinkState.Live) {
            _link.value = current.copy(label = state.label)
            return
        }
        val becameLive = state is LinkState.Live && current !is LinkState.Live
        val leftLive = current is LinkState.Live && state !is LinkState.Live
        _link.value = state
        AppLog.i("link", "État lien → ${state::class.simpleName} ${linkLabel(state)}")
        if (becameLive) {
            val label = when (state) {
                is LinkState.Live -> state.label.ifBlank { state.nodeId }.ifBlank { I18n.t(R.string.ble_node_default) }
                else -> I18n.t(R.string.ble_node_default)
            }
            RadioLinkService.start(appContext, label)
            sync.armInventory(SystemClock.elapsedRealtime(), 15_000)
            val syncPayload = TacticalCodec.encodeSync(store.lastSync())
            emitTactical(syncPayload, tacticalChannel, reason = "connect_sync")
            val active = store.ensureDefaultCampaign()
            // File si connect_sync a consommé le quota.
            queueCampaignAnnounce(
                TacticalCodec.encodeCampaign(active.id, active.name),
                inventoryAfter = false,
            )
            // Inventaire tôt : le PC met à jour Envoyé (ne pas attendre le 1er tic 15 s).
            main.removeCallbacks(connectInventory)
            main.postDelayed(connectInventory, 2_500)
            nextNodeStatusAt = SystemClock.elapsedRealtime() + TacticalCodec.NODE_STATUS_EVERY_MS
            lastNodeStatusSig = ""
            phoneGps.start()
            main.removeCallbacks(syncTick)
            main.postDelayed(syncTick, 5_000)
        } else if (state !is LinkState.Live) {
            if (leftLive) RadioLinkService.stop(appContext)
            awaitingMesh.clear()
            seenMesh.clear()
            inventoryRest.clear()
            ackRest.clear()
            pendingTruthPull = false
            pendingInventoryMismatch = false
            pendingOfferPayload = null
            pendingOfferChannel = 0
            pendingOfferReason = "offer"
            pendingSyncReq = null
            pendingCampaignAnnounce = null
            pendingInventoryAfterAnnounce = false
            join.clear()
            joinPayload = null
            nextNodeStatusAt = 0L
            lastNodeStatusSig = ""
            phoneGps.stop()
            main.removeCallbacks(connectInventory)
            main.removeCallbacks(syncTick)
        }
    }

    private val connectInventory = Runnable {
        if (_link.value is LinkState.Live) {
            sendTruth(reason = "connect_truth")
            sync.armInventory(SystemClock.elapsedRealtime(), TacticalCodec.INVENTORY_EVERY_MS)
        }
    }

    private fun linkLabel(state: LinkState): String = I18n.linkLabel(state)

    private val syncTick = object : Runnable {
        override fun run() {
            if (_link.value !is LinkState.Live) return
            val now = SystemClock.elapsedRealtime()
            // Un seul paquet mesh par tic (~5 s) : ACK / inventaire / retry / heal / node_status.
            val sat = sync.saturationState(now)
            if (sat != RadioQuota.SATURATION_OK) {
                val rem = (
                    if (sat == RadioQuota.SATURATION_HELD) sync.txHoldRemaining(now)
                    else sync.txIntervalRemaining(now)
                    ) / 1000L
                val why = if (sat == RadioQuota.SATURATION_HELD) "duty_hold" else "quota_wait"
                AppLog.i(
                    "sync",
                    "Sync tic why=$why remaining=${rem}s profile=${sync.radioProfile().label}",
                )
            } else {
                val queuedAck = pollQueuedAck()
                val campaignPending = queuedAck == null && pendingCampaignAnnounce != null
                val truthPullPending = queuedAck == null && !campaignPending && pendingTruthPull
                val inventoryMismatchPending = queuedAck == null && !campaignPending && !truthPullPending && pendingInventoryMismatch
                val offerPending = queuedAck == null && !campaignPending && !truthPullPending && !inventoryMismatchPending && pendingOfferPayload != null
                val syncReqReady = queuedAck == null && !campaignPending && !truthPullPending && !inventoryMismatchPending && !offerPending &&
                    pendingSyncReq != null && !sync.hasCatchupInFlight()
                val joinStep =
                    if (queuedAck == null && !campaignPending && !truthPullPending && !inventoryMismatchPending && !offerPending && !syncReqReady) {
                        join.takeNext(true)
                    } else {
                        null
                    }
                when {
                    queuedAck != null -> {
                        emitTactical(queuedAck.first, queuedAck.second, reason = "ack_reply", urgent = true)
                    }
                    campaignPending -> {
                        val payload = pendingCampaignAnnounce!!
                        if (emitTactical(payload, tacticalChannel, reason = "campaign_announce_retry")) {
                            pendingCampaignAnnounce = null
                            AppLog.i("sync", "Sync tic why=campaign_announce_retry")
                            if (pendingInventoryAfterAnnounce) {
                                pendingInventoryAfterAnnounce = false
                                // Inventaire au prochain tic (quota vient d'être consommé).
                                sync.armInventory(now, 0L)
                            }
                        }
                    }
                    truthPullPending -> {
                        if (now < foreignOfferUntil) {
                            AppLog.i(
                                "sync",
                                "Sync tic why=truth_pull_retry · offer voisin — reporté " +
                                    "${(foreignOfferUntil - now) / 1000}s",
                            )
                        } else {
                            pendingTruthPull = false
                            sendInventory(reason = "truth_pull_retry", pace = true)
                            AppLog.i("sync", "Sync tic why=truth_pull_retry · inventaire")
                        }
                    }
                    inventoryMismatchPending -> {
                        pendingInventoryMismatch = false
                        sendInventory(reason = "truth_mismatch_retry", pace = true)
                        AppLog.i("sync", "Sync tic why=inventory_mismatch_retry · inventaire")
                    }
                    offerPending -> {
                        val payload = pendingOfferPayload!!
                        val why = pendingOfferReason
                        if (emitTactical(payload, pendingOfferChannel, reason = "${why}_retry")) {
                            pendingOfferPayload = null
                            pendingOfferChannel = 0
                            pendingOfferReason = "offer"
                            AppLog.i("sync", "Sync tic why=${why}_retry")
                        } else {
                            AppLog.i("sync", "Sync tic why=${why}_retry · quota — reste en file")
                        }
                    }
                    syncReqReady -> {
                        val (since, reqChannel) = pendingSyncReq!!
                        pendingSyncReq = null
                        answerSyncReq(since, reqChannel, now)
                        AppLog.i("sync", "Sync tic why=sync_req_deferred since=$since")
                    }
                    joinStep == "announce" && joinPayload != null -> {
                        if (emitTactical(joinPayload!!, tacticalChannel, reason = "campaign_join")) {
                            AppLog.i("sync", "Sync tic why=campaign_join")
                        } else {
                            join.reopenAnnounce()
                        }
                    }
                    joinStep == "recover" -> recover()
                    inventoryRest.isNotEmpty() -> {
                        emitTactical(inventoryRest.removeFirst(), tacticalChannel, reason = "inventory_rest")
                    }
                    sync.inventoryDue(now) -> sendTruth("truth_probe")
                    else -> {
                        val due = sync.due(now, limit = 1)
                        if (due.isNotEmpty()) {
                            emitTactical(due[0].first, due[0].second, reason = "retry")
                        } else {
                            val heal = sync.healDue(now, limit = 1)
                            if (heal.isNotEmpty()) {
                                emitTactical(heal[0].first, heal[0].second, reason = "heal")
                            } else {
                                val current = fetch
                                if (current != null && current.repeatDue(now)) {
                                    // 2ᵉ sync_req(0) — l'inventaire seul ne soignait pas les direction=in.
                                    emitTactical(
                                        TacticalCodec.encodeSync(0),
                                        tacticalChannel,
                                        reason = "fetch_sync_retry",
                                    )
                                } else if (now >= nextNodeStatusAt) {
                                    nextNodeStatusAt = now + TacticalCodec.NODE_STATUS_EVERY_MS
                                    val status = encodeSelfStatusOrNull()
                                    if (status != null) {
                                        emitTactical(status, tacticalChannel, reason = "node_status")
                                    }
                                }
                            }
                        }
                    }
                }
            }
            refreshFetch()
            refreshObjects()
            publishPeerSync()
            main.postDelayed(this, 5_000)
        }
    }

    private fun refreshObjects() {
        val previous = _objects.value.associate { (it.kind to it.objectId) to it.sync }
        val now = SystemClock.elapsedRealtime()
        val saved = store.displayAcks()
        val fresh = ArrayList<Triple<String, Int, Long>>()
        val next = store.all().map { item ->
            val label = if (item.direction == "out") {
                val live = sync.status(item.kind, item.objectId, now)
                val current = runCatching { TacticalCodec.crc32(TacticalCodec.encodeStored(item)) }.getOrNull()
                val code = rememberedSync(live, saved[item.kind to item.objectId], current)
                if (code == SyncCodes.DISPLAYED && current != null && saved[item.kind to item.objectId] != current) {
                    fresh.add(Triple(item.kind, item.objectId, current))
                }
                code
            } else {
                SyncCodes.RECEIVED
            }
            item.copy(sync = label)
        }
        if (fresh.isNotEmpty()) store.rememberDisplay(fresh)
        _objects.value = next
        val lost = next.lastOrNull {
            it.sync == SyncCodes.UNCONFIRMED && previous[it.kind to it.objectId] != SyncCodes.UNCONFIRMED
        }
        if (lost != null) {
            _notice.value = I18n.t(R.string.notice_object_unconfirmed_slow)
        }
    }

    private fun onFrame(bytes: ByteArray) {
        val frame = runCatching { MeshFrames.parse(bytes) }.getOrNull() ?: return
        frame.config_complete_id?.let { session.onConfigComplete(it) }
        main.post { applyFrame(frame) }
    }

    private fun applyFrame(frame: FromRadio) {
        frame.my_info?.let { info ->
            selfNum = info.my_node_num
            if (selfNum != 0) prefs.edit().putInt(KEY_LAST_NODE16, selfNum and 0xFFFF).apply()
            selfId = nodeIdOf(selfNum)
            main.post {
                refreshNodes()
                val current = _link.value
                if (current is LinkState.Live || current is LinkState.Connecting) {
                    session.rename(selfId, nodesByNum[selfNum]?.longName.orEmpty())
                }
            }
        }
        frame.node_info?.let { info ->
            nodesByNum[info.num] = MeshFrames.nodeFrom(info, selfNum)
            // NodeInfo : primary seulement. Un index secondaire du NodeDB est
            // périmé après swap LongFast↔privé et réinjecterait le mesh public.
            MeshFrames.heardChannel(info.channel, info.num, selfNum)?.takeIf { it == 0 }?.let { heard ->
                noteChannelPresence(heard, info.num)
            }
            main.post {
                refreshNodes()
                if (info.num == selfNum) session.rename(selfId, nodesByNum[selfNum]?.longName.orEmpty())
            }
        }
        frame.config?.lora?.let { lora ->
            val profile = sync.setLocalRadio(lora.region.name, lora.modem_preset.name)
            AppLog.i(
                "sync",
                "Profil radio local ${profile.label} interval=${profile.minTxIntervalMs}ms " +
                    "hold=${profile.dutyHoldMs}ms duty_limited=${profile.dutyLimited}",
            )
        }
        frame.channel?.let { channel -> rememberChannel(channel) }
        frame.rebooted?.let { rebooted ->
            if (rebooted) main.post { _notice.value = I18n.t(R.string.notice_node_rebooted) }
        }
        frame.packet?.let { packet ->
            val meshId = packet.id
            val decoded = packet.decoded
            val direct = decoded?.payload?.toByteArray()
            if (decoded?.portnum != null && decoded.portnum != PortNum.UNKNOWN_APP && direct != null) {
                // Nœud a déjà déchiffré : channel = index local.
                onPacket(
                    decoded.portnum,
                    direct,
                    packet.from,
                    ChannelCrypto.decodedIndex(packet.channel, channelKeys),
                    decoded.request_id ?: 0,
                    meshId,
                )
                return@let
            }
            val opened = openEncrypted(packet)
            if (opened != null) {
                // Déchiffré côté téléphone : packet.channel était le hash RF — on passe l'index.
                onPacket(
                    opened.first.portnum,
                    opened.first.payload?.toByteArray(),
                    packet.from,
                    opened.second,
                    opened.first.request_id ?: 0,
                    meshId,
                )
                return@let
            }
            if ((packet.encrypted?.size ?: 0) > 0) {
                _notice.value = I18n.t(R.string.notice_channel_key_missing)
            }
        }
    }

    private fun touchHeard(from: Int) {
        if (from == 0) return
        val now = System.currentTimeMillis()
        val current = nodesByNum[from]
        if (current != null) {
            nodesByNum[from] = current.copy(lastHeardMs = now)
        } else {
            nodesByNum[from] = MeshNode(
                from,
                nodeIdOf(from),
                nodeIdOf(from),
                nodeIdOf(from).takeLast(4),
                null,
                null,
                from == selfNum,
                now,
            )
        }
        // Publier tout de suite (waypoint / texto = voisin vivant → Contact à jour).
        main.post { refreshNodes() }
    }

    /** Voisin vivant + pending non ACK → 1 TX immédiat, suite au tic (~5 s). */
    private fun requeueUnackedForAlivePeer(from: Int) {
        if (_link.value !is LinkState.Live) return
        val now = SystemClock.elapsedRealtime()
        val waiting = sync.nudgeUnacked(now)
        if (waiting <= 0) return
        AppLog.i(
            "sync",
            "Voisin vivant ${nodeIdOf(from)} → refile $waiting objet(s) non ACK (1/tic)",
        )
        if (!sync.canEmit(now)) return
        val due = sync.due(now, limit = 1)
        if (due.isNotEmpty()) {
            emitTactical(due[0].first, due[0].second, reason = "alive_retry")
            refreshObjects()
        }
    }

    /**
     * ACK/NAK mesh (wantAck) : même forme que PC `RX routing id=… reason=…`.
     * Corrélé au TX tactique via [awaitingMesh] / mesh_id.
     */
    private fun onRouting(payload: ByteArray, from: Int, requestId: Int) {
        if (requestId == 0 || requestId !in awaitingMesh) return
        val routing = runCatching { Routing.ADAPTER.decode(payload) }.getOrNull() ?: return
        // Ignorer route_request / route_reply : seuls les ACK/NAK (error_reason) comptent.
        if (routing.route_request != null || routing.route_reply != null) return
        val reason = routing.error_reason?.name ?: "NONE"
        val tact = awaitingMesh[requestId].orEmpty()
        // Diffusion canal : tout ACK NONE finalise (comme PC dest vide).
        val matched = reason == "NONE"
        awaitingMesh.remove(requestId)
        AppLog.i(
            "rx",
            "RX routing id=$requestId matched=$matched reason=$reason dest=^all from=${nodeIdOf(from)}" +
                if (tact.isNotBlank()) " | $tact" else "",
        )
        if (reason == "DUTY_CYCLE_LIMIT") {
            val now = SystemClock.elapsedRealtime()
            val until = sync.noteDutyCycle(now)
            val rem = ((until - now) / 1000L).toInt()
            AppLog.i(
                "sync",
                "Duty cycle hold ${rem}s profile=${sync.radioProfile().label} — " +
                    "pause TX tactique (retry/heal/offer/inventory)",
            )
            main.post {
                _notice.value = I18n.t(R.string.notice_duty_cycle_hold, rem)
            }
        }
    }

    private fun onPacket(
        port: PortNum?,
        payload: ByteArray?,
        from: Int,
        channel: Int,
        requestId: Int = 0,
        meshId: Int = 0,
    ) {
        if (payload == null || port == null) return
        if (port == PortNum.ROUTING_APP) {
            onRouting(payload, from, requestId)
            return
        }
        if (port == PortNum.PRIVATE_APP || port == PortNum.TEXT_MESSAGE_APP) {
            if (!rememberMeshRx(meshId)) {
                AppLog.d("rx", "Doublon mesh_id=$meshId port=$port ignoré")
                return
            }
        }
        // channel doit déjà être un index local (−1 = hash RF non résolu).
        if (channel < 0) {
            if (port == PortNum.PRIVATE_APP || port == PortNum.TEXT_MESSAGE_APP) {
                AppLog.w(
                    "rx",
                    "Drop $port canal non résolu (hash hors table) from=${nodeIdOf(from)} — pas d'ACK",
                )
                _notice.value = I18n.t(R.string.notice_unknown_channel_packet)
            }
            return
        }
        touchHeard(from)
        noteChannelPresence(channel, from)
        when (port) {
            PortNum.TEXT_MESSAGE_APP -> {
                if (selfNum != 0 && from == selfNum) return
                if (!onActiveChannel(channel)) {
                    AppLog.w(
                        "rx",
                        "Drop texte ch=$channel actif=$tacticalChannel from=${nodeIdOf(from)} (filtre canal)",
                    )
                    return
                }
                val text = payload.toString(Charsets.UTF_8).trim { it <= ' ' || it == '\u0000' }
                if (text.isEmpty()) return
                val who = nodesByNum[from]?.shortName ?: nodeIdOf(from)
                AppLog.i(
                    "rx",
                    "Texte ch=$channel from=${nodeIdOf(from)} len=${payload.size} «${AppLog.preview(text)}»",
                )
                main.post {
                    rememberLine(ChatLine(mine = false, who = who, text = text, fromNum = from))
                    _pulseNode.value = from
                    main.removeCallbacks(clearPulse)
                    main.postDelayed(clearPulse, 9_000)
                    notifyMessage(who, text)
                }
            }
            PortNum.PRIVATE_APP -> {
                if (!onActiveChannel(channel)) {
                    AppLog.w(
                        "rx",
                        "Drop PRIVATE_APP ch=$channel actif=$tacticalChannel from=${nodeIdOf(from)} " +
                            "(filtre canal — pas d'ACK)",
                    )
                    return
                }
                val inspected = TacticalCodec.inspect(payload)
                val peer = nodeIdOf(from)
                if (inspected == null) {
                    AppLog.w(
                        "rx",
                        "PRIVATE_APP illisible ch=$channel from=$peer bytes=${payload.size} " +
                            "head=${payload.firstOrNull()?.toInt()?.and(0xFF)}",
                    )
                    return
                }
                val frame = inspected
                AppLog.i(
                    "rx",
                    AppLog.summarizeTactical(frame, "RX", channel, peer = peer, bytes = payload.size, hop = 3),
                )
                AppLog.d(
                    "rx",
                    AppLog.summarizeTactical(
                        frame, "RX", channel, peer = peer, bytes = payload.size, hop = 3, verbose = true,
                    ),
                )
                if (selfNum != 0 && from == selfNum && frame is TacticalFrame.Object) {
                    val mine = store.all(true).any {
                        it.kind == frame.item.kind &&
                            it.objectId == frame.item.objectId &&
                            it.direction == "out"
                    }
                    if (mine) return
                } else if (selfNum != 0 && from == selfNum) {
                    return
                }
                val peerId = nodeIdOf(from)
                // Inventaire / ACK / offre passent : pastille Envoyé côté pair.
                // sync_req : OK si campagne inconnue ; objets : strict (connue + identique).
                if (frame is TacticalFrame.Sync && !peerOnActiveCampaign(peerId, allowUnknown = true)) {
                    AppLog.d("sync", "Ignore tactique peer=$peerId frame=Sync (campagne différente)")
                    return
                }
                if (frame is TacticalFrame.Object && !peerOnActiveCampaign(peerId)) {
                    AppLog.d(
                        "sync",
                        "Ignore tactique peer=$peerId frame=Object (campagne différente ou inconnue)",
                    )
                    return
                }
                rxChannel = channel
                rxFrom = from
                rxPeer = peer
                rxPeerId = peerId
                InboundFrames.dispatch(frame, this)
            }
            PortNum.POSITION_APP -> {
                val place = MeshFrames.parsePosition(payload) ?: return
                val now = System.currentTimeMillis()
                val current = nodesByNum[from] ?: MeshNode(
                    from, nodeIdOf(from), nodeIdOf(from), nodeIdOf(from).takeLast(4), null, null, from == selfNum, now,
                )
                nodesByNum[from] = current.copy(
                    lat = place.lat ?: current.lat,
                    lon = place.lon ?: current.lon,
                    altitudeM = place.altitudeM ?: current.altitudeM,
                    satsInView = place.satsInView ?: current.satsInView,
                    fixQuality = place.fixQuality ?: current.fixQuality,
                    fixType = place.fixType ?: current.fixType,
                    groundSpeedKmh = place.groundSpeedKmh ?: current.groundSpeedKmh,
                    self = from == selfNum,
                    lastHeardMs = now,
                )
                main.post { refreshNodes() }
            }
            PortNum.NODEINFO_APP -> {
                val user = MeshFrames.userOf(payload) ?: return
                val current = nodesByNum[from]
                val now = System.currentTimeMillis()
                nodesByNum[from] = MeshNode(
                    num = from,
                    nodeId = user.id.ifBlank { nodeIdOf(from) },
                    longName = user.long_name.ifBlank { current?.longName ?: nodeIdOf(from) },
                    shortName = user.short_name.ifBlank { current?.shortName ?: nodeIdOf(from).takeLast(4) },
                    lat = current?.lat,
                    lon = current?.lon,
                    self = from == selfNum,
                    lastHeardMs = now,
                    battery = current?.battery,
                    snr = current?.snr,
                    voltage = current?.voltage,
                    hwModel = MeshFrames.hardwareLabel(user.hw_model) ?: current?.hwModel,
                    altitudeM = current?.altitudeM,
                    satsInView = current?.satsInView,
                    fixQuality = current?.fixQuality,
                    fixType = current?.fixType,
                    groundSpeedKmh = current?.groundSpeedKmh,
                )
                main.post { refreshNodes() }
            }
            PortNum.TELEMETRY_APP -> {
                val metrics = runCatching {
                    org.meshtastic.proto.Telemetry.ADAPTER.decode(payload).device_metrics
                }.getOrNull() ?: return
                val current = nodesByNum[from] ?: return
                val battery = metrics.battery_level?.takeIf { it in 0..100 }
                val voltage = metrics.voltage?.takeIf { it > 0f }
                nodesByNum[from] = current.copy(
                    battery = battery ?: current.battery,
                    voltage = voltage ?: current.voltage,
                    lastHeardMs = System.currentTimeMillis(),
                    self = from == selfNum,
                )
                main.post { refreshNodes() }
            }
            else -> Unit
        }
    }

    /** Déchiffre et renvoie (Data, index canal local). */
    private fun openEncrypted(packet: MeshPacket): Pair<org.meshtastic.proto.Data, Int>? {
        val cipher = packet.encrypted?.toByteArray() ?: return null
        val hash = packet.channel and 0xFF
        val known = channelKeys.entries.sortedBy { if (it.value.hash == hash) 0 else 1 }
        if (known.isEmpty()) {
            val fallback = ChannelCrypto.expand(byteArrayOf(1))
            val opened = ChannelCrypto.openWithKey(cipher, packet.from, packet.id, listOf(fallback)) ?: return null
            return opened.first to 0
        }
        val keys = known.map { it.value.key }
        val opened = ChannelCrypto.openWithKey(cipher, packet.from, packet.id, keys) ?: return null
        val matchedKey = opened.second
        val index = known.firstOrNull { entry ->
            val key = entry.value.key
            when {
                key == null && matchedKey == null -> true
                key != null && matchedKey != null -> key.contentEquals(matchedKey)
                else -> false
            }
        }?.key
            ?: channelIndexOf(packet.channel).takeIf { it >= 0 }
            ?: tacticalChannel
        return opened.first to index
    }

    /** Index d'émission : déjà résolu en amont, sinon canal tactique. */
    private fun replyChannel(raw: Int): Int {
        if (raw in channelsByIndex) return raw
        val resolved = channelIndexOf(raw)
        if (resolved >= 0) return resolved
        return tacticalChannel
    }

    private fun rememberChannel(channel: Channel) {
        if (channel.role == Channel.Role.DISABLED) {
            channelsByIndex.remove(channel.index)
            channelKeys.remove(channel.index)
        } else {
            val rawName = channel.settings?.name.orEmpty()
            val name = rawName.trim()
            val rawKey = channel.settings?.psk?.toByteArray() ?: ByteArray(0)
            channelKeys[channel.index] = ChannelKey(
                hash = ChannelCrypto.hash(rawName, rawKey),
                key = ChannelCrypto.expand(rawKey),
            )
            val primary = channel.role == Channel.Role.PRIMARY
            val label = when {
                name.isNotEmpty() -> "${channel.index} · $name"
                primary -> I18n.t(R.string.channel_label_primary, channel.index)
                else -> I18n.t(R.string.channel_label_numbered, channel.index, channel.index)
            }
            channelsByIndex[channel.index] = RadioChannel(channel.index, label, primary)
        }
        val listed = channelsByIndex.values.sortedBy { it.index }
        main.post {
            _channels.value = listed.ifEmpty {
                listOf(RadioChannel(0, I18n.t(R.string.channel_label_primary, 0)))
            }
        }
    }

    private fun rememberLine(line: ChatLine) {
        _messages.value = (_messages.value + line).takeLast(40)
    }

    private fun publishPeerSync() {
        val ignored = _syncIgnore.value
        val syncMap = HashMap<String, String>()
        for (node in nodesByNum.values) {
            if (node.nodeId.isBlank()) continue
            syncMap[node.nodeId] = when {
                node.self -> "—"
                node.nodeId in ignored -> I18n.t(R.string.peer_channel_sync_ignored)
                else -> peers.peerChannelSyncLabel(node.nodeId)
            }
        }
        // peerSent = sync canal unique (rétrocompat nom StateFlow).
        _peerSent.value = syncMap
        _peerReceived.value = emptyMap()
        _peerTruth.value = syncMap
        val peerIds = knownPeers().map { it.first }.filter { it !in ignored }
        val outbound = sync.hasOutbound()
        val transfer = sync.hasCatchupInFlight()
        _meshAlign.value =
            peers.meshAlignLabel(peerIds, outbound, transfer) to
                peers.meshAlignTip(peerIds, outbound, transfer)
    }

    override fun onTruth(frame: TacticalFrame.Truth) {
        val local = localTruthDigest() ?: return
        val remote = frame.digest
        if (remote.campaignId != local.campaignId) {
            AppLog.i(
                "sync",
                "RX truth ignoré peer=$rxPeerId (campagne ${remote.campaignId.take(8)} ≠ active)",
            )
            return
        }
        // Truth concordant = pair sur la campagne active (même sans 0x09 reçu).
        if (rxPeerId.isNotEmpty() && remote.campaignId.isNotEmpty()) {
            val prev = peerCampaign[rxPeerId]
            putPeerCampaign(rxPeerId, remote.campaignId)
            if (prev != remote.campaignId) {
                AppLog.i(
                    "sync",
                    "Campagne pair $rxPeerId → ${remote.campaignId.take(8)} (via truth)",
                )
            }
        }
        val status = peers.noteTruth(rxPeerId, remote, local, store.all(true))
        AppLog.i(
            "sync",
            "RX truth peer=$rxPeerId status=$status " +
                "remote_crc=${remote.setCrc.toString(16).padStart(8, '0')} " +
                "local_crc=${local.setCrc.toString(16).padStart(8, '0')} " +
                "alive=${remote.aliveCount}/${local.aliveCount}",
        )
        if (status == SyncCodes.TRUTH_DIVERGED) {
            reactTruthDiverged(rxPeerId, remote, local)
        } else if (status == SyncCodes.TRUTH_ALIGNED) {
            val confirmed = sync.confirmAllPending()
            if (confirmed > 0) {
                store.rememberDisplay(sync.ackedMarks())
                AppLog.i(
                    "sync",
                    "Truth aligned peer=$rxPeerId → $confirmed pending marqué(s) ACK (plus de retry)",
                )
                refreshObjects()
            }
        }
        publishPeerSync()
    }

    override fun onObject(frame: TacticalFrame.Object) {
        val from = rxFrom
        val channel = rxChannel
        // Voisin vivant (RX objet) → refile objets non ACK, 1 pkt tout de suite.
        requeueUnackedForAlivePeer(from)
        val author = frame.item.author.ifBlank {
            nodesByNum[from]?.shortName?.take(TacticalCodec.SHORT_MAX).orEmpty()
        }
        var item = frame.item.copy(sourceId = nodeIdOf(from), direction = "in", author = author)
        val hidden = runCatching { store.hiddenCrc(item.kind, item.objectId) }.getOrNull()
        if (hidden != null && hidden == frame.crc && !item.deleted) return
        var previous = store.all(true).firstOrNull {
            it.kind == item.kind && it.objectId == item.objectId
        }
        var ackSuppressed = false
        // v2: same uuid stored under a divergent id (migration residual) → converge
        // deterministically on the smaller id; the peer converges via the normal heal.
        if (previous == null && item.uuid.isNotBlank()) {
            val twin = store.all(true).firstOrNull { it.kind == item.kind && it.uuid.isNotBlank() && it.uuid == item.uuid }
            if (twin != null && twin.objectId != item.objectId) {
                val target = minOf(twin.objectId, item.objectId)
                AppLog.w(
                    "sync",
                    "Same uuid ${item.uuid} under divergent ids local=${twin.objectId} incoming=${item.objectId} → converge on $target",
                )
                if (target == item.objectId) {
                    // Incoming id is smaller: re-id the local row onto it, then merge normally.
                    store.reid(item.kind, twin.objectId, item.objectId)
                    sync.drop(item.kind, twin.objectId)
                    peers.wipeTruth()
                } else {
                    // Local id is smaller: merge the incoming content into the local row
                    // (rewritten to the local id). No ACK on the incoming id — no local
                    // row carries it; the peer converges via the normal heal.
                    item = item.copy(objectId = target)
                    ackSuppressed = true
                }
                previous = store.all(true).firstOrNull {
                    it.kind == item.kind && it.objectId == target
                }
            }
        }
        // v2: same (kind, id) but different uuid = two distinct objects colliding on
        // one id → never merge, never ACK (loud log for field diagnosis).
        if (previous != null && previous.uuid.isNotBlank() && item.uuid.isNotBlank() && previous.uuid != item.uuid) {
            AppLog.e(
                "sync",
                "ID collision ${item.kind}#${item.objectId} localUuid=${previous.uuid} incomingUuid=${item.uuid} " +
                    "by=${item.author} localUpdated=${previous.updatedAt} incomingUpdated=${item.updatedAt} — rejected, no ACK",
            )
            fetch?.onObject(nodeIdOf(from))
            return
        }
        val changed = previous == null ||
            previous.icon != item.icon ||
            previous.note != item.note ||
            previous.author != item.author ||
            previous.points != item.points ||
            previous.deleted != item.deleted
        val accepted = store.merge(item)
        if (accepted) {
            // Set local changé → digest collant invalidé (ne pas realign :
            // sans objets « out », markEmpty remettrait COMPLETE = faux OK).
            peers.wipeTruth()
            peers.noteReceived(nodeIdOf(from), item.kind, item.objectId, item.deleted)
            publishPeerSync()
        }
        // ACK honnête : ne confirmer que les versions réellement stockées (acceptées)
        // ou déjà présentes à l'identique. Un refus de fusion ne doit JAMAIS être
        // acquitté, sinon l'expéditeur croit sa version affichée et arrête de renvoyer
        // (divergence silencieuse permanente). Les refus sont journalisés pour diagnostic.
        val localCrc = previous?.let {
            runCatching { TacticalCodec.crc32(TacticalCodec.encodeStored(it)) }.getOrNull()
        }
        if (!accepted) {
            AppLog.i(
                "sync",
                "Fusion refusée ${item.kind}#${item.objectId} by=${item.author} " +
                    "localUpdated=${previous?.updatedAt} incomingUpdated=${item.updatedAt} " +
                    "localCrc=${localCrc?.toString(16)} incomingCrc=${frame.crc.toString(16)}",
            )
        }
        fetch?.onObject(nodeIdOf(from))
        val confirmVersion = !ackSuppressed && (accepted || (localCrc != null && localCrc == frame.crc))
        if (confirmVersion) {
            // ACK fileté (1/tic) : confirme l'affichage sans rafale LoRa.
            val ack = buildDisplayAck(item.kind, item.objectId, frame.crc, SystemClock.elapsedRealtime())
            if (ack != null && _link.value is LinkState.Live) {
                enqueueDisplayAck(ack, channel)
            } else if (ack == null) {
                AppLog.d("sync", "ACK omis (anti-rafale) ${item.kind}#${item.objectId}")
            } else {
                AppLog.w("sync", "ACK non émis : lien pas Live (${item.kind}#${item.objectId})")
            }
        } else {
            AppLog.d("sync", "ACK non envoyé (version refusée) ${item.kind}#${item.objectId}")
        }
        if (!accepted) return
        if (!item.deleted) runCatching { store.liftHidden(item.kind, item.objectId) }
        refreshObjects()
        val word = kindWord(item.kind)
        val who = item.author.ifBlank { nodesByNum[from]?.shortName ?: nodeIdOf(from) }
        if (item.deleted) {
            _notice.value = I18n.t(R.string.notice_object_removed, word, item.objectId)
            refreshFetch()
            return
        }
        _notice.value = I18n.t(R.string.notice_object_received_from, word, item.objectId, who)
        raiseAlert(item, from, changed)
        refreshFetch()
    }

    override fun onCampaign(frame: TacticalFrame.Campaign) {
        val resolved = store.upsertCampaign(frame.campaignId, frame.name)
        putPeerCampaign(rxPeerId, resolved.id)
        AppLog.i("sync", "Campagne pair $rxPeerId → ${resolved.name} (${resolved.id})")
        refreshCampaigns()
        val active = _activeCampaign.value
        if (resolved.id == active.id) {
            if (resolved.name != active.name) {
                refreshCampaigns()
            }
            if (_link.value is LinkState.Live) {
                sendTruth(reason = "campaign_peer_match")
            }
            return
        }
        val needsConfirm = store.hasTacticalWork() || sync.hasOutbound()
        if (needsConfirm) {
            _campaignPrompt.value = CampaignPrompt(
                Campaign(resolved.id, resolved.name),
                rxPeer,
            )
            _notice.value = I18n.t(R.string.notice_campaign_received, I18n.campaignLabel(resolved.name))
            if (_link.value is LinkState.Live) {
                sendTruth(reason = "campaign_pending")
            }
        } else {
            activateCampaign(resolved.id, resolved.name, announce = false, joinRecover = true)
        }
    }

    override fun onSync(frame: TacticalFrame.Sync) {
        if (_link.value !is LinkState.Live) return
        val channel = rxChannel
        val now = SystemClock.elapsedRealtime()
        // Une demande explicite (bouton Récupérer, connect_sync) ne se jette jamais :
        // pas de garde « offer voisin » ici (elle ne concerne que les renvois
        // automatiques push/pull) ; si un transfert est en cours, on diffère la
        // demande au prochain tic libre au lieu de la perdre.
        if (sync.hasCatchupInFlight()) {
            pendingSyncReq = frame.since to channel
            AppLog.i("sync", "RX sync_req since=${frame.since} → différé (catch-up/heal en cours)")
            return
        }
        answerSyncReq(frame.since, channel, now)
    }

    /** Répond à une demande de sync : offer + catch-up pacé, sur le canal de la demande. */
    private fun answerSyncReq(since: Long, channel: Int, now: Long) {
        val replies = sync.catchUp(since, store.all(true), channel, now)
        val offer = sync.takeOffer()
        AppLog.i(
            "sync",
            "RX sync_req since=$since → offer=${offer != null} " +
                "immédiat=${replies.size} catch-up fileté",
        )
        if (offer != null) {
            if (!emitTactical(offer, channel, reason = "offer")) {
                pendingOfferPayload = offer
                pendingOfferChannel = channel
                pendingOfferReason = "offer"
            }
            sync.deferHeal(replies, now)
        } else {
            for ((bytes, usedChannel) in replies) {
                emitTactical(bytes, usedChannel, reason = "catch_up")
            }
        }
    }

    override fun onAck(frame: TacticalFrame.Ack) {
        if (notePeerDisplayAck(frame.kind, frame.objectId, frame.crc)) {
            refreshObjects()
            val word = kindWord(frame.kind)
            _notice.value = I18n.t(R.string.notice_object_displayed, word, frame.objectId)
            AppLog.i("sync", "ACK affichage ${frame.kind}#${frame.objectId} from=$rxPeer")
        }
    }

    override fun onOffer(frame: TacticalFrame.Offer) {
        val nodeId = nodeIdOf(rxFrom)
        fetch?.onOffer(nodeId, nodesByNum[rxFrom]?.shortName.orEmpty(), frame.sending)
        val offer = fetch?.offers?.get(nodeId)
        peers.noteOffer(nodeId, frame.sending, offer?.got ?: 0)
        AppLog.i("sync", "RX offer sending=${frame.sending} from=$nodeId")
        if (nodeId.isNotBlank() && nodeId != selfId) {
            foreignOfferUntil = SystemClock.elapsedRealtime() + TacticalCodec.TRUTH_FOREIGN_OFFER_SUPPRESS_MS
            // Transfert annoncé → inutile de rejouer un truth_pull inventaire.
            pendingTruthPull = false
            AppLog.i(
                "sync",
                "Offer voisin $nodeId → suppress push/pull ${TacticalCodec.TRUTH_FOREIGN_OFFER_SUPPRESS_MS / 1000}s",
            )
        }
        publishPeerSync()
        refreshFetch()
    }

    override fun onNodeStatus(frame: TacticalFrame.NodeStatus) {
        applyPeerStatus(rxFrom, frame)
    }

    override fun onInventory(frame: TacticalFrame.Inventory) {
        val from = rxFrom
        val channel = rxChannel
        val nodeId = nodeIdOf(from)
        val known = store.all(true)
        peers.noteInventory(nodeId, frame.items, known)
        publishPeerSync()
        // Heal strict : connue + même campagne (pas d'inconnu — mapping périmé).
        if (!peerOnActiveCampaign(nodeId)) {
            AppLog.i(
                "sync",
                "RX inventory count=${frame.items.size} from=$nodeId " +
                    "(Envoyé OK, heal omis — campagne différente ou inconnue)",
            )
            return
        }
        val (resend, confirmed) = sync.missing(frame.items, known, SystemClock.elapsedRealtime())
        if (resend.isNotEmpty()) peers.noteHeal(nodeId)
        val offer = sync.takeOffer()
        AppLog.i(
            "sync",
            "RX inventory count=${frame.items.size} from=$nodeId resend=${resend.size} confirmed=${confirmed.size}",
        )
        if (_link.value is LinkState.Live) {
            if (offer != null) {
                if (!emitTactical(offer, channel, reason = "offer")) {
                    pendingOfferPayload = offer
                    pendingOfferChannel = channel
                    pendingOfferReason = "offer"
                }
                sync.deferHeal(resend, SystemClock.elapsedRealtime())
            } else if (resend.isNotEmpty()) {
                emitTactical(resend[0].first, resend[0].second, reason = "heal")
            }
        }
        refreshObjects()
        if (confirmed.isNotEmpty()) {
            _notice.value = I18n.t(R.string.notice_tactical_confirmed)
        }
    }

    /** Encode GPS+batterie local si données fraîches ; sinon null (skip tic). */
    override fun encodeSelfStatusOrNull(): ByteArray? {
        if (selfNum == 0) return null
        val raw = nodesByNum[selfNum] ?: return null
        val self = PositionLogic.mergeSelfPosition(raw, phoneGps.latest())
        val hasGps = self.lat != null && self.lon != null
        val hasBat = self.battery != null || self.voltage != null
        if (!hasGps && !hasBat) return null
        val sig = TacticalCodec.nodeStatusSignature(
            lat = self.lat,
            lon = self.lon,
            altitudeM = self.altitudeM,
            satsInView = self.satsInView,
            fixType = self.fixType,
            battery = self.battery,
            voltage = self.voltage,
        )
        if (sig == lastNodeStatusSig) return null
        val payload = runCatching {
            TacticalCodec.encodeNodeStatus(
                lat = self.lat,
                lon = self.lon,
                altitudeM = self.altitudeM,
                satsInView = self.satsInView,
                fixType = self.fixType,
                battery = self.battery,
                voltage = self.voltage,
            )
        }.getOrNull() ?: return null
        lastNodeStatusSig = sig
        return payload
    }

    override fun applyPeerStatus(from: Int, status: TacticalFrame.NodeStatus) {
        val now = System.currentTimeMillis()
        val current = nodesByNum[from] ?: MeshNode(
            from,
            nodeIdOf(from),
            nodeIdOf(from),
            nodeIdOf(from).takeLast(4),
            null,
            null,
            from == selfNum,
            now,
        )
        nodesByNum[from] = current.copy(
            lat = status.lat ?: current.lat,
            lon = status.lon ?: current.lon,
            altitudeM = status.altitudeM ?: current.altitudeM,
            satsInView = status.satsInView ?: current.satsInView,
            fixType = status.fixType ?: current.fixType,
            battery = status.battery ?: current.battery,
            voltage = status.voltage ?: current.voltage,
            self = from == selfNum,
            lastHeardMs = now,
        )
        main.post { refreshNodes() }
    }

    private fun refreshNodes() {
        if (selfNum != 0) {
            nodesByNum.replaceAll { num, node -> node.copy(self = num == selfNum) }
        }
        publishPeerSync()
        val members = channelHearers[tacticalChannel].orEmpty()
        val phone = phoneGps.latest()
        val visible = nodesByNum.values.filter { node ->
            node.self || node.num in members
        }.map { node ->
            if (node.self) {
                PositionLogic.mergeSelfPosition(node, phone)
            } else {
                node.copy(
                    positionSource = if (PositionLogic.hasNodeGpsFix(node)) {
                        PositionSource.Node
                    } else {
                        PositionSource.None
                    },
                )
            }
        }
        _nodes.value = visible.sortedBy { it.longName.lowercase() }
    }

    private val scanCallback = object : ScanCallback() {
        override fun onScanResult(callbackType: Int, result: ScanResult) {
            val record = result.scanRecord
            val uuids = record?.serviceUuids?.map { it.uuid.toString() }.orEmpty()
            val name = record?.deviceName ?: result.device.name ?: ""
            val known = uuids.any { it.equals(SERVICE, ignoreCase = true) } ||
                name.contains("meshtastic", ignoreCase = true)
            if (!known) return
            val found = FoundRadio(
                name = name.ifBlank { I18n.t(R.string.ble_node_unnamed) },
                address = result.device.address,
                rssi = result.rssi,
            )
            main.post {
                _found.value = (_found.value.filterNot { it.address == found.address } + found)
                    .sortedByDescending { it.rssi }
            }
        }

        override fun onScanFailed(errorCode: Int) {
            main.post {
                _notice.value = I18n.t(R.string.notice_scan_failed_code, errorCode)
                if (_link.value is LinkState.Scanning) _link.value = LinkState.Off
            }
        }
    }

    private companion object {
        const val KEY_ADDRESS = "address"
        const val KEY_NAME = "name"
        /** Mapping pair → campagne (« nodeId=campaignId ») : survit à un redémarrage. */
        const val KEY_PEER_CAMPAIGNS = "peer_campaigns"
        /** Dernier node16 connu (mint d'identifiants v2 hors connexion). */
        const val KEY_LAST_NODE16 = "last_node16"
        /** Plafond de replanifications d'un push truth (anti famine dans un mesh saturé). */
        const val MAX_TRUTH_PUSH_RETRIES = 8
        const val SERVICE = "6ba1b218-15a8-461f-9fa8-5dcae273eafd"
        const val CHANNEL_ID = "tactique"
        const val MESSAGE_CHANNEL = "messages"
    }
}
