@echo off
REM Windows cmd alternative to `make install`.
REM Run this from the repo root when you don't have Git Bash / make available.
REM
REM What it does (mirrors Makefile `install` target):
REM   1. Ensures uv is available (installs via PowerShell if not)
REM   2. Creates backend/.venv (Python 3.12) and installs deps via `uv sync`
REM      — includes hippodb-agent-sdk from PyPI and the dev/test extras
REM   3. Installs frontend npm deps

setlocal enabledelayedexpansion
set ROOT=%~dp0

REM ── 1. Ensure uv ──────────────────────────────────────────────────────────────
where uv >nul 2>&1
if errorlevel 1 (
    echo uv not found -- installing via PowerShell ...
    powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    if errorlevel 1 (
        echo ERROR: uv install failed. Install it manually: https://docs.astral.sh/uv/
        exit /b 1
    )
    echo uv installed. If the next step fails with 'uv not found', close this window and re-run install.bat.
)

REM ── 2. Create venv + install Python deps ──────────────────────────────────────
echo [install] Creating backend/.venv (Python 3.12) and installing dependencies ...
uv sync --directory "%ROOT%backend" --python 3.12 --extra dev
if errorlevel 1 (
    echo ERROR: uv sync failed. uv downloads Python 3.12 itself, so check the network
    echo        and the error above; backend/uv.lock must be present ^(it is committed^).
    exit /b 1
)

REM ── 3. Frontend npm deps ──────────────────────────────────────────────────────
echo [install] Installing frontend npm dependencies ...
cd /d "%ROOT%frontend"
npm install
if errorlevel 1 (
    echo ERROR: npm install failed. Is Node.js installed?
    exit /b 1
)

echo.
echo [install] Done. Run start.bat to launch the agent.
endlocal
