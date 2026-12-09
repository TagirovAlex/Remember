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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import ru.homebug.remember.data.Payment
import ru.homebug.remember.data.formatDate
import ru.homebug.remember.data.formatMoney
import ru.homebug.remember.data.kindLabel
import ru.homebug.remember.ui.AppData
import ru.homebug.remember.ui.components.EmptyState
import ru.homebug.remember.ui.components.LoadingState
import ru.homebug.remember.ui.components.RememberCard
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Graphite
import ru.homebug.remember.ui.theme.Muted
import ru.homebug.remember.ui.theme.Parchment

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PaymentsScreen(
    data: AppData,
    refreshing: Boolean,
    onBack: () -> Unit,
    onRefresh: () -> Unit,
) {
    Scaffold(
        containerColor = Graphite,
        topBar = {
            TopAppBar(
                title = { Text("История платежей", style = MaterialTheme.typography.titleLarge) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Назад")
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
        Column(
            Modifier
                .padding(padding)
                .fillMaxSize(),
        ) {
            PullToRefreshBox(
                isRefreshing = refreshing,
                onRefresh = onRefresh,
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
            ) {
                when {
                    data.payments.isEmpty() && data.loading ->
                        LoadingState(Modifier.fillMaxSize())

                    data.payments.isEmpty() -> EmptyState(
                        title = "Платежей пока нет",
                        hint = "Отмеченные оплаты появятся здесь",
                        modifier = Modifier.fillMaxSize(),
                    )

                    else -> LazyColumn(
                        modifier = Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(16.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        items(data.payments, key = { it.id }) { payment ->
                            PaymentCard(payment)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun PaymentCard(payment: Payment) {
    RememberCard {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
            Column(Modifier.weight(1f)) {
                Text(
                    text = payment.targetName ?: kindLabel(payment.targetType),
                    style = MaterialTheme.typography.titleMedium,
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    text = "Оплачено ${formatDate(payment.paidDate)} · за ${formatDate(payment.dueDate)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                )
                payment.paidByUsername?.let { username ->
                    Text(
                        text = "Отметил: $username",
                        style = MaterialTheme.typography.bodySmall,
                        color = Muted,
                    )
                }
            }
            Text(
                text = formatMoney(payment.amountRub),
                style = MaterialTheme.typography.titleMedium,
                color = Brass,
            )
        }
    }
}
