package ru.homebug.remember.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement

// --- Auth requests and responses -----------------------------------------

@Serializable
data class LoginRequest(
    val username: String,
    val password: String,
    @SerialName("device_name") val deviceName: String? = null,
    @SerialName("remember_device") val rememberDevice: Boolean = true,
)

@Serializable
data class TwoFactorRequest(
    val challenge: String,
    val code: String,
    @SerialName("device_name") val deviceName: String? = null,
    @SerialName("remember_device") val rememberDevice: Boolean = true,
)

@Serializable
data class RefreshRequest(
    @SerialName("device_token") val deviceToken: String,
)

@Serializable
data class AuthResponse(
    @SerialName("access_token") val accessToken: String? = null,
    @SerialName("token_type") val tokenType: String? = null,
    @SerialName("expires_in") val expiresIn: Long? = null,
    @SerialName("device_token") val deviceToken: String? = null,
    @SerialName("device_id") val deviceId: Int? = null,
    val status: String? = null,
    val challenge: String? = null,
)

// --- Profile and dashboard -----------------------------------------------

@Serializable
data class Profile(
    val id: Int = 0,
    val username: String = "",
    val role: String = "user",
    val theme: String? = null,
    @SerialName("telegram_id_confirmed") val telegramIdConfirmed: Boolean = false,
)

@Serializable
data class AdminBotStatus(
    val running: Boolean = false,
    val connected: Boolean = false,
    val username: String? = null,
    val error: String? = null,
    val enabled: Boolean = false,
)

@Serializable
data class AdminCounts(
    val users: Int = 0,
    val devices: Int = 0,
    val servers: Int = 0,
    val subscriptions: Int = 0,
)

@Serializable
data class AdminStatus(
    val bot: AdminBotStatus = AdminBotStatus(),
    val counts: AdminCounts = AdminCounts(),
)

@Serializable
data class AdminSetting(
    val key: String,
    val description: String = "",
    val type: String = "str",
    val value: JsonElement? = null,
)

@Serializable
data class Dashboard(
    @SerialName("total_today") val totalToday: Int = 0,
    @SerialName("total_soon") val totalSoon: Int = 0,
    @SerialName("total_overdue") val totalOverdue: Int = 0,
    val upcoming: List<DigestEntry> = emptyList(),
    @SerialName("active_servers") val activeServers: Int = 0,
    @SerialName("active_subscriptions") val activeSubscriptions: Int = 0,
    @SerialName("reminders_upcoming") val remindersUpcoming: List<Reminder> = emptyList(),
)

@Serializable
data class DigestEntry(
    @SerialName("target_type") val targetType: String,
    @SerialName("target_id") val targetId: Int,
    val name: String,
    val kind: String? = null,
    @SerialName("amount_rub") val amountRub: Int = 0,
    @SerialName("next_due") val nextDue: String,
)

// --- Entities ------------------------------------------------------------

@Serializable
data class Server(
    val id: Int,
    val name: String,
    val kind: String,
    val provider: String,
    val location: String? = null,
    val ip: String? = null,
    val specs: String? = null,
    @SerialName("what_runs") val whatRuns: String? = null,
    @SerialName("panel_url") val panelUrl: String? = null,
    val notes: String? = null,
    @SerialName("amount_rub") val amountRub: Int = 0,
    val period: String = "monthly",
    @SerialName("next_due") val nextDue: String = "",
    @SerialName("billing_anchor") val billingAnchor: String? = null,
    @SerialName("is_active") val isActive: Boolean = true,
    @SerialName("image_url") val imageUrl: String? = null,
)

@Serializable
data class Subscription(
    val id: Int,
    val name: String,
    val provider: String,
    @SerialName("amount_rub") val amountRub: Int = 0,
    val period: String = "monthly",
    @SerialName("next_due") val nextDue: String = "",
    @SerialName("billing_anchor") val billingAnchor: String? = null,
    @SerialName("auto_renewal") val autoRenewal: Boolean = true,
    val status: String = "active",
    val url: String? = null,
    val notes: String? = null,
    @SerialName("image_url") val imageUrl: String? = null,
)

