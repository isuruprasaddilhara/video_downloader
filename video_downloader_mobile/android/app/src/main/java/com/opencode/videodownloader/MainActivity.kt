package com.opencode.videodownloader

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import com.opencode.videodownloader.ui.DownloaderScreen
import com.opencode.videodownloader.ui.VideoDownloaderTheme

class MainActivity : ComponentActivity() {

    private val vm: DownloadViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // The app is always dark, so keep light system-bar icons.
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
        )
        setContent {
            VideoDownloaderTheme {
                DownloaderScreen(vm)
            }
        }
        handleShareIntent(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleShareIntent(intent)
    }

    /** Accepts "Share to Video Downloader" from YouTube and other apps. */
    private fun handleShareIntent(intent: Intent?) {
        if (intent == null || intent.action != Intent.ACTION_SEND) return
        if (intent.type?.startsWith("text/") != true) return
        val text = intent.getStringExtra(Intent.EXTRA_TEXT) ?: return
        val url = URL_PATTERN.find(text)?.value ?: return
        // Consume the intent so a rotation does not refetch the same link.
        setIntent(Intent())
        vm.onUrlChange(url)
        vm.fetchInfo()
    }

    private companion object {
        val URL_PATTERN = Regex("""https?://\S+""")
    }
}
