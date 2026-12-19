@echo off
chcp 65001 >nul 2>nul
setlocal EnableExtensions
title ModelPort

rem ============================================================
rem  ModelPort launcher (CMD) — native desktop application
rem  Keep in sync with start.ps1 and start.sh.
rem ============================================================

cd /d "%~dp0"

set "SHOW_HELP=0"

rem ---------- parse arguments ----------
:parse
if "%~1"=="" goto launch
if /i "%~1"=="-h" (
    set "SHOW_HELP=1"
    shift
    goto parse
)
if /i "%~1"=="--help" (
    set "SHOW_HELP=1"
    shift
    goto parse
)
shift
goto parse

:launch
if "%SHOW_HELP%"=="1" goto usage

rem ---------- locate Python (desktop UI) ----------
set "PY_EXE="
set "PY_ARGS="
if exist "%~dp0runtime\pythonw.exe" set "PY_EXE=%~dp0runtime\pythonw.exe"
if not defined PY_EXE if exist "%~dp0runtime\python.exe" set "PY_EXE=%~dp0runtime\python.exe"
if not defined PY_EXE (
    for /f "delims=" %%p in ('where pythonw 2^>nul') do (
        if not defined PY_EXE set "PY_EXE=%%p"
    )
)
if not defined PY_EXE (
    for /f "delims=" %%p in ('where python 2^>nul') do (
        if not defined PY_EXE set "PY_EXE=%%p"
    )
)
if not defined PY_EXE (
    for /f "delims=" %%p in ('where pyw 2^>nul') do (
        if not defined PY_EXE (
            set "PY_EXE=%%p"
            set "PY_ARGS=-3"
        )
    )
)
if not defined PY_EXE (
    for /f "delims=" %%p in ('where py 2^>nul') do (
        if not defined PY_EXE (
            set "PY_EXE=%%p"
            set "PY_ARGS=-3"
        )
    )
)
if not defined PY_EXE (
    echo [ModelPort] Python 3 with Tkinter was not found.
    echo             Install Python 3.10 or newer ^(https://www.python.org/^),
    echo             or place a Python runtime under runtime\pythonw.exe.
    pause
    exit /b 1
)

rem ---------- run native desktop window ----------
rem  Use PowerShell Start-Process so the desktop process is fully detached
rem  and never holds the caller's stdout/stderr pipes open (same as start.ps1
rem  and start.sh: the launcher exits immediately after opening the window).
set "MP_PY=%PY_EXE%"
set "MP_PYARGS=%PY_ARGS%"
set "MP_SCRIPT=%~dp0src\frontend\modelport.py"
set "MP_DIR=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$a=@(); if($env:MP_PYARGS){$a+=$env:MP_PYARGS}; $a+=([char]34+$env:MP_SCRIPT+[char]34); Start-Process -FilePath $env:MP_PY -ArgumentList $a -WorkingDirectory $env:MP_DIR | Out-Null"
exit /b %errorlevel%

rem ---------- exit paths ----------
:usage
echo.
echo ModelPort desktop launcher
echo.
echo Usage:
echo   start.cmd [options]
echo.
echo Options:
echo   -h, --help    Show this help
echo.
echo ModelPort opens as a native desktop application (no web browser needed).
exit /b 0
