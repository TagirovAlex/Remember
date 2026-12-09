package ru.homebug.remember.data

import android.content.Context
import ru.homebug.remember.data.update.UpdateChecker
import ru.homebug.remember.data.update.UpdateRepository

/** Process-wide singletons for the session store, repository and updater. */
object AppGraph {

    @Volatile
    private var repository: Repository? = null

    @Volatile
    private var checker: UpdateChecker? = null

    @Volatile
    private var updater: UpdateRepository? = null

    fun repository(context: Context): Repository =
        repository ?: synchronized(this) {
            repository ?: Repository(SessionStore(context.applicationContext))
                .also { repository = it }
        }

    fun updateChecker(context: Context): UpdateChecker =
        checker ?: synchronized(this) {
            checker ?: UpdateChecker(context.applicationContext)
                .also { checker = it }
        }

    fun updateRepository(context: Context): UpdateRepository =
        updater ?: synchronized(this) {
            updater ?: UpdateRepository(context.applicationContext)
                .also { updater = it }
        }
}
