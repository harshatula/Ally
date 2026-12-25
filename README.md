# Ally — Voice Assistant Inside Any Phone Call

> Built by **Team TechForage** at the **Aavishkaar 48-Hour Hackathon** (December 24–26, 2026).

> [!IMPORTANT]
> **Evaluator / ZIP Download Note — Please Read Before Running**
> - **No API keys are bundled** in this public repo (security practice). Copy `.env.example` → `.env` and add your own `GEMINI_API_KEY` for live AI replies (optional `GROQ_API_KEY` for Whisper STT on `/phone`).
> - **Evaluate on any laptop with zero hardware:** Run the **FastAPI Backend (`:8000`)**, **React Dashboard (`:5173`)**, and **`/phone` browser call simulator** — or double-click **`START_ALLY.bat`** on Windows (works from any extracted folder).
> - **Hardware Warning:** The live GSM auto-answer scripts (`backend/adb_auto_call_v16_g38.py` / `adb_auto_call.py`) require **Windows 10/11 + USB ADB Android phone + paired Bluetooth HFP/SCO** and will **not** run standalone from a ZIP.
> - **Optional integrations intentionally OFF by default** (`agmarknet_live: false`, `n8n_configured: false`, `GOOGLE_SHEETS_SYNC_ENABLED=0`) — see full setup & troubleshooting in **[`EVALUATOR_GUIDE.md`](EVALUATOR_GUIDE.md)**.

**Ally** turns an ordinary phone call into a bilingual, memory-aware voice assistant — **no app, no smart speaker, and no internet needed on the caller's side**.

A caller simply dials a phone number. Ally auto-answers, recognizes returning callers or gently onboards first-time callers (`name`, `age`, `gender`, `city`), remembers past conversations in SQLite, switches naturally between **Telugu & English** (including everyday Tenglish code-mixing), and executes deterministic real-world tools during the call.

---

## Key Capabilities

- **Bilingual Voice Conversations:** Natural **Telugu & English** (`te-IN` / `en-IN`) using **Gemini Live native audio** (`gemini-3.8-live` in `v16-g38` and `gemini-2.5-flash-native-audio-preview-12-2025` in `v15`), with zero separate STT→TTS hop on the live GSM path.
- **Persistent Call-to-Call Memory:** SQLite stores caller profiles, transcripts, notes, reminders, and escalation alerts. Returning callers are greeted by name; new callers are onboarded conversationally on their first call.
- **Pluggable Audience Modes** ([`backend/app/modes.py`](backend/app/modes.py)):
  - **Daily Home** — reminders, quick notes/lists, live clock, live weather
  - **Elder Care** — calm pacing, tablet reminders, family caregiver escalation
  - **Agri & Rural** — rain alerts, irrigation timing, farm notes, mandi prices, KVK escalation
  - **Small Shop** — voice stock notes, supplier follow-ups, daily task logs
- **Deterministic Tool Calling** ([`backend/app/tools.py`](backend/app/tools.py)):
  - Live system clock (`get_current_time`)
  - Live weather & India city geocoding via Open-Meteo (`get_weather`) — no API key required
  - Notes & call-back reminders (`save_note`, `read_notes`, `set_reminder`)
  - Commodity mandi prices (`get_mandi_price`) — live AGMARKNET when `DATA_GOV_API_KEY` is set, clearly labeled reference snapshot otherwise
  - Safety escalations (`escalate_to_human`) — logs high-priority dashboard alerts instead of guessing medical or pesticide dosages
- **Zero-Bluetooth Browser / Mobile Fallback:** Mobile web call interface served at `/phone` via FastAPI (+ optional Cloudflare HTTPS tunnel), using Gemini/Groq text reasoning, Groq Whisper STT backup, and free `edge-tts` neural voices.
- **Optional Non-Blocking Google Sheets Mirror:** Mirrors masked history (`Callers`, `Calls`, `Messages`, `Reminders`, `Notes`, `Escalations`) in a background daemon thread using `gspread` with `RAW` plain values, hashed caller IDs, no GPS coordinates, and retry-safe DB-ID deduplication.
- **Real-Time Operations Dashboard:** React + Vite + TypeScript dashboard showing live calls, callers, reminders, notes, escalation alerts, and bridge setup.

---

## Architecture

```mermaid
flowchart LR
    C[Caller Phone - GSM/VoLTE] --> P[Android Phone - USB ADB Control]
    P <-->|Bluetooth HFP/SCO 16 kHz| W[Windows WDM-KS / PortAudio]
    W <--> B[Python Live Bridge - adb_auto_call_v16_g38.py]
    B <-->|WebSocket Audio Stream| G[Gemini Live - gemini-3.8-live]
    G <--> T[Deterministic Tools - Open-Meteo, Clock, Notes, Alerts]
    B --> D[(SQLite Primary DB)]
    B -.->|Non-blocking Background Thread| S[Google Sheets Mirror - Optional]
    D --> A[FastAPI Backend :8000]
    A --> U[React Dashboard :5173 & /phone Fallback]
```

### Live Audio Pipeline (`backend/adb_auto_call_v16_g38.py`)
- **Upstream:** GSM/VoLTE → Motorola Android phone → Bluetooth HFP/SCO → Windows WDM-KS (`16 kHz`, mono, `int16`, `20 ms` / `320`-sample callbacks) → `1600`-byte (`50 ms`) batches → drop-oldest `asyncio.Queue(maxsize=150)` → half-duplex echo shield (`0x00` silence PCM while speaking + `150 ms` tail) → Gemini Live WebSocket.
- **Downstream:** Gemini Live (`24 kHz` mono `int16`, `Aoede` voice) → stateful 31-tap `6.8 kHz` Hamming sinc LPF `24 → 16 kHz` resampler → `0.45×` gain + `tanh` soft limiter → thread-safe circular ring buffer (`120 ms` prebuffer, `600 ms` re-prime) → WDM-KS → Bluetooth HFP/SCO → Caller.

