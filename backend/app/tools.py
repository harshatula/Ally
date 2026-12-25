from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from . import db, webhooks
from .config import settings
from .modes import resolve_coords

# Reference snapshot used ONLY when DATA_GOV_API_KEY is not configured.
# Always labeled clearly as "sample_reference" — never presented as live data.
SAMPLE_MANDI_PRICES: dict[str, dict[str, Any]] = {
    "paddy": {"commodity": "Paddy", "market": "Warangal", "modal_price": 2320, "unit": "Rs/quintal"},
    "rice": {"commodity": "Paddy", "market": "Warangal", "modal_price": 2320, "unit": "Rs/quintal"},
    "cotton": {"commodity": "Cotton", "market": "Warangal", "modal_price": 7150, "unit": "Rs/quintal"},
    "chilli": {"commodity": "Chilli", "market": "Guntur", "modal_price": 14800, "unit": "Rs/quintal"},
    "tomato": {"commodity": "Tomato", "market": "Hyderabad", "modal_price": 1850, "unit": "Rs/quintal"},
    "onion": {"commodity": "Onion", "market": "Kurnool", "modal_price": 2100, "unit": "Rs/quintal"},
}

WMO_CODES: dict[int, str] = {
    0: "clear sky",
    1: "mostly clear",
    2: "partly cloudy",
    3: "cloudy",
    45: "foggy",
    51: "light drizzle",
    61: "light rain",
    63: "moderate rain",
    65: "heavy rain",
    80: "rain showers",
    95: "thunderstorm",
}


async def geocode_city(location: str) -> tuple[float, float, str] | None:
    """Resolve ANY Indian city/town/village via Open-Meteo Geocoding API (no key required)."""
    q = (location or "").strip()
    if not q:
        return None
    low = q.lower()
    from .modes import LOCATION_COORDS
    for name, (lat, lon) in LOCATION_COORDS.items():
        if name in low or low in name:
            return lat, lon, name.title()
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            r = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": q, "count": 1, "countryCode": "IN"},
            )
            r.raise_for_status()
            results = r.json().get("results") or []
        if results:
            hit = results[0]
            return float(hit["latitude"]), float(hit["longitude"]), str(hit.get("name", q))
    except Exception:
        pass
    return None


async def get_weather(location: str = "", lat: float | None = None, lon: float | None = None) -> dict[str, Any]:
    resolved_name = (location or "").strip() or "Hyderabad"
    if lat is None or lon is None:
        geo = await geocode_city(resolved_name)
        if geo is not None:
            lat, lon, resolved_name = geo
        else:
            return {
                "source": "city_not_found",
                "location": resolved_name,
                "error": f"Could not find coordinates for '{resolved_name}'. Ask the caller to repeat the city name clearly.",
            }
    url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        f"&current=temperature_2m,relative_humidity_2m,weather_code"
        f"&daily=precipitation_sum,precipitation_probability_max,temperature_2m_max"
        f"&forecast_days=2&timezone=auto"
    )
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()
        current = data.get("current", {})
        daily = data.get("daily", {})
        code = int(current.get("weather_code", 0))
        rain_today = float((daily.get("precipitation_sum") or [0])[0] or 0)
        rain_prob = int((daily.get("precipitation_probability_max") or [0])[0] or 0)
        temp_max = float((daily.get("temperature_2m_max") or [current.get("temperature_2m", 0)])[0] or 0)
        return {
            "source": "open-meteo-live",
            "location": resolved_name,
            "temp_c": current.get("temperature_2m"),
            "humidity_pct": current.get("relative_humidity_2m"),
            "condition": WMO_CODES.get(code, "variable weather"),
            "rain_today_mm": rain_today,
            "rain_probability_pct": rain_prob,
            "temp_max_c": temp_max,
            "rain_alert": rain_today >= 10 or rain_prob >= 70,
        }
    except Exception as exc:
        return {
            "source": "unavailable",
            "location": resolved_name,
            "error": str(exc),
        }


