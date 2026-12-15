package com.opencode.videodownloader

import android.content.Context
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import org.json.JSONObject
import java.io.File

/** Metadata plus the raw yt-dlp JSON, so the download can skip re-extraction. */
data class FetchedInfo(
    val meta: VideoMeta,
    val infoJsonPath: String?,
)

/**
 * Thin wrapper around youtubedl-android. Everything runs on the device: the
 * bundled Python runtime, yt-dlp and ffmpeg do the extraction and muxing.
 */
object Engine {

    /**
     * The yt-dlp release shipped inside the APK. The version bundled with
     * youtubedl-android ages quickly and YouTube eventually rejects its media
     * URLs with HTTP 403, so a current release is installed over it on first
     * launch (and after every app update that changes this constant).
     */
    private const val BUNDLED_YTDLP_VERSION = "2026.12.12"
    private const val BUNDLED_YTDLP_ASSET = "yt-dlp"

    // Matches youtubedl-android's internal layout.
    private const val BASE_DIR = "youtubedl-android"
    private const val YTDLP_DIR = "yt-dlp"
    private const val YTDLP_BIN = "yt-dlp"

    private const val PREFS = "engine"
    private const val KEY_VERSION = "ytdlpVersion"
    private const val KEY_BUNDLED = "bundledYtdlpVersion"

    /** How long fetched media URLs are trusted for the no-extraction download. */
    private const val INFO_MAX_AGE_MS = 10L * 60 * 1000
    private const val INFO_CACHE_PREFIX = "ytdlp-info-"

    @Volatile
    private var initialized = false

    @Volatile
    var ytdlpVersion: String? = null
        private set

    @Synchronized
    fun ensureInitialized(context: Context) {
        if (initialized) return
        val app = context.applicationContext
        // Unpacking the Python runtime and ffmpeg takes a moment on first run.
        YoutubeDL.init(app)
        FFmpeg.init(app)
        installBundledYtdlp(app)
        ytdlpVersion = prefs(app).getString(KEY_VERSION, null)
        initialized = true
    }

    /**
     * Replaces the library's outdated yt-dlp with the release bundled in the
     * APK. Runs once per bundled version; a later in-app update is kept.
     */
    private fun installBundledYtdlp(context: Context) {
        val dir = File(File(context.noBackupFilesDir, BASE_DIR), YTDLP_DIR)
        val target = File(dir, YTDLP_BIN)
        val prefs = prefs(context)
        if (prefs.getString(KEY_BUNDLED, null) == BUNDLED_YTDLP_VERSION &&
            target.isFile && target.length() > 0
        ) {
            return
        }
        dir.mkdirs()
        val temp = File(dir, "$YTDLP_BIN.tmp")
        context.assets.open(BUNDLED_YTDLP_ASSET).use { input ->
            temp.outputStream().use { output -> input.copyTo(output) }
        }
        if (!temp.renameTo(target)) {
            temp.copyTo(target, overwrite = true)
            temp.delete()
        }
        target.setReadable(true)
        prefs.edit()
            .putString(KEY_BUNDLED, BUNDLED_YTDLP_VERSION)
            .putString(KEY_VERSION, BUNDLED_YTDLP_VERSION)
            .apply()
    }

    private fun prefs(context: Context) =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /**
     * Fetches the latest stable yt-dlp from GitHub and installs it on-device.
     * Returns the new version when something was installed, or null when the
     * installed release is already current.
     */
    fun updateYtdlp(context: Context): String? {
        val app = context.applicationContext
        val status = YoutubeDL.updateYoutubeDL(app, YoutubeDL.UpdateChannel.STABLE)
        val version = runCatching { YoutubeDL.version(app) }.getOrNull()
        if (version != null) {
            prefs(app).edit().putString(KEY_VERSION, version).apply()
            ytdlpVersion = version
        }
        return if (status == YoutubeDL.UpdateStatus.DONE) ytdlpVersion else null
    }

    /**
     * Reads a link's details. When [cacheDir] is given, the raw JSON is kept so
     * [download] can reuse the resolved media URLs instead of extracting again.
     */
    fun fetchInfo(
        url: String,
        cookiesPath: String? = null,
        cacheDir: File? = null,
    ): FetchedInfo {
        val request = YoutubeDLRequest(url)
        request.addOption("--dump-single-json")
        request.addOption("--no-playlist")
        request.addOption("--skip-download")
        request.addOption("--no-warnings")
        request.addOption("--ignore-config")
        cookiesPath?.let { request.addOption("--cookies", it) }
        val response = YoutubeDL.execute(request, null, false)
        val jsonText = extractJson(response.out)
        val meta = parseMeta(url, jsonText)

        val infoPath = cacheDir?.let { dir ->
            dir.mkdirs()
            pruneInfoCache(dir)
            File.createTempFile(INFO_CACHE_PREFIX, ".json", dir)
                .apply { writeText(jsonText) }
                .absolutePath
        }
        return FetchedInfo(meta, infoPath)
    }

