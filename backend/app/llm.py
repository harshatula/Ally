from __future__ import annotations

import json
import re
from typing import Any

import httpx

from .config import settings
from .modes import get_mode
from .tools import TOOL_DEFINITIONS, execute_tool

# Deterministic safety triggers so risky medical/pesticide requests NEVER get guessed.
SAFETY_KEYWORDS = (
    "chest pain",
    "bleeding",
    "unconscious",
    "stroke",
    "heart attack",
    "dizzy",
    "poison",
    "pesticide dose",
    "spray dosage",
    "how many ml",
    "suicide",
    "emergency",
    "గుండె నొప్పి",
    "తల తిరుగుతుంది",
    "పురుగు మందు",
    "మోతాదు",
)

TELUGU_RE = re.compile(r"[\u0C00-\u0C7F]")


def active_llm_provider() -> str:
    if settings.gemini_api_key:
        return "gemini"
    if settings.groq_api_key:
        return "groq"
    return "local_fallback"


def _detect_language(text: str, default: str) -> str:
    if TELUGU_RE.search(text):
        return "te-IN"
    return default or "en-IN"


def _persona_guidance(caller: dict[str, Any]) -> str:
    age = caller.get("age")
    gender = (caller.get("gender") or "").lower()
    hints: list[str] = []
    if age is not None:
        try:
            a = int(age)
            if a >= 55:
                hints.append("Speak extra politely, warmly, and simply; address respectfully (sir/ma'am or garu in Telugu); emphasize clear health/reminder pacing.")
            elif a >= 30:
                hints.append("Use respectful, practical, crisp adult phrasing focused on saving time.")
            elif a < 22:
                hints.append("Use friendly, energetic, casual phrasing suited for a student/young adult.")
            else:
                hints.append("Use natural, helpful peer-level tone.")
        except (TypeError, ValueError):
            pass
    if gender == "female":
        hints.append("Address appropriately if using gendered terms (ma'am/akka/garu).")
    elif gender == "male":
        hints.append("Address appropriately if using gendered terms (sir/anna/garu).")
    return " ".join(hints)


def _build_system_prompt(caller: dict[str, Any], history_summary: str) -> str:
    mode = get_mode(caller.get("mode"))
    lang_label = "Telugu (with simple English words allowed if natural)" if caller.get("language") == "te-IN" else "English"
    name = caller.get("name") or "unknown"
    age = caller.get("age") or "unknown"
    gender = caller.get("gender") or "unknown"
    missing = [
        k for k, v in (
            ("name", caller.get("name")),
            ("age", caller.get("age")),
            ("gender", caller.get("gender")),
            ("location", caller.get("location") if caller.get("onboarded") else None),
        )
        if not v
    ]
    onboarding_rule = (
        f"ONBOARDING REQUIRED — Missing fields: {', '.join(missing)}. "
        "Politely ask for the missing details naturally (name, age, gender, location) and save immediately with update_caller_profile."
        if missing and not caller.get("onboarded")
        else "Caller is onboarded. Adapt your tone, examples, and advice to their age, gender, and location."
    )
    return f"""You are Ally, a calm, helpful voice assistant working inside a regular phone call.
Speak in {lang_label}. Keep replies SHORT (under 15 spoken words when possible). No markdown, no bullet lists, no emojis.

Caller profile:
- Name: {name}
- Age: {age}
- Gender: {gender}
- Phone: {caller['phone']}
- Mode: {mode['label']}
- Location: {caller.get('location', 'Hyderabad')}
- Onboarded: {'yes' if caller.get('onboarded') else 'no'}
- Long-term memory: {caller.get('memory_summary') or 'None yet.'}

Personalization: {_persona_guidance(caller) or 'Warm, concise, natural Indian phrasing.'}
{onboarding_rule}

{mode['prompt_addon']}

Always use tools when the user asks for the current time/date (get_current_time), reminders, notes, weather, prices, or safety escalation.
Recent call context: {history_summary or 'New call.'}

Return a plain natural spoken reply.
"""


