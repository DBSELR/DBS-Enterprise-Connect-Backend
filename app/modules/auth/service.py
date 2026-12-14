import secrets
import uuid

from redis.asyncio import Redis

from app.core.config import get_settings

_TICKET_PREFIX = "wst:"


async def issue_ws_ticket(redis: Redis, employee_id: uuid.UUID) -> tuple[str, int]:
    ttl = get_settings().ws_ticket_ttl_seconds
    ticket = secrets.token_urlsafe(32)
    await redis.set(_TICKET_PREFIX + ticket, str(employee_id), ex=ttl)
    return ticket, ttl


async def redeem_ws_ticket(redis: Redis, ticket: str) -> uuid.UUID | None:
    """One-time use: GETDEL removes the ticket atomically."""
    value = await redis.getdel(_TICKET_PREFIX + ticket)
    if not value:
        return None
    return uuid.UUID(value.decode() if isinstance(value, bytes) else value)
