"""
Ally — Optional Non-Blocking Google Sheets Mirror (SQLite remains primary database).

Privacy & Safety Guarantees:
  - SQLite is ALWAYS the source of truth. Nothing in live calls ever waits on Google.
  - Service account key file path, spreadsheet ID, keys, emails, raw phone numbers,
    and caller transcript text are NEVER written to logs.
  - Phone numbers are masked (+91******3995) and replaced with a deterministic hashed
    caller_id (C-<12 hex>) so DB-ID deduplication works without exposing raw numbers.
  - Precise location (lat/lon) is NEVER synced. GPS-like coordinate strings inside the
    location text column are stripped automatically.
  - ALL writes use value_input_option="RAW" so caller text is stored strictly as plain
    text values — never evaluated as spreadsheet formulas (=, +, -, @, etc.).
  - Idempotent upsert keyed by database ID (caller_id for Callers; id for all others).
    Retries re-read column A before appending, preventing duplicates even after timeouts.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import settings

# Exact tab names & column definitions matching existing SQLite tables (minus lat/lon/raw phone)
TAB_SPECS: dict[str, dict[str, Any]] = {
    "Callers": {
        "table": "callers",
        "pk_col": "caller_id",
        "headers": [
            "caller_id", "phone_masked", "name", "age", "gender",
            "language", "mode", "location_city", "onboarded",
            "memory_summary", "metadata_json", "created_at", "updated_at",
        ],
    },
    "Calls": {
        "table": "calls",
        "pk_col": "id",
        "headers": [
            "id", "caller_id", "caller_phone_masked", "direction",
            "transport", "status", "started_at", "ended_at", "summary",
        ],
    },
    "Messages": {
        "table": "messages",
        "pk_col": "id",
        "headers": [
            "id", "call_id", "role", "text", "translation_en",
            "tool_trace_json", "latency_ms", "created_at",
        ],
    },
    "Reminders": {
        "table": "reminders",
        "pk_col": "id",
        "headers": [
            "id", "caller_id", "caller_phone_masked", "message",
            "due_at", "status", "created_at", "triggered_at",
        ],
    },
    "Notes": {
        "table": "notes",
        "pk_col": "id",
        "headers": [
            "id", "caller_id", "caller_phone_masked", "content",
            "category", "created_at",
        ],
    },
    "Escalations": {
        "table": "alerts",
        "pk_col": "id",
        "headers": [
            "id", "caller_id", "caller_phone_masked", "severity",
            "reason", "target_role", "status", "created_at", "resolved_at",
        ],
    },
}

BATCH_CHUNK_SIZE = 200
RETRY_BACKOFF_SECS = (5, 15, 45, 120, 300)
GPS_RE = re.compile(r"[-+]?\d{1,3}\.\d{3,}\s*[,/]\s*[-+]?\d{1,3}\.\d{3,}")

_worker_lock = threading.Lock()
_worker_started = False
_sync_event = threading.Event()
_sync_run_lock = threading.Lock()
_cached_spreadsheet: Any = None
_cached_backoff_attempt = 0
_initialized_tabs: set[tuple[int, str]] = set()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_configured() -> bool:
    if not settings.google_sheets_sync_enabled:
        return False
    cred_path = settings.google_sheets_credentials_file
    sheet_id = settings.google_sheets_spreadsheet_id
    return bool(cred_path and sheet_id and Path(cred_path).is_file())


def mask_phone(phone: str | None) -> str:
    """Mask phone numbers so only country prefix (if present) and last 4 digits remain."""
    raw = (phone or "").strip()
    if not raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if len(digits) <= 4:
        return "****"
    last4 = digits[-4:]
    if raw.startswith("+") and len(digits) > 10:
        cc_len = len(digits) - 10
        return f"+{digits[:cc_len]}{'*' * 6}{last4}"
    return f"{'*' * max(4, len(digits) - 4)}{last4}"


def caller_key(phone: str | None, salt: str | None = None) -> str:
    """Deterministic anonymized ID from phone number for idempotent deduplication."""
    norm = re.sub(r"\D", "", (phone or "").strip())
    use_salt = settings.google_sheets_hash_salt if salt is None else salt
    digest = hashlib.sha256(f"{use_salt}:{norm}".encode("utf-8")).hexdigest()[:12]
    return f"C-{digest}"


def sanitize_city(location: str | None) -> str:
    """Allow coarse city/district name only; drop anything that looks like GPS coordinates."""
    txt = (location or "").strip()
    if not txt or GPS_RE.search(txt):
        return ""
    return txt[:80]


def _plain(val: Any) -> str | int | float:
    """Return Sheets RAW-safe scalar value (strings stay literal plain text, never formulas)."""
    if val is None:
        return ""
    if isinstance(val, bool):
        return 1 if val else 0
    if isinstance(val, (int, float)):
        return val
    return str(val)


def _row_hash(values: list[Any]) -> str:
    payload = "\x1f".join(str(v) for v in values).encode("utf-8", errors="replace")
    return hashlib.sha256(payload).hexdigest()[:24]


def _safe_err(exc: Exception) -> str:
    """Sanitize error text so file paths, keys, emails, or spreadsheet IDs never leak."""
    code = ""
    resp = getattr(exc, "response", None)
    status = getattr(resp, "status_code", None)
    if status is not None:
        code = f" HTTP {status}"
    return f"{type(exc).__name__}{code}"


def _ensure_state_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sheets_sync_state (
            tab TEXT NOT NULL,
            row_id TEXT NOT NULL,
            row_hash TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL,
            PRIMARY KEY (tab, row_id)
        )
        """
    )
    conn.commit()


