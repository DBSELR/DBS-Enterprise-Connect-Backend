"""Outbox relay: publish committed events to Redis per-user channels `u:{employee_id}`.

Rows are claimed with FOR UPDATE SKIP LOCKED, so several relays can run safely.
Delivery is at-least-once: clients de-duplicate by (conversation_id, seq).
"""

import asyncio
import json
import logging

from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.outbox.models import OutboxEvent

log = logging.getLogger(__name__)


def user_channel(employee_id: str) -> str:
    return f"u:{employee_id}"


async def relay_once(
    sessionmaker: async_sessionmaker[AsyncSession], redis: Redis, batch: int = 100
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
        for ev in events:
            frame = json.dumps({"type": ev.event_type, "data": ev.payload.get("message")})
            for rid in ev.payload.get("recipients", []):
                await redis.publish(user_channel(rid), frame)
            ev.published_at = func.now()
        return len(events)


async def run_forever(
    sessionmaker: async_sessionmaker[AsyncSession], redis: Redis, idle_sleep: float = 0.1
) -> None:
    while True:
        try:
            n = await relay_once(sessionmaker, redis)
        except Exception:
            log.exception("outbox relay iteration failed")
            n = 0
            await asyncio.sleep(1)
        if n == 0:
            await asyncio.sleep(idle_sleep)
