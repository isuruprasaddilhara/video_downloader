package com.opencode.videodownloader.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

// Catppuccin Mocha palette, matching the desktop app.
val AppBg = Color(0xFF1E1E2E)
val Panel = Color(0xFF181825)
val PanelHigh = Color(0xFF313244)
val Accent = Color(0xFF89B4FA)
val TextMain = Color(0xFFCDD6F4)
val TextMuted = Color(0xFFA6ADC8)
val OkGreen = Color(0xFFA6E3A1)
val DangerRed = Color(0xFFF38BA8)
val DividerColor = Color(0xFF45475A)

private val DarkColors = darkColorScheme(
    primary = Accent,
    onPrimary = Color(0xFF11111B),
    primaryContainer = PanelHigh,
    onPrimaryContainer = TextMain,
    secondary = OkGreen,
    onSecondary = Color(0xFF11111B),
    background = AppBg,
    onBackground = TextMain,
    surface = AppBg,
    onSurface = TextMain,
    surfaceVariant = PanelHigh,
    onSurfaceVariant = TextMuted,
    outline = DividerColor,
    outlineVariant = DividerColor,
    error = DangerRed,
    onError = Color(0xFF11111B),
    errorContainer = Color(0xFF3A1E29),
    onErrorContainer = Color(0xFFF5C2D4),
)

@Composable
fun VideoDownloaderTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = DarkColors,
        content = content,
    )
}
