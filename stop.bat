@echo off
REM Stop processes listening on the backend (8000) and frontend (5173) ports.
REM Uses netstat to find the listening PID, then taskkill /F.

setlocal enabledelayedexpansion

echo Stopping Hipo Agent backend on :8000 ...
set BACKEND_KILLED=0
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000.*LISTENING"') do (
    taskkill /f /pid %%a >nul 2>&1
    if not errorlevel 1 (
        echo   Killed PID %%a
        set BACKEND_KILLED=1
    )
)
if !BACKEND_KILLED!==0 echo   ^(nothing listening on :8000^)

echo Stopping Hipo Agent frontend on :5173 ...
set FRONTEND_KILLED=0
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5173.*LISTENING"') do (
    taskkill /f /pid %%a >nul 2>&1
    if not errorlevel 1 (
        echo   Killed PID %%a
        set FRONTEND_KILLED=1
    )
)
if !FRONTEND_KILLED!==0 echo   ^(nothing listening on :5173^)

endlocal
