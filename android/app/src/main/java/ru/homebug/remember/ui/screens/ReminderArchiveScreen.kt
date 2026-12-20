package ru.homebug.remember.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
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
import ru.homebug.remember.data.formatDateTime
import ru.homebug.remember.data.reminderSchedule
import ru.homebug.remember.ui.AppData
import ru.homebug.remember.ui.components.ConfirmDialog
import ru.homebug.remember.ui.components.EmptyState
import ru.homebug.remember.ui.components.LoadingState
import ru.homebug.remember.ui.components.RememberCard
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Danger
import ru.homebug.remember.ui.theme.Graphite
import ru.homebug.remember.ui.theme.Muted
import ru.homebug.remember.ui.theme.Parchment

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ReminderArchiveScreen(
    data: AppData,
    refreshing: Boolean,
    onBack: () -> Unit,
    onRefresh: () -> Unit,
    onCopy: (Int) -> Unit,
    onDelete: (Int) -> Unit,
) {
    var pendingDelete by remember { mutableStateOf<Reminder?>(null) }

    Scaffold(
        containerColor = Graphite,
        topBar = {
            TopAppBar(
                title = {
                    Text(
                        "Архив напоминаний",
                        style = MaterialTheme.typography.titleLarge,
                    )
                },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(
                            Icons.AutoMirrored.Filled.ArrowBack,
                            contentDescription = "Назад",
                        )
                    }
                },
                actions = {
                    if (data.loading || refreshing) {
                        CircularProgressIndicator(
                            modifier = Modifier
                                .padding(end = 8.dp)
                                .size(20.dp),
                            strokeWidth = 2.dp,
                            color = Brass,
                        )
                    } else {
                        IconButton(onClick = onRefresh) {
                            Icon(Icons.Outlined.Refresh, contentDescription = "Обновить")
                        }
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = Graphite,
                    titleContentColor = Parchment,
                    navigationIconContentColor = Parchment,
                    actionIconContentColor = Parchment,
                ),
            )
        },
    ) { padding ->
        PullToRefreshBox(
            isRefreshing = refreshing,
            onRefresh = onRefresh,
            modifier = Modifier
                .padding(padding)
                .fillMaxSize(),
        ) {
            when {
                data.archivedReminders.isEmpty() && data.loading ->
                    LoadingState(Modifier.fillMaxSize())

                data.archivedReminders.isEmpty() -> EmptyState(
                    title = "В архиве пока нет напоминаний",
                    hint = "Сюда попадают отработанные напоминания",
                    modifier = Modifier.fillMaxSize(),
                )

                else -> LazyColumn(
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(
                        start = 16.dp,
                        end = 16.dp,
                        top = 8.dp,
                        bottom = 24.dp,
                    ),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    items(data.archivedReminders, key = { it.id }) { reminder ->
                        ArchivedReminderCard(
                            reminder = reminder,
                            onCopy = { onCopy(reminder.id) },
                            onDelete = { pendingDelete = reminder },
                        )
                    }
                }
            }
        }
    }

    pendingDelete?.let { reminder ->
        ConfirmDialog(
            title = "Удалить из архива?",
            text = "«${reminder.title}» будет удалено из архива без возможности восстановления.",
            confirmLabel = "Удалить",
            onConfirm = {
                onDelete(reminder.id)
                pendingDelete = null
            },
            onDismiss = { pendingDelete = null },
        )
    }
}

@Composable
private fun ArchivedReminderCard(
    reminder: Reminder,
    onCopy: () -> Unit,
    onDelete: () -> Unit,
) {
    RememberCard {
        Column(Modifier.fillMaxWidth()) {
            Text(
                text = reminder.title,
                style = MaterialTheme.typography.titleMedium,
                color = Parchment,
            )
            if (!reminder.notes.isNullOrBlank()) {
                Spacer(Modifier.height(4.dp))
                Text(
                    text = reminder.notes.orEmpty(),
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                )
            }
            Spacer(Modifier.height(6.dp))
            Text(
                text = reminderSchedule(reminder),
                style = MaterialTheme.typography.bodySmall,
                color = Muted,
            )
            Text(
                text = "Старт: ${formatDateTime(reminder.startAt)}",
                style = MaterialTheme.typography.bodySmall,
                color = Muted,
            )
            Text(
                text = "В архиве: ${formatDateTime(reminder.archivedAt)}",
                style = MaterialTheme.typography.bodySmall,
                color = Muted,
            )

            Spacer(Modifier.height(12.dp))
            Row(
                Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                OutlinedButton(
                    onClick = onCopy,
                    shape = RoundedCornerShape(12.dp),
                    border = BorderStroke(1.dp, Brass.copy(alpha = 0.7f)),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = Brass),
                    modifier = Modifier.heightIn(min = 48.dp),
                ) {
                    Text("Копия")
                }
                Spacer(Modifier.width(8.dp))
                Spacer(Modifier.weight(1f))
                IconButton(onClick = onDelete) {
                    Icon(
                        imageVector = Icons.Outlined.Delete,
                        contentDescription = "Удалить из архива",
                        tint = Danger,
                    )
                }
            }
        }
    }
}
