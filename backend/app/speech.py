from __future__ import annotations

import base64
from typing import Any

import httpx

from .config import settings

SARVAM_BASE = "https://api.sarvam.ai"
GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

# Verified free Microsoft Edge neural voices (₹0, no API key required)
EDGE_VOICES: dict[str, str] = {
    "te-IN": "te-IN-ShrutiNeural",
    "en-IN": "en-IN-NeerjaExpressiveNeural",
    "hi-IN": "hi-IN-SwaraNeural",
}


def is_sarvam_configured() -> bool:
    return bool(settings.sarvam_api_key)


def active_stt_provider() -> str:
    if settings.sarvam_api_key:
        return "sarvam (saaras:v4)"
    if settings.groq_api_key:
        return "groq (whisper-large-v3-turbo)"
    return "browser_mic"


def active_tts_provider() -> str:
    if settings.sarvam_api_key:
        return f"sarvam ({settings.sarvam_tts_model})"
    try:
        import edge_tts  # noqa: F401
        return "edge_tts (free neural)"
    except ImportError:
        return "browser_speech"


async def transcribe_audio(audio_bytes: bytes, filename: str = "audio.wav", language_code: str = "te-IN") -> dict[str, Any]:
    """Transcribe speech using:
    1) Sarvam AI (saaras:v4, codemix) if SARVAM_API_KEY is set
    2) Groq Whisper (whisper-large-v3-turbo, free tier) if GROQ_API_KEY is set
    """
    if settings.sarvam_api_key:
        headers = {"api-subscription-key": settings.sarvam_api_key}
        data = {
            "model": settings.sarvam_stt_model,
            "mode": settings.sarvam_stt_mode,
            "language_code": language_code,
        }
        files = {"file": (filename, audio_bytes, "audio/wav")}
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(f"{SARVAM_BASE}/speech-to-text", headers=headers, data=data, files=files)
                resp.raise_for_status()
                payload = resp.json()
            return {
                "provider": "sarvam",
                "transcript": (payload.get("transcript") or "").strip(),
                "language_code": payload.get("language_code", language_code),
            }
        except Exception as exc:
            # Fall through to Groq if available
            if not settings.groq_api_key:
                return {"provider": "sarvam", "transcript": "", "error": str(exc)}

    if settings.groq_api_key:
        lang_short = (language_code or "te-IN").split("-")[0].lower()
        headers = {"Authorization": f"Bearer {settings.groq_api_key}"}
        data = {"model": "whisper-large-v3-turbo", "response_format": "json"}
        if lang_short in ("te", "en", "hi"):
            data["language"] = lang_short
        files = {"file": (filename, audio_bytes, "audio/wav")}
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.post(GROQ_STT_URL, headers=headers, data=data, files=files)
                resp.raise_for_status()
                payload = resp.json()
            return {
                "provider": "groq_whisper",
                "transcript": (payload.get("text") or "").strip(),
                "language_code": language_code,
            }
        except Exception as exc:
            return {"provider": "groq_whisper", "transcript": "", "error": str(exc)}

    return {
        "provider": "none",
        "transcript": "",
        "error": "No STT key set. Add GROQ_API_KEY (free tier) or SARVAM_API_KEY in .env, or use browser mic.",
    }


async def _synthesize_edge_tts(text: str, language_code: str = "te-IN") -> dict[str, Any]:
    import edge_tts

    voice = EDGE_VOICES.get(language_code, "en-IN-NeerjaExpressiveNeural")
    communicate = edge_tts.Communicate(text, voice)
    chunks: list[bytes] = []
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio":
            chunks.append(chunk["data"])
    audio_bytes = b"".join(chunks)
    if not audio_bytes:
        return {"provider": "edge_tts", "audio_base64": None, "mime_type": None, "error": "Empty audio"}
    return {
        "provider": "edge_tts",
        "voice": voice,
        "audio_base64": base64.b64encode(audio_bytes).decode("ascii"),
        "mime_type": "audio/mpeg",
    }


async def synthesize_speech(text: str, language_code: str = "te-IN") -> dict[str, Any]:
    """Generate natural Telugu/English speech:
    1) Sarvam AI Bulbul TTS if SARVAM_API_KEY is set
    2) Free Microsoft Edge neural voices (edge-tts: Shruti te-IN / Neerja en-IN)
    3) Graceful browser speechSynthesis fallback
    """
    clean_text = text.strip()[:480]
    if not clean_text:
        return {"provider": "none", "audio_base64": None, "mime_type": None}

    if settings.sarvam_api_key:
        headers = {
            "api-subscription-key": settings.sarvam_api_key,
            "Content-Type": "application/json",
        }
        body = {
            "text": clean_text,
            "target_language_code": language_code,
            "speaker": settings.sarvam_tts_speaker,
            "model": settings.sarvam_tts_model,
            "speech_sample_rate": 16000,
        }
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(f"{SARVAM_BASE}/text-to-speech", headers=headers, json=body)
                resp.raise_for_status()
                payload = resp.json()
            audios = payload.get("audios") or []
            if audios:
                return {
                    "provider": "sarvam",
                    "audio_base64": audios[0],
                    "mime_type": "audio/wav",
                }
        except Exception:
            # Automatically fall back to free edge-tts on quota/429/auth errors
            pass

    try:
        return await _synthesize_edge_tts(clean_text, language_code)
    except Exception as exc:
        return {
            "provider": "browser_fallback",
            "audio_base64": None,
            "mime_type": None,
            "error": str(exc),
        }
