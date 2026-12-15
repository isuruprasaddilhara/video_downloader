package com.opencode.videodownloader

import android.content.Context
import android.net.Uri
import java.io.File

/**
 * Stores a Netscape-format `cookies.txt` file so yt-dlp can access private,
 * age-restricted or otherwise signed-in videos. The user exports the file from
 * a browser once; the app keeps a private copy and never uploads it anywhere.
 */
object CookieStore {
    private const val FILE_NAME = "cookies.txt"

    fun file(context: Context): File = File(context.filesDir, FILE_NAME)

    /** Path for yt-dlp's `--cookies` option, or null when none was imported. */
    fun path(context: Context): String? =
        file(context).takeIf { it.isFile && it.length() > 0 }?.absolutePath

    fun hasCookies(context: Context): Boolean = path(context) != null

    /** Copies the selected document into app storage and validates its shape. */
    fun import(context: Context, uri: Uri): Int {
        val bytes = context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
            ?: throw IllegalStateException("Could not read the selected file.")
        if (bytes.isEmpty()) throw IllegalStateException("The selected file is empty.")

        val text = bytes.toString(Charsets.UTF_8)
        val cookieLines = text.lineSequence()
            .map { it.trim() }
            .filter { it.isNotEmpty() }
            .filter { !it.startsWith("#") || it.startsWith("#HttpOnly_") }
            .count { it.split('\t').size >= 7 }

        if (cookieLines == 0) {
            throw IllegalStateException(
                "That file is not a Netscape cookies.txt export. Export cookies with a " +
                    "browser extension such as \"Get cookies.txt LOCALLY\".",
            )
        }

        file(context).writeBytes(bytes)
        return cookieLines
    }

    fun clear(context: Context) {
        runCatching { file(context).delete() }
    }
}