    private fun extractJson(out: String): String {
        val start = out.indexOf('{')
        val end = out.lastIndexOf('}')
        if (start < 0 || end <= start) {
            throw IllegalStateException("Could not read video details from this link.")
        }
        return out.substring(start, end + 1)
    }

    private fun pruneInfoCache(dir: File) {
        val cutoff = System.currentTimeMillis() - 24L * 60 * 60 * 1000
        dir.listFiles { file -> file.isFile && file.name.startsWith(INFO_CACHE_PREFIX) }
            ?.filter { it.lastModified() < cutoff }
            ?.forEach { it.delete() }
    }

    private fun parseMeta(url: String, jsonText: String): VideoMeta {
        val json = JSONObject(jsonText)

        val heights = sortedSetOf<Int>()
        val formats = json.optJSONArray("formats")
        if (formats != null) {
            for (i in 0 until formats.length()) {
                val format = formats.optJSONObject(i) ?: continue
                val height = format.optInt("height", 0)
                val vcodec = format.optString("vcodec", "none")
                if (height >= 144 && vcodec != "none") heights.add(height)
            }
        }
        val topHeight = json.optInt("height", 0)
        if (heights.isEmpty() && topHeight >= 144) heights.add(topHeight)

        val duration = json.optDouble("duration", 0.0)
        val uploader = json.optString("uploader")
            .ifBlank { json.optString("channel") }
            .ifBlank { null }
        val thumbnail = json.optString("thumbnail").ifBlank { null }
        val id = json.optString("id").ifBlank { System.currentTimeMillis().toString() }
        val title = json.optString("title").ifBlank { "Video" }
        val webpage = json.optString("webpage_url").ifBlank { url }

        return VideoMeta(
            id = id,
            title = title,
            uploader = uploader,
            thumbnail = thumbnail,
            durationSeconds = if (duration > 0) duration.toLong() else null,
            heights = heights.sortedDescending(),
            webpageUrl = webpage,
        )
    }

    /**
     * Downloads [option] into [workDir] and returns the produced media file.
     * Mirrors the desktop app's ordered format selectors so odd sites still work.
     *
     * When [infoJsonPath] is a recent JSON from [fetchInfo], yt-dlp loads it and
     * skips the slow extraction step. If those cached URLs have expired, the
     * download falls back to a fresh extraction automatically.
     */
    fun download(
        url: String,
        option: QualityOption,
        workDir: File,
        processId: String,
        cookiesPath: String? = null,
        infoJsonPath: String? = null,
        onProgress: (Float, Long, String) -> Unit,
    ): File {
        val selectors = when {
            option.isAudio -> listOf("ba/b", "b")
            else -> buildVideoSelectors(option.height)
        }
        var lastError: Throwable? = null

        val cachedInfo = usableInfoFile(infoJsonPath)
        if (cachedInfo != null) {
            onProgress(0f, -1L, "[prepare] Reusing fetched details…")
            val attemptDir = File(workDir, "cached").apply { mkdirs() }
            var bytesStarted = false
            try {
                val request = buildRequest(
                    url, selectors.first(), option, attemptDir, cookiesPath, cachedInfo,
                )
                YoutubeDL.execute(request, processId, false) { progress, eta, line ->
                    if (progress > 0f) bytesStarted = true
                    onProgress(progress, eta, line)
                }
                return findOutput(attemptDir)
                    ?: throw IllegalStateException("The download finished but no file was produced.")
            } catch (e: YoutubeDL.CanceledException) {
                throw e
            } catch (e: Throwable) {
                val message = e.message.orEmpty()
                val sessionRejected = message.contains("not a bot", ignoreCase = true) ||
                    message.contains("Sign in to confirm", ignoreCase = true)
                if (bytesStarted || sessionRejected) throw e
                // Cached media URLs can expire or be rejected; extract freshly.
                lastError = e
                onProgress(0f, -1L, "[prepare] Refreshing the link…")
            } finally {
                cachedInfo.delete()
            }
        }

        for ((index, selector) in selectors.withIndex()) {
            val attemptDir = File(workDir, "attempt-$index").apply { mkdirs() }
            val request = buildRequest(url, selector, option, attemptDir, cookiesPath, null)
            try {
                YoutubeDL.execute(request, processId, false) { progress, eta, line ->
                    onProgress(progress, eta, line)
                }
                return findOutput(attemptDir)
                    ?: throw IllegalStateException("The download finished but no file was produced.")
            } catch (e: YoutubeDL.CanceledException) {
                throw e
            } catch (e: Throwable) {
                lastError = e
                val message = e.message.orEmpty()
                val formatMissing = message.contains("Requested format is not available") ||
                    message.contains("requested format is not available")
                if (!formatMissing) throw e
                // Try the next, looser selector.
            }
        }
        throw lastError ?: IllegalStateException("No downloadable format was found for this link.")
    }

