package ru.homebug.remember.ui.screens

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
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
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
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import ru.homebug.remember.data.Device
import ru.homebug.remember.data.formatDate
import ru.homebug.remember.data.formatDateTime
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
fun DevicesScreen(
    data: AppData,
    onBack: () -> Unit,
    onRefresh: () -> Unit,
    onRevoke: (Int) -> Unit,
) {
    var pendingRevoke by remember { mutableStateOf<Device?>(null) }

    Scaffold(
        containerColor = Graphite,
        topBar = {
            TopAppBar(
                title = { Text("Устройства", style = MaterialTheme.typography.titleLarge) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Назад")
                    }
                },
                actions = {
                    if (data.loading) {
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
            when {
                data.devices.isEmpty() && data.loading ->
                    LoadingState(Modifier.fillMaxSize())

                data.devices.isEmpty() -> EmptyState(
                    title = "Привязанных устройств нет",
                    hint = "Войдите с включённым запоминанием устройства",
                    modifier = Modifier.fillMaxSize(),
                )

                else -> LazyColumn(
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(16.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    items(data.devices, key = { it.id }) { device ->
                        DeviceCard(
                            device = device,
                            onRevoke = { pendingRevoke = device },
                        )
                    }
                }
            }
        }
    }

    pendingRevoke?.let { device ->
        ConfirmDialog(
            title = "Отозвать устройство?",
            text = "«${device.name ?: "Устройство"}» больше не сможет входить без пароля.",
            confirmLabel = "Отозвать",
            onConfirm = {
                onRevoke(device.id)
                pendingRevoke = null
            },
            onDismiss = { pendingRevoke = null },
        )
    }
}

@Composable
private fun DeviceCard(device: Device, onRevoke: () -> Unit) {
    val revoked = device.revokedAt != null

    RememberCard {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
            Column(Modifier.weight(1f)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        text = device.name?.takeIf { it.isNotBlank() } ?: "Устройство",
                        style = MaterialTheme.typography.titleMedium,
                    )
                    if (device.current) {
                        Spacer(Modifier.size(8.dp))
                        Text(
                            text = "Текущее",
                            style = MaterialTheme.typography.labelLarge,
                            color = Brass,
                        )
                    }
                }
                Spacer(Modifier.height(2.dp))
                Text(
                    text = device.platform ?: "android",
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                )
                Text(
                    text = "Создано: ${formatDateTime(device.createdAt)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                )
                Text(
                    text = "Активность: ${formatDateTime(device.lastSeenAt)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                )
                device.expiresAt?.let { expiresAt ->
                    Text(
                        text = "Действует до ${formatDateTime(expiresAt)}",
                        style = MaterialTheme.typography.bodySmall,
                        color = Muted,
                    )
                }
            }
            Text(
                text = when {
                    revoked -> "Отозвано"
                    device.current -> "Сейчас"
                    else -> "Активно"
                },
                style = MaterialTheme.typography.labelLarge,
                color = when {
                    revoked -> Muted
                    device.current -> Brass
                    else -> Muted
                },
            )
        }

        if (!revoked && !device.current) {
            Spacer(Modifier.height(12.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                OutlinedButton(
                    onClick = onRevoke,
                    shape = RoundedCornerShape(12.dp),
                    border = androidx.compose.foundation.BorderStroke(1.dp, Danger.copy(alpha = 0.7f)),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = Danger),
                    modifier = Modifier.heightIn(min = 48.dp),
                ) {
                    Text("Отозвать")
                }
            }
        }
    }
}
