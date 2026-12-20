package ru.homebug.remember.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import ru.homebug.remember.data.Reminder
import ru.homebug.remember.data.ReminderPatch
import ru.homebug.remember.data.reminderCopyDefaults
import ru.homebug.remember.data.weekdayShort
import ru.homebug.remember.ui.components.DateField
import ru.homebug.remember.ui.components.FormScaffold
import ru.homebug.remember.ui.components.TimeField
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Graphite
import ru.homebug.remember.ui.theme.GraphiteSoft
import ru.homebug.remember.ui.theme.Muted
import ru.homebug.remember.ui.theme.Parchment

private val TIME_PATTERN = Regex("""^([01]\d|2[0-3]):[0-5]\d$""")
private val TIME_FORMAT: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")

private val RECURRENCE_OPTIONS = listOf(
    "once" to "Разово",
    "daily" to "Ежедневно",
    "weekly" to "По дням",
    "monthly" to "Ежемесячно",
    "yearly" to "Ежегодно",
    "interval" to "Интервал",
)

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ReminderFormScreen(
    reminder: Reminder?,
    onBack: () -> Unit,
    onSave: (ReminderPatch) -> Unit,
    copyFrom: Reminder? = null,
) {
    val isCopy = copyFrom != null
    val formKey = when {
        copyFrom != null -> -copyFrom.id
        reminder != null -> reminder.id
        else -> 0
    }
    val isCreate = reminder == null
    val zone = remember { ZoneId.systemDefault() }
    val copyDefaults = remember(formKey, copyFrom) {
        copyFrom?.let { reminderCopyDefaults(it, Instant.now(), zone) }
    }
    val localStart = remember(formKey, reminder?.startAt, reminder?.nextAt) {
        runCatching {
            Instant.parse(reminder?.startAt ?: reminder?.nextAt ?: "")
                .atZone(zone)
        }.getOrNull()
    }

    val defaultStart = remember(formKey, isCreate) {
        if (isCreate) {
            LocalDateTime.now(zone)
                .truncatedTo(ChronoUnit.HOURS)
                .plusHours(1)
        } else {
            null
        }
    }

    var title by rememberSaveable(formKey) {
        mutableStateOf(copyFrom?.title ?: reminder?.title.orEmpty())
    }
    var notes by rememberSaveable(formKey) {
        mutableStateOf(copyFrom?.notes ?: reminder?.notes.orEmpty())
    }
    var startDate by rememberSaveable(formKey) {
        mutableStateOf(
            copyDefaults?.startDate
                ?: localStart?.toLocalDate()?.toString()
                ?: defaultStart?.toLocalDate()?.toString()
                ?: LocalDate.now(zone).toString(),
        )
    }
    var startTime by rememberSaveable(formKey) {
        mutableStateOf(
            copyDefaults?.startTime
                ?: localStart?.toLocalTime()?.format(TIME_FORMAT)
                ?: defaultStart?.toLocalTime()?.format(TIME_FORMAT)
                ?: "09:00",
        )
    }
    var recurrence by rememberSaveable(formKey) {
        mutableStateOf(copyFrom?.recurrence ?: reminder?.recurrence ?: "once")
    }
    var weekdayMask by rememberSaveable(formKey) {
        mutableStateOf(
            (copyFrom?.weekdays ?: reminder?.weekdays).orEmpty()
                .fold(0) { mask, day -> mask or (1 shl day) },
        )
    }
    var monthDay by rememberSaveable(formKey) {
        mutableStateOf(
            copyDefaults?.monthDay ?: reminder?.monthDay?.toString().orEmpty(),
        )
    }
    var intervalDays by rememberSaveable(formKey) {
        mutableStateOf(
            copyDefaults?.intervalDays ?: reminder?.intervalDays?.toString().orEmpty(),
        )
    }
    var endsOn by rememberSaveable(formKey) {
        mutableStateOf(copyDefaults?.endsOn ?: reminder?.endsOn.orEmpty())
    }
    var isActive by rememberSaveable(formKey) {
        mutableStateOf(if (isCopy) true else reminder?.isActive ?: true)
    }
    var error by remember { mutableStateOf<String?>(null) }

    val selectedWeekdays = (0..6).filter { weekdayMask and (1 shl it) != 0 }

    FormScaffold(
        title = when {
            isCopy -> "Копия напоминания"
            isCreate -> "Новое напоминание"
            else -> "Изменить напоминание"
        },
        onBack = onBack,
    ) { padding ->
        Column(
            Modifier
                .fillMaxSize()
                .padding(padding)
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            OutlinedTextField(
                value = title,
                onValueChange = { title = it },
                label = { Text("Название") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = notes,
                onValueChange = { notes = it },
                label = { Text("Заметки") },
                minLines = 2,
                modifier = Modifier.fillMaxWidth(),
            )
            DateField(
                label = "Дата",
                value = startDate,
                onValueChange = { startDate = it },
            )
            TimeField(
                label = "Время",
                value = startTime,
                onValueChange = { startTime = it },
            )

            Text("Повторение", style = MaterialTheme.typography.labelLarge, color = Muted)
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                RECURRENCE_OPTIONS.forEach { (value, label) ->
                    FilterChip(
                        selected = recurrence == value,
                        onClick = { recurrence = value },
                        label = { Text(label) },
                        colors = FilterChipDefaults.filterChipColors(
                            containerColor = GraphiteSoft,
                            labelColor = Muted,
                            selectedContainerColor = Brass.copy(alpha = 0.24f),
                            selectedLabelColor = Parchment,
                        ),
                    )
                }
            }

            if (recurrence == "weekly") {
                Text("Дни недели", style = MaterialTheme.typography.labelLarge, color = Muted)
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    (0..6).forEach { day ->
                        val selected = weekdayMask and (1 shl day) != 0
                        FilterChip(
                            selected = selected,
                            onClick = { weekdayMask = weekdayMask xor (1 shl day) },
                            label = { Text(weekdayShort(day)) },
                            colors = FilterChipDefaults.filterChipColors(
                                containerColor = GraphiteSoft,
                                labelColor = Muted,
                                selectedContainerColor = Brass.copy(alpha = 0.24f),
                                selectedLabelColor = Parchment,
                            ),
                        )
                    }
                }
            }

            if (recurrence == "monthly") {
                OutlinedTextField(
                    value = monthDay,
                    onValueChange = { monthDay = it.filter(Char::isDigit).take(2) },
                    label = { Text("День месяца") },
                    placeholder = { Text("1–31") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            if (recurrence == "interval") {
                OutlinedTextField(
                    value = intervalDays,
                    onValueChange = { intervalDays = it.filter(Char::isDigit).take(3) },
                    label = { Text("Интервал, дней") },
                    placeholder = { Text("1–365") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            if (recurrence != "once") {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.weight(1f)) {
                        DateField(
                            label = "Дата окончания",
                            value = endsOn,
                            onValueChange = { endsOn = it },
                        )
                    }
                    if (endsOn.isNotBlank()) {
                        TextButton(onClick = { endsOn = "" }) {
                            Text("Очистить")
                        }
                    }
                }
            }

            Row(
                Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = "Активно",
                    style = MaterialTheme.typography.bodyMedium,
                    color = Muted,
                    modifier = Modifier.weight(1f),
                )
                Switch(
                    checked = isActive,
                    onCheckedChange = { isActive = it },
                    colors = SwitchDefaults.colors(
                        checkedThumbColor = Graphite,
                        checkedTrackColor = Brass,
                        uncheckedThumbColor = Muted,
                        uncheckedTrackColor = Graphite,
                    ),
                )
            }

            error?.let { message ->
                Text(
                    text = message,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                )
            }

            Spacer(Modifier.height(2.dp))
            Button(
                onClick = {
                    val monthDayValue = monthDay.toIntOrNull()
                    val intervalValue = intervalDays.toIntOrNull()
                    error = when {
                        title.isBlank() -> "Укажите название"
                        startDate.isBlank() -> "Выберите дату"
                        !TIME_PATTERN.matches(startTime) ->
                            "Укажите время в формате ЧЧ:ММ"
                        recurrence == "weekly" && selectedWeekdays.isEmpty() ->
                            "Выберите хотя бы один день недели"
                        recurrence == "monthly" &&
                            (monthDayValue == null || monthDayValue !in 1..31) ->
                            "Укажите день месяца (1–31)"
                        recurrence == "interval" &&
                            (intervalValue == null || intervalValue !in 1..365) ->
                            "Укажите интервал в днях (1–365)"
                        recurrence != "once" && endsOn.isNotBlank() && endsOn < startDate ->
                            "Дата окончания не может быть раньше даты старта"
                        else -> null
                    }
                    if (error == null) {
                        onSave(
                            ReminderPatch(
                                title = title.trim(),
                                notes = notes.trim(),
                                startDate = startDate,
                                startTime = startTime,
                                recurrence = recurrence,
                                weekdays = if (recurrence == "weekly") {
                                    selectedWeekdays
                                } else {
                                    emptyList()
                                },
                                monthDay = if (recurrence == "monthly") {
                                    monthDayValue
                                } else {
                                    null
                                },
                                intervalDays = if (recurrence == "interval") {
                                    intervalValue
                                } else {
                                    null
                                },
                                endsOn = if (recurrence == "once" || endsOn.isBlank()) {
                                    null
                                } else {
                                    endsOn
                                },
                                isActive = isActive,
                            ),
                        )
                    }
                },
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = Brass,
                    contentColor = Graphite,
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(52.dp),
            ) {
                Text(
                    text = if (isCreate) "Создать" else "Сохранить",
                    style = MaterialTheme.typography.labelLarge,
                    color = Graphite,
                )
            }
        }
    }
}