def _transform_row(tab: str, row: sqlite3.Row, salt: str | None = None) -> tuple[str, list[Any]]:
    d = dict(row)
    if tab == "Callers":
        cid = caller_key(d.get("phone"), salt=salt)
        vals = [
            cid,
            mask_phone(d.get("phone")),
            _plain(d.get("name")),
            _plain(d.get("age")),
            _plain(d.get("gender")),
            _plain(d.get("language")),
            _plain(d.get("mode")),
            sanitize_city(d.get("location")),
            _plain(d.get("onboarded")),
            _plain(d.get("memory_summary")),
            _plain(d.get("metadata_json")),
            _plain(d.get("created_at")),
            _plain(d.get("updated_at")),
        ]
        return cid, vals

    if tab == "Calls":
        rid = str(d["id"])
        vals = [
            int(d["id"]),
            caller_key(d.get("caller_phone"), salt=salt),
            mask_phone(d.get("caller_phone")),
            _plain(d.get("direction")),
            _plain(d.get("transport")),
            _plain(d.get("status")),
            _plain(d.get("started_at")),
            _plain(d.get("ended_at")),
            _plain(d.get("summary")),
        ]
        return rid, vals

    if tab == "Messages":
        rid = str(d["id"])
        vals = [
            int(d["id"]),
            _plain(d.get("call_id")),
            _plain(d.get("role")),
            _plain(d.get("text")),
            _plain(d.get("translation_en")),
            _plain(d.get("tool_trace_json")),
            _plain(d.get("latency_ms")),
            _plain(d.get("created_at")),
        ]
        return rid, vals

    if tab == "Reminders":
        rid = str(d["id"])
        vals = [
            int(d["id"]),
            caller_key(d.get("caller_phone"), salt=salt),
            mask_phone(d.get("caller_phone")),
            _plain(d.get("message")),
            _plain(d.get("due_at")),
            _plain(d.get("status")),
            _plain(d.get("created_at")),
            _plain(d.get("triggered_at")),
        ]
        return rid, vals

    if tab == "Notes":
        rid = str(d["id"])
        vals = [
            int(d["id"]),
            caller_key(d.get("caller_phone"), salt=salt),
            mask_phone(d.get("caller_phone")),
            _plain(d.get("content")),
            _plain(d.get("category")),
            _plain(d.get("created_at")),
        ]
        return rid, vals

    if tab == "Escalations":
        rid = str(d["id"])
        vals = [
            int(d["id"]),
            caller_key(d.get("caller_phone"), salt=salt),
            mask_phone(d.get("caller_phone")),
            _plain(d.get("severity")),
            _plain(d.get("reason")),
            _plain(d.get("target_role")),
            _plain(d.get("status")),
            _plain(d.get("created_at")),
            _plain(d.get("resolved_at")),
        ]
        return rid, vals

    raise ValueError(f"Unknown tab: {tab}")


def _read_table_rows(conn: sqlite3.Connection, table: str) -> list[sqlite3.Row]:
    if table == "callers":
        return conn.execute(
            "SELECT phone, name, age, gender, language, mode, location, onboarded, "
            "memory_summary, metadata_json, created_at, updated_at FROM callers ORDER BY created_at ASC"
        ).fetchall()
    return conn.execute(f"SELECT * FROM {table} ORDER BY id ASC").fetchall()


