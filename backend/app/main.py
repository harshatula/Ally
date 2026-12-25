from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from typing import Any

from pathlib import Path
from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import db, llm, scheduler, sheets_sync, speech, webhooks
from .config import settings
from .modes import MODE_PACKS, resolve_coords
from .transports import get_transport


class ConnectionManager:
    def __init__(self) -> None:
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.append(ws)

    def disconnect(self, ws: WebSocket) -> None:
        if ws in self.active:
            self.active.remove(ws)

    async def broadcast(self, event: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        payload = json.dumps(event, ensure_ascii=False)
        for ws in list(self.active):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


manager = ConnectionManager()
stop_event = asyncio.Event()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    stop_event.clear()
    task = asyncio.create_task(scheduler.reminder_loop(manager.broadcast, stop_event))
    try:
        yield
    finally:
        stop_event.set()
        task.cancel()


app = FastAPI(title="Ally Voice Assistant API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CallerPayload(BaseModel):
    phone: str
    name: str | None = None
    age: int | None = None
    gender: str | None = None
    language: str = "te-IN"
    mode: str = "daily"
    location: str = "Hyderabad"
    memory_summary: str = ""
    onboarded: int = 1


class StartCallPayload(BaseModel):
    phone: str
    direction: str = "inbound"
    transport: str = "simulator"


class TurnPayload(BaseModel):
    call_id: int
    text: str
    with_tts: bool = True


class EndCallPayload(BaseModel):
    call_id: int


class NotePayload(BaseModel):
    caller_phone: str
    content: str
    category: str = "general"


class ReminderPayload(BaseModel):
    caller_phone: str
    message: str
    due_at: str


@app.get("/phone")
async def mobile_phone_ui() -> FileResponse:
    return FileResponse(Path(__file__).resolve().parents[1] / "phone_ui.html", media_type="text/html")


@app.get("/api/health")
async def health() -> dict[str, Any]:
    transport = get_transport()
    return {
        "app": settings.app_name,
        "status": "ok",
        "llm_provider": llm.active_llm_provider(),
        "stt_provider": speech.active_stt_provider(),
        "tts_provider": speech.active_tts_provider(),
        "sarvam_configured": speech.is_sarvam_configured(),
        "agmarknet_live": bool(settings.data_gov_api_key),
        "n8n_configured": bool(settings.n8n_webhook_url),
        "transport": transport.status(),
    }


@app.get("/api/modes")
async def modes() -> list[dict[str, Any]]:
    return list(MODE_PACKS.values())


@app.get("/api/callers")
async def list_callers() -> list[dict[str, Any]]:
    return db.list_callers()


@app.post("/api/callers")
async def save_caller(payload: CallerPayload) -> dict[str, Any]:
    lat, lon = resolve_coords(payload.location)
    patch: dict[str, Any] = {
        "phone": payload.phone,
        "language": payload.language,
        "mode": payload.mode,
        "location": payload.location,
        "lat": lat,
        "lon": lon,
        "onboarded": payload.onboarded,
    }
    if payload.name is not None:
        patch["name"] = payload.name
    if payload.age is not None:
        patch["age"] = payload.age
    if payload.gender is not None:
        patch["gender"] = payload.gender
    if payload.memory_summary:
        patch["memory_summary"] = payload.memory_summary
    caller = db.upsert_caller(patch)
    await manager.broadcast({"type": "caller_updated", "caller": caller})
    sheets_sync.enqueue_sync()
    return caller


@app.post("/api/calls/start")
async def start_call(payload: StartCallPayload) -> dict[str, Any]:
    caller = db.get_or_create_caller(payload.phone)
    call = db.start_call(payload.phone, direction=payload.direction, transport=payload.transport)

    if caller.get("onboarded"):
        name = caller.get("name") or "friend"
        if caller.get("language") == "te-IN":
            greeting = f"నమస్కారం {name}! నేను Ally. ఈరోజు మీకు ఎలా సహాయం చేయాలి?"
            greeting_en = f"Hello {name}! This is Ally. How can I help you today?"
        else:
            greeting = f"Hello {name}, this is Ally. How can I help you today?"
            greeting_en = greeting
    else:
        if caller.get("language") == "te-IN":
            greeting = "నమస్కారం, Ally కు స్వాగతం! మొదట మీ పేరు, వయసు, జెండర్ మరియు మీరు ఎక్కడ ఉంటారో చెప్పండి."
            greeting_en = "Welcome to Ally! To personalize your calls, may I know your name, age, gender, and location?"
        else:
            greeting = "Welcome to Ally! Since this is your first call, may I know your name, age, gender, and location?"
            greeting_en = greeting

    msg = db.add_message(call["id"], "assistant", greeting, greeting_en)
    tts = await speech.synthesize_speech(greeting, caller.get("language", "te-IN"))
    event = {"type": "call_started", "call": call, "caller": caller, "message": msg}
    await manager.broadcast(event)
    return {
        "call": call,
        "caller": caller,
        "message": msg,
        "tts": tts,
    }


@app.post("/api/calls/turn")
async def process_turn(payload: TurnPayload) -> dict[str, Any]:
    t0 = time.perf_counter()
    call = db.get_call(payload.call_id)
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")

    caller = db.get_or_create_caller(call["caller_phone"])
    recent = db.get_messages(payload.call_id)
    user_msg = db.add_message(payload.call_id, "user", payload.text.strip())
    await manager.broadcast({"type": "message", "call_id": payload.call_id, "message": user_msg})

    llm_out = await llm.generate_reply(payload.text.strip(), caller, recent)
    tts = (
        await speech.synthesize_speech(llm_out["reply"], caller.get("language", "te-IN"))
        if payload.with_tts
        else {"provider": "disabled", "audio_base64": None, "mime_type": None}
    )
    latency_ms = int((time.perf_counter() - t0) * 1000)

    ai_msg = db.add_message(
        payload.call_id,
        "assistant",
        llm_out["reply"],
        llm_out.get("translation_en", ""),
        tool_trace=llm_out.get("tool_trace", []),
        latency_ms=latency_ms,
    )
    updated_caller = db.get_or_create_caller(call["caller_phone"])
    await manager.broadcast(
        {
            "type": "message",
            "call_id": payload.call_id,
            "message": ai_msg,
            "caller": updated_caller,
            "provider": llm_out.get("provider"),
        }
    )
    sheets_sync.enqueue_sync()
    return {
        "user_message": user_msg,
        "assistant_message": ai_msg,
        "caller": updated_caller,
        "provider": llm_out.get("provider"),
        "latency_ms": latency_ms,
        "tts": tts,
    }


@app.post("/api/calls/audio-turn")
async def process_audio_turn(
    call_id: int = Form(...),
    audio: UploadFile = File(...),
) -> dict[str, Any]:
    call = db.get_call(call_id)
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")
    caller = db.get_or_create_caller(call["caller_phone"])
    raw = await audio.read()
    stt = await speech.transcribe_audio(raw, audio.filename or "audio.wav", caller.get("language", "te-IN"))
    if not stt.get("transcript"):
        return {"error": stt.get("error", "Could not transcribe audio"), "stt": stt}
    res = await process_turn(TurnPayload(call_id=call_id, text=stt["transcript"], with_tts=True))
    res["stt"] = stt
    return res


@app.post("/api/calls/end")
async def end_call(payload: EndCallPayload) -> dict[str, Any]:
    call = db.get_call(payload.call_id)
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")
    msgs = db.get_messages(payload.call_id)
    user_turns = [m["text"] for m in msgs if m["role"] == "user"]
    summary = (
        f"Call ({len(user_turns)} turns): " + "; ".join(t[:60] for t in user_turns[-3:])
        if user_turns
        else "Short call with no spoken requests."
    )
    ended = db.end_call(payload.call_id, summary)
    caller = db.get_or_create_caller(call["caller_phone"])
    if user_turns:
        db.upsert_caller({"phone": caller["phone"], "memory_summary": summary})
    await manager.broadcast({"type": "call_ended", "call": ended})
    webhooks.emit_event("call_ended", {"call": ended, "caller": caller, "summary": summary})
    sheets_sync.enqueue_sync()
    return {"call": ended, "summary": summary}


@app.get("/api/calls")
async def list_calls() -> list[dict[str, Any]]:
    return db.list_calls()


@app.get("/api/calls/{call_id}/messages")
async def call_messages(call_id: int) -> list[dict[str, Any]]:
    return db.get_messages(call_id)


@app.get("/api/notes")
async def get_notes(phone: str | None = None) -> list[dict[str, Any]]:
    return db.list_notes(phone)


@app.post("/api/notes")
async def create_note(payload: NotePayload) -> dict[str, Any]:
    note = db.add_note(payload.caller_phone, payload.content, payload.category)
    await manager.broadcast({"type": "note_created", "note": note})
    sheets_sync.enqueue_sync()
    return note


@app.delete("/api/notes/{note_id}")
async def remove_note(note_id: int) -> dict[str, Any]:
    ok = db.delete_note(note_id)
    return {"deleted": ok}


@app.get("/api/reminders")
async def get_reminders(phone: str | None = None) -> list[dict[str, Any]]:
    return db.list_reminders(phone)


@app.post("/api/reminders")
async def create_reminder(payload: ReminderPayload) -> dict[str, Any]:
    r = db.add_reminder(payload.caller_phone, payload.message, payload.due_at)
    await manager.broadcast({"type": "reminder_created", "reminder": r})
    webhooks.emit_event("reminder_created", {"reminder": r})
    sheets_sync.enqueue_sync()
    return r


@app.post("/api/reminders/{reminder_id}/trigger")
async def trigger_reminder_now(reminder_id: int) -> dict[str, Any]:
    r = db.mark_reminder_triggered(reminder_id)
    if not r:
        raise HTTPException(status_code=404, detail="Reminder not found")
    transport = get_transport()
    dispatch = await transport.initiate_outbound_call(r["caller_phone"], r["message"])
    call = db.start_call(r["caller_phone"], direction="outbound", transport=transport.name)
    msg = db.add_message(call["id"], "assistant", f"Reminder call: {r['message']}", r["message"])
    await manager.broadcast({"type": "reminder_triggered", "reminder": r, "call": call, "dispatch": dispatch})
    sheets_sync.enqueue_sync()
    return {"reminder": r, "call": call, "message": msg, "dispatch": dispatch}


@app.delete("/api/reminders/{reminder_id}")
async def remove_reminder(reminder_id: int) -> dict[str, Any]:
    return {"deleted": db.delete_reminder(reminder_id)}


@app.get("/api/alerts")
async def get_alerts() -> list[dict[str, Any]]:
    return db.list_alerts()


@app.post("/api/alerts/{alert_id}/resolve")
async def resolve_alert(alert_id: int) -> dict[str, Any]:
    alert = db.resolve_alert(alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    await manager.broadcast({"type": "alert_resolved", "alert": alert})
    sheets_sync.enqueue_sync()
    return alert


@app.websocket("/ws/live")
async def websocket_live(ws: WebSocket) -> None:
    await manager.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(ws)
