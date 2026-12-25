"""
Step 1 Diagnostic: Known-Smooth WAV Playback over OUT[41] (NO Gemini, NO resampling, NO gain change).

Plays d:\\48\\diag_audio\\call_56_stage3_out41_16k.wav straight through Motorola-HFP-OUT[41]
while keeping IN[42] open identically to adb_auto_call.py (16 kHz, mono, int16, blocksize=320,
latency="high", 0 s OUT->IN gap, PortAudio refresh per cycle).

Zero caller details or API keys are logged or written to disk.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
import sounddevice as sd

ROOT_DIR = Path(__file__).resolve().parents[1]
WAV_PATH = ROOT_DIR / "diag_audio" / "call_56_stage3_out41_16k.wav"
OUT_DIR = ROOT_DIR / "diag_audio"
ADB_EXE = os.getenv(
    "ADB_EXE",
    r"C:\Users\Harsha Pranay\AppData\Local\Android\Sdk\platform-tools\adb.exe",
)
if not Path(ADB_EXE).exists():
    ADB_EXE = "adb"

SR = 16000
FRAME_SAMPLES = 320
STATE_RE = re.compile(r"mCallState=(\d+)")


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


def get_call_state() -> int:
    out = run_adb("shell", "dumpsys", "telephony.registry", timeout=4.0)
    states = [int(x) for x in STATE_RE.findall(out)]
    if 1 in states:
        return 1
    if 2 in states:
        return 2
    return 0


def answer_call() -> bool:
    run_adb("shell", "input", "keyevent", "79")
    time.sleep(0.75)
    if get_call_state() == 2:
        return True
    run_adb("shell", "input", "keyevent", "5")
    time.sleep(0.75)
    return get_call_state() == 2


def refresh_portaudio() -> None:
    try:
        sd._terminate()
        sd._initialize()
    except Exception:
        pass


def find_motorola_hfp() -> tuple[int | None, int | None]:
    in_idx = None
    out_idx = None
    for i, d in enumerate(sd.query_devices()):
        nm = d["name"].lower()
        if "motorola" in nm and "hands-free" in nm:
            if d["max_input_channels"] >= 1 and in_idx is None:
                in_idx = i
            if d["max_output_channels"] >= 1 and out_idx is None:
                out_idx = i
    return in_idx, out_idx


def save_wav(path: Path, arr: np.ndarray, sr: int) -> dict[str, Any]:
    if arr.size == 0:
        return {"samples": 0}
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(arr.astype(np.int16).tobytes())
    zeros = int(np.sum(arr == 0))
    rms = float(np.sqrt(np.mean(arr.astype(np.float64) ** 2)))
    return {
        "file": path.name,
        "dur_s": round(arr.size / sr, 2),
        "sr": sr,
        "peak": int(np.max(np.abs(arr.astype(np.int32)))),
        "rms": round(rms, 1),
        "exact_zero_pct": round(zeros / arr.size * 100.0, 2),
    }


def main() -> None:
    if not WAV_PATH.exists():
        print(f"[Step1] ERROR: Missing {WAV_PATH}", flush=True)
        sys.exit(1)

    with wave.open(str(WAV_PATH), "rb") as wf:
        assert wf.getnchannels() == 1 and wf.getsampwidth() == 2 and wf.getframerate() == SR
        playback = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).copy()

    print(f"[Step1] Loaded {WAV_PATH.name}: {playback.size / SR:.2f} s @ {SR} Hz mono int16", flush=True)
    run_adb("start-server", timeout=15.0)
    hfp_in, hfp_out = find_motorola_hfp()
    print(f"[Step1] Motorola HFP: IN={hfp_in} | OUT={hfp_out} (no Gemini; waiting for 1 call...)", flush=True)

    # Wait for ringing or active call
    while True:
        st = get_call_state()
        if st == 1:
            print("[Step1] Call ringing — auto-answering...", flush=True)
            ok = answer_call()
            print(f"[Step1] Answered={ok}. Waiting for BT SCO...", flush=True)
            for _ in range(15):
                if "AUDIO_DEVICE_OUT_BLUETOOTH_SCO" in run_adb("shell", "dumpsys", "media.audio_flinger", timeout=2.5):
                    print("[Step1] BT SCO ready!", flush=True)
                    break
                time.sleep(0.25)
            if get_call_state() == 2:
                break
        elif st == 2:
            print("[Step1] Active call detected — starting playback test...", flush=True)
            break
        time.sleep(0.25)

    # Thread-safe playback cursor & capture buffers (zero I/O inside callbacks)
    cursor = [0]
    done_ev = threading.Event()
    sent_frames: list[np.ndarray] = []
    recv_frames: list[np.ndarray] = []
    cb_dts: list[float] = []
    cb_statuses: set[str] = set()
    cb_frames: set[int] = set()
    last_cb = [0.0]
    t0 = [0.0]
    cb_anomalies: list[dict[str, Any]] = []
    total_len = int(playback.size)

    def output_cb(outdata, frames, _t, status) -> None:
        now = time.perf_counter()
        if t0[0] == 0.0:
            t0[0] = now
        if last_cb[0] > 0:
            dt = (now - last_cb[0]) * 1000.0
            cb_dts.append(dt)
            if dt > 130.0 or status:
                cb_anomalies.append({
                    "t_ms": round((now - t0[0]) * 1000.0, 1),
                    "dt_ms": round(dt, 1),
                    "frames": int(frames),
                    "status": str(status),
                    "pos_s": round(cursor[0] / SR, 2),
                })
        last_cb[0] = now
        cb_frames.add(int(frames))
        if status:
            cb_statuses.add(str(status))

        col = outdata[:, 0]
        pos = cursor[0]
        if pos >= total_len:
            col.fill(0)
            done_ev.set()
        else:
            take = min(frames, total_len - pos)
            col[:take] = playback[pos : pos + take]
            if take < frames:
                col[take:] = 0
                done_ev.set()
            cursor[0] = pos + take
        sent_frames.append(col.copy())

    def input_cb(indata, frames, _t, _s) -> None:
        if len(recv_frames) < SR * 40 // FRAME_SAMPLES:
            recv_frames.append(indata[:, 0].copy())

    in_stream = None
    out_stream = None
    for cycle in range(20):
        if get_call_state() == 0:
            print("[Step1] Caller hung up before audio bound.", flush=True)
            sys.exit(2)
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
        hi, ho = find_motorola_hfp()
        if ho is not None:
            try:
                s = sd.OutputStream(
                    device=ho, channels=1, samplerate=SR, blocksize=FRAME_SAMPLES,
                    latency="high", dtype="int16", callback=output_cb,
                )
                s.start()
                out_stream = s
            except Exception as exc:
                print(f"[Step1] Cycle {cycle + 1}/20 OUT[{ho}]: {exc}", flush=True)
        if out_stream is not None and hi is not None:
            try:
                s = sd.InputStream(
                    device=hi, channels=1, samplerate=SR, blocksize=FRAME_SAMPLES,
                    latency="high", dtype="int16", callback=input_cb,
                )
                s.start()
                in_stream = s
            except Exception as exc:
                print(f"[Step1] Cycle {cycle + 1}/20 IN[{hi}]: {exc}", flush=True)
        if out_stream is not None and in_stream is not None:
            print(f"[Step1] Bound IN[{hi}] + OUT[{ho}] on Cycle {cycle + 1}/20! Playing {playback.size / SR:.2f} s WAV...", flush=True)
            break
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

    if out_stream is None or in_stream is None:
        print("[Step1] ERROR: Could not bind both HFP streams.", flush=True)
        sys.exit(2)

    start_wall = time.perf_counter()
    try:
        # Play full WAV + 1.0 s trailing silence, or exit early on hangup
        while not done_ev.is_set() and (time.perf_counter() - start_wall) < (playback.size / SR + 10.0):
            if get_call_state() == 0:
                print("[Step1] Caller hung up during playback.", flush=True)
                break
            time.sleep(0.3)
        if done_ev.is_set():
            print("[Step1] Playback finished! Capturing 1.0 s tail...", flush=True)
            time.sleep(1.0)
    finally:
        for s in (in_stream, out_stream):
            try:
                s.stop()
                s.close()
            except Exception:
                pass

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sent_arr = np.concatenate(sent_frames) if sent_frames else np.zeros(0, dtype=np.int16)
    recv_arr = np.concatenate(recv_frames) if recv_frames else np.zeros(0, dtype=np.int16)
    dt_arr = np.array(cb_dts, dtype=np.float64) if cb_dts else np.zeros(0)

    # Bit-exact check against source WAV
    cmp_len = min(playback.size, sent_arr.size)
    mism = int(np.sum(playback[:cmp_len] != sent_arr[:cmp_len])) if cmp_len else -1

    report = {
        "test": "step1_known_smooth_wav_over_out41",
        "source_wav": WAV_PATH.name,
        "sent_wav": save_wav(OUT_DIR / "step1_out41_sent_16k.wav", sent_arr, SR),
        "recv_wav": save_wav(OUT_DIR / "step1_in42_received_16k.wav", recv_arr, SR),
        "source_vs_sent_samples_checked": cmp_len,
        "source_vs_sent_mismatches": mism,
        "playback_completed": done_ev.is_set(),
        "out41_callback_dt_ms": {
            "count": int(dt_arr.size),
            "min": round(float(dt_arr.min()), 2) if dt_arr.size else 0,
            "med": round(float(np.median(dt_arr)), 2) if dt_arr.size else 0,
            "p95": round(float(np.percentile(dt_arr, 95)), 2) if dt_arr.size else 0,
            "max": round(float(dt_arr.max()), 2) if dt_arr.size else 0,
            "over_35ms": int(np.sum(dt_arr > 35.0)) if dt_arr.size else 0,
            "over_130ms": int(np.sum(dt_arr > 130.0)) if dt_arr.size else 0,
        },
        "out41_frame_sizes": sorted(cb_frames),
        "out41_statuses": sorted(cb_statuses),
        "cb_anomalies_over_130ms": cb_anomalies[:30],
    }
    rep_path = OUT_DIR / "step1_report.json"
    rep_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"[Step1] DONE! Saved {rep_path.name} | mismatches={mism} completed={done_ev.is_set()} "
          f"out_cbs={len(sent_frames)} in_cbs={len(recv_frames)} max_dt={report['out41_callback_dt_ms']['max']} ms "
          f"over_130ms={report['out41_callback_dt_ms']['over_130ms']} statuses={sorted(cb_statuses)}", flush=True)


if __name__ == "__main__":
    main()
