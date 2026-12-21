$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $dir
foreach ($name in @("pythonw", "python", "pyw", "py")) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if ($cmd) {
        $argList = if ($name -in @("pyw", "py")) { @("-3", "-m", "modelport") } else { @("-m", "modelport") }
        Start-Process -FilePath $cmd.Source -ArgumentList $argList -WorkingDirectory $dir | Out-Null
        exit 0
    }
}
Write-Host "[ModelPort] Python 3 with Tkinter was not found. Install Python 3.10+ from https://www.python.org/"
exit 1
