# Ally — Frontend Dashboard

> **Team TechForage · Aavishkaar 48-Hour Hackathon**

React + Vite + TypeScript + Tailwind CSS operations console for monitoring Ally calls, caller profiles, reminders, notes, escalation alerts, and audio bridge configuration.

## Views (`src/components/`)

- `LiveCallConsole.tsx` — Active call monitor, browser voice simulator, live transcripts, latency & provider indicators
- `CallersView.tsx` — Returning caller profiles, age/gender/language/mode, persistent memory summaries
- `TasksView.tsx` — Scheduled call-back reminders and voice notes
- `AlertsView.tsx` — Safety & human escalation queue (open/resolved)
- `BridgeSetupView.tsx` — Audio bridge setup checklist & device-mapping reference

## Commands

```powershell
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

Production type-check and build:

```powershell
npm run build
```

Backend API base defaults to `http://127.0.0.1:8000` (configure CORS via `CORS_ORIGINS` in root `.env`).
