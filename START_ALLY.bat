@echo off
title Ally Launcher - Team TechForage
set "ROOT=%~dp0"
cd /d "%ROOT%"

echo ============================================================
echo   Ally - Team TechForage (Aavishkaar 48-Hour Hackathon)
echo ============================================================
echo.

if not exist "%ROOT%.env" (
    echo [NOTE] No .env file found. Copying .env.example to .env...
    copy /Y "%ROOT%.env.example" "%ROOT%.env" >nul
    echo [ACTION] Open .env and add GEMINI_API_KEY for live AI voice replies.
    echo          The dashboard, API health check, and UI work even without a key.
    echo.
)

echo Starting Ally Backend (http://127.0.0.1:8000)...
start "Ally Backend" cmd /k "cd /d ""%ROOT%"" && python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000"

echo Starting Ally Dashboard (http://127.0.0.1:5173)...
start "Ally Dashboard" cmd /k "cd /d ""%ROOT%frontend"" && npm run dev -- --host 127.0.0.1 --port 5173"

echo.
echo [INFO] Optional hardware GSM bridge is NOT auto-started from ZIP downloads.
echo        Use http://127.0.0.1:8000/phone for zero-hardware browser testing.
echo        For Android USB ADB + Bluetooth HFP calls, see EVALUATOR_GUIDE.md.
echo.

timeout /t 4 >nul
start http://127.0.0.1:5173
echo Ally Backend and Dashboard launched!
