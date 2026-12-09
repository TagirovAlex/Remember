package ru.homebug.remember.ui

import ru.homebug.remember.data.AdminSetting
import ru.homebug.remember.data.AdminStatus

/** State of the admin block shown on the "Ещё" screen. */
data class AdminState(
    val status: AdminStatus? = null,
    val settings: List<AdminSetting> = emptyList(),
    val loading: Boolean = false,
    val saving: Boolean = false,
    val error: String? = null,
)