async def get_mandi_price(commodity: str, market: str = "") -> dict[str, Any]:
    key = commodity.strip().lower()
    if settings.data_gov_api_key:
        url = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
        params: dict[str, Any] = {
            "api-key": settings.data_gov_api_key,
            "format": "json",
            "limit": 5,
            "filters[commodity]": commodity.strip().title(),
        }
        if market.strip():
            params["filters[market]"] = market.strip().title()
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                records = resp.json().get("records", [])
            if records:
                r = records[0]
                return {
                    "source": "agmarknet-live",
                    "commodity": r.get("commodity", commodity),
                    "market": r.get("market", market),
                    "state": r.get("state", ""),
                    "modal_price": r.get("modal_price"),
                    "min_price": r.get("min_price"),
                    "max_price": r.get("max_price"),
                    "unit": "Rs/quintal",
                    "arrival_date": r.get("arrival_date", ""),
                }
        except Exception as exc:
            return {
                "source": "agmarknet-error",
                "commodity": commodity,
                "error": str(exc),
            }

    for k, sample in SAMPLE_MANDI_PRICES.items():
        if k in key or key in k:
            return {
                "source": "sample_reference",
                "note": "Set DATA_GOV_API_KEY in .env for live AGMARKNET rates.",
                **sample,
            }
    return {
        "source": "not_found",
        "commodity": commodity,
        "note": "No price record found. Add DATA_GOV_API_KEY for live AGMARKNET search.",
    }


def save_note(caller_phone: str, content: str, category: str = "general") -> dict[str, Any]:
    note = db.add_note(caller_phone, content, category)
    return {"status": "saved", "note": note}


def read_notes(caller_phone: str) -> dict[str, Any]:
    notes = db.list_notes(caller_phone)[:5]
    return {"count": len(notes), "notes": [{"id": n["id"], "content": n["content"]} for n in notes]}


def set_reminder(caller_phone: str, message: str, minutes_from_now: int = 2) -> dict[str, Any]:
    minutes = max(1, min(int(minutes_from_now), 10080))
    due_at = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()
    reminder = db.add_reminder(caller_phone, message, due_at)
    webhooks.emit_event("reminder_created", {"reminder": reminder})
    return {"status": "scheduled", "minutes_from_now": minutes, "reminder": reminder}


def escalate_to_human(
    caller_phone: str, reason: str, severity: str = "high", target_role: str = "admin"
) -> dict[str, Any]:
    alert = db.add_alert(caller_phone, reason, severity=severity, target_role=target_role)
    caller = db.get_or_create_caller(caller_phone)
    webhooks.emit_event("alert_created", {"alert": alert, "caller": caller})
    return {"status": "escalated", "alert": alert}


def update_caller_profile(
    caller_phone: str,
    name: str | None = None,
    age: int | None = None,
    gender: str | None = None,
    language: str | None = None,
    mode: str | None = None,
    location: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
) -> dict[str, Any]:
    existing = db.get_or_create_caller(caller_phone)
    patch: dict[str, Any] = {"phone": caller_phone}
    if name:
        patch["name"] = name.strip()
    if age is not None:
        try:
            a = int(age)
            if 1 <= a <= 120:
                patch["age"] = a
        except (TypeError, ValueError):
            pass
    if gender:
        patch["gender"] = gender.strip().lower()
    if language in ("te-IN", "en-IN", "hi-IN"):
        patch["language"] = language
    if mode in ("daily", "elder", "agri", "shop"):
        patch["mode"] = mode
    if location:
        patch["location"] = location.strip()
        if lat is not None and lon is not None:
            patch["lat"] = lat
            patch["lon"] = lon
        else:
            from .modes import LOCATION_COORDS
            low = location.strip().lower()
            for city_key, coords in LOCATION_COORDS.items():
                if city_key in low:
                    patch["lat"], patch["lon"] = coords
                    break

    final_name = patch.get("name", existing.get("name"))
    final_age = patch.get("age", existing.get("age"))
    final_gender = patch.get("gender", existing.get("gender"))
    final_loc = patch.get("location", existing.get("location"))
    # Mark onboarded once name, age, gender, and location are all collected
    if final_name and final_age and final_gender and final_loc:
        patch["onboarded"] = 1
    updated = db.upsert_caller(patch)
    return {"status": "updated", "caller": updated}


def get_current_time() -> dict[str, Any]:
    now_local = datetime.now().astimezone()
    return {
        "source": "system_clock_live",
        "time_12h": now_local.strftime("%I:%M %p").lstrip("0"),
        "date": now_local.strftime("%A, %d %B %Y"),
        "timezone": str(now_local.tzinfo),
    }


