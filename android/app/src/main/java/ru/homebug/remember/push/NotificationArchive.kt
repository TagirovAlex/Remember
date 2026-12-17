package ru.homebug.remember.push

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.withContext

/** One push notification stored locally on the device. */
data class ArchivedNotification(
    val id: Long,
    val title: String,
    val body: String,
    val type: String?,
    val receivedAt: Long,
)

/**
 * Local SQLite archive of received push notifications.
 *
 * Keeps the latest [MAX_ITEMS] messages, deduplicated by FCM message id.
 * [revision] is bumped after a successful insert or clear so the UI can reload.
 */
object NotificationArchive {

    private const val DB_NAME = "remember_notifications.db"
    private const val DB_VERSION = 1
    private const val TABLE = "notifications"
    private const val MAX_ITEMS = 500

    private val _revision = MutableStateFlow(0L)
    val revision: StateFlow<Long> = _revision.asStateFlow()

    @Volatile
    private var helper: ArchiveHelper? = null

    private fun helper(context: Context): ArchiveHelper {
        helper?.let { return it }
        return synchronized(this) {
            helper ?: ArchiveHelper(context.applicationContext).also { helper = it }
        }
    }

    /**
     * Store one received notification (synchronous; call from an IO dispatcher).
     *
     * A blank [body] falls back to [title], a blank [type] becomes null and a
     * blank [messageId] is stored as null (so it never deduplicates).
     */
    fun record(
        context: Context,
        title: String,
        body: String,
        type: String?,
        messageId: String?,
    ) {
        val normalizedTitle = title.ifBlank { "Напоминание" }
        val normalizedBody = body.ifBlank { normalizedTitle }
        val normalizedType = type?.takeIf { it.isNotBlank() }
        val normalizedMessageId = messageId?.takeIf { it.isNotBlank() }
        val inserted = insert(
            helper = helper(context),
            title = normalizedTitle,
            body = normalizedBody,
            type = normalizedType,
            messageId = normalizedMessageId,
            receivedAt = System.currentTimeMillis(),
        )
        if (inserted) {
            _revision.update { it + 1 }
        }
    }

    /** Read up to [MAX_ITEMS] archived notifications, newest first. */
    suspend fun list(context: Context): List<ArchivedNotification> =
        withContext(Dispatchers.IO) {
            val database = helper(context).readableDatabase
            val items = mutableListOf<ArchivedNotification>()
            database.query(
                TABLE,
                arrayOf("id", "title", "body", "type", "received_at"),
                null,
                null,
                null,
                null,
                "received_at DESC, id DESC",
                MAX_ITEMS.toString(),
            ).use { cursor ->
                val idIndex = cursor.getColumnIndexOrThrow("id")
                val titleIndex = cursor.getColumnIndexOrThrow("title")
                val bodyIndex = cursor.getColumnIndexOrThrow("body")
                val typeIndex = cursor.getColumnIndexOrThrow("type")
                val receivedAtIndex = cursor.getColumnIndexOrThrow("received_at")
                while (cursor.moveToNext()) {
                    items.add(
                        ArchivedNotification(
                            id = cursor.getLong(idIndex),
                            title = cursor.getString(titleIndex) ?: "",
                            body = cursor.getString(bodyIndex) ?: "",
                            type = if (cursor.isNull(typeIndex)) null else cursor.getString(typeIndex),
                            receivedAt = cursor.getLong(receivedAtIndex),
                        ),
                    )
                }
            }
            items
        }

    /** Delete every archived notification. */
    suspend fun clear(context: Context) {
        withContext(Dispatchers.IO) {
            helper(context).writableDatabase.delete(TABLE, null, null)
        }
        _revision.update { it + 1 }
    }

    private fun insert(
        helper: ArchiveHelper,
        title: String,
        body: String,
        type: String?,
        messageId: String?,
        receivedAt: Long,
    ): Boolean {
        val database = helper.writableDatabase
        database.beginTransaction()
        try {
            val values = ContentValues().apply {
                if (messageId == null) putNull("message_id") else put("message_id", messageId)
                put("title", title)
                put("body", body)
                if (type == null) putNull("type") else put("type", type)
                put("received_at", receivedAt)
            }
            val rowId = database.insertWithOnConflict(
                TABLE,
                null,
                values,
                SQLiteDatabase.CONFLICT_IGNORE,
            )
            if (rowId == -1L) return false
            database.execSQL(
                "DELETE FROM $TABLE WHERE id NOT IN (" +
                    "SELECT id FROM $TABLE ORDER BY received_at DESC, id DESC LIMIT $MAX_ITEMS)",
            )
            database.setTransactionSuccessful()
            return true
        } finally {
            database.endTransaction()
        }
    }

    private class ArchiveHelper(context: Context) : SQLiteOpenHelper(
        context.applicationContext,
        DB_NAME,
        null,
        DB_VERSION,
    ) {
        override fun onCreate(db: SQLiteDatabase) {
            db.execSQL(
                "CREATE TABLE $TABLE (" +
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, " +
                    "message_id TEXT UNIQUE, " +
                    "title TEXT NOT NULL, " +
                    "body TEXT NOT NULL, " +
                    "type TEXT, " +
                    "received_at INTEGER NOT NULL)",
            )
            db.execSQL("CREATE INDEX idx_notifications_received_at ON $TABLE (received_at DESC)")
        }

        override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
            db.execSQL("DROP TABLE IF EXISTS $TABLE")
            onCreate(db)
        }
    }
}
