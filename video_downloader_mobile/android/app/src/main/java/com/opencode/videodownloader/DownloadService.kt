package com.opencode.videodownloader

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.Uri
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import com.yausername.youtubedl_android.YoutubeDL
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.io.File

/** Everything needed to run one download in the background service. */
data class DownloadRequest(
    val jobId: String,
    val url: String,
    val title: String,
    val label: String,
    val height: Int?,
    val isAudio: Boolean,
    /** Recent metadata JSON from the fetch screen; lets yt-dlp skip extraction. */
    val infoJsonPath: String? = null,
) {
    fun option(): QualityOption =
        QualityOption(label, height, if (isAudio) MediaKind.AUDIO else MediaKind.VIDEO)
}

/**
 * Holds the live download state outside the Activity so it survives
 * configuration changes and continues while the app is in the background.
 */
object DownloadSession {
    val download = MutableStateFlow<DownloadUi?>(null)
    val errors = MutableStateFlow<String?>(null)

    private val lock = Any()
    private var activeJobId: String? = null

    /** Reserves the single download slot. Returns false when one is running. */
    fun reserve(jobId: String): Boolean = synchronized(lock) {
        if (activeJobId != null) {
            false
        } else {
            activeJobId = jobId
            true
        }
    }

    fun release(jobId: String) {
        synchronized(lock) { if (activeJobId == jobId) activeJobId = null }
    }

    fun isRunning(): Boolean = synchronized(lock) { activeJobId != null }

    fun update(ui: DownloadUi?) {
        download.value = ui
    }

    fun fail(message: String) {
        errors.value = message
    }

    fun clearIfIdle() {
        if (!isRunning()) download.value = null
    }
}

/**
 * Foreground service that performs the actual extraction and download, so the
 * user can leave the app or lock the phone while a file is being saved.
 */
