# Builds the standalone Android APK.
#
# Usage:
#   .\build-apk.ps1
#   .\build-apk.ps1 -JavaHome "C:\Program Files\Android\Android Studio\jbr" -SdkRoot "$env:LOCALAPPDATA\Android\Sdk"
#
# Needs JDK 17 and an Android SDK that includes the command-line tools.
# If keystore.properties exists (see make-keystore.ps1) the APK is signed with
# your own release key; otherwise the debug key is used so it still installs.
param(
    [string]$JavaHome = $env:JAVA_HOME,
    [string]$SdkRoot = $env:ANDROID_HOME
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not $JavaHome -and (Test-Path 'C:\Android\jdk17')) { $JavaHome = 'C:\Android\jdk17' }
if (-not $SdkRoot -and (Test-Path 'C:\Android\sdk')) { $SdkRoot = 'C:\Android\sdk' }

if (-not $JavaHome -or -not (Test-Path (Join-Path $JavaHome 'bin\java.exe'))) {
    throw 'Set JAVA_HOME to a JDK 17 installation (Android Studio bundles one as "jbr").'
}
if (-not $SdkRoot -or -not (Test-Path (Join-Path $SdkRoot 'cmdline-tools\latest\bin\sdkmanager.bat'))) {
    throw 'Set ANDROID_HOME to an Android SDK containing cmdline-tools.'
}

$env:JAVA_HOME = $JavaHome
$env:ANDROID_HOME = $SdkRoot
$env:ANDROID_SDK_ROOT = $SdkRoot

# Point Gradle at the SDK.
"sdk.dir=$($SdkRoot -replace '\\', '\\')" |
    Set-Content -Path (Join-Path $root 'local.properties') -Encoding ASCII

$sdkManager = Join-Path $SdkRoot 'cmdline-tools\latest\bin\sdkmanager.bat'

Write-Host 'Accepting Android SDK licenses...'
$yesFile = Join-Path $env:TEMP 'android-sdk-yes.txt'
Set-Content -Path $yesFile -Value (@('y') * 40)
Get-Content $yesFile | & $sdkManager --licenses "--sdk_root=$SdkRoot" | Out-Null

Write-Host 'Installing SDK packages...'
& $sdkManager "--sdk_root=$SdkRoot" 'platform-tools' 'platforms;android-35' 'build-tools;35.0.0'

Push-Location $root
try {
    & (Join-Path $root 'gradlew.bat') ':app:assembleRelease'
} finally {
    Pop-Location
}

$apk = Join-Path $root 'app\build\outputs\apk\release\app-release.apk'
Write-Host ''
Write-Host "APK: $apk"
