"""Outbox relay process: `python -m app.main_relay`.

Also ends unanswered calls after EC_CALL_RING_SECONDS and sends call pushes.
PoC: runs as its own small process. In Phase 2 it moves into the Taskiq worker
(SDD ADR-07) and is woken by LISTEN/NOTIFY instead of polling every 100 ms.
"""

import asyncio
import logging

from redis.asyncio import Redis

from app.core.config import get_settings
from app.core.db import make_engine, make_sessionmaker
from app.integrations.push.dispatcher import PushDispatcher
from app.outbox.relay import run_forever


async def main() -> None:
    s = get_settings()
    logging.basicConfig(level=s.log_level)
    engine = make_engine(str(s.database_url))
    redis = Redis.from_url(str(s.redis_url), decode_responses=True)
    try:
        await run_forever(make_sessionmaker(engine), redis, PushDispatcher.from_settings(s))
    finally:
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