    /** Returns the cached info JSON only while its signed media URLs are fresh. */
    private fun usableInfoFile(path: String?): File? {
        val file = path?.let(::File) ?: return null
        val fresh = file.isFile && file.length() > 0 &&
            System.currentTimeMillis() - file.lastModified() <= INFO_MAX_AGE_MS
        if (!fresh) file.delete()
        return file.takeIf { fresh }
    }

    private fun buildVideoSelectors(height: Int?): List<String> {
        if (height == null) {
            return listOf(
                "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
                "bv*+ba/b",
                "b",
            )
        }
        return listOf(
            "bv*[height<=$height][vcodec^=avc1]+ba[ext=m4a]/" +
                "bv*[height<=$height][ext=mp4]+ba[ext=m4a]/" +
                "b[height<=$height][ext=mp4]/" +
                "bv*[height<=$height]+ba/b[height<=$height]/b",
            "bv*[height<=$height]+ba/b[height<=$height]/b",
            "bv*+ba/b",
            "b",
        )
    }

    private fun buildRequest(
        url: String,
        selector: String,
        option: QualityOption,
        dir: File,
        cookiesPath: String?,
        infoJson: File?,
    ): YoutubeDLRequest {
        val request = YoutubeDLRequest(url)
        request.addOption("-o", File(dir, "%(title).150B [%(id)s].%(ext)s").absolutePath)
        request.addOption("--no-playlist")
        request.addOption("--windows-filenames")
        request.addOption("--no-mtime")
        request.addOption("--newline")
        request.addOption("--no-warnings")
        request.addOption("--ignore-config")
        infoJson?.let { request.addOption("--load-info-json", it.absolutePath) }
        request.addOption("--retries", 5)
        request.addOption("--fragment-retries", 5)
        request.addOption("--concurrent-fragments", 4)
        cookiesPath?.let { request.addOption("--cookies", it) }
        request.addOption("-f", selector)
        if (option.isAudio) {
            request.addOption("-x")
            request.addOption("--audio-format", "mp3")
            request.addOption("--audio-quality", "0")
        } else {
            request.addOption("--merge-output-format", "mp4")
        }
        return request
    }

    fun cancel(processId: String) {
        runCatching { YoutubeDL.destroyProcessById(processId) }
    }

    private val mediaExtensions = setOf(
        "mp4", "m4v", "mkv", "webm", "mov", "avi", "flv", "ts",
        "mp3", "m4a", "opus", "ogg", "wav", "aac",
    )

    private fun findOutput(dir: File): File? = dir.walkTopDown()
        .filter { it.isFile && it.extension.lowercase() in mediaExtensions && it.length() > 0 }
        .maxByOrNull { it.lastModified() }

    /** Turns yt-dlp's noisy stderr into a single readable sentence. */
    fun friendlyError(error: Throwable): String {
        val raw = error.message?.takeIf { it.isNotBlank() }
            ?: return error.javaClass.simpleName
        val errorLine = raw.lineSequence()
            .lastOrNull { it.contains("ERROR:", ignoreCase = true) }
            ?.substringAfter("ERROR:", "")
            ?.trim()
        val message = errorLine?.takeIf { it.isNotBlank() }
            ?: raw.lineSequence().lastOrNull { it.isNotBlank() }
            ?: raw
        if (message.contains("HTTP Error 403", ignoreCase = true) ||
            message.contains("Forbidden", ignoreCase = true)
        ) {
            return "The site rejected this download (HTTP 403). Tap Update next to yt-dlp " +
                "and try again; for private videos, add cookies first."
        }
        if (message.contains("not a bot", ignoreCase = true) ||
            message.contains("Sign in to confirm", ignoreCase = true)
        ) {
            return "The site wants a signed-in session. Import a fresh cookies.txt and try again."
        }
        return message.take(280)
    }
}
