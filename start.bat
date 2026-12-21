@echo off
REM Start backend (uvicorn :8000) and frontend (Vite :5173) in separate windows.
REM Each window keeps its server running and visible for log inspection;
REM closing the window OR running stop.bat halts that server.
REM
REM Prereqs: `make install` (backend venv) and `cd frontend && npm install`.

setlocal
set ROOT=%~dp0
set PY=%ROOT%backend\.venv\Scripts\python.exe

if not exist "%PY%" (
    echo ERROR: backend venv not found at %PY%
    echo Run: make install
    exit /b 1
)

if not exist "%ROOT%frontend\node_modules" (
    echo ERROR: frontend deps not installed at %ROOT%frontend\node_modules
    echo Run: cd frontend ^&^& npm install
    exit /b 1
)

echo Starting Hipo Agent backend on http://localhost:8000 ...
start "Hipo Agent backend" cmd /k "cd /d %ROOT%backend && ..\backend\.venv\Scripts\python.exe -m uvicorn agent.server:app --reload --port 8000"

REM Brief delay so the backend window opens before the frontend
REM (cosmetic — they're independent processes after that).
timeout /t 2 /nobreak >nul

echo Starting Hipo Agent frontend on http://localhost:5173 ...
start "Hipo Agent frontend" cmd /k "cd /d %ROOT%frontend && npm run dev"

echo.
echo Both servers launched in separate windows.
echo Backend:  http://localhost:8000
echo Frontend: http://localhost:5173
echo.
echo To stop: run stop.bat OR close the spawned windows.
endlocal
