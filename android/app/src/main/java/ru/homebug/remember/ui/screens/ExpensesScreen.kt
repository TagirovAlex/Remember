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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.Delete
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
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import ru.homebug.remember.data.Expense
import ru.homebug.remember.data.formatDate
import ru.homebug.remember.data.formatMoney
import ru.homebug.remember.ui.AppData
import ru.homebug.remember.ui.components.ConfirmDialog
import ru.homebug.remember.ui.components.EmptyState
import ru.homebug.remember.ui.components.EntityImage
import ru.homebug.remember.ui.components.LoadingState
import ru.homebug.remember.ui.components.RememberCard
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Danger
import ru.homebug.remember.ui.theme.Graphite
import ru.homebug.remember.ui.theme.Muted
import ru.homebug.remember.ui.theme.Parchment

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ExpensesScreen(
    data: AppData,
    refreshing: Boolean,
    onBack: () -> Unit,
    onRefresh: () -> Unit,
    onAdd: () -> Unit,
    onDelete: (Int) -> Unit,
) {
    var pendingDelete by remember { mutableStateOf<Expense?>(null) }
    Scaffold(
        containerColor = Graphite,
        topBar = {
            TopAppBar(
                title = { Text("Расходы", style = MaterialTheme.typography.titleLarge) },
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
                    IconButton(onClick = onAdd) {
                        Icon(Icons.Outlined.Add, contentDescription = "Добавить расход")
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
                    data.expenses.isEmpty() && data.loading ->
                        LoadingState(Modifier.fillMaxSize())

                    data.expenses.isEmpty() -> EmptyState(
                        title = "Расходов пока нет",
                        hint = "Добавьте разовый платёж кнопкой «+»",
                        modifier = Modifier.fillMaxSize(),
                    )

                    else -> LazyColumn(
                        modifier = Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(16.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        items(data.expenses, key = { it.id }) { expense ->
                            ExpenseCard(
                                expense = expense,
                                onDelete = { pendingDelete = expense },
                            )
                        }
                    }
                }
            }
        }
    }

    pendingDelete?.let { expense ->
        ConfirmDialog(
            title = "Удалить расход?",
            text = "«${expense.title}» будет удалён без возможности восстановления.",
            confirmLabel = "Удалить",
            onConfirm = {
                onDelete(expense.id)
                pendingDelete = null
            },
            onDismiss = { pendingDelete = null },
        )
    }
}

@Composable
private fun ExpenseCard(expense: Expense, onDelete: () -> Unit) {
    RememberCard {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
            if (!expense.imageUrl.isNullOrBlank()) {
                EntityImage(expense.imageUrl, 52.dp)
                Spacer(Modifier.width(12.dp))
            }
            Column(Modifier.weight(1f)) {
                Text(
                    text = expense.title,
                    style = MaterialTheme.typography.titleMedium,
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    text = listOfNotNull(
                        expense.category?.takeIf { it.isNotBlank() },
                        formatDate(expense.paidDate),
                    ).joinToString(" · "),
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                )
            }
            Text(
                text = formatMoney(expense.amountRub),
                style = MaterialTheme.typography.titleMedium,
                color = Brass,
            )
            IconButton(onClick = onDelete) {
                Icon(
                    imageVector = Icons.Outlined.Delete,
                    contentDescription = "Удалить",
                    tint = Danger,
                )
            }
        }
    }
}
