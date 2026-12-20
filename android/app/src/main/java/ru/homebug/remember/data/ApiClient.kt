package ru.homebug.remember.data

import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.DeserializationStrategy
import kotlinx.serialization.KSerializer
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody

/**
 * Thin OkHttp wrapper over the `/api/v1` JSON contract.
 *
 * Every method either returns a decoded DTO or throws [ApiException] with the
 * HTTP code and the server-provided `detail` message.
 */
class ApiClient(private val baseUrl: String) {

    private val json = Json {
        ignoreUnknownKeys = true
        explicitNulls = false
        encodeDefaults = true
    }

    /** Patch payloads must carry explicit nulls so cleared optional fields are reset. */
    private val patchJson = Json {
        ignoreUnknownKeys = true
        explicitNulls = true
        encodeDefaults = true
    }

    private val client = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(40, TimeUnit.SECONDS)
        .writeTimeout(40, TimeUnit.SECONDS)
        .build()

    private val jsonMedia = "application/json; charset=utf-8".toMediaType()

    suspend fun login(payload: LoginRequest): AuthResponse =
        call("POST", "auth/login", null, json.encodeToString(payload), AuthResponse.serializer())

    suspend fun loginTwoFactor(payload: TwoFactorRequest): AuthResponse =
        call("POST", "auth/2fa", null, json.encodeToString(payload), AuthResponse.serializer())

    suspend fun refresh(payload: RefreshRequest): AuthResponse =
        call("POST", "auth/refresh", null, json.encodeToString(payload), AuthResponse.serializer())

    suspend fun me(token: String): Profile =
        call("GET", "me", token, null, Profile.serializer())

    suspend fun updateTheme(token: String, theme: String) {
        withContext(Dispatchers.IO) {
            request("PATCH", "me", json.encodeToString(ThemePatch(theme)), token, emptyMap())
        }
    }

    suspend fun adminStatus(token: String): AdminStatus =
        call("GET", "admin/status", token, null, AdminStatus.serializer())

    suspend fun adminSettings(token: String): List<AdminSetting> =
        items("admin/settings", token, AdminSetting.serializer())

    suspend fun updateAdminSettings(token: String, values: Map<String, JsonElement>) {
        withContext(Dispatchers.IO) {
            request(
                "PATCH",
                "admin/settings",
                json.encodeToString(AdminSettingsPatch(values)),
                token,
                emptyMap(),
            )
        }
    }

    suspend fun startBot(token: String) {
        withContext(Dispatchers.IO) {
            request("POST", "admin/bot/start", null, token, emptyMap())
        }
    }

    suspend fun stopBot(token: String) {
        withContext(Dispatchers.IO) {
            request("POST", "admin/bot/stop", null, token, emptyMap())
        }
    }

    suspend fun dashboard(token: String): Dashboard =
        call("GET", "dashboard", token, null, Dashboard.serializer())

    suspend fun servers(token: String): List<Server> =
        items("servers", token, Server.serializer())

    suspend fun createServer(token: String, payload: ServerCreate): Server =
        call("POST", "servers", token, json.encodeToString(payload), Server.serializer())

    suspend fun patchServer(token: String, id: Int, payload: ServerPatch): Server =
        call("PATCH", "servers/$id", token, json.encodeToString(payload), Server.serializer())

    suspend fun payServer(token: String, id: Int): PayResult =
        call("POST", "servers/$id/pay", token, "{}", PayResult.serializer())

    suspend fun subscriptions(token: String): List<Subscription> =
        items("subscriptions", token, Subscription.serializer())

    suspend fun createSubscription(token: String, payload: SubscriptionCreate): Subscription =
        call("POST", "subscriptions", token, json.encodeToString(payload), Subscription.serializer())

    suspend fun paySubscription(token: String, id: Int): PayResult =
        call("POST", "subscriptions/$id/pay", token, "{}", PayResult.serializer())

    suspend fun reminders(token: String): List<Reminder> =
        items("reminders", token, Reminder.serializer())

    suspend fun archivedReminders(token: String): List<Reminder> =
        items("reminders/archive", token, Reminder.serializer())

    suspend fun createReminder(token: String, payload: ReminderPatch): Reminder =
        call(
            "POST",
            "reminders",
            token,
            patchJson.encodeToString(payload),
            Reminder.serializer(),
        )

    suspend fun toggleReminder(token: String, id: Int): Reminder =
        call("POST", "reminders/$id/toggle", token, "{}", Reminder.serializer())

    suspend fun patchReminder(token: String, id: Int, payload: ReminderPatch): Reminder =
        call(
            "PATCH",
            "reminders/$id",
            token,
            patchJson.encodeToString(payload),
            Reminder.serializer(),
        )

