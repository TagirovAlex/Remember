package ru.homebug.remember.data

import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.YearMonth
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

/** Prefilled values for creating a copy of a reminder. */
data class ReminderCopyDefaults(
    val title: String,
    val notes: String,
    val startDate: String,
    val startTime: String,
    val recurrence: String,
    val weekdays: List<Int>,
    val monthDay: String,
    val intervalDays: String,
    val endsOn: String,
)

private val COPY_TIME_FORMAT: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")

/**
 * Builds copy defaults mirroring the backend `copy_defaults`:
 * copies content, time of day and schedule, moves the start date to the
 * nearest allowed future occurrence and keeps `ends_on` only when it is still
 * in the future and leaves a future firing. Pure function — no UI or DB access.
 */
fun reminderCopyDefaults(
    reminder: Reminder,
    now: Instant,
    zone: ZoneId,
): ReminderCopyDefaults {
    val originalLocal = runCatching {
        Instant.parse(reminder.startAt ?: reminder.nextAt ?: "").atZone(zone)
    }.getOrNull()
    val originalDate = originalLocal?.toLocalDate() ?: now.atZone(zone).toLocalDate()
    val time = originalLocal?.toLocalTime()?.let { LocalTime.of(it.hour, it.minute) }
        ?: LocalTime.of(9, 0)
    val zoneNow = now.atZone(zone)
    val today = zoneNow.toLocalDate()
    val currentInstant = zoneNow.toInstant()

    fun instantOf(date: LocalDate): Instant =
        ZonedDateTime.of(date, time, zone).toInstant()

    fun isFuture(date: LocalDate): Boolean = instantOf(date).isAfter(currentInstant)

    val recurrence = reminder.recurrence
    val weekdays = reminder.weekdays.filter { it in 0..6 }.distinct().sorted()
    val monthDay = reminder.monthDay
    val intervalDays = reminder.intervalDays
    var candidate = today

    when (recurrence) {
        "weekly" -> {
            if (weekdays.isNotEmpty()) {
                val selected = weekdays.toSet()
                var found = false
                var offset = 0
                while (offset <= 7 && !found) {
                    val date = today.plusDays(offset.toLong())
                    if ((date.dayOfWeek.value - 1) in selected && isFuture(date)) {
                        candidate = date
                        found = true
                    }
                    offset++
                }
                if (!found) candidate = today.plusDays(1)
            } else {
                candidate = if (isFuture(today)) today else today.plusDays(1)
            }
        }

        "monthly" -> {
            val desiredDay = monthDay ?: originalDate.dayOfMonth
            var yearMonth = YearMonth.from(today)
            var found = false
            var attempt = 0
            while (attempt < 14 && !found) {
                val date = yearMonth.atDay(minOf(desiredDay, yearMonth.lengthOfMonth()))
                if (isFuture(date)) {
                    candidate = date
                    found = true
                } else {
                    yearMonth = yearMonth.plusMonths(1)
                    attempt++
                }
            }
        }

        "yearly" -> {
            val month = originalDate.monthValue
            val day = originalDate.dayOfMonth
            var year = today.year
            var found = false
            var attempt = 0
            while (attempt < 10 && !found) {
                if (day <= YearMonth.of(year, month).lengthOfMonth()) {
                    val date = LocalDate.of(year, month, day)
                    if (isFuture(date)) {
                        candidate = date
                        found = true
                    }
                }
                if (!found) {
                    year++
                    attempt++
                }
            }
        }

        else -> {
            candidate = if (isFuture(today)) today else today.plusDays(1)
        }
    }

    val originalEndsOn = reminder.endsOn?.let {
        runCatching { LocalDate.parse(it) }.getOrNull()
    }
    val endsOn = if (
        recurrence != "once" &&
        originalEndsOn != null &&
        !originalEndsOn.isBefore(candidate) &&
        !originalEndsOn.isBefore(today) &&
        isFuture(candidate)
    ) {
        originalEndsOn.toString()
    } else {
        ""
    }

    return ReminderCopyDefaults(
        title = reminder.title,
        notes = reminder.notes.orEmpty(),
        startDate = candidate.toString(),
        startTime = time.format(COPY_TIME_FORMAT),
        recurrence = recurrence,
        weekdays = weekdays,
        monthDay = monthDay?.toString().orEmpty(),
        intervalDays = intervalDays?.toString().orEmpty(),
        endsOn = endsOn,
    )
}
