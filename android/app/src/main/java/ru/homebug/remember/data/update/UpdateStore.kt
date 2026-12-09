package ru.homebug.remember.data.update

import android.content.Context
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map

private val Context.updateDataStore by preferencesDataStore(name = "update_check")

/** Persists when the update manifest was last checked. */
class UpdateStore(context: Context) {

    private val dataStore = context.applicationContext.updateDataStore
    private val lastCheckKey = longPreferencesKey("last_check_ms")

    suspend fun lastCheckMillis(): Long =
        dataStore.data.map { it[lastCheckKey] ?: 0L }.first()

    suspend fun markChecked(now: Long = System.currentTimeMillis()) {
        dataStore.edit { it[lastCheckKey] = now }
    }
}
