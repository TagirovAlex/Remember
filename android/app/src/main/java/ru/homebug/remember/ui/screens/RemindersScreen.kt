package ru.homebug.remember.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Inventory2
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import ru.homebug.remember.data.Reminder
import ru.homebug.remember.data.formatDate
import ru.homebug.remember.data.formatDateTime
import ru.homebug.remember.data.reminderSchedule
import ru.homebug.remember.ui.AppData
import ru.homebug.remember.ui.components.ConfirmDialog
import ru.homebug.remember.ui.components.EmptyState
import ru.homebug.remember.ui.components.LoadingState
import ru.homebug.remember.ui.components.RememberCard
import ru.homebug.remember.ui.components.ScreenHeader
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Danger
import ru.homebug.remember.ui.theme.Graphite
import ru.homebug.remember.ui.theme.Muted

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RemindersScreen(
    data: AppData,
    refreshing: Boolean,
    onRefresh: () -> Unit,
    onToggle: (Int) -> Unit,
    onEdit: (Int) -> Unit,
    onAdd: () -> Unit,
    onDelete: (Int) -> Unit,
    onOpenArchive: () -> Unit,
) {
    var pendingDelete by remember { mutableStateOf<Reminder?>(null) }

    Box(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize()) {
        ScreenHeader(
            title = "Напоминания",
            subtitle = "Всего: ${data.reminders.size}",
            loading = data.loading || refreshing,
            onRefresh = onRefresh,
            actions = {
                BadgedBox(
                    badge = {
                        if (data.archivedReminders.isNotEmpty()) {
                            Badge(
                                containerColor = Brass,
                                contentColor = Graphite,
                            ) {
                                Text(data.archivedReminders.size.toString())
                            }
                        }
                    },
                ) {
                    IconButton(onClick = onOpenArchive) {
                        Icon(
                            imageVector = Icons.Outlined.Inventory2,
                            contentDescription = "Архив напоминаний",
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            },
        )

        PullToRefreshBox(
            isRefreshing = refreshing,
            onRefresh = onRefresh,
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth(),
        ) {
        when {
            data.reminders.isEmpty() && data.loading -> LoadingState(Modifier.fillMaxSize())
            data.reminders.isEmpty() -> EmptyState(
                title = "Напоминаний нет",
                hint = "Нажмите «Напоминание», чтобы создать",
                modifier = Modifier.fillMaxSize(),
            )

            else -> LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                items(data.reminders, key = { it.id }) { reminder ->
                    RememberCard {
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
                            Column(Modifier.weight(1f)) {
                                Text(
                                    text = reminder.title,
                                    style = MaterialTheme.typography.titleMedium,
                                )
                                Spacer(Modifier.height(4.dp))
                                Text(
                                    text = reminderSchedule(reminder),
                                    style = MaterialTheme.typography.bodySmall,
                                    color = Muted,
                                )
                                Text(
                                    text = reminder.nextAt?.let { "Следующее: ${formatDateTime(it)}" }
                                        ?: "Расписание завершено",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = Muted,
                                )
                                reminder.endsOn?.let { endsOn ->
                                    Text(
                                        text = "До ${formatDate(endsOn)}",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = Muted,
                                    )
                                }
                            }
                            Text(
                                text = if (reminder.isActive) "Активно" else "На паузе",
                                style = MaterialTheme.typography.labelLarge,
                                color = if (reminder.isActive) Brass else Muted,
                            )
                        }

                        Spacer(Modifier.height(12.dp))
                        Row(
                            Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            OutlinedButton(
                                onClick = { onEdit(reminder.id) },
                                shape = RoundedCornerShape(12.dp),
                                border = BorderStroke(1.dp, Brass.copy(alpha = 0.7f)),
                                colors = ButtonDefaults.outlinedButtonColors(contentColor = Brass),
                                modifier = Modifier.heightIn(min = 48.dp),
                            ) {
                                Text("Изменить")
                            }
                            Spacer(Modifier.width(8.dp))
                            OutlinedButton(
                                onClick = { onToggle(reminder.id) },
                                shape = RoundedCornerShape(12.dp),
                                border = BorderStroke(1.dp, Brass.copy(alpha = 0.7f)),
                                colors = ButtonDefaults.outlinedButtonColors(contentColor = Brass),
                                modifier = Modifier.heightIn(min = 48.dp),
                            ) {
                                Text(if (reminder.isActive) "Пауза" else "Включить")
                            }
                            Spacer(Modifier.weight(1f))
                            IconButton(onClick = { pendingDelete = reminder }) {
                                Icon(
                                    imageVector = Icons.Outlined.Delete,
                                    contentDescription = "Удалить",
                                    tint = Danger,
                                )
                            }
                        }
                    }
                }
            }
        }
        }
        }

        ExtendedFloatingActionButton(
            onClick = onAdd,
            icon = { Icon(Icons.Outlined.Add, contentDescription = null) },
            text = { Text("Напоминание") },
            containerColor = Brass,
            contentColor = Graphite,
            modifier = Modifier
                .align(Alignment.BottomEnd)
                .padding(16.dp),
        )
    }

    pendingDelete?.let { reminder ->
        ConfirmDialog(
            title = "Удалить напоминание?",
            text = "«${reminder.title}» будет удалено без возможности восстановления.",
            confirmLabel = "Удалить",
            onConfirm = {
                onDelete(reminder.id)
                pendingDelete = null
            },
            onDismiss = { pendingDelete = null },
        )
    }
}