def _get_or_create_worksheet(spreadsheet: Any, title: str, col_count: int) -> Any:
    try:
        return spreadsheet.worksheet(title)
    except Exception as exc:
        if "WorksheetNotFound" not in type(exc).__name__:
            raise
        return spreadsheet.add_worksheet(title=title, rows=200, cols=max(col_count, 10))


def _connect_spreadsheet() -> Any:
    global _cached_spreadsheet
    if _cached_spreadsheet is not None:
        return _cached_spreadsheet
    import gspread
    from google.oauth2.service_account import Credentials

    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    creds = Credentials.from_service_account_file(settings.google_sheets_credentials_file, scopes=scopes)
    gc = gspread.authorize(creds)
    _cached_spreadsheet = gc.open_by_key(settings.google_sheets_spreadsheet_id)
    return _cached_spreadsheet


def _sync_tab(
    conn: sqlite3.Connection,
    spreadsheet: Any,
    tab: str,
    full_resync: bool = False,
    salt: str | None = None,
) -> dict[str, int]:
    spec = TAB_SPECS[tab]
    headers: list[str] = spec["headers"]
    db_rows = _read_table_rows(conn, spec["table"])

    existing_state = {
        r["row_id"]: (r["row_hash"], r["status"], int(r["attempts"]))
        for r in conn.execute(
            "SELECT row_id, row_hash, status, attempts FROM sheets_sync_state WHERE tab = ?",
            (tab,),
        ).fetchall()
    }

    dirty: list[tuple[str, list[Any], str, int]] = []
    for db_row in db_rows:
        rid, vals = _transform_row(tab, db_row, salt=salt)
        rh = _row_hash(vals)
        prev = existing_state.get(rid)
        if full_resync or prev is None or prev[0] != rh or prev[1] != "synced":
            attempts = prev[2] if prev else 0
            dirty.append((rid, vals, rh, attempts))

    tab_key = (id(spreadsheet), tab)
    if not dirty and not full_resync and tab_key in _initialized_tabs:
        return {"updated": 0, "appended": 0, "failed": 0, "skipped": len(db_rows)}

    ws = _get_or_create_worksheet(spreadsheet, tab, len(headers))

    # Ensure header row matches spec (RAW plain text) even when table is currently empty (e.g. Notes)
    header_now = ws.row_values(1)
    if header_now != headers:
        ws.update(values=[headers], range_name="A1", value_input_option="RAW")
    _initialized_tabs.add(tab_key)

    if not dirty:
        return {"updated": 0, "appended": 0, "failed": 0, "skipped": len(db_rows)}

    # Re-read column A from Sheet to deduplicate strictly by DB ID (safe after crashes/timeouts!)
    col_a = ws.col_values(1)
    id_to_row: dict[str, int] = {}
    for row_num, cell_val in enumerate(col_a[1:], start=2):
        key = str(cell_val).strip()
        if key and key not in id_to_row:
            id_to_row[key] = row_num

    to_update: list[tuple[int, str, list[Any], str]] = []
    to_append: list[tuple[str, list[Any], str]] = []
    for rid, vals, rh, _attempts in dirty:
        if rid in id_to_row:
            to_update.append((id_to_row[rid], rid, vals, rh))
        else:
            to_append.append((rid, vals, rh))

    updated = 0
    appended = 0
    failed = 0
    now = _utc_now()

    def _mark_synced(items: list[tuple[str, str]]) -> None:
        conn.executemany(
            """
            INSERT INTO sheets_sync_state (tab, row_id, row_hash, status, attempts, last_error, updated_at)
            VALUES (?, ?, ?, 'synced', 0, '', ?)
            ON CONFLICT(tab, row_id) DO UPDATE SET
                row_hash=excluded.row_hash, status='synced', attempts=0, last_error='', updated_at=excluded.updated_at
            """,
            [(tab, rid, rh, now) for rid, rh in items],
        )
        conn.commit()

    def _mark_pending(items: list[tuple[str, str, int]], err_text: str) -> None:
        conn.executemany(
            """
            INSERT INTO sheets_sync_state (tab, row_id, row_hash, status, attempts, last_error, updated_at)
            VALUES (?, ?, ?, 'pending', ?, ?, ?)
            ON CONFLICT(tab, row_id) DO UPDATE SET
                row_hash=excluded.row_hash, status='pending', attempts=excluded.attempts,
                last_error=excluded.last_error, updated_at=excluded.updated_at
            """,
            [(tab, rid, rh, att + 1, err_text, now) for rid, rh, att in items],
        )
        conn.commit()

    # Batch updates in chunks
    for i in range(0, len(to_update), BATCH_CHUNK_SIZE):
        chunk = to_update[i : i + BATCH_CHUNK_SIZE]
        data = [{"range": f"A{row_num}", "values": [vals]} for row_num, _rid, vals, _rh in chunk]
        try:
            ws.batch_update(data=data, value_input_option="RAW")
            _mark_synced([(rid, rh) for _rn, rid, _vals, rh in chunk])
            updated += len(chunk)
        except Exception as exc:
            err = _safe_err(exc)
            _mark_pending([(rid, rh, existing_state.get(rid, ("", "", 0))[2]) for _rn, rid, _v, rh in chunk], err)
            failed += len(chunk)

    # Batch appends in chunks
    for i in range(0, len(to_append), BATCH_CHUNK_SIZE):
        chunk = to_append[i : i + BATCH_CHUNK_SIZE]
        rows = [vals for _rid, vals, _rh in chunk]
        try:
            ws.append_rows(values=rows, value_input_option="RAW")
            _mark_synced([(rid, rh) for rid, _vals, rh in chunk])
            appended += len(chunk)
        except Exception as exc:
            err = _safe_err(exc)
            _mark_pending([(rid, rh, existing_state.get(rid, ("", "", 0))[2]) for rid, _v, rh in chunk], err)
            failed += len(chunk)

    return {
        "updated": updated,
        "appended": appended,
        "failed": failed,
        "skipped": len(db_rows) - len(dirty),
    }


