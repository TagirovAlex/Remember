package ru.homebug.remember.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import ru.homebug.remember.data.AdminSetting
import ru.homebug.remember.ui.AdminState
import ru.homebug.remember.ui.components.RememberCard
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Danger
import ru.homebug.remember.ui.theme.Graphite
import ru.homebug.remember.ui.theme.Muted
import ru.homebug.remember.ui.theme.Parchment

/** Admin-only block rendered on the "Ещё" screen. */
@Composable
fun AdminSection(
    state: AdminState,
    onStartBot: () -> Unit,
    onStopBot: () -> Unit,
    onSaveSettings: (Map<String, JsonElement>) -> Unit,
    onReload: () -> Unit,
) {
    val bot = state.status?.bot
    val statusText = when {
        state.loading && bot == null -> "Загрузка…"
        !bot?.error.isNullOrBlank() -> "Ошибка"
        bot?.running == true -> "Запущен"
        else -> "Остановлен"
    }

    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        RememberCard {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = "Администрирование",
                    style = MaterialTheme.typography.titleMedium,
                    color = Parchment,
                    modifier = Modifier.weight(1f),
                )
                IconButton(onClick = onReload, enabled = !state.loading) {
                    Icon(Icons.Outlined.Refresh, contentDescription = "Обновить")
                }
            }
            Text(
                text = "Бот: $statusText",
                style = MaterialTheme.typography.bodyMedium,
                color = Parchment,
            )
            bot?.username?.takeIf { it.isNotBlank() }?.let { username ->
                Text(
                    text = "Подключён: @$username",
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                )
            }
            bot?.error?.takeIf { it.isNotBlank() }?.let { error ->
                Text(
                    text = "Ошибка: $error",
                    style = MaterialTheme.typography.bodySmall,
                    color = Danger,
                )
            }
            state.error?.let { error ->
                Text(
                    text = error,
                    style = MaterialTheme.typography.bodySmall,
                    color = Danger,
                )
            }
            state.status?.counts?.let { counts ->
                Text(
                    text = "Пользователи: ${counts.users} · Устройства: ${counts.devices} · " +
                        "Серверы: ${counts.servers} · Подписки: ${counts.subscriptions}",
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                )
            }

            Spacer(Modifier.height(8.dp))
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                OutlinedButton(
                    onClick = onStartBot,
                    enabled = !state.saving && bot?.running != true,
                ) {
                    Text("Запустить")
                }
                OutlinedButton(
                    onClick = onStopBot,
                    enabled = !state.saving && bot?.running == true,
                ) {
                    Text("Остановить")
                }
                if (state.saving || (state.loading && bot != null)) {
                    CircularProgressIndicator(
                        modifier = Modifier.size(20.dp),
                        strokeWidth = 2.dp,
                        color = Brass,
                    )
                }
            }
        }

        val visibleSettings = state.settings.filter { it.key != "proxy_password" }
        if (visibleSettings.isNotEmpty()) {
            var values by remember(state.settings) {
                mutableStateOf(
                    visibleSettings.associate { it.key to it.editableValue() },
                )
            }

            RememberCard {
                Text(
                    text = "Настройки",
                    style = MaterialTheme.typography.titleMedium,
                    color = Parchment,
                )
                Spacer(Modifier.height(8.dp))
                visibleSettings.forEach { item ->
                    if (item.type == "bool") {
                        Row(
                            Modifier
                                .fillMaxWidth()
                                .padding(vertical = 4.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(Modifier.weight(1f)) {
                                Text(
                                    text = item.label(),
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = Parchment,
                                )
                                if (item.description.isNotBlank()) {
                                    Text(
                                        text = item.description,
                                        style = MaterialTheme.typography.bodySmall,
                                        color = Muted,
                                    )
                                }
                            }
                            Switch(
                                checked = values[item.key] == "true",
                                onCheckedChange = { checked ->
                                    values = values + (item.key to checked.toString())
                                },
                                enabled = !state.saving,
                            )
                        }
                    } else {
                        OutlinedTextField(
                            value = values[item.key].orEmpty(),
                            onValueChange = { input -> values = values + (item.key to input) },
                            label = { Text(item.label()) },
                            singleLine = true,
                            keyboardOptions = if (item.type == "int") {
                                KeyboardOptions(keyboardType = KeyboardType.Number)
                            } else {
                                KeyboardOptions.Default
                            },
                            enabled = !state.saving,
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(vertical = 4.dp),
                        )
                    }
                }

                Spacer(Modifier.height(8.dp))
                Button(
                    onClick = { onSaveSettings(buildSettingsValues(visibleSettings, values)) },
                    enabled = !state.saving,
                    colors = androidx.compose.material3.ButtonDefaults.buttonColors(
                        containerColor = Brass,
                        contentColor = Graphite,
                    ),
                ) {
                    Text(if (state.saving) "Сохранение…" else "Сохранить")
                }
            }
        }
    }
}

private fun AdminSetting.editableValue(): String =
    if (type == "bool") {
        (value as? JsonPrimitive)?.booleanOrNull?.toString() ?: "false"
    } else {
        (value as? JsonPrimitive)?.contentOrNull.orEmpty()
    }

private fun AdminSetting.label(): String =
    description.takeIf { it.isNotBlank() } ?: key

private fun buildSettingsValues(
    items: List<AdminSetting>,
    values: Map<String, String>,
): Map<String, JsonElement> = items.associate { item ->
    val raw = values[item.key].orEmpty()
    item.key to when (item.type) {
        "bool" -> JsonPrimitive(raw == "true")
        "int" -> JsonPrimitive(raw.toIntOrNull() ?: 0)
        else -> JsonPrimitive(raw)
    }
}
