$ErrorActionPreference = "Stop"
Set-Location -LiteralPath (Split-Path -Parent $MyInvocation.MyCommand.Path)
foreach ($name in @("pythonw", "python", "pyw", "py")) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if (-not $cmd) { continue }
    $base = if ($name -in @("pyw", "py")) { @("-3") } else { @() }
    & $cmd.Source @($base + @("-c", "import tkinter, sys; assert sys.version_info >= (3, 10)")) 2>$null
    if ($LASTEXITCODE -ne 0) { continue }
    & $cmd.Source @($base + @("-m", "modelport"))
    exit $LASTEXITCODE
}
Write-Host "[ModelPort] Python 3 with Tkinter was not found. Install Python 3.10+ from https://www.python.org/"
exit 1