def sync_all_now(
    db_path: Path | None = None,
    spreadsheet: Any = None,
    full_resync: bool = False,
    salt: str | None = None,
) -> dict[str, Any]:
    """Run an idempotent sync pass across all 6 tabs. Returns sanitized counts only."""
    with _sync_run_lock:
        target_db = db_path or settings.db_path
        conn = sqlite3.connect(str(target_db), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        try:
            _ensure_state_table(conn)
            ss = spreadsheet if spreadsheet is not None else _connect_spreadsheet()
            summary: dict[str, dict[str, int]] = {}
            total_failed = 0
            for tab in TAB_SPECS:
                res = _sync_tab(conn, ss, tab, full_resync=full_resync, salt=salt)
                summary[tab] = res
                total_failed += res["failed"]
            return {"ok": total_failed == 0, "tabs": summary, "failed_rows": total_failed}
        except Exception as exc:
            return {"ok": False, "error": _safe_err(exc), "tabs": {}, "failed_rows": -1}
        finally:
            conn.close()


def preview_export(db_path: Path | None = None, salt: str | None = None) -> dict[str, Any]:
    """Dry-run summary of sanitized rows and column headers (zero network calls)."""
    target_db = db_path or settings.db_path
    conn = sqlite3.connect(str(target_db), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        out: dict[str, Any] = {}
        for tab, spec in TAB_SPECS.items():
            rows = _read_table_rows(conn, spec["table"])
            out[tab] = {
                "source_table": spec["table"],
                "row_count": len(rows),
                "columns": spec["headers"],
            }
        return out
    finally:
        conn.close()


def _worker_loop() -> None:
    global _cached_backoff_attempt
    wait_timeout = 60.0
    while True:
        _sync_event.wait(timeout=wait_timeout)
        _sync_event.clear()
        if not is_configured():
            wait_timeout = 60.0
            continue
        # Tiny debounce so rapid back-to-back writes (user turn + AI turn) batch cleanly
        time.sleep(0.35)
        result = sync_all_now()
        if result.get("ok"):
            _cached_backoff_attempt = 0
            wait_timeout = 60.0
            totals = {
                t: f"+{v['appended']}/~{v['updated']}"
                for t, v in result.get("tabs", {}).items()
                if v["appended"] or v["updated"]
            }
            if totals:
                print(f"[SheetsSync] Synced {totals}", flush=True)
        else:
            delay = RETRY_BACKOFF_SECS[min(_cached_backoff_attempt, len(RETRY_BACKOFF_SECS) - 1)]
            _cached_backoff_attempt += 1
            wait_timeout = float(delay)
            err = result.get("error") or f"failed_rows={result.get('failed_rows')}"
            print(f"[SheetsSync] Deferred retry in {delay}s ({err})", flush=True)


def enqueue_sync() -> None:
    """Strictly non-blocking trigger for background Google Sheets sync. Never raises or waits."""
    try:
        if not is_configured():
            return
        global _worker_started
        if not _worker_started:
            with _worker_lock:
                if not _worker_started:
                    th = threading.Thread(target=_worker_loop, name="ally-sheets-sync", daemon=True)
                    th.start()
                    _worker_started = True
        _sync_event.set()
    except Exception:
        pass
