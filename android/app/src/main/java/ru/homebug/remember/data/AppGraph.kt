package ru.homebug.remember.data

import android.content.Context

/** Process-wide singleton for the session store and repository. */
object AppGraph {

    @Volatile
    private var repository: Repository? = null

    fun repository(context: Context): Repository =
        repository ?: synchronized(this) {
            repository ?: Repository(SessionStore(context.applicationContext))
                .also { repository = it }
        }
}
