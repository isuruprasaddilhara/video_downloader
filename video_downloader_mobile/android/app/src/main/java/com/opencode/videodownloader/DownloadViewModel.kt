package com.opencode.videodownloader

import android.app.Application
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.UUID

data class UiState(
    val engineReady: Boolean = false,
    val engineError: String? = null,
    val ytdlpVersion: String? = null,
    val updatingYtdlp: Boolean = false,
    val url: String = "",
    val fetching: Boolean = false,
    val meta: VideoMeta? = null,
    /** Raw metadata JSON used to start the download without re-extracting. */
    val infoJsonPath: String? = null,
    val selected: QualityOption = QualityOption("Best available", null, MediaKind.VIDEO),
    val download: DownloadUi? = null,
    val error: String? = null,
    val history: List<HistoryEntry> = emptyList(),
    val cookiesLoaded: Boolean = false,
)

/**
 * Owns the screen state and the metadata lookup. The download itself runs in
 * [DownloadService] and publishes progress through [DownloadSession], so it
 * keeps going while the Activity is in the background or recreated.
 */
class DownloadViewModel(app: Application) : AndroidViewModel(app) {

    private val appContext = app.applicationContext

    private val _state = MutableStateFlow(
        UiState(
            history = HistoryStore.load(app),
            cookiesLoaded = CookieStore.hasCookies(app),
        ),
    )
    val state: StateFlow<UiState> = _state.asStateFlow()

    private var pendingFetch = false

    init {
        viewModelScope.launch {
            DownloadSession.download.collect { download ->
                val history = if (download?.done != null) {
                    withContext(Dispatchers.IO) { HistoryStore.load(appContext) }
                } else {
                    _state.value.history
                }
                _state.update { it.copy(download = download, history = history) }
            }
        }
        viewModelScope.launch {
            DownloadSession.errors.collect { message ->
                if (message != null) {
                    _state.update { it.copy(error = message) }
                    DownloadSession.errors.value = null
                }
            }
        }
        initEngine()
    }

    private fun initEngine() {
        viewModelScope.launch {
            try {
                withContext(Dispatchers.IO) { Engine.ensureInitialized(appContext) }
                _state.update {
                    it.copy(
                        engineReady = true,
                        engineError = null,
                        ytdlpVersion = Engine.ytdlpVersion,
                    )
                }
                if (pendingFetch) {
                    pendingFetch = false
                    fetchInfo()
                }
            } catch (t: Throwable) {
                _state.update { it.copy(engineError = Engine.friendlyError(t)) }
            }
        }
    }

    fun retryEngine() {
        if (_state.value.engineReady) return
        _state.update { it.copy(engineError = null) }
        initEngine()
    }

    fun onUrlChange(value: String) {
        _state.update { it.copy(url = value, error = null) }
    }

    fun fetchInfo() {
        val current = _state.value
        // Never clear the progress card of a download that is still running.
        if (current.fetching || DownloadSession.isRunning()) return
        val url = current.url.trim()
        if (url.isEmpty()) return
        if (!current.engineReady) {
            // The share sheet can hand us a link before the engine is unpacked.
            pendingFetch = true
            return
        }

        DownloadSession.clearIfIdle()
        val previousInfo = current.infoJsonPath
        _state.update {
            it.copy(
                fetching = true,
                error = null,
                meta = null,
                infoJsonPath = null,
                download = null,
                selected = QualityOption("Best available", null, MediaKind.VIDEO),
            )
        }
        viewModelScope.launch {
            try {
                val fetched = withContext(Dispatchers.IO) {
                    previousInfo?.let { runCatching { File(it).delete() } }
                    Engine.fetchInfo(url, CookieStore.path(appContext), appContext.cacheDir)
                }
                _state.update {
                    it.copy(
                        fetching = false,
                        meta = fetched.meta,
                        infoJsonPath = fetched.infoJsonPath,
                    )
                }
            } catch (t: Throwable) {
                _state.update { it.copy(fetching = false, error = Engine.friendlyError(t)) }
            }
        }
    }

    fun selectOption(option: QualityOption) {
        _state.update { it.copy(selected = option) }
    }

    fun startDownload() {
        val current = _state.value
        val meta = current.meta ?: return
        // The session is the source of truth: the UI state can be stale for a frame.
        if (!current.engineReady || DownloadSession.isRunning()) return

        val option = current.selected
        val jobId = UUID.randomUUID().toString()
        if (!DownloadSession.reserve(jobId)) return

        DownloadSession.update(
            DownloadUi(active = true, status = "Starting download…"),
        )
        try {
            DownloadService.start(
                appContext,
                DownloadRequest(
                    jobId = jobId,
                    url = meta.webpageUrl,
                    title = meta.title,
                    label = option.label,
                    height = option.height,
                    isAudio = option.isAudio,
                    infoJsonPath = current.infoJsonPath,
                ),
            )
        } catch (t: Throwable) {
            DownloadSession.release(jobId)
            DownloadSession.update(null)
            DownloadSession.fail(Engine.friendlyError(t))
        }
    }

    fun cancelDownload() {
        DownloadService.cancel(appContext)
    }

    fun importCookies(uri: Uri) {
        viewModelScope.launch {
            try {
                withContext(Dispatchers.IO) { CookieStore.import(appContext, uri) }
                _state.update { it.copy(cookiesLoaded = true, error = null) }
                if (_state.value.url.isNotBlank()) fetchInfo()
            } catch (t: Throwable) {
                _state.update {
                    it.copy(error = t.message ?: "Could not import the cookies file.")
                }
            }
        }
    }

    fun clearCookies() {
        CookieStore.clear(appContext)
        _state.update { it.copy(cookiesLoaded = false) }
    }

    /** Pulls the latest yt-dlp from GitHub so future YouTube changes keep working. */
    fun updateYtdlp() {
        val current = _state.value
        if (!current.engineReady || current.updatingYtdlp || current.fetching ||
            DownloadSession.isRunning()
        ) {
            return
        }
        _state.update { it.copy(updatingYtdlp = true) }
        viewModelScope.launch {
            try {
                withContext(Dispatchers.IO) { Engine.updateYtdlp(appContext) }
                _state.update {
                    it.copy(
                        updatingYtdlp = false,
                        ytdlpVersion = Engine.ytdlpVersion,
                        error = null,
                    )
                }
            } catch (t: Throwable) {
                _state.update {
                    it.copy(
                        updatingYtdlp = false,
                        error = "Could not update yt-dlp: ${Engine.friendlyError(t)}",
                    )
                }
            }
        }
    }

    fun removeHistory(entry: HistoryEntry) {
        _state.update { it.copy(history = HistoryStore.remove(appContext, entry.id)) }
    }

    fun dismissError() {
        _state.update { it.copy(error = null) }
    }

    fun showError(message: String) {
        _state.update { it.copy(error = message) }
    }
}
