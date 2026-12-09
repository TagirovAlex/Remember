package ru.homebug.remember.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import ru.homebug.remember.ui.theme.Muted

/** Dialog offering a newer release with changelog, progress and install action. */
@Composable
fun UpdateDialog(
    state: UpdateUiState,
    onUpdate: () -> Unit,
    onDismiss: () -> Unit,
) {
    val manifest = state.manifest ?: return
    val dismissButton: (@Composable () -> Unit)? = if (manifest.mandatory) {
        null
    } else {
        { TextButton(onClick = onDismiss) { Text("Позже") } }
    }

    AlertDialog(
        onDismissRequest = { if (!manifest.mandatory) onDismiss() },
        title = { Text("Доступно обновление ${manifest.versionName}") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (manifest.changelog.isNotEmpty()) {
                    Text("Что нового:", style = MaterialTheme.typography.labelLarge)
                    manifest.changelog.forEach { item ->
                        Text("• $item", style = MaterialTheme.typography.bodySmall)
                    }
                }
                if (state.downloading) {
                    LinearProgressIndicator(
                        progress = { state.progress },
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Text(
                        text = "Загрузка: ${(state.progress * 100).toInt()}%",
                        style = MaterialTheme.typography.bodySmall,
                        color = Muted,
                    )
                }
                state.error?.let { message ->
                    Text(
                        text = message,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.error,
                    )
                }
                if (state.file != null && !state.downloading && state.error == null) {
                    Text(
                        text = "Файл загружен и проверен.",
                        style = MaterialTheme.typography.bodySmall,
                        color = Muted,
                    )
                }
            }
        },
        confirmButton = {
            TextButton(onClick = onUpdate, enabled = !state.downloading) {
                Text(
                    when {
                        state.downloading -> "Загрузка…"
                        state.file != null -> "Установить"
                        else -> "Обновить"
                    },
                )
            }
        },
        dismissButton = dismissButton,
    )
}
