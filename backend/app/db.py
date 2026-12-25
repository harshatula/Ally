from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone, timedelta
from typing import Any

from .config import settings


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_conn() -> sqlite3.Connection:
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(settings.db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS callers (
                phone TEXT PRIMARY KEY,
                name TEXT,
                age INTEGER,
                gender TEXT,
                language TEXT NOT NULL DEFAULT 'te-IN',
                mode TEXT NOT NULL DEFAULT 'daily',
                location TEXT NOT NULL DEFAULT 'Hyderabad',
                lat REAL NOT NULL DEFAULT 17.3850,
                lon REAL NOT NULL DEFAULT 78.4867,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                onboarded INTEGER NOT NULL DEFAULT 0,
                memory_summary TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                caller_phone TEXT NOT NULL,
                direction TEXT NOT NULL DEFAULT 'inbound',
                transport TEXT NOT NULL DEFAULT 'simulator',
                status TEXT NOT NULL DEFAULT 'active',
                started_at TEXT NOT NULL,
                ended_at TEXT,
                summary TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (caller_phone) REFERENCES callers(phone) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                call_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                translation_en TEXT NOT NULL DEFAULT '',
                tool_trace_json TEXT NOT NULL DEFAULT '[]',
                latency_ms INTEGER,
                created_at TEXT NOT NULL,
                FOREIGN KEY (call_id) REFERENCES calls(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                caller_phone TEXT NOT NULL,
                content TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'general',
                created_at TEXT NOT NULL,
                FOREIGN KEY (caller_phone) REFERENCES callers(phone) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                caller_phone TEXT NOT NULL,
                message TEXT NOT NULL,
                due_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'scheduled',
                created_at TEXT NOT NULL,
                triggered_at TEXT,
                FOREIGN KEY (caller_phone) REFERENCES callers(phone) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                caller_phone TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'medium',
                reason TEXT NOT NULL,
                target_role TEXT NOT NULL DEFAULT 'admin',
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL,
                resolved_at TEXT,
                FOREIGN KEY (caller_phone) REFERENCES callers(phone) ON DELETE CASCADE
            );
            """
        )

        # Safe schema migration for existing databases
        cols = {row[1] for row in conn.execute("PRAGMA table_info(callers)").fetchall()}
        if "age" not in cols:
            conn.execute("ALTER TABLE callers ADD COLUMN age INTEGER")
        if "gender" not in cols:
            conn.execute("ALTER TABLE callers ADD COLUMN gender TEXT")

        # Seed real callers only if the database is empty
        count = conn.execute("SELECT COUNT(*) FROM callers").fetchone()[0]
        if count == 0:
            now = utc_now()
            # Neutral placeholder demo rows (seeded only when the DB is completely empty)
            real_callers = [
                (
                    "+919000000001",
                    "Demo Caller A",
                    20,
                    "female",
                    "te-IN",
                    "daily",
                    "Srikakulam",
                    18.2989,
                    83.89751,
                    json.dumps({}),
                    1,
                    "",
                    now,
                    now,
                ),
                (
                    "+919000000002",
                    "Demo Caller B",
                    20,
                    "male",
                    "en-IN",
                    "daily",
                    "Vizianagaram",
                    18.11692,
                    83.41148,
                    json.dumps({}),
                    1,
                    "",
                    now,
                    now,
                ),
            ]
            conn.executemany(
                """
                INSERT INTO callers
                (phone, name, age, gender, language, mode, location, lat, lon, metadata_json, onboarded, memory_summary, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                real_callers,
            )
            conn.commit()
    finally:
        conn.close()


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    if "metadata_json" in d:
        try:
            d["metadata"] = json.loads(d["metadata_json"] or "{}")
        except json.JSONDecodeError:
            d["metadata"] = {}
        del d["metadata_json"]
    if "tool_trace_json" in d:
        try:
            d["tool_trace"] = json.loads(d["tool_trace_json"] or "[]")
        except json.JSONDecodeError:
            d["tool_trace"] = []
        del d["tool_trace_json"]
    return d


def get_or_create_caller(phone: str) -> dict[str, Any]:
    phone = phone.strip()
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM callers WHERE phone = ?", (phone,)).fetchone()
        if row:
            return _row_to_dict(row)  # type: ignore[return-value]
        now = utc_now()
        conn.execute(
            """
            INSERT INTO callers (phone, name, language, mode, location, lat, lon, metadata_json, onboarded, memory_summary, created_at, updated_at)
            VALUES (?, NULL, 'te-IN', 'daily', 'Hyderabad', 17.3850, 78.4867, '{}', 0, '', ?, ?)
            """,
            (phone, now, now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM callers WHERE phone = ?", (phone,)).fetchone()
        return _row_to_dict(row)  # type: ignore[return-value]
    finally:
        conn.close()


def list_callers() -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        rows = conn.execute("SELECT * FROM callers ORDER BY updated_at DESC").fetchall()
        return [_row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        conn.close()


def upsert_caller(data: dict[str, Any]) -> dict[str, Any]:
    phone = data["phone"].strip()
    existing = get_or_create_caller(phone)
    now = utc_now()
    name = data.get("name", existing.get("name"))
    age = data.get("age", existing.get("age"))
    if age is not None and age != "":
        try:
            age = int(age)
        except (TypeError, ValueError):
            age = existing.get("age")
    gender = data.get("gender", existing.get("gender"))
    language = data.get("language", existing.get("language", "te-IN"))
    mode = data.get("mode", existing.get("mode", "daily"))
    location = data.get("location", existing.get("location", "Hyderabad"))
    lat = float(data.get("lat", existing.get("lat", 17.3850)))
    lon = float(data.get("lon", existing.get("lon", 78.4867)))
    metadata = data.get("metadata", existing.get("metadata", {}))
    onboarded = int(data.get("onboarded", existing.get("onboarded", 0)))
    memory_summary = data.get("memory_summary", existing.get("memory_summary", ""))

    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE callers
            SET name=?, age=?, gender=?, language=?, mode=?, location=?, lat=?, lon=?,
                metadata_json=?, onboarded=?, memory_summary=?, updated_at=?
            WHERE phone=?
            """,
            (
                name,
                age,
                gender,
                language,
                mode,
                location,
                lat,
                lon,
                json.dumps(metadata),
                onboarded,
                memory_summary,
                now,
                phone,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM callers WHERE phone = ?", (phone,)).fetchone()
        return _row_to_dict(row)  # type: ignore[return-value]
    finally:
        conn.close()


def start_call(caller_phone: str, direction: str = "inbound", transport: str = "simulator") -> dict[str, Any]:
    get_or_create_caller(caller_phone)
    now = utc_now()
    conn = get_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO calls (caller_phone, direction, transport, status, started_at)
            VALUES (?, ?, ?, 'active', ?)
            """,
            (caller_phone, direction, transport, now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_dict(row)  # type: ignore[return-value]
    finally:
        conn.close()


def end_call(call_id: int, summary: str = "") -> dict[str, Any] | None:
    now = utc_now()
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE calls SET status='ended', ended_at=?, summary=? WHERE id=?",
            (now, summary, call_id),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (call_id,)).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def get_call(call_id: int) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (call_id,)).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def list_calls(limit: int = 30) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT c.*, ca.name AS caller_name, ca.mode AS caller_mode, ca.language AS caller_language
            FROM calls c
            LEFT JOIN callers ca ON ca.phone = c.caller_phone
            ORDER BY c.started_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        conn.close()


def add_message(
    call_id: int,
    role: str,
    text: str,
    translation_en: str = "",
    tool_trace: list[dict[str, Any]] | None = None,
    latency_ms: int | None = None,
) -> dict[str, Any]:
    now = utc_now()
    conn = get_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO messages (call_id, role, text, translation_en, tool_trace_json, latency_ms, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (call_id, role, text, translation_en, json.dumps(tool_trace or []), latency_ms, now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM messages WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_dict(row)  # type: ignore[return-value]
    finally:
        conn.close()


def get_messages(call_id: int) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM messages WHERE call_id = ? ORDER BY id ASC", (call_id,)
        ).fetchall()
        return [_row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        conn.close()


def add_note(caller_phone: str, content: str, category: str = "general") -> dict[str, Any]:
    get_or_create_caller(caller_phone)
    now = utc_now()
    conn = get_conn()
    try:
        cur = conn.execute(
            "INSERT INTO notes (caller_phone, content, category, created_at) VALUES (?, ?, ?, ?)",
            (caller_phone, content.strip(), category, now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_dict(row)  # type: ignore[return-value]
    finally:
        conn.close()


def list_notes(caller_phone: str | None = None) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        if caller_phone:
            rows = conn.execute(
                "SELECT * FROM notes WHERE caller_phone = ? ORDER BY id DESC", (caller_phone,)
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT n.*, ca.name AS caller_name
                FROM notes n LEFT JOIN callers ca ON ca.phone = n.caller_phone
                ORDER BY n.id DESC
                """
            ).fetchall()
        return [_row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        conn.close()


def delete_note(note_id: int) -> bool:
    conn = get_conn()
    try:
        cur = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def add_reminder(caller_phone: str, message: str, due_at: str) -> dict[str, Any]:
    get_or_create_caller(caller_phone)
    now = utc_now()
    conn = get_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO reminders (caller_phone, message, due_at, status, created_at)
            VALUES (?, ?, ?, 'scheduled', ?)
            """,
            (caller_phone, message.strip(), due_at, now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM reminders WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_dict(row)  # type: ignore[return-value]
    finally:
        conn.close()


def list_reminders(caller_phone: str | None = None) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        if caller_phone:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE caller_phone = ? ORDER BY due_at ASC",
                (caller_phone,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT r.*, ca.name AS caller_name, ca.mode AS caller_mode
                FROM reminders r LEFT JOIN callers ca ON ca.phone = r.caller_phone
                ORDER BY r.due_at ASC
                """
            ).fetchall()
        return [_row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        conn.close()


def get_due_reminders() -> list[dict[str, Any]]:
    now = utc_now()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM reminders
            WHERE status = 'scheduled' AND due_at <= ?
            ORDER BY due_at ASC
            """,
            (now,),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        conn.close()


def mark_reminder_triggered(reminder_id: int) -> dict[str, Any] | None:
    now = utc_now()
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE reminders SET status='triggered', triggered_at=? WHERE id=?",
            (now, reminder_id),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def delete_reminder(reminder_id: int) -> bool:
    conn = get_conn()
    try:
        cur = conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def add_alert(
    caller_phone: str, reason: str, severity: str = "medium", target_role: str = "admin"
) -> dict[str, Any]:
    get_or_create_caller(caller_phone)
    now = utc_now()
    conn = get_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO alerts (caller_phone, severity, reason, target_role, status, created_at)
            VALUES (?, ?, ?, ?, 'open', ?)
            """,
            (caller_phone, severity, reason.strip(), target_role, now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM alerts WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_dict(row)  # type: ignore[return-value]
    finally:
        conn.close()


def list_alerts() -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT a.*, ca.name AS caller_name, ca.mode AS caller_mode
            FROM alerts a LEFT JOIN callers ca ON ca.phone = a.caller_phone
            ORDER BY CASE WHEN a.status = 'open' THEN 0 ELSE 1 END, a.id DESC
            """
        ).fetchall()
        return [_row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        conn.close()


def resolve_alert(alert_id: int) -> dict[str, Any] | None:
    now = utc_now()
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE alerts SET status='resolved', resolved_at=? WHERE id=?",
            (now, alert_id),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()
