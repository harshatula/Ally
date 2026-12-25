# Ally — Backend

> **Team TechForage · Aavishkaar 48-Hour Hackathon**

FastAPI API server, deterministic tool layer, SQLite memory store, real-time Gemini Live GSM bridges, and optional Google Sheets mirror.

## Key Modules (`backend/app/`)

| File | Purpose |
|---|---|
| `main.py` | FastAPI routes, `/phone` mobile UI, WebSocket `/ws/live`, non-blocking sync hooks |
| `config.py` | Environment configuration loaded from root `.env` |
| `db.py` | SQLite schema (`callers`, `calls`, `messages`, `notes`, `reminders`, `alerts`) + WAL mode |
| `modes.py` | Pluggable audience packs (`daily`, `elder`, `agri`, `shop`) + verified city coordinates |
| `tools.py` | Live clock, Open-Meteo weather/geocoding, notes, reminders, mandi prices, escalations, profile updates |
| `llm.py` | REST turn LLM orchestration (Gemini / Groq / local fallback) |
| `speech.py` | Sarvam (`saaras:v4` / `bulbul:v3`), Groq Whisper STT, and free `edge-tts` fallback |
| `sheets_sync.py` | Optional `gspread` background mirror (masked phones, hashed IDs, no GPS, `RAW` plain text, retry-safe) |
| `webhooks.py` | Optional async `n8n` webhook emitter |
| `scheduler.py` | Background reminder dispatch loop |
| `transports.py` | Pluggable `CallTransport` interface (`phone_link`, `simulator`, `cloud_sip`) |

## Bridges & Scripts (`backend/`)

- `adb_auto_call_v16_g38.py` — Primary GSM auto-answer bridge using **`gemini-3.8-live`** (`Aoede` voice, `thinking_config` omitted, `update_caller_profile` set to `BLOCKING`, `OUT[41]` stall watchdog, redacted caller logs).
- `adb_auto_call.py` — Baseline `v15` GSM bridge using `gemini-2.5-flash-native-audio-preview-12-2025`.
- `gemini_live_bridge.py` — Laptop mic/speaker or virtual-cable Gemini Live test bridge.
- `run_bridge.py` — Windows Phone Link 2-virtual-cable REST bridge.
- `step1_wav_loopback_test.py` — Standalone WAV playback diagnostic over Bluetooth HFP (`OUT[41]`/`IN[42]`) with no Gemini dependency.
- `export_to_sheets.py` — One-time idempotent SQLite → Google Sheets exporter (`--dry-run`, `--full-resync`).
- `phone_ui.html` — Zero-Bluetooth mobile web call interface served at `/phone`.

## Setup

```powershell
pip install -r backend/requirements.txt
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

## Optional Google Sheets Service Account Sync

1. Enable **Google Sheets API** in Google Cloud Console and create a **Service Account** JSON key.
2. Save the key to `secrets/google_sheets_key.json` (gitignored).
3. Share your spreadsheet with the service account's `client_email` as **Editor**.
4. Set `GOOGLE_SHEETS_SYNC_ENABLED=1`, `GOOGLE_SHEETS_CREDENTIALS_FILE`, `GOOGLE_SHEETS_SPREADSHEET_ID`, and `GOOGLE_SHEETS_HASH_SALT` in `.env`.
5. Run `python backend/export_to_sheets.py --dry-run`, then `python backend/export_to_sheets.py`.

All 6 tabs (`Callers`, `Calls`, `Messages`, `Reminders`, `Notes`, `Escalations`) are created automatically and deduplicated by DB ID. SQLite always stays the primary database, and live calls never block on Google.
