package ru.homebug.remember.data

import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.JsonElement
import ru.homebug.remember.BuildConfig

/**
 * Combines [ApiClient] with [SessionStore].
 *
 * Authenticated calls transparently retry once after refreshing the access
 * token from the remembered device. When the refresh fails the caller gets a
 * [SessionExpiredException] and the UI returns to the login screen.
 */
class Repository(
    val session: SessionStore,
    private val api: ApiClient = ApiClient(BuildConfig.API_BASE_URL),
) {

    private val refreshMutex = Mutex()

    suspend fun login(username: String, password: String, deviceName: String): AuthResponse {
        val response = api.login(
            LoginRequest(
                username = username,
                password = password,
                deviceName = deviceName,
                rememberDevice = true,
            ),
        )
        if (response.accessToken != null) saveSession(response, username)
        return response
    }

    suspend fun loginTwoFactor(
        challenge: String,
        code: String,
        deviceName: String,
        username: String,
    ): AuthResponse {
        val response = api.loginTwoFactor(
            TwoFactorRequest(
                challenge = challenge,
                code = code,
                deviceName = deviceName,
                rememberDevice = true,
            ),
        )
        if (response.accessToken != null) saveSession(response, username)
        return response
    }

    /** Refresh the access token using the stored device token. */
    suspend fun refreshDeviceSession(expectToken: String? = null) {
        val deviceToken = session.deviceToken ?: throw SessionExpiredException()
        refreshMutex.withLock {
            // Another request may have refreshed while this one waited for the lock.
            if (expectToken != null) {
                val current = session.accessToken
                if (!current.isNullOrBlank() && current != expectToken) return
            }
            try {
                val response = api.refresh(RefreshRequest(deviceToken))
                val access = response.accessToken ?: throw SessionExpiredException()
                session.accessToken = access
            } catch (error: ApiException) {
                if (error.code == 401) {
                    session.clearTokens()
                    throw SessionExpiredException()
                }
                throw error
            }
        }
    }

    suspend fun dashboard(): Dashboard = authed { api.dashboard(it) }

    suspend fun me(): Profile = authed { api.me(it) }

    suspend fun setTheme(theme: String) {
        authed { api.updateTheme(it, theme) }
    }

    suspend fun adminStatus(): AdminStatus = authed { api.adminStatus(it) }

    suspend fun adminSettings(): List<AdminSetting> = authed { api.adminSettings(it) }

    suspend fun saveAdminSettings(values: Map<String, JsonElement>) {
        authed { api.updateAdminSettings(it, values) }
    }

    suspend fun startBot() {
        authed { api.startBot(it) }
    }

    suspend fun stopBot() {
        authed { api.stopBot(it) }
    }

    suspend fun servers(): List<Server> = authed { api.servers(it) }

    suspend fun createServer(payload: ServerCreate): Server =
        authed { api.createServer(it, payload) }

    suspend fun setServerActive(id: Int, active: Boolean): Server =
        authed { api.patchServer(it, id, ServerPatch(isActive = active)) }

    suspend fun payServer(id: Int): PayResult = authed { api.payServer(it, id) }

    suspend fun subscriptions(): List<Subscription> = authed { api.subscriptions(it) }

    suspend fun createSubscription(payload: SubscriptionCreate): Subscription =
        authed { api.createSubscription(it, payload) }

    suspend fun paySubscription(id: Int): PayResult =
        authed { api.paySubscription(it, id) }

    suspend fun reminders(): List<Reminder> = authed { api.reminders(it) }

    suspend fun archivedReminders(): List<Reminder> = authed { api.archivedReminders(it) }

    suspend fun createReminder(payload: ReminderPatch): Reminder =
        authed { api.createReminder(it, payload) }

    suspend fun toggleReminder(id: Int): Reminder =
        authed { api.toggleReminder(it, id) }

    suspend fun updateReminder(id: Int, payload: ReminderPatch): Reminder =
        authed { api.patchReminder(it, id, payload) }

    suspend fun deleteReminder(id: Int): DeleteResult =
        authed { api.deleteReminder(it, id) }

    suspend fun expenses(): List<Expense> = authed { api.expenses(it) }

    suspend fun createExpense(payload: ExpenseCreate): Expense =
        authed { api.createExpense(it, payload) }

    suspend fun deleteExpense(id: Int): DeleteResult =
        authed { api.deleteExpense(it, id) }

    suspend fun payments(): List<Payment> = authed { api.payments(it) }

    suspend fun devices(): List<Device> =
        authed { api.devices(it, session.deviceToken) }

    suspend fun revokeDevice(id: Int): DeleteResult =
        authed { api.revokeDevice(it, id) }

    /** Send the current FCM token for the remembered device. */
    suspend fun registerPushToken(token: String) {
        val deviceId = session.deviceId ?: return
        authed { api.registerPush(it, deviceId, token) }
    }

    suspend fun setPushEnabled(deviceId: Int, enabled: Boolean) {
        authed { api.updatePush(it, deviceId, enabled) }
    }

    suspend fun deletePush(deviceId: Int) {
        authed { api.deletePush(it, deviceId) }
    }

    private fun saveSession(response: AuthResponse, username: String) {
        response.accessToken?.let { session.accessToken = it }
        response.deviceToken?.let { session.deviceToken = it }
        response.deviceId?.let { session.deviceId = it }
        session.username = username
    }

    private suspend fun <T> authed(block: suspend (String) -> T): T {
        var token = session.accessToken
        if (token.isNullOrBlank()) {
            refreshDeviceSession()
            token = session.accessToken ?: throw SessionExpiredException()
        }

        return try {
            block(token)
        } catch (error: ApiException) {
            if (error.code != 401) throw error
            val current = session.accessToken
            if (current.isNullOrBlank() || current == token) {
                refreshDeviceSession(expectToken = token)
            }
            val refreshed = session.accessToken ?: throw SessionExpiredException()
            try {
                block(refreshed)
            } catch (retry: ApiException) {
                if (retry.code == 401) {
                    session.clearTokens()
                    throw SessionExpiredException()
                }
                throw retry
            }
        }
    }
}
