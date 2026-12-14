"""Send and read messages.

Send runs in one transaction: allocate the next seq with a row-locking UPDATE, insert the
message, and write an outbox event. The relay publishes the event after commit, so a
message is never announced unless it was stored.
"""

import uuid

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.conversations.models import Conversation
from app.modules.conversations.service import member_ids, require_member
from app.modules.messages.models import Message
from app.modules.messages.schemas import MessageOut
from app.outbox.models import OutboxEvent


async def _existing(session: AsyncSession, sender: uuid.UUID, client_msg_id: str) -> Message | None:
    return (
        await session.execute(
            select(Message).where(
                Message.sender_id == sender, Message.client_msg_id == client_msg_id
            )
        )
    ).scalar_one_or_none()


async def send_message(
    session: AsyncSession,
    *,
    conversation_id: uuid.UUID,
    sender_id: uuid.UUID,
    client_msg_id: str,
    body: str,
) -> tuple[Message, bool]:
    """Returns (message, created). A repeated client_msg_id returns the stored message."""
    await require_member(session, conversation_id, sender_id)
    if (found := await _existing(session, sender_id, client_msg_id)) is not None:
        return found, False
    try:
        seq = (
            await session.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(last_seq=Conversation.last_seq + 1)
                .returning(Conversation.last_seq)
            )
        ).scalar_one()
        msg = Message(
            conversation_id=conversation_id,
            seq=seq,
            sender_id=sender_id,
            client_msg_id=client_msg_id,
            body=body,
        )
        session.add(msg)
        await session.flush()
        await session.refresh(msg)
        recipients = await member_ids(session, conversation_id)
        session.add(
            OutboxEvent(
                event_type="message.created",
                payload={
                    "recipients": [str(r) for r in recipients],
                    "message": MessageOut.model_validate(msg).model_dump(mode="json"),
                },
            )
        )
        await session.commit()
        return msg, True
    except IntegrityError:
        # A concurrent request with the same client_msg_id won the race.
        await session.rollback()
        found = await _existing(session, sender_id, client_msg_id)
        if found is None:
            raise
        return found, False


async def list_messages(
    session: AsyncSession,
    *,
    conversation_id: uuid.UUID,
    employee_id: uuid.UUID,
    after_seq: int,
    limit: int,
) -> tuple[list[Message], int]:
    await require_member(session, conversation_id, employee_id)
    rows = await session.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id, Message.seq > after_seq)
        .order_by(Message.seq)
        .limit(limit)
    )
    conv = await session.get(Conversation, conversation_id)
    assert conv is not None
    return list(rows.scalars()), conv.last_seq
