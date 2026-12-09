package ru.homebug.remember.push

import android.content.Context
import com.google.firebase.messaging.FirebaseMessaging
import kotlinx.coroutines.tasks.await
import ru.homebug.remember.data.AppGraph
import ru.homebug.remember.data.Repository
import ru.homebug.remember.data.SessionStore

/**
 * Keeps the FCM token in [SessionStore] and mirrors it to the backend device.
 *
 * Registration is best-effort: transport or API errors are swallowed so a
 * failed push setup never blocks login or data loading. The next app start (or
 * the next token rotation) retries automatically.
 */
object PushRegistrar {

    @Volatile
    private var suppressed = false

    /** Resume registration after a successful login. */
    fun onLogin() {
        suppressed = false
    }

    /** Stop sending tokens while an explicit logout is in progress. */
    fun suppress() {
        suppressed = true
    }

    /** Fetch the current Firebase token and keep it locally for a later login. */
    suspend fun cacheToken(session: SessionStore) {
        val token = currentToken() ?: return
        session.fcmToken = token
    }

    /** Send the stored (or freshly fetched) token for the remembered device. */
    suspend fun register(repository: Repository) {
        if (suppressed) return
        val session = repository.session
        val token = session.fcmToken ?: currentToken() ?: return
        session.fcmToken = token

        if (session.deviceId == null) return
        if (session.accessToken.isNullOrBlank() && !session.hasDeviceToken()) return

        runCatching { repository.registerPushToken(token) }
    }

    /** Called from [RememberMessagingService] when Firebase rotates the token. */
    suspend fun onNewToken(context: Context, token: String) {
        val repository = AppGraph.repository(context)
        repository.session.load()
        repository.session.fcmToken = token

        if (suppressed) return
        val session = repository.session
        if (session.deviceId == null) return
        if (session.accessToken.isNullOrBlank() && !session.hasDeviceToken()) return

        runCatching { repository.registerPushToken(token) }
    }

    private suspend fun currentToken(): String? =
        runCatching { FirebaseMessaging.getInstance().token.await() }.getOrNull()
}
