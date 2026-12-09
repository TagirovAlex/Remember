package ru.homebug.remember.data.update

import android.content.Context
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import okhttp3.OkHttpClient
import okhttp3.Request
import ru.homebug.remember.BuildConfig

/**
 * Fetches the release manifest and decides whether a newer build is available.
 *
 * Network and parse failures are swallowed: an update check must never break
 * login or data loading. Non-mandatory dialogs are throttled through [UpdateStore].
 */
class UpdateChecker(
    context: Context,
    private val store: UpdateStore = UpdateStore(context),
    private val client: OkHttpClient = defaultClient(),
) {

    private val appContext = context.applicationContext
    private val json = Json { ignoreUnknownKeys = true }

    suspend fun check(force: Boolean = false): UpdateManifest? = withContext(Dispatchers.IO) {
        // Always read the manifest: only the dialog for non-mandatory updates is
        // throttled. Mandatory releases must be noticed on every app start.
        val manifest = fetch() ?: return@withContext null
        if (manifest.versionCode <= currentVersionCode()) return@withContext null

        if (!force && !manifest.mandatory) {
            val now = System.currentTimeMillis()
            val lastShown = store.lastShownMillis()
            if (lastShown > 0 && now - lastShown < CHECK_INTERVAL_MS) {
                return@withContext null
            }
        }

        manifest
    }

    /** Remember that a non-mandatory update dialog was shown to the user. */
    suspend fun markShown() = withContext(Dispatchers.IO) {
        store.markShown()
    }

    private fun fetch(): UpdateManifest? = runCatching {
        val request = Request.Builder()
            .url(BuildConfig.UPDATE_MANIFEST_URL)
            .header("Accept", "application/json")
            .build()
        client.newCall(request).execute().use { response ->
            if (!response.isSuccessful) return@runCatching null
            val body = response.body?.string().orEmpty()
            json.decodeFromString(UpdateManifest.serializer(), body)
        }
    }.getOrNull()

    private fun currentVersionCode(): Long {
        val info = appContext.packageManager.getPackageInfo(appContext.packageName, 0)
        return info.longVersionCode
    }

    private companion object {
        const val CHECK_INTERVAL_MS = 6L * 60 * 60 * 1000

        fun defaultClient(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .build()
    }
}