class DownloadService : Service() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var job: Job? = null

    @Volatile
    private var currentJobId: String? = null

    @Volatile
    private var lastNotifyAt = 0L

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        createChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_START -> startDownload(intent, startId)
            ACTION_CANCEL -> cancelDownload()
        }
        return START_NOT_STICKY
    }

    private fun startDownload(intent: Intent, startId: Int) {
        if (job?.isActive == true) return
        val jobId = intent.getStringExtra(EXTRA_JOB_ID) ?: return
        val request = DownloadRequest(
            jobId = jobId,
            url = intent.getStringExtra(EXTRA_URL) ?: return,
            title = intent.getStringExtra(EXTRA_TITLE) ?: "Video",
            label = intent.getStringExtra(EXTRA_LABEL) ?: "Best available",
            height = intent.getIntExtra(EXTRA_HEIGHT, -1).takeIf { it > 0 },
            isAudio = intent.getBooleanExtra(EXTRA_AUDIO, false),
            infoJsonPath = intent.getStringExtra(EXTRA_INFO_JSON),
        )
        val option = request.option()
        currentJobId = jobId
        lastNotifyAt = 0L

        val starting = buildProgressNotification(
            request.title,
            "Preparing download…",
            progress = 0f,
            indeterminate = true,
        )
        ServiceCompat.startForeground(
            this,
            PROGRESS_NOTIFICATION_ID,
            starting,
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
            } else {
                0
            },
        )
        DownloadSession.update(DownloadUi(active = true, status = "Preparing download…"))

        job = scope.launch {
            val workDir = File(cacheDir, "downloads/$jobId").apply { mkdirs() }
            try {
                Engine.ensureInitialized(applicationContext)
                val cookiesPath = CookieStore.path(this@DownloadService)
                val file = Engine.download(
                    url = request.url,
                    option = option,
                    workDir = workDir,
                    processId = jobId,
                    cookiesPath = cookiesPath,
                    infoJsonPath = request.infoJsonPath,
                ) { progress, eta, line ->
                    val now = System.currentTimeMillis()
                    if (progress < 99.5f && now - lastNotifyAt < 120) return@download
                    val merging = line.contains("[Merger]")
                    val converting = line.contains("[ExtractAudio]")
                    val finalizing = progress >= 99.5f && !merging && !converting
                    val status = when {
                        merging -> "Merging video and audio…"
                        converting -> "Converting to MP3…"
                        finalizing -> "Finalizing the file…"
                        else -> cleanStatus(line)
                    }
                    val value = if (merging || converting || finalizing) 0.99f
                    else (progress / 100f).coerceIn(0f, 1f)

                    DownloadSession.update(
                        DownloadUi(
                            active = true,
                            progress = value,
                            etaSeconds = eta,
                            status = status,
                        ),
                    )
                    if (now - lastNotifyAt >= 500) {
                        lastNotifyAt = now
                        notifyProgress(
                            title = request.title,
                            status = status.ifBlank { "Downloading…" },
                            progress = value,
                        )
                    }
                }

                val entry = GallerySaver.save(applicationContext, file, option.kind)
                val historyEntry = HistoryEntry(
                    id = jobId,
                    title = request.title,
                    quality = option.label,
                    uri = entry.toString(),
                    fileName = file.name,
                    mime = GallerySaver.mimeFor(file.name),
                    timestamp = System.currentTimeMillis(),
                    isAudio = option.isAudio,
                    thumbnail = null,
                )
                HistoryStore.add(applicationContext, historyEntry)
                DownloadSession.update(
                    DownloadUi(
                        active = false,
                        progress = 1f,
                        done = historyEntry,
                        status = "Saved to gallery",
                    ),
                )
                notifySuccess(historyEntry)
            } catch (t: Throwable) {
                val cancelled = t is YoutubeDL.CanceledException ||
                    t is CancellationException ||
                    !isActive
                if (cancelled) {
                    DownloadSession.update(
                        DownloadUi(
                            active = false,
                            cancelled = true,
                            status = "Download cancelled.",
                        ),
                    )
                } else {
                    val message = Engine.friendlyError(t)
                    DownloadSession.update(null)
                    DownloadSession.fail(message)
                    notifyFailure(message)
                }
            } finally {
                runCatching { workDir.deleteRecursively() }
                request.infoJsonPath?.let { path -> runCatching { File(path).delete() } }
                stopForegroundCompat()
                currentJobId = null
                DownloadSession.release(jobId)
                stopSelf(startId)
            }
        }
    }

    private fun cancelDownload() {
        val id = currentJobId
        if (id != null) {
            DownloadSession.update(
                DownloadSession.download.value?.copy(status = "Cancelling…", cancelled = true),
            )
            Engine.cancel(id)
        }
        job?.cancel()
        if (job?.isActive != true) stopSelf()
    }

    override fun onDestroy() {
        job?.cancel()
        currentJobId?.let { Engine.cancel(it) }
        currentJobId = null
        scope.cancel()
        super.onDestroy()
    }

    private fun createChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                "Downloads",
                NotificationManager.IMPORTANCE_LOW,
            ).apply {
                description = "Download progress and completed files"
                setShowBadge(false)
            }
            getSystemService(NotificationManager::class.java)?.createNotificationChannel(channel)
        }
    }

    private fun buildProgressNotification(
        title: String,
        status: String,
        progress: Float,
        indeterminate: Boolean = false,
    ) = NotificationCompat.Builder(this, CHANNEL_ID)
        .setSmallIcon(R.drawable.ic_stat_download)
        .setContentTitle(title.take(60))
        .setContentText(status)
        .setOnlyAlertOnce(true)
        .setOngoing(true)
        .setSilent(true)
        .setProgress(100, (progress * 100).toInt(), indeterminate)
        .setContentIntent(contentIntent())
        .addAction(0, "Cancel", cancelIntent())
        .build()

    private fun notifyProgress(title: String, status: String, progress: Float) {
        val notification = buildProgressNotification(title, status, progress)
        runCatching {
            NotificationManagerCompat.from(this)
                .notify(PROGRESS_NOTIFICATION_ID, notification)
        }
    }

    private fun notifySuccess(entry: HistoryEntry) {
        val openIntent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(Uri.parse(entry.uri), entry.mime)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        val notification = NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_download_done)
            .setContentTitle("Download complete")
            .setContentText(entry.fileName)
            .setStyle(NotificationCompat.BigTextStyle().bigText(entry.fileName))
            .setAutoCancel(true)
            .setContentIntent(contentIntent())
            .addAction(
                0,
                "Open",
                PendingIntent.getActivity(
                    this,
                    2,
                    openIntent,
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
                ),
            )
            .build()
        runCatching {
            NotificationManagerCompat.from(this).notify(SUCCESS_NOTIFICATION_ID, notification)
        }
    }

    private fun notifyFailure(message: String) {
        val notification = NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_download)
            .setContentTitle("Download failed")
            .setContentText(message)
            .setStyle(NotificationCompat.BigTextStyle().bigText(message))
            .setAutoCancel(true)
            .setContentIntent(contentIntent())
            .build()
        runCatching {
            NotificationManagerCompat.from(this).notify(FAILURE_NOTIFICATION_ID, notification)
        }
    }

    private fun contentIntent(): PendingIntent {
        val intent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        return PendingIntent.getActivity(
            this,
            0,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
    }

    private fun cancelIntent(): PendingIntent {
        val intent = Intent(this, DownloadService::class.java).setAction(ACTION_CANCEL)
        return PendingIntent.getService(
            this,
            1,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
    }

    private fun stopForegroundCompat() {
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
    }

    companion object {
        private const val CHANNEL_ID = "downloads"
        private const val PROGRESS_NOTIFICATION_ID = 1001
        private const val SUCCESS_NOTIFICATION_ID = 1002
        private const val FAILURE_NOTIFICATION_ID = 1003

        private const val ACTION_START = "com.opencode.videodownloader.action.START"
        private const val ACTION_CANCEL = "com.opencode.videodownloader.action.CANCEL"

        private const val EXTRA_JOB_ID = "job_id"
        private const val EXTRA_URL = "url"
        private const val EXTRA_TITLE = "title"
        private const val EXTRA_LABEL = "label"
        private const val EXTRA_HEIGHT = "height"
        private const val EXTRA_AUDIO = "audio"
        private const val EXTRA_INFO_JSON = "info_json"

        fun start(context: Context, request: DownloadRequest) {
            val intent = Intent(context, DownloadService::class.java).apply {
                action = ACTION_START
                putExtra(EXTRA_JOB_ID, request.jobId)
                putExtra(EXTRA_URL, request.url)
                putExtra(EXTRA_TITLE, request.title)
                putExtra(EXTRA_LABEL, request.label)
                putExtra(EXTRA_HEIGHT, request.height ?: -1)
                putExtra(EXTRA_AUDIO, request.isAudio)
                putExtra(EXTRA_INFO_JSON, request.infoJsonPath)
            }
            ContextCompat.startForegroundService(context, intent)
        }

        fun cancel(context: Context) {
            val intent = Intent(context, DownloadService::class.java).setAction(ACTION_CANCEL)
            runCatching { context.startService(intent) }
        }
    }
}

private fun cleanStatus(line: String): String {
    val trimmed = line.trim()
    return when {
        trimmed.isEmpty() -> "Downloading…"
        trimmed.startsWith("[prepare]") -> trimmed.removePrefix("[prepare]").trim().take(160)
        trimmed.contains("Downloading webpage", ignoreCase = true) -> "Reading the video page…"
        trimmed.contains("Solving JS challenge", ignoreCase = true) -> "Preparing video formats…"
        trimmed.contains("player API JSON", ignoreCase = true) -> "Preparing video formats…"
        trimmed.contains("client config", ignoreCase = true) -> "Preparing video formats…"
        trimmed.contains("Downloading player", ignoreCase = true) -> "Preparing video formats…"
        trimmed.contains("Downloading m3u8", ignoreCase = true) -> "Reading the stream manifest…"
        trimmed.contains("Downloading MPD", ignoreCase = true) -> "Reading the stream manifest…"
        trimmed.contains("[info]", ignoreCase = true) && trimmed.contains("Downloading", ignoreCase = true) ->
            "Starting transfer…"
        trimmed.startsWith("[download]") -> trimmed.removePrefix("[download]").trim().take(160)
        trimmed.startsWith("[hlsnative]") || trimmed.startsWith("[dash]") -> "Downloading stream…"
        trimmed.startsWith("[youtube]", ignoreCase = true) -> "Preparing YouTube link…"
        else -> trimmed.take(160)
    }
}
