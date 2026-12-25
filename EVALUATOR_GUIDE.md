# Evaluator Guide — Running Ally from Downloaded ZIP

Thank you for evaluating **Ally** by **Team TechForage** (Aavishkaar 48-Hour Hackathon).

> [!WARNING]
> **Read this before running:**
> 1. **API keys are NOT bundled** in this public repository for security. Copy `.env.example` to `.env` and add your own `GEMINI_API_KEY` (and optional `GROQ_API_KEY`) to enable live AI responses.
> 2. **The physical GSM auto-answer bridge (`adb_auto_call_v16_g38.py` / `adb_auto_call.py`) will NOT run standalone** from a ZIP without a **Windows 10/11 PC + USB-connected Android phone (USB Debugging / `adb`) + paired Bluetooth Hands-Free (HFP/SCO)**.
> 3. **Recommended way to evaluate on any laptop (zero extra hardware):** Run the **FastAPI Backend + React Dashboard + `/phone` browser UI** below.

---

## Option A — Recommended Zero-Hardware Run (~2 Minutes)

### Prerequisites
- **Python 3.11+** (`python --version`)
- **Node.js 18+** & `npm` (`node --version`)
- Extract the downloaded ZIP (e.g., `Ally-main/`) and open a terminal inside that folder.

### 1. Install Dependencies
```powershell
pip install -r backend/requirements.txt
cd frontend
npm install
cd ..
```

### 2. Create `.env`
```powershell
# Windows PowerShell
Copy-Item .env.example .env

# macOS / Linux
cp .env.example .env
```
Open `.env` and set:
- `GEMINI_API_KEY=<your_google_ai_studio_key>` *(required only for live AI replies)*
- `GROQ_API_KEY=<your_groq_key>` *(optional — enables Whisper STT on `/phone` and REST fallback)*

### 3. Start Backend & Dashboard
**Windows shortcut:** Double-click `START_ALLY.bat` (works from any extracted folder; auto-creates `.env` from `.env.example` if missing and does **not** launch the hardware-dependent GSM bridge).

**Or manually (Windows / macOS / Linux):**

Terminal 1 — FastAPI Backend:
```powershell
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Terminal 2 — React Dashboard:
```powershell
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

### 4. What to Open & Verify
| URL / Command | Expected Result | Needs API Key? |
|---|---|---|
| `http://127.0.0.1:8000/api/health` | JSON with `"app": "Ally", "status": "ok"` | **No** |
| `http://127.0.0.1:5173` | Operations Dashboard (Live Call Console, Callers, Reminders, Notes, Escalations) | **No** (UI works; live AI chat needs `GEMINI_API_KEY`) |
| `http://127.0.0.1:8000/phone` | Mobile-friendly zero-Bluetooth call simulator | **Yes** (`GEMINI_API_KEY`; optional `GROQ_API_KEY` for STT) |
| `python backend/export_to_sheets.py --dry-run` | Verifies masked, formula-safe Google Sheets export without touching Google | **No** |

*(SQLite database `backend/data_48.db` is created automatically on first backend startup with neutral placeholder demo profiles `+919000000001` / `+919000000002`.)*

---

## Expected Defaults That Are NOT Bugs

When calling `http://127.0.0.1:8000/api/health` on a fresh ZIP, these fields are intentionally `false` by default:
- `"agmarknet_live": false` — `DATA_GOV_API_KEY` is blank; mandi tool returns a clearly labeled `sample_reference` snapshot instead of fabricating live prices.
- `"sarvam_configured": false` — optional Sarvam key not required (`edge-tts` + Gemini Live handle voice).
- `"n8n_configured": false` — optional webhook automation template lives in `n8n/` (off by default).
- `GOOGLE_SHEETS_SYNC_ENABLED=0` — optional background Sheets mirror requires your own GCP service-account JSON at `secrets/google_sheets_key.json`.
- Live railway, stock, and gold-price APIs are **not** integrated in `main`.

---

## Option B — Full Live GSM Phone-Call Bridge (Hardware Required)

Only run this if you have:
1. **Windows 10/11** with PortAudio / WDM-KS Bluetooth HFP support.
2. **Android phone** connected over USB with **USB Debugging** enabled (`adb devices` must list the device).
3. Phone **paired to the PC over Bluetooth Hands-Free (HFP/SCO)** as an audio input/output device.
4. `GEMINI_API_KEY` set in `.env`.

Then run:
```powershell
python -u backend/adb_auto_call_v16_g38.py --owner "Your Name" --lang en-IN
```
*(Or use `backend/adb_auto_call.py` for the `v15` `gemini-2.5-flash-native-audio-preview-12-2025` baseline.)*

> **Hardware caveat:** Windows Bluetooth HFP/SCO device indices shift when headsets reconnect, and switching audio devices mid-call can trigger PortAudio `WdmSyncIoctl` host errors until HFP reconnects. The prototype targets a single active phone call at a time; cloud telephony (e.g., Exotel AgentStream) is planned for multi-call production scaling.

---

## Common Troubleshooting

| Symptom | Cause / Fix |
|---|---|
| `ModuleNotFoundError` (e.g., `google.genai`, `fastapi`, `gspread`) | Run `pip install -r backend/requirements.txt` in the active Python environment. |
| `START_ALLY.bat` closes or browser shows connection refused | Confirm both terminal windows stay open; run `python` & `npm` manually to read any error. |
| Dashboard loads, AI replies fail | `.env` is missing `GEMINI_API_KEY`. Copy `.env.example` → `.env`, add your key, and restart the backend. |
| `/phone` microphone blocked on another phone | Browsers require HTTPS for remote mic access; use `http://127.0.0.1:8000/phone` locally or expose via an HTTPS tunnel (e.g., Cloudflare Tunnel). |
| `adb_auto_call*.py` fails with `IN=NONE` / `WdmSyncIoctl` | No Android phone is connected via USB ADB + paired BT HFP/SCO. Use Option A instead for software evaluation. |
| Port `8000` or `5173` already in use | Stop the old process or pass `--port 8001` (and update `CORS_ORIGINS` / Vite config). |

---

## Privacy & Repository Hygiene

Personal call logs (`*.db`), `.env` keys, audio recordings (`*.wav`, `diag_audio/`), GCP service-account credentials (`secrets/`), and presentation drafts containing team contact details are intentionally excluded via [`.gitignore`](.gitignore).
