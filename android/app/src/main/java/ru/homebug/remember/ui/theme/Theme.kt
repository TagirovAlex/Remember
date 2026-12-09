package ru.homebug.remember.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

private val OpsDarkColors = darkColorScheme(
    primary = OpsPrimary,
    onPrimary = OpsBackground,
    primaryContainer = OpsPrimaryDim,
    onPrimaryContainer = OpsOnBackground,
    secondary = OpsMuted,
    onSecondary = OpsBackground,
    secondaryContainer = OpsSurfaceVariant,
    onSecondaryContainer = OpsOnBackground,
    tertiary = OpsSuccess,
    onTertiary = OpsBackground,
    background = OpsBackground,
    onBackground = OpsOnBackground,
    surface = OpsSurface,
    onSurface = OpsOnBackground,
    surfaceVariant = OpsSurfaceVariant,
    onSurfaceVariant = OpsMuted,
    surfaceTint = OpsPrimary,
    outline = OpsOutline,
    outlineVariant = OpsOutline,
    error = OpsError,
    onError = OpsOnBackground,
    errorContainer = Color(0xFF3A2320),
    onErrorContainer = OpsOnBackground,
    inverseSurface = OpsOnBackground,
    inverseOnSurface = OpsBackground,
)

private val PaperLightColors = lightColorScheme(
    primary = PaperPrimary,
    onPrimary = Color.White,
    primaryContainer = PaperPrimaryDim,
    onPrimaryContainer = PaperOnBackground,
    secondary = PaperMuted,
    onSecondary = Color.White,
    secondaryContainer = PaperSurfaceVariant,
    onSecondaryContainer = PaperOnBackground,
    tertiary = PaperSuccess,
    onTertiary = Color.White,
    background = PaperBackground,
    onBackground = PaperOnBackground,
    surface = PaperSurface,
    onSurface = PaperOnBackground,
    surfaceVariant = PaperSurfaceVariant,
    onSurfaceVariant = PaperMuted,
    surfaceTint = PaperPrimary,
    outline = PaperOutline,
    outlineVariant = PaperOutline,
    error = PaperError,
    onError = Color.White,
    errorContainer = Color(0xFFF3D6D1),
    onErrorContainer = PaperOnBackground,
    inverseSurface = PaperOnBackground,
    inverseOnSurface = PaperSurface,
)

private val SignalDarkColors = darkColorScheme(
    primary = SignalPrimary,
    onPrimary = SignalBackgroundDeep,
    primaryContainer = SignalPrimaryDim,
    onPrimaryContainer = SignalOnBackground,
    secondary = SignalMuted,
    onSecondary = SignalBackgroundDeep,
    secondaryContainer = SignalSurfaceVariant,
    onSecondaryContainer = SignalOnBackground,
    tertiary = SignalSuccess,
    onTertiary = SignalBackgroundDeep,
    background = SignalBackground,
    onBackground = SignalOnBackground,
    surface = SignalSurface,
    onSurface = SignalOnBackground,
    surfaceVariant = SignalSurfaceVariant,
    onSurfaceVariant = SignalMuted,
    surfaceTint = SignalPrimary,
    outline = SignalOutline,
    outlineVariant = SignalOutline,
    error = SignalError,
    onError = SignalBackgroundDeep,
    errorContainer = Color(0xFF3A2320),
    onErrorContainer = SignalOnBackground,
    inverseSurface = SignalOnBackground,
    inverseOnSurface = SignalBackground,
)

private val RememberTypography = Typography(
    headlineMedium = TextStyle(
        fontFamily = FontFamily.Serif,
        fontWeight = FontWeight.SemiBold,
        fontSize = 28.sp,
        lineHeight = 34.sp,
    ),
    headlineSmall = TextStyle(
        fontFamily = FontFamily.Serif,
        fontWeight = FontWeight.SemiBold,
        fontSize = 23.sp,
        lineHeight = 28.sp,
    ),
    titleLarge = TextStyle(
        fontFamily = FontFamily.Serif,
        fontWeight = FontWeight.SemiBold,
        fontSize = 19.sp,
        lineHeight = 24.sp,
    ),
    titleMedium = TextStyle(
        fontWeight = FontWeight.SemiBold,
        fontSize = 16.sp,
        lineHeight = 21.sp,
    ),
    bodyMedium = TextStyle(
        fontSize = 14.sp,
        lineHeight = 20.sp,
    ),
    bodySmall = TextStyle(
        fontSize = 12.sp,
        lineHeight = 17.sp,
    ),
    labelLarge = TextStyle(
        fontWeight = FontWeight.SemiBold,
        fontSize = 14.sp,
        letterSpacing = 0.2.sp,
    ),
)

@Composable
fun RememberTheme(theme: String? = null, content: @Composable () -> Unit) {
    val colorScheme = when (theme) {
        "paper" -> PaperLightColors
        "signal" -> SignalDarkColors
        else -> OpsDarkColors
    }
    MaterialTheme(
        colorScheme = colorScheme,
        typography = RememberTypography,
        content = content,
    )
}
