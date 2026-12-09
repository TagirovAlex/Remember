package ru.homebug.remember.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import ru.homebug.remember.data.Subscription
import ru.homebug.remember.data.formatDate
import ru.homebug.remember.data.formatMoney
import ru.homebug.remember.data.periodLabel
import ru.homebug.remember.ui.AppData
import ru.homebug.remember.ui.components.EmptyState
import ru.homebug.remember.ui.components.EntityImage
import ru.homebug.remember.ui.components.LoadingState
import ru.homebug.remember.ui.components.PayButton
import ru.homebug.remember.ui.components.RememberCard
import ru.homebug.remember.ui.components.ScreenHeader
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Graphite
import ru.homebug.remember.ui.theme.Muted

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SubscriptionsScreen(
    data: AppData,
    refreshing: Boolean,
    onRefresh: () -> Unit,
    onPay: (Int) -> Unit,
    onAdd: () -> Unit,
) {
    Box(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize()) {
            ScreenHeader(
                title = "Подписки",
                subtitle = "Всего: ${data.subscriptions.size}",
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
                when {
                    data.subscriptions.isEmpty() && data.loading ->
                        LoadingState(Modifier.fillMaxSize())

                    data.subscriptions.isEmpty() -> EmptyState(
                        title = "Подписок пока нет",
                        hint = "Добавьте сервис с суммой и датой следующего платежа",
                        modifier = Modifier.fillMaxSize(),
                    )

                    else -> LazyColumn(
                        modifier = Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(
                            start = 16.dp,
                            end = 16.dp,
                            top = 8.dp,
                            bottom = 96.dp,
                        ),
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        items(data.subscriptions, key = { it.id }) { subscription ->
                            SubscriptionCard(
                                subscription = subscription,
                                onPay = { onPay(subscription.id) },
                            )
                        }
                    }
                }
            }
        }

        ExtendedFloatingActionButton(
            onClick = onAdd,
            icon = { Icon(Icons.Outlined.Add, contentDescription = null) },
            text = { Text("Подписка") },
            containerColor = Brass,
            contentColor = Graphite,
            modifier = Modifier
                .align(Alignment.BottomEnd)
                .padding(16.dp),
        )
    }
}

@Composable
private fun SubscriptionCard(subscription: Subscription, onPay: () -> Unit) {
    val active = subscription.status == "active"
    val statusText = when (subscription.status) {
        "active" -> "Активна"
        "paused" -> "На паузе"
        else -> "В архиве"
    }

    RememberCard {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
            if (!subscription.imageUrl.isNullOrBlank()) {
                EntityImage(subscription.imageUrl, 52.dp)
                Spacer(Modifier.width(12.dp))
            }
            Column(Modifier.weight(1f)) {
                Text(
                    text = subscription.name,
                    style = MaterialTheme.typography.titleMedium,
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    text = subscription.provider,
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                )
            }
            Column(horizontalAlignment = Alignment.End) {
                Text(
                    text = formatMoney(subscription.amountRub),
                    style = MaterialTheme.typography.titleMedium,
                    color = Brass,
                )
                Text(
                    text = "в ${periodLabel(subscription.period)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                )
            }
        }

        Spacer(Modifier.height(8.dp))
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = "До ${formatDate(subscription.nextDue)}",
                style = MaterialTheme.typography.bodySmall,
                color = Muted,
            )
            Spacer(Modifier.weight(1f))
            Text(
                text = statusText,
                style = MaterialTheme.typography.labelLarge,
                color = if (active) Brass else Muted,
            )
        }

        Spacer(Modifier.height(12.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            PayButton(onClick = onPay, enabled = active)
        }
    }
}
