package com.opencode.videodownloader

enum class MediaKind { VIDEO, AUDIO }

/**
 * A selectable download target derived from the video's available formats.
 * [height] is null for "Best available" and for audio downloads.
 */
data class QualityOption(
    val label: String,
    val height: Int?,
    val kind: MediaKind,
) {
    val isAudio: Boolean get() = kind == MediaKind.AUDIO
}

/** Metadata shown in the UI before downloading. */
data class VideoMeta(
    val id: String,
    val title: String,
    val uploader: String?,
    val thumbnail: String?,
    val durationSeconds: Long?,
    /** Distinct video heights offered by the site, descending. */
    val heights: List<Int>,
    val webpageUrl: String,
)

fun heightLabel(height: Int): String = when {
    height >= 4320 -> "$height" + "p (8K)"
    height >= 2160 -> "$height" + "p (4K)"
    height >= 1440 -> "$height" + "p (2K)"
    else -> "$height" + "p"
}

/** Live state of the current (or most recent) download. */
data class DownloadUi(
    val active: Boolean = false,
    val progress: Float = 0f,
    val etaSeconds: Long = -1,
    val status: String = "",
    val done: HistoryEntry? = null,
    val cancelled: Boolean = false,
)
