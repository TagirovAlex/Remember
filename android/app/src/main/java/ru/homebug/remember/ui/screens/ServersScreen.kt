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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.OpenInNew
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import ru.homebug.remember.data.Server
import ru.homebug.remember.data.formatDate
import ru.homebug.remember.data.formatMoney
import ru.homebug.remember.data.kindLabel
import ru.homebug.remember.data.periodLabel
import ru.homebug.remember.ui.AppData
import ru.homebug.remember.ui.components.EmptyState
import ru.homebug.remember.ui.components.EntityImage
import ru.homebug.remember.ui.components.LoadingState
import ru.homebug.remember.ui.components.PayButton
import ru.homebug.remember.ui.components.RememberCard
import ru.homebug.remember.ui.components.ScreenHeader
import ru.homebug.remember.ui.openExternalUrl
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Graphite
import ru.homebug.remember.ui.theme.Muted

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ServersScreen(
    data: AppData,
    refreshing: Boolean,
    onRefresh: () -> Unit,
    onPay: (Int) -> Unit,
    onToggle: (Int, Boolean) -> Unit,
    onAdd: () -> Unit,
) {
    Box(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize()) {
            ScreenHeader(
                title = "Серверы",
                subtitle = "Всего: ${data.servers.size}",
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
                    data.servers.isEmpty() && data.loading -> LoadingState(Modifier.fillMaxSize())
                    data.servers.isEmpty() -> EmptyState(
                        title = "Серверов пока нет",
                        hint = "Добавьте GPU, VM или dedicated-сервер",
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
                        items(data.servers, key = { it.id }) { server ->
                            ServerCard(
                                server = server,
                                onPay = { onPay(server.id) },
                                onToggle = { active -> onToggle(server.id, active) },
                            )
                        }
                    }
                }
            }
        }

        ExtendedFloatingActionButton(
            onClick = onAdd,
            icon = { Icon(Icons.Outlined.Add, contentDescription = null) },
            text = { Text("Сервер") },
            containerColor = Brass,
            contentColor = Graphite,
            modifier = Modifier
                .align(Alignment.BottomEnd)
                .padding(16.dp),
        )
    }
}

@Composable
private fun ServerCard(
    server: Server,
    onPay: () -> Unit,
    onToggle: (Boolean) -> Unit,
) {
    val context = LocalContext.current

    RememberCard {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
            if (!server.imageUrl.isNullOrBlank()) {
                EntityImage(server.imageUrl, 52.dp)
                Spacer(Modifier.width(12.dp))
            }
            Column(Modifier.weight(1f)) {
                Text(
                    text = server.name,
                    style = MaterialTheme.typography.titleMedium,
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    text = "${server.provider} · ${kindLabel(server.kind)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                )
            }
            Column(horizontalAlignment = Alignment.End) {
                Text(
                    text = formatMoney(server.amountRub),
                    style = MaterialTheme.typography.titleMedium,
                    color = Brass,
                )
                Text(
                    text = "в ${periodLabel(server.period)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                )
            }
        }

        Spacer(Modifier.height(8.dp))
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = "До ${formatDate(server.nextDue)}",
                style = MaterialTheme.typography.bodySmall,
                color = Muted,
            )
            Spacer(Modifier.weight(1f))
            Text(
                text = if (server.isActive) "Активен" else "Выключен",
                style = MaterialTheme.typography.labelLarge,
                color = if (server.isActive) Brass else Muted,
            )
        }

        Spacer(Modifier.height(12.dp))
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            PayButton(
                onClick = onPay,
                enabled = server.isActive,
                modifier = Modifier.weight(1f),
            )
            if (!server.panelUrl.isNullOrBlank()) {
                OutlinedButton(
                    onClick = { openExternalUrl(context, server.panelUrl) },
                    shape = RoundedCornerShape(12.dp),
                    border = BorderStroke(1.dp, Brass),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = Brass),
                    modifier = Modifier.heightIn(min = 48.dp),
                ) {
                    Icon(
                        Icons.AutoMirrored.Outlined.OpenInNew,
                        contentDescription = null,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(Modifier.width(6.dp))
                    Text("Панель")
                }
            }
        }

        Spacer(Modifier.height(4.dp))
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = "Учитывать в сводке",
                style = MaterialTheme.typography.bodySmall,
                color = Muted,
                modifier = Modifier.weight(1f),
            )
            Switch(
                checked = server.isActive,
                onCheckedChange = onToggle,
                colors = SwitchDefaults.colors(
                    checkedThumbColor = Graphite,
                    checkedTrackColor = Brass,
                    uncheckedThumbColor = Muted,
                    uncheckedTrackColor = Graphite,
                ),
            )
        }
    }
}
