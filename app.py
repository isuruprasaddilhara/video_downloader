"""
Video Downloader - paste a link, pick a folder, download.

Built on yt-dlp, so it also works with many other sites yt-dlp supports.
Packaged with:
  py -m PyInstaller --noconfirm --onefile --windowed --name VideoDownloader
      --icon icon.ico --add-data "icon.ico;." --add-data "icon.png;."
      --collect-all yt_dlp app.py
(The icon assets are drawn by make_icon.py; re-run it to change the design.)
"""

import glob
import json
import os
import platform
import queue
import shutil
import subprocess
import sys
import threading
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import yt_dlp

QUALITIES = {
    "Best available": None,
    "1080p": 1080,
    "720p": 720,
    "480p": 480,
    "360p": 360,
}

BROWSERS = ["None", "chrome", "edge", "firefox", "brave", "opera", "vivaldi"]

BG = "#1e1e2e"
FG = "#cdd6f4"
MUTED = "#6c7086"
ACCENT = "#89b4fa"
DANGER = "#f38ba8"
OK = "#a6e3a1"

# Install paths must not overlap: the startup job and the setup window can
# both try to fetch Deno, and they share one zip file on disk.
INSTALL_LOCK = threading.Lock()

DENO_ZIP_URLS = {
    "x86_64": "https://github.com/denoland/deno/releases/latest/download/"
              "deno-x86_64-pc-windows-msvc.zip",
    "aarch64": "https://github.com/denoland/deno/releases/latest/download/"
               "deno-aarch64-pc-windows-msvc.zip",
}


def human_bytes(num):
    if not num:
        return "--"
    num = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.1f} {unit}"
        num /= 1024


def human_speed(num):
    return "--" if not num else f"{human_bytes(num)}/s"


def human_eta(seconds):
    if seconds is None:
        return "--:--"
    seconds = int(seconds)
    return f"{seconds // 60:d}:{seconds % 60:02d}"


def config_path() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "VideoDownloader", "settings.json")


def asset_path(name: str) -> str:
    """Locate a bundled file, both from source and inside the onefile exe."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


_ICON_IMAGE = None  # keep a reference: a collected PhotoImage takes the icon with it


def apply_window_icon(root: tk.Misc) -> None:
    """Swap Tk's default feather for the app icon (title bar and taskbar)."""
    global _ICON_IMAGE

    if os.name == "nt":
        try:
            ico = asset_path("icon.ico")
            if os.path.isfile(ico):
                # `default` also applies to toplevels created later (the Deno dialog).
                root.iconbitmap(default=ico)
                return
        except tk.TclError:
            pass

    try:
        png = asset_path("icon.png")
        if os.path.isfile(png):
            _ICON_IMAGE = tk.PhotoImage(file=png)
            root.iconphoto(True, _ICON_IMAGE)
    except tk.TclError:
        pass


def use_own_taskbar_group(app_id: str = "VideoDownloader") -> None:
    """Keep Windows from grouping the source-run app under python.exe."""
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except (AttributeError, OSError):
        pass


def load_settings() -> dict:
    try:
        with open(config_path(), encoding="utf-8") as fh:
            data = json.load(fh)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(data: dict) -> None:
    try:
        path = config_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    except OSError:
        pass


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


def _winget_paths(pattern: str) -> list[str]:
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet")
    return glob.glob(os.path.join(base, pattern))


def _add_to_path(folder: str) -> None:
    parts = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    if folder and os.path.isdir(folder) and folder not in parts:
        os.environ["PATH"] = folder + os.pathsep + os.environ.get("PATH", "")


def bootstrap_tools() -> dict:
    """Make ffmpeg/deno reachable even when PATH has not been refreshed."""
    found = {}

    # ffmpeg: PATH, then winget package folders, then common manual locations.
    if shutil.which("ffmpeg"):
        found["ffmpeg"] = os.path.dirname(shutil.which("ffmpeg"))
    else:
        candidates = []
        candidates += _winget_paths(
            os.path.join("Packages", "Gyan.FFmpeg*", "ffmpeg-*", "bin")
        )
        candidates += _winget_paths(os.path.join("Packages", "*", "*ffmpeg*", "bin"))
        candidates += [
            r"C:\ffmpeg\bin",
            os.path.join(os.environ.get("ProgramFiles", ""), "ffmpeg", "bin"),
        ]
        for folder in candidates:
            if os.path.isfile(os.path.join(folder, "ffmpeg.exe")):
                _add_to_path(folder)
                found["ffmpeg"] = folder
                break

    # deno: yt-dlp needs a JS runtime for YouTube, enabled from PATH.
    deno = find_deno()
    if deno:
        found["deno"] = deno

    return found


def find_deno() -> str | None:
    """Locate Deno: app-managed copy, PATH, winget packages, then ~/.deno."""
    managed = managed_tools_dir()
    managed_exe = os.path.join(managed, "deno.exe")
    if os.path.isfile(managed_exe):
        _add_to_path(managed)
        return managed_exe

    which = shutil.which("deno")
    if which:
        return which

    for exe in _winget_paths(os.path.join("Packages", "DenoLand.Deno*", "deno.exe")) + [
        os.path.join(os.environ.get("USERPROFILE", ""), ".deno", "bin", "deno.exe"),
    ]:
        if os.path.isfile(exe):
            _add_to_path(os.path.dirname(exe))
            return exe
    return None


def winget_exe() -> str | None:
    """Find winget even when the WindowsApps shim is not on PATH yet."""
    found = shutil.which("winget")
    if found:
        return found
    candidate = os.path.join(
        os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WindowsApps", "winget.exe"
    )
    return candidate if os.path.isfile(candidate) else None


def managed_tools_dir() -> str:
    """Folder this app owns for tools it installs itself (no admin needed)."""
    base = (
        os.environ.get("LOCALAPPDATA")
        or os.environ.get("APPDATA")
        or os.path.expanduser("~")
    )
    return os.path.join(base, "VideoDownloader", "bin")


