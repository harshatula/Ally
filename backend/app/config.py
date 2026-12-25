from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")


class Settings:
    app_name: str = "Ally"
    transport: str = os.getenv("TRANSPORT", "phone_link").strip().lower()

    # Speech (Sarvam AI — latest verified models: saaras:v4, bulbul:v3 / bulbul:v4-flash)
    sarvam_api_key: str = os.getenv("SARVAM_API_KEY", "").strip()
    sarvam_stt_model: str = os.getenv("SARVAM_STT_MODEL", "saaras:v4").strip()
    sarvam_stt_mode: str = os.getenv("SARVAM_STT_MODE", "codemix").strip()
    sarvam_tts_model: str = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3").strip()
    sarvam_tts_speaker: str = os.getenv("SARVAM_TTS_SPEAKER", "shubh").strip()

    # LLM
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    groq_api_key: str = os.getenv("GROQ_API_KEY", "").strip()
    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()

    # External data
    data_gov_api_key: str = os.getenv("DATA_GOV_API_KEY", "").strip()

    # Optional n8n automation webhook (non-blocking async side effects)
    n8n_webhook_url: str = os.getenv("N8N_WEBHOOK_URL", "").strip()
    n8n_webhook_secret: str = os.getenv("N8N_WEBHOOK_SECRET", "").strip()

    # Optional Google Sheets background mirror (SQLite remains primary DB)
    google_sheets_sync_enabled: bool = os.getenv("GOOGLE_SHEETS_SYNC_ENABLED", "0").strip() == "1"
    google_sheets_credentials_file: str = os.getenv("GOOGLE_SHEETS_CREDENTIALS_FILE", "").strip()
    google_sheets_spreadsheet_id: str = os.getenv("GOOGLE_SHEETS_SPREADSHEET_ID", "").strip()
    google_sheets_hash_salt: str = os.getenv("GOOGLE_SHEETS_HASH_SALT", "ally-sheets-v1").strip()

    # Database
    db_path: Path = Path(os.getenv("DB_PATH", str(ROOT_DIR / "backend" / "data_48.db")))

    # Audio bridge devices
    phone_link_input_device: str = os.getenv("PHONE_LINK_INPUT_DEVICE", "").strip()
    phone_link_output_device: str = os.getenv("PHONE_LINK_OUTPUT_DEVICE", "").strip()
    monitor_output_device: str = os.getenv("MONITOR_OUTPUT_DEVICE", "").strip()

    # Server
    host: str = os.getenv("HOST", "127.0.0.1")
    port: int = int(os.getenv("PORT", "8000"))
    cors_origins: list[str] = [
        o.strip()
        for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
        if o.strip()
    ]


settings = Settings()
