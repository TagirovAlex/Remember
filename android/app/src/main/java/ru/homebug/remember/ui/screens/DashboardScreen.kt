package ru.homebug.remember.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import java.time.LocalDate
import ru.homebug.remember.data.DigestEntry
import ru.homebug.remember.data.formatDate
import ru.homebug.remember.data.formatDateTime
import ru.homebug.remember.data.formatMoney
import ru.homebug.remember.data.kindLabel
import ru.homebug.remember.data.reminderSchedule
import ru.homebug.remember.ui.AppData
import ru.homebug.remember.ui.components.EmptyState
import ru.homebug.remember.ui.components.LoadingState
import ru.homebug.remember.ui.components.PayButton
import ru.homebug.remember.ui.components.RememberCard
import ru.homebug.remember.ui.components.ScreenHeader
import ru.homebug.remember.ui.components.SectionTitle
import ru.homebug.remember.ui.components.StatCard
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Danger
import ru.homebug.remember.ui.theme.Muted

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DashboardScreen(
    data: AppData,
    refreshing: Boolean,
    onRefresh: () -> Unit,
    onPayServer: (Int) -> Unit,
    onPaySubscription: (Int) -> Unit,
) {
    val dashboard = data.dashboard

    Column(Modifier.fillMaxSize()) {
        ScreenHeader(
            title = "Обзор",
            subtitle = data.profile?.let { "@${it.username}" } ?: "Серверы, подписки и платежи",
            loading = data.loading || refreshing,
            onRefresh = onRefresh,
        )

        PullToRefreshBox(
            isRefreshing = refreshing,
            onRefresh = onRefresh,
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth(),
        ) {
            if (dashboard == null) {
                if (data.loading) {
                    LoadingState(Modifier.fillMaxSize())
                } else {
                    EmptyState(
                        title = "Нет данных",
                        hint = "Потяните обновление или проверьте связь с сервером",
                        modifier = Modifier.fillMaxSize(),
                    )
                }
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 24.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    item {
                        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            StatCard(
                                label = "Сегодня",
                                value = formatMoney(dashboard.totalToday),
                                modifier = Modifier.weight(1f),
                            )
                            StatCard(
                                label = "Ближайшие",
                                value = formatMoney(dashboard.totalSoon),
                                modifier = Modifier.weight(1f),
                            )
                        }
                    }
                    item {
                        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            StatCard(
                                label = "Просрочено",
                                value = formatMoney(dashboard.totalOverdue),
                                hint = if (dashboard.totalOverdue > 0) "Требует внимания" else "Всё в порядке",
                                accent = if (dashboard.totalOverdue > 0) Danger else Brass,
                                modifier = Modifier.weight(1f),
                            )
                            StatCard(
                                label = "Активно",
                                value = "${dashboard.activeServers} · ${dashboard.activeSubscriptions}",
                                hint = "серверов и подписок",
                                modifier = Modifier.weight(1f),
                            )
                        }
                    }

                    item { SectionTitle("Ближайшие платежи") }

                    if (dashboard.upcoming.isEmpty()) {
                        item {
                            EmptyState(
                                title = "Платежей впереди нет",
                                hint = "Добавьте сервер или подписку, чтобы видеть график",
                            )
                        }
                    } else {
                        items(
                            items = dashboard.upcoming,
                            key = { "${it.targetType}-${it.targetId}" },
                        ) { entry ->
                            UpcomingPaymentCard(
                                entry = entry,
                                onPay = {
                                    if (entry.targetType == "subscription") {
                                        onPaySubscription(entry.targetId)
                                    } else {
                                        onPayServer(entry.targetId)
                                    }
                                },
                            )
                        }
                    }

                    if (dashboard.remindersUpcoming.isNotEmpty()) {
                        item { SectionTitle("Напоминания") }
                        items(
                            items = dashboard.remindersUpcoming,
                            key = { "reminder-${it.id}" },
                        ) { reminder ->
                            RememberCard {
                                Text(
                                    text = reminder.title,
                                    style = MaterialTheme.typography.titleMedium,
                                )
                                Spacer(Modifier.height(4.dp))
                                Text(
                                    text = reminderSchedule(reminder) +
                                        " · " + formatDateTime(reminder.nextAt),
                                    style = MaterialTheme.typography.bodySmall,
                                    color = Muted,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun UpcomingPaymentCard(entry: DigestEntry, onPay: () -> Unit) {
    val overdue = runCatching {
        LocalDate.parse(entry.nextDue).isBefore(LocalDate.now())
    }.getOrDefault(false)

    RememberCard {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.Top,
        ) {
            Column(Modifier.weight(1f)) {
                Text(
                    text = entry.name,
                    style = MaterialTheme.typography.titleMedium,
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    text = "${kindLabel(entry.targetType)} · до ${formatDate(entry.nextDue)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = if (overdue) Danger else Muted,
                )
            }
            Spacer(Modifier.width(8.dp))
            Text(
                text = formatMoney(entry.amountRub),
                style = MaterialTheme.typography.titleMedium,
                color = if (overdue) Danger else Brass,
            )
        }
        Spacer(Modifier.height(12.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            PayButton(onClick = onPay)
        }
    }
}