def deno_download_url() -> str | None:
    """Pick the official Deno build that matches this CPU."""
    machine = platform.machine().upper()
    if machine in ("AMD64", "X86_64"):
        return DENO_ZIP_URLS["x86_64"]
    if machine in ("ARM64", "AARCH64"):
        return DENO_ZIP_URLS["aarch64"]
    return None


def install_deno(log) -> tuple[str, str] | None:
    """Download Deno from GitHub and unpack it into the app's own folder.

    Returns (deno.exe path, version line) on success, or None. Never raises:
    anything that goes wrong is reported through ``log`` and the caller falls
    back to the manual-install hint.
    """
    import urllib.request
    import zipfile

    url = deno_download_url()
    if not url:
        log("note: could not detect this CPU type - install Deno manually from https://deno.land")
        return None

    dest = managed_tools_dir()
    try:
        os.makedirs(dest, exist_ok=True)
    except OSError as exc:
        log(f"note: can't create {dest} ({exc}) - install Deno with: winget install DenoLand.Deno")
        return None

    archive = os.path.join(dest, "deno-download.zip")
    log(f"deno: downloading {url.rsplit('/', 1)[-1]} ...")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "VideoDownloader"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(archive, "wb") as fh:
            size = int(resp.headers.get("Content-Length") or 0)
            got = 0
            reported = 0
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                got += len(chunk)
                if got - reported >= 8 * 1024 * 1024:
                    reported = got
                    if size:
                        log(f"deno: {human_bytes(got)} / {human_bytes(size)}")
                    else:
                        log(f"deno: {human_bytes(got)} downloaded")
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(dest)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        log(f"note: automatic Deno install failed ({exc}) - install it with: winget install DenoLand.Deno")
        return None
    finally:
        try:
            os.remove(archive)
        except OSError:
            pass

    exe = os.path.join(dest, "deno.exe")
    if not os.path.isfile(exe):
        log("note: the Deno download did not contain deno.exe - install it with: winget install DenoLand.Deno")
        return None

    try:
        out = subprocess.run(
            [exe, "--version"], capture_output=True, text=True, timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        lines = [ln.strip() for ln in (out.stdout or "").splitlines() if ln.strip()]
        version = lines[0] if lines else "deno (unknown version)"
    except (OSError, subprocess.SubprocessError) as exc:
        log(f"note: Deno downloaded but could not run ({exc}) - install it with: winget install DenoLand.Deno")
        return None

    _add_to_path(dest)
    return exe, version


def build_format_candidates(quality_label: str) -> list[str]:
    """Ordered format selectors; the first that exists on the site wins.

    Prefers MP4 so the result plays everywhere, and falls back to looser
    selectors when the requested height is not offered (common on YouTube
    shorts, live streams and older uploads).
    """
    height = QUALITIES.get(quality_label)
    ffmpeg = has_ffmpeg()

    if height is None:
        if ffmpeg:
            return [
                "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
                "bv*+ba/b",
                "b",
            ]
        return ["b[ext=mp4]/b", "b"]

    if ffmpeg:
        return [
            f"bv*[height<={height}][ext=mp4]+ba[ext=m4a]/b[height<={height}][ext=mp4]/"
            f"bv*[height<={height}]+ba/b[height<={height}]/b",
            f"bv*[height<={height}]+ba/b[height<={height}]/b",
            "bv*+ba/b",
            "b",
        ]
    return [
        f"b[height<={height}][ext=mp4]/b[height<={height}]/b",
        "b[ext=mp4]/b",
        "b",
    ]


def seekfix_cpu_args() -> list[str]:
    """CPU (libx264) args for the seek-fix re-encode."""
    return [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-x264-params", "scenecut=0",
    ]


def seekfix_hw_args(ffmpeg: str) -> list[str] | None:
    """Detect an H.264 hardware encoder and return args for it, or None."""
    try:
        probe = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True, text=True, timeout=15,
        )
        encoders = probe.stdout if probe.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return None
    if "h264_nvenc" in encoders:
        return [
            "-c:v", "h264_nvenc", "-preset", "p4", "-tune", "hq",
            "-cq", "22", "-b:v", "0", "-forced-idr", "1",
            "-no-scenecut", "1",
        ]
    if "h264_qsv" in encoders:
        return [
            "-c:v", "h264_qsv", "-global_quality", "22", "-b:v", "0",
        ]
    if "h264_amf" in encoders:
        return ["-c:v", "h264_amf", "-cq", "22", "-b:v", "0"]
    if "h264_d3d12va" in encoders:
        return [
            "-c:v", "h264_d3d12va", "-global_quality", "22", "-b:v", "0",
        ]
    return None


def seekfix_video_args(ffmpeg: str | None) -> list[str]:
    """Fast video args for the seek-fix: hardware encoder if available."""
    if ffmpeg:
        args = seekfix_hw_args(ffmpeg)
        if args:
            return args
    return seekfix_cpu_args()


class QueueLogger:
    """Routes yt-dlp's log lines into the GUI queue."""

    def __init__(self, q: queue.Queue, on_warning=None):
        self.q = q
        self.on_warning = on_warning

    def debug(self, msg: str) -> None:
        if msg.startswith("[debug] "):
            return
        self.q.put(("log", msg))

    def info(self, msg: str) -> None:
        self.q.put(("log", msg))

    def warning(self, msg: str) -> None:
        if self.on_warning:
            self.on_warning(msg)
        self.q.put(("log", f"warning: {msg}"))

    def error(self, msg: str) -> None:
        self.q.put(("log", f"error: {msg}"))


