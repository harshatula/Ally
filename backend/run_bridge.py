"""
48 — Windows Phone Link Audio Bridge (2 Virtual Cables)

Routes a real cellular call from Windows Phone Link into the 48 FastAPI voice core:
  Caller -> Phone Link (Playback: Cable A Input)
         -> Python reads Cable A Output (VAD detects end of speech)
         -> POST /api/calls/audio-turn (Sarvam STT -> LLM + Tools -> Sarvam TTS)
         -> Python plays WAV into Cable B Input
         -> Phone Link (Recording: Cable B Output) -> Caller

Usage:
  1. List audio devices:
       python backend/run_bridge.py --list
  2. Set PHONE_LINK_INPUT_DEVICE and PHONE_LINK_OUTPUT_DEVICE in .env
     (or pass --in <id> --out <id>)
  3. Start bridge when a call is active on Phone Link:
       python backend/run_bridge.py --phone +919876543210
"""

from __future__ import annotations

import argparse
import base64
import io
import os
import sys
import time
import wave
from pathlib import Path

import httpx
import numpy as np
from dotenv import load_dotenv

try:
    import sounddevice as sd
except ImportError:
    sd = None  # type: ignore[assignment]

ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")

SAMPLE_RATE = 16000
BLOCK_SECONDS = 0.1
BLOCK_SIZE = int(SAMPLE_RATE * BLOCK_SECONDS)
ENERGY_THRESHOLD = 0.015
SILENCE_BLOCKS_TO_SEND = 12  # ~1.2s pause ends caller turn
MIN_SPEECH_BLOCKS = 4        # ignore tiny clicks/noise


def list_devices() -> None:
    if sd is None:
        print("ERROR: sounddevice is not installed. Run: pip install sounddevice")
        sys.exit(1)
    print("\nAvailable Windows Audio Devices:")
    print("-" * 70)
    for idx, dev in enumerate(sd.query_devices()):
        io_info = f"in={dev['max_input_channels']} out={dev['max_output_channels']}"
        print(f"[{idx:2d}] {dev['name']}  ({io_info})")
    print("-" * 70)
    print("Cable A Output (caller -> AI)  => PHONE_LINK_INPUT_DEVICE")
    print("Cable B Input  (AI -> caller)  => PHONE_LINK_OUTPUT_DEVICE\n")


