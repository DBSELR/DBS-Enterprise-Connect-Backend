"""Calls API (Phase 0: one-to-one audio).

Caller (access token):   POST /api/v1/calls, POST /calls/{id}/cancel, /hangup
Callee (access token or the native plugin's device credential):
                         GET /calls/{id}, POST /calls/{id}/accept, /decline, /hangup
"""

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.deps import CallerDep, EmployeeIdDep, SessionDep
from app.integrations.livekit.tokens import create_join_token
from app.modules.calls.models import Call
from app.modules.calls.service import accept_call, call_view, end_call, get_call_for, start_call
from app.modules.conversations.service import require_member
from app.modules.employees.models import Employee

router = APIRouter(prefix="/api/v1", tags=["calls"])


class StartCallIn(BaseModel):
    conversation_id: uuid.UUID


class LiveKitJoin(BaseModel):
    url: str
    room: str
    token: str
    expires_in: int


class CallOut(BaseModel):
    call: dict[str, Any]
    livekit: LiveKitJoin | None = None


def room_for(call: Call) -> str:
    return f"call-{call.id}"


async def _join(session: SessionDep, call: Call, employee_id: uuid.UUID) -> LiveKitJoin:
    emp = await session.get(Employee, employee_id)
    assert emp is not None
    s = get_settings()
    room = room_for(call)
    return LiveKitJoin(
        url=s.livekit_url,
        room=room,
        expires_in=s.livekit_token_ttl_seconds,
        token=create_join_token(room=room, identity=employee_id, name=emp.display_name),
    )


@router.post("/calls", response_model=CallOut, status_code=201)
async def create(body: StartCallIn, me: EmployeeIdDep, session: SessionDep) -> CallOut:
    call = await start_call(session, caller_id=me, conversation_id=body.conversation_id)
    # The caller joins the room right away and waits there while the callee's phone rings.
    return CallOut(call=call_view(call), livekit=await _join(session, call, me))


@router.get("/calls/{call_id}", response_model=CallOut)
async def get(call_id: uuid.UUID, me: CallerDep, session: SessionDep) -> CallOut:
    return CallOut(call=call_view(await get_call_for(session, call_id, me)))


@router.post("/calls/{call_id}/accept", response_model=CallOut)
async def accept(call_id: uuid.UUID, me: CallerDep, session: SessionDep) -> CallOut:
    call = await accept_call(session, call_id, me)
    return CallOut(call=call_view(call), livekit=await _join(session, call, me))


@router.post("/calls/{call_id}/decline", response_model=CallOut)
async def decline(call_id: uuid.UUID, me: CallerDep, session: SessionDep) -> CallOut:
    return CallOut(call=call_view(await end_call(session, call_id, me, "decline")))


@router.post("/calls/{call_id}/cancel", response_model=CallOut)
async def cancel(call_id: uuid.UUID, me: EmployeeIdDep, session: SessionDep) -> CallOut:
    return CallOut(call=call_view(await end_call(session, call_id, me, "cancel")))


@router.post("/calls/{call_id}/hangup", response_model=CallOut)
async def hangup(call_id: uuid.UUID, me: CallerDep, session: SessionDep) -> CallOut:
    return CallOut(call=call_view(await end_call(session, call_id, me, "hangup")))


class CallTokenOut(BaseModel):
    url: str
    room: str
    token: str
    expires_in: int


@router.post("/conversations/{conversation_id}/call-token", response_model=CallTokenOut)
async def conversation_call_token(
    conversation_id: uuid.UUID, me: EmployeeIdDep, session: SessionDep
) -> CallTokenOut:
    """Task 10 PoC endpoint, kept for the LiveKit connectivity test."""
    from app.integrations.livekit.tokens import room_name_for

    await require_member(session, conversation_id, me)
    emp = await session.get(Employee, me)
    assert emp is not None
    room = room_name_for(conversation_id)
    s = get_settings()
    return CallTokenOut(
        url=s.livekit_url,
        room=room,
        token=create_join_token(room=room, identity=me, name=emp.display_name),
        expires_in=s.livekit_token_ttl_seconds,
    )
