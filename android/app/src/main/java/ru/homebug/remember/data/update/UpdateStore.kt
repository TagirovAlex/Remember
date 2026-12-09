package ru.homebug.remember.data.update

import android.content.Context
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map

private val Context.updateDataStore by preferencesDataStore(name = "update_check")

/** Persists when a non-mandatory update dialog was last shown. */
class UpdateStore(context: Context) {

    private val dataStore = context.applicationContext.updateDataStore
    private val lastShownKey = longPreferencesKey("last_shown_ms")

    suspend fun lastShownMillis(): Long =
        dataStore.data.map { it[lastShownKey] ?: 0L }.first()

    suspend fun markShown(now: Long = System.currentTimeMillis()) {
        dataStore.edit { it[lastShownKey] = now }
    }
}
