"""PoC only: issue a LiveKit join token for a conversation's room.

The full call lifecycle (invite, ring, accept, webhooks, states) is Phase 5-6.
"""

import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.deps import EmployeeIdDep, SessionDep
from app.integrations.livekit.tokens import create_join_token, room_name_for
from app.modules.conversations.service import require_member
from app.modules.employees.models import Employee

router = APIRouter(prefix="/api/v1/conversations", tags=["calls"])


class CallTokenOut(BaseModel):
    url: str
    room: str
    token: str
    expires_in: int


@router.post("/{conversation_id}/call-token", response_model=CallTokenOut)
async def call_token(
    conversation_id: uuid.UUID, me: EmployeeIdDep, session: SessionDep
) -> CallTokenOut:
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
