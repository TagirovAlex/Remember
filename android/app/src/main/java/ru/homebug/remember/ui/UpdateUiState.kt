package ru.homebug.remember.ui

import java.io.File
import ru.homebug.remember.data.update.UpdateManifest

/** UI state for the in-app release update dialog. */
data class UpdateUiState(
    val manifest: UpdateManifest? = null,
    val downloading: Boolean = false,
    val progress: Float = 0f,
    val file: File? = null,
    val error: String? = null,
)
