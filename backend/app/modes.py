from __future__ import annotations

from typing import Any

# Pluggable audience packs. Adding a new audience or region requires only data config here.
MODE_PACKS: dict[str, dict[str, Any]] = {
    "daily": {
        "id": "daily",
        "label": "Daily Home",
        "description": "Alexa-style reminders, lists, live weather, and quick voice answers.",
        "escalation_role": "admin",
        "prompt_addon": (
            "You are in Daily Home mode. Help with reminders (call-backs), personal notes/lists, "
            "live weather, and quick practical everyday answers."
        ),
        "sample_prompts": [
            "Remind me in 2 minutes to turn off the motor.",
            "Add milk and bread to my list.",
            "Will it rain today?",
        ],
    },
    "elder": {
        "id": "elder",
        "label": "Elder Care",
        "description": "Calm Telugu/English check-ins, tablet reminders, and family escalation alerts.",
        "escalation_role": "family_caregiver",
        "prompt_addon": (
            "You are in Elder Care mode. Speak slowly, warmly, and very clearly. "
            "Help with medicine reminders and daily check-ins. NEVER diagnose diseases or prescribe/change "
            "medicine doses. For chest pain, dizziness, severe symptoms, or missed critical doses, "
            "immediately trigger escalate_to_human with target_role='family_caregiver'."
        ),
        "sample_prompts": [
            "Call me back in 1 minute to check if I took my tablet.",
            "Save a note that I felt tired this morning.",
            "I am feeling dizzy, tell my son.",
        ],
    },
    "agri": {
        "id": "agri",
        "label": "Agri & Rural",
        "description": "Rain alerts, irrigation guidance, mandi prices, and safe crop escalation.",
        "escalation_role": "kvk_officer",
        "prompt_addon": (
            "You are in Agri & Rural mode. Help with weather/rain timing, irrigation checks, saved farm notes, "
            "and mandi price lookups. NEVER invent chemical pesticide names or exact spray dosages. "
            "For severe or spreading crop disease, trigger escalate_to_human with target_role='kvk_officer'."
        ),
        "sample_prompts": [
            "What is today's paddy price in Warangal?",
            "Will it rain tomorrow? Should I water the field?",
            "My paddy leaves are turning yellow rapidly.",
        ],
    },
    "shop": {
        "id": "shop",
        "label": "Small Shop",
        "description": "Quick voice order notes, payment follow-up reminders, and daily task log.",
        "escalation_role": "owner",
        "prompt_addon": (
            "You are in Small Shop mode. Help log stock notes, supplier reminders, daily expenses, "
            "and quick arithmetic concisely for busy shopkeepers."
        ),
        "sample_prompts": [
            "Save note: order 10 boxes of biscuits tomorrow.",
            "Remind me in 2 minutes to call the distributor.",
            "Read my saved notes.",
        ],
    },
}

DEFAULT_MODE = "daily"

# Verified small location lookup for quick coordinate resolution without external geocoding calls
LOCATION_COORDS: dict[str, tuple[float, float]] = {
    "hyderabad": (17.3850, 78.4867),
    "srikakulam": (18.2989, 83.89751),
    "vizianagaram": (18.11692, 83.41148),
    "warangal": (17.9689, 79.5941),
    "vijayawada": (16.5062, 80.6480),
    "visakhapatnam": (17.6868, 83.2185),
    "vizag": (17.6868, 83.2185),
    "guntur": (16.3067, 80.4365),
    "tirupati": (13.6288, 79.4192),
    "karimnagar": (18.4386, 79.1288),
    "khammam": (17.2473, 80.1514),
    "nizamabad": (18.6725, 78.0941),
    "bengaluru": (12.9716, 77.5946),
    "chennai": (13.0827, 80.2707),
    "delhi": (28.6139, 77.2090),
    "mumbai": (19.0760, 72.8777),
}


def get_mode(mode_id: str | None) -> dict[str, Any]:
    return MODE_PACKS.get((mode_id or DEFAULT_MODE).lower(), MODE_PACKS[DEFAULT_MODE])


def resolve_coords(location: str) -> tuple[float, float]:
    key = (location or "").strip().lower()
    for name, coords in LOCATION_COORDS.items():
        if name in key:
            return coords
    return LOCATION_COORDS["hyderabad"]
