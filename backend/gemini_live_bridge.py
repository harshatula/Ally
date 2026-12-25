"""
Ally — Gemini Live Real-Time Voice Bridge (Telugu + English + Tool Calling + Barge-In)

Uses Google's Gemini Live Native Audio API so ONE API key handles:
  - Continuous 16 kHz microphone / Cable A input (with built-in server-side VAD)
  - Real-time Telugu / English ("Tenglish") reasoning & Ally tool execution
  - Instant 24 kHz natural speech output straight to Speaker / Cable B
  - RMS-based barge-in interruption (stops AI playback if caller talks over it)
  - Full logging to Ally's SQLite memory database (+ live dashboard + n8n webhook)

Usage:
  1. Test directly with your laptop mic & speakers (default devices):
       python backend/gemini_live_bridge.py --phone +919000000003

  2. List Windows audio device IDs (for Phone Link 2-cable mode):
       python backend/gemini_live_bridge.py --list

  3. Run on Phone Link virtual cables (Cable A Output -> --in-dev, Cable B Input -> --out-dev):
       python backend/gemini_live_bridge.py --phone +919876543210 --in-dev 1 --out-dev 15
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

load_dotenv(ROOT_DIR / ".env")

import sounddevice as sd
from google import genai
from google.genai import types

from backend.app import db, webhooks
from backend.app.modes import get_mode
from backend.app.tools import TOOL_DEFINITIONS, execute_tool

INPUT_SR = 16000    # Gemini Live expects 16 kHz 16-bit PCM mono input
OUTPUT_SR = 24000   # Gemini Live returns 24 kHz 16-bit PCM mono output
CHUNK_SAMPLES = 1600  # 100 ms chunks
BARGE_THRESHOLD = int(os.getenv("BARGE_THRESHOLD", "900"))
BARGE_CONFIRM = int(os.getenv("BARGE_CONFIRM", "3"))


def list_devices() -> None:
    print("\nAvailable Windows Audio Devices:")
    print("-" * 72)
    for idx, dev in enumerate(sd.query_devices()):
        io_info = f"in={dev['max_input_channels']} out={dev['max_output_channels']}"
        print(f"[{idx:2d}] {dev['name']}  ({io_info})")
    print("-" * 72)
    print("Leave --in-dev / --out-dev blank to test with your default mic & speaker.\n")


def build_system_prompt(caller: dict[str, Any], owner_name: str = "") -> str:
    from datetime import datetime
    now_local = datetime.now().astimezone()
    time_str = now_local.strftime("%I:%M %p").lstrip("0")
    date_str = now_local.strftime("%A, %d %B %Y")
    mode = get_mode(caller.get("mode"))
    lang = "Telugu-English mix (natural spoken Tenglish)" if caller.get("language") == "te-IN" else "clear Indian English"
    name = caller.get("name") or "unknown caller"
    owner_line = f"- Your owner / host is: {owner_name}\n" if owner_name else ""
    return (
        f"You are Ally, a warm, calm voice assistant inside a regular phone call, built by Team TechForage. "
        f"Speak naturally in {lang}. Keep every reply concise (1 to 2 short spoken sentences). "
        f"Never read markdown or bullet points aloud.\n\n"
        f"Current exact local time: {time_str} on {date_str}.\n"
        f"Caller Profile:\n"
        f"- Caller Name: {name}\n"
        f"- Phone: {caller['phone']}\n"
        f"{owner_line}"
        f"- Mode: {mode['label']}\n"
        f"- Location: {caller.get('location', 'Hyderabad')}\n"
        f"- Onboarded: {'yes' if caller.get('onboarded') else 'no'}\n"
        f"- Past Memory: {caller.get('memory_summary') or 'None yet.'}\n\n"
        f"{mode['prompt_addon']}\n\n"
        f"Always call get_current_time when asked for the exact time or date so it is 100% live.\n"
        f"If asked your name, say you are Ally built by Team TechForage. "
        f"If asked the owner's name, say {owner_name or 'your host from Team TechForage'}. "
        f"If asked the caller's own name and Caller Name is known, say it clearly; if unknown, politely ask their name and call update_caller_profile.\n"
        f"Always use the provided tools for reminders, notes, live weather, mandi prices, and safety escalation. "
        f"For chest pain, dizziness, bleeding, poison, or pesticide dosage requests, NEVER guess — "
        f"call escalate_to_human immediately and reassure the caller calmly."
    )


def build_gemini_tools() -> list[dict[str, Any]]:
    decls = [
        {
            "name": t["name"],
            "description": t["description"],
            "parameters": t["parameters"],
        }
        for t in TOOL_DEFINITIONS
    ]
    return [{"function_declarations": decls}]


async def run_live_call(
    phone: str,
    in_dev: int | None,
    out_dev: int | None,
    model_name: str,
    owner_name: str = "",
    speakerphone: bool = False,
) -> None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("ERROR: GEMINI_API_KEY is missing in d:\\48\\.env")
        sys.exit(1)

    db.init_db()
    caller = db.get_or_create_caller(phone)
    call = db.start_call(phone, direction="inbound", transport="gemini_live")
    call_id = call["id"]
    print(f"\n[Ally Live] Call #{call_id} started for {caller.get('name') or 'Unknown'} ({phone})")
    print(f"[Ally Live] Mode: {caller.get('mode')} | Lang: {caller.get('language')} | Model: {model_name}")
    print("[Ally Live] Speak naturally! Press Ctrl+C to hang up.\n")

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1alpha"})
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=types.Content(parts=[types.Part(text=build_system_prompt(caller, owner_name))]),
        tools=build_gemini_tools(),
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(disabled=False)
        ),
    )

    loop = asyncio.get_running_loop()
    in_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=100)
    out_buf = bytearray()
    out_lock = asyncio.Lock()
    ai_speaking = False
    barge_hits = 0
    transcript_user: list[str] = []
    transcript_ai: list[str] = []

    def _enqueue_audio(raw: bytes) -> None:
        if in_queue.full():
            try:
                in_queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            in_queue.put_nowait(raw)
        except asyncio.QueueFull:
            pass

    def input_cb(indata, frames, _time_info, _status) -> None:
        pcm = (np.clip(indata[:, 0], -1.0, 1.0) * 32767.0).astype(np.int16)
        raw = pcm.tobytes()
        try:
            loop.call_soon_threadsafe(_enqueue_audio, raw)
        except RuntimeError:
            pass

    def output_cb(outdata, frames, _time_info, _status) -> None:
        need_bytes = frames * 2
        if len(out_buf) >= need_bytes:
            chunk = bytes(out_buf[:need_bytes])
            del out_buf[:need_bytes]
            samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) / 32768.0
            outdata[:, 0] = samples
        else:
            avail = len(out_buf) // 2
            if avail > 0:
                chunk = bytes(out_buf[: avail * 2])
                del out_buf[: avail * 2]
                samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) / 32768.0
                outdata[:avail, 0] = samples
                outdata[avail:, 0] = 0.0
            else:
                outdata.fill(0.0)

    first_audio_logged = False
    try:
        while True:
            try:
                async with client.aio.live.connect(model=model_name, config=config) as session:
                    print("[Ally Live] Connected to Gemini Live WebSocket!", flush=True)
                    in_stream = sd.InputStream(
                        device=in_dev, channels=1, samplerate=INPUT_SR, blocksize=CHUNK_SAMPLES, dtype="float32", callback=input_cb
                    )
                    out_stream = sd.OutputStream(
                        device=out_dev, channels=1, samplerate=OUTPUT_SR, blocksize=2400, dtype="float32", callback=output_cb
                    )

                    with in_stream, out_stream:
                        last_ai_audio_ts = 0.0

                        async def send_audio() -> None:
                            nonlocal barge_hits, ai_speaking
                            loop_now = asyncio.get_running_loop()
                            while True:
                                raw = await in_queue.get()
                                # In speakerphone mode (laptop mic + laptop speakers), mute uplink
                                # while Ally is speaking (+0.4s tail) so Ally never hears itself.
                                if speakerphone and (ai_speaking or len(out_buf) > 0 or (loop_now.time() - last_ai_audio_ts) < 0.4):
                                    continue
                                if ai_speaking and len(out_buf) > 0:
                                    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
                                    rms = float(np.sqrt(np.mean(samples * samples)))
                                    if rms >= BARGE_THRESHOLD:
                                        barge_hits += 1
                                        if barge_hits >= BARGE_CONFIRM:
                                            async with out_lock:
                                                out_buf.clear()
                                            ai_speaking = False
                                            barge_hits = 0
                                            print("[Barge-in] Caller interrupted — cleared playback.", flush=True)
                                    else:
                                        barge_hits = 0
                                await session.send_realtime_input(
                                    audio=types.Blob(data=raw, mime_type=f"audio/pcm;rate={INPUT_SR}")
                                )

                        async def receive_loop() -> None:
                            nonlocal ai_speaking, first_audio_logged, last_ai_audio_ts
                            loop_now = asyncio.get_running_loop()
                            async for msg in session.receive():
                                sc = getattr(msg, "server_content", None)
                                if sc:
                                    model_turn = getattr(sc, "model_turn", None)
                                    if model_turn and model_turn.parts:
                                        for part in model_turn.parts:
                                            inline = getattr(part, "inline_data", None)
                                            if inline and inline.data:
                                                if not first_audio_logged:
                                                    first_audio_logged = True
                                                    print(f"[Ally Live] Audio flowing to output device [{out_dev}] ({len(inline.data)} bytes)!", flush=True)
                                                ai_speaking = True
                                                last_ai_audio_ts = loop_now.time()
                                                async with out_lock:
                                                    out_buf.extend(inline.data)
                                    in_tr = getattr(sc, "input_transcription", None)
                                    if in_tr and getattr(in_tr, "text", None):
                                        print(f"Caller: {in_tr.text}", flush=True)
                                        transcript_user.append(in_tr.text)
                                        db.add_message(call_id, "user", in_tr.text)
                                    out_tr = getattr(sc, "output_transcription", None)
                                    if out_tr and getattr(out_tr, "text", None):
                                        print(f"Ally:   {out_tr.text}", flush=True)
                                        transcript_ai.append(out_tr.text)
                                        db.add_message(call_id, "assistant", out_tr.text)
                                    if getattr(sc, "turn_complete", False):
                                        ai_speaking = False

                                tc = getattr(msg, "tool_call", None)
                                if tc and getattr(tc, "function_calls", None):
                                    responses = []
                                    current_caller = db.get_or_create_caller(phone)
                                    for fc in tc.function_calls:
                                        fn_name = fc.name
                                        fn_args = dict(fc.args or {})
                                        print(f"[Tool] {fn_name}({fn_args})", flush=True)
                                        result = await execute_tool(fn_name, fn_args, current_caller)
                                        responses.append(
                                            types.FunctionResponse(
                                                id=fc.id,
                                                name=fn_name,
                                                response=result,
                                            )
                                        )
                                    await session.send_tool_response(function_responses=responses)

                        # Prompt Ally to greet the caller warmly first
                        await session.send_client_content(
                            turns=types.Content(
                                role="user",
                                parts=[types.Part(text="The call has just connected. Greet the caller warmly in 1 short sentence.")],
                            ),
                            turn_complete=True,
                        )

                        await asyncio.gather(send_audio(), receive_loop())
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[Ally Live] Reconnecting after {type(exc).__name__}: {str(exc)[:120]}", flush=True)
                await asyncio.sleep(1.0)
    except KeyboardInterrupt:
        print("\n[Ally Live] Call ended by user.")
    finally:
        summary = (
            "Live call: " + "; ".join(t.strip()[:60] for t in transcript_user[-3:])
            if transcript_user
            else "Live voice call session ended."
        )
        ended = db.end_call(call_id, summary)
        updated_caller = db.get_or_create_caller(phone)
        if transcript_user:
            db.upsert_caller({"phone": phone, "memory_summary": summary})
        webhooks.emit_event("call_ended", {"call": ended, "caller": updated_caller, "summary": summary})
        print(f"[Ally Live] Saved call #{call_id} summary to SQLite memory.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ally — Gemini Live Real-Time Voice Bridge")
    parser.add_argument("--list", action="store_true", help="List available audio devices")
    parser.add_argument("--phone", default="+919000000003", help="Caller phone number")
    parser.add_argument("--in-dev", type=int, default=None, help="Input device ID (Cable A Output for Phone Link)")
    parser.add_argument("--out-dev", type=int, default=None, help="Output device ID (Cable B Input for Phone Link)")
    parser.add_argument(
        "--model",
        default=os.getenv("GEMINI_LIVE_MODEL", "gemini-2.5-flash-native-audio-preview-12-2025"),
        help="Gemini Live model ID",
    )
    parser.add_argument(
        "--owner",
        default=os.getenv("OWNER_NAME", ""),
        help="Your name (so Ally knows your name when asked)",
    )
    parser.add_argument(
        "--lang",
        default="",
        help="Override language: en-IN or te-IN",
    )
    parser.add_argument(
        "--speakerphone",
        action="store_true",
        help="Echo-safe mode for using laptop mic + laptop speakers directly",
    )
    args = parser.parse_args()

    if args.list:
        list_devices()
        return

    if args.lang in ("en-IN", "te-IN", "hi-IN"):
        db.init_db()
        db.upsert_caller({"phone": args.phone, "language": args.lang})

    in_dev = args.in_dev
    if in_dev is None and os.getenv("PHONE_LINK_INPUT_DEVICE", "").strip():
        in_dev = int(os.getenv("PHONE_LINK_INPUT_DEVICE").strip())
    out_dev = args.out_dev
    if out_dev is None and os.getenv("PHONE_LINK_OUTPUT_DEVICE", "").strip():
        out_dev = int(os.getenv("PHONE_LINK_OUTPUT_DEVICE").strip())

    asyncio.run(run_live_call(args.phone, in_dev, out_dev, args.model, args.owner, args.speakerphone))


if __name__ == "__main__":
    main()
