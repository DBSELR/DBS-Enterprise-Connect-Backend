"""Outbox relay: publish committed events to Redis per-user channels `u:{employee_id}`,
and send call pushes for `call.invite` events.

Rows are claimed with FOR UPDATE SKIP LOCKED, so several relays can run safely.
Delivery is at-least-once: clients de-duplicate by (conversation_id, seq) or call id+state.
"""

import asyncio
import json
import logging
import time
import uuid
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.integrations.push.dispatcher import CallPushSender
from app.outbox.models import OutboxEvent

log = logging.getLogger(__name__)


def user_channel(employee_id: str) -> str:
    return f"u:{employee_id}"


async def relay_once(
    sessionmaker: async_sessionmaker[AsyncSession],
    redis: Redis,
    push: CallPushSender | None = None,
    batch: int = 100,
) -> int:
    async with sessionmaker() as session, session.begin():
        events = (
            (
                await session.execute(
                    select(OutboxEvent)
                    .where(OutboxEvent.published_at.is_(None))
                    .order_by(OutboxEvent.id)
                    .limit(batch)
                    .with_for_update(skip_locked=True)
                )
            )
            .scalars()
            .all()
        )
        invites: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for ev in events:
            data = ev.payload.get("data", ev.payload.get("message"))
            frame = json.dumps({"type": ev.event_type, "data": data})
            for rid in ev.payload.get("recipients", []):
                await redis.publish(user_channel(rid), frame)
            if ev.event_type == "call.invite" and ev.payload.get("push") and data:
                invites.append((ev.payload["push"], data))
            ev.published_at = func.now()
    # Pushes go out after the claim commits, so a slow push never holds the row locks.
    if push is not None:
        for p, call in invites:
            async with sessionmaker() as session:
                try:
                    await push.send_call_invite(
                        session,
                        employee_id=uuid.UUID(p["employee_id"]),
                        call=call,
                        caller_name=p.get("caller_name", ""),
                    )
                except Exception:
                    log.exception("call push failed for call %s", call.get("id"))
    return len(events)


async def run_forever(
    sessionmaker: async_sessionmaker[AsyncSession],
    redis: Redis,
    push: CallPushSender | None = None,
    idle_sleep: float = 0.1,
) -> None:
    from app.modules.calls.service import expire_ringing

    last_expiry = 0.0
    while True:
        try:
            if time.monotonic() - last_expiry >= 1:
                last_expiry = time.monotonic()
                async with sessionmaker() as session:
                    await expire_ringing(session)
            n = await relay_once(sessionmaker, redis, push)
        except Exception:
            log.exception("outbox relay iteration failed")
            n = 0
            await asyncio.sleep(1)
        if n == 0:
            await asyncio.sleep(idle_sleep)
