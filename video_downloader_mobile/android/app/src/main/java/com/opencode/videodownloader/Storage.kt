package com.opencode.videodownloader

import android.content.ContentValues
import android.content.Context
import android.content.SharedPreferences
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import androidx.core.content.FileProvider
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID

data class HistoryEntry(
    val id: String,
    val title: String,
    val quality: String,
    val uri: String,
    val fileName: String,
    val mime: String,
    val timestamp: Long,
    val isAudio: Boolean,
    val thumbnail: String?,
)

/** Copies finished downloads into the public gallery / music library. */
object GallerySaver {

    fun mimeFor(fileName: String): String = when (fileName.substringAfterLast('.', "").lowercase()) {
        "mp4", "m4v" -> "video/mp4"
        "mkv" -> "video/x-matroska"
        "webm" -> "video/webm"
        "mov" -> "video/quicktime"
        "avi" -> "video/x-msvideo"
        "flv" -> "video/x-flv"
        "ts" -> "video/mp2t"
        "mp3" -> "audio/mpeg"
        "m4a" -> "audio/mp4"
        "opus", "ogg" -> "audio/ogg"
        "wav" -> "audio/wav"
        "aac" -> "audio/aac"
        else -> "application/octet-stream"
    }

    fun save(context: Context, file: File, kind: MediaKind): Uri {
        val mime = mimeFor(file.name)
        val isAudio = kind == MediaKind.AUDIO
        val relative = if (isAudio) {
            "${Environment.DIRECTORY_MUSIC}/Video Downloader"
        } else {
            "${Environment.DIRECTORY_MOVIES}/Video Downloader"
        }
        val collection = if (isAudio) {
            MediaStore.Audio.Media.EXTERNAL_CONTENT_URI
        } else {
            MediaStore.Video.Media.EXTERNAL_CONTENT_URI
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val resolver = context.contentResolver
            val values = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, file.name)
                put(MediaStore.MediaColumns.MIME_TYPE, mime)
                put(MediaStore.MediaColumns.RELATIVE_PATH, relative)
                put(MediaStore.MediaColumns.IS_PENDING, 1)
            }
            val uri = resolver.insert(collection, values)
                ?: throw IllegalStateException("Could not create an entry in the gallery.")
            try {
                resolver.openOutputStream(uri)?.use { output ->
                    file.inputStream().use { input -> input.copyTo(output) }
                } ?: throw IllegalStateException("Could not open the gallery file for writing.")
                val done = ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }
                resolver.update(uri, done, null, null)
            } catch (e: Throwable) {
                runCatching { resolver.delete(uri, null, null) }
                throw e
            }
            return uri
        }

        // Android 7-9: write to the public folder directly, then scan it in.
        val base = Environment.getExternalStoragePublicDirectory(
            if (isAudio) Environment.DIRECTORY_MUSIC else Environment.DIRECTORY_MOVIES,
        )
        val dir = File(base, "Video Downloader").apply { mkdirs() }
        val target = uniqueFile(dir, file.name)
        file.inputStream().use { input -> target.outputStream().use { input.copyTo(it) } }
        android.media.MediaScannerConnection.scanFile(
            context,
            arrayOf(target.absolutePath),
            arrayOf(mime),
            null,
        )
        return FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", target)
    }

    private fun uniqueFile(dir: File, name: String): File {
        var candidate = File(dir, name)
        if (!candidate.exists()) return candidate
        val dot = name.lastIndexOf('.')
        val base = if (dot > 0) name.substring(0, dot) else name
        val ext = if (dot > 0) name.substring(dot) else ""
        var index = 1
        while (candidate.exists()) {
            candidate = File(dir, "$base ($index)$ext")
            index++
        }
        return candidate
    }
}

/** Small JSON-backed history list so past downloads survive restarts. */
object HistoryStore {
    private const val PREFS = "download_history"
    private const val KEY = "entries"
    private const val LIMIT = 60

    private fun prefs(context: Context): SharedPreferences =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun load(context: Context): List<HistoryEntry> {
        val raw = prefs(context).getString(KEY, null) ?: return emptyList()
        return runCatching {
            val array = JSONArray(raw)
            buildList {
                for (i in 0 until array.length()) {
                    val item = array.optJSONObject(i) ?: continue
                    add(item.toEntry())
                }
            }
        }.getOrDefault(emptyList())
    }

    fun add(context: Context, entry: HistoryEntry): List<HistoryEntry> {
        val updated = (listOf(entry) + load(context).filterNot { it.id == entry.id }).take(LIMIT)
        persist(context, updated)
        return updated
    }

    fun remove(context: Context, id: String): List<HistoryEntry> {
        // Thumbnails expire and files can be deleted in the gallery; prune dead ones.
        val updated = load(context).filterNot { it.id == id }
        persist(context, updated)
        return updated
    }

    private fun persist(context: Context, entries: List<HistoryEntry>) {
        val array = JSONArray()
        entries.forEach { array.put(it.toJson()) }
        prefs(context).edit().putString(KEY, array.toString()).apply()
    }

    private fun JSONObject.toEntry(): HistoryEntry = HistoryEntry(
        id = optString("id", UUID.randomUUID().toString()),
        title = optString("title", "Video"),
        quality = optString("quality", "Best"),
        uri = optString("uri"),
        fileName = optString("fileName"),
        mime = optString("mime", "video/mp4"),
        timestamp = optLong("timestamp", 0L),
        isAudio = optBoolean("isAudio", false),
        thumbnail = optString("thumbnail").ifBlank { null },
    )

    private fun HistoryEntry.toJson(): JSONObject = JSONObject().apply {
        put("id", id)
        put("title", title)
        put("quality", quality)
        put("uri", uri)
        put("fileName", fileName)
        put("mime", mime)
        put("timestamp", timestamp)
        put("isAudio", isAudio)
        put("thumbnail", thumbnail ?: "")
    }
}
