#requires -Version 5.1
<#
.SYNOPSIS
  ModelPort launcher (PowerShell) — native desktop application.

.DESCRIPTION
  Keep in sync with start.cmd and start.sh — same flags and runtime lookup.
  Launches the Tkinter desktop UI (src/frontend/modelport.py); the local Python
  backend runs in-process automatically.
#>

$ErrorActionPreference = "Stop"

try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
try { $Host.UI.RawUI.WindowTitle = "ModelPort" } catch {}

$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $dir

$showHelp = $false

$i = 0
while ($i -lt $args.Count) {
    $arg = [string]$args[$i]
    if ($arg -eq "-h" -or $arg -eq "--help") { $showHelp = $true; $i += 1 }
    else { $i += 1 }
}

function Show-Usage {
    Write-Host ""
    Write-Host "ModelPort desktop launcher"
    Write-Host ""
    Write-Host "Usage:"
    Write-Host "  start.ps1 [options]"
    Write-Host ""
    Write-Host "Options:"
    Write-Host "  -h, --help    Show this help"
    Write-Host ""
    Write-Host "ModelPort opens as a native desktop application (no web browser needed)."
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

if ($showHelp) { Show-Usage; exit 0 }

# ---------- locate Python ----------
$python = $null
foreach ($candidate in @("runtime\pythonw.exe", "runtime\python.exe")) {
    $full = Join-Path $dir $candidate
    if (Test-Path -LiteralPath $full) { $python = $full; break }
}
if (-not $python) {
    foreach ($name in @("pythonw", "python", "pyw", "py")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd) { $python = $cmd.Source; break }
    }
}
if (-not $python) {
    Stop-WithError @(
        "[ModelPort] Python 3 with Tkinter was not found.",
        "            Install Python 3.10 or newer (https://www.python.org/),",
        "            or place a Python runtime under runtime\pythonw.exe."
    )
}

# ---------- run native desktop window ----------
$script = Join-Path $dir "src\frontend\modelport.py"
$pargs = @("`"$script`"")
if ([System.IO.Path]::GetFileNameWithoutExtension($python) -in @("py", "pyw")) {
    $pargs = @("-3") + $pargs
}
Start-Process -FilePath $python -ArgumentList $pargs -WorkingDirectory $dir | Out-Null
exit 0