@Serializable
data class Reminder(
    val id: Int,
    val title: String,
    val notes: String? = null,
    @SerialName("start_at") val startAt: String? = null,
    @SerialName("next_at") val nextAt: String? = null,
    val recurrence: String = "once",
    val weekdays: List<Int> = emptyList(),
    @SerialName("month_day") val monthDay: Int? = null,
    @SerialName("interval_days") val intervalDays: Int? = null,
    @SerialName("ends_on") val endsOn: String? = null,
    @SerialName("is_active") val isActive: Boolean = true,
    @SerialName("last_sent_at") val lastSentAt: String? = null,
    @SerialName("archived_at") val archivedAt: String? = null,
)

@Serializable
data class Expense(
    val id: Int,
    val title: String,
    @SerialName("amount_rub") val amountRub: Int = 0,
    @SerialName("paid_date") val paidDate: String = "",
    val category: String? = null,
    val notes: String? = null,
    @SerialName("image_url") val imageUrl: String? = null,
)

@Serializable
data class Device(
    val id: Int,
    val name: String? = null,
    val platform: String? = null,
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("last_seen_at") val lastSeenAt: String? = null,
    @SerialName("expires_at") val expiresAt: String? = null,
    @SerialName("revoked_at") val revokedAt: String? = null,
    @SerialName("push_enabled") val pushEnabled: Boolean? = null,
    @SerialName("has_push_token") val hasPushToken: Boolean = false,
    val current: Boolean = false,
)

@Serializable
data class Payment(
    val id: Int,
    @SerialName("target_type") val targetType: String = "",
    @SerialName("target_name") val targetName: String? = null,
    @SerialName("amount_rub") val amountRub: Int = 0,
    @SerialName("due_date") val dueDate: String = "",
    @SerialName("paid_date") val paidDate: String = "",
    @SerialName("paid_by_username") val paidByUsername: String? = null,
    val notes: String? = null,
)

// --- Create / patch payloads ---------------------------------------------

@Serializable
data class ServerCreate(
    val name: String,
    val kind: String,
    val provider: String,
    @SerialName("amount_rub") val amountRub: Int,
    val period: String,
    @SerialName("next_due") val nextDue: String,
    @SerialName("panel_url") val panelUrl: String? = null,
    @SerialName("is_active") val isActive: Boolean = true,
)

@Serializable
data class ServerPatch(
    @SerialName("is_active") val isActive: Boolean? = null,
)

@Serializable
data class SubscriptionCreate(
    val name: String,
    val provider: String,
    @SerialName("amount_rub") val amountRub: Int,
    val period: String,
    @SerialName("next_due") val nextDue: String,
    val url: String? = null,
    @SerialName("auto_renewal") val autoRenewal: Boolean = true,
    val status: String = "active",
)

@Serializable
data class ExpenseCreate(
    val title: String,
    @SerialName("amount_rub") val amountRub: Int,
    @SerialName("paid_date") val paidDate: String,
    val category: String? = null,
)

@Serializable
data class ReminderPatch(
    val title: String? = null,
    val notes: String? = null,
    @SerialName("start_date") val startDate: String? = null,
    @SerialName("start_time") val startTime: String? = null,
    val recurrence: String? = null,
    val weekdays: List<Int>? = null,
    @SerialName("month_day") val monthDay: Int? = null,
    @SerialName("interval_days") val intervalDays: Int? = null,
    @SerialName("ends_on") val endsOn: String? = null,
    @SerialName("is_active") val isActive: Boolean? = null,
)

@Serializable
data class PayResult(
    val status: String? = null,
    val already: Boolean = false,
    @SerialName("new_next_due") val newNextDue: String? = null,
)

@Serializable
data class DeleteResult(val status: String? = null)

@Serializable
data class PushTokenRequest(
    @SerialName("fcm_token") val fcmToken: String,
)

@Serializable
data class PushEnabledRequest(val enabled: Boolean)

@Serializable
data class ThemePatch(val theme: String)

@Serializable
data class AdminSettingsPatch(val values: Map<String, JsonElement>)

@Serializable
data class ItemsResponse<T>(
    val items: List<T> = emptyList(),
    val total: Int = 0,
)
