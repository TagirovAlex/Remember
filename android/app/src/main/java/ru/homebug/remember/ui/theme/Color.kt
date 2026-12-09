package ru.homebug.remember.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.ui.graphics.Color

// Raw palettes for the three themes (ops, paper, signal).
internal val OpsBackground = Color(0xFF14171A)
internal val OpsSurface = Color(0xFF1B1F23)
internal val OpsSurfaceVariant = Color(0xFF23282D)
internal val OpsBackgroundDeep = Color(0xFF101214)
internal val OpsPrimary = Color(0xFFC89B52)
internal val OpsPrimaryDim = Color(0xFF7E6336)
internal val OpsOnBackground = Color(0xFFE8E2D6)
internal val OpsMuted = Color(0xFF9AA3AB)
internal val OpsOutline = Color(0xFF2E353C)
internal val OpsError = Color(0xFFD06B58)
internal val OpsSuccess = Color(0xFF6FA86F)

internal val PaperBackground = Color(0xFFF3EEE3)
internal val PaperSurface = Color(0xFFFBF7EE)
internal val PaperSurfaceVariant = Color(0xFFE7DFD0)
internal val PaperBackgroundDeep = Color(0xFFE9E1D3)
internal val PaperPrimary = Color(0xFF8A5A24)
internal val PaperPrimaryDim = Color(0xFFD8C29A)
internal val PaperOnBackground = Color(0xFF2A241C)
internal val PaperMuted = Color(0xFF6B6153)
internal val PaperOutline = Color(0xFFD5C8B2)
internal val PaperError = Color(0xFFA13B2E)
internal val PaperSuccess = Color(0xFF3F7A45)

internal val SignalBackground = Color(0xFF0E1418)
internal val SignalSurface = Color(0xFF162027)
internal val SignalSurfaceVariant = Color(0xFF1E2C34)
internal val SignalBackgroundDeep = Color(0xFF0A0F12)
internal val SignalPrimary = Color(0xFF5FC8B6)
internal val SignalPrimaryDim = Color(0xFF2E6B62)
internal val SignalOnBackground = Color(0xFFDCE7E9)
internal val SignalMuted = Color(0xFF8CA1A8)
internal val SignalOutline = Color(0xFF2A3A42)
internal val SignalError = Color(0xFFF07A66)
internal val SignalSuccess = Color(0xFF6FCB8E)

// Semantic tokens resolve from the active MaterialTheme, so every screen
// automatically follows the selected (ops / paper / signal) scheme.
val Graphite: Color
    @Composable
    @ReadOnlyComposable
    get() = MaterialTheme.colorScheme.background

val GraphiteElevated: Color
    @Composable
    @ReadOnlyComposable
    get() = MaterialTheme.colorScheme.surface

val GraphiteSoft: Color
    @Composable
    @ReadOnlyComposable
    get() = MaterialTheme.colorScheme.surfaceVariant

val GraphiteDeep: Color
    @Composable
    @ReadOnlyComposable
    get() = MaterialTheme.colorScheme.background

val Brass: Color
    @Composable
    @ReadOnlyComposable
    get() = MaterialTheme.colorScheme.primary

val BrassDim: Color
    @Composable
    @ReadOnlyComposable
    get() = MaterialTheme.colorScheme.primaryContainer

val Parchment: Color
    @Composable
    @ReadOnlyComposable
    get() = MaterialTheme.colorScheme.onBackground

val Muted: Color
    @Composable
    @ReadOnlyComposable
    get() = MaterialTheme.colorScheme.onSurfaceVariant

val Hairline: Color
    @Composable
    @ReadOnlyComposable
    get() = MaterialTheme.colorScheme.outlineVariant

val Danger: Color
    @Composable
    @ReadOnlyComposable
    get() = MaterialTheme.colorScheme.error

val Success: Color
    @Composable
    @ReadOnlyComposable
    get() = MaterialTheme.colorScheme.tertiary
