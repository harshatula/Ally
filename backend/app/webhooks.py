from __future__ import annotations

import asyncio
from typing import Any

import httpx

from .config import settings


async def _post_webhook(event_type: str, payload: dict[str, Any]) -> None:
    if not settings.n8n_webhook_url:
        return
    headers = {"Content-Type": "application/json"}
    if settings.n8n_webhook_secret:
        headers["X-Ally-Secret"] = settings.n8n_webhook_secret
    body = {"event": event_type, **payload}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(settings.n8n_webhook_url, json=body, headers=headers)
    except Exception:
        # Never block or fail a live voice call if n8n is unreachable
        pass


def emit_event(event_type: str, payload: dict[str, Any]) -> None:
    """Fire-and-forget webhook emitter for n8n workflows."""
    if not settings.n8n_webhook_url:
        return
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(_post_webhook(event_type, payload))
    except RuntimeError:
        pass
