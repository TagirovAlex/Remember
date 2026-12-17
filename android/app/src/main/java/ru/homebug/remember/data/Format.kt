package ru.homebug.remember.data

import java.text.NumberFormat
import java.time.Instant
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private val moneyFormat: NumberFormat =
    NumberFormat.getIntegerInstance(Locale.forLanguageTag("ru-RU"))
private val dateFormat: DateTimeFormatter = DateTimeFormatter.ofPattern("dd.MM.yyyy")
private val dateTimeFormat: DateTimeFormatter = DateTimeFormatter.ofPattern("dd.MM.yyyy HH:mm")

/** Format integer rubles like `12 000 ₽`. */
fun formatMoney(amount: Int): String = "${moneyFormat.format(amount)} ₽"

/** Format an ISO date (`YYYY-MM-DD`) as `DD.MM.YYYY`. */
fun formatDate(iso: String?): String {
    if (iso.isNullOrBlank()) return "—"
    return runCatching { LocalDate.parse(iso).format(dateFormat) }.getOrDefault(iso)
}

/** Format an ISO 8601 instant in the device time zone. */
fun formatDateTime(iso: String?): String {
    if (iso.isNullOrBlank()) return "—"
    return runCatching {
        OffsetDateTime.parse(iso)
            .atZoneSameInstant(ZoneId.systemDefault())
            .format(dateTimeFormat)
    }.getOrElse {
        runCatching {
            Instant.parse(iso)
                .atZone(ZoneId.systemDefault())
                .format(dateTimeFormat)
        }.getOrDefault(iso)
    }
}

/** Format epoch milliseconds in the device time zone as `DD.MM.YYYY HH:mm`. */
fun formatDateTime(epochMillis: Long): String =
    Instant.ofEpochMilli(epochMillis)
        .atZone(ZoneId.systemDefault())
        .format(dateTimeFormat)

fun periodLabel(period: String): String = when (period) {
    "monthly" -> "мес."
    "quarterly" -> "квартал"
    "yearly" -> "год"
    else -> period
}

fun kindLabel(kind: String): String = when (kind) {
    "gpu" -> "GPU"
    "vm" -> "VM"
    "dedicated" -> "Dedicated"
    "server" -> "Сервер"
    "subscription" -> "Подписка"
    else -> kind
}

fun recurrenceLabel(recurrence: String): String = when (recurrence) {
    "once" -> "Разово"
    "daily" -> "Ежедневно"
    "weekly" -> "По дням недели"
    "monthly" -> "Ежемесячно"
    "yearly" -> "Ежегодно"
    "interval" -> "С интервалом"
    else -> recurrence
}

fun weekdayShort(day: Int): String = when (day) {
    0 -> "Пн"
    1 -> "Вт"
    2 -> "Ср"
    3 -> "Чт"
    4 -> "Пт"
    5 -> "Сб"
    else -> "Вс"
}

fun reminderSchedule(reminder: Reminder): String {
    val schedule = when (reminder.recurrence) {
        "weekly" -> if (reminder.weekdays.isEmpty()) {
            "По дням недели"
        } else {
            reminder.weekdays.joinToString(", ") { weekdayShort(it) }
        }
        "monthly" -> "Ежемесячно, ${reminder.monthDay ?: 1}-го числа"
        "interval" -> "Каждые ${reminder.intervalDays ?: 1} дн."
        else -> recurrenceLabel(reminder.recurrence)
    }
    return schedule
}

fun roleLabel(role: String): String = when (role) {
    "admin" -> "Администратор"
    else -> "Пользователь"
}

fun themeLabel(theme: String?): String? = when (theme) {
    "ops" -> "Ops-журнал"
    "paper" -> "Тихая бумага"
    "signal" -> "Приборная панель"
    null, "" -> null
    else -> theme
}
