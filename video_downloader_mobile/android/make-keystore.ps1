# Creates a private release signing key for the Android app.
#
# Usage:
#   .\make-keystore.ps1
#   .\make-keystore.ps1 -Password "your-strong-password"
#
# The generated release-key.jks and keystore.properties are git-ignored.
# BACK THEM UP: Android will only install updates signed with the same key.

param(
    [string]$JavaHome = $env:JAVA_HOME,
    [string]$Alias = 'videodownloader',
    [string]$Password,
    [string]$DistinguishedName = 'CN=Video Downloader, OU=Personal, O=Video Downloader, L=Unknown, ST=Unknown, C=US'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not $JavaHome -and $env:JAVA_HOME) { $JavaHome = $env:JAVA_HOME }
if (-not $JavaHome -and (Test-Path 'C:\Android\jdk17')) { $JavaHome = 'C:\Android\jdk17' }
if (-not $JavaHome) {
    $candidate = Get-Command keytool -ErrorAction SilentlyContinue
    if ($candidate) { $JavaHome = Split-Path -Parent (Split-Path -Parent $candidate.Source) }
}
if (-not $JavaHome -or -not (Test-Path (Join-Path $JavaHome 'bin\keytool.exe'))) {
    throw 'Set JAVA_HOME to a JDK 17 installation (Android Studio bundles one as "jbr").'
}

$keytool = Join-Path $JavaHome 'bin\keytool.exe'
$store = Join-Path $root 'release-key.jks'
$props = Join-Path $root 'keystore.properties'

if (Test-Path $store) {
    throw "$store already exists. Delete it first if you really want a new key."
}

if (-not $Password) {
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $Password = [Convert]::ToBase64String($bytes).Replace('/', '_').Replace('+', '-').TrimEnd('=')
}

& $keytool -genkeypair -v `
    -keystore $store `
    -alias $Alias `
    -keyalg RSA `
    -keysize 2048 `
    -validity 10000 `
    -storepass $Password `
    -keypass $Password `
    -dname $DistinguishedName

@"
storeFile=release-key.jks
storePassword=$Password
keyAlias=$Alias
keyPassword=$Password
"@ | Set-Content -Path $props -Encoding ASCII

Write-Host ''
Write-Host "Keystore: $store"
Write-Host "Config:   $props"
Write-Host 'Back up both files. Losing them means future APKs cannot update installed copies.'
