package ru.homebug.remember.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.Logout
import androidx.compose.material.icons.automirrored.outlined.ReceiptLong
import androidx.compose.material.icons.outlined.ChevronRight
import androidx.compose.material.icons.outlined.Devices
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.serialization.json.JsonElement
import ru.homebug.remember.BuildConfig
import ru.homebug.remember.data.roleLabel
import ru.homebug.remember.data.themeLabel
import ru.homebug.remember.ui.AdminState
import ru.homebug.remember.ui.AppData
import ru.homebug.remember.ui.components.ChoiceChips
import ru.homebug.remember.ui.components.ConfirmDialog
import ru.homebug.remember.ui.components.RememberCard
import ru.homebug.remember.ui.components.ScreenHeader
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Danger
import ru.homebug.remember.ui.theme.GraphiteElevated
import ru.homebug.remember.ui.theme.Hairline
import ru.homebug.remember.ui.theme.Muted
import ru.homebug.remember.ui.theme.Parchment

@Composable
fun MoreScreen(
    data: AppData,
    admin: AdminState,
    onOpenExpenses: () -> Unit,
    onOpenNotifications: () -> Unit,
    onOpenDevices: () -> Unit,
    onOpenPayments: () -> Unit,
    onCheckUpdates: () -> Unit,
    onLoadAdmin: () -> Unit,
    onStartBot: () -> Unit,
    onStopBot: () -> Unit,
    onSaveAdminSettings: (Map<String, JsonElement>) -> Unit,
    onSetTheme: (String) -> Unit,
    onRefresh: () -> Unit,
    onLogout: () -> Unit,
) {
    var confirmLogout by remember { mutableStateOf(false) }
    val profile = data.profile
    val username = profile?.username ?: "Профиль"
    val isAdmin = profile?.role == "admin"

    LaunchedEffect(isAdmin) {
        if (isAdmin) onLoadAdmin()
    }

    Column(Modifier.fillMaxSize()) {
        ScreenHeader(
            title = "Ещё",
            subtitle = "Профиль и настройки",
            loading = data.loading,
            onRefresh = onRefresh,
        )

        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                RememberCard {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Box(
                            Modifier
                                .size(52.dp)
                                .background(Brass.copy(alpha = 0.16f), CircleShape),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(
                                text = username.firstOrNull()?.uppercase() ?: "R",
                                style = MaterialTheme.typography.titleLarge,
                                color = Brass,
                            )
                        }
                        Spacer(Modifier.width(14.dp))
                        Column(Modifier.weight(1f)) {
                            Text(
                                text = username,
                                style = MaterialTheme.typography.titleMedium,
                                color = Parchment,
                            )
                            Text(
                                text = profile?.let { roleLabel(it.role) } ?: "Загрузка профиля…",
                                style = MaterialTheme.typography.bodySmall,
                                color = Muted,
                            )
                            themeLabel(profile?.theme)?.let { theme ->
                                Text(
                                    text = "Тема: $theme",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = Muted,
                                )
                            }
                        }
                    }
                }
            }

            item {
                RememberCard {
                    Text(
                        text = "Тема",
                        style = MaterialTheme.typography.titleMedium,
                        color = Parchment,
                    )
                    Spacer(Modifier.height(8.dp))
                    ChoiceChips(
                        options = listOf(
                            "ops" to "Ops",
                            "paper" to "Бумага",
                            "signal" to "Signal",
                        ),
                        selected = profile?.theme ?: "ops",
                        onSelect = onSetTheme,
                    )
                    Spacer(Modifier.height(6.dp))
                    Text(
                        text = "Выбор сохраняется в профиле и применяется сразу.",
                        style = MaterialTheme.typography.bodySmall,
                        color = Muted,
                    )
                }
            }

            item {
                Column(
                    Modifier
                        .fillMaxWidth()
                        .clip(MaterialTheme.shapes.large)
                        .background(GraphiteElevated),
                ) {
                    MenuRow(
                        icon = Icons.AutoMirrored.Outlined.ReceiptLong,
                        title = "Расходы",
                        subtitle = "Разовые платежи",
                        onClick = onOpenExpenses,
                    )
                    HorizontalDivider(color = Hairline)
                    MenuRow(
                        icon = Icons.Outlined.Notifications,
                        title = "Уведомления",
                        subtitle = "Архив полученных сообщений",
                        onClick = onOpenNotifications,
                    )
                    HorizontalDivider(color = Hairline)
                    MenuRow(
                        icon = Icons.Outlined.History,
                        title = "История платежей",
                        subtitle = "Кто и когда отметил оплату",
                        onClick = onOpenPayments,
                    )
                    HorizontalDivider(color = Hairline)
                    MenuRow(
                        icon = Icons.Outlined.Devices,
                        title = "Устройства",
                        subtitle = "Привязанные к аккаунту",
                        onClick = onOpenDevices,
                    )
                    HorizontalDivider(color = Hairline)
                    MenuRow(
                        icon = Icons.Outlined.Refresh,
                        title = "Проверить обновления",
                        subtitle = "Текущая версия ${BuildConfig.VERSION_NAME}",
                        onClick = onCheckUpdates,
                    )
                    HorizontalDivider(color = Hairline)
                    MenuRow(
                        icon = Icons.AutoMirrored.Outlined.Logout,
                        title = "Выйти",
                        subtitle = "Очистить токены на этом устройстве",
                        danger = true,
                        onClick = { confirmLogout = true },
                    )
                }
            }

            if (isAdmin) {
                item {
                    AdminSection(
                        state = admin,
                        onStartBot = onStartBot,
                        onStopBot = onStopBot,
                        onSaveSettings = onSaveAdminSettings,
                        onReload = onLoadAdmin,
                    )
                }
            }

            item {
                Text(
                    text = "Remember ${BuildConfig.VERSION_NAME} · API v1",
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
            }
        }
    }

    if (confirmLogout) {
        ConfirmDialog(
            title = "Выйти из аккаунта?",
            text = "Access- и device-токены будут удалены с этого устройства.",
            confirmLabel = "Выйти",
            onConfirm = {
                confirmLogout = false
                onLogout()
            },
            onDismiss = { confirmLogout = false },
        )
    }
}

@Composable
private fun MenuRow(
    icon: ImageVector,
    title: String,
    subtitle: String,
    onClick: () -> Unit,
    danger: Boolean = false,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick)
            .heightIn(min = 60.dp)
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(
            imageVector = icon,
            contentDescription = null,
            tint = if (danger) Danger else Brass,
            modifier = Modifier.size(22.dp),
        )
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(
                text = title,
                style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.SemiBold),
                color = if (danger) Danger else Parchment,
            )
            Text(
                text = subtitle,
                style = MaterialTheme.typography.bodySmall,
                color = Muted,
            )
        }
        Icon(
            imageVector = Icons.Outlined.ChevronRight,
            contentDescription = null,
            tint = Muted,
        )
    }
}
