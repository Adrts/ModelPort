@echo off
chcp 65001 >nul 2>nul
setlocal EnableExtensions
title ModelPort

rem ============================================================
rem  ModelPort launcher (CMD)
rem  Keep in sync with start.ps1 and start.sh - same flags,
rem  same runtime lookup, same messages, same exit codes.
rem ============================================================

cd /d "%~dp0"

set "PORT_TEXT=3789"
set "OPEN=1"
set "OFFLINE=0"
set "SHOW_HELP=0"
set "NODE_EXE="

rem ---------- parse arguments ----------
:parse
if "%~1"=="" goto validate
if /i "%~1"=="--port" (
    if "%~2"=="" (
        set "PORT_TEXT="
        goto validate
    )
    set "PORT_TEXT=%~2"
    shift
    shift
    goto parse
)
if /i "%~1"=="--open" (
    set "OPEN=1"
    shift
    goto parse
)
if /i "%~1"=="--no-open" (
    set "OPEN=0"
    shift
    goto parse
)
if /i "%~1"=="--offline" (
    set "OFFLINE=1"
    shift
    goto parse
)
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
echo [ModelPort] Ignoring unknown argument: %~1
shift
goto parse

rem ---------- validate port ----------
:validate
if "%SHOW_HELP%"=="1" goto usage

echo(%PORT_TEXT%| findstr /r "^[0-9][0-9]*$" >nul
if errorlevel 1 goto badport
if %PORT_TEXT% LSS 1 goto badport
if %PORT_TEXT% GTR 65535 goto badport
set "PORT=%PORT_TEXT%"

rem ---------- locate a Node.js runtime ----------
if exist "%~dp0runtime\node.exe" (
    set "NODE_EXE=%~dp0runtime\node.exe"
) else (
    where node >nul 2>nul
    if not errorlevel 1 set "NODE_EXE=node"
)

if not defined NODE_EXE (
    echo.
    echo [ModelPort] Node.js runtime not found.
    echo             Install Node.js 20 or newer: https://nodejs.org/
    echo             Then run start.cmd again.
    goto finish_error
)

rem ---------- require Node.js 20+ ----------
set "NODE_FULL="
for /f "delims=" %%v in ('"%NODE_EXE%" -p process.versions.node') do set "NODE_FULL=%%v"
if not defined NODE_FULL (
    echo [ModelPort] Cannot execute %NODE_EXE%
    echo             The Node.js installation looks incomplete.
    goto finish_error
)
set "NODE_MAJOR=0"
for /f "tokens=1 delims=." %%m in ("%NODE_FULL%") do set "NODE_MAJOR=%%m"
if %NODE_MAJOR% LSS 20 (
    echo [ModelPort] Found Node.js v%NODE_FULL%, which is too old.
    echo             Node.js 20 or newer is required: https://nodejs.org/
    goto finish_error
)

rem ---------- run ----------
set "ARGS="
if "%OPEN%"=="1" set "ARGS=%ARGS% --open"
if "%OFFLINE%"=="1" set "ARGS=%ARGS% --offline"

echo.
echo [ModelPort] Node.js v%NODE_FULL%
echo [ModelPort] Starting up. Press Ctrl+C to stop.
echo.
"%NODE_EXE%" src/cli.mjs --port %PORT%%ARGS%
set "CODE=%ERRORLEVEL%"

rem negative codes mean the process was terminated by a signal (Ctrl+C)
if %CODE% LSS 0 (
    echo.
    echo [ModelPort] Stopped.
    exit /b 0
)

if not "%CODE%"=="0" (
    echo.
    echo [ModelPort] Exited with code %CODE%.
    goto finish_error
)

echo.
echo [ModelPort] Stopped.
exit /b 0

rem ---------- exit paths ----------
:badport
echo [ModelPort] --port needs a number between 1 and 65535.
goto finish_error

:finish_error
echo.
pause
exit /b 1

:usage
echo.
echo ModelPort launcher
echo.
echo Usage:
echo   start.cmd [options]
echo.
echo Options:
echo   --port ^<n^>    Port to listen on (default 3789, auto-scans forward if busy)
echo   --open        Open the browser after startup (default)
echo   --no-open     Start without opening the browser
echo   --offline     Skip online requests
echo   -h, --help    Show this help
echo.
exit /b 0