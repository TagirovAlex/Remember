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
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import java.time.LocalDate
import ru.homebug.remember.data.ExpenseCreate
import ru.homebug.remember.ui.components.AmountField
import ru.homebug.remember.ui.components.DateField
import ru.homebug.remember.ui.components.FormScaffold
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Graphite
import ru.homebug.remember.ui.theme.Parchment

@Composable
fun ExpenseFormScreen(
    onBack: () -> Unit,
    onSave: (ExpenseCreate) -> Unit,
) {
    var title by rememberSaveable { mutableStateOf("") }
    var amount by rememberSaveable { mutableStateOf("") }
    var paidDate by rememberSaveable { mutableStateOf(LocalDate.now().toString()) }
    var category by rememberSaveable { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }

    FormScaffold(title = "Новый расход", onBack = onBack) { padding ->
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
                value = title,
                onValueChange = { title = it },
                label = { Text("Название") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            AmountField(value = amount, onValueChange = { amount = it })
            DateField(
                label = "Дата оплаты",
                value = paidDate,
                onValueChange = { paidDate = it },
            )
            OutlinedTextField(
                value = category,
                onValueChange = { category = it },
                label = { Text("Категория") },
                placeholder = { Text("Например, оборудование") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )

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
                        title.isBlank() -> "Укажите название"
                        amountValue == null || amountValue <= 0 -> "Укажите сумму больше нуля"
                        paidDate.isBlank() -> "Выберите дату оплаты"
                        else -> null
                    }
                    if (error == null) {
                        onSave(
                            ExpenseCreate(
                                title = title.trim(),
                                amountRub = amountValue ?: 0,
                                paidDate = paidDate,
                                category = category.trim().takeIf { it.isNotBlank() },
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
                    text = "Добавить расход",
                    style = MaterialTheme.typography.labelLarge,
                    color = Graphite,
                )
            }
        }
    }
}
