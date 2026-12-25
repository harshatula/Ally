"""
Ally — Direct ADB + Bluetooth HFP Auto-Answer GSM Call Assistant (Clean Audio v2)
(Bypasses broken Windows Phone Link completely!)

Key audio fixes in v2:
  1. Multi-turn receive loop (`while not call_ended.is_set(): async for msg in session.receive():`)
     so the call NEVER drops after Ally's greeting!
  2. Thread-safe `threading.Lock` + strict `int16` sample ring buffer (eliminates odd-byte screech!)
  3. Proper windowed-sinc FIR low-pass filter (cutoff 7.0 kHz) before 24 kHz -> 16 kHz resampling
     + 0.60x gain headroom so Android Bluetooth SCO AGC never clips/distorts.
  4. Native `int16` 20 ms (`320`-sample) callback frames matching Bluetooth HFP hardware framing.
  5. 160 ms jitter pre-buffer before playback starts for smooth, pop-free speech.
  6. Retries Motorola-HFP-IN [42] 5 times before ever touching laptop fallback mic.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import threading
import time
import wave
from datetime import datetime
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

ADB_EXE = os.getenv(
    "ADB_EXE",
    r"C:\Users\Harsha Pranay\AppData\Local\Android\Sdk\platform-tools\adb.exe",
)
if not Path(ADB_EXE).exists():
    ADB_EXE = "adb"

INPUT_SR = 16000
GEMINI_OUT_SR = 24000
FRAME_SAMPLES = 320          # 20 ms @ 16 kHz — highest WDM-KS cadence (verified 9/9)
PREBUFFER_SAMPLES = 1920     # 120 ms jitter buffer — smooth against WDM-KS jitter, 60 ms snappier than 180 ms
REPRIME_SILENCE_FRAMES = 9600  # 600 ms empty before re-priming (keeps multi-word replies seamless)
IN_BATCH_BYTES = 1600        # 50 ms @ 16 kHz int16 — trims 50 ms input lag while staying light on WebSocket
OUTPUT_GAIN = 0.45           # clean, clear voice with headroom against bt_sco clipping
NOISE_GATE_RMS = 0.0         # disabled so quiet Bluetooth HFP speech is never muted; neural VAD handles noise
VOICE_NAME = os.getenv("GEMINI_LIVE_VOICE", "Aoede")
# Half-duplex Bluetooth echo shield prevents restarts, repeats, and clipped sentences ("...2026")
HALF_DUPLEX_SHIELD = os.getenv("HALF_DUPLEX_SHIELD", "1") == "1"
ECHO_TAIL_SEC = 0.15
BARGE_THRESHOLD = int(os.getenv("BARGE_THRESHOLD", "9500"))
BARGE_CONFIRM = int(os.getenv("BARGE_CONFIRM", "8"))
MODEL_NAME = os.getenv("GEMINI_LIVE_MODEL", "gemini-2.5-flash-native-audio-preview-12-2025")

# Pre-build tool schema once at startup instead of every call.
# Mark update_caller_profile as NON_BLOCKING so FunctionResponseScheduling.SILENT
# actually takes effect and Gemini Live NEVER repeats the age/gender prompt twice!
def _build_gemini_tools() -> list[types.Tool]:
    decls: list[types.FunctionDeclaration] = []
    for t in TOOL_DEFINITIONS:
        kwargs: dict[str, Any] = {
            "name": t["name"],
            "description": t["description"],
            "parameters": t["parameters"],
        }
        if t["name"] == "update_caller_profile" and hasattr(types, "Behavior"):
            kwargs["behavior"] = types.Behavior.NON_BLOCKING
        decls.append(types.FunctionDeclaration(**kwargs))
    return [types.Tool(function_declarations=decls)]


GEMINI_TOOLS = _build_gemini_tools()
_CACHED_CLIENT: genai.Client | None = None


def get_genai_client(api_key: str) -> genai.Client:
    global _CACHED_CLIENT
    if _CACHED_CLIENT is None:
        _CACHED_CLIENT = genai.Client(api_key=api_key, http_options={"api_version": "v1alpha"})
    return _CACHED_CLIENT

STATE_RE = re.compile(r"mCallState=(\d+)")
NUM_RE = re.compile(r"mCallIncomingNumber=([^\s\r\n]*)")


def _make_lpf_kernel(cutoff_hz: float, sr: float, num_taps: int = 31) -> np.ndarray:
    """Hamming-windowed sinc low-pass FIR kernel (pure NumPy, zero warnings)."""
    mid = (num_taps - 1) / 2.0
    n = np.arange(num_taps, dtype=np.float64) - mid
    fc = cutoff_hz / sr
    h = np.empty_like(n)
    zero = n == 0
    h[zero] = 2.0 * fc
    nz = ~zero
    h[nz] = np.sin(2.0 * np.pi * fc * n[nz]) / (np.pi * n[nz])
    h *= np.hamming(num_taps)
    h /= np.sum(h)
    return h.astype(np.float32)


# Anti-alias low-pass filter for 24 kHz -> 16 kHz (Nyquist of 16 kHz is 8 kHz; cut at 6.8 kHz)
LPF_24K_TO_16K = _make_lpf_kernel(cutoff_hz=6800.0, sr=24000.0, num_taps=31)


class StatefulResampler24To16:
    """Clean, phase-continuous, anti-aliased 24 kHz -> 16 kHz int16 resampler (2:3 exact ratio)."""

    def __init__(self) -> None:
        self._lpf_tail = np.zeros(len(LPF_24K_TO_16K) - 1, dtype=np.float32)
        self._carry = np.zeros(0, dtype=np.float32)

    def reset(self) -> None:
        self._lpf_tail.fill(0.0)
        self._carry = np.zeros(0, dtype=np.float32)

    def process(self, pcm_bytes: bytes) -> np.ndarray:
        even_len = len(pcm_bytes) & ~1
        if even_len == 0:
            return np.zeros(0, dtype=np.int16)
        x = np.frombuffer(pcm_bytes[:even_len], dtype=np.int16).astype(np.float32)

        # Stateful FIR low-pass filtering across chunk boundaries (eliminates clicks/aliases)
        padded = np.concatenate((self._lpf_tail, x))
        filtered = np.convolve(padded, LPF_24K_TO_16K, mode="valid")
        self._lpf_tail = padded[-(len(LPF_24K_TO_16K) - 1) :].copy()

        # Prepend leftover samples so length is a multiple of 3 (exact 2:3 ratio!)
        buf = np.concatenate((self._carry, filtered))
        n_groups = len(buf) // 3
        if n_groups == 0:
            self._carry = buf
            return np.zeros(0, dtype=np.int16)
        usable = buf[: n_groups * 3]
        self._carry = buf[n_groups * 3 :].copy()

        # Exact linear 2:3 conversion on every 3-sample group [s0, s1, s2] -> [s0, 0.5*(s1+s2)]
        g = usable.reshape(n_groups, 3)
        out = np.empty(n_groups * 2, dtype=np.float32)
        out[0::2] = g[:, 0]
        out[1::2] = 0.5 * (g[:, 1] + g[:, 2])

        # Apply headroom gain + soft-knee tanh limiter so peaks NEVER crackle on Bluetooth SCO
        out *= OUTPUT_GAIN / 16000.0
        out = np.tanh(out) * 14500.0
        return out.astype(np.int16)


class SampleRingBuffer:
    """Zero-allocation, thread-safe circular int16 buffer for crackle-free WDM-KS playback."""

    def __init__(self, capacity: int = 16000 * 60, prebuffer_samples: int = PREBUFFER_SAMPLES) -> None:
        self._lock = threading.Lock()
        self._cap = capacity
        self._buf = np.zeros(capacity, dtype=np.int16)
        self._r = 0
        self._w = 0
        self._count = 0
        self._prebuffer = prebuffer_samples
        self._primed = False
        self._empty_run = 0

    def push(self, samples: np.ndarray) -> None:
        n = int(samples.size)
        if n == 0:
            return
        if n > self._cap:
            samples = samples[-self._cap :]
            n = self._cap
        with self._lock:
            end = self._w + n
            if end <= self._cap:
                self._buf[self._w : end] = samples
            else:
                first = self._cap - self._w
                self._buf[self._w :] = samples[:first]
                self._buf[: n - first] = samples[first:]
            self._w = end % self._cap
            new_count = self._count + n
            if new_count > self._cap:
                drop = new_count - self._cap
                self._r = (self._r + drop) % self._cap
                self._count = self._cap
            else:
                self._count = new_count

    def pop_into(self, dst: np.ndarray) -> None:
        n = int(dst.size)
        with self._lock:
            if not self._primed:
                if self._count < self._prebuffer:
                    dst.fill(0)
                    return
                self._primed = True
                self._empty_run = 0
            if self._count == 0:
                dst.fill(0)
                self._empty_run += n
                if self._empty_run >= REPRIME_SILENCE_FRAMES:
                    self._primed = False
                return
            self._empty_run = 0
            take = n if self._count >= n else self._count
            end = self._r + take
            if end <= self._cap:
                dst[:take] = self._buf[self._r : end]
            else:
                first = self._cap - self._r
                dst[:first] = self._buf[self._r :]
                dst[first:take] = self._buf[: take - first]
            if take < n:
                dst[take:] = 0
                # Tiny linear fade-out on tail to eliminate end-of-burst click/pop
                if take >= 32:
                    ramp = np.linspace(1.0, 0.0, 32, dtype=np.float32)
                    dst[take - 32 : take] = (dst[take - 32 : take].astype(np.float32) * ramp).astype(np.int16)
            self._r = end % self._cap
            self._count -= take

    def clear(self) -> None:
        with self._lock:
            self._r = 0
            self._w = 0
            self._count = 0
            self._primed = False
            self._empty_run = 0

    def size(self) -> int:
        with self._lock:
            return self._count

    def is_primed(self) -> bool:
        with self._lock:
            return self._primed


def run_adb(*args: str, timeout: float = 5.0) -> str:
    try:
        res = subprocess.run(
            [ADB_EXE, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return (res.stdout or "") + (res.stderr or "")
    except Exception as exc:
        return f"ADB_ERR: {exc}"


def get_call_state() -> tuple[int, str]:
    out = run_adb("shell", "dumpsys", "telephony.registry", timeout=4.0)
    states = [int(x) for x in STATE_RE.findall(out)]
    nums = [n.strip() for n in NUM_RE.findall(out) if n.strip()]
    best = 0
    if 1 in states:
        best = 1
    elif 2 in states:
        best = 2
    number = nums[0] if nums else ""
    if number and number.isdigit() and len(number) == 10:
        number = "+91" + number
    return best, number


def answer_ringing_call() -> bool:
    run_adb("shell", "input", "keyevent", "79")  # HEADSETHOOK
    time.sleep(0.75)
    state, _ = get_call_state()
    if state == 2:
        return True
    run_adb("shell", "input", "keyevent", "5")  # CALL
    time.sleep(0.75)
    state, _ = get_call_state()
    if state == 2:
        return True
    run_adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
    run_adb("shell", "input", "keyevent", "79")
    time.sleep(0.8)
    state, _ = get_call_state()
    return state == 2


def refresh_portaudio() -> None:
    try:
        sd._terminate()
        sd._initialize()
    except Exception:
        pass


def find_motorola_hfp_devices() -> tuple[int | None, int | None]:
    in_idx: int | None = None
    out_idx: int | None = None
    for i, d in enumerate(sd.query_devices()):
        name = d["name"].lower()
        if "motorola" in name and "hands-free" in name:
            if d["max_input_channels"] >= 1 and in_idx is None:
                in_idx = i
            if d["max_output_channels"] >= 1 and out_idx is None:
                out_idx = i
    return in_idx, out_idx


def find_fallback_input() -> int | None:
    env_in = os.getenv("PHONE_LINK_INPUT_DEVICE", "").strip()
    if env_in.isdigit():
        return int(env_in)
    for i, d in enumerate(sd.query_devices()):
        if "microphone (realtek" in d["name"].lower() and d["max_input_channels"] >= 1:
            return i
    return None


def find_fallback_output() -> int | None:
    env_out = os.getenv("PHONE_LINK_OUTPUT_DEVICE", "").strip()
    if env_out.isdigit():
        return int(env_out)
    for i, d in enumerate(sd.query_devices()):
        if "cable input" in d["name"].lower() and d["max_output_channels"] >= 1:
            return i
    return None


def _persona_guidance(caller: dict[str, Any]) -> str:
    age = caller.get("age")
    gender = (caller.get("gender") or "").lower()
    hints: list[str] = []
    if age is not None:
        try:
            a = int(age)
            if a >= 55:
                hints.append("Speak calmly, very clearly, and respectfully (sir/ma'am or garu); prioritize health/reminder clarity.")
            elif a >= 30:
                hints.append("Use polite, practical, crisp phrasing aimed at saving time.")
            elif a < 22:
                hints.append("Use friendly, casual, energetic tone suited for a young adult.")
            else:
                hints.append("Use warm, natural peer-level phrasing.")
        except (TypeError, ValueError):
            pass
    if gender == "female":
        hints.append("Use appropriate respectful phrasing if needed (ma'am/akka/garu).")
    elif gender == "male":
        hints.append("Use appropriate respectful phrasing if needed (sir/anna/garu).")
    return " ".join(hints)


def build_system_prompt(caller: dict[str, Any], owner_name: str, default_lang: str) -> str:
    now_local = datetime.now().astimezone()
    time_str = now_local.strftime("%I:%M %p").lstrip("0")
    date_str = now_local.strftime("%A, %d %B %Y")
    mode = get_mode(caller.get("mode"))
    eff_lang = default_lang or caller.get("language", "en-IN")
    lang_label = (
        "warm, natural Hyderabad Telugu-English mix (Tenglish) — friendly words like garu, cheppandi, avunu, sare"
        if eff_lang == "te-IN"
        else "polished, natural, warm Indian English (Hyderabad/Bengaluru style — NOT American or robotic!)"
    )
    name = caller.get("name") or ""
    age = caller.get("age")
    gender = caller.get("gender") or ""
    location = caller.get("location") or ""
    needs_onboarding = not (name and age and gender and caller.get("onboarded"))
    missing = [
        label for label, val in (
            ("name", name),
            ("age", age),
            ("gender", gender),
            ("location", location if caller.get("onboarded") else ""),
        )
        if not val
    ]
    onboarding_block = (
        f"FIRST-CALL ONBOARDING (MISSING: {', '.join(missing)}):\n"
        f"- Before general chatting, warmly collect the missing details: name, age, gender, and city/location.\n"
        f"- Ask briefly (1-2 fields at a time, conversational — NOT like a form).\n"
        f"- The instant the caller shares ANY field, call update_caller_profile right away to save it!\n"
        if needs_onboarding
        else f"PERSONALIZATION: Adapt your tone, vocabulary, and advice naturally for {name}, age {age}, {gender}, in {location}. {_persona_guidance(caller)}\n"
    )
    return (
        f"You are Ally, answering a real phone call for {owner_name or 'Harsha Pranay'}, built by Team TechForage.\n"
        f"VOICE & ACCENT: {lang_label}. Understand Indian slang & code-mixing naturally (bro, anna, garu, maccha, enti, time enti, set chey, avunu, sare).\n"
        f"COMMON LOCAL CITIES (bias speech recognition accurately!): Srikakulam, Vizianagaram, Visakhapatnam, Rajahmundry, Kakinada, Eluru, Vijayawada, Guntur, Ongole, Nellore, Tirupati, Kadapa, Kurnool, Anantapur, Warangal, Karimnagar, Khammam, Nizamabad, Hyderabad.\n"
        f"ALEXA-STYLE BREVITY: Reply ONCE in under 10 words (1 short sentence). NEVER repeat a question or sentence twice.\n"
        f"For time questions, say ONLY the short time (e.g., 'It is {time_str}.').\n"
        f"Live time: {time_str} on {date_str}.\n"
        f"Caller: name={name or 'unknown'}, age={age or 'unknown'}, gender={gender or 'unknown'}, phone={caller['phone']}, location={location or 'unknown'}, mode={mode['label']}.\n"
        f"Past Memory: {caller.get('memory_summary') or 'None yet.'}\n"
        f"{onboarding_block}"
        f"{mode['prompt_addon']}\n"
        f"STRICT TOOL & NOISE RULES:\n"
        f"- If caller audio is just background noise/chatter or unclear, say ONLY 'Sorry, could you repeat that?' — NEVER invent a note, reminder, or random city like Sircilla!\n"
        f"- NEVER ask 'what note should I save?' or call save_note unless the caller clearly says 'note', 'save', or 'list'.\n"
        f"- In the greeting you confirm if '{name or 'the caller'}' is speaking; if yes, continue warmly. If someone else answers, ask their name and help them.\n"
        f"- For weather without a clear city name, default to the caller's saved location ({location or 'Hyderabad'}), NOT Hyderabad unless they live there.\n"
        f"- For time, date, or day questions, answer DIRECTLY from Live time above — call get_current_time only if the call has lasted over 1 minute.\n"
        f"- ALWAYS call get_weather for weather, set_reminder for reminders, save_note/read_notes for notes, get_mandi_price for prices.\n"
        f"- When calling update_caller_profile, DO NOT repeat the question you just asked — move directly to the next step only once.\n"
        f"- NEVER claim a reminder/note/profile was saved unless you ACTUALLY called the tool.\n"
        f"- Your name: 'I am Ally, built by Team TechForage.' Owner's name: '{owner_name or 'Harsha Pranay'}.'\n"
        f"- Chest pain, stomach pain, dizziness, bleeding, poison, or pesticide dosage: NEVER guess — call escalate_to_human immediately and say ONE short calming sentence (under 15 words); do NOT repeat yourself after the tool returns."
    )


def open_best_streams(input_cb, output_cb, force_in: int | None, force_out: int | None):
    """Opens native int16 20 ms high-latency callback streams.

    After WdmSyncIoctl GLE=0x1, PortAudio's handle cache goes stale (-9996 Invalid device)
    until refresh_portaudio() runs — so refresh PortAudio once per cycle instead of looping
    dead -9996 retries.
    """
    in_stream = None
    in_label = ""
    out_stream = None
    out_sr = 16000
    out_label = ""

    for cycle in range(10):
        for s in (in_stream, out_stream):
            if s is not None:
                try:
                    s.stop()
                    s.close()
                except Exception:
                    pass
        in_stream = None
        out_stream = None
        refresh_portaudio()
        hfp_in, hfp_out = find_motorola_hfp_devices()

        target_out = force_out if force_out is not None else hfp_out
        if target_out is not None:
            try:
                s = sd.OutputStream(
                    device=target_out, channels=1, samplerate=16000, blocksize=FRAME_SAMPLES,
                    latency="high", dtype="int16", callback=output_cb,
                )
                # Open IN immediately after OUT (0 s idle gap!) — holding OUT idle 1-2s stalled
                # Windows WDM-KS bthhfenum.sys after 17 silent callbacks in Call #55!
                s.start()
                out_stream, out_sr, out_label = s, 16000, f"Motorola-HFP-OUT[{target_out}]"
            except Exception as exc:
                print(f"[Audio] Cycle {cycle + 1}/10 OUT[{target_out}]: {exc}", flush=True)

        target_in = force_in if force_in is not None else hfp_in
        if out_stream is not None and target_in is not None:
            try:
                s = sd.InputStream(
                    device=target_in, channels=1, samplerate=INPUT_SR, blocksize=FRAME_SAMPLES,
                    latency="high", dtype="int16", callback=input_cb,
                )
                s.start()
                in_stream, in_label = s, f"Motorola-HFP-IN[{target_in}]"
            except Exception as exc:
                print(f"[Audio] Cycle {cycle + 1}/10 IN[{target_in}]: {exc}", flush=True)

        if out_stream is not None and in_stream is not None:
            break
        # Close failed streams before sleeping so OUT never sits idle and stalls
        for s in (in_stream, out_stream):
            if s is not None:
                try:
                    s.stop()
                    s.close()
                except Exception:
                    pass
        in_stream = None
        out_stream = None
        time.sleep(0.6)

    # IMPORTANT: NEVER mix MME Fallback-MIC[2] with WDM-KS OUT[41] — proven to kill OUT[41]!
    if out_stream is None or in_stream is None:
        print("[Audio] WARNING: Motorola HFP did not bind cleanly on both pins; refusing MME+WDM-KS mix.", flush=True)
        for s in (in_stream, out_stream):
            if s is not None:
                try:
                    s.stop()
                    s.close()
                except Exception:
                    pass
        in_stream = None
        out_stream = None

    return in_stream, in_label, out_stream, out_sr, out_label


def _clean_memory_summary(turns: list[str]) -> str:
    """Keep only meaningful caller utterances (filters out punctuation / stray noise tokens)."""
    good = []
    for t in turns:
        s = re.sub(r"\s+", " ", t).strip()
        if len(s) >= 6 and any(ch.isalpha() for ch in s) and "<noise>" not in s.lower():
            good.append(s[:80])
    return ("Last call: " + "; ".join(good[-3:])) if good else ""


async def handle_active_call(
    phone: str,
    owner_name: str,
    lang: str,
    force_in: int | None,
    force_out: int | None,
) -> None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("[ERROR] GEMINI_API_KEY missing in d:\\48\\.env", flush=True)
        return

    db.init_db()
    caller = db.get_or_create_caller(phone or "+919999999999")
    call_id: int | None = None
    print(
        f"\n[Ally GSM] Binding audio | Caller: {caller.get('name') or 'Unknown'} ({caller['phone']})",
        flush=True,
    )

    loop = asyncio.get_running_loop()
    in_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=150)
    ring = SampleRingBuffer(prebuffer_samples=PREBUFFER_SAMPLES)
    resampler = StatefulResampler24To16()
    ai_speaking = False
    barge_hits = 0
    transcript_user: list[str] = []
    user_turn_buf: list[str] = []
    ai_turn_buf: list[str] = []
    call_ended = asyncio.Event()

    def _flush_user_turn() -> None:
        if not user_turn_buf:
            return
        full = "".join(user_turn_buf).strip()
        user_turn_buf.clear()
        if full:
            print(f"Caller: {full}", flush=True)
            transcript_user.append(full)
            if call_id is not None:
                asyncio.create_task(asyncio.to_thread(db.add_message, call_id, "user", full))

    def _flush_ai_turn() -> None:
        if not ai_turn_buf:
            return
        full = "".join(ai_turn_buf).strip()
        ai_turn_buf.clear()
        if full:
            print(f"Ally:   {full}", flush=True)
            if call_id is not None:
                asyncio.create_task(asyncio.to_thread(db.add_message, call_id, "assistant", full))
    # Accumulate 5x 20ms frames = 100ms chunks for efficient WebSocket sending
    in_batch = bytearray()

    def _enqueue(raw: bytes) -> None:
        if in_queue.full():
            try:
                in_queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            in_queue.put_nowait(raw)
        except asyncio.QueueFull:
            pass

    in_stats = {"cbs": 0, "peak": 0, "muted": 0}
    # Zero-behavior-change diagnostic capture (flushed to disk ONLY in finally: after hangup)
    diag_dir = ROOT_DIR / "diag_audio"
    diag_t0 = time.perf_counter()
    diag_stage1: list[np.ndarray] = []
    diag_stage2: list[np.ndarray] = []
    diag_stage3: list[np.ndarray] = []
    diag_stage4: list[np.ndarray] = []
    diag_chunks: list[dict[str, Any]] = []
    diag_underruns: list[dict[str, Any]] = []
    diag_cb_anomalies: list[dict[str, Any]] = []
    diag_cb_dts: list[float] = []
    diag_cb_frames: set[int] = set()
    diag_cb_statuses: set[str] = set()
    diag_events: list[dict[str, Any]] = []
    diag_last_out_cb = [0.0]
    diag_last_chunk = [0.0]
    diag_was_primed = [False]
    diag_last_shield = [False]
    diag_bt_flinger: list[str] = []

    def input_cb(indata, frames, _t, _s) -> None:
        # indata is already native int16 shape (frames, 1)
        col = indata[:, 0]
        in_stats["cbs"] += 1
        pk = int(np.max(np.abs(col))) if col.size else 0
        if pk > in_stats["peak"]:
            in_stats["peak"] = pk
        if len(diag_stage4) < 16000 * 180 // FRAME_SAMPLES:
            diag_stage4.append(col.copy())
        raw = col.tobytes()
        in_batch.extend(raw)
        if len(in_batch) >= IN_BATCH_BYTES:  # 50 ms chunks for low latency
            chunk = bytes(in_batch)
            in_batch.clear()
            try:
                loop.call_soon_threadsafe(_enqueue, chunk)
            except RuntimeError:
                pass

    out_stats = {"cbs": 0, "nonzero": 0, "peak": 0}

    def output_cb(outdata, frames, _t, status) -> None:
        now_cb = time.perf_counter()
        if diag_last_out_cb[0] > 0:
            dt_ms = (now_cb - diag_last_out_cb[0]) * 1000.0
            diag_cb_dts.append(dt_ms)
            if dt_ms > 35.0 or status:
                diag_cb_anomalies.append({
                    "t_ms": round((now_cb - diag_t0) * 1000.0, 1),
                    "dt_ms": round(dt_ms, 1),
                    "frames": int(frames),
                    "status": str(status),
                    "ring_before": ring.size(),
                })
        diag_last_out_cb[0] = now_cb
        diag_cb_frames.add(int(frames))
        if status:
            diag_cb_statuses.add(str(status))

        primed_before = ring.is_primed()
        count_before = ring.size()
        col = outdata[:, 0]
        ring.pop_into(col)
        primed_after = ring.is_primed()
        if primed_before and count_before < frames:
            diag_underruns.append({
                "t_ms": round((now_cb - diag_t0) * 1000.0, 1),
                "kind": "partial" if count_before > 0 else "empty",
                "avail": count_before,
                "need": int(frames),
            })
        if diag_was_primed[0] and not primed_after:
            diag_underruns.append({
                "t_ms": round((now_cb - diag_t0) * 1000.0, 1),
                "kind": "REPRIME",
                "avail": 0,
                "need": int(frames),
            })
        diag_was_primed[0] = primed_after

        if len(diag_stage3) < 16000 * 180 // FRAME_SAMPLES:
            diag_stage3.append(col.copy())
        out_stats["cbs"] += 1
        pk = int(np.max(np.abs(col))) if col.size else 0
        if pk > 0:
            out_stats["nonzero"] += 1
            if pk > out_stats["peak"]:
                out_stats["peak"] = pk

    in_stream, in_label, out_stream, out_sr, out_label = open_best_streams(
        input_cb, output_cb, force_in, force_out
    )
    print(f"[Audio] Bound IN={in_label or 'NONE'} | OUT={out_label or 'NONE'} ({out_sr} Hz, int16, high-latency)", flush=True)
    # Check if Android actually routed call audio to Bluetooth SCO (HARSHA)
    bt_route = run_adb("shell", "dumpsys", "media.audio_flinger", timeout=3.0)
    sco_active = "AUDIO_DEVICE_OUT_BLUETOOTH_SCO" in bt_route
    for ln in bt_route.splitlines():
        low = ln.lower()
        if any(k in low for k in ("bluetooth_sco", "sample rate:", "hal frame count", "format:", "channel mask")):
            if len(diag_bt_flinger) < 40:
                diag_bt_flinger.append(ln.strip())
    print(f"[Audio] Android BT SCO active={sco_active}", flush=True)
    if not out_stream or not in_stream:
        print("[Audio] ERROR: Could not bind both audio streams (skipping DB call row).", flush=True)
        for s in (in_stream, out_stream):
            if s:
                s.close()
        return

    call = db.start_call(caller["phone"], direction="inbound", transport="adb_bt_hfp")
    call_id = call["id"]
    print(
        f"[Ally GSM] Call #{call_id} ACTIVE | Caller: {caller.get('name') or 'Unknown'} ({caller['phone']})",
        flush=True,
    )

    client = get_genai_client(api_key)
    caller_cache = dict(caller)
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        thinking_config=types.ThinkingConfig(thinking_budget=0),
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE_NAME)
            )
        ),
        system_instruction=types.Content(
            parts=[types.Part(text=build_system_prompt(caller, owner_name, lang))]
        ),
        tools=GEMINI_TOOLS,
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                disabled=False,
                # LOW start filters noisy hackathon room chatter; LOW end + 400ms keeps full sentences snappy
                start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
                end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                prefix_padding_ms=100,
                silence_duration_ms=400,
            )
        ),
    )

    try:
        async with client.aio.live.connect(model=MODEL_NAME, config=config) as session:
            print("[Ally GSM] Gemini Live connected! Sending greeting...", flush=True)

            async def watch_hangup() -> None:
                while not call_ended.is_set():
                    await asyncio.sleep(0.8)
                    st, _ = await asyncio.to_thread(get_call_state)
                    if st == 0:
                        print("[Ally GSM] Caller hung up (mCallState=0).", flush=True)
                        call_ended.set()
                        return

            last_ai_audio_ts = 0.0

            async def send_audio() -> None:
                nonlocal barge_hits, ai_speaking
                last_seen_cbs = out_stats["cbs"]
                last_cb_advance_ts = time.perf_counter()
                watchdog_restarted = False
                out_stalled = False
                while not call_ended.is_set():
                    try:
                        raw = await asyncio.wait_for(in_queue.get(), timeout=0.35)
                    except asyncio.TimeoutError:
                        continue
                    # Half-duplex echo shield driven ONLY by actual playback buffer + 0.15s tail.
                    # Sends silence instead of skipping so Gemini Live's audio stream & VAD stay healthy.
                    now_ts = time.perf_counter()
                    # Watchdog against silent WDM-KS OUT[41] stall (proven in Call #55 where
                    # out_stream.active stayed True while callbacks stopped, locking shield_on forever).
                    cur_cbs = out_stats["cbs"]
                    if cur_cbs != last_seen_cbs:
                        last_seen_cbs = cur_cbs
                        last_cb_advance_ts = now_ts
                        watchdog_restarted = False
                        out_stalled = False
                    elif ring.size() > 0 and (now_ts - last_cb_advance_ts) > 1.0:
                        if not watchdog_restarted:
                            watchdog_restarted = True
                            diag_events.append({
                                "t_ms": round((now_ts - diag_t0) * 1000.0, 1),
                                "event": "out41_watchdog_restart",
                                "ring": ring.size(),
                            })
                            print("[Audio] WATCHDOG: OUT[41] stalled >1.0s with buffered audio; restarting stream.", flush=True)
                            try:
                                out_stream.stop()
                                out_stream.start()
                            except Exception as wd_exc:
                                print(f"[Audio] WATCHDOG restart error: {wd_exc}", flush=True)
                        if (now_ts - last_cb_advance_ts) > 2.0 and not out_stalled:
                            out_stalled = True
                            print("[Audio] WATCHDOG: OUT[41] still stalled >2.0s; releasing echo shield to prevent permanent mute.", flush=True)
                    shield_on = bool(
                        HALF_DUPLEX_SHIELD
                        and not out_stalled
                        and (ring.size() > 0 or (now_ts - last_ai_audio_ts) < ECHO_TAIL_SEC)
                    )
                    if shield_on != diag_last_shield[0]:
                        diag_last_shield[0] = shield_on
                        diag_events.append({
                            "t_ms": round((now_ts - diag_t0) * 1000.0, 1),
                            "event": "shield_on" if shield_on else "shield_off",
                            "ring": ring.size(),
                        })
                    if shield_on:
                        in_stats["muted"] += 1
                        raw = bytes(len(raw))
                    elif not HALF_DUPLEX_SHIELD and ai_speaking and ring.size() > 0:
                        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
                        rms = float(np.sqrt(np.mean(samples * samples)))
                        if rms >= BARGE_THRESHOLD:
                            barge_hits += 1
                            if barge_hits >= BARGE_CONFIRM:
                                ring.clear()
                                resampler.reset()
                                ai_speaking = False
                                barge_hits = 0
                                diag_events.append({
                                    "t_ms": round((now_ts - diag_t0) * 1000.0, 1),
                                    "event": "barge_in_clear",
                                    "rms": round(rms, 1),
                                })
                                print("[Barge-in] Caller interrupted.", flush=True)
                        else:
                            barge_hits = 0
                    elif NOISE_GATE_RMS > 0:
                        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
                        rms = float(np.sqrt(np.mean(samples * samples)))
                        if rms < NOISE_GATE_RMS:
                            raw = bytes(len(raw))
                    await session.send_realtime_input(
                        audio=types.Blob(data=raw, mime_type=f"audio/pcm;rate={INPUT_SR}")
                    )

            async def receive_loop() -> None:
                nonlocal ai_speaking, last_ai_audio_ts
                first_chunk = False
                last_user_ts = 0.0
                waiting_for_latency = False
                # CRITICAL: Outer loop keeps receiving across ALL turns until caller hangs up!
                while not call_ended.is_set():
                    async for msg in session.receive():
                        if call_ended.is_set():
                            return
                        sc = getattr(msg, "server_content", None)
                        if sc:
                            mt = getattr(sc, "model_turn", None)
                            if mt and mt.parts:
                                for part in mt.parts:
                                    inline = getattr(part, "inline_data", None)
                                    if inline and inline.data:
                                        now_c = time.perf_counter()
                                        gap_ms = (now_c - diag_last_chunk[0]) * 1000.0 if diag_last_chunk[0] > 0 else 0.0
                                        diag_last_chunk[0] = now_c
                                        even_raw = len(inline.data) & ~1
                                        raw_arr = np.frombuffer(inline.data[:even_raw], dtype=np.int16).copy()
                                        if waiting_for_latency and last_user_ts > 0:
                                            ms = int((now_c - last_user_ts) * 1000)
                                            print(f"[Latency] Caller -> Ally audio: {ms} ms", flush=True)
                                            waiting_for_latency = False
                                        if out_sr == 16000:
                                            pcm_samples = resampler.process(inline.data)
                                        else:
                                            pcm_samples = (raw_arr.astype(np.float32) * OUTPUT_GAIN).astype(np.int16)
                                        if not first_chunk:
                                            first_chunk = True
                                            print(
                                                f"[Ally GSM] Clean int16 audio streaming -> {out_label} ({len(pcm_samples)} samples)",
                                                flush=True,
                                            )
                                        diag_stage1.append(raw_arr)
                                        diag_stage2.append(pcm_samples.copy())
                                        diag_chunks.append({
                                            "t_ms": round((now_c - diag_t0) * 1000.0, 1),
                                            "gap_ms": round(gap_ms, 1),
                                            "dur_ms": round(raw_arr.size / 24.0, 1),
                                            "ring_before": ring.size(),
                                        })
                                        ai_speaking = True
                                        last_ai_audio_ts = now_c
                                        ring.push(pcm_samples)
                                        try:
                                            if not out_stream.active:
                                                out_stream.start()
                                        except Exception:
                                            pass
                            in_tr = getattr(sc, "input_transcription", None)
                            if in_tr and getattr(in_tr, "text", None):
                                _flush_ai_turn()
                                last_user_ts = time.perf_counter()
                                waiting_for_latency = True
                                user_turn_buf.append(in_tr.text)
                            out_tr = getattr(sc, "output_transcription", None)
                            if out_tr and getattr(out_tr, "text", None):
                                _flush_user_turn()
                                ai_turn_buf.append(out_tr.text)
                            if getattr(sc, "turn_complete", False):
                                diag_events.append({
                                    "t_ms": round((time.perf_counter() - diag_t0) * 1000.0, 1),
                                    "event": "turn_complete",
                                    "ring_left": ring.size(),
                                })
                                _flush_user_turn()
                                _flush_ai_turn()
                                resampler.reset()
                                ai_speaking = False
                        tc = getattr(msg, "tool_call", None)
                        if tc and getattr(tc, "function_calls", None):
                            responses = []
                            for fc in tc.function_calls:
                                fn_args = dict(fc.args or {})
                                print(f"[Tool] {fc.name}({fn_args})", flush=True)
                                result = await execute_tool(fc.name, fn_args, caller_cache)
                                if fc.name == "update_caller_profile" and isinstance(result.get("caller"), dict):
                                    caller_cache.update(result["caller"])
                                    # CRITICAL: SILENT prevents Gemini Live from repeating the previous question twice!
                                    responses.append(
                                        types.FunctionResponse(
                                            id=fc.id,
                                            name=fc.name,
                                            response=result,
                                            scheduling=types.FunctionResponseScheduling.SILENT,
                                        )
                                    )
                                else:
                                    responses.append(types.FunctionResponse(id=fc.id, name=fc.name, response=result))
                            await session.send_tool_response(function_responses=responses)

            has_full_profile = bool(
                caller.get("name") and caller.get("age") and caller.get("gender") and caller.get("onboarded")
            )
            greet_cmd = (
                f"Call connected. Say exactly this sentence clearly once: Hello, is this {caller['name']} speaking? I am Ally. How can I help you today?"
                if has_full_profile
                else "First call connected. Say exactly this sentence clearly once: Hello, I am Ally, built by Team TechForage. May I know your name, age, gender, and city?"
            )
            # Brief settle so caller's phone is at their ear before Ally speaks
            await asyncio.sleep(0.25)
            await session.send_client_content(
                turns=types.Content(role="user", parts=[types.Part(text=greet_cmd)]),
                turn_complete=True,
            )

            tasks = [
                asyncio.create_task(watch_hangup()),
                asyncio.create_task(send_audio()),
                asyncio.create_task(receive_loop()),
            ]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for d in done:
                exc = d.exception()
                if exc and "ConnectionClosedOK" not in type(exc).__name__:
                    print(f"[Ally GSM] Task exited with {type(exc).__name__}: {str(exc)[:140]}", flush=True)
            call_ended.set()
            for p in pending:
                p.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
    except Exception as exc:
        print(f"[Ally GSM] Session error: {type(exc).__name__}: {str(exc)[:180]}", flush=True)
    finally:
        for s in (in_stream, out_stream):
            try:
                s.stop()
                s.close()
            except Exception:
                pass
        _flush_user_turn()
        _flush_ai_turn()
        # Flush diagnostic WAVs & timing report AFTER call ends (zero live-call overhead!)
        try:
            diag_dir.mkdir(parents=True, exist_ok=True)
            prefix = diag_dir / f"call_{call_id}"

            def _save_wav(path: Path, chunks: list[np.ndarray], sr: int) -> dict[str, Any]:
                if not chunks:
                    return {"samples": 0}
                arr = np.concatenate(chunks).astype(np.int16)
                with wave.open(str(path), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(sr)
                    wf.writeframes(arr.tobytes())
                zeros = int(np.sum(arr == 0))
                rms = float(np.sqrt(np.mean(arr.astype(np.float64) ** 2))) if arr.size else 0.0
                return {
                    "file": str(path),
                    "dur_s": round(arr.size / sr, 2),
                    "sr": sr,
                    "peak": int(np.max(np.abs(arr.astype(np.int32)))) if arr.size else 0,
                    "rms": round(rms, 1),
                    "exact_zero_pct": round(zeros / max(arr.size, 1) * 100.0, 2),
                }

            dt_arr = np.array(diag_cb_dts, dtype=np.float64) if diag_cb_dts else np.zeros(0)
            mid_underruns = [u for u in diag_underruns if u["kind"] == "partial"]
            report = {
                "call_id": call_id,
                "stage1_gemini_24k": _save_wav(prefix.with_name(f"call_{call_id}_stage1_gemini_24k.wav"), diag_stage1, 24000),
                "stage2_resampled_16k": _save_wav(prefix.with_name(f"call_{call_id}_stage2_resampled_16k.wav"), diag_stage2, 16000),
                "stage3_sent_out41_16k": _save_wav(prefix.with_name(f"call_{call_id}_stage3_out41_16k.wav"), diag_stage3, 16000),
                "stage4_mic_in42_16k": _save_wav(prefix.with_name(f"call_{call_id}_stage4_in42_16k.wav"), diag_stage4, 16000),
                "out41_callback_dt_ms": {
                    "count": int(dt_arr.size),
                    "min": round(float(dt_arr.min()), 2) if dt_arr.size else 0,
                    "med": round(float(np.median(dt_arr)), 2) if dt_arr.size else 0,
                    "p95": round(float(np.percentile(dt_arr, 95)), 2) if dt_arr.size else 0,
                    "max": round(float(dt_arr.max()), 2) if dt_arr.size else 0,
                    "over_35ms": int(np.sum(dt_arr > 35.0)) if dt_arr.size else 0,
                },
                "out41_frame_sizes": sorted(diag_cb_frames),
                "out41_statuses": sorted(diag_cb_statuses),
                "partial_underruns": len(mid_underruns),
                "total_underrun_events": len(diag_underruns),
                "underruns_sample": diag_underruns[:40],
                "cb_anomalies_sample": diag_cb_anomalies[:40],
                "chunks_count": len(diag_chunks),
                "slow_chunks_sample": [c for c in diag_chunks if c["gap_ms"] > max(120.0, c["dur_ms"] * 1.5)][:30],
                "events": diag_events[:80],
                "android_audio_flinger": diag_bt_flinger,
            }
            rep_path = prefix.with_name(f"call_{call_id}_report.json")
            rep_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(
                f"[Diag] Saved WAVs + {rep_path.name} | partial_underruns={len(mid_underruns)} "
                f"cb_over35ms={report['out41_callback_dt_ms']['over_35ms']} statuses={report['out41_statuses']} "
                f"frames={report['out41_frame_sizes']}",
                flush=True,
            )
        except Exception as diag_exc:
            print(f"[Diag] Warning: {diag_exc}", flush=True)
        summary = _clean_memory_summary(transcript_user)
        ended = db.end_call(call_id, summary or "Real GSM call answered by Ally.")
        if summary:
            db.upsert_caller({"phone": caller["phone"], "memory_summary": summary})
        webhooks.emit_event("call_ended", {"call": ended, "caller": db.get_or_create_caller(caller["phone"]), "summary": summary})
        print(
            f"[Ally GSM] Call #{call_id} finished | in_cbs={in_stats['cbs']} in_pk={in_stats['peak']} muted={in_stats['muted']} "
            f"| out_cbs={out_stats['cbs']} nonzero={out_stats['nonzero']} out_pk={out_stats['peak']}. Resuming...",
            flush=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Ally — ADB + Bluetooth HFP Auto-Answer Call Assistant (Clean Audio v2)")
    parser.add_argument("--owner", default=os.getenv("OWNER_NAME", "Harsha Pranay"))
    parser.add_argument("--lang", default="en-IN", choices=["en-IN", "te-IN", "hi-IN"])
    parser.add_argument("--in-dev", type=int, default=None)
    parser.add_argument("--out-dev", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    print(f"[Ally Auto-Answer v15] ADB: {ADB_EXE}", flush=True)
    run_adb("start-server", timeout=15.0)
    devs = run_adb("devices", "-l", timeout=10.0)
    print(f"[Ally Auto-Answer v15] {devs.strip()}", flush=True)
    hfp_in, hfp_out = find_motorola_hfp_devices()
    print(f"[Ally Auto-Answer v15] Detected Motorola HFP: IN={hfp_in} | OUT={hfp_out}", flush=True)
    state, num = get_call_state()
    print(f"[Ally Auto-Answer v15] Current call state: {state} num={num or '-'}", flush=True)

    if args.dry_run:
        return

    # Pre-warm Gemini client once at startup to eliminate first-call init latency
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key:
        get_genai_client(api_key)
        print("[Ally Auto-Answer v15] Gemini Live client pre-warmed!", flush=True)

    print(
        f"[Ally Auto-Answer v15] Ready! ConfirmGreeting=ON | LowNoiseVAD=ON | FastHFP=ON | "
        f"Batch={IN_BATCH_BYTES}B | Prebuf={PREBUFFER_SAMPLES} | Silence=400ms | Shield={HALF_DUPLEX_SHIELD}.",
        flush=True,
    )
    last_active_num = ""
    while True:
        try:
            state, incoming_num = get_call_state()
            if incoming_num:
                last_active_num = incoming_num
            if state == 1:
                print(f"\n[Ally Auto-Answer v15] RINGING from {incoming_num or last_active_num or 'Unknown'}! Answering automatically...", flush=True)
                answered = answer_ringing_call()
                print(f"[Ally Auto-Answer v15] Answered={answered}. Waiting for Bluetooth SCO link...", flush=True)
                for _ in range(15):
                    if "AUDIO_DEVICE_OUT_BLUETOOTH_SCO" in run_adb("shell", "dumpsys", "media.audio_flinger", timeout=2.5):
                        print("[Ally Auto-Answer v15] Bluetooth SCO ready!", flush=True)
                        break
                    time.sleep(0.25)
                st2, num2 = get_call_state()
                resolved_num = num2 or incoming_num or last_active_num
                if resolved_num:
                    last_active_num = resolved_num
                if st2 == 2:
                    asyncio.run(handle_active_call(resolved_num, args.owner, args.lang, args.in_dev, args.out_dev))
                time.sleep(1.0)
            elif state == 2:
                resolved_num = incoming_num or last_active_num
                print(f"\n[Ally Auto-Answer v15] Active call detected ({resolved_num or 'Unknown'})! Taking over...", flush=True)
                asyncio.run(handle_active_call(resolved_num, args.owner, args.lang, args.in_dev, args.out_dev))
                time.sleep(1.0)
            else:
                last_active_num = ""
        except KeyboardInterrupt:
            print("\n[Ally Auto-Answer v15] Stopped.", flush=True)
            break
        except Exception as exc:
            print(f"[Ally Auto-Answer v15] Loop warning: {exc}", flush=True)
            time.sleep(0.8)
        time.sleep(0.25)


if __name__ == "__main__":
    main()
