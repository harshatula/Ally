from __future__ import annotations

import asyncio
from typing import Awaitable, Callable

from . import db
from .transports import get_transport

BroadcastFn = Callable[[dict], Awaitable[None]]


async def reminder_loop(broadcast: BroadcastFn, stop_event: asyncio.Event) -> None:
    """Checks SQLite every 10 seconds for due reminders and triggers outbound calls
    through the active CallTransport (PhoneLink / Simulator / CloudSIP).
    """
    while not stop_event.is_set():
        try:
            due = db.get_due_reminders()
            transport = get_transport()
            for r in due:
                db.mark_reminder_triggered(r["id"])
                result = await transport.initiate_outbound_call(r["caller_phone"], r["message"])
                call = db.start_call(r["caller_phone"], direction="outbound", transport=transport.name)
                db.add_message(call["id"], "assistant", f"Reminder call: {r['message']}", r["message"])
                await broadcast(
                    {
                        "type": "reminder_triggered",
                        "reminder": r,
                        "call": call,
                        "dispatch": result,
                    }
                )
        except Exception:
            pass
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=10.0)
        except asyncio.TimeoutError:
            continue
