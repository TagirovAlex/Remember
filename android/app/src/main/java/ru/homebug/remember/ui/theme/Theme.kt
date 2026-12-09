package ru.homebug.remember.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

private val OpsDarkColors = darkColorScheme(
    primary = Brass,
    onPrimary = Graphite,
    primaryContainer = BrassDim,
    onPrimaryContainer = Parchment,
    secondary = Muted,
    onSecondary = Graphite,
    secondaryContainer = GraphiteSoft,
    onSecondaryContainer = Parchment,
    tertiary = Brass,
    onTertiary = Graphite,
    background = Graphite,
    onBackground = Parchment,
    surface = GraphiteElevated,
    onSurface = Parchment,
    surfaceVariant = GraphiteSoft,
    onSurfaceVariant = Muted,
    surfaceTint = Brass,
    outline = Hairline,
    outlineVariant = Hairline,
    error = Danger,
    onError = Parchment,
    errorContainer = Color(0xFF3A2320),
    onErrorContainer = Parchment,
    inverseSurface = Parchment,
    inverseOnSurface = Graphite,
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
fun RememberTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = OpsDarkColors,
        typography = RememberTypography,
        content = content,
    )
}