def pcm_to_wav_bytes(samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> bytes:
    pcm16 = np.clip(samples, -1.0, 1.0)
    pcm16 = (pcm16 * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def play_wav_b64(wav_b64: str, output_device: int, monitor_device: int | None = None) -> None:
    if sd is None:
        return
    raw = base64.b64decode(wav_b64)
    with wave.open(io.BytesIO(raw), "rb") as wf:
        sr = wf.getframerate()
        nch = wf.getnchannels()
        frames = wf.readframes(wf.getnframes())
    audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    if nch > 1:
        audio = audio.reshape(-1, nch)[:, 0]
    sd.play(audio, samplerate=sr, device=output_device, blocking=True)
    if monitor_device is not None and monitor_device != output_device:
        try:
            sd.play(audio, samplerate=sr, device=monitor_device, blocking=False)
        except Exception:
            pass


def run_bridge(api_base: str, phone: str, in_dev: int, out_dev: int, monitor_dev: int | None) -> None:
    if sd is None:
        print("ERROR: sounddevice is not installed. Run: pip install sounddevice")
        sys.exit(1)

    client = httpx.Client(timeout=30.0)
    print(f"Starting call session for {phone} on {api_base} ...")
    start_resp = client.post(
        f"{api_base}/api/calls/start",
        json={"phone": phone, "direction": "inbound", "transport": "phone_link"},
    )
    start_resp.raise_for_status()
    data = start_resp.json()
    call_id = data["call"]["id"]
    print(f"Call session #{call_id} active. Greeting: {data['message']['text']}")

    tts_b64 = (data.get("tts") or {}).get("audio_base64")
    if tts_b64:
        play_wav_b64(tts_b64, out_dev, monitor_dev)

    print("Listening on Cable A... Press Ctrl+C to end call.")
    speech_chunks: list[np.ndarray] = []
    silence_blocks = 0
    speaking = False

    def capture_loop() -> None:
        nonlocal speech_chunks, silence_blocks, speaking
        with sd.InputStream(device=in_dev, channels=1, samplerate=SAMPLE_RATE, blocksize=BLOCK_SIZE) as stream:
            while True:
                chunk, _ = stream.read(BLOCK_SIZE)
                mono = chunk[:, 0].copy()
                rms = float(np.sqrt(np.mean(mono * mono)))

                if rms >= ENERGY_THRESHOLD:
                    speaking = True
                    silence_blocks = 0
                    speech_chunks.append(mono)
                elif speaking:
                    speech_chunks.append(mono)
                    silence_blocks += 1
                    if silence_blocks >= SILENCE_BLOCKS_TO_SEND:
                        if len(speech_chunks) >= MIN_SPEECH_BLOCKS:
                            audio_all = np.concatenate(speech_chunks)
                            wav_bytes = pcm_to_wav_bytes(audio_all)
                            print("Sending caller turn...")
                            resp = client.post(
                                f"{api_base}/api/calls/audio-turn",
                                data={"call_id": str(call_id)},
                                files={"audio": ("turn.wav", wav_bytes, "audio/wav")},
                            )
                            turn = resp.json()
                            if "error" in turn:
                                print(f"STT note: {turn['error']}")
                            else:
                                reply_text = turn["assistant_message"]["text"]
                                print(f"AI ({turn['latency_ms']}ms): {reply_text}")
                                reply_audio = (turn.get("tts") or {}).get("audio_base64")
                                if reply_audio:
                                    play_wav_b64(reply_audio, out_dev, monitor_dev)
                        speech_chunks = []
                        silence_blocks = 0
                        speaking = False
                time.sleep(0.01)

    try:
        capture_loop()
    except KeyboardInterrupt:
        print("\nEnding call session...")
        client.post(f"{api_base}/api/calls/end", json={"call_id": call_id})
        print(f"Call #{call_id} ended cleanly.")


def main() -> None:
    parser = argparse.ArgumentParser(description="48 — Windows Phone Link Audio Bridge")
    parser.add_argument("--list", action="store_true", help="List available audio devices")
    parser.add_argument("--api", default="http://127.0.0.1:8000", help="Backend API base URL")
    parser.add_argument("--phone", default="+919000000000", help="Caller phone number")
    parser.add_argument("--in-dev", type=int, default=None, help="Cable A Output device index")
    parser.add_argument("--out-dev", type=int, default=None, help="Cable B Input device index")
    parser.add_argument("--monitor-dev", type=int, default=None, help="Optional speaker monitor device index")
    args = parser.parse_args()

    if args.list:
        list_devices()
        return

    in_dev = args.in_dev if args.in_dev is not None else int(os.getenv("PHONE_LINK_INPUT_DEVICE") or -1)
    out_dev = args.out_dev if args.out_dev is not None else int(os.getenv("PHONE_LINK_OUTPUT_DEVICE") or -1)
    mon_raw = args.monitor_dev if args.monitor_dev is not None else os.getenv("MONITOR_OUTPUT_DEVICE", "")
    monitor_dev = int(mon_raw) if str(mon_raw).strip() else None

    if in_dev < 0 or out_dev < 0:
        print("Set --in-dev and --out-dev (or PHONE_LINK_INPUT_DEVICE / PHONE_LINK_OUTPUT_DEVICE in .env).")
        list_devices()
        sys.exit(1)

    run_bridge(args.api.rstrip("/"), args.phone, in_dev, out_dev, monitor_dev)


if __name__ == "__main__":
    main()