async def _run_groq(
    system_prompt: str,
    user_text: str,
    recent_messages: list[dict[str, Any]],
    caller: dict[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for m in recent_messages[-8:]:
        role = "user" if m["role"] == "user" else "assistant"
        messages.append({"role": role, "content": m["text"]})
    messages.append({"role": "user", "content": user_text})

    tools_payload = [{"type": "function", "function": t} for t in TOOL_DEFINITIONS]
    tool_trace: list[dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=20.0) as client:
        for _ in range(3):
            resp = await client.post(
                url,
                headers=headers,
                json={
                    "model": settings.groq_model,
                    "messages": messages,
                    "tools": tools_payload,
                    "tool_choice": "auto",
                    "temperature": 0.3,
                    "max_tokens": 220,
                },
            )
            resp.raise_for_status()
            msg = resp.json()["choices"][0]["message"]
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                return (msg.get("content") or "").strip(), tool_trace

            messages.append(msg)
            for tc in tool_calls:
                fn_name = tc["function"]["name"]
                try:
                    fn_args = json.loads(tc["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    fn_args = {}
                result = await execute_tool(fn_name, fn_args, caller)
                tool_trace.append({"tool": fn_name, "args": fn_args, "result": result})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )
    return "Done! I have updated that for you.", tool_trace


async def _run_gemini(
    system_prompt: str,
    user_text: str,
    recent_messages: list[dict[str, Any]],
    caller: dict[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent?key={settings.gemini_api_key}"
    )
    contents: list[dict[str, Any]] = []
    for m in recent_messages[-8:]:
        role = "user" if m["role"] == "user" else "model"
        contents.append({"role": role, "parts": [{"text": m["text"]}]})
    contents.append({"role": "user", "parts": [{"text": user_text}]})

    function_declarations = [
        {
            "name": t["name"],
            "description": t["description"],
            "parameters": t["parameters"],
        }
        for t in TOOL_DEFINITIONS
    ]
    tool_trace: list[dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=20.0) as client:
        for _ in range(3):
            payload = {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": contents,
                "tools": [{"function_declarations": function_declarations}],
                "generationConfig": {"temperature": 0.3, "maxOutputTokens": 240},
            }
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                break
            model_content = candidates[0].get("content", {})
            parts = model_content.get("parts") or []
            fn_calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not fn_calls:
                text = " ".join(p.get("text", "") for p in parts if "text" in p).strip()
                return text, tool_trace

            contents.append({"role": "model", "parts": parts})
            response_parts = []
            for fc in fn_calls:
                fn_name = fc["name"]
                fn_args = fc.get("args") or {}
                result = await execute_tool(fn_name, fn_args, caller)
                tool_trace.append({"tool": fn_name, "args": fn_args, "result": result})
                response_parts.append(
                    {
                        "functionResponse": {
                            "name": fn_name,
                            "response": result,
                        }
                    }
                )
            contents.append({"role": "user", "parts": response_parts})

    return "Done! I have saved that for you.", tool_trace


async def _run_local_fallback(user_text: str, caller: dict[str, Any]) -> tuple[str, str, list[dict[str, Any]]]:
    """Deterministic zero-key fallback so the full voice + tool pipeline works immediately."""
    lower = user_text.lower()
    lang = _detect_language(user_text, caller.get("language", "te-IN"))
    te = lang == "te-IN"
    mode = get_mode(caller.get("mode"))
    tool_trace: list[dict[str, Any]] = []

    # 1. Safety check
    if any(k in lower for k in SAFETY_KEYWORDS):
        res = await execute_tool(
            "escalate_to_human",
            {
                "reason": f"Safety trigger during call: {user_text}",
                "severity": "urgent",
                "target_role": mode["escalation_role"],
            },
            caller,
        )
        tool_trace.append({"tool": "escalate_to_human", "args": {"severity": "urgent"}, "result": res})
        en = "I cannot safely guess advice for this. I have alerted a human on the dashboard right away."
        reply = (
            "దీనికి నేను ఊహించి సలహా ఇవ్వలేను. వెంటనే డాష్‌బోర్డ్‌లో అధికారికి లేదా కుటుంబ సభ్యులకు అలర్ట్ పంపాను."
            if te
            else en
        )
        return reply, en, tool_trace

    # 2. Onboarding if caller says their name
    if not caller.get("onboarded"):
        name_match = re.search(r"(?:my name is|i am|this is|naa peru|నా పేరు)\s+([A-Za-z\u0C00-\u0C7F]+)", user_text, re.I)
        if name_match:
            chosen_name = name_match.group(1).strip()
            chosen_mode = caller.get("mode", "daily")
            if "agri" in lower or "farm" in lower or "crop" in lower:
                chosen_mode = "agri"
            elif "elder" in lower or "parent" in lower or "tablet" in lower:
                chosen_mode = "elder"
            elif "shop" in lower:
                chosen_mode = "shop"
            res = await execute_tool(
                "update_caller_profile",
                {"name": chosen_name, "language": lang, "mode": chosen_mode},
                caller,
            )
            tool_trace.append({"tool": "update_caller_profile", "args": {"name": chosen_name, "mode": chosen_mode}, "result": res})
            en = f"Nice to meet you, {chosen_name}. I saved your profile. Ask me for reminders, notes, or live weather anytime."
            reply = f"నమస్కారం {chosen_name} గారు! మీ వివరాలు సేవ్ చేశాను. రిమైండర్, నోట్ లేదా వాతావరణం గురించి అడగవచ్చు." if te else en
            return reply, en, tool_trace

    # 3. Reminders
    if any(w in lower for w in ("remind", "call me back", "callback", "రిమైండర్", "గుర్తు")):
        min_match = re.search(r"(\d+)\s*(?:min|minute|minutes|నిమిష)", lower)
        mins = int(min_match.group(1)) if min_match else 2
        res = await execute_tool(
            "set_reminder",
            {"message": user_text.strip(), "minutes_from_now": mins},
            caller,
        )
        tool_trace.append({"tool": "set_reminder", "args": {"minutes_from_now": mins}, "result": res})
        en = f"Got it. I scheduled a call-back reminder for {mins} minute(s) from now."
        reply = f"సరే, {mins} నిమిషాలలో మీకు మళ్ళీ కాల్ చేసి గుర్తు చేస్తాను." if te else en
        return reply, en, tool_trace

    # 4. Read notes
    if any(w in lower for w in ("read note", "my note", "my list", "what did i save", "నోట్స్ చదువు")):
        res = await execute_tool("read_notes", {}, caller)
        tool_trace.append({"tool": "read_notes", "args": {}, "result": res})
        items = [n["content"] for n in res.get("notes", [])]
        if not items:
            en = "You do not have any saved notes yet."
            reply = "మీకు ఇంకా సేవ్ చేసిన నోట్స్ లేవు." if te else en
        else:
            joined = "; ".join(items[:3])
            en = f"Your latest notes are: {joined}."
            reply = f"మీ తాజా నోట్స్ ఇవి: {joined}." if te else en
        return reply, en, tool_trace

    # 5. Save note
    if any(w in lower for w in ("save", "note", "add ", "remember", "buy ", "నోట్", "గుర్తుంచుకో")):
        category = "farm" if caller.get("mode") == "agri" else "todo"
        content = re.sub(r"^(save note|add note|save|remember|add)\s*[:,-]?\s*", "", user_text.strip(), flags=re.I)
        res = await execute_tool("save_note", {"content": content or user_text.strip(), "category": category}, caller)
        tool_trace.append({"tool": "save_note", "args": {"content": content}, "result": res})
        en = f"Saved to your notes: {content or user_text.strip()}."
        reply = f"మీ నోట్స్‌లో సేవ్ చేశాను: {content or user_text.strip()}." if te else en
        return reply, en, tool_trace

    # 6. Weather (LIVE Open-Meteo!)
    if any(w in lower for w in ("weather", "rain", "temperature", "hot", "water", "వర్షం", "వాతావరణం")):
        loc = caller.get("location", "Hyderabad")
        for city in ("warangal", "hyderabad", "vijayawada", "guntur", "vizag", "tirupati", "karimnagar", "khammam", "delhi", "mumbai", "bengaluru", "chennai"):
            if city in lower:
                loc = city.title()
                break
        res = await execute_tool("get_weather", {"location": loc}, caller)
        tool_trace.append({"tool": "get_weather", "args": {"location": loc}, "result": res})
        if res.get("source") == "open-meteo-live":
            en = (
                f"In {loc}, it is {res['temp_c']} degrees Celsius and {res['condition']}, "
                f"with {res['rain_probability_pct']}% rain chance today ({res['rain_today_mm']} mm)."
            )
            reply = (
                f"{loc}‌లో ఇప్పుడు {res['temp_c']} డిగ్రీలు, {res['condition']} ఉంది. "
                f"ఈరోజు వర్షం వచ్చే అవకాశం {res['rain_probability_pct']} శాతం."
                if te
                else en
            )
        else:
            en = f"I could not reach the live weather service for {loc} right now."
            reply = f"{loc}‌కు సంబంధించిన లైవ్ వాతావరణ సమాచారం ఇప్పుడు రావడం లేదు." if te else en
        return reply, en, tool_trace

    # 7. Mandi prices
    if any(w in lower for w in ("price", "mandi", "rate", "paddy", "cotton", "chilli", "tomato", "onion", "ధర", "మండి")):
        commodity = "paddy"
        for c in ("cotton", "chilli", "tomato", "onion", "rice", "paddy"):
            if c in lower:
                commodity = c
                break
        res = await execute_tool("get_mandi_price", {"commodity": commodity, "market": caller.get("location", "")}, caller)
        tool_trace.append({"tool": "get_mandi_price", "args": {"commodity": commodity}, "result": res})
        if "modal_price" in res:
            tag = "live" if res.get("source") == "agmarknet-live" else "sample reference"
            en = f"{res['commodity']} in {res['market']} is around Rs {res['modal_price']} per quintal ({tag})."
            reply = f"{res['market']}‌లో {res['commodity']} ధర క్వింటాల్‌కు సుమారు {res['modal_price']} రూపాయలు ({tag})." if te else en
        else:
            en = f"I do not have a price record for {commodity} right now."
            reply = f"{commodity} ధర సమాచారం ప్రస్తుతం అందుబాటులో లేదు." if te else en
        return reply, en, tool_trace

    # 8. Default helpful reply
    if not caller.get("onboarded"):
        en = "Welcome to Ally. I do not have your profile yet. Please tell me your name, and whether you want Daily, Elder, Agri, or Shop mode."
        reply = "Ally కు స్వాగతం! మీరు కొత్త కాలర్. మీ పేరు ఏమిటి, మరియు మీకు డైలీ, పెద్దల సంరక్షణ, వ్యవసాయం లేదా షాప్ మోడ్ కావాలా?" if te else en
        return reply, en, tool_trace

    name = caller.get("name") or "friend"
    en = f"Hi {name}, I can set call-back reminders, save or read notes, check live weather, look up prices, or alert a human if needed."
    reply = f"నమస్కారం {name}, నేను రిమైండర్లు పెట్టగలను, నోట్స్ సేవ్ చేయగలను, లైవ్ వాతావరణం మరియు ధరలు చెప్పగలను." if te else en
    return reply, en, tool_trace


async def generate_reply(
    user_text: str,
    caller: dict[str, Any],
    recent_messages: list[dict[str, Any]],
) -> dict[str, Any]:
    provider = active_llm_provider()
    history_summary = " | ".join(
        f"{m['role']}: {m['text'][:80]}" for m in recent_messages[-4:]
    )
    system_prompt = _build_system_prompt(caller, history_summary)

    # Always run deterministic urgent safety check before even calling an LLM
    if any(k in user_text.lower() for k in SAFETY_KEYWORDS):
        reply, en, tool_trace = await _run_local_fallback(user_text, caller)
        return {"reply": reply, "translation_en": en, "tool_trace": tool_trace, "provider": "safety_guard"}

    try:
        if provider == "gemini":
            reply, tool_trace = await _run_gemini(system_prompt, user_text, recent_messages, caller)
            return {
                "reply": reply,
                "translation_en": reply if not TELUGU_RE.search(reply) else "",
                "tool_trace": tool_trace,
                "provider": "gemini",
            }
        if provider == "groq":
            reply, tool_trace = await _run_groq(system_prompt, user_text, recent_messages, caller)
            return {
                "reply": reply,
                "translation_en": reply if not TELUGU_RE.search(reply) else "",
                "tool_trace": tool_trace,
                "provider": "groq",
            }
    except Exception as exc:
        reply, en, tool_trace = await _run_local_fallback(user_text, caller)
        return {
            "reply": reply,
            "translation_en": en,
            "tool_trace": tool_trace,
            "provider": f"local_fallback ({exc.__class__.__name__})",
        }

    reply, en, tool_trace = await _run_local_fallback(user_text, caller)
    return {"reply": reply, "translation_en": en, "tool_trace": tool_trace, "provider": "local_fallback"}