    suspend fun deleteReminder(token: String, id: Int): DeleteResult =
        call("DELETE", "reminders/$id", token, null, DeleteResult.serializer())

    suspend fun expenses(token: String): List<Expense> =
        items("expenses", token, Expense.serializer())

    suspend fun createExpense(token: String, payload: ExpenseCreate): Expense =
        call("POST", "expenses", token, json.encodeToString(payload), Expense.serializer())

    suspend fun deleteExpense(token: String, id: Int): DeleteResult =
        call("DELETE", "expenses/$id", token, null, DeleteResult.serializer())

    suspend fun payments(token: String): List<Payment> =
        items("payments", token, Payment.serializer())

    suspend fun devices(token: String, deviceToken: String?): List<Device> {
        val headers = if (deviceToken.isNullOrBlank()) emptyMap() else {
            mapOf("X-Device-Token" to deviceToken)
        }
        return items("devices", token, Device.serializer(), headers)
    }

    suspend fun revokeDevice(token: String, id: Int): DeleteResult =
        call("DELETE", "devices/$id", token, null, DeleteResult.serializer())

    suspend fun registerPush(token: String, deviceId: Int, fcmToken: String) {
        withContext(Dispatchers.IO) {
            request(
                "POST",
                "devices/$deviceId/push",
                json.encodeToString(PushTokenRequest(fcmToken)),
                token,
                emptyMap(),
            )
        }
    }

    suspend fun updatePush(token: String, deviceId: Int, enabled: Boolean) {
        withContext(Dispatchers.IO) {
            request(
                "PATCH",
                "devices/$deviceId/push",
                json.encodeToString(PushEnabledRequest(enabled)),
                token,
                emptyMap(),
            )
        }
    }

    suspend fun deletePush(token: String, deviceId: Int) {
        withContext(Dispatchers.IO) {
            request("DELETE", "devices/$deviceId/push", null, token, emptyMap())
        }
    }

    // --- transport helpers ------------------------------------------------

    private suspend fun <T> call(
        method: String,
        path: String,
        token: String?,
        body: String?,
        deserializer: DeserializationStrategy<T>,
        headers: Map<String, String> = emptyMap(),
    ): T = withContext(Dispatchers.IO) {
        json.decodeFromString(deserializer, request(method, path, body, token, headers))
    }

    private suspend fun <T> items(
        path: String,
        token: String?,
        deserializer: KSerializer<T>,
        headers: Map<String, String> = emptyMap(),
    ): List<T> = withContext(Dispatchers.IO) {
        val text = request("GET", path, null, token, headers)
        json.decodeFromString(ItemsResponse.serializer(deserializer), text).items
    }

    private fun request(
        method: String,
        path: String,
        body: String?,
        token: String?,
        headers: Map<String, String>,
    ): String {
        val url = baseUrl.trimEnd('/') + "/" + path.trimStart('/')
        val builder = Request.Builder().url(url).header("Accept", "application/json")
        headers.forEach { (key, value) -> builder.header(key, value) }
        if (!token.isNullOrBlank()) builder.header("Authorization", "Bearer $token")

        val requestBody = when {
            body != null -> body.toRequestBody(jsonMedia)
            method == "POST" || method == "PATCH" || method == "PUT" ->
                "{}".toRequestBody(jsonMedia)
            else -> null
        }
        builder.method(method, requestBody)

        client.newCall(builder.build()).execute().use { response ->
            val text = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw ApiException(response.code, errorMessage(response.code, text))
            }
            return text
        }
    }

    private fun errorMessage(code: Int, text: String): String {
        val detail = runCatching {
            json.parseToJsonElement(text).jsonObject["detail"]
        }.getOrNull()

        val parsed = when (detail) {
            is JsonPrimitive -> detail.contentOrNull
            is JsonArray -> detail.mapNotNull { item ->
                val obj = item as? JsonObject
                obj?.get("msg")?.jsonPrimitive?.contentOrNull
                    ?: (item as? JsonPrimitive)?.contentOrNull
            }.joinToString("; ").ifBlank { null }
            else -> null
        }
        if (!parsed.isNullOrBlank()) return parsed

        return when (code) {
            400 -> "Некорректный запрос"
            401 -> "Требуется авторизация"
            403 -> "Доступ запрещён"
            404 -> "Запись не найдена"
            409 -> "Такая запись уже существует"
            422 -> "Проверьте заполнение полей"
            429 -> "Слишком много попыток. Попробуйте позже"
            in 500..599 -> "Ошибка сервера ($code)"
            else -> "Ошибка запроса ($code)"
        }
    }
}
