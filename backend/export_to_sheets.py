"""
One-time CLI export of Ally's existing SQLite history into Google Sheets.

Usage:
  1. Dry-run preview (no Google API calls, no secrets needed):
       python D:\\48\\backend\\export_to_sheets.py --dry-run

  2. Full idempotent export (safe to run multiple times — zero duplicates!):
       python D:\\48\\backend\\export_to_sheets.py

  3. Force re-check/update all rows against the Sheet:
       python D:\\48\\backend\\export_to_sheets.py --full-resync
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app import sheets_sync
from backend.app.config import settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Export Ally SQLite history to Google Sheets (masked, idempotent).")
    parser.add_argument("--dry-run", action="store_true", help="Print tab schemas & row counts without calling Google.")
    parser.add_argument("--full-resync", action="store_true", help="Re-check and update all rows by DB ID.")
    args = parser.parse_args()

    if args.dry_run:
        summary = sheets_sync.preview_export()
        print(json.dumps(summary, indent=2))
        return

    if not settings.google_sheets_credentials_file or not settings.google_sheets_spreadsheet_id:
        print(
            "[Export] Missing GOOGLE_SHEETS_CREDENTIALS_FILE or GOOGLE_SHEETS_SPREADSHEET_ID in d:\\48\\.env.",
            flush=True,
        )
        sys.exit(1)

    if not Path(settings.google_sheets_credentials_file).is_file():
        print("[Export] Credentials file path configured in .env was not found on disk.", flush=True)
        sys.exit(1)

    print("[Export] Starting idempotent Google Sheets export (RAW plain values, masked phones, no lat/lon)...", flush=True)
    res = sheets_sync.sync_all_now(full_resync=args.full_resync)
    print(json.dumps(res, indent=2))
    if not res.get("ok"):
        sys.exit(2)


if __name__ == "__main__":
    main()