class DenoSetupDialog(tk.Toplevel):
    """Everything left to try when the automatic Deno install fails.

    The window starts the automation itself: winget first, then a fresh
    download of the official zip. If both fail, the manual steps are listed
    here and "Check again" picks up a manual install straight away.
    """

    def __init__(self, app: "DownloaderApp", reason: str = "") -> None:
        super().__init__(app.root)
        self.app = app
        self.q: queue.Queue = queue.Queue()
        self.busy = False
        self._alive = True

        self.title("Deno setup - Video Downloader")
        self.configure(bg=BG)
        self.geometry("680x660")
        self.minsize(620, 580)
        self.transient(app.root)

        pad = {"padx": 16}

        self._label(
            self, "Deno is required for YouTube videos", 15, "bold", FG
        ).pack(anchor="w", pady=(16, 2), **pad)
        self._label(
            self,
            "The one-time automatic install did not finish. Everything below happens "
            "inside this window - start with the automatic fix.",
            9, None, MUTED, wraplength=620,
        ).pack(anchor="w", pady=(0, 6), **pad)
        if reason:
            self._label(self, f"Last error: {reason}", 9, None, DANGER,
                        wraplength=620).pack(anchor="w", **pad)

        btns = tk.Frame(self, bg=BG)
        btns.pack(fill="x", pady=(12, 2), **pad)
        self.auto_btn = self._button(
            btns, "Fix it automatically", self.auto_install, ACCENT, "#11111b", bold=True
        )
        self.auto_btn.pack(side="left", ipady=5)
        self.check_btn = self._button(btns, "Check again", self.check_again)
        self.check_btn.pack(side="left", padx=(8, 0), ipady=5)
        self._button(btns, "Close", self.destroy, width=8).pack(side="right", ipady=5)

        self.status = tk.StringVar(value="Starting the automatic fix...")
        tk.Label(self, textvariable=self.status, font=("Segoe UI", 9), bg=BG,
                 fg=MUTED, anchor="w").pack(fill="x", pady=(6, 4), **pad)

        self.out = ScrolledText(
            self, height=9, font=("Consolas", 9), bg="#181825", fg="#bac2de",
            insertbackground=FG, relief="flat", wrap="word", state="disabled",
        )
        self.out.pack(fill="both", expand=True, **pad)

        manual = tk.LabelFrame(
            self, text=" Manual options - only needed if the automatic fix fails ",
            font=("Segoe UI", 9, "bold"), bg=BG, fg=FG, bd=0, relief="flat",
            highlightthickness=1, highlightbackground="#45475a",
        )
        manual.pack(fill="x", pady=(12, 16), **pad)

        row = tk.Frame(manual, bg=BG)
        row.pack(fill="x", padx=12, pady=(10, 4))
        self._label(row, "1.  Run this in a terminal:  winget install DenoLand.Deno", 9,
                    None, FG).pack(side="left")
        self._button(
            row, "Copy", lambda: self._copy("winget install DenoLand.Deno", "Command")
        ).pack(side="left", padx=(8, 0))

        self._label(
            manual,
            "2.  Or download the zip from https://deno.land, extract deno.exe from it, "
            f"and put it here:  {managed_tools_dir()}",
            9, None, FG, wraplength=600,
        ).pack(anchor="w", padx=12, pady=(6, 4))

        row2 = tk.Frame(manual, bg=BG)
        row2.pack(fill="x", padx=12, pady=(0, 4))
        self._button(row2, "Open deno.land",
                     lambda: self._open_url("https://deno.land")).pack(side="left")
        self._button(row2, "Download zip", self._download_zip).pack(
            side="left", padx=(6, 0))
        self._button(row2, "Open folder", self._open_folder).pack(
            side="left", padx=(6, 0))
        self._button(row2, "Copy folder path",
                     lambda: self._copy(managed_tools_dir(), "Folder path")).pack(
            side="left", padx=(6, 0))

        self._label(
            manual, '3.  Then press "Check again" - no restart is needed.',
            9, None, MUTED,
        ).pack(anchor="w", padx=12, pady=(2, 10))

        self.after(150, self.auto_install)
        self.after(120, self._poll)

    # ------------------------------------------------------------- widgets
    @staticmethod
    def _label(parent, text, size=9, weight=None, color=FG, wraplength=0):
        font = ("Segoe UI", size, weight) if weight else ("Segoe UI", size)
        return tk.Label(
            parent, text=text, font=font, bg=BG, fg=color, anchor="w",
            justify="left", wraplength=wraplength,
        )

    @staticmethod
    def _button(parent, text, command, bg="#45475a", fg=FG, width=None, bold=False):
        btn = tk.Button(
            parent, text=text, command=command,
            font=("Segoe UI", 9, "bold" if bold else "normal"), bg=bg, fg=fg,
            activebackground="#585b70", activeforeground=fg, relief="flat",
            cursor="hand2",
        )
        if width:
            btn.config(width=width)
        return btn

    # ------------------------------------------------------------ plumbing
    def note(self, text: str) -> None:
        self._log(text)

    def _log(self, text: str) -> None:
        self.out.config(state="normal")
        self.out.insert("end", text.rstrip() + "\n")
        self.out.see("end")
        self.out.config(state="disabled")

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        self.auto_btn.config(state=state)
        self.check_btn.config(state=state)

    def _poll(self) -> None:
        if not self._alive:
            return
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self._log(payload)
                elif kind == "status":
                    self.status.set(payload)
                elif kind == "done":
                    self._installed(payload)
                elif kind == "fail":
                    self._failed(payload)
        except queue.Empty:
            pass
        try:
            self.after(120, self._poll)
        except tk.TclError:
            pass

    def destroy(self) -> None:
        self._alive = False
        if self.app.deno_dialog is self:
            self.app.deno_dialog = None
        super().destroy()

    # ---------------------------------------------------------- automation
    def auto_install(self) -> None:
        if self.busy:
            return
        self._set_busy(True)
        self.status.set("Installing Deno automatically (winget, then direct download)...")
        threading.Thread(target=self._auto_job, daemon=True).start()

    def _auto_job(self) -> None:
        q = self.q

        exe = winget_exe()
        if exe:
            q.put(("log", "trying winget: winget install DenoLand.Deno"))
            if not self._winget_install(exe):
                q.put(("log", "winget did not work - falling back to the direct download"))
        else:
            q.put(("log", "winget is not available here - using the direct download instead"))

        path = find_deno()
        version = ""
        if not path:
            q.put(("log", "downloading the official Deno zip again ..."))
            with INSTALL_LOCK:
                result = install_deno(lambda msg: q.put(("log", msg)))
            if result:
                path, version = result
            else:
                path = find_deno()

        if path:
            q.put(("done", {"exe": path, "version": version or self._version_of(path)}))
        else:
            q.put(("fail", "Neither winget nor the direct download worked."))

    def _winget_install(self, exe: str) -> bool:
        q = self.q
        cmd = [
            exe, "install", "--id", "DenoLand.Deno", "-e", "--source", "winget",
            "--accept-package-agreements", "--accept-source-agreements",
            "--disable-interactivity", "--silent",
        ]
        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError as exc:
            q.put(("log", f"winget could not start: {exc}"))
            return False
        try:
            for line in proc.stdout:
                line = line.strip()
                if line:
                    q.put(("log", f"winget: {line}"))
            proc.wait(timeout=900)
        except subprocess.TimeoutExpired:
            proc.kill()
            q.put(("log", "winget timed out after 15 minutes"))
            return False
        except OSError as exc:
            q.put(("log", f"winget stopped: {exc}"))
            return False
        if proc.returncode != 0:
            q.put(("log", f"winget exited with code {proc.returncode}"))
        return proc.returncode == 0

    @staticmethod
    def _version_of(exe: str) -> str:
        try:
            out = subprocess.run(
                [exe, "--version"], capture_output=True, text=True, timeout=60,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            lines = [ln.strip() for ln in (out.stdout or "").splitlines() if ln.strip()]
            return lines[0] if lines else "deno (version unknown)"
        except (OSError, subprocess.SubprocessError):
            return "deno (version unknown)"

    # ------------------------------------------------------------- results
    def _installed(self, payload: dict) -> None:
        self._set_busy(False)
        self.app.deno_ready(payload["exe"], payload.get("version") or "deno")
        self.status.set("Deno is ready - YouTube downloads will work now.")
        self.auto_btn.config(state="disabled", text="Installed")
        self._log("deno: ready - you can close this window.")

    def _failed(self, msg: str) -> None:
        self._set_busy(False)
        self.status.set("Automatic fix failed - use one of the manual options below.")
        self._log(msg)
        self._log(
            "hint: the manual route always works - press 'Copy folder path', put deno.exe "
            "in that folder, then press 'Check again'."
        )

    def check_again(self) -> None:
        if self.busy:
            return
        exe = find_deno()
        if exe:
            self._installed({"exe": exe, "version": self._version_of(exe)})
        else:
            self.status.set("Deno is still not found - try the automatic fix or step 1/2.")
            self._log("check: deno is still not installed.")

    # ------------------------------------------------------------ utilities
    def _copy(self, text: str, what: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status.set(f"{what} copied to the clipboard.")

    def _open_url(self, url: str) -> None:
        self._log(f"link: {url}")
        try:
            webbrowser.open(url)
        except OSError as exc:
            self.status.set(f"Could not open the browser ({exc}) - use the link above.")

    def _download_zip(self) -> None:
        url = deno_download_url()
        if not url:
            self.status.set("Unknown CPU type - download from https://deno.land instead.")
            return
        self._open_url(url)
        self._log(f"after downloading: extract deno.exe into {managed_tools_dir()}")

    def _open_folder(self) -> None:
        folder = managed_tools_dir()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as exc:
            self.status.set(f"Could not create {folder}: {exc}")
            return
        try:
            os.startfile(folder)
        except OSError as exc:
            self.status.set(f"Could not open the folder: {exc}")


class DownloaderApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("Video Downloader")
        root.geometry("680x560")
        root.minsize(600, 520)
        root.configure(bg=BG)
        apply_window_icon(root)

        self.queue: queue.Queue = queue.Queue()
        self.cancel_flag = threading.Event()
        self.worker: threading.Thread | None = None
        self.settings = load_settings()
        self.last_dir = self.settings.get("dir") or os.path.join(
            os.path.expanduser("~"), "Downloads"
        )
        self.tools = bootstrap_tools()

        self.url_var = tk.StringVar()
        self.dir_var = tk.StringVar(value=self.last_dir)
        self.quality_var = tk.StringVar(value=self.settings.get("quality", "Best available"))
        self.browser_var = tk.StringVar(value=self.settings.get("browser", "None"))
        self.seekfix_var = tk.BooleanVar(value=bool(self.settings.get("seekfix", True)))
        self.status_var = tk.StringVar(value="Paste a link to get started.")
        self.current_proc = None
        self.js_warning_seen = False
        self.deno_hint = False
        self.deno_dialog = None

        self._build_ui()
        self.root.after(100, self._poll_queue)
        if "deno" not in self.tools:
            self._start_deno_install()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        pad = {"padx": 16}

        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", pady=(16, 4), **pad)
        tk.Label(
            header,
            text="Video Downloader",
            font=("Segoe UI", 17, "bold"),
            bg=BG,
            fg=FG,
        ).pack(anchor="w")
        tk.Label(
            header,
            text="Paste a video link, choose where to save it, then hit Download.",
            font=("Segoe UI", 9),
            bg=BG,
            fg=MUTED,
        ).pack(anchor="w")

        # URL row
        tk.Label(self.root, text="Video link", font=("Segoe UI", 10, "bold"),
                 bg=BG, fg=FG).pack(anchor="w", pady=(14, 4), **pad)
        url_row = tk.Frame(self.root, bg=BG)
        url_row.pack(fill="x", **pad)
        self.url_entry = tk.Entry(
            url_row, textvariable=self.url_var, font=("Segoe UI", 10),
            bg="#313244", fg=FG, insertbackground=FG, relief="flat",
        )
        self.url_entry.pack(side="left", fill="x", expand=True, ipady=6)
        tk.Button(
            url_row, text="Paste", command=self.paste_link, font=("Segoe UI", 9),
            bg="#45475a", fg=FG, activebackground="#585b70", relief="flat",
            cursor="hand2", width=8,
        ).pack(side="left", padx=(8, 0), ipady=4)

        # Folder row
        tk.Label(self.root, text="Save to", font=("Segoe UI", 10, "bold"),
                 bg=BG, fg=FG).pack(anchor="w", pady=(12, 4), **pad)
        dir_row = tk.Frame(self.root, bg=BG)
        dir_row.pack(fill="x", **pad)
        self.dir_entry = tk.Entry(
            dir_row, textvariable=self.dir_var, font=("Segoe UI", 10),
            bg="#313244", fg=FG, insertbackground=FG, relief="flat",
            state="readonly", readonlybackground="#313244",
        )
        self.dir_entry.pack(side="left", fill="x", expand=True, ipady=6)
        tk.Button(
            dir_row, text="Browse", command=self.choose_folder, font=("Segoe UI", 9),
            bg="#45475a", fg=FG, activebackground="#585b70", relief="flat",
            cursor="hand2", width=8,
        ).pack(side="left", padx=(8, 0), ipady=4)
        tk.Button(
            dir_row, text="Open", command=self.open_folder, font=("Segoe UI", 9),
            bg="#45475a", fg=FG, activebackground="#585b70", relief="flat",
            cursor="hand2", width=6,
        ).pack(side="left", padx=(6, 0), ipady=4)

        # Options row
        opts = tk.Frame(self.root, bg=BG)
        opts.pack(fill="x", pady=(12, 0), **pad)

        tk.Label(opts, text="Quality", font=("Segoe UI", 10, "bold"),
                 bg=BG, fg=FG).pack(side="left")
        quality = ttk.Combobox(
            opts, textvariable=self.quality_var, values=list(QUALITIES),
            state="readonly", width=16, font=("Segoe UI", 9),
        )
        quality.pack(side="left", padx=(8, 24), ipady=2)

        tk.Label(opts, text="Cookies from", font=("Segoe UI", 10, "bold"),
                 bg=BG, fg=FG).pack(side="left")
        ttk.Combobox(
            opts, textvariable=self.browser_var, values=BROWSERS,
            state="readonly", width=10, font=("Segoe UI", 9),
        ).pack(side="left", padx=(8, 0), ipady=2)

        # Seek-fix checkbox sits on its own row so the options stay readable.
        fix_row = tk.Frame(self.root, bg=BG)
        fix_row.pack(fill="x", pady=(10, 0), **pad)
        self.seekfix_box = tk.Checkbutton(
            fix_row, text="Smooth seeking  (re-encode in place: removes the blur when skipping)",
            variable=self.seekfix_var, font=("Segoe UI", 9), bg=BG, fg=FG,
            activebackground=BG, activeforeground=FG, selectcolor="#313244",
            anchor="w", cursor="hand2",
        )
        self.seekfix_box.pack(side="left")
        if "ffmpeg" not in self.tools:
            self.seekfix_box.config(state="disabled", fg=MUTED)

        for var in (self.seekfix_var, self.quality_var, self.browser_var, self.dir_var):
            var.trace_add("write", lambda *_: self._save_settings())

        # Buttons
        btns = tk.Frame(self.root, bg=BG)
        btns.pack(fill="x", pady=(16, 8), **pad)
        self.download_btn = tk.Button(
            btns, text="Download", command=self.start_download,
            font=("Segoe UI", 11, "bold"), bg=ACCENT, fg="#11111b",
            activebackground="#b4befe", relief="flat", cursor="hand2", width=14,
        )
        self.download_btn.pack(side="left", ipady=5)
        self.cancel_btn = tk.Button(
            btns, text="Cancel", command=self.cancel_download,
            font=("Segoe UI", 11), bg="#45475a", fg=FG,
            activebackground="#585b70", relief="flat", cursor="hand2",
            width=10, state="disabled",
        )
        self.cancel_btn.pack(side="left", padx=(8, 0), ipady=5)
        self.fix_btn = tk.Button(
            btns, text="Fix a file...", command=self.start_seekfix_file,
            font=("Segoe UI", 10), bg="#45475a", fg=FG,
            activebackground="#585b70", relief="flat", cursor="hand2", width=12,
        )
        self.fix_btn.pack(side="left", padx=(8, 0), ipady=5)
        if "ffmpeg" not in self.tools:
            self.fix_btn.config(state="disabled")

        # Progress
        prog = tk.Frame(self.root, bg=BG)
        prog.pack(fill="x", **pad)
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "TProgressbar", troughcolor="#313244", background=ACCENT,
            borderwidth=0, thickness=14,
        )
        self.progress = ttk.Progressbar(
            prog, style="TProgressbar", maximum=100, mode="determinate",
        )
        self.progress.pack(fill="x")
        tk.Label(
            prog, textvariable=self.status_var, font=("Segoe UI", 9),
            bg=BG, fg=MUTED, anchor="w",
        ).pack(fill="x", pady=(4, 0))

        # Log
        self.log = ScrolledText(
            self.root, height=9, font=("Consolas", 9), bg="#181825", fg="#bac2de",
            insertbackground=FG, relief="flat", wrap="word", state="disabled",
        )
        self.log.pack(fill="both", expand=True, pady=(8, 16), **pad)

        self.url_entry.bind("<Return>", lambda _e: self.start_download())

        if "ffmpeg" in self.tools:
            self._log("ffmpeg: found - high quality (1080p+) downloads enabled.")
        else:
            self._log("note: ffmpeg not found - only single-file formats are used (usually 720p max).")

        if "deno" in self.tools:
            self._log("deno: found - YouTube extraction fully supported.")
        else:
            self._log(
                "note: deno not found - downloading it automatically (one time only)."
            )

        self._log(f"yt-dlp {yt_dlp.version.__version__}")

    # ------------------------------------------------------------- actions
    def paste_link(self) -> None:
        try:
            text = self.root.clipboard_get().strip()
        except tk.TclError:
            return
        if text:
            self.url_var.set(text)
            self.url_entry.icursor("end")

    def choose_folder(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.dir_var.get() or self.last_dir)
        if chosen:
            self.dir_var.set(os.path.normpath(chosen))
            self.last_dir = self.dir_var.get()

    def open_folder(self) -> None:
        path = self.dir_var.get()
        if os.path.isdir(path):
            os.startfile(path)
        else:
            messagebox.showinfo("Folder not found", "That folder does not exist yet.")

    def cancel_download(self) -> None:
        self.cancel_flag.set()
        proc = self.current_proc
        if proc and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        self.status_var.set("Cancelling...")

    # ------------------------------------------------------ seek optimisation
    def _ffmpeg_tools(self):
        folder = self.tools.get("ffmpeg")
        if folder:
            ff = os.path.join(folder, "ffmpeg.exe")
            fp = os.path.join(folder, "ffprobe.exe")
            if os.path.isfile(ff):
                return ff, (fp if os.path.isfile(fp) else None)
        return shutil.which("ffmpeg"), shutil.which("ffprobe")

    @staticmethod
    def _duration_of(path: str, ffprobe) -> float | None:
        if not ffprobe:
            return None
        try:
            out = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", path],
                capture_output=True, text=True, timeout=30,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return float(out.stdout.strip())
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    def _seekfix(self, src: str, replace: bool = False) -> str | None:
        """Re-encode with dense, properly funded keyframes so seeking is sharp.

        Sites encode with ~11s GOPs at a low bitrate, so the keyframe your player
        jumps to after a seek is heavily compressed and looks soft for a moment.
        Keyframes every 2s (fast H.264 encoder when available, otherwise a fast
        libx264 preset) removes that.

        replace=True swaps the result over the original file (used after a
        download); otherwise a separate "... (seekfix).mp4" copy is created.
        """
        q = self.queue
        ffmpeg, ffprobe = self._ffmpeg_tools()
        if not ffmpeg:
            q.put(("error", "ffmpeg was not found, so files can't be optimised."))
            return None

        stem, ext = os.path.splitext(src)
        if replace:
            dst = src
            ext = ext or ".mp4"
            target = f"{stem}.seekfix.tmp{ext}"
            n = 2
            while os.path.exists(target):
                target = f"{stem}.seekfix{n}.tmp{ext}"
                n += 1
        else:
            dst = f"{stem} (seekfix).mp4"
            n = 2
            while os.path.exists(dst):
                dst = f"{stem} (seekfix {n}).mp4"
                n += 1
            target = dst

        duration = self._duration_of(src, ffprobe)

        def make_base(video_args):
            base = [
                ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", src,
                "-map", "0:v:0", "-map", "0:a?",
            ] + list(video_args) + [
                "-force_key_frames", "expr:gte(t,n_forced*2)",
                "-pix_fmt", "yuv420p",
            ]
            if target.lower().endswith((".mp4", ".m4v", ".mov")):
                base += ["-movflags", "+faststart"]
            base += ["-progress", "pipe:1", "-nostats"]
            return base

        vargs = seekfix_video_args(ffmpeg)
        base = make_base(vargs)

        def attempt(audio_args):
            proc = subprocess.Popen(
                base + audio_args + [target],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, bufsize=1,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            self.current_proc = proc
            try:
                for line in proc.stdout:
                    if self.cancel_flag.is_set():
                        proc.kill()
                        break
                    line = line.strip()
                    if line.startswith("out_time_us=") and duration:
                        try:
                            secs = int(line.split("=", 1)[1]) / 1_000_000
                        except ValueError:
                            continue
                        pct = max(0.0, min(99.9, secs / duration * 100))
                        q.put(("progress", pct))
                        q.put(("status", f"Optimizing for smooth seeking... {pct:4.1f}%"))
                proc.wait()
            finally:
                self.current_proc = None
            return proc.returncode

        rc = attempt(["-c:a", "copy"])
        if rc != 0 and not self.cancel_flag.is_set():
            if not os.path.exists(target):
                q.put(("log", "fast H.264 encoder failed - falling back to CPU libx264"))
                base = make_base(seekfix_cpu_args())
                rc = attempt(["-c:a", "copy"])
            if rc != 0 and not self.cancel_flag.is_set():
                q.put(("log", "audio copy failed - re-encoding audio instead"))
                rc = attempt(["-c:a", "aac", "-b:a", "192k"])

        ok = (
            not self.cancel_flag.is_set()
            and rc == 0
            and os.path.exists(target)
            and os.path.getsize(target) > 0
        )
        if not ok:
            try:
                os.remove(target)
            except OSError:
                pass
            return None

        if replace:
            try:
                os.replace(target, dst)
            except OSError as exc:
                q.put(("log", f"could not replace the original file: {exc}"))
                try:
                    os.remove(target)
                except OSError:
                    pass
                return None
        return dst

    def start_seekfix_file(self) -> None:
        if self.worker and self.worker.is_alive():
            return
        path = filedialog.askopenfilename(
            title="Choose a video to fix",
            initialdir=self.dir_var.get() or self.last_dir,
            filetypes=[("Video files", "*.mp4 *.mkv *.webm *.mov *.avi *.ts"),
                       ("All files", "*.*")],
        )
        if not path:
            return

        self.cancel_flag.clear()
        self._clear_log()
        self._log(f"fixing: {path}")
        self.progress.config(mode="determinate")
        self.progress["value"] = 0
        self.status_var.set("Analyzing video...")
        self._set_busy(True)
        self.worker = threading.Thread(
            target=self._seekfix_job, args=(path,), daemon=True
        )
        self.worker.start()

    def _seekfix_job(self, path: str) -> None:
        out = self._seekfix(path)
        if out:
            self.queue.put(("progress", 100))
            self.queue.put(("done", out))
        elif self.cancel_flag.is_set():
            self.queue.put(("cancelled", "Cancelled."))
        else:
            self.queue.put(("error", "Couldn't optimise that file."))

    def _set_busy(self, busy: bool) -> None:
        can_fix = "ffmpeg" in self.tools
        self.download_btn.config(state="disabled" if busy else "normal")
        self.fix_btn.config(state="normal" if (not busy and can_fix) else "disabled")
        self.cancel_btn.config(state="normal" if busy else "disabled")

    def _save_settings(self) -> None:
        save_settings({
            "seekfix": bool(self.seekfix_var.get()),
            "quality": self.quality_var.get(),
            "browser": self.browser_var.get(),
            "dir": self.dir_var.get(),
        })

    # --------------------------------------------------- auto-install deno
    def _start_deno_install(self) -> None:
        threading.Thread(target=self._deno_install_job, daemon=True).start()

    def _deno_install_job(self) -> None:
        notes: list[str] = []

        def log(msg: str) -> None:
            notes.append(msg)
            self.queue.put(("log", msg))

        with INSTALL_LOCK:
            result = install_deno(log)
        if result:
            self.tools["deno"] = result[0]
            self.queue.put((
                "log",
                f"deno: installed ({result[1]}) - YouTube extraction fully supported.",
            ))
            self.queue.put(("log", "deno: no restart needed - this session will use it."))
        else:
            reason = notes[-1] if notes else "the automatic install did not finish"
            self.queue.put((
                "log",
                "deno: automatic install did not work - opening the setup window...",
            ))
            self.queue.put(("deno_missing", reason))

    def _show_deno_dialog(self, reason: str = "") -> None:
        dialog = self.deno_dialog
        if dialog is not None:
            try:
                if dialog.winfo_exists():
                    dialog.deiconify()
                    dialog.lift()
                    dialog.focus_force()
                    if reason:
                        dialog.note(f"last error: {reason}")
                    return
            except tk.TclError:
                pass
            self.deno_dialog = None
        self.deno_dialog = DenoSetupDialog(self, reason)

    def deno_ready(self, path: str, version: str) -> None:
        first_time = "deno" not in self.tools
        self.tools["deno"] = path
        if first_time:
            self._log(f"deno: {version}")
            self._log("deno: no restart needed - this session will use it.")

    def start_download(self) -> None:
        if self.worker and self.worker.is_alive():
            return

        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning("No link", "Paste a video link first.")
            return
        if not url.lower().startswith(("http://", "https://")):
            messagebox.showwarning("Invalid link", "The link must start with http:// or https://")
            return

        outdir = self.dir_var.get()
        try:
            os.makedirs(outdir, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("Bad folder", f"Can't use that folder:\n{exc}")
            return

        self.cancel_flag.clear()
        self.js_warning_seen = False
        self.deno_hint = False
        self.progress["value"] = 0
        self.status_var.set("Fetching video info...")
        self._set_busy(True)
        self._clear_log()
        self._log(f"link: {url}")
        self._log(f"save to: {outdir}")
        self._log("smooth seeking: " + ("on" if self.seekfix_var.get() else "off"))
        self._save_settings()

        self.worker = threading.Thread(
            target=self._download, args=(url, outdir), daemon=True
        )
        self.worker.start()

    # ------------------------------------------------------------ worker
    def _on_ytdlp_warning(self, msg: str) -> None:
        if "No supported JavaScript runtime" in msg:
            self.js_warning_seen = True

    def _download_failed(self, msg: str) -> None:
        """Queue an error, flagging the missing-JS-runtime case as actionable."""
        if "deno" not in self.tools and (
            self.js_warning_seen or "Requested format is not available" in msg
        ):
            self.deno_hint = True
            self.queue.put((
                "log",
                "this link needs Deno to extract YouTube formats - see the dialog.",
            ))
        self.queue.put(("error", msg))

    def _download(self, url: str, outdir: str) -> None:
        q = self.queue
        candidates = build_format_candidates(self.quality_var.get())

        def hook(data):
            if self.cancel_flag.is_set():
                raise yt_dlp.utils.DownloadCancelled("Cancelled by user")
            if data.get("status") != "downloading":
                return
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            got = data.get("downloaded_bytes") or 0
            if not total:
                q.put(("progress", None))
                q.put(("status", f"{human_bytes(got)} downloaded"))
                return
            pct = got / total * 100
            q.put(("progress", pct))
            q.put((
                "status",
                f"{pct:5.1f}%   {human_bytes(got)} / {human_bytes(total)}"
                f"   {human_speed(data.get('speed'))}   ETA {human_eta(data.get('eta'))}",
            ))

        def make_opts(fmt: str) -> dict:
            opts = {
                "outtmpl": {"default": os.path.join(outdir, "%(title).150B [%(id)s].%(ext)s")},
                "format": fmt,
                "noplaylist": True,
                "windowsfilenames": True,
                "restrictfilenames": False,
                "progress_hooks": [hook],
                "logger": QueueLogger(q, on_warning=self._on_ytdlp_warning),
                "quiet": True,
                "no_warnings": False,
                "retries": 5,
                "fragment_retries": 5,
                "concurrent_fragment_downloads": 4,
                "overwrites": False,
                "merge_output_format": "mp4",
            }
            if "ffmpeg" in self.tools:
                opts["ffmpeg_location"] = self.tools["ffmpeg"]
            browser = self.browser_var.get()
            if browser and browser != "None":
                opts["cookiesfrombrowser"] = (browser,)
            return opts

        try:
            info = None
            for fmt in candidates:
                if self.cancel_flag.is_set():
                    raise yt_dlp.utils.DownloadCancelled("Cancelled by user")
                q.put(("log", f"format: {fmt}"))
                try:
                    with yt_dlp.YoutubeDL(make_opts(fmt)) as ydl:
                        info = ydl.extract_info(url, download=True)
                    break
                except yt_dlp.utils.DownloadError as exc:
                    if "Requested format is not available" in str(exc):
                        q.put(("log", "that quality isn't offered for this link - trying the next option..."))
                        continue
                    raise

            if info is None:
                self._download_failed("No downloadable format was found for this link.")
                return

            title = (info or {}).get("title") or "video"
            final = ((info.get("requested_downloads") or [{}])[0]).get("filepath")

            if self.seekfix_var.get() and final and os.path.exists(final):
                q.put(("status", "Optimizing for smooth seeking..."))
                q.put(("progress", 0))
                fixed = self._seekfix(final, replace=True)
                if fixed:
                    q.put(("log", "optimised in place - seeking is now sharp"))
                    final = fixed
                elif self.cancel_flag.is_set():
                    raise yt_dlp.utils.DownloadCancelled("Cancelled by user")
                else:
                    q.put(("log", "seek optimisation failed - kept the original file"))
            elif self.seekfix_var.get():
                q.put(("log", "note: couldn't locate the downloaded file to optimise it"))

            q.put(("progress", 100))
            q.put(("done", final or title))
        except yt_dlp.utils.DownloadCancelled:
            q.put(("cancelled", "Download cancelled."))
        except yt_dlp.utils.DownloadError as exc:
            msg = str(exc).replace("ERROR: ", "").strip()
            self._download_failed(msg)
        except Exception as exc:  # noqa: BLE001 - surface anything unexpected
            q.put(("error", f"{type(exc).__name__}: {exc}"))

    # ---------------------------------------------------------- UI plumbing
    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "log":
                    self._log(payload)
                elif kind == "status":
                    self.status_var.set(payload)
                elif kind == "progress":
                    if payload is None:
                        self.progress.config(mode="indeterminate")
                        self.progress.start(15)
                    else:
                        self.progress.stop()
                        self.progress.config(mode="determinate")
                        self.progress["value"] = payload
                elif kind == "done":
                    self.progress.stop()
                    self.progress.config(mode="determinate")
                    self.progress["value"] = 100
                    self.status_var.set("Done.")
                    self._log(f"saved: {payload}")
                    self._finish(ok=True)
                elif kind == "cancelled":
                    self.progress.stop()
                    self.status_var.set(payload)
                    self._log(payload)
                    self._finish(ok=False)
                elif kind == "deno_missing":
                    self._show_deno_dialog(payload)
                elif kind == "error":
                    self.progress.stop()
                    self.progress["value"] = 0
                    self.status_var.set("Failed - see the log below.")
                    self._log(f"failed: {payload}")
                    self._finish(ok=False)
                    if self.deno_hint:
                        self.deno_hint = False
                        self.js_warning_seen = False
                        self._show_deno_dialog(payload)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def _finish(self, ok: bool) -> None:
        self._set_busy(False)
        self.cancel_flag.clear()

    def _log(self, text: str) -> None:
        self.log.config(state="normal")
        self.log.insert("end", text.rstrip() + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def _clear_log(self) -> None:
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")


def main() -> None:
    use_own_taskbar_group()
    root = tk.Tk()
    DownloaderApp(root)
    root.mainloop()


def _selftest(report_path: str) -> None:
    """Hidden diagnostic: build the UI headlessly and download one tiny video."""
    import tempfile

    url = "https://www.youtube.com/watch?v=jNQXAC9IVRw"  # 19s public test clip
    outdir = os.path.join(tempfile.gettempdir(), "vd_selftest")
    os.makedirs(outdir, exist_ok=True)
    for name in os.listdir(outdir):
        try:
            os.remove(os.path.join(outdir, name))
        except OSError:
            pass

    use_own_taskbar_group()
    root = tk.Tk()
    root.withdraw()
    gui = DownloaderApp(root)
    gui.quality_var.set("360p")
    gui.seekfix_var.set(True)
    result = "unknown"
    try:
        gui._download(url, outdir)
        while not gui.queue.empty():
            kind, payload = gui.queue.get_nowait()
            if kind in ("done", "error", "cancelled"):
                result = f"{kind}: {payload}"
    except Exception as exc:  # noqa: BLE001
        result = f"exception: {type(exc).__name__}: {exc}"
    finally:
        files = []
        try:
            files = [(n, os.path.getsize(os.path.join(outdir, n))) for n in os.listdir(outdir)]
        except OSError:
            pass
        tmp_left = [n for n, _ in files if ".tmp." in n]
        with open(report_path, "w", encoding="utf-8") as fh:
            fh.write(f"result={result}\n")
            fh.write(f"tools={gui.tools}\n")
            fh.write(f"files={files}\n")
            fh.write(f"leftover_tmp={tmp_left}\n")
        root.destroy()


def _probe(url: str, report_path: str) -> None:
    """Hidden diagnostic: resolve formats without downloading anything."""
    lines = []
    try:
        opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
                "logger": QueueLogger(queue.Queue())}
        tools = bootstrap_tools()
        if "ffmpeg" in tools:
            opts["ffmpeg_location"] = tools["ffmpeg"]
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        formats = info.get("formats") or []
        lines.append(f"result=ok title={info.get('title')!r}")
        lines.append(f"formats={len(formats)}")
        lines.append("heights=" + ",".join(
            sorted({str(f.get("height")) for f in formats if f.get("height")})
        ))
    except Exception as exc:  # noqa: BLE001
        lines.append(f"result=error {type(exc).__name__}: {exc}")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        idx = sys.argv.index("--selftest")
        report = sys.argv[idx + 1] if len(sys.argv) > idx + 1 else "selftest.txt"
        _selftest(report)
    elif "--probe" in sys.argv:
        idx = sys.argv.index("--probe")
        target = sys.argv[idx + 1] if len(sys.argv) > idx + 1 else ""
        report = sys.argv[idx + 2] if len(sys.argv) > idx + 2 else "probe.txt"
        _probe(target, report)
    else:
        main()
