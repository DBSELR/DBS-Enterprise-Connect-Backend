import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.core.deps import EmployeeIdDep, SessionDep
from app.modules.conversations.schemas import ConversationOut, DirectConversationIn
from app.modules.conversations.service import get_or_create_direct, member_ids
from app.modules.messages.schemas import MessageIn, MessageOut, MessagePage
from app.modules.messages.service import list_messages, send_message

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])


@router.post("/direct", response_model=ConversationOut)
async def open_direct(
    body: DirectConversationIn, me: EmployeeIdDep, session: SessionDep
) -> ConversationOut:
    conv = await get_or_create_direct(session, me, body.employee_id)
    return ConversationOut(
        id=conv.id,
        kind=conv.kind,
        last_seq=conv.last_seq,
        member_ids=await member_ids(session, conv.id),
    )


@router.post(
    "/{conversation_id}/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED
)
async def post_message(
    conversation_id: uuid.UUID,
    body: MessageIn,
    me: EmployeeIdDep,
    session: SessionDep,
    response: Response,
) -> MessageOut:
    msg, created = await send_message(
        session,
        conversation_id=conversation_id,
        sender_id=me,
        client_msg_id=body.client_msg_id,
        body=body.body,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return MessageOut.model_validate(msg)


@router.get("/{conversation_id}/messages", response_model=MessagePage)
async def get_messages(
    conversation_id: uuid.UUID,
    me: EmployeeIdDep,
    session: SessionDep,
    after_seq: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> MessagePage:
    items, last_seq = await list_messages(
        session,
        conversation_id=conversation_id,
        employee_id=me,
        after_seq=after_seq,
        limit=limit,
    )
    return MessagePage(items=[MessageOut.model_validate(m) for m in items], last_seq=last_seq)
