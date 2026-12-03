#requires -Version 5.1
<#
.SYNOPSIS
  ModelPort launcher (PowerShell)

.DESCRIPTION
  Keep in sync with start.cmd and start.sh - same flags, same runtime
  lookup, same messages, same exit codes.
#>

$ErrorActionPreference = "Stop"

# Match start.cmd: UTF-8 console output and a window title.
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
try { $Host.UI.RawUI.WindowTitle = "ModelPort" } catch {}

$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $dir

$portText = "3789"
$open = $true
$offline = $false
$showHelp = $false

# ---------- parse arguments ----------
$i = 0
while ($i -lt $args.Count) {
    $arg = [string]$args[$i]
    if ($arg -eq "--port") {
        if ($i + 1 -ge $args.Count) { $portText = ""; break }
        $portText = [string]$args[$i + 1]
        $i += 2
    }
    elseif ($arg -eq "--open")    { $open = $true;  $i += 1 }
    elseif ($arg -eq "--no-open") { $open = $false; $i += 1 }
    elseif ($arg -eq "--offline") { $offline = $true; $i += 1 }
    elseif ($arg -eq "-h" -or $arg -eq "--help") { $showHelp = $true; $i += 1 }
    else {
        Write-Host "[ModelPort] Ignoring unknown argument: $arg"
        $i += 1
    }
}

function Show-Usage {
    Write-Host ""
    Write-Host "ModelPort launcher"
    Write-Host ""
    Write-Host "Usage:"
    Write-Host "  start.ps1 [options]"
    Write-Host ""
    Write-Host "Options:"
    Write-Host "  --port <n>    Port to listen on (default 3789, auto-scans forward if busy)"
    Write-Host "  --open        Open the browser after startup (default)"
    Write-Host "  --no-open     Start without opening the browser"
    Write-Host "  --offline     Skip online requests"
    Write-Host "  -h, --help    Show this help"
    Write-Host ""
}

function Stop-WithError([string[]]$lines) {
    Write-Host ""
    foreach ($line in $lines) { Write-Host $line }
    if ([Environment]::UserInteractive -and -not [Console]::IsOutputRedirected) {
        Read-Host | Out-Null
    }
    exit 1
}

# ---------- validate port ----------
if ($showHelp) { Show-Usage; exit 0 }

$port = 0
if (-not [int]::TryParse($portText, [ref]$port) -or $port -lt 1 -or $port -gt 65535) {
    Stop-WithError @("[ModelPort] --port needs a number between 1 and 65535.")
}

# ---------- locate a Node.js runtime ----------
$nodeExe = $null
$local = Join-Path $dir "runtime\node.exe"
if (Test-Path -LiteralPath $local) {
    $nodeExe = $local
}
else {
    $found = Get-Command node -ErrorAction SilentlyContinue
    if ($found) { $nodeExe = $found.Source }
}

if (-not $nodeExe) {
    Stop-WithError @(
        "[ModelPort] Node.js runtime not found.",
        "            Install Node.js 20 or newer: https://nodejs.org/",
        "            Then run start.ps1 again."
    )
}

# ---------- require Node.js 20+ ----------
$full = (& $nodeExe -p process.versions.node 2>$null | Select-Object -First 1)
if (-not $full) {
    Stop-WithError @(
        "[ModelPort] Cannot execute $nodeExe",
        "            The Node.js installation looks incomplete."
    )
}

$major = 0
[int]::TryParse((([string]$full) -split "\.")[0], [ref]$major) | Out-Null
if ($major -lt 20) {
    Stop-WithError @(
        "[ModelPort] Found Node.js v$full, which is too old.",
        "            Node.js 20 or newer is required: https://nodejs.org/"
    )
}

# ---------- run ----------
$nodeArgs = @("src/cli.mjs", "--port", $port)
if ($open)    { $nodeArgs += "--open" }
if ($offline) { $nodeArgs += "--offline" }

Write-Host ""
Write-Host "[ModelPort] Node.js v$full"
Write-Host "[ModelPort] Starting up. Press Ctrl+C to stop."
Write-Host ""

& $nodeExe @nodeArgs
$code = $LASTEXITCODE

# negative codes mean the process was terminated by a signal (Ctrl+C)
if ($code -lt 0) {
    Write-Host ""
    Write-Host "[ModelPort] Stopped."
    exit 0
}

if ($code -ne 0) {
    Write-Host ""
    Write-Host "[ModelPort] Exited with code $code."
    if ([Environment]::UserInteractive -and -not [Console]::IsOutputRedirected) {
        Read-Host | Out-Null
    }
    exit 1
}

Write-Host ""
Write-Host "[ModelPort] Stopped."
exit 0