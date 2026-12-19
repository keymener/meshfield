// Copyright (C) 2026
// SPDX-License-Identifier: GPL-3.0-or-later
package org.meshfield.app

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import org.json.JSONArray

/** Même identité que le poste PC : un identifiant remplace l'objet précédent. */
class TacticalStore(context: Context) : SQLiteOpenHelper(context, "tactique.sqlite", null, 9) {
    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE tactical_objects (
                campaign_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                object_id INTEGER NOT NULL,
                icon INTEGER NOT NULL,
                points TEXT NOT NULL,
                source_id TEXT NOT NULL,
                direction TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                author TEXT NOT NULL DEFAULT '',
                uuid TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL DEFAULT 0,
                updated_at INTEGER NOT NULL DEFAULT 0,
                deleted INTEGER NOT NULL DEFAULT 0,
                ts INTEGER NOT NULL,
                PRIMARY KEY (campaign_id, kind, object_id)
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS tactical_ack (
                campaign_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                object_id INTEGER NOT NULL,
                crc INTEGER NOT NULL,
                PRIMARY KEY (campaign_id, kind, object_id)
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE tactical_hidden (
                campaign_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                object_id INTEGER NOT NULL,
                crc INTEGER NOT NULL,
                PRIMARY KEY (campaign_id, kind, object_id)
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS campaigns (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS sync_ignore (
                node_id TEXT PRIMARY KEY
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS truth_snapshots (
                campaign_id TEXT NOT NULL,
                set_crc INTEGER NOT NULL,
                fingerprints BLOB NOT NULL,
                saved_at INTEGER NOT NULL,
                PRIMARY KEY (campaign_id, set_crc)
            )
            """.trimIndent(),
        )
    }

    override fun onOpen(db: SQLiteDatabase) {
        if (!db.isReadOnly) ensureSchema(db)
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        if (oldVersion < 2) {
            db.execSQL("ALTER TABLE tactical_objects ADD COLUMN note TEXT NOT NULL DEFAULT ''")
        }
        if (oldVersion < 4) ensureSchema(db)
        if (oldVersion < 5) ensureSchema(db)
        if (oldVersion < 6) ensureSchema(db)
        if (oldVersion < 7) ensureSchema(db)
        if (oldVersion < 8) ensureSchema(db)
        if (oldVersion < 9) ensureSchema(db)
    }

    private fun ensureSchema(db: SQLiteDatabase) {
        val columns = ArrayList<String>()
        db.rawQuery("PRAGMA table_info(tactical_objects)", null).use { cursor ->
            while (cursor.moveToNext()) columns.add(cursor.getString(1))
        }
        if ("author" !in columns) {
            db.execSQL("ALTER TABLE tactical_objects ADD COLUMN author TEXT NOT NULL DEFAULT ''")
        }
        if ("uuid" !in columns) {
            db.execSQL("ALTER TABLE tactical_objects ADD COLUMN uuid TEXT NOT NULL DEFAULT ''")
        }
        if ("created_at" !in columns) {
            db.execSQL("ALTER TABLE tactical_objects ADD COLUMN created_at INTEGER NOT NULL DEFAULT 0")
        }
        if ("updated_at" !in columns) {
            db.execSQL("ALTER TABLE tactical_objects ADD COLUMN updated_at INTEGER NOT NULL DEFAULT 0")
        }
        if ("deleted" !in columns) {
            db.execSQL("ALTER TABLE tactical_objects ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0")
        }
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS tactical_ack (
                campaign_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                object_id INTEGER NOT NULL,
                crc INTEGER NOT NULL,
                PRIMARY KEY (campaign_id, kind, object_id)
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS tactical_hidden (
                kind TEXT NOT NULL,
                object_id INTEGER NOT NULL,
                crc INTEGER NOT NULL,
                PRIMARY KEY (kind, object_id)
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS campaigns (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS sync_ignore (
                node_id TEXT PRIMARY KEY
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS truth_snapshots (
                campaign_id TEXT NOT NULL,
                set_crc INTEGER NOT NULL,
                fingerprints BLOB NOT NULL,
                saved_at INTEGER NOT NULL,
                PRIMARY KEY (campaign_id, set_crc)
            )
            """.trimIndent(),
        )
        migrateCampaignScope(db)
    }

    private fun activeIdLocked(db: SQLiteDatabase): String {
        db.query("app_meta", arrayOf("value"), "key = ?", arrayOf("active_campaign"), null, null, null)
            .use { cursor ->
                if (cursor.moveToFirst()) {
                    val id = cursor.getString(0)?.trim().orEmpty()
                    if (id.isNotEmpty()) return id
                }
            }
        var campaignId: String? = null
        db.query("campaigns", arrayOf("id"), null, null, null, null, "name, id", "1").use { cursor ->
            if (cursor.moveToFirst()) campaignId = cursor.getString(0)
        }
        if (campaignId == null) {
            campaignId = TacticalCodec.newCampaignId()
            val values = ContentValues().apply {
                put("id", campaignId)
                put("name", TacticalCodec.DEFAULT_CAMPAIGN_NAME)
            }
            db.insertWithOnConflict("campaigns", null, values, SQLiteDatabase.CONFLICT_REPLACE)
        }
        setMetaLocked(db, "active_campaign", campaignId!!)
        return campaignId!!
    }

    private fun migrateCampaignScope(db: SQLiteDatabase) {
        val columns = ArrayList<String>()
        db.rawQuery("PRAGMA table_info(tactical_objects)", null).use { cursor ->
            while (cursor.moveToNext()) columns.add(cursor.getString(1))
        }
        if ("campaign_id" !in columns) {
            val activeId = activeIdLocked(db)
            db.execSQL(
                """
                CREATE TABLE tactical_objects_scoped (
                    campaign_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    object_id INTEGER NOT NULL,
                    icon INTEGER NOT NULL,
                    points TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    author TEXT NOT NULL DEFAULT '',
                    uuid TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL DEFAULT 0,
                    updated_at INTEGER NOT NULL DEFAULT 0,
                    deleted INTEGER NOT NULL DEFAULT 0,
                    ts INTEGER NOT NULL,
                    PRIMARY KEY (campaign_id, kind, object_id)
                )
                """.trimIndent(),
            )
            db.execSQL(
                """
                INSERT INTO tactical_objects_scoped (
                    campaign_id, kind, object_id, icon, points, source_id, direction,
                    note, author, uuid, created_at, updated_at, deleted, ts
                )
                SELECT ?, kind, object_id, icon, points, source_id, direction,
                       note, author, uuid, created_at, updated_at, deleted, ts
                FROM tactical_objects
                """.trimIndent(),
                arrayOf(activeId),
            )
            db.execSQL("DROP TABLE tactical_objects")
            db.execSQL("ALTER TABLE tactical_objects_scoped RENAME TO tactical_objects")
        }
        val hiddenCols = ArrayList<String>()
        db.rawQuery("PRAGMA table_info(tactical_hidden)", null).use { cursor ->
            while (cursor.moveToNext()) hiddenCols.add(cursor.getString(1))
        }
        if ("campaign_id" !in hiddenCols) {
            val activeId = activeIdLocked(db)
            db.execSQL(
                """
                CREATE TABLE tactical_hidden_scoped (
                    campaign_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    object_id INTEGER NOT NULL,
                    crc INTEGER NOT NULL,
                    PRIMARY KEY (campaign_id, kind, object_id)
                )
                """.trimIndent(),
            )
            db.execSQL(
                """
                INSERT INTO tactical_hidden_scoped (campaign_id, kind, object_id, crc)
                SELECT ?, kind, object_id, crc FROM tactical_hidden
                """.trimIndent(),
                arrayOf(activeId),
            )
            db.execSQL("DROP TABLE tactical_hidden")
            db.execSQL("ALTER TABLE tactical_hidden_scoped RENAME TO tactical_hidden")
        }
    }

    private fun activeId(): String = activeIdLocked(writableDatabase)

    fun upsert(item: TacticalObject) {
        val campaignId = activeId()
        val values = ContentValues().apply {
            put("campaign_id", campaignId)
            put("kind", item.kind)
            put("object_id", item.objectId)
            put("icon", item.icon)
            put("points", encodePoints(item.points))
            put("source_id", item.sourceId)
            put("direction", item.direction)
            put("note", item.note)
            put("author", item.author)
            put("uuid", item.uuid)
            put("created_at", item.createdAt)
            put("updated_at", item.updatedAt)
            put("deleted", if (item.deleted) 1 else 0)
            put("ts", System.currentTimeMillis())
        }
        writableDatabase.insertWithOnConflict(
            "tactical_objects",
            null,
            values,
            SQLiteDatabase.CONFLICT_REPLACE,
        )
    }

    fun all(includeDeleted: Boolean = false): List<TacticalObject> {
        val campaignId = activeId()
        val rows = ArrayList<TacticalObject>()
        val where = if (includeDeleted) "campaign_id = ?" else "campaign_id = ? AND deleted = 0"
        readableDatabase.query(
            "tactical_objects",
            arrayOf(
                "kind", "object_id", "icon", "points", "source_id", "direction",
                "note", "author", "uuid", "created_at", "updated_at", "deleted",
            ),
            where,
            arrayOf(campaignId),
            null,
            null,
            "ts ASC",
        ).use { cursor ->
            while (cursor.moveToNext()) {
                rows.add(
                    TacticalObject(
                        kind = cursor.getString(0),
                        objectId = cursor.getInt(1),
                        icon = cursor.getInt(2),
                        points = decodePoints(cursor.getString(3)),
                        sourceId = cursor.getString(4),
                        direction = cursor.getString(5),
                        note = cursor.getString(6) ?: "",
                        author = cursor.getString(7) ?: "",
                        uuid = cursor.getString(8) ?: "",
                        createdAt = cursor.getLong(9),
                        updatedAt = cursor.getLong(10),
                        deleted = cursor.getInt(11) != 0,
                    ),
                )
            }
        }
        return rows
    }

    fun merge(item: TacticalObject): Boolean {
        val previous = all(true).firstOrNull { it.kind == item.kind && it.objectId == item.objectId }
        if (previous != null && !TacticalCodec.acceptRevision(previous.updatedAt, item.updatedAt)) return false
        val created = previous?.createdAt?.takeIf { it > 0 } ?: item.createdAt
        val ident = item.uuid.ifBlank { previous?.uuid.orEmpty() }
        upsert(item.copy(uuid = ident, createdAt = created))
        if (item.updatedAt > lastSync()) setLastSync(item.updatedAt)
        return true
    }

    fun lastSync(): Long {
        readableDatabase.query("app_meta", arrayOf("value"), "key = ?", arrayOf("last_sync"), null, null, null)
            .use { cursor ->
                if (!cursor.moveToFirst()) return 0
                return cursor.getString(0)?.toLongOrNull() ?: 0
            }
    }

    fun setLastSync(stamp: Long) {
        val values = ContentValues().apply {
            put("key", "last_sync")
            put("value", stamp.toString())
        }
        writableDatabase.insertWithOnConflict("app_meta", null, values, SQLiteDatabase.CONFLICT_REPLACE)
    }

    fun hide(rows: List<HiddenMark>) {
        val db = writableDatabase
        val campaignId = activeIdLocked(db)
        val now = System.currentTimeMillis() / 1000
        db.beginTransaction()
        try {
            for (row in rows) {
                val values = ContentValues().apply {
                    put("campaign_id", campaignId)
                    put("kind", row.kind)
                    put("object_id", row.objectId)
                    put("crc", row.crc)
                }
                db.insertWithOnConflict("tactical_hidden", null, values, SQLiteDatabase.CONFLICT_REPLACE)
                val current = all(true).firstOrNull { it.kind == row.kind && it.objectId == row.objectId } ?: continue
                val stamp = if (now > current.updatedAt) now else current.updatedAt + 1
                val update = ContentValues().apply {
                    put("deleted", 1)
                    put("direction", "out")
                    put("uuid", current.uuid.ifBlank { java.util.UUID.randomUUID().toString() })
                    put("created_at", if (current.createdAt > 0) current.createdAt else now)
                    put("updated_at", stamp)
                }
                db.update(
                    "tactical_objects",
                    update,
                    "campaign_id = ? AND kind = ? AND object_id = ?",
                    arrayOf(campaignId, row.kind, row.objectId.toString()),
                )
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun hidden(): List<HiddenMark> {
        val campaignId = activeId()
        val rows = ArrayList<HiddenMark>()
        readableDatabase.query(
            "tactical_hidden",
            arrayOf("kind", "object_id", "crc"),
            "campaign_id = ?",
            arrayOf(campaignId),
            null,
            null,
            "kind, object_id",
        ).use { cursor ->
            while (cursor.moveToNext()) {
                rows.add(HiddenMark(cursor.getString(0), cursor.getInt(1), cursor.getLong(2)))
            }
        }
        return rows
    }

    fun rememberDisplay(marks: List<Triple<String, Int, Long>>) {
        if (marks.isEmpty()) return
        val campaignId = activeId()
        val db = writableDatabase
        db.beginTransaction()
        try {
            for ((kind, objectId, crc) in marks) {
                if (kind.isEmpty()) continue
                val values = ContentValues().apply {
                    put("campaign_id", campaignId)
                    put("kind", kind)
                    put("object_id", objectId)
                    put("crc", crc and 0xFFFFFFFFL)
                }
                db.insertWithOnConflict(
                    "tactical_ack",
                    null,
                    values,
                    SQLiteDatabase.CONFLICT_REPLACE,
                )
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun displayAcks(): Map<Pair<String, Int>, Long> {
        val campaignId = activeId()
        val found = HashMap<Pair<String, Int>, Long>()
        readableDatabase.query(
            "tactical_ack",
            arrayOf("kind", "object_id", "crc"),
            "campaign_id = ?",
            arrayOf(campaignId),
            null,
            null,
            null,
        ).use { cursor ->
            while (cursor.moveToNext()) {
                found[cursor.getString(0) to cursor.getInt(1)] = cursor.getLong(2) and 0xFFFFFFFFL
            }
        }
        return found
    }

    fun hiddenCrc(kind: String, objectId: Int): Long? {
        val campaignId = activeId()
        readableDatabase.query(
            "tactical_hidden",
            arrayOf("crc"),
            "campaign_id = ? AND kind = ? AND object_id = ?",
            arrayOf(campaignId, kind, objectId.toString()),
            null,
            null,
            null,
        ).use { cursor ->
            if (!cursor.moveToFirst()) return null
            return cursor.getLong(0)
        }
    }

    fun liftHidden(kind: String, objectId: Int) {
        val campaignId = activeId()
        writableDatabase.delete(
            "tactical_hidden",
            "campaign_id = ? AND kind = ? AND object_id = ?",
            arrayOf(campaignId, kind, objectId.toString()),
        )
    }

    fun clearHidden() {
        val campaignId = activeId()
        writableDatabase.delete("tactical_hidden", "campaign_id = ?", arrayOf(campaignId))
    }

    /** Retire les tombstones locaux (campagne active). Pour Récupérer / LWW. */
    fun purgeDeleted(): List<Pair<String, Int>> {
        val campaignId = activeId()
        val keys = ArrayList<Pair<String, Int>>()
        readableDatabase.query(
            "tactical_objects",
            arrayOf("kind", "object_id"),
            "campaign_id = ? AND deleted != 0",
            arrayOf(campaignId),
            null,
            null,
            null,
        ).use { cursor ->
            while (cursor.moveToNext()) {
                keys.add(cursor.getString(0) to cursor.getInt(1))
            }
        }
        if (keys.isNotEmpty()) {
            writableDatabase.delete("tactical_objects", "campaign_id = ? AND deleted != 0", arrayOf(campaignId))
        }
        return keys
    }

    fun nextId(kind: String): Int {
        val campaignId = activeId()
        readableDatabase.rawQuery(
            "SELECT MAX(object_id) FROM tactical_objects WHERE campaign_id = ? AND kind = ?",
            arrayOf(campaignId, kind),
        ).use { cursor ->
            if (!cursor.moveToFirst() || cursor.isNull(0)) return 1
            val next = cursor.getInt(0) + 1
            return if (next > 65535) 1 else next
        }
    }

    fun ensureDefaultCampaign(): Campaign {
        activeCampaign()?.let { return it }
        val existing = listCampaigns().firstOrNull()
        val campaign = existing ?: Campaign(
            TacticalCodec.newCampaignId(),
            TacticalCodec.DEFAULT_CAMPAIGN_NAME,
        ).also { upsertCampaign(it.id, it.name) }
        setMeta("active_campaign", campaign.id)
        return campaign
    }

    fun listCampaigns(): List<Campaign> {
        ensureCampaignTable()
        val db = writableDatabase
        db.beginTransaction()
        try {
            collapseDuplicateCampaignNames(db)
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
        val rows = ArrayList<Campaign>()
        readableDatabase.query(
            "campaigns",
            arrayOf("id", "name"),
            null,
            null,
            null,
            null,
            "name, id",
        ).use { cursor ->
            while (cursor.moveToNext()) {
                rows.add(Campaign(cursor.getString(0), cursor.getString(1) ?: ""))
            }
        }
        return rows
    }

    fun activeCampaign(): Campaign? {
        ensureCampaignTable()
        val id = meta("active_campaign")?.trim().orEmpty()
        if (id.isEmpty()) return null
        readableDatabase.query(
            "campaigns",
            arrayOf("id", "name"),
            "id = ?",
            arrayOf(id),
            null,
            null,
            null,
        ).use { cursor ->
            if (!cursor.moveToFirst()) return null
            return Campaign(cursor.getString(0), cursor.getString(1) ?: "")
        }
    }

    fun upsertCampaign(id: String, name: String): Campaign {
        ensureCampaignTable()
        val cid = id.trim()
        require(cid.isNotEmpty()) { "id de campagne requis" }
        val label = name.trim().ifBlank { TacticalCodec.DEFAULT_CAMPAIGN_NAME }
        val db = writableDatabase
        db.beginTransaction()
        try {
            db.query(
                "campaigns",
                arrayOf("id", "name"),
                "id = ?",
                arrayOf(cid),
                null,
                null,
                null,
            ).use { cursor ->
                if (cursor.moveToFirst()) {
                    if ((cursor.getString(1) ?: "") != label) {
                        val values = ContentValues().apply { put("name", label) }
                        db.update("campaigns", values, "id = ?", arrayOf(cid))
                    }
                    db.setTransactionSuccessful()
                    return Campaign(cid, label)
                }
            }
            db.rawQuery(
                """
                SELECT id, name FROM campaigns
                WHERE lower(trim(name)) = lower(trim(?))
                ORDER BY id
                LIMIT 1
                """.trimIndent(),
                arrayOf(label),
            ).use { cursor ->
                if (cursor.moveToFirst()) {
                    val existingId = cursor.getString(0)
                    if ((cursor.getString(1) ?: "") != label) {
                        val values = ContentValues().apply { put("name", label) }
                        db.update("campaigns", values, "id = ?", arrayOf(existingId))
                    }
                    db.setTransactionSuccessful()
                    return Campaign(existingId, label)
                }
            }
            val values = ContentValues().apply {
                put("id", cid)
                put("name", label)
            }
            db.insertWithOnConflict("campaigns", null, values, SQLiteDatabase.CONFLICT_REPLACE)
            db.setTransactionSuccessful()
            return Campaign(cid, label)
        } finally {
            db.endTransaction()
        }
    }

    fun createCampaign(name: String): Campaign {
        // Toujours une nouvelle ligne (nom unique si collision) — bouton « + ».
        val base = name.trim().ifBlank { TacticalCodec.DEFAULT_CAMPAIGN_NAME }
        ensureCampaignTable()
        val held = HashSet<String>()
        readableDatabase.query("campaigns", arrayOf("name"), null, null, null, null, null).use { cursor ->
            while (cursor.moveToNext()) {
                held.add((cursor.getString(0) ?: "").trim().lowercase())
            }
        }
        var label = base
        var suffix = 2
        while (label.lowercase() in held) {
            label = "$base ($suffix)"
            suffix += 1
        }
        val cid = TacticalCodec.newCampaignId()
        val values = ContentValues().apply {
            put("id", cid)
            put("name", label)
        }
        writableDatabase.insertWithOnConflict("campaigns", null, values, SQLiteDatabase.CONFLICT_REPLACE)
        return Campaign(cid, label)
    }

    fun setActiveCampaign(id: String, name: String? = null, raz: Boolean = true): Campaign {
        // Match par id : bascule = filtre (pas de remap nom, pas de DELETE objets).
        val cid = id.trim()
        require(cid.isNotEmpty()) { "id de campagne requis" }
        ensureCampaignTable()
        val db = writableDatabase
        db.beginTransaction()
        try {
            var label = name?.trim().orEmpty()
            db.query(
                "campaigns",
                arrayOf("id", "name"),
                "id = ?",
                arrayOf(cid),
                null,
                null,
                null,
            ).use { cursor ->
                if (cursor.moveToFirst()) {
                    val existing = cursor.getString(1) ?: ""
                    if (label.isEmpty()) label = existing
                    if (label.isNotEmpty() && label != existing) {
                        db.update(
                            "campaigns",
                            ContentValues().apply { put("name", label) },
                            "id = ?",
                            arrayOf(cid),
                        )
                    }
                } else {
                    if (label.isEmpty()) label = TacticalCodec.DEFAULT_CAMPAIGN_NAME
                    db.insertWithOnConflict(
                        "campaigns",
                        null,
                        ContentValues().apply {
                            put("id", cid)
                            put("name", label)
                        },
                        SQLiteDatabase.CONFLICT_REPLACE,
                    )
                }
            }
            if (label.isEmpty()) label = campaignName(cid)
            // Objets isolés par campaign_id : raz ne touche que last_sync / active.
            if (raz) {
                setMetaLocked(db, "last_sync", "0")
            }
            setMetaLocked(db, "active_campaign", cid)
            db.setTransactionSuccessful()
            return Campaign(cid, label)
        } finally {
            db.endTransaction()
        }
    }

    /** Efface une campagne + objets/hidden. Active une autre ou en crée une vide. */
    fun deleteCampaign(id: String): Campaign {
        val cid = id.trim()
        require(cid.isNotEmpty()) { "id de campagne requis" }
        val db = writableDatabase
        db.beginTransaction()
        try {
            db.delete("tactical_objects", "campaign_id = ?", arrayOf(cid))
            db.delete("tactical_hidden", "campaign_id = ?", arrayOf(cid))
            db.delete("tactical_ack", "campaign_id = ?", arrayOf(cid))
            db.delete("truth_snapshots", "campaign_id = ?", arrayOf(cid))
            db.delete("campaigns", "id = ?", arrayOf(cid))
            var next: Campaign? = null
            db.query(
                "campaigns",
                arrayOf("id", "name"),
                null,
                null,
                null,
                null,
                "name, id",
                "1",
            ).use { cursor ->
                if (cursor.moveToFirst()) {
                    next = Campaign(cursor.getString(0), cursor.getString(1) ?: TacticalCodec.DEFAULT_CAMPAIGN_NAME)
                }
            }
            if (next == null) {
                val freshId = TacticalCodec.newCampaignId()
                val values = ContentValues().apply {
                    put("id", freshId)
                    put("name", TacticalCodec.DEFAULT_CAMPAIGN_NAME)
                }
                db.insertWithOnConflict("campaigns", null, values, SQLiteDatabase.CONFLICT_REPLACE)
                next = Campaign(freshId, TacticalCodec.DEFAULT_CAMPAIGN_NAME)
            }
            setMetaLocked(db, "last_sync", "0")
            setMetaLocked(db, "active_campaign", next!!.id)
            db.setTransactionSuccessful()
            return next!!
        } finally {
            db.endTransaction()
        }
    }

    private fun collapseDuplicateCampaignNames(db: SQLiteDatabase) {
        val rows = ArrayList<Pair<String, String>>()
        db.query("campaigns", arrayOf("id", "name"), null, null, null, null, "name, id").use { cursor ->
            while (cursor.moveToNext()) {
                rows.add(cursor.getString(0) to (cursor.getString(1) ?: ""))
            }
        }
        if (rows.size < 2) return
        var active = meta("active_campaign")?.trim().orEmpty()
        val groups = linkedMapOf<String, MutableList<Pair<String, String>>>()
        for (row in rows) {
            val key = row.second.trim().lowercase()
            groups.getOrPut(key) { ArrayList() }.add(row)
        }
        for (members in groups.values) {
            if (members.size < 2) continue
            val ids = members.map { it.first }
            val keeper = if (active in ids) active else ids[0]
            for (loser in ids) {
                if (loser == keeper) continue
                db.execSQL(
                    """
                    UPDATE tactical_objects
                    SET campaign_id = ?
                    WHERE campaign_id = ?
                      AND NOT EXISTS (
                        SELECT 1 FROM tactical_objects AS other
                        WHERE other.campaign_id = ?
                          AND other.kind = tactical_objects.kind
                          AND other.object_id = tactical_objects.object_id
                      )
                    """.trimIndent(),
                    arrayOf(keeper, loser, keeper),
                )
                db.delete("tactical_objects", "campaign_id = ?", arrayOf(loser))
                db.execSQL(
                    """
                    UPDATE tactical_hidden
                    SET campaign_id = ?
                    WHERE campaign_id = ?
                      AND NOT EXISTS (
                        SELECT 1 FROM tactical_hidden AS other
                        WHERE other.campaign_id = ?
                          AND other.kind = tactical_hidden.kind
                          AND other.object_id = tactical_hidden.object_id
                      )
                    """.trimIndent(),
                    arrayOf(keeper, loser, keeper),
                )
                db.delete("tactical_hidden", "campaign_id = ?", arrayOf(loser))
                db.delete("campaigns", "id = ?", arrayOf(loser))
                if (active == loser) {
                    setMetaLocked(db, "active_campaign", keeper)
                    active = keeper
                }
            }
        }
    }

    fun hasTacticalWork(): Boolean {
        val campaignId = activeId()
        readableDatabase.rawQuery(
            "SELECT 1 FROM tactical_objects WHERE campaign_id = ? LIMIT 1",
            arrayOf(campaignId),
        ).use { cursor ->
            return cursor.moveToFirst()
        }
    }

    private fun campaignName(id: String): String {
        readableDatabase.query(
            "campaigns",
            arrayOf("name"),
            "id = ?",
            arrayOf(id),
            null,
            null,
            null,
        ).use { cursor ->
            if (!cursor.moveToFirst()) return TacticalCodec.DEFAULT_CAMPAIGN_NAME
            return cursor.getString(0).ifBlank { TacticalCodec.DEFAULT_CAMPAIGN_NAME }
        }
    }

    private fun ensureCampaignTable() {
        writableDatabase.execSQL(
            """
            CREATE TABLE IF NOT EXISTS campaigns (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL
            )
            """.trimIndent(),
        )
    }

    /** Nœuds exclus du verdict sync canal. */
    fun syncIgnore(): Set<String> {
        val found = HashSet<String>()
        readableDatabase.query("sync_ignore", arrayOf("node_id"), null, null, null, null, null)
            .use { cursor ->
                while (cursor.moveToNext()) {
                    val id = cursor.getString(0)?.trim().orEmpty()
                    if (id.isNotEmpty()) found.add(id)
                }
            }
        return found
    }

    fun setSyncIgnore(nodeId: String, ignored: Boolean) {
        val id = nodeId.trim()
        if (id.isEmpty()) return
        val db = writableDatabase
        if (ignored) {
            val values = ContentValues().apply { put("node_id", id) }
            db.insertWithOnConflict("sync_ignore", null, values, SQLiteDatabase.CONFLICT_IGNORE)
        } else {
            db.delete("sync_ignore", "node_id = ?", arrayOf(id))
        }
    }

    /** Mémorise les empreintes vivantes pour un ``set_crc`` (LRU par campagne). */
    fun saveTruthSnapshot(campaignId: String, setCrc: Long, fingerprints: List<InventoryItem>) {
        val cid = campaignId.trim()
        if (cid.isEmpty()) return
        val crc = setCrc and 0xffffffffL
        val blob = TacticalCodec.packFingerprintBlob(fingerprints)
        val now = (System.currentTimeMillis() / 1000L)
        val db = writableDatabase
        db.beginTransaction()
        try {
            val values = ContentValues().apply {
                put("campaign_id", cid)
                put("set_crc", crc)
                put("fingerprints", blob)
                put("saved_at", now)
            }
            db.insertWithOnConflict("truth_snapshots", null, values, SQLiteDatabase.CONFLICT_REPLACE)
            db.rawQuery(
                """
                SELECT set_crc FROM truth_snapshots
                WHERE campaign_id = ?
                ORDER BY saved_at DESC
                """.trimIndent(),
                arrayOf(cid),
            ).use { cursor ->
                val keep = ArrayList<Long>()
                while (cursor.moveToNext()) keep.add(cursor.getLong(0) and 0xffffffffL)
                if (keep.size > TacticalCodec.TRUTH_SNAPSHOT_MAX) {
                    for (drop in keep.drop(TacticalCodec.TRUTH_SNAPSHOT_MAX)) {
                        db.delete(
                            "truth_snapshots",
                            "campaign_id = ? AND set_crc = ?",
                            arrayOf(cid, drop.toString()),
                        )
                    }
                }
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    /** Empreintes mémorisées pour ``set_crc``, ou null si inconnu / corrompu. */
    fun loadTruthSnapshot(campaignId: String, setCrc: Long): List<InventoryItem>? {
        val cid = campaignId.trim()
        if (cid.isEmpty()) return null
        val crc = setCrc and 0xffffffffL
        readableDatabase.query(
            "truth_snapshots",
            arrayOf("fingerprints"),
            "campaign_id = ? AND set_crc = ?",
            arrayOf(cid, crc.toString()),
            null,
            null,
            null,
        ).use { cursor ->
            if (!cursor.moveToFirst()) return null
            val blob = cursor.getBlob(0) ?: return null
            return TacticalCodec.unpackFingerprintBlob(blob)
        }
    }

    /** Delta local vs snapshot ``set_crc`` : null si hash inconnu, sinon objets à soigner. */
    fun objectsAfterTruthCrc(setCrc: Long, objects: List<TacticalObject>): List<TacticalObject>? {
        val cid = activeCampaign()?.id?.trim().orEmpty()
        if (cid.isEmpty()) return null
        val fingerprints = loadTruthSnapshot(cid, setCrc) ?: return null
        return TacticalCodec.objectsAbsentFromFingerprints(objects, fingerprints)
    }

    private fun meta(key: String): String? {
        readableDatabase.query(
            "app_meta",
            arrayOf("value"),
            "key = ?",
            arrayOf(key),
            null,
            null,
            null,
        ).use { cursor ->
            if (!cursor.moveToFirst()) return null
            return cursor.getString(0)
        }
    }

    private fun setMeta(key: String, value: String) {
        setMetaLocked(writableDatabase, key, value)
    }

    private fun setMetaLocked(db: SQLiteDatabase, key: String, value: String) {
        val values = ContentValues().apply {
            put("key", key)
            put("value", value)
        }
        db.insertWithOnConflict("app_meta", null, values, SQLiteDatabase.CONFLICT_REPLACE)
    }

    private fun encodePoints(points: List<LatLon>): String {
        val array = JSONArray()
        for (point in points) {
            array.put(JSONArray().put(point.lat).put(point.lon))
        }
        return array.toString()
    }

    private fun decodePoints(raw: String): List<LatLon> {
        val array = JSONArray(raw)
        return List(array.length()) { index ->
            val pair = array.getJSONArray(index)
            LatLon(pair.getDouble(0), pair.getDouble(1))
        }
    }
}
