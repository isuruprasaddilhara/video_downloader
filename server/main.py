"""
Video Downloader - mobile backend.

A tiny FastAPI service that wraps yt-dlp so the Android/iOS app can fetch
video info and download files. The phone only ever talks to this server;
yt-dlp and ffmpeg do the heavy lifting here.

Run it with:
    py -m uvicorn main:app --host 0.0.0.0 --port 8000

Then point the mobile app at  http://<this-computer-LAN-IP>:8000
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import socket
import threading
import time
import uuid
from typing import Any

import yt_dlp
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOAD_DIR = os.path.join(BASE_DIR, "downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

FFMPEG = shutil.which("ffmpeg")
HAS_FFMPEG = FFMPEG is not None


def _find_runtime(name: str) -> str | None:
    """Locate a JS runtime even when it is not on PATH.

    yt-dlp 2026 needs a JavaScript runtime for YouTube. Deno is the default,
    but Node, Bun and QuickJS work too. Checking the usual install folders
    means the server works even when the shell that started it has an old PATH.
    """
    exe = shutil.which(name)
    if exe:
        return exe

    home = os.path.expanduser("~")
    local = os.environ.get("LOCALAPPDATA", "")
    is_windows = os.name == "nt"
    suffix = ".exe" if is_windows else ""

    candidates: list[str] = []
    if name == "deno":
        candidates = [
            os.path.join(local, "VideoDownloader", "bin", f"deno{suffix}"),
            os.path.join(home, ".deno", "bin", f"deno{suffix}"),
            "/usr/local/bin/deno",
            "/opt/homebrew/bin/deno",
        ]
        if local:
            candidates += glob.glob(
                os.path.join(local, "Microsoft", "WinGet", "Packages",
                             "DenoLand.Deno*", f"deno{suffix}")
            )
    elif name == "bun":
        candidates = [
            os.path.join(local, "Microsoft", "WinGet", "Packages",
                         "Oven-sh.Bun*", f"bun{suffix}"),
            os.path.join(home, ".bun", "bin", f"bun{suffix}"),
            "/usr/local/bin/bun",
            "/opt/homebrew/bin/bun",
        ]

    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def _detect_js_runtimes() -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for runtime in ("deno", "node", "bun"):
        path = _find_runtime(runtime)
        if path:
            found[runtime] = {"path": path}
    # Falling back to the default keeps yt-dlp's own PATH lookup in play.
    return found or {"deno": {}}


JS_RUNTIMES = _detect_js_runtimes()

# job_id -> job dict. Downloads run in background threads.
JOBS: dict[str, dict[str, Any]] = {}
# file_id -> absolute path on disk
FILES: dict[str, str] = {}
LOCK = threading.Lock()

app = FastAPI(title="Video Downloader API", version="1.0.0")

# The Expo app (and the Expo web preview) call this from another origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------------- #
# Request models
# --------------------------------------------------------------------------- #

class InfoRequest(BaseModel):
    url: str = Field(..., min_length=1)


class DownloadRequest(BaseModel):
    url: str = Field(..., min_length=1)
    # None == best available, an int == max height, "audio" == audio only.
    quality: int | str | None = None


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def lan_addresses() -> list[str]:
    """Best-effort list of this computer's LAN IPs, for the setup message."""
    ips: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    # The address that would be used to reach the internet is usually the
    # one a phone on the same Wi-Fi can also reach.
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


def clean_error(exc: Exception) -> str:
    msg = str(exc).replace("ERROR: ", "").strip()
    # Drop the noisy "Please report this issue on ..." trailer yt-dlp adds.
    msg = re.split(r"\n\s*\.\.\.?\s*$", msg)[0]
    return msg[:600]


def base_ydl_opts() -> dict[str, Any]:
    opts: dict[str, Any] = {
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "retries": 5,
        "fragment_retries": 5,
        "concurrent_fragment_downloads": 4,
        "overwrites": False,
        "restrictfilenames": False,
        "merge_output_format": "mp4",
        "nocheckcertificate": True,
        "socket_timeout": 30,
        "js_runtimes": JS_RUNTIMES,
    }
    if HAS_FFMPEG:
        opts["ffmpeg_location"] = FFMPEG
    return opts


