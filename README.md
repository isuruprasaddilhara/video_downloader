# Video Downloader

A video downloader that runs **entirely on an Android phone** — no server, no
computer, no account. Paste a link, pick a quality, and the file lands in your
gallery. The original Windows desktop app and an optional phone + server setup
for iOS are still included.

## Standalone Android app (recommended)

`video_downloader_mobile/android/` is a native Kotlin + Jetpack Compose app. It bundles Python, yt-dlp,
ffmpeg and QuickJS on the device through
[youtubedl-android](https://github.com/yausername/youtubedl-android), so
extraction and merging happen on the phone itself.

```
┌────────────────────────────────┐
│  Android app (Kotlin + Compose)│
│                                │
│  youtubedl-android             │
│   ├─ Python 3                  │
│   ├─ yt-dlp 2026.12.12         │
│   ├─ ffmpeg                    │
│   └─ QuickJS (YouTube JS)      │
└───────────────┬────────────────┘
                │ HTTPS
        YouTube / other sites
```

### Install the APK

1. Copy `dist/VideoDownloader-Android-1.2.0.apk` to the phone (USB, cloud drive,
   or `adb install`).
2. Open it from **Files**. Android asks to allow installing from this app —
   enable it and tap **Install**.
3. Launch **Video Downloader**.

Requirements: **Android 7.0+** (API 24). The universal APK is about 108 MB and
expands to roughly 250 MB after the one-time runtime unpack. Keep ~400 MB free
during first launch.

> This build is signed with a private release key generated on the build
> machine (`video_downloader_mobile/android/release-key.jks`, git-ignored). If you
> installed an earlier build signed with the debug key, uninstall it once before
> installing this version. Back up the keystore and
> `video_downloader_mobile/android/keystore.properties` — updates must be signed
> with the same key.

### Use it

1. Copy a video link and tap the clipboard icon, or type/paste it. You can also
   tap **Share → Video Downloader** from YouTube or a browser.
2. Tap **Fetch video details**.
3. Pick **Best available**, a specific resolution (`2160p`, `1080p`, …) or
   **Audio (MP3)**.
4. Tap **Download**, watch the progress, or cancel at any time. The details
   fetched in step 2 are reused here, so the download starts in a couple of
   seconds instead of extracting the link again.
5. When it finishes, the file is saved to:
   - **Videos:** `Movies/Video Downloader/`
   - **Audio:** `Music/Video Downloader/`

   Use **Open** or **Share** on the success card or notification. Recent
   downloads stay in the app's history and can be opened or shared again.

**Downloads keep running when you leave the app or lock the screen.** A
progress notification shows the percentage, ETA and a **Cancel** action; a
second notification appears when the file is saved. The first download asks for
the notification permission (Android 13+); if you deny it, the download still
runs but progress is only visible in the app.

The first launch shows **“Setting up yt-dlp and ffmpeg”** while the bundled
runtime is unpacked (a few seconds to half a minute).

### Keeping yt-dlp current

YouTube changes its playback URLs regularly, and an old yt-dlp eventually fails
with **HTTP 403**, a missing-format error, or “Sign in to confirm you’re not a
bot”. This build ships yt-dlp **2026.12.12** and installs it over the older copy
that comes with `youtubedl-android`. The active version is shown in the header
and next to **Update** under the link field.

If downloads start failing, tap **Update**. The app downloads the latest stable
yt-dlp (about 3 MB) from GitHub and uses it immediately. It needs an internet
connection, and the download itself must not be running.

### Private or age-restricted videos (cookies)

The app accepts a standard Netscape `cookies.txt` file:

1. In a desktop browser signed in to the site, export cookies with an extension
   such as **“Get cookies.txt LOCALLY”**. Save the file.
2. Open the app and tap **Import** next to *“Private or age-restricted video?”*.
3. Pick the `cookies.txt` file. The app keeps a private copy in its own storage
   and passes it to yt-dlp for both metadata lookups and downloads.

Use **Replace** to update expired cookies and **Clear** to stop using them. The
file is never uploaded anywhere. Cookies expire after a while — if a site starts
asking you to sign in again, export a fresh file.

YouTube sometimes responds with **“Sign in to confirm you’re not a bot”** on
some networks even when the video is public. Importing a current `cookies.txt`
from a signed-in browser is the supported fix; after that, the same link
downloads normally.

### Build the APK from source

**Android Studio:** open the `video_downloader_mobile/android/` folder, let Gradle
sync, then **Build → Build App Bundle(s) / APK(s) → Build APK(s)**.

**Command line** (JDK 17 + Android SDK 35):

```powershell
cd video_downloader_mobile/android
.\build-apk.ps1
```

or with your own SDK:

```bash
cd video_downloader_mobile/android
./gradlew :app:assembleRelease
```

The APK is written to
`video_downloader_mobile/android/app/build/outputs/apk/release/app-release.apk`.

To sign with your own key, run once:

```powershell
cd video_downloader_mobile/android
.\make-keystore.ps1
```

This creates `release-key.jks` and `keystore.properties` (both git-ignored) and
Gradle signs release builds with them automatically. Without those files, the
build falls back to the debug key so it still installs for personal use.

A GitHub Actions workflow (`.github/workflows/android-apk.yml`) builds the APK
on every push that touches `video_downloader_mobile/android/` and uploads it as a
build artifact. CI has no signing key, so its artifact is debug-signed.

For emulator testing, add the x86 ABIs to the debug build:

```bash
cd video_downloader_mobile/android
./gradlew :app:assembleDebug -PincludeX86
```

### Good to know

- Video + audio streams are merged with the on-device ffmpeg; `1080p` and below
  prefer H.264 MP4 for the widest playback support, higher resolutions use
  VP9/AV1 where that is all the site offers.
- The foreground service keeps downloads alive while the app is in the
  background. Force-stopping the app or aggressive OEM battery savers can still
  interrupt it — exempt the app from battery optimization if that happens.
- Age-restricted, region-locked or private videos work when your exported
  cookies are valid. Sites that require an in-app interactive login are still
  out of scope.
- The **Update** action refreshes yt-dlp without reinstalling the app. It is the
  first thing to try whenever a site changes and downloads stop working.
- `youtubedl-android` is GPL-3.0. If you distribute builds of this app, comply
  with the GPL (publish the corresponding source).

### What was verified

The app was exercised end-to-end on an Android 14 (API 34) x86_64 emulator:

- first-run unpack of Python, yt-dlp, ffmpeg and QuickJS;
- the bundled yt-dlp **2026.12.12** installed over the library's older copy,
  with the active version shown in the UI;
- the in-app **Update** action fetching the latest stable yt-dlp from GitHub;
- metadata fetch from a shared link;
- the fetched metadata reused for the download, which started transferring a
  1080p YouTube video about **2 seconds** after tapping Download (previously the
  whole extraction ran a second time);
- a 243 MB 1440p MP4 downloaded while the app was in the background, merged by
  on-device ffmpeg and imported into `Movies/Video Downloader`;
- MP3 conversion into `Music/Video Downloader`;
- cancel during download, with the foreground service stopping and temp files
  cleaned up;
- completion notification, history persistence across restarts, and cookie
  import/clear integration.

The original YouTube **HTTP 403** was reproduced with the previously bundled
yt-dlp (2025.11.12) and disappeared with 2026.12.12. The same 1080p video then
downloaded fully through the phone engine and landed in the gallery as a valid
61 MB MP4. YouTube did briefly serve a “confirm you're not a bot” page on the
test network during the investigation; that is a network-level check, and the
app's documented cookie import is the way through it if it appears again.

A run on your specific phone is still worthwhile, especially for OEM
background-process behavior.

## Optional: iOS and server mode

iOS cannot run yt-dlp/ffmpeg inside a normal app (no Python runtime, and the App
Store forbids it), so iOS uses the phone + server architecture:

```
┌─────────────────────┐        HTTP         ┌──────────────────────────┐
│  Expo app           │  ───────────────▶   │  FastAPI server          │
│  Android + iOS      │                     │  yt-dlp + ffmpeg         │
│  paste / progress   │  ◀───────────────   │  extracts and downloads  │
└─────────────────────┘   job + video file  └──────────────────────────┘
        on your phone                              on your computer
```

### 1. Start the backend

```bash
cd server
py -m pip install -r requirements.txt
py -m uvicorn main:app --host 0.0.0.0 --port 8000
```

On macOS/Linux use `python3` instead of `py`, or run `./run.sh`. On Windows you
can double-click `server/run.bat`.

The server prints addresses such as `http://192.168.1.20:8000`.

> `yt-dlp` needs a JavaScript runtime for YouTube. The server automatically finds
> Deno, Node, Bun or QuickJS. `ffmpeg` enables merged high-resolution downloads.

### 2. Start the Expo app

```bash
cd video_downloader_mobile/mobile
npm install
npx expo start
```

Then scan the QR code with **Expo Go** (Android) or the Camera app (iOS). If the
app cannot guess the server address, tap the gear icon and enter
`http://<LAN-IP>:8000`. The phone and computer must share a Wi-Fi network.

### 3. Standalone builds for the server setup

```bash
cd video_downloader_mobile/mobile
npx eas build -p android     # APK / AAB
npx eas build -p ios         # requires an Apple Developer account
```

The backend must stay reachable from the phone. For use outside your home
network, put it behind HTTPS.

## Project layout

| Path                        | What it is                                                          |
| --------------------------- | ------------------------------------------------------------------- |
| `video_downloader_mobile/android/` | **Standalone Android app** (Kotlin + Compose, yt-dlp on the phone). |
| `video_downloader_mobile/mobile/`  | Expo React Native app for Android and iOS (server mode).     |
| `server/`                   | FastAPI backend wrapping yt-dlp, used by the Expo app.              |
| `app.py`                    | The original Windows desktop downloader (unchanged).                |
| `dist/`                     | Packaged desktop EXE and the built Android APK (git-ignored).       |

## Desktop app

The original Windows app lives in `app.py` and is packaged as
`dist/VideoDownloader.exe`. It uses yt-dlp + Tkinter; the Android app and the
server reuse the same format-selection strategy.

## Troubleshooting

| Symptom | Fix |
| ------- | --- |
| APK will not install | Allow “install unknown apps” for your file manager. If an older copy signed with a different key is installed, uninstall it first. |
| “Setting up…” takes long | First run unpacks ~180 MB of native runtime. Free up storage and keep the screen on. |
| Download stops in the background | Allow notifications for the app and disable battery optimization for it. Force-stopping the app always stops downloads. |
| No download notification | Grant the notification permission; the download still runs without it but progress is hidden. |
| “Requested format is not available” | Tap **Update** next to yt-dlp and retry; otherwise the selected height is not offered and the app retries a looser selector automatically. |
| “HTTP 403” / “site rejected this download” | Tap **Update** next to yt-dlp, then retry. If it persists, import a fresh `cookies.txt`. |
| “Sign in to confirm you’re not a bot” | Export a current `cookies.txt` from a signed-in browser and import it. |
| Video needs a login | Export a fresh `cookies.txt` from a signed-in browser and import it in the app. |
| “Update” fails | Check the internet connection; GitHub must be reachable. The installed yt-dlp keeps working if the update fails. |
| Cookies stopped working | Cookie files expire; re-export and tap **Replace**. |
| “Server offline” (Expo app) | Start the backend; check the phone and PC share Wi-Fi; re-enter the LAN address. |
| Windows Firewall prompt | Allow Python/uvicorn on **private** networks. |
| No 1080p+ option on the server | Install `ffmpeg` on the server machine. |
| Android build fails | Install JDK 17 and SDK platform 35 + build-tools 35.0.0, set `JAVA_HOME`/`ANDROID_HOME`, then rerun Gradle. |
| Lost `release-key.jks` | You cannot update an installed copy signed with the lost key; uninstall it and install a build with the new key. |

## Notes

- This is a personal tool. Download only content you have the right to keep, and
  respect each platform's terms of service. App stores may reject public builds
  of downloader apps; personal builds are unaffected.
- The server has no authentication, so only run it on a network you trust.
