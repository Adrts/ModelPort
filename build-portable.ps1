#requires -Version 5.1
<#
.SYNOPSIS
  Build a portable ModelPort package that runs on Windows PCs without Node.js.

.DESCRIPTION
  ModelPort has zero npm dependencies. The portable package contains:
    - the project files (src/, package.json, start.cmd, ...)
    - a Windows node.exe inside runtime\

  The desktop UI uses Python + Tkinter; the target PC needs Python 3.10+
  installed (or a Python runtime placed at runtime\pythonw.exe). Node.js
  does not need to be installed because runtime\node.exe is bundled.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File build-portable.ps1

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File build-portable.ps1 -NodeVersion 22.11.0

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File build-portable.ps1 -NodeZip C:\path\node.zip
#>
[CmdletBinding()]
param(
    # Node.js version to bundle, e.g. 22.11.0. Empty = newest LTS.
    [string]$NodeVersion = "",
    # Local node-vX-win-x64.zip to use instead of downloading.
    [string]$NodeZip = "",
    # Output folder / zip name.
    [string]$Name = "ModelPort-portable-win-x64",
    [string]$DistDir = "dist"
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("modelport-build-" + [guid]::NewGuid().ToString("N").Substring(0, 8))

function Resolve-NodeVersion {
    if ($NodeVersion) { return $NodeVersion.TrimStart("v") }
    Write-Host "[build] Looking up the newest Node.js LTS release..." -ForegroundColor Cyan
    $index = Invoke-RestMethod -Uri "https://nodejs.org/dist/index.json" -UseBasicParsing
    $entry = $index | Where-Object { $_.lts } | Select-Object -First 1
    if (-not $entry) { throw "Could not determine the current Node.js LTS version." }
    return $entry.version.TrimStart("v")
}

try {
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null

    # ---- 1. get node.exe -------------------------------------------------
    $extract = Join-Path $tmp "extract"
    if ($NodeZip) {
        if (-not (Test-Path $NodeZip)) { throw "Node zip not found: $NodeZip" }
        Write-Host "[build] Using local Node.js archive: $NodeZip" -ForegroundColor Cyan
        $zip = $NodeZip
        $ver = "local"
    }
    else {
        $ver = Resolve-NodeVersion
        $zip = Join-Path $tmp "node.zip"
        $url = "https://nodejs.org/dist/v$ver/node-v$ver-win-x64.zip"
        Write-Host "[build] Downloading Node.js v$ver (win-x64)..." -ForegroundColor Cyan
        Write-Host "        $url"
        Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    }

    Write-Host "[build] Extracting..." -ForegroundColor Cyan
    Expand-Archive -Path $zip -DestinationPath $extract -Force

    $nodeExe = Get-ChildItem -Path $extract -Recurse -Filter "node.exe" -File | Select-Object -First 1
    if (-not $nodeExe) { throw "node.exe not found inside the archive." }
    Write-Host ("[build] node.exe: {0} ({1:N1} MB)" -f $nodeExe.FullName, ($nodeExe.Length / 1MB))

    # ---- 2. stage the app ------------------------------------------------
    $stage = Join-Path $tmp $Name
    New-Item -ItemType Directory -Force -Path $stage | Out-Null

    $items = @("src", "start.cmd", "start.ps1", "start.sh", "package.json", "README.md", "LICENSE")
    foreach ($item in $items) {
        $src = Join-Path $root $item
        if (-not (Test-Path $src)) { throw "Missing required file: $item" }
        Copy-Item -Path $src -Destination $stage -Recurse -Force
    }

    New-Item -ItemType Directory -Force -Path (Join-Path $stage "runtime") | Out-Null
    Copy-Item -Path $nodeExe.FullName -Destination (Join-Path $stage "runtime\node.exe") -Force

    # ---- 3. zip ----------------------------------------------------------
    $outDir = Join-Path $root $DistDir
    New-Item -ItemType Directory -Force -Path $outDir | Out-Null
    $zipOut = Join-Path $outDir "$Name.zip"
    if (Test-Path $zipOut) { Remove-Item -Force $zipOut }

    Write-Host "[build] Compressing..." -ForegroundColor Cyan
    Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $zipOut

    $info = Get-Item $zipOut
    Write-Host ""
    Write-Host "[build] Done." -ForegroundColor Green
    Write-Host ("        {0}  ({1:N1} MB)" -f $info.FullName, ($info.Length / 1MB))
    Write-Host "        Unzip, then double-click start.cmd on the target PC."
    Write-Host "        Note: the desktop UI requires Python 3.10+ with Tkinter."
}
catch {
    Write-Host ""
    Write-Host "[build] Failed: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
finally {
    if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue }
}