---

## Repository Structure

```text
Ally/
├── README.md                           # Project overview & quick start (this file)
├── EVALUATOR_GUIDE.md                  # Step-by-step ZIP download guide, warnings & troubleshooting
├── START_ALLY.bat                      # Windows portable launcher (API + Dashboard, auto-copies .env)
├── .env.example                        # Environment variable template (no real secrets)
├── .gitignore                          # Excludes .env, secrets, DBs, audio dumps, binaries, drafts
├── backend/
│   ├── README.md                       # Backend API, bridges & audio pipeline docs
│   ├── adb_auto_call_v16_g38.py        # Primary GSM bridge (gemini-3.8-live, Aoede)
│   ├── adb_auto_call.py                # Stable baseline GSM bridge (v15, gemini-2.5-flash-native-audio)
│   ├── gemini_live_bridge.py           # Alternate laptop mic / virtual cable Gemini Live bridge
│   ├── run_bridge.py                   # Windows Phone Link virtual-cable bridge (REST turn mode)
│   ├── step1_wav_loopback_test.py      # Diagnostic WAV playback test over BT HFP OUT pin
│   ├── export_to_sheets.py             # One-time idempotent SQLite → Google Sheets exporter CLI
│   ├── phone_ui.html                   # Mobile-friendly HTTPS /phone call fallback UI
│   ├── requirements.txt                # Python dependencies
│   └── app/                            # FastAPI core (config, db, llm, speech, tools, modes, sheets_sync, webhooks, scheduler, transports, main)
├── frontend/
│   ├── README.md                       # Dashboard setup & views
│   └── src/                            # React + Vite + TypeScript dashboard
├── n8n/
│   ├── README.md                       # Optional async webhook setup & honest status
│   └── ally_workflow.json              # Importable n8n workflow template
├── docs/
│   ├── README.md                       # Presentation & evaluation notes
│   └── TechForage_Ally_Presentation.pptx
└── scripts/
    └── generate_ppt.py                 # Reproducible Times New Roman 6-slide PPTX generator
```

---

## Quick Start

### 1. Backend API
```powershell
pip install -r backend/requirements.txt
Copy-Item .env.example .env
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```
Open API health check at `http://127.0.0.1:8000/api/health`, or the zero-Bluetooth browser call page at `http://127.0.0.1:8000/phone`.

### 2. Frontend Dashboard
```powershell
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```
Open `http://127.0.0.1:5173`.

### 3. Live GSM Auto-Answer Bridge (Optional — Requires Android USB ADB + BT HFP)
1. Enable **USB Debugging** on your Android phone and verify `adb devices` lists it.
2. Pair the phone to your Windows PC over **Bluetooth Hands-Free (HFP)**.
3. Set `GEMINI_API_KEY` in `.env`.
4. Run:
   ```powershell
   python -u backend/adb_auto_call_v16_g38.py --owner "Your Name" --lang en-IN
   ```
   *(Or use `backend/adb_auto_call.py` for the `v15` `gemini-2.5-flash-native-audio-preview-12-2025` baseline.)*

### 4. One-Time Google Sheets Export (Optional)
```powershell
python backend/export_to_sheets.py --dry-run
python backend/export_to_sheets.py
```
See [`backend/README.md`](backend/README.md) for service-account setup.

---

## Integration Status (Honest Snapshot)

| Component | Status |
|---|---|
| FastAPI backend, SQLite memory, `/phone` UI & React dashboard | **Live & verified** |
| Open-Meteo live weather & India city geocoding | **Live (no key required)** |
| Gemini Live GSM bridge (`v16-g38` / `v15`) via ADB + BT HFP | **Live prototype** (depends on Windows BT HFP link) |
| Groq Whisper STT & `edge-tts` neural TTS fallback | **Configured for `/phone` & REST mode** |
| Google Sheets mirror (`gspread` + service account) | **Implemented & unit-tested** (activate with local key JSON) |
| AGMARKNET live mandi prices | **Sample reference unless `DATA_GOV_API_KEY` is set** |
| `n8n` async webhook workflow | **Optional template only (off by default)** |
| Live railway / stock / gold price APIs | **Not integrated** |

---

## Security & Privacy Notes

- `.env`, `secrets/`, `*.db`, `diag_audio/`, `backups/`, `*.wav`, and service-account JSON keys are excluded via [`.gitignore`](.gitignore).
- Seed rows in [`backend/app/db.py`](backend/app/db.py) and UI defaults use neutral placeholder numbers (`+919000000001` / `+919000000002`).
- The Google Sheets mirror masks phone numbers, replaces them with deterministic hashed IDs, omits `lat`/`lon`, and writes all strings with `value_input_option="RAW"` to block formula injection.

---

## Production Roadmap

- Replace the hackathon Android/Bluetooth HFP bridge with **cloud telephony** (e.g., **Exotel AgentStream** for TRAI-compliant Indian ExoPhones and raw PCM bidirectional WebSockets, or **Twilio Media Streams** for SIP/international numbers).
- Enable full-duplex barge-in (`server_content.interrupted` → instant ring-buffer clear) once carrier media legs are digitally separated.
- Add live Indian Railways and government AGMARKNET integrations behind deterministic tool wrappers.

---

## Team

- **Project:** Ally
- **Team:** TechForage
- **Event:** Aavishkaar 48-Hour Hackathon
