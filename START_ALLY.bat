@echo off
title Ally Launcher - Team TechForage
cd /d d:\48

echo Starting Ally Backend (port 8000)...
start "Ally Backend" cmd /k "python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000"

echo Starting Ally Dashboard (port 5173)...
start "Ally Dashboard" cmd /k "cd /d d:\48\frontend && npm run dev -- --host 127.0.0.1 --port 5173"

echo Starting Ally Auto-Answer GSM Bridge...
start "Ally Auto-Answer" cmd /k "python -u d:\48\backend\adb_auto_call.py --owner ""Harsha Pranay"" --lang en-IN"

if exist d:\48\scripts\cloudflared.exe (
    echo Starting Cloudflare HTTPS Tunnel for /phone fallback...
    start "Ally HTTPS Tunnel" cmd /k "d:\48\scripts\cloudflared.exe tunnel --url http://127.0.0.1:8000 --no-autoupdate"
)

timeout /t 3 >nul
start http://127.0.0.1:5173
echo Ally is ready!