def format_candidates(quality: int | str | None) -> list[str]:
    """Ordered yt-dlp format selectors; the first available one wins.

    Prefers MP4 so the file plays everywhere, then loosens the selector when
    the exact height is not offered by the site.
    """
    if quality == "audio":
        return ["ba[ext=m4a]/ba/b", "ba/b", "b[ext=mp4]/b", "b"]

    height = quality if isinstance(quality, int) else None

    if height is None:
        if HAS_FFMPEG:
            return [
                "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
                "bv*+ba/b",
                "b",
            ]
        return ["b[ext=mp4]/b", "b"]

    if HAS_FFMPEG:
        return [
            (
                f"bv*[height<={height}][ext=mp4]+ba[ext=m4a]/b[height<={height}][ext=mp4]/"
                f"bv*[height<={height}]+ba/b[height<={height}]/b"
            ),
            f"bv*[height<={height}]+ba/b[height<={height}]/b",
            "bv*+ba/b",
            "b",
        ]
    return [
        f"b[height<={height}][ext=mp4]/b[height<={height}]/b",
        "b[ext=mp4]/b",
        "b",
    ]


def pick_thumbnail(info: dict[str, Any]) -> str | None:
    thumb = info.get("thumbnail")
    if not thumb:
        thumbs = info.get("thumbnails") or []
        for t in reversed(thumbs):
            if t.get("url"):
                thumb = t["url"]
                break
    if not thumb:
        return None
    # iOS's image decoder does not reliably handle WebP, but YouTube serves
    # the same thumbnail as JPEG from the sibling "vi" path.
    if "i.ytimg.com" in thumb and "vi_webp" in thumb:
        thumb = thumb.replace("vi_webp", "vi").replace(".webp", ".jpg")
    return thumb


def available_heights(info: dict[str, Any]) -> list[int]:
    """Sorted, unique video heights the site actually offers."""
    heights: set[int] = set()
    for fmt in info.get("formats") or []:
        height = fmt.get("height")
        if not height:
            continue
        if fmt.get("vcodec") in (None, "none"):
            continue
        heights.add(int(height))
    return sorted(heights, reverse=True)


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #

@app.get("/")
def root() -> dict[str, Any]:
    return {
        "service": "Video Downloader API",
        "yt_dlp": yt_dlp.version.__version__,
        "ffmpeg": bool(HAS_FFMPEG),
        "js_runtimes": sorted(JS_RUNTIMES),
        "lan": [f"http://{ip}:8000" for ip in lan_addresses()],
    }


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "yt_dlp": yt_dlp.version.__version__,
        "ffmpeg": bool(HAS_FFMPEG),
        "js_runtimes": sorted(JS_RUNTIMES),
    }


