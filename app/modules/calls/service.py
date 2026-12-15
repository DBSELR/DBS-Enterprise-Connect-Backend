"""One-to-one call lifecycle for Phase 0: ringing -> active -> ended.

Every state change writes an outbox event in the same transaction. The relay turns
`call.invite` into VoIP/FCM pushes for the callee's phones and every event into
WebSocket frames for both parties.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.modules.calls.models import Call
from app.modules.conversations.models import Conversation
from app.modules.conversations.service import member_ids, require_member
from app.modules.employees.models import Employee
from app.outbox.models import OutboxEvent
from app.shared.errors import ApiError


def call_view(call: Call) -> dict[str, Any]:
    return {
        "id": str(call.id),
        "conversation_id": str(call.conversation_id),
        "caller_id": str(call.caller_id),
        "callee_id": str(call.callee_id),
        "state": call.state,
        "end_reason": call.end_reason,
        "created_at": call.created_at.isoformat(),
        "expires_at": call.expires_at.isoformat(),
        "answered_at": call.answered_at.isoformat() if call.answered_at else None,
        "ended_at": call.ended_at.isoformat() if call.ended_at else None,
    }


def _event(session: AsyncSession, event_type: str, call: Call, **extra: Any) -> None:
    session.add(
        OutboxEvent(
            event_type=event_type,
            payload={
                "recipients": [str(call.caller_id), str(call.callee_id)],
                "data": call_view(call),
                **extra,
            },
        )
    )


async def _busy(session: AsyncSession, employee_id: uuid.UUID) -> bool:
    found = await session.execute(
        select(Call.id)
        .where(
            or_(Call.caller_id == employee_id, Call.callee_id == employee_id),
            or_(
                Call.state == "active",
                and_(Call.state == "ringing", Call.expires_at > datetime.now(UTC)),
            ),
        )
        .limit(1)
    )
    return found.first() is not None


async def start_call(
    session: AsyncSession, *, caller_id: uuid.UUID, conversation_id: uuid.UUID
) -> Call:
    await require_member(session, conversation_id, caller_id)
    conv = await session.get(Conversation, conversation_id)
    assert conv is not None
    if conv.kind != "direct":
        raise ApiError(422, "CALL_NOT_SUPPORTED", "Phase 0 supports one-to-one calls only")
    callee_id = next(m for m in await member_ids(session, conversation_id) if m != caller_id)
    if await _busy(session, callee_id):
        raise ApiError(409, "CALLEE_BUSY", "The other person is already on a call")
    if await _busy(session, caller_id):
        raise ApiError(409, "CALLER_BUSY", "You are already on a call")
    now = datetime.now(UTC)
    call = Call(
        conversation_id=conversation_id,
        caller_id=caller_id,
        callee_id=callee_id,
        state="ringing",
        created_at=now,
        expires_at=now + timedelta(seconds=get_settings().call_ring_seconds),
    )
    session.add(call)
    await session.flush()
    caller = await session.get(Employee, caller_id)
    assert caller is not None
    _event(
        session,
        "call.invite",
        call,
        push={"employee_id": str(callee_id), "caller_name": caller.display_name},
    )
    await session.commit()
    return call


async def get_call_for(session: AsyncSession, call_id: uuid.UUID, employee_id: uuid.UUID) -> Call:
    call = await session.get(Call, call_id)
    if call is None or employee_id not in (call.caller_id, call.callee_id):
        raise ApiError(404, "CALL_NOT_FOUND", "Call not found")
    return call


async def _transition(
    session: AsyncSession,
    call_id: uuid.UUID,
    *,
    from_states: tuple[str, ...],
    values: dict[str, Any],
    extra_where: Any = None,
) -> Call | None:
    """Atomic compare-and-set on state, so two racing actions cannot both win."""
    stmt = update(Call).where(Call.id == call_id, Call.state.in_(from_states))
    if extra_where is not None:
        stmt = stmt.where(extra_where)
    row = (await session.execute(stmt.values(**values).returning(Call.id))).first()
    if row is None:
        return None
    await session.flush()
    call = await session.get(Call, call_id, populate_existing=True)
    return call


async def accept_call(session: AsyncSession, call_id: uuid.UUID, employee_id: uuid.UUID) -> Call:
    call = await get_call_for(session, call_id, employee_id)
    if call.callee_id != employee_id:
        raise ApiError(403, "CALL_FORBIDDEN", "Only the person being called can accept")
    now = datetime.now(UTC)
    updated = await _transition(
        session,
        call_id,
        from_states=("ringing",),
        values={"state": "active", "answered_at": now},
        extra_where=Call.expires_at > now,
    )
    if updated is None:
        await session.rollback()
        raise ApiError(409, "CALL_NOT_RINGING", "The call is no longer ringing")
    _event(session, "call.accepted", updated)
    await session.commit()
    return updated


async def end_call(
    session: AsyncSession, call_id: uuid.UUID, employee_id: uuid.UUID, action: str
) -> Call:
    """action: decline (callee, ringing), cancel (caller, ringing), hangup (either, active)."""
    call = await get_call_for(session, call_id, employee_id)
    if action == "decline":
        if call.callee_id != employee_id:
            raise ApiError(403, "CALL_FORBIDDEN", "Only the person being called can decline")
        states, reason = ("ringing",), "declined"
    elif action == "cancel":
        if call.caller_id != employee_id:
            raise ApiError(403, "CALL_FORBIDDEN", "Only the caller can cancel")
        states, reason = ("ringing",), "cancelled"
    else:
        states, reason = ("active",), "completed"
    updated = await _transition(
        session,
        call_id,
        from_states=states,
        values={"state": "ended", "end_reason": reason, "ended_at": datetime.now(UTC)},
    )
    if updated is None:
        await session.rollback()
        current = await get_call_for(session, call_id, employee_id)
        if current.state == "ended":
            return current  # already ended: idempotent for retries
        raise ApiError(
            409, "CALL_STATE_CONFLICT", f"Cannot {action} a call that is {current.state}"
        )
    _event(session, "call.ended", updated)
    await session.commit()
    return updated


async def expire_ringing(session: AsyncSession) -> int:
    """End ringing calls past expiry as no_answer. Called by the relay every second."""
    now = datetime.now(UTC)
    rows = await session.execute(
        update(Call)
        .where(Call.state == "ringing", Call.expires_at <= now)
        .values(state="ended", end_reason="no_answer", ended_at=now)
        .returning(Call.id)
    )
    ids = [r[0] for r in rows]
    for cid in ids:
        call = await session.get(Call, cid, populate_existing=True)
        assert call is not None
        _event(session, "call.ended", call)
    await session.commit()
    return len(ids)
