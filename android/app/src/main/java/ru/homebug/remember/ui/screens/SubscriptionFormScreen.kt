package ru.homebug.remember.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import java.time.LocalDate
import ru.homebug.remember.data.SubscriptionCreate
import ru.homebug.remember.ui.components.AmountField
import ru.homebug.remember.ui.components.ChoiceChips
import ru.homebug.remember.ui.components.DateField
import ru.homebug.remember.ui.components.FormScaffold
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Graphite
import ru.homebug.remember.ui.theme.Muted
import ru.homebug.remember.ui.theme.Parchment

@Composable
fun SubscriptionFormScreen(
    onBack: () -> Unit,
    onSave: (SubscriptionCreate) -> Unit,
) {
    var name by rememberSaveable { mutableStateOf("") }
    var provider by rememberSaveable { mutableStateOf("") }
    var amount by rememberSaveable { mutableStateOf("") }
    var period by rememberSaveable { mutableStateOf("monthly") }
    var nextDue by rememberSaveable {
        mutableStateOf(LocalDate.now().plusDays(7).toString())
    }
    var url by rememberSaveable { mutableStateOf("") }
    var autoRenewal by rememberSaveable { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }

    FormScaffold(title = "Новая подписка", onBack = onBack) { padding ->
        Column(
            Modifier
                .fillMaxSize()
                .padding(padding)
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            OutlinedTextField(
                value = name,
                onValueChange = { name = it },
                label = { Text("Название") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = provider,
                onValueChange = { provider = it },
                label = { Text("Провайдер") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            AmountField(value = amount, onValueChange = { amount = it })
            Text("Период оплаты", style = MaterialTheme.typography.labelLarge, color = Muted)
            ChoiceChips(
                options = listOf(
                    "monthly" to "Месяц",
                    "quarterly" to "Квартал",
                    "yearly" to "Год",
                ),
                selected = period,
                onSelect = { period = it },
            )
            DateField(
                label = "Следующий платёж",
                value = nextDue,
                onValueChange = { nextDue = it },
            )
            OutlinedTextField(
                value = url,
                onValueChange = { url = it },
                label = { Text("Ссылка на сервис") },
                placeholder = { Text("https://example.com") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                modifier = Modifier.fillMaxWidth(),
            )
            Column {
                androidx.compose.foundation.layout.Row(
                    Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "Автопродление",
                        style = MaterialTheme.typography.bodyMedium,
                        color = Muted,
                        modifier = Modifier.weight(1f),
                    )
                    Switch(
                        checked = autoRenewal,
                        onCheckedChange = { autoRenewal = it },
                        colors = SwitchDefaults.colors(
                            checkedThumbColor = Graphite,
                            checkedTrackColor = Brass,
                            uncheckedThumbColor = Muted,
                            uncheckedTrackColor = Graphite,
                        ),
                    )
                }
            }

            error?.let { message ->
                Text(
                    text = message,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                )
            }

            Spacer(Modifier.height(2.dp))
            Button(
                onClick = {
                    val amountValue = amount.toIntOrNull()
                    error = when {
                        name.isBlank() -> "Укажите название"
                        provider.isBlank() -> "Укажите провайдера"
                        amountValue == null || amountValue <= 0 -> "Укажите сумму больше нуля"
                        nextDue.isBlank() -> "Выберите дату платежа"
                        else -> null
                    }
                    if (error == null) {
                        onSave(
                            SubscriptionCreate(
                                name = name.trim(),
                                provider = provider.trim(),
                                amountRub = amountValue ?: 0,
                                period = period,
                                nextDue = nextDue,
                                url = url.trim().takeIf { it.isNotBlank() },
                                autoRenewal = autoRenewal,
                            ),
                        )
                    }
                },
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = Brass,
                    contentColor = Graphite,
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(52.dp),
            ) {
                Text(
                    text = "Добавить подписку",
                    style = MaterialTheme.typography.labelLarge,
                    color = Graphite,
                )
            }
        }
    }
}