@app.post("/api/info")
def info(req: InfoRequest) -> JSONResponse:
    url = req.url.strip()
    if not url.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Link must start with http:// or https://")

    opts = base_ydl_opts()
    opts["skip_download"] = True
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            data = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise HTTPException(status_code=422, detail=clean_error(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - report anything unexpected
        raise HTTPException(status_code=500, detail=clean_error(exc)) from exc

    if data is None:
        raise HTTPException(status_code=422, detail="Could not read that link.")

    # Playlists: use the first entry so the app always gets one video.
    if data.get("_type") == "playlist" and data.get("entries"):
        data = data["entries"][0] or data

    return JSONResponse(
        {
            "url": url,
            "title": data.get("title") or "Untitled video",
            "uploader": data.get("uploader") or data.get("channel") or "",
            "duration": data.get("duration"),
            "thumbnail": pick_thumbnail(data),
            "webpage_url": data.get("webpage_url") or url,
            "extractor": data.get("extractor_key") or data.get("extractor") or "",
            "heights": available_heights(data),
            "has_audio": True,
        }
    )


@app.post("/api/download")
def start_download(req: DownloadRequest) -> dict[str, Any]:
    url = req.url.strip()
    if not url.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Link must start with http:// or https://")

    job_id = uuid.uuid4().hex[:12]
    job: dict[str, Any] = {
        "id": job_id,
        "url": url,
        "quality": req.quality,
        "status": "queued",
        "progress": 0.0,
        "downloaded_bytes": 0,
        "total_bytes": 0,
        "speed": None,
        "eta": None,
        "title": None,
        "filename": None,
        "file_id": None,
        "error": None,
        "created_at": time.time(),
        "cancel": False,
    }
    with LOCK:
        JOBS[job_id] = job

    threading.Thread(target=_run_job, args=(job,), daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> dict[str, Any]:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Unknown job")
    return {
        k: v for k, v in job.items() if k not in ("cancel", "created_at")
    }


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict[str, Any]:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Unknown job")
    job["cancel"] = True
    return {"ok": True}


@app.get("/api/files/{file_id}")
def download_file(file_id: str):
    # Job ids are hex; reject anything path-like before touching the disk.
    if not re.fullmatch(r"[0-9a-f]{6,32}", file_id):
        raise HTTPException(status_code=404, detail="File not found or expired")

    path = FILES.get(file_id)
    if not path:
        # File ids are job ids, so a server restart does not orphan the
        # downloads already listed in the phone's history.
        folder = os.path.join(DOWNLOAD_DIR, file_id)
        if os.path.isdir(folder):
            path = _newest_file(folder)
    if not path or not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="File not found or expired")
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=os.path.basename(path),
    )


# --------------------------------------------------------------------------- #
# Download worker
# --------------------------------------------------------------------------- #

def _run_job(job: dict[str, Any]) -> None:
    job_dir = os.path.join(DOWNLOAD_DIR, job["id"])
    os.makedirs(job_dir, exist_ok=True)

    def progress_hook(data: dict[str, Any]) -> None:
        if job["cancel"]:
            raise yt_dlp.utils.DownloadCancelled("Cancelled by user")
        status = data.get("status")
        if status == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            got = data.get("downloaded_bytes") or 0
            job["status"] = "downloading"
            job["downloaded_bytes"] = got
            job["total_bytes"] = total
            job["speed"] = data.get("speed")
            job["eta"] = data.get("eta")
            if total:
                job["progress"] = round(got / total * 100, 1)
            elif data.get("fragment_count"):
                job["progress"] = round(
                    (data.get("fragment_index") or 0) / data["fragment_count"] * 100, 1
                )
        elif status == "finished":
            job["status"] = "processing"
            job["progress"] = 99.0

    def log(msg: str) -> None:
        # Keep the last interesting line so the app can show what is happening.
        if msg and not msg.startswith("[debug]"):
            job["message"] = msg.strip()

    class _Logger:
        """yt-dlp calls these methods directly, so a dict will not work."""

        @staticmethod
        def debug(msg: str) -> None:
            return

        @staticmethod
        def info(msg: str) -> None:
            log(msg)

        @staticmethod
        def warning(msg: str) -> None:
            log(msg)

        @staticmethod
        def error(msg: str) -> None:
            log(msg)

    logger = _Logger()

    outtmpl = os.path.join(job_dir, "%(title).150B [%(id)s].%(ext)s")
    last_error: str | None = None

    for fmt in format_candidates(job["quality"]):
        if job["cancel"]:
            break
        opts = base_ydl_opts()
        opts.update(
            {
                "format": fmt,
                "outtmpl": outtmpl,
                "progress_hooks": [progress_hook],
                "logger": logger,
            }
        )
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                data = ydl.extract_info(job["url"], download=True)
            if data:
                job["title"] = data.get("title")
                downloads = data.get("requested_downloads") or [{}]
                path = downloads[0].get("filepath")
                if not path or not os.path.isfile(path):
                    path = _newest_file(job_dir)
                if path and os.path.isfile(path):
                    file_id = job["id"]
                    FILES[file_id] = path
                    job["file_id"] = file_id
                    job["filename"] = os.path.basename(path)
                    job["status"] = "done"
                    job["progress"] = 100.0
                    job["downloaded_bytes"] = os.path.getsize(path)
                    job["total_bytes"] = job["downloaded_bytes"]
                    return
                last_error = "The download finished but no file was produced."
        except yt_dlp.utils.DownloadCancelled:
            job["status"] = "cancelled"
            job["progress"] = 0.0
            return
        except yt_dlp.utils.DownloadError as exc:
            last_error = clean_error(exc)
            # "Requested format is not available" -> try the next selector.
            if "Requested format is not available" in last_error:
                continue
            break
        except Exception as exc:  # noqa: BLE001
            last_error = f"{type(exc).__name__}: {exc}"
            break

    if job["cancel"]:
        job["status"] = "cancelled"
        job["progress"] = 0.0
        return
    job["status"] = "error"
    job["error"] = last_error or "No downloadable format was found for this link."
    job["progress"] = 0.0


def _newest_file(folder: str) -> str | None:
    best: tuple[float, str] | None = None
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if os.path.isfile(path) and not name.endswith((".part", ".ytdl", ".tmp")):
            mtime = os.path.getmtime(path)
            if best is None or mtime > best[0]:
                best = (mtime, path)
    return best[1] if best else None


@app.on_event("startup")
def _startup() -> None:
    print()
    print("Video Downloader backend is running.")
    print(f"  yt-dlp : {yt_dlp.version.__version__}")
    print(f"  ffmpeg : {'found' if HAS_FFMPEG else 'NOT FOUND (merging disabled)'}")
    print(f"  js     : {', '.join(sorted(JS_RUNTIMES)) or 'none'}")
    if lan_addresses():
        print("  Phone : use one of these in the app's server settings:")
        for ip in lan_addresses():
            print(f"          http://{ip}:8000")
    print()
