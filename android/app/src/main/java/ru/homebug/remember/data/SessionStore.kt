package ru.homebug.remember.data

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/**
 * Persists the access token, the opaque device token and the username.
 *
 * Values are cached in memory; [load] reads the encrypted preferences on an IO
 * dispatcher and every write is persisted in the background. This keeps the
 * Android Keystore off the main thread. If the Keystore is unavailable the
 * store falls back to memory only, so the app keeps working but loses the
 * remembered device on restart.
 */
class SessionStore(context: Context) {

    private val appContext = context.applicationContext
    private val memory = mutableMapOf<String, String>()
    private val lock = Any()
    private val loadMutex = Mutex()
    private val persistScope = CoroutineScope(
        SupervisorJob() + Dispatchers.IO.limitedParallelism(1),
    )

    private var prefs: SharedPreferences? = null

    /** Load encrypted preferences into memory; safe to call from the main thread. */
    suspend fun load() {
        loadMutex.withLock {
            withContext(Dispatchers.IO) {
                if (synchronized(lock) { prefs != null }) return@withContext
                val created = createPreferences()
                synchronized(lock) {
                    prefs = created
                    if (created != null) {
                        KEYS.forEach { key ->
                            created.getString(key, null)?.let { memory[key] = it }
                        }
                    }
                }
            }
        }
    }

    var accessToken: String?
        get() = read(KEY_ACCESS)
        set(value) = store(mapOf(KEY_ACCESS to value))

    var deviceToken: String?
        get() = read(KEY_DEVICE)
        set(value) = store(mapOf(KEY_DEVICE to value))

    var deviceId: Int?
        get() = read(KEY_DEVICE_ID)?.toIntOrNull()
        set(value) = store(mapOf(KEY_DEVICE_ID to value?.toString()))

    var username: String?
        get() = read(KEY_USERNAME)
        set(value) = store(mapOf(KEY_USERNAME to value))

    /** Last FCM token received from Firebase; sent to the backend after login. */
    var fcmToken: String?
        get() = read(KEY_FCM)
        set(value) = store(mapOf(KEY_FCM to value))

    fun hasDeviceToken(): Boolean = !deviceToken.isNullOrBlank()

    /** Forget the session but keep the username for the login form. */
    fun clearTokens() {
        store(
            mapOf(
                KEY_ACCESS to null,
                KEY_DEVICE to null,
                KEY_DEVICE_ID to null,
            ),
        )
    }

    /** Forget everything, including the remembered username. */
    fun clearAll() {
        store(
            mapOf(
                KEY_ACCESS to null,
                KEY_DEVICE to null,
                KEY_DEVICE_ID to null,
                KEY_USERNAME to null,
                KEY_FCM to null,
            ),
        )
    }

    private fun createPreferences(): SharedPreferences? = runCatching {
        val masterKey = MasterKey.Builder(appContext)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
            .build()
        EncryptedSharedPreferences.create(
            appContext,
            "remember_session",
            masterKey,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
        )
    }.getOrNull()

    private fun read(key: String): String? = synchronized(lock) { memory[key] }

    private fun store(updates: Map<String, String?>) {
        synchronized(lock) {
            updates.forEach { (key, value) ->
                if (value == null) memory.remove(key) else memory[key] = value
            }
        }
        persistScope.launch {
            val target = synchronized(lock) { prefs } ?: return@launch
            val editor = target.edit()
            updates.forEach { (key, value) ->
                if (value == null) editor.remove(key) else editor.putString(key, value)
            }
            editor.apply()
        }
    }

    private companion object {
        const val KEY_ACCESS = "access_token"
        const val KEY_DEVICE = "device_token"
        const val KEY_DEVICE_ID = "device_id"
        const val KEY_USERNAME = "username"
        const val KEY_FCM = "fcm_token"
        val KEYS = listOf(KEY_ACCESS, KEY_DEVICE, KEY_DEVICE_ID, KEY_USERNAME, KEY_FCM)
    }
}