# Tool schemas for LLM function calling (OpenAI/Groq style, easily adapted for Gemini)
TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "get_current_time",
        "description": "Get the exact current live local time and date.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "set_reminder",
        "description": "Schedule a proactive outbound call-back reminder for this caller.",
        "parameters": {
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "Short reminder message."},
                "minutes_from_now": {"type": "integer", "description": "Delay in minutes (1 to 10080)."},
            },
            "required": ["message", "minutes_from_now"],
        },
    },
    {
        "name": "save_note",
        "description": "Save a personal note, shopping item, expense, or farm observation for this caller.",
        "parameters": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "The note content."},
                "category": {"type": "string", "description": "todo, note, farm, health, or shop."},
            },
            "required": ["content"],
        },
    },
    {
        "name": "read_notes",
        "description": "Read the caller's most recent saved notes and to-do items.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "get_weather",
        "description": "Get live current weather and rain forecast from Open-Meteo.",
        "parameters": {
            "type": "object",
            "properties": {
                "location": {"type": "string", "description": "City or district name in India."},
            },
            "required": ["location"],
        },
    },
    {
        "name": "get_mandi_price",
        "description": "Look up commodity mandi price (live via AGMARKNET if configured, else clearly labeled sample).",
        "parameters": {
            "type": "object",
            "properties": {
                "commodity": {"type": "string", "description": "Crop name e.g. paddy, cotton, chilli, tomato."},
                "market": {"type": "string", "description": "Optional market/district name."},
            },
            "required": ["commodity"],
        },
    },
    {
        "name": "escalate_to_human",
        "description": "Log a safety escalation alert on the dashboard for a family caregiver, KVK officer, or admin. Use when medical, severe crop disease, or risky advice is requested.",
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "Clear summary of why human follow-up is needed."},
                "severity": {"type": "string", "enum": ["medium", "high", "urgent"]},
                "target_role": {"type": "string", "description": "admin, family_caregiver, kvk_officer, or owner."},
            },
            "required": ["reason"],
        },
    },
    {
        "name": "update_caller_profile",
        "description": "Save caller onboarding details (name, age, gender, location, language, mode). Call this as soon as the caller shares any of those details.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer", "description": "Caller age in years (1-120)."},
                "gender": {"type": "string", "description": "male, female, or other."},
                "language": {"type": "string", "enum": ["te-IN", "en-IN", "hi-IN"]},
                "mode": {"type": "string", "enum": ["daily", "elder", "agri", "shop"]},
                "location": {"type": "string"},
            },
        },
    },
]


async def execute_tool(name: str, args: dict[str, Any], caller: dict[str, Any]) -> dict[str, Any]:
    phone = caller["phone"]
    if name == "get_current_time":
        return get_current_time()
    if name == "set_reminder":
        return set_reminder(phone, str(args.get("message", "Follow-up reminder")), int(args.get("minutes_from_now", 2)))
    if name == "save_note":
        return save_note(phone, str(args.get("content", "")), str(args.get("category", "general")))
    if name == "read_notes":
        return read_notes(phone)
    if name == "get_weather":
        loc = str(args.get("location") or caller.get("location") or "Hyderabad")
        # If asking for caller's own saved location, reuse stored lat/lon when accurate (non-default)
        saved_loc = (caller.get("location") or "").strip().lower()
        if loc.strip().lower() == saved_loc and caller.get("lat") and caller.get("lon"):
            if not (saved_loc != "hyderabad" and abs(float(caller["lat"]) - 17.385) < 0.01):
                return await get_weather(loc, lat=float(caller["lat"]), lon=float(caller["lon"]))
        return await get_weather(loc)
    if name == "get_mandi_price":
        return await get_mandi_price(str(args.get("commodity", "paddy")), str(args.get("market", "")))
    if name == "escalate_to_human":
        return escalate_to_human(
            phone,
            str(args.get("reason", "Human follow-up requested")),
            str(args.get("severity", "high")),
            str(args.get("target_role", "admin")),
        )
    if name == "update_caller_profile":
        loc_val = args.get("location")
        lat_val: float | None = None
        lon_val: float | None = None
        if loc_val:
            geo = await geocode_city(str(loc_val))
            if geo is not None:
                lat_val, lon_val, loc_val = geo
        return update_caller_profile(
            phone,
            name=args.get("name"),
            age=args.get("age"),
            gender=args.get("gender"),
            language=args.get("language"),
            mode=args.get("mode"),
            location=loc_val,
            lat=lat_val,
            lon=lon_val,
        )
    return {"error": f"Unknown tool: {name}"}
