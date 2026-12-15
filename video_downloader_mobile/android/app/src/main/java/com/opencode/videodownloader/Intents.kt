package com.opencode.videodownloader

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.Toast

fun openEntry(context: Context, entry: HistoryEntry) {
    val intent = Intent(Intent.ACTION_VIEW).apply {
        setDataAndType(Uri.parse(entry.uri), entry.mime)
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    try {
        context.startActivity(intent)
    } catch (e: Exception) {
        Toast.makeText(context, "This file is no longer available.", Toast.LENGTH_SHORT).show()
    }
}

fun shareEntry(context: Context, entry: HistoryEntry) {
    val intent = Intent(Intent.ACTION_SEND).apply {
        type = entry.mime
        putExtra(Intent.EXTRA_STREAM, Uri.parse(entry.uri))
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    try {
        context.startActivity(Intent.createChooser(intent, "Share ${entry.title}"))
    } catch (e: ActivityNotFoundException) {
        Toast.makeText(context, "No app can share this file.", Toast.LENGTH_SHORT).show()
    }
}
